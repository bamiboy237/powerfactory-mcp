"""Operator-run acceptance gate against the installed, licensed Windows service."""

import argparse
import asyncio
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from uuid import uuid4

from .wire import call, connect, require


async def ok(client, name, **arguments):
    payload = await call(client, name, **arguments)
    require(payload.get("status") == "OK" and payload.get("source") == "real-powerfactory",
            f"{name}: expected result from the real engine, got {payload.get('error', {}).get('code')}")
    return payload


def digest(payload):
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class RunEvidence:
    configuration: dict
    asset_id: str
    execution_id: str
    run_id: str
    snapshot_id: str
    snapshot_digest: str
    context_handle: str


async def discover(client, key, **arguments):
    found = {}
    seen = set()
    offset = 0
    for _ in range(30):
        result = await call(client, "open_project_context", offset=offset, limit=5, **arguments)
        candidates = result.get("candidates", {})
        require(result.get("status") == "CONTEXT_REQUIRED"
                and candidates.get("evidence") == "live-powerfactory-discovery",
                f"{key}: expected live discovery from PowerFactory")
        entries = candidates[key]
        require(len(entries) <= 5, f"{key}: discovery ignored the page limit")
        for item in entries:
            name, selector = item["name"], item["full_name"]
            require(selector not in seen, f"{key}: discovery returned a duplicate selector")
            seen.add(selector)
            found.setdefault(name, set()).add(selector)
        next_offset = candidates["next_offset"]
        if next_offset is None:
            require(len(seen) == candidates["total"], f"{key}: discovery omitted candidates")
            return found
        require(entries and next_offset == offset + len(entries), f"{key}: discovery skipped a page")
        offset = next_offset
    raise AssertionError(f"{key}: exceeded the test profile discovery bound")


def select(items, name):
    matches = items.get(name, ())
    require(len(matches) == 1, "expected one exact candidate by fixture name")
    selector = next(iter(matches))
    require(isinstance(selector, str) and bool(selector), "discovery did not return an exact selector")
    return selector


def bus_voltage(snapshot, asset_id):
    metrics = [m for m in snapshot["metrics"]
               if m["definition"]["asset_identity"]["value"] == asset_id
               and m["definition"]["metric_kind"] == "bus_voltage"]
    require(len(metrics) == 1 and metrics[0]["status"] == "available", "missing native voltage")
    quantity = metrics[0]["normalized"]
    observed = Decimal(quantity["value"])
    require(quantity["unit"] == "p.u." and observed.is_finite(), "invalid native voltage or unit")
    return observed


async def run_case(client, project, case, fixture, tolerance):
    selected = await ok(
        client, "open_project_context", project_selector=project, study_case=case, confirmed=True,
    )
    active = selected["context"]
    handle = selected["context_handle"]
    require(isinstance(handle, str) and bool(handle), "activation did not return a context handle")
    require(active["verified"] is True and active["project_key"] == project
            and active["study_case_key"] == case, "activation did not verify the selected project and case")
    context = (await ok(client, "get_model_context", context_handle=handle))["context"]
    require(context["configuration_key"] == active["configuration_key"],
            "model context belongs to a different study case")

    cursor, seen, by_name = None, set(), {}
    for _ in range(30):
        page = await ok(client, "list_components", context_handle=handle, asset_kind="terminal", limit=5, cursor=cursor)
        require(len(page["components"]) <= 5, "terminal inventory ignored the page limit")
        for terminal in page["components"]:
            identity = terminal["product_identity"]["value"]
            require(identity not in seen, "terminal pagination repeated an object")
            seen.add(identity)
            by_name.setdefault(terminal["display_name"], []).append(identity)
        cursor = page["next_cursor"]
        if cursor is None:
            require(len(seen) == page["total"], "terminal pagination lost objects")
            break
    else:
        raise AssertionError("terminal pagination exceeded the test profile bound")
    choices = by_name.get(fixture["bus"], ())
    require(len(choices) == 1, "expected exactly one fixture terminal in live inventory")
    asset_id = choices[0]
    asset = (await ok(client, "get_asset_context", context_handle=handle, product_identity=asset_id))["asset"]["asset"]
    require(asset["product_identity"]["value"] == asset_id and asset["display_name"] == fixture["bus"]
            and asset["project_key"] == active["project_key"], "asset details belong to a different terminal")

    result = await ok(client, "run_validated_load_flow", context_handle=handle, idempotency_key=str(uuid4()))
    require(0 < result["metrics_captured"] <= 100 and result["metrics_truncated"] is False,
            "fixture calculation did not capture all metrics")
    run = result["calculation_run"]
    require(run["convergence_state"] == "converged" and bool(run["execution_id"]),
            "PowerFactory did not report a converged execution")
    require(run["configuration_key"] == context["configuration_key"]
            and run["context_id"] == context["model_context_id"],
            "calculation used the wrong case")
    readback = await ok(client, "get_calculation_run", context_handle=handle, run_id=run["run_id"])
    snapshot = readback["result_snapshot"]
    require(readback["calculation_run"] == run and snapshot["snapshot_id"] == run["result_snapshot_id"]
            and all(snapshot[key] == run[key] for key in
                    ("run_id", "configuration_key", "context_id", "extraction_revision",
                     "calculation_input_digest"))
            and len(snapshot["metrics"]) == result["metrics_captured"], "wrong persisted snapshot")
    require(abs(bus_voltage(snapshot, asset_id) - Decimal(fixture["voltage_pu"])) <= tolerance,
            "voltage disagrees with independently recorded PowerFactory result")
    return RunEvidence(
        run["configuration_key"], asset_id, run["execution_id"],
        run["run_id"], snapshot["snapshot_id"], digest(snapshot), handle,
    )


