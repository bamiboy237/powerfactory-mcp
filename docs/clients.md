# Connect PowerFactory MCP

After setup, run these commands in PowerShell on the Windows machine that runs PowerFactory:

```powershell
$connect = "$env:LOCALAPPDATA\PowerFactoryMCP\Connect-PowerFactoryMCP.ps1"
& $connect -CheckOnly
```

`-CheckOnly` prints the URL, transport, and installed commit. The examples below use that same server.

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

From the project folder, run `& $connect -Client opencode --standalone` so OpenCode starts with the connection variables. Open `/mcps` and check that `powerfactory` is connected. If it’s missing on startup, give OpenCode a moment to load its MCP config.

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

Choose **Streamable HTTP**, enter the URL from `-CheckOnly`, and add the `Authorization: Bearer …` header. Read the token from the active release’s `state\mcp-token` and keep it in your client’s secret store or process environment.

## Restart the local server

To restart the server with its saved state, run:

```powershell
$active = Get-Content "$env:LOCALAPPDATA\PowerFactoryMCP\active.json" -Raw | ConvertFrom-Json
& (Join-Path $active.release_path "source\.venv\Scripts\powerfactory-agent.exe") serve --config (Join-Path $active.release_path "state\powerfactory-agent.json")
```

Keep that window open. Run `-CheckOnly` from another window before connecting your client.

An upgrade carries forward the prior token, SQLite results, and context history before the candidate takes over. Keep the same port to keep an existing client connection working. If promotion fails, the prior release retains its original state.
