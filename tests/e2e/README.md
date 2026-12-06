# PowerFactory MCP release gates

**Portable CI:** Build and install the wheel, launch the shipped CLI, and connect
over the public MCP protocol. Assert that the tool catalog matches status,
untrusted requests cannot reach the service, engineering calls need a context,
and a missing engine returns an error. There are no demo responses in this gate.
It does not prove native PowerFactory behavior.

**Licensed Windows:** Run this manually on a dedicated Windows test machine with
an API-enabled PowerFactory license, only against a reviewed commit. Do not run
public PR code on a licensed self-hosted runner. Use ordinary install instructions
with the full candidate SHA, no project selector preset and no manual edits to
the installed MCP config. The gate reads the installer’s active release manifest
and connects to its local endpoint with the local token; no credentials are
printed or sent elsewhere.

1. Prepare two small, disposable and non-confidential projects in PowerFactory,
   outside the repo. Use fresh names not shared with the coding agent. In the
   first project, use **two study cases with the same physical terminal** and
   different voltages, for example by selecting different saved operating
   scenarios. Rename one study case before the test. In the second project,
   use a third case and a uniquely named terminal.
2. For each case, run the saved load flow in the PowerFactory GUI and record the
   terminal voltage in per unit. All three voltages must differ by more than
   twice the tolerance. Keep fewer than 100 result-bearing assets per case.
   Save the observations before contacting MCP. Close PowerFactory and keep
   the fixture file private and outside both the repo and the installation
   directory. Replace all placeholders; there are no supplied reference values:

   ```json
   {
     "tolerance_pu": "0.0005",
     "cases": [
       {"project": "<project A>", "case": "<renamed case>", "old_case": "<old name>", "bus": "<terminal A>", "voltage_pu": "<GUI value>"},
       {"project": "<project A>", "case": "<second case>", "bus": "<terminal A>", "voltage_pu": "<GUI value>"},
       {"project": "<project B>", "case": "<third case>", "bus": "<terminal B>", "voltage_pu": "<GUI value>"}
     ]
   }
   ```

3. From PowerShell, point the test at the fresh install. Save the first pass
   outside the checkout. Use your actual fixture and exact candidate SHA:

   ```powershell
   $root = Join-Path $env:LOCALAPPDATA "PowerFactoryMCP"
   $active = Get-Content "$root\active.json" -Raw | ConvertFrom-Json
   $sha = "<full candidate Git SHA>"
   Set-Location (Join-Path $active.release_path "source")
   $argsForGate = @("--install-root", $root, "--commit", $sha, "--fixture", "$HOME\pf-fixture.json")
   $first = & .\.venv\Scripts\python.exe -m tests.e2e.licensed @argsForGate
   if ($LASTEXITCODE -ne 0) { throw "Licensed E2E first pass failed" }
   $first | Set-Content -Encoding utf8 "$HOME\pf-first-pass.json"
   ```

   `LIVE_PASS_RESTART_PENDING` proves discovery of the renamed case, the
   same terminal reporting two distinct GUI-verified voltages in the same
   project, and correct results across two projects and back. It also checks
   that one case cannot read or compare another case's runs. It is not a
   release pass.
4. Restart the **same installed release** without reinstalling or clearing
   state. If there is no supported service restart command, reboot the dedicated
   test machine. If the service does not start automatically, run this in a
   separate PowerShell window and leave the window open:

   ```powershell
   $root = Join-Path $env:LOCALAPPDATA "PowerFactoryMCP"
   $active = Get-Content "$root\active.json" -Raw | ConvertFrom-Json
   Set-Location (Join-Path $active.release_path "source")
   & .\.venv\Scripts\powerfactory-agent.exe serve --config (Join-Path $active.release_path "state\powerfactory-agent.json")
   ```

   Repeat the variable setup from step 3 in a second window, then run:

   ```powershell
   & .\.venv\Scripts\python.exe -m tests.e2e.licensed @argsForGate --resume "$HOME\pf-first-pass.json"
   if ($LASTEXITCODE -ne 0) { throw "Licensed E2E restart pass failed" }
   ```

   A final `PASS` also requires a new MCP process, no context selected on
   startup, and the original snapshot still retrievable, unchanged, and
   comparable at the same terminal after restart. Any nonzero exit is a failure, not a reason to switch to a demo
   fixture. Record the SHA and the PowerFactory release/service pack and
   Python ABI beside the final JSON. Do not share the fixture, token, or raw
   PowerFactory logs. Neither gate authorizes changes to a real project.