async def must_reject(client, name, **arguments):
    expected = arguments.pop("expected", "INVALID_ARGUMENT")
    result = await call(client, name, **arguments)
    require(result.get("status") == "ERROR" and result.get("error", {}).get("code") == expected,
            f"{name}: expected an explicit cross-context rejection")


async def gate(client, fixtures, tolerance, previous):
    status = await call(client, "get_session_status")
    require(status["powerfactory_probe_configured"]
            and status["context_state"] == "CONTEXT_REQUIRED" and status["active_context"] is None,
            "MCP must start unselected and configured")
    pid = status["mcp_process"]["pid"]
    require(type(pid) is int and pid > 0, "MCP did not report its process ID")
    if previous:
        require(pid != previous["pid"], "MCP process did not restart")
    projects = await discover(client, "projects")
    case_lists = {}
    selectors = []
    for fixture in fixtures:
        project = select(projects, fixture["project"])
        if project not in case_lists:
            case_lists[project] = await discover(client, "study_cases", project_selector=project)
        cases = case_lists[project]
        if fixture.get("old_case"):
            require(fixture["old_case"] not in cases, "discovery returned an outdated case name")
        selectors.append((project, select(cases, fixture["case"]), fixture))
    require((await call(client, "get_session_status"))["active_context"] is None,
            "discovery selected a case without confirmation")

    first = await run_case(client, *selectors[0], tolerance)
    same_project = await run_case(client, *selectors[1], tolerance)
    require(first.asset_id == same_project.asset_id,
            "the same terminal changed identity when its study case changed")
    await must_reject(client, "get_calculation_run", context_handle=first.context_handle, run_id=first.run_id, expected="CONTEXT_CHANGED")
    # After restart, use the saved IDs before returning to their own case.
    foreign_run = previous["first_run_id"] if previous else first.run_id
    foreign_snapshot = previous["first_snapshot_id"] if previous else first.snapshot_id

    async def reject_foreign_results(active):
        await must_reject(client, "get_calculation_run", context_handle=active.context_handle, run_id=foreign_run)
        for candidate in (active.snapshot_id, first.snapshot_id):
            await must_reject(client, "compare_results", context_handle=active.context_handle,
                              baseline_snapshot_id=foreign_snapshot, candidate_snapshot_id=candidate)

    await reject_foreign_results(same_project)
    other_project = await run_case(client, *selectors[2], tolerance)
    require(other_project.asset_id != first.asset_id, "different projects share a terminal identity")
    await reject_foreign_results(other_project)
    again = await run_case(client, *selectors[0], tolerance)
    require(first.configuration == again.configuration and first.asset_id == again.asset_id,
            "returning to the first case changed its context or asset identity")
    runs = (first, same_project, other_project, again)
    for field in ("execution_id", "run_id", "snapshot_id"):
        require(len({getattr(run, field) for run in runs}) == len(runs),
                f"fresh calculations reused {field}")
    require(len({digest(run.configuration) for run in runs}) == 3,
            "distinct cases share a configuration key")

    baseline = previous["first_snapshot_id"] if previous else first.snapshot_id
    if previous:
        persisted = await ok(client, "get_calculation_run", context_handle=again.context_handle, run_id=previous["first_run_id"])
        require(digest(persisted["result_snapshot"]) == previous["first_snapshot_digest"]
                and persisted["result_snapshot"]["snapshot_id"] == baseline
                and persisted["result_snapshot"]["configuration_key"] == first.configuration,
                "immutable first-run evidence did not survive the restart")
    comparison = (await ok(client, "compare_results", context_handle=again.context_handle, baseline_snapshot_id=baseline,
                           candidate_snapshot_id=again.snapshot_id))["comparison"]
    metric = next((item for item in comparison["comparisons"]
                   if item["definition_id"] == f"bus_voltage:{first.asset_id}"), None)
    require(comparison["baseline_snapshot_id"] == baseline
            and comparison["candidate_snapshot_id"] == again.snapshot_id
            and metric is not None and metric["delta"] is not None
            and metric["delta"]["unit"] == "p.u."
            and abs(Decimal(metric["delta"]["value"])) <= tolerance,
            "same-case comparison did not reproduce the fixture terminal result")
    return {
        "pid": pid, "first_run_id": first.run_id, "first_snapshot_id": first.snapshot_id,
        "first_snapshot_digest": first.snapshot_digest,
    }


