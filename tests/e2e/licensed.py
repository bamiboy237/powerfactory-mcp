"""Operator-run acceptance gate against the installed, licensed Windows service."""

import argparse
import asyncio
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


async def discover(client, key, **arguments):
    found = {}
    offset = 0
    for _ in range(30):
        result = await call(client, "open_project_context", offset=offset, limit=5, **arguments)
        candidates = result.get("candidates", {})
        require(candidates.get("status") == "PASS", f"{key}: discovery failed")
        for item in candidates[key]:
            found.setdefault(item["name"], set()).add(item["full_name"])
        next_offset = candidates.get("next_offset")
        if next_offset is None:
            return found
        require(next_offset > offset, f"{key}: discovery cursor did not advance")
        offset = next_offset
    raise AssertionError(f"{key}: exceeded the test profile discovery bound")


def select(items, name):
    matches = items.get(name, ())
    require(len(matches) == 1, "expected one exact candidate by fixture name")
    selector = next(iter(matches))
    require(isinstance(selector, str) and bool(selector), "discovery did not return an exact selector")
    return selector


async def run_case(client, project, case, fixture, tolerance):
    await ok(client, "open_project_context", project_selector=project, study_case=case, confirmed=True)
    context = (await ok(client, "get_model_context"))["context"]
    cursor, seen, by_name = None, set(), {}
    for _ in range(30):
        page = await ok(client, "list_components", asset_kind="terminal", limit=5, cursor=cursor)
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
    await ok(client, "get_asset_context", product_identity=asset_id)

    run = await ok(client, "run_validated_load_flow", idempotency_key=str(uuid4()))
    require(run["evidence"] == "real-powerfactory-calculation" and not run["metrics_truncated"],
            "fixture calculation did not capture all metrics")
    run = run["calculation_run"]
    require(run["convergence_state"] == "converged", "PowerFactory did not converge")
    require(run["configuration_key"] == context["configuration_key"], "calculation used the wrong case")
    snapshot = (await ok(client, "get_calculation_run", run_id=run["run_id"]))["result_snapshot"]
    require(snapshot["snapshot_id"] == run["result_snapshot_id"]
            and snapshot["run_id"] == run["run_id"]
            and snapshot["configuration_key"] == run["configuration_key"], "wrong persisted snapshot")
    metrics = [m for m in snapshot["metrics"]
               if m["definition"]["asset_identity"]["value"] == asset_id
               and m["definition"]["metric_kind"] == "bus_voltage"]
    require(len(metrics) == 1 and metrics[0]["status"] == "available", "missing native voltage")
    quantity = metrics[0]["normalized"]
    observed = Decimal(quantity["value"])
    require(quantity["unit"] == "p.u." and observed.is_finite()
            and abs(observed - Decimal(fixture["voltage_pu"])) <= tolerance,
            "voltage disagrees with independently recorded PowerFactory result")
    return run["configuration_key"], run["run_id"], snapshot["snapshot_id"]


async def gate(client, fixtures, tolerance, previous):
    status = await call(client, "get_session_status")
    require(status["powerfactory_probe_configured"]
            and status["context_state"] == "CONTEXT_REQUIRED", "MCP must start unselected and configured")
    pid = status["mcp_process"]["pid"]
    if previous:
        require(pid != previous["pid"], "MCP process did not restart")
    projects = await discover(client, "projects")

    selectors = []
    for fixture in fixtures:
        project = select(projects, fixture["project"])
        cases = await discover(client, "study_cases", project_selector=project)
        if "old_case" in fixture:
            require(fixture["old_case"] not in cases, "discovery returned an outdated case name")
        selectors.append((project, select(cases, fixture["case"]), fixture))

    a = await run_case(client, *selectors[0], tolerance)
    b = await run_case(client, *selectors[1], tolerance)
    require(a[0] != b[0], "two projects share a configuration key")
    cross = await call(client, "compare_results", baseline_snapshot_id=a[2], candidate_snapshot_id=b[2])
    require(cross.get("status") == "ERROR", "cross-project comparison did not fail closed")
    again = await run_case(client, *selectors[0], tolerance)
    require(again[0] == a[0], "returning to the first project changed its configuration key")
    require(len({a[1], b[1], again[1]}) == 3, "distinct live calculations did not create distinct runs")

    baseline = previous["first_snapshot_id"] if previous else a[2]
    if previous:
        persisted = await ok(client, "get_calculation_run", run_id=previous["first_run_id"])
        require(persisted["result_snapshot"]["snapshot_id"] == baseline
                and persisted["result_snapshot"]["configuration_key"] == a[0],
                "first-run evidence did not survive the restart")
    comparison = (await ok(client, "compare_results", baseline_snapshot_id=baseline,
                           candidate_snapshot_id=again[2]))["comparison"]
    require(comparison["comparable_metric_count"] > 0, "same-case results have no comparable metrics")
    return {"pid": pid, "first_run_id": a[1], "first_snapshot_id": a[2]}


async def run(args):
    require(os.name == "nt", "licensed acceptance requires Windows; use the portable gate elsewhere")
    require(re.fullmatch(r"[0-9a-f]{40}", args.commit), "provide an exact Git SHA")
    root = args.install_root.resolve()
    manifest = json.loads((root / "active.json").read_text(encoding="utf-8-sig"))
    release = Path(manifest["release_path"]).resolve()
    require(release.is_relative_to(root) and release != root, "invalid active release directory")
    require(manifest["commit"] == args.commit, "installed release is not the requested SHA")
    actual = subprocess.check_output(["git", "-C", str(release / "source"), "rev-parse", "HEAD"],
                                     text=True, timeout=10).strip()
    require(actual == args.commit, "installed source commit does not match the release manifest")
    require(Path(__file__).resolve().is_relative_to(release / "source"),
            "run the licensed gate from the exact same installed source tree")
    state = release / "state"
    token = (state / "mcp-token").read_text().strip()
    endpoint = f"http://127.0.0.1:{int(manifest['port'])}/mcp"

    raw = args.fixture.read_bytes()
    fixture = json.loads(raw.decode("utf-8-sig"))
    cases = fixture["cases"]
    tolerance = Decimal(fixture["tolerance_pu"])
    require(len(cases) == 2 and cases[0]["project"] != cases[1]["project"],
            "provide two distinct independent PowerFactory projects")
    require(any(case.get("old_case") and case["old_case"] != case["case"] for case in cases),
            "rename one test study case before discovery")
    expected = [Decimal(case["voltage_pu"]) for case in cases]
    require(tolerance.is_finite() and 0 < tolerance <= Decimal("0.005")
            and all(value.is_finite() and value > 0 for value in expected)
            and abs(expected[0] - expected[1]) > 2 * tolerance,
            "fixture voltages must be distinguishable within tolerance")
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
