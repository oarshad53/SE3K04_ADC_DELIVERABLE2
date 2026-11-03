# ADC Deliverable 2 review — November 3, 2026

This summary can be pasted into the original project chat.

## Scope and results

Codex inspected `main.py`, all 11 implementation modules, the original tests,
README, saved sample state, and the bootstrap script's generation/overwrite
behavior. The provided project context and requirements guided the checks.
Changes are local; nothing was committed or pushed. The existing sample
`adc_state.json` was preserved; tests and demos used isolated state files.

- Baseline: all 8 original tests passed once Windows sandbox file-access errors
  were separated from application behavior.
- Added 17 tests. Before application fixes, 7 of the new test methods failed
  (including multiple failed subcases); the other 10 passed.
- Final result: all 25 tests pass.
- `main.py --demo` passes: authentication, dispensing, removal, inventory update,
  logging, offline/reconnection, Repair Mode, and battery switching.
- A scripted interactive session tested successful authentication/dispensing
  with PIN input mocked. A separate real CLI subprocess tested malformed input,
  NaN/infinite time input, maintenance, faults, connectivity, power, status, and
  exit without crashes. PIN keystrokes/masking were tested separately with
  mocked Windows keystrokes; this is not a visual test of the actual terminal.

## Confirmed defects fixed

1. `nan` and `inf` were accepted as simulated time. NaN could prevent automatic
   drawer closure and corrupt battery behavior. The system, drawer, and power
   entry points now reject non-finite and negative time before changing state.
2. Manual and timed drawer-close hardware exceptions escaped without logging
   the fault or entering Repair Mode. Both paths now report the fault, retain
   the pending request, and raise an error handled by the interactive menu.
3. If unlocking succeeded but the LED failed, the drawer had no matching pending
   request and could not complete normal accounting. The controller now retains
   the request immediately after unlocking. The adapter also retains its open
   state if turning off the LED fails during closure.
4. Simulated removal was not recorded as a session action. Removal totals are
   now logged with the session ID. Authenticated menu selections are also logged,
   including inventory/log/status views and attempted operations.
5. Ending a nonexistent session sent inventory before rejecting the operation.
   It now checks that a session exists before sending anything.
6. Windows PIN entry ignored Ctrl+C. It now raises KeyboardInterrupt; Ctrl+Z
   raises EOFError so the menu can exit cleanly.

The original bootstrap script could overwrite these fixes if run again. It now
refuses to run over an existing `main.py`. README was updated, the removal prompt
now explicitly asks for a total, and a comment claiming that simulated reconnect
proved the timing requirement was corrected.

## Requested scenario coverage

| Check | Result and evidence boundary |
|---|---|
| Valid employee ID and four-digit PIN | Pass |
| Invalid credentials | Pass; wrong PIN, wrong length, non-digits, unknown ID |
| PIN masking | Pass with mocked Windows keystrokes, including backspace; visually rehearse on demo terminal |
| Correct drawer and LED | Pass for ITEM-A and ITEM-B |
| Maximum dosage rejection | Pass, including exact maximum, excess, zero, negative, fractional and boolean inputs |
| One accessible drawer | Pass; second request rejected |
| Automatic closure/open-time limit | Pass with simulated time, including early manual closure and invalid configuration |
| Inventory after closure | Pass; unchanged before closure, correct afterward, unchanged if nothing removed |
| Action and failed-ID logs | Pass for exercised session/menu actions; IDs and timestamps checked; PIN absent from logs |
| Communication loss | Pass; Offline Mode and queued messages |
| Communication restoration | Pass; Normal Mode and queued delivery; no real-network timing claim |
| Faults and maintenance | Pass; repair guards, unlock/close/LED fault paths, repair/offline precedence |
| Battery switching | Pass; simulated remaining capacity tested just before and at 10-hour exhaustion |
| Interactive invalid input | Pass for exercised scripts; actual Windows login/display still needs rehearsal |
| Persistence after restart | Pass in a separate Python process for inventory, logs and authorized IDs; active session does not resume |

Additional checks cover insufficient inventory, low-stock threshold crossing,
offline delivery, and retrieval of an artificially dated 31-day-old log using a
32-day query. That proves retrieval logic/persistence, not a 31-day endurance run.

## Architecture and documentation findings

The 11 modules have distinct responsibilities. `main.py` primarily constructs
them and coordinates the menu; dose rules, storage, drawer timing, authentication,
logging and communication are implemented in their respective modules. This is
a reasonable student-scale modular design and did not need a rewrite.

Information hiding is partial, not complete. Some cross-module code still reads
public mutable fields such as `active_session`, `pending`, and message lists.
The dispensing controller now uses `getDrawerStatus()` instead of reading the
adapter's open-item field directly. Future accessor methods would improve the
remaining boundaries, but the modules are cooperating components, not fully
independent programs.

The final D2 interface table must describe the actual signatures and semantics:

- `authenticate(employee_id, pin)` returns a session ID string or None and raises
  ValueError if a second valid login is attempted while a session is active.
- `validateRequest(medication, dose, sessionId)` and
  `dispense(medication, dose, sessionId)` require the session ID and return
  `(success_boolean, explanation)`.
- `recordRemoval(count)` replaces the total removed for the current opening;
  it does not add another removal. `closeDrawer()` completes inventory accounting.
- `sendLowInventory(medication, quantity)` requires both arguments.
- `receiveAuthorizedIDs(identifiers)` receives an explicit simulated list.
- `getDrawerStatus()` takes no drawer ID and returns a status dictionary.
- `getEvents(days=30)` interprets the argument as a lookback in days. Older stored
  events remain available with a wider lookback; no automatic deletion occurs.
- Document the additional time, session-completion, fault injection and connection
  operations used to demonstrate the simulator.

## Remaining limits and decisions to document

- Timing and battery endurance are simulated. No physical hardware, real network,
  real-time scheduling, or actual 10-hour battery behavior was verified.
- Restart availability within 60 seconds and a trained user's completion within
  60 seconds were not formally timed. A separate-process restart did succeed.
- Offline outgoing messages are only in memory and are lost on shutdown, although
  inventory/log records and the authorized ID list persist.
- Repair takes precedence over Offline Mode; battery supply is tracked separately.
- The adapter models normal behavior plus an unlock-failure flag. Close/LED fault
  handling was tested using injected exceptions, not physical sensors.
- Dummy PINs are plaintext demo data. There is no real employee provisioning,
  filesystem access control, or production authentication protection. Non-Windows
  PIN fallback hides input without showing asterisks.
- Persistence assumes a valid, writable state file and one running instance.
  Corrupted JSON, disk failure, concurrent writers, and crash recovery during an
  open drawer are not comprehensively handled/tested. Atomic file replacement is
  present but is not a transaction across all modules.
- The introduction/context, implementation notes, traceability, assumptions and
  decisions, and references in the supplied D2 draft still need completion.

## Running and readiness

The `py` launcher on this machine reported no default Python. Codex used:

```powershell
& 'C:\Users\omara\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m unittest discover -s tests -v
& 'C:\Users\omara\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' main.py --demo
& 'C:\Users\omara\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' main.py
```

Run these from the project folder. Alternatively, configure a normal Python 3.9+
installation before using the README's `py` commands. No third-party Python
packages are needed. Do not rerun the original bootstrap to launch the program.

**Verdict:** the tested simulation paths are ready for a TA-demo rehearsal. Final
readiness requires a real terminal login/masking rehearsal, a reliable launch
command on the presentation machine, and a completed design document whose
interfaces and simulation assumptions match the implementation. The tests do not
establish that every D1 nonfunctional requirement is physically satisfied.