def validate_fixture(fixture):
    cases = fixture["cases"]
    tolerance = Decimal(fixture["tolerance_pu"])
    require(len(cases) == 3, "provide two study cases in project A and one in project B")
    a, alternate, b = cases
    require(a["project"] == alternate["project"] != b["project"]
            and a["case"] != alternate["case"] and a["bus"] == alternate["bus"],
            "the first two cases must be in the same project and use the same terminal")
    require(any(case.get("old_case") and case["old_case"] != case["case"] for case in cases),
            "rename one test study case before discovery")
    expected = sorted(Decimal(case["voltage_pu"]) for case in cases)
    require(tolerance.is_finite() and 0 < tolerance <= Decimal("0.005")
            and all(value.is_finite() and value > 0 for value in expected)
            and all(high - low > 2 * tolerance for low, high in zip(expected, expected[1:])),
            "all GUI voltages must differ by more than twice the tolerance")
    return cases, tolerance


async def run(args):
    require(os.name == "nt", "licensed acceptance requires Windows; use the portable gate elsewhere")
    require(re.fullmatch(r"[0-9a-f]{40}", args.commit), "provide an exact Git SHA")
    root = args.install_root.resolve()
    manifest = json.loads((root / "active.json").read_text(encoding="utf-8-sig"))
    release = Path(manifest["release_path"]).resolve()
    require(release.is_relative_to(root) and release != root, "invalid active release directory")
    require(manifest["commit"] == args.commit, "installed release is not the requested SHA")
    source = release / "source"
    bundled = source / "powerfactory-mcp-release.json"
    if bundled.is_file():
        bundle_manifest = json.loads(bundled.read_text(encoding="utf-8-sig"))
        require(bundle_manifest["schema_version"] == "powerfactory-mcp-bundle/v1", "invalid bundle manifest")
        actual = bundle_manifest["commit"]
    else:
        actual = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"],
                                         text=True, timeout=10).strip()
    require(actual == args.commit, "installed source commit does not match the release manifest")
    require(Path(__file__).resolve().is_relative_to(release / "source"),
            "run the licensed gate from the exact same installed source tree")
    state = release / "state"
    token = (state / "mcp-token").read_text().strip()
    endpoint = f"http://127.0.0.1:{int(manifest['port'])}/mcp"

    fixture_path = args.fixture.resolve()
    require(not fixture_path.is_relative_to(root),
            "keep the independently prepared fixture outside the installation directory")
    raw = fixture_path.read_bytes()
    cases, tolerance = validate_fixture(json.loads(raw.decode("utf-8-sig")))
    same_run = {
        "commit": args.commit,
        "fixture_sha256": sha256(raw).hexdigest(),
        "release_path_sha256": sha256(os.fsencode(release)).hexdigest(),
    }
    previous = None
    if args.resume:
        previous = json.loads(args.resume.read_text(encoding="utf-8-sig"))
        require(previous["status"] == "LIVE_PASS_RESTART_PENDING"
                and all(previous[k] == v for k, v in same_run.items()),
                "restart evidence must belong to this commit, install, and fixture")
    async with connect(endpoint, token) as client:
        evidence = await gate(client, cases, tolerance, previous)
    print(json.dumps({**same_run, **evidence,
                      "status": "PASS" if previous else "LIVE_PASS_RESTART_PENDING"}, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install-root", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--resume", type=Path, help="first-pass JSON after restarting the same service")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
