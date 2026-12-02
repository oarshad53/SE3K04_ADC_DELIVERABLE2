# Deliverable 3: integrated ADC and Hospital Monitoring System

Double-click **START_D3.bat**, or run:

```powershell
python run_d3.py
```

Python 3.11+ with Tkinter is required; application dependencies are standard library only.
Two windows open: actual ADC and HMS. Fault controls are inside ADC; demo credentials
and the live administrator code are inside HMS. They exchange real JSON
over loopback HTTP, within one Python process. No physical cabinet or hospital is connected.
Close the old packaged ADC Simulator before starting: it uses the same port.
To choose another port: `python run_d3.py --port 18801`.

| Application | Account | Credential |
|---|---|---|
| ADC | N001 | PIN 1234 |
| ADC | N002 | PIN 4321 |
| HMS | admin | AdminDemo2026! plus current code displayed in HMS |
| HMS | tech | TechDemo2026! |
| HMS | nurse | NurseDemo2026! |
| HMS | pharm | PharmDemo2026! |

## Normal integration demonstration

1. In HMS, nurse credentials are filled in. Click Sign in with these credentials. Inventory opens with ADC-01 expanded.
2. Log in to ADC as N001 / 1234. Dispense ITEM-A, quantity 2.
3. Enter Total removed = 2, Close Drawer, then End Session. Inventory changes 12 -> 10.
4. HMS receives stock and a dispensing event. Open History & reports to load it; Apply refreshes it.
5. Inspect full evidence for operator, session, item and quantity. The ADC outbox drains
   after HMS durably saves and acknowledges its events.

HMS polls about once per second. Live snapshots show stock after closure, in addition
to the inventory publication required at session end.

## Off-normal demonstrations

- **Link loss:** ADC Lose Connection disables HTTP. Local dispensing continues and messages
  queue. HMS shows Stale above 5 seconds and Connection fault at 15. Restore Connection
  replays messages without repeated business records. Closing HMS alone puts ADC offline
  after 5 seconds; Show HMS window on ADC reconnects it.
- **Low stock:** dispense ITEM-A down to exactly 3; no warning yet. The next removal
  takes it to 2 and sends a low_inventory event, visible in HMS history after Apply.
- **Fault:** select a category and Raise selected alarm in ADC. Non-minor faults put ADC in Repair
  and block new dispensing. Acknowledgement on HMS does not repair or resolve the fault.
- **Minor:** restore the selected minor diagnostic using Restore minor condition in ADC. HMS checks
  current evidence and resolves automatically as System.
- **Manual clearance:** close any pending drawer, Complete Repair on ADC, then acknowledge,
  check recovery and authenticate approval on HMS. Major system requires Administrator;
  Major mechanical Technician; Operational Nurse; Critical needs distinct Administrator
  and Technician approvals. Each approval rechecks recovery.
- **Employee lists:** sign in as admin on HMS; Authorize ADC employees; enter N001 or
  N001,N002 and reauthenticate. ADC persists the list. Revocation blocks further
  dispensing even under an already active session. Close/end that session before switching.
- **Restart:** D3 persists stock, events, employee lists, fault flags and pending messages.
  An interrupted drawer request returns in Repair Mode. Confirm its removal total,
  close it and then Complete Repair. Inventory and its audit commit once.

## Data and clean demos

D3 state is saved under data/d3/. Do not edit live files. For a clean demonstration
without changing previous saved state, choose a NEW directory name:

```powershell
python run_d3.py --data-dir data/demo_fresh --port 18801
```

Use run_d3.py for D3. gui.py below remains the original fresh-state D2 interface.
The original ADC STUFF and HMS STUFF reference material is retained unchanged.

## Verification and report evidence

```powershell
python verify_d3.py
python run_d3.py --smoke-test --port 0
```

Tests write reports/test-results.json and reports/test-output.txt. The smoke test opens
both real GUIs with isolated data, checks actual ADC inventory reaches HMS, then closes.
Optional coverage: install coverage, then run `python verify_d3.py --coverage`.
Measured results are in reports/coverage.txt and reports/coverage.json.
Read **D3_REPORT_NOTES.md** for requirement mappings, test evidence, interface details,
observed integration problems and honest limitations.

| Path | Purpose |
|---|---|
| run_d3.py | Integrated launch and controls |
| integration.py | Durable outbox, HTTP adapter, application-thread dispatcher |
| modules/ | ADC domain and simulated hardware |
| hospital_monitoring/ | Adapted HMS modules |
| monitoring_gui.py | HMS interface and administrator authorization workflow |
| tests/test_d3.py | Unit, restart, failure and actual HTTP integration tests |
| tests/test_hms_*.py | Adapted HMS regression tests |
| reference_simulator.py | Original virtual peer retained for standalone HMS regression |

The integration runs ONE actual software ADC, ADC-01; other registered HMS rows remain
Unknown. Drawer/battery time remains manually simulated. Forecasting, scheduling and
remote configuration from the wider HMS backlog are not implemented. No production
security, physical timing, 99% monthly availability or long-duration retention is certified.
The displayed verification code and fixed accounts are demonstration fixtures.

OpenAI ChatGPT/Codex assisted with D3 integration, implementation, tests and documentation,
building on the supplied team ADC/HMS work. Team review and understanding are required.

# Original D2 standalone ADC

## Launch the GUI

Open PowerShell in the project folder and run:

```powershell
python gui.py
```

Requires Python with Tkinter. Each launch starts with fresh inventory and logs.

## Quick use

1. **Login:** employee ID `N001`, PIN `1234`.
2. Select an item and quantity, then click **Dispense**.
3. Enter the **total removed**, then click **Close Drawer**. Inventory updates on closure.
4. Click **End Session** when finished.

- For timed closure, click **Record Removal**, then **Advance Simulated Time**. Time advances manually.
- Use **Simulation / Testing Controls** to test connection loss, faults, repair, and battery power.
- Drawer panels show inventory and limits. Low-stock warnings and monitoring messages update automatically.

Works Cited:
- OpenAI. (2026). ChatGPT [Large language model]. https://chatgpt.com/

HMS sign-in, role switching and alarm approvals use the credential fields at the top,
without extra login windows. Select an alarm for step-by-step guidance. Full audit
evidence is displayed below the report. CSV export still uses the normal save dialog.
