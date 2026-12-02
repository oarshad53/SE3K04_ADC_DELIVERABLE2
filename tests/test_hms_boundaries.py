"""Information-hiding and report regression checks through public interfaces."""

import ast
import csv
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from hospital_monitoring.alarms import Alarms
from hospital_monitoring.monitoring import CabinetMonitor
from hospital_monitoring.inventory import InventoryBook
from hospital_monitoring.simulation import Simulation
from hospital_monitoring.engine import Engine
from hospital_monitoring.storage import Records
from hospital_monitoring.access import Session
from hospital_monitoring import reporting
from hospital_monitoring.common import uid, stamp


class MemoryRecords:
    """A second storage implementation proves Alarms does not require SQL."""

    def __init__(self):
        self.states = {}
        self.audit = []

    def load_state(self, key, default):
        return deepcopy(self.states.get(key, default))

    def commit_alarm(self, checkpoint, kind, cabinet, actor, outcome, detail):
        self.states["alarms"] = deepcopy(checkpoint)
        self.audit.append({"kind": kind, "actor": actor, "detail": deepcopy(detail)})


class BoundaryTests(unittest.TestCase):
    def test_alarm_views_do_not_expose_or_mutate_internal_state(self):
        records = MemoryRecords()
        alarms = Alarms(records, lambda: 0)
        event = {"id": uid(), "cabinet": "ADC-01", "category": "Critical"}
        alarms.raise_alarm(event)
        key = "ADC-01|Critical"
        view = alarms.snapshot(key)
        self.assertNotIn("raise_ids", view)
        view["state"] = "Resolved"
        view["approvals"].append({"id": "fake", "role": "Administrator"})
        self.assertEqual("Active", alarms.snapshot(key)["state"])
        self.assertEqual([], alarms.snapshot(key)["approvals"])
        self.assertFalse(alarms.raise_alarm(event))

    def test_alarm_storage_is_replaceable_without_sql(self):
        records = MemoryRecords()
        alarms = Alarms(records, lambda: 0)
        event = {"id": uid(), "cabinet": "ADC-01", "category": "Minor system"}
        alarms.raise_alarm(event)
        key = "ADC-01|Minor system"
        alarms.evidence(key, {"occurrence": event["id"], "checks": {"diagnostic_ok": True}})
        self.assertEqual("Resolved", alarms.snapshot(key)["state"])
        self.assertEqual("System", records.audit[-1]["actor"])
        self.assertEqual("Resolved", Alarms(records, lambda: 0).snapshot(key)["state"])

    def test_inventory_views_and_simulator_views_are_detached(self):
        book = InventoryBook()
        view = book.snapshot()
        view["drug-001"]["quantity"] = 999
        self.assertEqual(0, book.snapshot()["drug-001"]["quantity"])
        sim = Simulation()
        view = sim.cabinet_view("ADC-01")
        view["inventory"]["drug-001"]["quantity"] = 999
        view["online"] = False
        self.assertTrue(sim.cabinet_view("ADC-01")["online"])
        self.assertEqual(0, sim.cabinet_view("ADC-01")["inventory"]["drug-001"]["quantity"])
        request = sim.request_status("ADC-01")
        wire = sim.snapshot()
        wire["requests"][0]["operation"] = "tampered"
        self.assertEqual("get_monitor_status", sim.snapshot()["requests"][0]["operation"])

    def test_monitor_snapshot_hides_clock_revision_and_backing_state(self):
        m = CabinetMonitor()
        m.ingest(
            "ADC-01",
            {
                "sentAt": stamp(),
                "observedAt": stamp(),
                "epoch": "e",
                "revision": 1,
                "inventory": {"x": 0},
                "mode": "Normal",
            },
        )
        view = m.snapshot()["ADC-01"]
        self.assertNotIn("revision", view)
        self.assertNotIn("last_contact", view)
        view["inventory"]["x"]["quantity"] = 999
        self.assertEqual(0, m.snapshot()["ADC-01"]["inventory"]["x"]["quantity"])

    def test_default_report_export_is_compact_full_audit_is_explicit(self):
        row = {
            "id": uid(),
            "time": stamp(),
            "kind": "restock",
            "cabinet": "ADC-01",
            "actor": "Simulator",
            "outcome": "Recorded",
            "detail": json.dumps(
                {
                    "drug_name": "Pills",
                    "quantity": 20,
                    "stock_after": 40,
                    "internal_evidence": "x" * 1000,
                }
            ),
        }
        self.assertEqual("Pills: added 20; stock 40", reporting.summary(row))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.csv"
            reporting.export(path, reporting.present([row]))
            with path.open(encoding="utf-8-sig", newline="") as f:
                data = list(csv.DictReader(f))
            self.assertNotIn("detail", data[0])
            self.assertNotIn("internal_evidence", path.read_text(encoding="utf-8-sig"))
            reporting.export(path, reporting.present([row]), full=True)
            self.assertIn("internal_evidence", path.read_text(encoding="utf-8-sig"))

    def test_inventory_report_records_only_changed_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            records = Records(Path(tmp) / "records.db")
            engine = Engine(records)
            sim = Simulation()
            engine.accept_snapshot(sim.snapshot())
            sim.inventory_action("ADC-01", "restock", "drug-001")
            engine.accept_snapshot(sim.snapshot())
            changes = [
                json.loads(r["detail"])
                for r in records.rows()
                if r["kind"] == "inventory" and not json.loads(r["detail"]).get("initial")
            ]
            self.assertEqual(
                {"quantity", "last_restock"}, {c["field"] for c in changes[0]["changes"]}
            )
            view = engine.cabinet_views()
            view[0]["inventory"]["drug-001"]["quantity"] = 999
            self.assertEqual(20, engine.cabinet_views()[0]["inventory"]["drug-001"]["quantity"])
            records.close()

    def test_session_owns_identity_and_expiry(self):
        clock = [0]
        session = Session(clock=lambda: clock[0])
        session.start({"id": "nurse", "role": "Nurse"})
        view = session.identity()
        view["role"] = "Administrator"
        self.assertEqual("Nurse", session.require()["role"])
        clock[0] = 900
        self.assertIsNone(session.identity())
        with self.assertRaises(ValueError):
            session.require()

    def test_no_production_module_reaches_into_another_modules_private_fields(self):
        root = Path(__file__).resolve().parent.parent
        paths = list((root / "hospital_monitoring").glob("*.py")) + [
            root / "monitoring_gui.py",
            root / "reference_simulator.py",
        ]
        violations = []
        for path in paths:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Attribute)
                    and node.attr.startswith("_")
                    and not node.attr.startswith("__")
                ):
                    if not (isinstance(node.value, ast.Name) and node.value.id == "self"):
                        violations.append(f"{path.name}:{node.lineno}: {node.attr}")
                if (
                    path.name != "storage.py"
                    and isinstance(node, ast.Import)
                    and any(a.name == "sqlite3" for a in node.names)
                ):
                    violations.append(f"{path.name}: SQL import")
        self.assertEqual([], violations)

    def test_facade_critical_recovery_and_dual_approval_end_to_end(self):
        import time

        sim = Simulation()

        class Link:
            def snapshot(self):
                return sim.snapshot()

            def recovery(self, cabinet, category, occurrence):
                return sim.recover(
                    {"cabinet": cabinet, "category": category, "occurrence": occurrence}
                )

            def respond(self, request_id, result):
                sim.receive_response(request_id, result)
                return {"received": True}

        with tempfile.TemporaryDirectory() as tmp:
            records = Records(Path(tmp) / "records.db")
            engine = Engine(records, link=Link())
            sim.raise_fault("ADC-01", "Critical")
            engine.accept_snapshot(sim.snapshot())
            key = "ADC-01|Critical"
            admin = {"id": "admin", "role": "Administrator"}
            tech = {"id": "tech", "role": "Technician"}
            engine.acknowledge(key, admin)
            sim.set_normal("ADC-01", "Critical")
            answers = []
            engine.request_recovery(key, admin, lambda value, error: answers.append((value, error)))
            engine.start()

            def until(count):
                end = time.monotonic() + 6
                while len(answers) < count and time.monotonic() < end:
                    engine.process()
                    time.sleep(0.02)
                self.assertGreaterEqual(len(answers), count)
                self.assertIsNone(answers[-1][1])

            try:
                until(1)
                self.assertTrue(answers[-1][0])
                engine.approve_alarm(
                    key, admin, lambda value, error: answers.append((value, error))
                )
                until(2)
                self.assertFalse(answers[-1][0])
                self.assertEqual("Not Resolved", engine.alarm_view(key)["resolution"])
                engine.approve_alarm(key, tech, lambda value, error: answers.append((value, error)))
                until(3)
                self.assertTrue(answers[-1][0])
                self.assertEqual("Resolved", engine.alarm_view(key)["resolution"])
                self.assertEqual("admin, tech", engine.alarm_view(key)["approver_label"])
                self.assertEqual(1, len(engine.report_rows("Alarm resolutions only")))
            finally:
                engine.close()
                records.close()


if __name__ == "__main__":
    unittest.main()
