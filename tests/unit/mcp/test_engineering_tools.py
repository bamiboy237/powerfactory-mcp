from __future__ import annotations

import asyncio
from pathlib import Path
import tempfile

from powerfactory_agent.mcp.configuration import create_installation
from powerfactory_agent.mcp.server import create_server


class RecordingEngineeringRuntime:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []

    def _call(self, name: str, **values: object) -> dict[str, object]:
        self.calls.append((name, values))
        return {"operation": name, **values}

    def get_model_context(self):
        return self._call("get_model_context")

    def activate_context(self, **values):
        return self._call("activate_context", **values)

    def list_components(self, **values):
        return self._call("list_components", **values)

    def get_asset_context(self, **values):
        return self._call("get_asset_context", **values)

    def run_validated_load_flow(self, **values):
        return self._call("run_validated_load_flow", **values)

    def get_calculation_run(self, **values):
        return self._call("get_calculation_run", **values)

    def compare_results(self, **values):
        return self._call("compare_results", **values)

    def refresh_model_graph(self):
        return self._call("refresh_model_graph")

    def get_model_graph_summary(self):
        return self._call("get_model_graph_summary")

    def query_model_graph(self, **values):
        return self._call("query_model_graph", **values)

    def close(self) -> None:
        self.calls.append(("close", {}))


class FailingEngineeringRuntime(RecordingEngineeringRuntime):
    def get_model_context(self):
        raise RuntimeError("native exception text must not reach the client")


def test_engineering_tool_catalog_is_registered_without_eager_runtime_start() -> None:
    with tempfile.TemporaryDirectory() as directory:
        installation = create_installation(Path(directory) / "agent")
        starts: list[RecordingEngineeringRuntime] = []
        server = create_server(
            installation,
            runtime_factory=lambda _: starts.append(RecordingEngineeringRuntime()) or starts[-1],
        )

        names = {tool.name for tool in asyncio.run(server.list_tools())}

        assert {
            "get_model_context",
            "list_components",
            "get_asset_context",
            "run_validated_load_flow",
            "get_calculation_run",
            "compare_results",
            "refresh_model_graph",
            "get_model_graph_summary",
            "query_model_graph",
            "open_project_context",
        } <= names
        assert starts == []


def test_contextual_tools_do_not_start_powerfactory_before_explicit_context_admission() -> None:
    with tempfile.TemporaryDirectory() as directory:
        installation = create_installation(Path(directory) / "agent")
        runtime = RecordingEngineeringRuntime()
        starts = 0

        def factory(_):
            nonlocal starts
            starts += 1
            return runtime

        server = create_server(
            installation,
            runtime_factory=factory,
            context_discovery=lambda _, project: {
                "status": "PASS",
                "projects": [{"name": project or "Project A"}],
                "study_cases": [{"name": "Case A"}] if project else [],
            },
        )

        blocked = asyncio.run(
            server.call_tool("list_components", {"context_handle": "unadmitted", "asset_kind": "line", "limit": 20})
        )[1]
        assert blocked["error"]["code"] == "CONTEXT_REQUIRED"
        assert starts == 0

        choices = asyncio.run(server.call_tool("open_project_context", {}))[1]
        assert choices["status"] == "CONTEXT_REQUIRED"
        assert choices["candidates"]["projects"] == [{"name": "Project A"}]

        confirmation = asyncio.run(
            server.call_tool(
                "open_project_context",
                {"project_selector": "Project A", "study_case": "Case A"},
            )
        )[1]
        assert confirmation["status"] == "CONFIRMATION_REQUIRED"
        assert starts == 0

        admitted = asyncio.run(
            server.call_tool(
                "open_project_context",
                {
                    "project_selector": "Project A",
                    "study_case": "Case A",
                    "confirmed": True,
                },
            )
        )[1]
        assert admitted["operation"] == "activate_context"
        assert starts == 1

        asyncio.run(
            server.call_tool(
                "list_components",
                {"context_handle": admitted["context_handle"], "asset_kind": "line", "limit": 20, "cursor": None},
            )
        )
        asyncio.run(
            server.call_tool(
                "query_model_graph",
                {
                    "context_handle": admitted["context_handle"],
                    "query_kind": "components",
                    "model_context_id": "10000000-0000-4000-8000-000000000001",
                    "extraction_revision": 1,
                    "limit": 25,
                    "center_identity": None,
                    "source_identity": None,
                    "target_identity": None,
                    "hops": 1,
                },
            )
        )

        assert starts == 1
        assert runtime.calls == [
            (
                "activate_context",
                {"project_selector": "Project A", "study_case": "Case A"},
            ),
            ("list_components", {"asset_kind": "line", "limit": 20, "cursor": None}),
            (
                "query_model_graph",
                {
                    "query_kind": "components",
                    "model_context_id": "10000000-0000-4000-8000-000000000001",
                    "extraction_revision": 1,
                    "limit": 25,
                    "center_identity": None,
                    "source_identity": None,
                    "target_identity": None,
                    "hops": 1,
                },
            ),
        ]


