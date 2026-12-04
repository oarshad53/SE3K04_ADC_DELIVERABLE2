> Archived notes for the original single-cabinet D3 baseline. The current multi-ADC v4
> implementation and verification are described in README.md, MODULAR_DESIGN.txt,
> CHANGES_v4.txt and TEST_RESULTS.txt. Statements below about one ADC and the old UI
> describe that baseline and do not describe the current launchers.

# Deliverable 3 implementation facts and report evidence

This is supporting evidence, not the team's final report. Fill contributor names, work
division and team history from actual events. Final observed test results are in
reports/test-results.json; branch measurements are in reports/coverage.txt.

## Implemented integration

The ADC owns access and authoritative inventory. HMS owns accepted observations,
alarm lifecycle/approvals, reporting and SQLite history. run_d3.py composes both GUIs in
one Python process, but their exchange traverses actual loopback HTTP. The HTTP handlers
dispatch ADC operations to the main Tk thread; they never mutate cabinet JSON concurrently.
Only ADC-01 is integrated. The old virtual simulator is a standalone HMS test driver.

Implementation order: test the two baselines; map ADC snapshots/events to HMS inputs;
add actual HTTP routes; add durable receipts/replay; add employee-list distribution;
connect GUIs; add restart and malformed-input checks; verify regressions and GUI startup.

## Interface contract

| Route | Direction and meaning |
|---|---|
| GET /snapshot | HMS polls ADC; returns schemaVersion=1, peer=team39-adc, cabinets, events, requests |
| POST /recovery | HMS requests cabinet/category/occurrence; ADC replies with current boolean checks, identifiers and timestamps |
| POST /ack | HMS sends IDs after durable recording; ADC removes matching pending messages |
| POST /authorized-ids | Reauthenticated HMS administrator sends identifiers; ADC persists and confirms |

The server binds 127.0.0.1, default port 18765. Requests use X-Demo-Token and JSON.
POST bodies must be objects of 1..65536 bytes. Client timeout is 1.5 seconds;
application dispatch wait is at most two seconds. The shared token is demo isolation.

Each cabinet observation has epoch, revision, sentAt, observedAt, inventory, mode, faults
and nickname. Stable items remain ITEM-A/ITEM-B; HMS normalizes integer stock mappings.
Events use stable IDs, cabinet ID, type and UTC Z timestamps. Dispensing events retain
quantity, stock_after, item, session_id, operator and transaction_id. Patient identity
is not collected by ADC and is not invented. Historical event observations keep their
original time while replay uses a fresh transmission timestamp.

Only committed HMS records generate receipts. Generic event receipt ID and its audit
commit atomically. Alarm occurrence IDs suppress duplicate raises. Lost acknowledgements
leave the ADC's durable outbox intact. Connecting alone never marks an event delivered.

## Alarm and timing decisions

| Category | Required simulated recovery | Resolver |
|---|---|---|
| Minor system | diagnostic_ok | System |
| Minor mechanical | sensor_ok | System |
| Major system | storage_ok | Administrator |
| Major mechanical | lock_ok, including a closed simulated drawer | Technician |
| Operational | door_closed | Nurse |
| Critical | door_closed AND lock_ok | Distinct Administrator AND Technician |

These are simulated fault flags/drawer state, not physical sensor certification.
Fault category is selected explicitly; an unspecified category defaults to Major mechanical.
Completing ADC repair restores diagnostics but never changes HMS alarm state directly.
Acknowledgement is separate from repair and clearance. Reconnect cannot override Repair.

HMS: stale above 5 seconds; connection fault at 15 seconds without accepted contact;
sent-time tolerance +/-5 seconds. Recovery observations must be <=5 seconds old, match
the requested cabinet/category/occurrence and contain explicit booleans. The human
approval evidence window is separately 115 seconds. Each approval rechecks diagnostics.
ADC enters Offline after 5 seconds without a successful HMS snapshot request. Cached
authorization allows local operation; received revocation blocks subsequent dispensing.

## Suggested D3 safety requirements

Link these proposed IDs to the FMEA rows the team writes.

