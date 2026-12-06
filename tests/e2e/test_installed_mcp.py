"""Portable smoke gate for the installed CLI and real MCP HTTP protocol."""

import asyncio
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time

import httpx

from .wire import call, connect


def test_installed_cli_starts_authenticated_mcp_without_powerfactory(tmp_path):
    cli = os.environ.get("PF_AGENT_TEST_CLI") or shutil.which("powerfactory-agent")
    assert cli, "install powerfactory-agent before running the portable E2E gate"

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    state = tmp_path / "clean install state"
    initialized = subprocess.run(
        [cli, "init", "--state-dir", str(state), "--port", str(port)],
        cwd=tmp_path, check=True, capture_output=True, text=True, timeout=15,
    )
    installation = json.loads(initialized.stdout)
    endpoint = installation["endpoint"]
    token = (state / "mcp-token").read_text().strip()

    log = tmp_path / "server.log"
    with log.open("wb") as output:
        process = subprocess.Popen(
            [cli, "serve", "--config", installation["config"]],
            cwd=tmp_path, stdout=output, stderr=subprocess.STDOUT,
        )
        try:
            _wait_for_listener(process, port, log)
            with httpx.Client(trust_env=False, timeout=5) as http:
                for headers in ({}, {"Authorization": "Bearer invalid"}):
                    response = http.post(endpoint, headers=headers)
                    assert response.status_code == 401
                    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
                response = http.post(endpoint, headers={
                    "Authorization": f"Bearer {token}",
                    "Origin": "https://untrusted.example",
                })
                assert response.status_code == 403
                assert response.json()["error"]["code"] == "ORIGIN_REJECTED"

            asyncio.run(_check_mcp(endpoint, token))
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)


def _wait_for_listener(process, port, log: Path):
    deadline = time.monotonic() + 15
    while process.poll() is None and time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise AssertionError(f"MCP did not start: {log.read_text(errors='replace')}")


async def _check_mcp(endpoint, token):
    async with connect(endpoint, token) as client:
        tools = await client.list_tools()
        status = await call(client, "get_session_status")
        names = {tool.name for tool in tools.tools}
        assert {
            "open_project_context", "get_model_context", "list_components",
            "get_asset_context", "run_validated_load_flow", "get_calculation_run",
            "compare_results",
        } <= names
        assert set(status["registered_tools"]) == names
        assert status["service"] == "powerfactory-agent"
        assert status["context_state"] == "CONTEXT_REQUIRED"
        assert status["powerfactory_probe_configured"] is False

        for name, arguments in (
            ("get_model_context", {}),
            ("run_validated_load_flow", {"idempotency_key": "no-context"}),
        ):
            blocked = await call(client, name, context_handle="unselected", **arguments)
            assert blocked["error"] == {
                "code": "CONTEXT_REQUIRED",
                "message": "Choose a PowerFactory project and study case first.",
            }
        discovery = await call(client, "open_project_context")
        assert discovery["status"] == "ERROR"
        assert "error" in discovery and not discovery.get("candidates"), discovery
        assert "diagnostic" not in discovery
        assert (await call(client, "get_session_status"))["active_context"] is None
