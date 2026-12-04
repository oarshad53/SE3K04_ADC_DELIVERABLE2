# Multi-ADC Hospital Monitoring System — current v4

The current implementation runs one MS and up to ten independent ADC processes.

## Run from this repository

Requires Python 3.11+ with Tkinter; application dependencies use the standard library.

```powershell
python open_ms.py
python open_adc.py --cabinet ADC-01
python open_adc.py --cabinet ADC-02
```

Or double-click **START_D3.bat** to open MS and ADC-01. Repeat **Start ADC with Python.bat**
to choose additional cabinet numbers. Run only one MS and one instance of each ADC ID.
Source launches save data in this repository's ignored `data/` directory.

## Windows download

[Download the complete v4 ZIP](releases/Hospital_Monitoring_Integrated_MultiADC_v4.zip).
Extract the entire archive, then follow its README. Smart App Control may block unsigned
executables; Python batch launchers are included. Do not disable Windows security policies.

## Features

- Independent ADC-01 through ADC-10, concurrent HTTP polling and durable event receipts.
- Sequential Item00 IDs, pop-up stock controls, separate cabinet naming and shared theme.
- ADC Logins tab, then Request dispense → quantity dialog → Open → Dispense → Close.
- Battery percentage, inventory, alarms, reports and selected-cabinet management in MS.
- Admin employee wizard: role → username/MS password + repeat/ADC PIN → confirmation.
- Temporary MS accounts disappear on close; ADC access expires within five seconds without renewal.
- Test/alarm sections, six-category clearance policy and recorded resolution evidence.

## Verify

```powershell
python verify.py
```

The v4 suite has 135 passing tests. `TEST_RESULTS.txt` describes the recorded checks.
`verify.py` confines cyclic Tk test cleanup to the main thread. Source hash evidence is
stored under `reports/source-sha256.json`; runtime data is not committed.

## Code map

| Path | Responsibility |
|---|---|
| `open_ms.py`, `open_adc.py` | Independent launchers |
| `fleet.py` | Cabinet identity, routing, configuration and temporary ADC accounts |
| `fleet_ui.py` | Current ADC/MS interfaces and cabinet management |
| `employee_wizard.py`, `app_style.py` | Employee flow and shared appearance |
| `modules/` | Authoritative ADC authentication, dispensing, inventory and hardware simulation |
| `hospital_monitoring/` | MS policies, history, reports, alarms and communication |
| `integration.py` | HTTP adapter and durable outgoing event transport |
| `tests/` | Unit, GUI, restart and cross-system integration checks |

`run_d3.py` is the previous single-process launcher retained for compatibility/testing;
use the independent launchers above for the current demo. `gui.py` is the legacy D2 UI.
Original `ADC STUFF` and `HMS STUFF` material is retained as reference.

Temporary account credentials are memory-only; historical action logs may still name the
employee. Informational schedules are stored/displayed in statistics, but currently use
JSON input and do not automatically dispense. Physical hardware/battery/time remain
simulated; production authentication, secure remote deployment and availability/retention
certification are not claimed. See `MODULAR_DESIGN.txt` for module boundaries and limits.

OpenAI ChatGPT/Codex assisted the integration, interface updates and tests, building on the
team ADC/MS work. Team review and understanding remain required.

<details><summary>Full v4 operating guide</summary>