def test_disposable_legacy_tools_are_not_allowed_to_start_a_second_engine() -> None:
    with tempfile.TemporaryDirectory() as directory:
        installation = create_installation(Path(directory) / "agent")
        server = create_server(installation)

        inspection = asyncio.run(server.call_tool("inspect_active_project", {}))[1]
        connectivity = asyncio.run(
            server.call_tool("run_powerfactory_connectivity_probe", {"repeat": 2})
        )[1]

        assert inspection["error"]["code"] == "ENGINE_OPERATION_UNAVAILABLE"
        assert connectivity["error"]["code"] == "ENGINE_OPERATION_UNAVAILABLE"


def test_component_request_rejection_does_not_start_the_native_runtime() -> None:
    with tempfile.TemporaryDirectory() as directory:
        installation = create_installation(Path(directory) / "agent")
        starts = 0
        runtime = RecordingEngineeringRuntime()

        def factory(_):
            nonlocal starts
            starts += 1
            return runtime

        server = create_server(installation, runtime_factory=factory)

        blocked = asyncio.run(
            server.call_tool("list_components", {"context_handle": "unadmitted", "asset_kind": "generator", "limit": 50})
        )[1]
        assert blocked["error"]["code"] == "CONTEXT_REQUIRED"
        assert starts == 0

        admitted = asyncio.run(
            server.call_tool(
                "open_project_context",
                {
                    "project_selector": "Project A",
                    "study_case": "Case A",
                    "confirmed": True,
                },
            )
        )[1]
        context_handle = admitted["context_handle"]

        unsupported = asyncio.run(
            server.call_tool("list_components", {"context_handle": context_handle, "asset_kind": "generator", "limit": 50})
        )[1]
        invalid_limit = asyncio.run(
            server.call_tool("list_components", {"context_handle": context_handle, "asset_kind": "terminal", "limit": 10_000})
        )[1]

        assert starts == 1
        assert unsupported["error"]["code"] == "INVALID_ARGUMENT"
        assert invalid_limit["error"]["code"] == "INVALID_ARGUMENT"
        assert runtime.calls == [
            ("activate_context", {"project_selector": "Project A", "study_case": "Case A"})
        ]


def test_runtime_tool_failure_returns_a_safe_error_and_keeps_tools_available() -> None:
    with tempfile.TemporaryDirectory() as directory:
        installation = create_installation(Path(directory) / "agent")
        starts = 0

        def factory(_):
            nonlocal starts
            starts += 1
            return FailingEngineeringRuntime()

        server = create_server(installation, runtime_factory=factory)

        failed = asyncio.run(server.call_tool("get_model_context", {"context_handle": "unadmitted"}))[1]
        status = asyncio.run(server.call_tool("get_session_status", {}))[1]

        assert failed["status"] == "ERROR"
        assert failed["error"]["code"] == "CONTEXT_REQUIRED"
        assert starts == 0
        assert status["service"] == "powerfactory-agent"
        assert status["admitted_component_asset_kinds"] == [
            "area",
            "terminal",
            "line",
            "load",
            "transformer",
        ]