| ID | Requirement |
|---|---|
| SR-ADC-01 | Require an active session whose employee remains authorized. |
| SR-ADC-02 | Reject invalid/excessive requests; prevent concurrent drawer access. |
| SR-ADC-03 | Block dispensing during maintenance-required faults; reconnect cannot clear faults. |
| SR-ADC-04 | Commit inventory and its dispensing audit once; preserve interrupted requests across restart. |
| SR-ADC-05 | Retain outbound messages until confirmed durable HMS receipt. |
| SR-MON-01 | Reject invalid updates without overwriting accepted state. |
| SR-MON-02 | Reject stale/mismatched recovery evidence; acknowledgement never resolves a fault. |
| SR-MON-03 | Enforce category roles and two distinct required roles for Critical clearance. |
| SR-MON-04 | Commit resolution and evidence atomically; suppress repeated event effects. |
| SR-MON-05 | Restrict employee-list changes to reauthenticated administrators; report receipt uncertainty. |

## Per-part unit tests for the required report tables

Criterion: branch coverage of safety decisions, supplemented by boundaries and injected
failures. This suits guard-heavy authentication, dispensing and recovery logic. Use the
measured results; exhaustive/100% coverage is not claimed. Unit tests run without the other
system: ADC controller tests inject stub USES collaborators; HMS input tests use fixture
observations, a mock link and an isolated database. See tests/test_d3.py.

| Test method (class) | Inputs / expected observation | Traces to |
|---|---|---|
| test_adc_u01_unauthenticated_never_unlocks (ADCUnitTests) | Invalid session: reject, never unlock | FR-ATH-01/02; SR-ADC-01 |
| test_adc_u02_repair_and_no_power_block_access (ADCUnitTests) | Repair or unavailable power: reject | FR-FDT-02; FR-OPM-03; SR-ADC-03 |
| test_adc_u03_maximum_and_invalid_dose_boundaries (ADCUnitTests) | Maximum 2 accepted; 3/zero/negative/bool/noninteger rejected | FR-DSP-04; SR-ADC-02 |
| test_adc_u04_existing_drawer_is_exclusive (ADCUnitTests) | Existing ITEM-B access: no ITEM-A unlock | NFR-SFT-02; SR-ADC-02 |
| test_adc_u05_unknown_or_insufficient_stock (ADCUnitTests) | Unknown item or zero stock: reject | FR-IMS-02; SR-ADC-02 |
| test_adc_u06_unlock_fault_enters_repair (ADCUnitTests) | Unlock HardwareFault: report, no pending removal | FR-FDT-01/02; SR-ADC-03 |
| test_adc_u07_led_failure_preserves_pending_transaction (ADCUnitTests) | Unlock then LED fault: retain request, stock unchanged | FR-DSP-02; SR-ADC-03/04 |
| test_adc_u08_stock_commits_on_closure_once (ADCUnitTests) | Remove 1: unchanged before closure, one update after | FR-IMS-01; SR-ADC-04 |
| test_hms_u01_old_diagnostic_cannot_clear_alarm (MonitoringInputTests) | Current transmission, one-hour-old observation: reject | NFR-SF-03; SR-MON-02 |
| test_hms_u02_wrong_correlation_is_rejected (MonitoringInputTests) | Wrong occurrence: reject | FR-AMA-01.2; SR-MON-02 |
| test_hms_u03_nonboolean_diagnostic_rejected (MonitoringInputTests) | lock_ok=1 instead of true: reject | FR-AMA-01.2; SR-MON-02 |
| test_hms_u04_malformed_event_is_logged_without_crash (MonitoringInputTests) | Missing fields: incident, no crash | FR-REH-01.3; SR-MON-01 |
| test_hms_u05_unknown_category_quarantined (MonitoringInputTests) | Unknown category: incident, no accepted alarm | FR-AMA-01; SR-MON-01 |
| test_hms_u06_repeated_generic_event_has_one_durable_record (MonitoringInputTests) | Same ID twice: one durable record | NFR-TR-01; SR-MON-04 |
| test_hms_u07_nonadmin_employee_update_denied (MonitoringInputTests) | Nurse sends employee list: reject | NFR-SEC-01; SR-MON-05 |
| test_hms_u08_missing_receipt_not_reported_successful (MonitoringInputTests) | received=false: Delivery unconfirmed | NFR-SF-02; SR-MON-05 |

Expand selected scenarios into the assignment's inputs/expected/trace/observed/Pass-Fail
columns. Actual per-test outcomes are recorded in reports/test-results.json.
DurableTransportTests additionally verifies outbox restart, ack idempotence, disk-failure
rollback, retained faults, revocation, interrupted requests and single stock commit.
The HMS domain tests cover role restrictions, distinct Critical approvals, expiry,
freshness/contact boundaries and atomic rollback.

Within ADC, integrate bottom-up: datastore and hardware simulation -> inventory/logger/
authentication/modes -> dispensing -> composition/UI. Stub external communication.
Within HMS: Records/monitor/alarm/report policies -> Engine with injected fixture link ->
GUI. The reference simulator is a driver for HMS, not proof of cross-system integration.

