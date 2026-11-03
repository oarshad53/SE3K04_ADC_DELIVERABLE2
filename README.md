# SFWRENG 3K04 — Automated Dispensing Cabinet

A Python ADC simulation for the Deliverable 2 demonstration. Users authenticate,
request an approved quantity, access one drawer, record removal, and close the
drawer to update inventory. Events are logged locally; a mock Hospital Monitoring
System receives inventory updates and low-stock notifications.

The cabinet, items, power supply, and hospital connection are simulated. Both
interfaces use the same `ADCSystem` and 11 modules. No real medical devices or
hospital services are connected.

## Prerequisites and first-time setup

- Python **3.9 or newer**, with **Tcl/Tk and IDLE** support selected in the Windows
  Python installer. No external Python packages are required.
- Git, if cloning the repository. Repository access may be required.

Open PowerShell in the folder where you want the project, then run:

```powershell
git clone https://github.com/oarshad53/SE3K04_ADC_DELIVERABLE2.git
Set-Location .\SE3K04_ADC_DELIVERABLE2
python --version
Get-Item .\gui.py, .\main.py
```

If you already have the project, skip cloning and open PowerShell in that folder.
For the existing copy on this machine:

```powershell
Set-Location "$env:USERPROFILE\Desktop\SE3K04_ADC_DELIVERABLE2"
```

Do not run `setup_adc.ps1`: it is the original file-generation script, not a
launcher, and refuses to overwrite an existing application. These local changes
must be committed/shared by the team before a fresh clone will contain them.

## Launch

GUI (recommended for the demonstration):

```powershell
python gui.py
```

Terminal interface:

```powershell
python main.py
```

Quick automated demonstration, using temporary data:

```powershell
python main.py --demo
```

Run commands from the project folder. Each `python gui.py` launch starts a fresh
demo with default inventory (ITEM-A: 12, ITEM-B: 8), default credentials and limits,
and empty event/session history. Changes last only until the GUI closes; logging
out and back in within the same window does not reset inventory. GUI state is
stored in a temporary directory and discarded on exit. The terminal version
continues to save changes in `adc_state.json`; the GUI never overwrites that file.

On the reviewed machine, `python` currently selects Python 3.8.10 and `py` has no
default interpreter. Configure Python 3.9+ for the commands above. The installed
Codex runtime used for verification is also available on this machine:

```powershell
& "$env:USERPROFILE\\.cache\\codex-runtimes\\codex-primary-runtime\\dependencies\\python\\python.exe" gui.py
```

This fallback path is specific to this machine; teammates should use their own
Python installation.

## Demo credentials

| Employee ID | PIN |
|---|---|
| N001 | 1234 |
| N002 | 4321 |

These are fictional defaults. PIN input is masked in the GUI and cleared after
login attempts. Credentials are stored as plaintext demo data, not production
security. A previously changed local authorized-ID list may restrict access.

## Normal GUI operation

1. Enter an employee ID and PIN and click **Login**.
2. Select **ITEM-A** or **ITEM-B**. Read its current inventory, maximum quantity,
   and low-inventory threshold from the drawer panel.
3. Enter a positive whole-number quantity and click **Dispense**. The existing
   controller rejects unauthenticated access, excess dosage, insufficient stock,
   a second accessible drawer, Repair Mode, or unavailable power.
4. The accessible drawer becomes green and shows **UNLOCKED**, **LED: ON**, and
   its remaining simulated open time. Locked drawers appear grey.
5. Enter the **total removed** during this opening. Click **Close Drawer** to
   record this total and close the drawer. Inventory now decreases by that total;
   zero leaves inventory unchanged. Entering another total replaces the previous
   total rather than adding to it.
6. Check the updated inventory and event log, then click **End Session**. This
   sends inventory to the mock monitoring system, or queues it while offline.

For timed closure, click **Record Removal** first, then advance simulated time.
Editing the removal field alone does not record removal. Every action refreshes
status, drawer panels, inventory, and logs. Rejections appear below the event log.
The panels read inventory and configured limits from the current local data store.
An item shows **LOW INVENTORY** only when its quantity is strictly below its
threshold. The adjacent monitoring-system viewer highlights `low_inventory`
messages with the item and quantity. **SENT** means received by the mock HMS;
**QUEUED (offline)** means waiting for reconnection. Reconnecting moves queued
messages to sent. The viewer shows up to 100 recent messages in each delivery
state; its history is in memory for the current run.

In the terminal, the equivalent normal sequence is **1** login, **2** request,
**3** record removal, **4** close, **7** inventory, **8** logs, **6** end session.
Use **0** to exit. Close drawers and end the session before closing either interface.

