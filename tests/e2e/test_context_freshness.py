"""MCP-to-native-boundary tests; does not claim licensed PowerFactory verification."""

from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

from starlette.testclient import TestClient

from powerfactory_agent.gateway import native_powerfactory2026
from powerfactory_agent.mcp.configuration import configure_probe, create_installation, load_installation
from powerfactory_agent.mcp.server import build_asgi_app
from powerfactory_agent.serialization import canonical_digest


class NativeObject:
    def __init__(self, name, class_name, path="", children=()):
        self.loc_name = name
        self.class_name = class_name
        self.path = f"{path}/{name}.{class_name}"
        self.children = list(children)
        self.on_activate = None

    def GetClassName(self):
        return self.class_name

    def GetFullName(self):
        return self.path

    def GetContents(self, mask, recursive):
        del recursive
        return [obj for obj in self.children if obj.class_name == mask.removeprefix("*.")]

    def GetAttribute(self, name):
        return {"loc_name": self.loc_name, "uknom": 110, "outserv": 0}[name]

    def GetAttributeUnit(self, name):
        assert name == "uknom"
        return "kV"

    def Activate(self):
        if self.on_activate is not None:
            self.on_activate()
        return 0


class NativeBoundary:
    def __init__(self):
        key = uuid4().hex[:12]
        self.project = NativeObject(f"Project {key}", "IntPrj")
        self.study = NativeObject("Case", "IntCase", self.project.path)
        self.grid = NativeObject("Grid", "ElmNet", self.project.path)
        self.project.children.append(self.study)
        self.user = NativeObject("Tester", "IntUser", children=[self.project])
        self.terminal = NativeObject("Before", "ElmTerm", self.grid.path)
        self.active = self.study
        self.study.on_activate = lambda: setattr(self, "active", self.study)

    def GetCurrentUser(self):
        return self.user

    def GetActiveProject(self):
        return self.project

    def GetActiveStudyCase(self):
        return self.active

    def GetActiveScenario(self):
        return None

    def GetActiveStages(self):
        return []

    def GetCalcRelevantObjects(self, mask, include_out_of_service):
        del include_out_of_service
        return [obj for obj in (self.grid, self.terminal) if obj.class_name == mask.removeprefix("*.")]


@contextmanager
def mcp_session(installation, *, client=None):
    token = installation.token_file.read_text().strip()
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
    }

    def invoke(method, *, params, notice=False):
        request = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notice:
            request["id"] = 1
        response = client.post("/mcp", headers=headers, json=request)
        assert response.status_code == (202 if notice else 200), response.text
        return response

    if client is None:
        with TestClient(build_asgi_app(installation), base_url=installation.endpoint_url.removesuffix("/mcp")) as owned_client:
            with mcp_session(installation, client=owned_client) as call:
                yield call
        return

    initialized = invoke("initialize", params={
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "independent-e2e", "version": "1"},
    })
    headers["Mcp-Session-Id"] = initialized.headers["Mcp-Session-Id"]
    invoke("notifications/initialized", params={}, notice=True)

    def call(name, **arguments):
        response = invoke("tools/call", params={"name": name, "arguments": arguments}).json()
        result = response["result"]
        return result.get("structuredContent", result)

    yield call


def configure(state, pyd, ini=None, *, profile=None):
    path = state / "powerfactory-agent.json"
    configure_probe(path, {
        "pyd_path": str(pyd),
        "python_version": "3.12",
        "session_ownership": "attached",
        "ini_path": None if ini is None else str(ini),
        "user_profile_env_var": profile,
    })
    return load_installation(path)


def admit(call, *, study_index=0):
    project = call("open_project_context")["candidates"]["projects"][0]["full_name"]
    study = call("open_project_context", project_selector=project)["candidates"]["study_cases"][study_index]["full_name"]
    selection = call("open_project_context", project_selector=project, study_case=study, confirmed=True)
    assert selection["status"] == "OK", selection
    return selection