## Actual whole-system tests

EndToEndTests uses actual ADC modules, real loopback HTTP client/server, actual HMS
modules and an isolated SQLite database. Contact-boundary testing injects a clock so
the 15-second boundary does not require waiting 15 wall-clock seconds.

| Test | Outcome checked |
|---|---|
| test_e2e01_dispense_inventory_history_and_receipt | Actual dispense -> HMS stock 10, structured history, confirmed outbox drain |
| test_e2e02_offline_operation_recovery_and_replay | Dispense offline -> fault indication -> recovery -> correct stock and one history record |
| test_e2e03_major_alarm_requires_repair_and_technician | Fault blocks recovery; repair and technician approval clear |
| test_e2e04_critical_two_distinct_roles | First approval leaves unresolved; second required role completes |
| test_e2e05_minor_fault_automatically_resolves | ADC diagnostics restored -> System clears HMS alarm |
| test_e2e06_authorized_ids_cross_http_and_persist | Administrator list reaches ADC, persists, revoked ID denied |
| test_e2e07_low_stock_event_reaches_hms | Stock 3 -> 2 sends warning visible in HMS report |
| test_e2e08_http_rejects_bad_token_shape_and_route | Bad token, malformed body, unsupported route and unknown employee rejected without changing authorization |
| test_e2e09_hms_restart_preserves_history_without_duplicate_effects | Reopened HMS database retains history; replay does not duplicate the marker event |

The separate --smoke-test opens both actual Tk interfaces and checks ADC inventory
arrives in HMS. It is startup evidence, not a complete usability/latency certification.

## Observed integration problems and corrective changes

Use these as technical observations, without inventing team history.

1. ADC in-memory mock and HMS fixture HTTP were incompatible. Root cause: independently
   developed application contracts. Change: explicit adapter, agreed routes/IDs/schema.
2. ADC timestamps used +00:00 while HMS requires Z and distinguishes observation from
   transmission. Change: UTC normalization and separate historical/replay timestamps.
3. ADC connection toggles marked mock messages sent without HMS receipt; queues were
   volatile. Change: durable outbox, committed receipt IDs, acknowledgement and replay.
4. ADC GUI reset data on launch. Root cause: D2 temporary-state demo. Change: persistent
   D3 entry point, while preserving/documenting the original standalone D2 interface.
5. HMS recovery ignored source observation age. Change: explicit age/correlation/boolean
   checks and negative tests. The review reproduced the prior old-observation acceptance.
6. Closure, stock save and audit forwarding had separate failure points. Change: persist
   pending requests, atomically commit inventory/audit/transaction ID and test safe retry.

Recommended process improvements: agree message and failure semantics before coding;
run cross-system contract tests early; specify receipts/restarts/idempotency alongside
the normal path. These are recommendations, not assertions about past meetings.

## Assumptions and limitations to report honestly

- One actual software ADC, nine other registered rows Unknown. Both GUIs share a process;
  process failure stops both. Independent-host deployment is not validated.
- Physical drawers, removal sensors, battery, faults and timing remain simulated.
  Manual drawer/battery time does not certify physical deadlines or battery capacity.
- Employee distribution authorizes/revokes only locally provisioned N001/N002. It does
  not provision accounts or distribute PINs. Cached authorization permits offline work.
- Interrupted access is conservatively restored as an open simulated drawer in Repair;
  an operator confirms removal before closure/reconciliation.
- Fixed accounts, shared local token and displayed TOTP are demo security, not independent
  production MFA. Fine-grained record privacy remains outside the implemented scope.
- JSON replacement and SQLite transaction logic are tested; real power-loss storage
  durability, long-duration capacity, backups and disaster recovery are not certified.
- Existing forecasting, scheduling and remote configuration backlog remains unimplemented.
  No claim of 99% monthly uptime, ninety-day live retention or exhaustive fuzzing is made.

Grounded ethics topics: offline access versus revocation; prompt acknowledgement versus
verified clearance; audit accountability versus staff privacy. Text supplements color
and sound, but no formal accessibility audit was performed. The team should choose and
justify its ethical framework in its own reflection.

## Two-window demo interface

The integrated launcher opens only ADC and HMS. Category injection/minor restoration
are in ADC. HMS displays credentials, role-fill buttons and the current admin code.
Authentication and reauthentication use inline fields; the same password, role and
code checks still apply. Alarm guidance explains the next action. Inventory opens
expanded; history loads when opened. Full evidence stays in the report panel.
