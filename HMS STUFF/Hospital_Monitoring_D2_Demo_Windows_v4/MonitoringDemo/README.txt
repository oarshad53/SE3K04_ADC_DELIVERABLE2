# Hospital Monitoring System D2 Demo — Version 4

## Included guides

- MODULAR_DESIGN.txt: module responsibilities, public interfaces, hidden decisions, interaction flows, verified code locations and change examples.
- DEMO_GUIDE.docx: seven-page rubric-aligned walkthrough, code demonstration, normal/failure scenarios and individual preparation.
- source/INTERFACES.md: implemented interface reference, with inputs/outputs and semantics.

## Version 4 refinements

The simulator now shows CURRENT INVENTORY for the selected drug and updates it immediately on rename, restock or dispense. Reports show What changed, containing only a short action or actual modified fields. Default CSV is concise. Inspect full evidence and Export full audit evidence remain explicit options; original audit evidence is never discarded to shorten the report.

Module boundaries are tightened: only Records owns SQL/transactions; Alarm Management owns role/action decisions; Session owns expiry; both GUIs call public operations and copied views rather than modifying backing state. The virtual ADC model and HTTP server are separate modules. Source is formatted for code walkthroughs.

## Start

1. Close both older demo windows.
2. Extract the entire ZIP into a NEW writable folder on Windows 10/11 x64.
3. Open ADC Simulator.exe, then Monitoring System.exe.
4. Sign in using an account below. No Python installation or internet connection is required.

Keep _internal beside both executables. Do not run inside the ZIP. Both programs run on the same computer and use loopback port 18765. Start only one instance of each. The applications are unsigned. The local shared peer token and built-in demonstration accounts are not production security.

## Accounts

Account | Password | Role
admin | AdminDemo2026! | Administrator
tech | TechDemo2026! | Technician
nurse | NurseDemo2026! | Nurse
pharm | PharmDemo2026! | Pharmacist

Only administrator accounts open a SECOND verification window after a valid password. Enter the six-digit code displayed at the top of the simulator. The code rotates every 30 seconds; this is independent of the five-second timestamp tolerance. Administrator alarm approvals use the same verification flow. Other roles never see the code prompt. Sessions expire after 15 minutes of user inactivity.

## Pages

1. Cabinets: connection, state, freshness, alarm category and timestamp warning. No stock quantities on this page. Its final columns are Freshness, Alarm category, Timestamp warning. Normal means no unresolved alarms; it is not an alarm requiring resolution.
2. Inventory: ten expandable ADC rows. Expand a row to see Drug name, Quantity and Last restocked (UTC). Cabinets without a received inventory show an explanatory placeholder; connect them to load their items. Three ADCs start online; Connect all 10 loads every cabinet.
3. Alarms & approvals: alarm lifecycle, explicit Resolved / Not Resolved column, acknowledgement, approval identities and recovery evidence. Minor auto-resolutions display System. Hover over a Category cell to see who must resolve it.
4. History & reports: filters, incidents, resolutions, detailed evidence and CSV export.

Hover over any application button for approximately half a second to see what it does. Cabinet and report filters accept partial IDs such as 01, 09, ADC, or a nickname, without case sensitivity.

## Inventory controls in the simulator

Each ADC initially has five independent items named Unnamed drug 1 through Unnamed drug 5, all with zero stock and no restock time. Their stable internal IDs preserve stock and history when names change.

- Select the ADC, then select a drug.
- SET name opens a naming dialog. For example, rename Unnamed drug 1 to Pills.
- SET amount changes the number of units ADDED by a future Restock click. This setting does not itself change stock. It is stored per drug, initially 20.
- Restock ADDS the displayed amount and records the restock time. For example, restock 1000 twice produces 2000 units, not 1000. Restocks appear in MS history as restock events.
- Enter a dispense quantity and click Simulate dispense. The quantity must be a positive whole number and no greater than stock. Stock updates and a fictional dispensing record is logged.
- Add item creates another Unnamed drug N with zero stock; then rename and restock it.

Names, stock, last-restock times and restock amounts persist in data/simulator_inventory.json. The simulator and MS do not share a database: updates travel through their normal loopback interface.

## Cabinet nicknames

Select an ADC and click Set nickname. Enter a name and press SET to display ADC-01-North Ward, for example. Leave empty to remove the nickname. Names are limited to 32 characters and persist in data/simulator_nicknames.json. The stable cabinet ID never changes; existing events and approvals remain associated with it. MS displays the nickname after a valid update.

