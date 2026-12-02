# Implemented module interfaces

## Persistence

`source/hms/storage.py, line 41, Records.commit_alarm`

Hides: SQL schema, connection lifetime, JSON encoding and atomic transactions.

Public operations: record(kind, cabinet, actor, outcome, detail); load_state(key, default); save_states(states); commit_alarm(checkpoint, kind, cabinet, actor, outcome, detail); rows(); daily(); close().

Contract: Writes return normally only after commit. commit_alarm saves the lifecycle and audit entry together; failure rolls both back and propagates an exception. Reads are detached data.

## Alarm management

`source/hms/alarms.py, line 178, Alarms.actions`

Hides: Lifecycle representation, duplicate IDs, role permissions, evidence expiry and dual-approval policy.

Public operations: raise_alarm(event); acknowledge(key, user); begin_recovery(key, user); evidence(key, result); approve(key, user, result); actions(key, user); snapshot(key=None); invalidate(key, reason).

Contract: Invalid roles, mismatched occurrences and abnormal/expired evidence cannot resolve an alarm. actions returns three booleans: acknowledge, check recovery, authenticate approval. snapshot omits deduplication lists and internal verification clocks.

## Cabinet monitoring

`source/hms/monitoring.py, line 79, CabinetMonitor.snapshot`

Hides: Accepted observation storage, revision ordering, monotonic receipt timing and freshness/connectivity calculations.

Public operations: validate(message); ingest(cabinet_id, message); snapshot(); status(cabinet_id); checkpoint(); restore(saved); set_warning(id, message); connection_changes().

Contract: Accept messages only within inclusive +/-5-second sent-time tolerance. Data is stale strictly above 5 seconds; connection fault begins at 15 seconds without valid contact. Rejected revisions cannot poison the accepted state. Snapshots hide revision and contact-clock fields.

## Inventory policy

`source/hms/inventory.py, line 109, InventoryBook.apply`

Hides: Item backing representation, stable-ID allocation, validation, stock bounds and additive-restock rules.

Public operations: InventoryBook(items=None); snapshot(); clone(); apply(operation, item_id=None, value=None). Operations: add, rename, amount, restock, dispense.

Contract: apply validates a candidate before replacing owned state, returns item ID plus optional event data, and raises ValueError for invalid input or insufficient stock. Rename keeps identity and stock; amount changes future restocks; restock ADDS units and timestamps it. No database or GUI imports.

## Identity and sessions

`source/hms/access.py, line 71, Session.identity`

Hides: Password verification, TOTP details, identity copies and inactivity timeout.

Public operations: Access.check_password(user, password); check_factor(code); authenticate(user, password, code); Session.start(identity), touch(), identity(), require(), clear().

Contract: Administrator identity reaches the GUI callback only after code verification. Other roles skip it. Session owns the 900-second inactivity rule and returns copied identity values; background polling does not count as user activity.

## ADC communication client

`source/hms/communication.py, line 31, ADCLink.recovery`

Hides: Loopback URLs, HTTP requests, JSON and the demo peer header.

Public operations: ADCLink(port=18765); snapshot(); recovery(cabinet, category, occurrence); respond(request_id, result).

Contract: Network timeout is 1.5 seconds. Returned dictionaries are newly decoded messages; connection errors propagate. recovery requests evidence; it does not repair hardware or resolve alarms.

## Reporting

`source/hms/reporting.py, line 43, summary`

Hides: Record selection, human summaries and CSV formats.

Public operations: select(rows, scope, filters...); present(rows, names=None); summary(row); export(path, rows, full=False).

Contract: Default CSV and What changed show a concise action or actual changed fields. Full audit evidence is retained in storage and only included when full=True. Rendering a shorter report never deletes evidence.

## Application coordinator

`source/hms/engine.py, line 293, Engine.request_recovery`

Hides: Worker queue, collaborator wiring, message dispatch and use-case orchestration.

Public operations: start(); process(); close(); cabinet_views(filters...); alarm_views(user); alarm_view(key, user); acknowledge(key, user); request_recovery(key, user, callback); approve_alarm(key, user, callback); report_rows(scope, filters...); export_report(path, rows, full=False).

Contract: GUI calls this facade. Network work runs on a worker; callbacks are drained by process on the GUI thread. Domain modules decide permissions/timing; storage decides transactions. Returned views are detached display data.

## MS presentation

`source/monitoring_system.py, line 390, MonitoringWindow.check_recovery`

Hides: Tkinter widgets, pages, selection and dialogs.

Public operations: MonitoringWindow(root, records, port, engine=None); event handlers call Engine public operations. Login and AdminFactor collect credentials through Access.

Contract: UI shows business values, permitted actions and concise reports. It does not read SQL connections, module backing dictionaries, transport queues or role maps. Hiding a button supplements, but does not replace, domain authorization.

## Virtual ADC model

`source/hms/simulation.py, line 51, Simulation.inventory_action`

Hides: Virtual cabinet state, fixture JSON persistence, test clock offsets, pending requests and fault flags.

Public operations: cabinet_ids(); cabinet_view(id); set_online(id, value); connect_all(); inventory_action(...); set_nickname(...); raise_fault(...); set_normal(...); replay_alarm(id); toggle_freeze(id); request_status(id); receive_response(id, result); response(id); snapshot(); recover(request).

Contract: Owns the lock and returns deep copies. GUI and HTTP server use these operations rather than editing cabinet dictionaries. Inventory changes delegate to InventoryBook and persist before publication.

## Simulator HTTP server

`source/hms/simulator_transport.py, line 9, serve`

Hides: Server socket, route names, header checks and wire encoding.

Public operations: serve(simulation, port=18765) returns the owned HTTP server; routes call Simulation public operations.

Contract: GET /snapshot; POST /recovery; POST /response. Bind loopback only. Bad demo token is rejected. It never writes private simulator dictionaries.

## Simulator presentation

`source/simulator.py, line 234, SimulatorWindow.refresh_items`

Hides: Simulation controls, drug selection, dialogs and selected-stock display.

Public operations: SimulatorWindow(root, simulation); handlers call Simulation operations; refresh_items reads a copied cabinet view.

Contract: Current inventory text updates when a drug is selected, renamed, restocked or dispensed. The GUI never owns stock arithmetic or persistence.

## Shared presentation helpers

`source/hms/widgets.py, line 107, CategoryTooltip`

Hides: Tooltip windows, delays and Treeview hover hit-testing.

Public operations: Tooltip(widget, text); attach_tooltips(parent); CategoryTooltip(tree, column).

Contract: Button descriptions explain action/outcome. Category help is presentation of the documented policy; action permissions are supplied by Alarm Management, not computed in this module.