def contextual(call, admitted):
    def run(name, **arguments):
        return call(name, context_handle=admitted["context_handle"], **arguments)

    return run


def test_mcp_refresh_and_reconnect_reextract_existing_context(tmp_path, monkeypatch):
    boundary = NativeBoundary()
    monkeypatch.setattr(native_powerfactory2026, "_load_powerfactory_module", lambda _: SimpleNamespace(
        GetApplicationExt=lambda *_: boundary,
    ))
    state = tmp_path / "agent"
    pyd = tmp_path / "powerfactory.pyd"
    pyd.touch()
    create_installation(state)
    installation = configure(state, pyd)
    names = lambda response: [asset["display_name"] for asset in response["components"]]

    with mcp_session(installation) as call:
        selection = admit(call)
        call = contextual(call, selection)
        legacy_key = canonical_digest({
            "adapter": "powerfactory2026/0.1.0-unvalidated",
            "project": boundary.project.path,
            "study_case": boundary.study.path,
            "scenario": None,
            "variant_stages": (),
            "active_grid_keys": (boundary.grid.path,),
        }, kind="configuration-key")
        assert selection["context"]["configuration_key"]["value"] == legacy_key
        original = call("get_model_graph_summary")
        assert names(call("list_components", asset_kind="terminal")) == ["Before"]
        boundary.terminal = NativeObject("Refreshed", "ElmTerm", boundary.grid.path)
        refreshed = call("refresh_model_graph")
        assert refreshed["model_context_id"] == original["model_context_id"]
        assert refreshed["extraction_revision"] == original["extraction_revision"] + 1
        assert names(call("list_components", asset_kind="terminal")) == ["Refreshed"]

    boundary.terminal = NativeObject("After restart", "ElmTerm", boundary.grid.path)
    with mcp_session(installation) as call:
        call = contextual(call, admit(call))
        reopened = call("get_model_graph_summary")
        assert reopened["model_context_id"] == original["model_context_id"]
        assert reopened["extraction_revision"] == refreshed["extraction_revision"] + 1
        assert names(call("list_components", asset_kind="terminal")) == ["After restart"]
        # A native case change must not be represented as a refresh of the admitted case.
        boundary.active = NativeObject("Elsewhere", "IntCase", boundary.project.path)
        assert call("refresh_model_graph")["error"]["code"] == "CONTEXT_CHANGED"
        assert call("list_components", asset_kind="terminal")["error"]["code"] == "CONTEXT_REQUIRED"


def test_mcp_separates_identical_project_names_across_ini_and_profiles(tmp_path, monkeypatch):
    boundary = NativeBoundary()
    acquired = []

    def execute(profile, _password, ini):
        acquired.append((profile, ini))
        return boundary

    monkeypatch.setattr(native_powerfactory2026, "_load_powerfactory_module", lambda _: SimpleNamespace(
        GetApplicationExt=execute,
    ))
    state = tmp_path / "agent"
    pyd = tmp_path / "powerfactory.pyd"
    pyd.touch()
    create_installation(state)
    keys = []
    context_ids = []
    for ini_name, profile in (("first.ini", "one"), ("second.ini", "one"), ("second.ini", "two")):
        ini = tmp_path / ini_name
        ini.touch()
        monkeypatch.setenv("POWERFACTORY_E2E_PROFILE", profile)
        with mcp_session(configure(state, pyd, ini, profile="POWERFACTORY_E2E_PROFILE")) as call:
            admission = admit(call)
            key = admission["context"]["configuration_key"]["value"]
            assert profile not in key.split(":")[:-1]
            keys.append(key)
            context_ids.append(contextual(call, admission)("get_model_graph_summary")["model_context_id"])

    assert len(set(keys)) == len(set(context_ids)) == 3
    assert [item[0] for item in acquired] == ["one", "one", "two"]
    assert acquired[0][1] != acquired[1][1] == acquired[2][1]