## Timing and freshness

- Freshness is actual time since the inventory observation. No additional five-second allowance is added.
- At five seconds or less: Fresh (2.0s old). Above five seconds: Stale (8.4s old).
- Connection loss is separate: no valid contact for 15 seconds produces Connection fault. A valid new contact restores Online.
- A connected ADC may have stale inventory. Toggle frozen observations stops refreshing the observation time while communication continues. Wait slightly more than five seconds and observe Stale; toggle again to restore fresh observations.
- Disconnect stops the selected cabinet's observations; wait 15 seconds to see Connection fault. Last accepted values remain visible. No Advance checks button exists.
- Timestamp tolerance remains +/-5 seconds. Clock ahead +10s and Clock behind -10s intentionally fail this check, causing warnings and incident logs without overwriting accepted inventory. Restore valid clock lets later valid observations recover independently.

## Alarm demonstration

Six supported alarm categories:

Minor system: diagnostic_ok; System auto-resolves after verified recovery.
Minor mechanical: sensor_ok; System auto-resolves after verified recovery.
Major system: storage_ok; Administrator resolves.
Major mechanical: lock_ok; Technician resolves.
Operational: door_closed; Nurse resolves.
Critical: door_closed AND lock_ok; two distinct approvers, one Administrator and one Technician, in either order.

Raise / raise again makes the selected fault active and emits a NEW event. Sound reactivates and pending evidence/approvals reset. Resend same alarm message replays the selected cabinet's most recent alarm with the SAME event ID: it must not reactivate sound or change approvals.

Set recovery inputs NORMAL changes only simulated diagnostic inputs. Minor alarms auto-resolve without acknowledgement or login. For manual categories: acknowledge, set inputs normal, select Resolve: check recovery, then Authenticate approval. Critical needs the other required role to sign in and approve separately. Fresh recovery checks run again on approval. Permission alone does not establish recovery.

Resolve and Authenticate controls are hidden for Minor alarms. For manual alarms they appear only when the selected alarm, current role, acknowledgement and evidence permit the action. Completed alarms hide both controls. The Resolution column is separate from detailed lifecycle state.

Every completed automatic or human resolution has a durable record including System or approver IDs, occurrence, timestamps and recovery evidence. Critical records contain both approvals. Windows sound settings control audible bells; text remains usable without sound or colour.

## Requests and reports

Send status request to MS simulates an incoming ADC request. The simulator shows WAITING, then SUCCESS when it receives the response. MS has its own persistent response-confirmation banner. If not answered, connect the cabinet, use valid timestamps, start MS and send a new request.

Report scopes include operational records, combined records, incidents only, alarm resolutions only and resolution attempts. Apply refreshes the view. Select a row for a concise explanation; Inspect full evidence opens the retained original record. Export matching rows to CSV produces the short report, while Export full audit evidence explicitly includes the full evidence column. Filters combine and the end time is exclusive. Rejected attempts are not completed resolutions. Inventory rename never rewrites historical event names.

Daily reports are created in the database for completed UTC days. Today is not complete until midnight. Generate completed-day reports recovers missing days without duplicates.

## Data and reset

MS records persist in data/monitoring.sqlite3. Pending approvals are invalidated when MS restarts. Simulator nicknames and inventory persist; faults and temporary testing controls reset. To start over, close BOTH programs and move the whole data folder elsewhere. Never edit the live database. This ZIP contains no saved demonstration data.

## Source and verification

All source, tests and design notes are in source/. With Python 3.11+ and Tkinter:

    python source/simulator.py
    python source/monitoring_system.py

From source/:

    python -m unittest -v test_demo.py test_ui.py test_boundaries.py

The optional --port argument on BOTH applications can isolate a test pair from another running version.

## Scope limits

All ADCs, diagnostics, drug stock and patient identifiers are virtual. Part A integration, medication schedules, remote configuration, and refill/maintenance task workflows are deferred. Seven-day usage prediction is not implemented. Full restart negotiation, durable inbound response retries, OS time-service monitoring and production record-level authorization are not implemented. No 90-day or monthly availability demonstration is claimed; records have no automatic deletion. Recovery evidence approval freshness remains a separate 115-second limit, with diagnostic checks repeated at approval; the five-second inventory freshness threshold does not require completing two human logins within five seconds.
