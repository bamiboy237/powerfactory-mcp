# Licensed Windows release check

Install the candidate ZIP on a licensed PowerFactory machine and compare the MCP results with readings from PowerFactory itself.

## Test machine

- A clean Windows user account without a previous PowerFactory MCP install. Keep Git and client CLIs off PATH to verify package setup is independent.
- A licensed PowerFactory 2026 installation with the Python API. Record the PowerFactory service pack, Python ABI, and architecture.
- Two permitted, non-confidential projects with identifiable assets and study cases. Choose at least one fresh project. Open the cases directly in PowerFactory first and record a known bus voltage and line loading for each.

## Walk through the installed product

1. Extract the ZIP, run `Install-PowerFactoryMCP.cmd`, and copy the installed commit from `%LOCALAPPDATA%\PowerFactoryMCP\active.json`. It must match the package's `powerfactory-mcp-release.json`. Record install time and any unexpected manual setup.
2. Run `Connect-PowerFactoryMCP.ps1 -CheckOnly`, then connect OpenCode and Claude Code in turn using [the client setup guide](clients.md). Record each client’s version and result. Check that `get_session_status` returns `CONTEXT_REQUIRED` in `context_state`. Call `open_project_context` with no arguments to list projects, then select one and list its study cases. Confirm the intended case before opening it.
3. Open each case in turn. Verify `get_model_context`, list terminals and lines with `list_components`, and look up one returned ID via `get_asset_context`. Verify returned asset identity belongs to the selected project.
4. Run `run_validated_load_flow` with a fresh idempotency key in each case. Compare the selected numeric results against PowerFactory's own output to its displayed precision. Read each run back in its original case. Switch projects and check that the old run is unavailable there. Check that the graph lists any gaps in coverage.
5. In a disposable test account with no prior release, repeat setup with an invalid PowerFactory module path or unavailable licence. Expect a setup error and no active release.

Record install and test results separately. Include the commit, the PowerFactory readings, and a short tool transcript. Redact local paths and model details. Keep tokens, licence files, and customer models private. For the automated check, see [the test runner](../tests/e2e/README.md).
