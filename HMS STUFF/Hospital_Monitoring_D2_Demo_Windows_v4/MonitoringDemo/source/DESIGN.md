# Implemented modular design

See ../MODULAR_DESIGN.txt for the full explanation and INTERFACES.md for the implemented operations and contracts. Both contain verified locations in this version's formatted source.

MS GUI -> Engine facade -> communication, monitoring, alarms, records and reporting.
Alarm Management -> public atomic Records.commit_alarm operation.
Simulator GUI -> Simulation public operations -> InventoryBook policy.
ADCLink -> local HTTP server -> Simulation; the server and virtual model are separate modules.
Access and Session own identity verification and expiry; widgets.py owns hover presentation.

No production module reaches into another module's underscore-prefixed state. The backend connection is private to storage.py. Public snapshots are explicit detached data contracts, not references to owned state. Full resolution audit evidence contains business identities and diagnostic results, not hidden duplicate lists or monotonic verification counters.

Constructor injection in Engine and MonitoringWindow supports alternate collaborators. test_boundaries.py demonstrates an in-memory implementation of the alarm storage port and a direct virtual link, as well as checking that edits to returned views cannot mutate owners.

The normal report and CSV contain concise summaries and actual field changes; the full audit record is retained and available only through explicit inspection/export. Reports do not own or mutate alarm lifecycle data.

The current timing policy is >5 seconds stale, 15 seconds without contact for connection fault, and +/-5 seconds sent-time tolerance. Recovery approvals use their separate 115-second evidence window and fresh checks on approval. There is no Advance checks UI.

Rebuild with Python plus PyInstaller using the commands in the prior README pattern: --onedir --windowed, one build for monitoring_system.py and one for simulator.py. Keep each executable with its _internal runtime or merge identical runtime files; compare base_library.zip member contents if archive timestamps differ. No render/format helper packages are runtime dependencies.

Scope limitations in README remain in force. This reference is not a substitute for updating the team's final written D2 traceability against the submitted requirements.