## Simulation / Testing Controls

| GUI control | What to demonstrate | Terminal option |
|---|---|---|
| Lose / Restore Connection | Offline Mode; local dispensing continues; queued messages flush on reconnection | 9 |
| Inject Hardware Fault | Red Repair Mode indicator; new dispensing is blocked | 10 |
| Request Maintenance | Permitted only in Repair Mode | 11 |
| Complete Repair | Returns to Normal, or Offline if still disconnected | 12 |
| Lose / Restore Direct Power | Switches between direct supply and simulated battery | 13 |
| Advance Simulated Time | Advances drawer and battery timers by the entered seconds | 5 |
| Refresh Display | Re-reads current system state without advancing time | 14 for status |

Time advances **only** when requested; there is no automatic ticking. Advance by
5 seconds to see an open drawer's remaining time decrease, then advance to its
configured limit to trigger closure. The maximum configured open time is 15 seconds.
Battery capacity starts at 10 simulated hours; advancing 36000 seconds on battery
exhausts it. Restore direct power to make the system operational again.

Repair Mode takes precedence over Offline Mode, so restoring communication does
not clear a maintenance-required fault. Offline messages are queued only in memory
and are lost on shutdown. Hardware timing and battery endurance are not physical
performance guarantees. The GUI shows the latest 200 events within 30 days; older
stored events are not automatically deleted.

## Automated tests

```powershell
python -m unittest discover -s tests -v
```

Each passing test prints `ok`; the final `OK` means the suite passed. `FAIL` or
`ERROR` indicates a problem; keep the traceback when reporting it. Tests use
isolated temporary state and do not alter your saved demo inventory. Normal GUI
checks exercise actions and display updates without requiring a visible desktop.
Rehearse the actual GUI and terminal PIN entry on the presentation machine too.

## Troubleshooting

- **Python not recognized / Microsoft Store opens:** install or repair Python
  with its PATH option enabled, then reopen PowerShell. If the launcher is
  configured, replace `python` with `py` (for example, `py gui.py`). A launcher
  reporting no default Python needs an installed interpreter configured first.
- **Cannot open gui.py/main.py:** you are probably in the wrong folder. Use the
  `Set-Location` command above and check `Get-Item .\gui.py, .\main.py`.
- **Missing tkinter, _tkinter, or Tcl/Tk:** modify/reinstall your Python installation
  with Tcl/Tk support. Check it with `python -m tkinter`; close its test window
  afterward. Tkinter is not installed by adding a project pip dependency.
- **Login or dispensing rejected:** read the error, verify the credentials and
  panel limits, close any accessible drawer, and check mode and power status.
- **Resetting inventory:** close and reopen the GUI for a fresh demonstration.
  For the persistent terminal version, close it and back up its state first:

```powershell
if (Test-Path .\adc_state.json) {
    Move-Item .\adc_state.json ("adc_state.backup.{0}.json" -f (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
}
python main.py
```

This resets all local state, including saved logs and authorized IDs; the backup
retains the previous records. Use the same procedure for a corrupted JSON file
only if resetting is appropriate. Permission errors require a writable project
folder and no competing application writing the same state file.

## Project structure and responsibilities

| File/folder | Purpose |
|---|---|
| `main.py` | Builds `ADCSystem`, coordinates the terminal interface, runs the scripted demo |
| `gui.py` | Tkinter presentation and input handling; calls the existing system methods |
| `modules/` | The 11 software modules listed below |
| `tests/` | Core, regression, and headless GUI checks |
| `adc_state.json` | Persistent terminal inventory, limits, thresholds, credentials, sessions, and logs; the GUI uses temporary state instead |
| `setup_adc.ps1` | Original bootstrap; do not rerun over the application |

| Module | Responsibility |
|---|---|
| `authentication.py` | Employee ID/PIN validation and authenticated sessions |
| `dispensing.py` | Request validation, exclusive drawer access, removal and closure coordination |
| `inventory.py` | Quantities and low-stock notifications |
| `event_logger.py` | Timestamped event records and retrieval |
| `operational_modes.py` | Fault reporting, Normal/Offline/Repair modes and maintenance guards |
| `communication.py` | Mock hospital messages, connection state and offline queue |
| `data_store.py` | Local JSON storage through public save/get operations |
| `user_interface.py` | Terminal menu and prompts |
| `user_io_adapter.py` | Simulated scanner/keypad/display and terminal PIN masking |
| `drawer_adapter.py` | Simulated locks, LEDs, drawer status and manual-time timer |
| `power_monitor.py` | Direct power and simulated battery availability |
