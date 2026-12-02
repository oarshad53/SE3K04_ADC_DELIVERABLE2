# Version 4 changes

- Selected drug current inventory and last-restock status visible in the simulator.
- Reports show concise actual changes; normal CSV omits large evidence details.
- Full evidence retained with separate inspection and audit-export operations.
- All SQL/transaction details private to Records; alarm transition and audit commit share one public atomic operation.
- Alarm policy, permissions, priority, available actions and lifecycle private to Alarms.
- CabinetMonitor returns copied read models and hides receipt clocks/revision state.
- Access.Session owns copied identity and inactivity expiry.
- Engine is the public application facade; GUI no longer accesses domain backing state, network queues or database connection.
- InventoryBook owns stock representation and validation; Simulation, HTTP server and simulator GUI are separate modules.
- New boundary tests include copied-view safety, storage replacement, no foreign private-field access, concise/audit export separation and critical end-to-end facade workflow.
- Root MODULAR_DESIGN.txt and seven-page DEMO_GUIDE.docx added, aligned to the supplied rubric with verified code locations.
