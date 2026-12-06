# PowerFactory MCP

Let a desktop AI client browse your DIgSILENT PowerFactory projects, inspect equipment, and run and compare load flows. The MCP uses PowerFactory on your Windows machine. It doesn't edit your model or substitute sample data if PowerFactory can't start.

## Install on Windows

You need **PowerFactory 2026 with Python API access and a valid licence** and [uv](https://docs.astral.sh/uv/getting-started/installation/) on your PATH. The Windows bundle doesn't need Git, a separate Python install, or any AI client.

1. Download the `PowerFactoryMCP-windows` artifact from a successful run of the [Windows bundle workflow](https://github.com/bamiboy237/powerfactory-mcp/actions/workflows/windows-bundle.yml). Extract the ZIP inside it. If you have the bundle ZIP directly, extract it once.
2. Close PowerFactory and double-click **Install-PowerFactoryMCP.cmd**. Setup verifies the native API and starts the authenticated local server. It does not change your client settings or select a project.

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

If script execution is restricted, run the helper with `powershell.exe -NoProfile -ExecutionPolicy Bypass -File $connect` and the same arguments. Use only your local Windows machine; the server is not a cloud endpoint. The helper does not edit configuration files. For client setup, use the matching [connection example](docs/clients.md) for OpenCode, Claude Code, Codex, or a generic MCP client.

## Try it

In your MCP client:

1. “List the PowerFactory projects I can access.”
2. “Show me the study cases in the project I picked.”
3. “Open this study case and run a load flow. Show the bus voltages and line loading.”

If a load flow does not converge or fails to capture results, the MCP reports an error, saves the run diagnostics, and returns no result snapshot. Use the returned run ID with `get_calculation_run` to inspect what happened.

The installer doesn't select a project. The MCP asks you to confirm a project and case before opening them. Tool callers pass the returned `context_handle` to engineering tools. If another client switches cases, the old handle stops working instead of silently pointing at its case. The current equipment inventory covers areas, bus terminals, lines, loads, and two-winding transformers. The topology graph is partial: it doesn't model switches or three-winding transformers yet.

## If something doesn't work

| What you see | What to check |
| --- | --- |
| `uv is not available on PATH` | Run `winget install --id astral-sh.uv -e`, open a new terminal, and try setup again. |
| PowerFactory Python module not found | Use PowerFactory 2026 with Python support. For a custom install path, run the setup command with `-PowerFactoryPydPath "C:\...\PowerFactory 2026 SP1\Python\3.14\powerfactory.pyd"`. Use your actual path. |
| Acquisition or licence check fails | Close any other PowerFactory window and check that your licence includes Python API access. The installer does not continue with a simulator. |
| The launcher says the MCP isn't responding | Run the same launcher with `-CheckOnly` for the endpoint and installed commit when it is reachable. For an unreachable service, check the active release's `state\powerfactory-agent.log`. After a reboot or crash, [start the installed service](docs/clients.md#restart-the-local-server). |

Installer failure reports: `%LOCALAPPDATA%\PowerFactoryMCP\failure-reports`. Share sanitized reports only. Do not share credentials, tokens, or customer models.

For contributors: [Windows release check](docs/friend-test.md) · [Roadmap](PRODUCT_ROADMAP.md)