```text
MULTI-ADC + HOSPITAL MONITORING DEMO v4 — Windows x64

BATCH LAUNCHERS
If Smart App Control blocks an unsigned executable, use Start MS with Python.bat and
Start ADC with Python.bat with installed Python 3.11+ including Tkinter.
The batch launchers use the same source and features as the executables.
Do not disable Windows security policies for this demo.

UPGRADING FROM AN EARLIER VERSION
Close ALL old ADC/MS windows. Extract v4 to a NEW folder. To keep your saved state,
copy the entire old data/ folder into this new MonitoringDemo/ folder before launching.
Each ADC migrates its live inventory IDs once to Item00, Item01, etc. Quantities,
custom names, settings, pending drawer request and stored schedules are preserved.
Before migrating an existing ADC state file, a state.json.pre-item-ids.bak backup is made.
Original audit records and queued historical events retain their original IDs.
Do not move only the executable: keep source/ and _internal with the launchers.

START HERE
1. Extract the entire ZIP into a normal writable folder. Do not run inside the ZIP.
2. Open Monitoring System.exe once.
3. Open ADC.exe. Enter cabinet number 1. Open ADC.exe again and choose 2, etc.
   ADC-01 through ADC-10 each have their own process, endpoint and saved state.
   Open each number once. Close a cabinet window to stop just that cabinet.
4. Sign in to MS using its credential panel. It polls opened cabinets automatically.
   Unopened cabinets remain Unknown; stale after >5 s, connection fault after 15 s.

CREDENTIALS
ADC: N001 / 1234 or N002 / 4321.
MS: nurse / NurseDemo2026!; tech / TechDemo2026!;
    admin / AdminDemo2026!; pharm / PharmDemo2026!.
Admin requires the current demo code displayed in MS. Reauthentication is required
for manual alarm approval and outbound management. All credentials are demo fixtures.

NORMAL DEMO — REQUEST > OPEN > DISPENSE > CLOSE
1. Log in on the ADC first Logins tab, then open Dispensing and select an item.
2. Click Request dispense. The popup shows its maximum and current inventory.
3. Enter the requested quantity. Invalid requests show an error and let you retry;
   Cancel exits without opening or dispensing anything.
4. After approval, Open / Dispense / Close appear. Only valid next actions are enabled.
5. Open unlocks the selected drawer. Inventory has not changed yet.
6. Dispense releases the approved quantity, subtracts it ONCE, and displays completion.
   MS receives the updated stock and a dispensing record before the drawer closes.
7. Close secures the drawer; it does NOT subtract the same quantity again.
   Closing before Dispense cancels the unused opening without removing stock.
8. End session after closing. A new request starts the procedure again.
Stock, authorization, repair mode and power are checked by the ADC, not only by buttons.
If an open/dispensed transaction is interrupted by restart, the ADC restores it in
Repair. Close the restored drawer, then simulate repair completed. A previously
committed dispense is never subtracted again. Do not downgrade v3 saved state to v2.

INVENTORY / CONFIGURATION
ADC Inventory & configuration: select an item row. Rename, Set restock amount,
Set maximum and Set low-stock threshold open input dialogs; Cancel makes no change.
Restock +N immediately adds its saved amount. The separate Add inventory item block
creates the next sequential ID, initially named exactly that ID, with zero stock.
Cabinet identity is a separate block at the top: Set cabinet nickname opens a dialog;
the saved nickname appears in the ADC heading/title and in MS. Empty clears it.
Restock ADDS quantity; Set restock amount only changes the future amount. New items start at 0.
Close any pending drawer before editing inventory/configuration.
MS Cabinet management mirrors the ADC actions: select cabinet here, select an item
row, then use Rename, Set restock amount, Restock +N, Set maximum or Set low-stock
threshold. Input dialogs supply the value; there is no always-visible raw ID/value form.
Add item has its own block, and cabinet nickname has its own identity block.
Administrator sign-in is required; management actions use that active session and show
pending/confirmed/error feedback on the page. Open/connect the selected ADC first.
The target cabinet selector appears only in Cabinet management. Scroll this page to
reach lower actions on smaller displays. The bottom tests remain visible.
Set ADC allowed IDs manages the original locally provisioned N001/N002 access list.
That action is separate from creating temporary employees as described below.

TEMPORARY EMPLOYEES — ADMIN WIZARD
In MS sign in as Administrator (including current displayed code). Add employee appears
in the sign-in section for Admin only. Choose Nurse / Pharmacist / Technician, then enter
username, MS password, repeat MS password and a four-digit ADC PIN. Review, then Confirm.
The username/password signs into this running MS. The same username/PIN signs into
connected ADCs after the next poll. Later-started ADCs also receive the temporary list.
Accounts/PINs/password hashes are memory-only, never added to persistent account stores.
Closing/restarting MS removes those MS accounts. ADC temporary access expires within
five seconds without the MS refresh, including after MS closes, link loss or paused
polling. This also blocks a previously active temporary ADC session. Original demo
accounts retain their existing cached/offline behaviour. Historical action audit records
may still identify the employee; that does not keep their account or credentials alive.
Signing out/switching roles does NOT delete temporary accounts; closing MS does.
Sign out / switch now lives in the sign-in section. Header login/action buttons removed.
ADC login/PIN fields and End session are on the first Logins tab, outside Dispensing.

STATISTICS / REPORTS
The Cabinets table shows battery percentage immediately after State (Unavailable before
receiving telemetry); retained values may be stale, as indicated by Freshness.
ADC statistics show power, drawer, session, policy, delivery and event details.
MS All statistics & forecast includes per-cabinet power/battery, drawer/LED, employee,
stock policies and informational schedules. Retained values may be stale: check freshness.
Reports support partial cabinet/nickname, actor, category, patient and medication filters.
Patient is absent from actual ADC records: a patient filter can legitimately return none.
Use full UTC timestamps such as 2026-12-03T00:00:00Z; start inclusive, end exclusive.
Default CSV is concise; full evidence remains inspectable/exportable.
Forecast uses recorded dispensing totals from seven complete prior UTC days / 7.
Insufficient history is shown explicitly. Missing history can make an estimate too low;
it is an estimate of recorded usage, not a prescribing or clinical decision tool.

SCHEDULES
MS can transmit a JSON list of item/time/quantity records in Cabinet management.
Example: [{"item":"Item00","time":"2026-12-04T09:00:00Z","quantity":1}]
Schedules are stored and visible on both sides. They are informational only and NEVER
cause automatic dispensing, patient assignment or claims of medication administration.

ALARMS
Minor system/mechanical: restore the condition; System verifies and auto-resolves.
Major system: Admin. Major mechanical: Technician. Operational: Nurse.
Critical: separate Admin AND Technician approvals by distinct people.
For manual alarms, acknowledge in MS, close drawer/Simulate repair completed on the ADC, check
recovery in MS, then authenticate approval. Acknowledgement is NOT repair or resolution.
Every committed resolution is logged. Repeated new Raise reactivates sound; exact replay
of an existing alarm ID should not duplicate the occurrence.

BOTTOM TEST SECTIONS
ADC: raise categories, restore minor, replay alarm, toggle connection, power/battery,
Record removal for timed-close test (now a test-only quantity popup), Simulate repair completed, advance SIMULATED
time, inject next-unlock failure, freeze observation age, shift/reset
clock, request MS status. View the status response in ADC All statistics.
MS: pause/resume polling, immediate refresh, inspect endpoint failures, log test marker,
and Admin-only alarm/condition/freeze/clock/power simulation. Tests use the cabinet
selected on Cabinets, or prompt for its number; management targeting stays on its own page.
Test one disconnected ADC while dispensing on another: healthy cabinets keep updating.
Clock +20 s causes timestamp rejection; Reset clock permits later valid updates.
Freezing observations causes Stale even with continuing communication.

FILES / STORAGE
Keep _internal beside both executables; it contains the bundled Python/Tk runtime.
No separate Python installation is needed for the Windows executables.
source/ contains implementation and tests. Python 3.11+ with Tkinter can run:
  python open_ms.py
  python open_adc.py --cabinet ADC-02
Optional --data-dir PATH selects another saved-data directory.
Default data/ holds one state file per ADC and monitoring.sqlite3 for MS.
Do not edit live data. To start clean, close ALL windows and move data/ to a backup.
Ports 18801..18810 on localhost are reserved for these ADCs; do not open duplicate IDs.

VALIDATION / LIMITS
See TEST_RESULTS.txt and MODULAR_DESIGN.txt. Two-ADC routing/failure/recovery and ten
independent endpoint checks were run. This is a local educational demo, not a hospital
product: drawers/battery/time are simulated; token/credentials/MFA are demo-only.
Both interfaces are independent processes, but only same-PC loopback deployment is set
up. Secure remote deployment, comprehensive record permissions, production account
management, full malformed-input resilience, backup/restore and long-duration availability
or retention certification remain outside this package.
Management requests do not automatically retry after uncertain receipt, preventing
accidental duplicate additive restocks. Inspect actual ADC stock/history before retrying.
No claim of physical timing, clinical safety certification or guaranteed usage prediction.

SOURCE
Based on team ADC repository commit 8c9930d (2 December 2026), plus MS v4.
OpenAI ChatGPT/Codex assisted this extension. Review source and rehearse before presenting.

```
</details>