def test_independent_mcp_clients_cannot_silently_inherit_a_switched_case(tmp_path, monkeypatch):
    boundary = NativeBoundary()
    second_case = NativeObject("Other case", "IntCase", boundary.project.path)
    second_case.on_activate = lambda: setattr(boundary, "active", second_case)
    boundary.project.children.append(second_case)
    monkeypatch.setattr(native_powerfactory2026, "_load_powerfactory_module", lambda _: SimpleNamespace(
        GetApplicationExt=lambda *_: boundary,
    ))
    state = tmp_path / "agent"
    pyd = tmp_path / "powerfactory.pyd"
    pyd.touch()
    create_installation(state)
    installation = configure(state, pyd)

    with TestClient(build_asgi_app(installation), base_url=installation.endpoint_url.removesuffix("/mcp")) as client:
        with mcp_session(installation, client=client) as first, mcp_session(installation, client=client) as second:
            first_selection = admit(first)
            first_context = contextual(first, first_selection)
            assert first_context("get_model_graph_summary")["status"] == "OK"
            assert second("get_model_graph_summary")["isError"]
            assert "context_handle" not in second("get_session_status")

            second_selection = admit(second, study_index=1)
            assert first_context("get_model_graph_summary")["error"]["code"] == "CONTEXT_CHANGED"
            assert contextual(second, second_selection)("get_model_graph_summary")["status"] == "OK"

            reopened = admit(first)
            assert reopened["context_handle"] != first_selection["context_handle"]
            assert not (state / "context-history.jsonl").exists()
            assert first_context("get_model_graph_summary")["error"]["code"] == "CONTEXT_CHANGED"
            assert contextual(first, reopened)("get_model_graph_summary")["status"] == "OK"

def test_mcp_load_flow_reports_success_only_with_a_snapshot(tmp_path, monkeypatch):
    boundary = NativeBoundary()
    command = NativeObject("Load Flow", "ComLdf", boundary.study.path)
    command.Execute = lambda: 0
    boundary.study.children.append(command)
    boundary.terminal.GetAttribute = lambda name: {"loc_name": "Before", "uknom": 110, "outserv": 0, "m:u": 1}[name]
    boundary.terminal.GetAttributeUnit = lambda name: {"uknom": "kV", "m:u": "p.u."}[name]
    monkeypatch.setattr(native_powerfactory2026, "_load_powerfactory_module", lambda _: SimpleNamespace(
        GetApplicationExt=lambda *_: boundary,
    ))
    state = tmp_path / "agent"
    pyd = tmp_path / "powerfactory.pyd"
    pyd.touch()
    create_installation(state)
    installation = configure(state, pyd)
    failed_runs = []

    with mcp_session(installation) as call:
        run_tool = contextual(call, admit(call))
        success = run_tool("run_validated_load_flow", idempotency_key="converged")
        assert success["status"] == "OK", success
        assert success["metrics_captured"] == 1
        assert success["calculation_run"]["result_snapshot_id"]
        command.Execute = lambda: 1
        for convergence, code in (
            ("not_converged", "LOAD_FLOW_NOT_CONVERGED"),
            ("failed", "LOAD_FLOW_FAILED"),
        ):
            result = run_tool("run_validated_load_flow", idempotency_key=convergence)
            assert result["status"] == "ERROR", result
            assert result["error"]["code"] == code, result
            assert result["metrics_captured"] == 0
            run = result["calculation_run"]
            assert run["convergence_state"] == convergence
            assert run["result_snapshot_id"] is None
            assert run["diagnostic_messages"] or run["log_references"]
            failed_runs.append(run)
            if convergence == "not_converged":
                boundary.study.children.remove(command)

    with mcp_session(installation) as call:
        run_tool = contextual(call, admit(call))
        for run in failed_runs:
            readback = run_tool("get_calculation_run", run_id=run["run_id"])
            assert readback["status"] == "OK", readback
            assert readback["calculation_run"] == run
            assert "result_snapshot" not in readback
