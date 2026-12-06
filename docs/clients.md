# Connect PowerFactory MCP

Install and check the server first. All clients connect to the same authenticated Streamable HTTP endpoint. No client is required at install time. These examples are for desktop or CLI clients running on the Windows host, not a cloud session.

## OpenCode 2

Merge this into your `opencode.jsonc` ([OpenCode MCP reference](https://opencode.ai/docs/mcp-servers/)):

```json
{
  "mcp": {
    "servers": {
      "powerfactory": {
        "type": "remote",
        "url": "{env:POWERFACTORY_AGENT_MCP_URL}",
        "oauth": false,
        "protocol": "legacy",
        "headers": {"Authorization": "Bearer {env:POWERFACTORY_AGENT_MCP_TOKEN}"}
      }
    }
  }
}
```

Use a standalone OpenCode process so an already-running OpenCode background service doesn't miss the injected environment. Start OpenCode from that project directory with `& $connect -Client opencode --standalone`. Open `/mcps` in that session and check that `powerfactory` is connected. OpenCode 2 loads MCP config asynchronously; a one-shot list on a cold service may return before the catalog is ready.

## Claude Code

Merge this into your project's `.mcp.json` ([Claude Code MCP reference](https://code.claude.com/docs/en/mcp)):

```json
{
  "mcpServers": {
    "powerfactory": {
      "type": "http",
      "url": "${POWERFACTORY_AGENT_MCP_URL}",
      "headers": {"Authorization": "Bearer ${POWERFACTORY_AGENT_MCP_TOKEN}"}
    }
  }
}
```

Start with `& $connect -Client claude`. Approve the project MCP configuration in Claude Code, then check `/mcp`.

## Codex CLI

Optional one-time registration, using the endpoint printed by `-CheckOnly`:

```powershell
codex mcp add powerfactory --url http://127.0.0.1:8787/mcp --bearer-token-env-var POWERFACTORY_AGENT_MCP_TOKEN
& $connect -Client codex
```

## Other clients

Choose **Streamable HTTP**, not SSE, and add the `Authorization: Bearer …` header. The active installation's `state\mcp-token` is a local secret. Prefer your client's secret store or its support for reading from the process environment. Do not paste the value into a shared config, logs, or chat.

`$connect` above is the installer-created helper, typically `"$env:LOCALAPPDATA\PowerFactoryMCP\Connect-PowerFactoryMCP.ps1"`. `-CheckOnly` returns the current URL, transport, and commit without displaying the token, starting a client, or opening PowerFactory. Use the URL printed by the helper if you changed the port.

A portable check connected OpenCode 2.4.5 and Claude Code 2.1.325 to the same authenticated MCP server on macOS, without access to PowerFactory. The licensed Windows release check is separate.

## Restart the local server

If the service is not running after a reboot, start the installed executable in a separate PowerShell window. This uses the same local state and does not reinstall the package:

```powershell
$active = Get-Content "$env:LOCALAPPDATA\PowerFactoryMCP\active.json" -Raw | ConvertFrom-Json
& (Join-Path $active.release_path "source\.venv\Scripts\powerfactory-agent.exe") serve --config (Join-Path $active.release_path "state\powerfactory-agent.json")
```

Run `-CheckOnly` from another window. Keep the server window open while using the clients. Do not start a second copy when an instance is already responding.

An upgrade carries forward the prior token, SQLite results, and context history before the candidate takes over. Keep the same port to keep an existing client connection working. If promotion fails, the prior release retains its original state.
