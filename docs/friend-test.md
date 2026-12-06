# Licensed Windows release check

Run this against the exact ZIP proposed for release, not a developer checkout. The GitHub Actions build and PowerShell tests do not have a PowerFactory licence and cannot substitute for this check.

## Test machine

- A clean Windows user account without a previous PowerFactory MCP install. Keep Git and client CLIs off PATH to verify package setup is independent.
- A licensed PowerFactory 2026 installation with the Python API. Record the PowerFactory service pack, Python ABI, and architecture.
- Two permitted, non-confidential projects with identifiable assets and study cases; use one the implementation was not written against. Open the cases directly in PowerFactory first and record a known bus voltage and line loading for each.

## Walk through the installed product

1. Extract the ZIP, run `Install-PowerFactoryMCP.cmd`, and copy the installed commit from `%LOCALAPPDATA%\PowerFactoryMCP\active.json`. It must match the package's `powerfactory-mcp-release.json`. Record install time and any unexpected manual setup.
2. Run `Connect-PowerFactoryMCP.ps1 -CheckOnly`, then connect OpenCode and Claude Code in turn using [the client setup guide](clients.md). Record client versions. Do not use one client's output as evidence for another. Check `get_session_status` reports `CONTEXT_REQUIRED`; nothing should be selected automatically. Call `open_project_context({})` and verify live project discovery, then verify study-case listing and explicit confirmation.
3. Open each case in turn. Verify `get_model_context`, list terminals and lines with `list_components`, and look up one returned ID via `get_asset_context`. Verify returned asset identity belongs to the selected project.
4. Run `run_validated_load_flow` with a fresh idempotency key in each case. Compare the selected numeric results against PowerFactory's own output to its displayed precision. Read the runs back and verify previously saved results aren't attributed to the other project. Check graph output reports gaps rather than claiming complete topology.
5. In a disposable test account with no prior release, repeat setup with an invalid PowerFactory module path or unavailable licence. It must stop without promoting the release or providing simulated results.

Report installation and licensed validation separately. Include the short tool transcript, native reference measurements, and commit. Redact model details and local paths before sharing logs; never send the MCP token, licence material, or customer models. Record failures as failures, not a successful demo with a different fixture.
