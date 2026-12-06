# PowerFactory MCP

Browse DIgSILENT PowerFactory projects, inspect equipment, and run and compare load flows from your MCP client. The server runs on the Windows machine that has PowerFactory. Project data stays unchanged.

## Install on Windows

**Requirements:** Windows, a PowerFactory 2026 licence with Python API access, and [uv](https://docs.astral.sh/uv/getting-started/installation/) on your PATH.

1. Download `PowerFactoryMCP-windows` from a successful [Windows bundle build](https://github.com/bamiboy237/powerfactory-mcp/actions/workflows/windows-bundle.yml) and extract `PowerFactoryMCP-windows.zip`.
2. Close PowerFactory and double-click **Install-PowerFactoryMCP.cmd**. Setup checks the PowerFactory API and starts the local server. Connect your client below, then choose a project and study case.

<details>
<summary>Install directly from source instead</summary>

You also need Git for this route. In PowerShell:

```powershell
$setup = Join-Path $env:TEMP "powerfactory-mcp-bootstrap.ps1"
Invoke-WebRequest -UseBasicParsing "https://raw.githubusercontent.com/bamiboy237/powerfactory-mcp/main/scripts/bootstrap-windows.ps1" -OutFile $setup
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setup
```

</details>

## Connect a client

Use **Streamable HTTP** at `http://127.0.0.1:8787/mcp` on the Windows host, with `Authorization: Bearer <token>`. The default install includes a helper that checks the connection and passes the URL and token to a client process without printing the token:

```powershell
$connect = "$env:LOCALAPPDATA\PowerFactoryMCP\Connect-PowerFactoryMCP.ps1"
& $connect -CheckOnly
& $connect -Client opencode --standalone
```

If script execution is restricted, run the helper with `powershell.exe -NoProfile -ExecutionPolicy Bypass -File $connect` and the same arguments. Run the client on the same Windows machine as the server. See the [client setup guide](docs/clients.md) for OpenCode, Claude Code, Codex, and other clients.

## Try it

In your MCP client:

1. “List the PowerFactory projects I can access.”
2. “Show me the study cases in the project I picked.”
3. “Open this study case and run a load flow. Show the bus voltages and line loading.”

If a load flow does not converge or fails to capture results, the MCP reports an error, saves the run diagnostics, and returns no result snapshot. Use the returned run ID with `get_calculation_run` to inspect what happened.

Confirm the project and study case when prompted. Engineering tools use the returned `context_handle`. If another client switches cases, reopen your case to get a fresh handle.

The inventory covers areas, bus terminals, lines, loads, and two-winding transformers. Switches and three-winding transformers are outside the current topology coverage.

## If something doesn't work

| What you see | What to check |
| --- | --- |
| `uv is not available on PATH` | Run `winget install --id astral-sh.uv -e`, open a new terminal, and try setup again. |
| PowerFactory Python module not found | Use PowerFactory 2026 with Python support. For a custom install path, run the setup command with `-PowerFactoryPydPath "C:\...\PowerFactory 2026 SP1\Python\3.14\powerfactory.pyd"`. Use your actual path. |
| Acquisition or licence check fails | Close other PowerFactory windows and check that your licence includes Python API access. |
| The launcher says the MCP isn't responding | Run the launcher with `-CheckOnly`. If it still cannot connect, check the active release’s `state\powerfactory-agent.log` and [restart the server](docs/clients.md#restart-the-local-server). |

Installer failure reports: `%LOCALAPPDATA%\PowerFactoryMCP\failure-reports`. Share sanitized reports only. Do not share credentials, tokens, or customer models.

For contributors: [Windows release check](docs/friend-test.md) · [Roadmap](PRODUCT_ROADMAP.md)
