"""Run: python -m unittest -v test_demo.py"""

import tempfile
import unittest
from pathlib import Path
from hospital_monitoring.storage import Records
from hospital_monitoring.alarms import Alarms
from hospital_monitoring.monitoring import CabinetMonitor
from hospital_monitoring.common import CATEGORIES, FAULTS, uid, stamp
from hospital_monitoring import reporting
from hospital_monitoring.access import Access, otp


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.r = Records(Path(self.temp.name) / "test.db")
        self.time = 0
        self.a = Alarms(self.r, lambda: self.time)

    def tearDown(self):
        self.r.close()
        self.temp.cleanup()

    def raised(self, category):
        event = {"id": uid(), "cabinet": "ADC-01", "category": category}
        self.a.raise_alarm(event)
        return "ADC-01|" + category, event

    def evidence(self, key, normal=True):
        a = self.a.snapshot()[key]
        return {
            "cabinet": "ADC-01",
            "category": a["category"],
            "occurrence": a["occurrence"],
            "checks": {k: normal for k in FAULTS[a["category"]][1]},
            "sentAt": stamp(),
            "observedAt": stamp(),
        }

    def test_minor_auto_resolves_without_ack(self):
        for category in CATEGORIES[:2]:
            key, _ = self.raised(category)
            self.a.evidence(key, self.evidence(key))
            self.assertEqual("Resolved", self.a.snapshot()[key]["state"])
        logs = [r for r in self.r.rows() if r["kind"] == "resolution"]
        self.assertEqual(2, len(logs))
        self.assertTrue(all(r["actor"] == "System" for r in logs))

    def test_major_role_checks_and_record(self):
        key, _ = self.raised("Major system")
        user = {"id": "admin", "role": "Administrator"}
        self.a.acknowledge(key, user)
        self.a.evidence(key, self.evidence(key))
        with self.assertRaises(ValueError):
            self.a.approve(key, {"id": "tech", "role": "Technician"}, self.evidence(key))
        self.assertTrue(self.a.approve(key, user, self.evidence(key)))
        self.assertEqual(1, len(reporting.select(self.r.rows(), "Alarm resolutions only")))

    def test_all_manual_category_roles(self):
        for cat, role in [("Major mechanical", "Technician"), ("Operational", "Nurse")]:
            key, _ = self.raised(cat)
            user = {"id": role, "role": role}
            self.a.acknowledge(key, user)
            self.a.evidence(key, self.evidence(key))
            self.assertTrue(self.a.approve(key, user, self.evidence(key)))

    def test_critical_two_distinct_approvals(self):
        key, _ = self.raised("Critical")
        admin = {"id": "a", "role": "Administrator"}
        tech = {"id": "t", "role": "Technician"}
        self.a.acknowledge(key, admin)
        self.a.evidence(key, self.evidence(key))
        self.assertFalse(self.a.approve(key, admin, self.evidence(key)))
        with self.assertRaises(ValueError):
            self.a.approve(key, {"id": "a", "role": "Technician"}, self.evidence(key))
        self.assertTrue(self.a.approve(key, tech, self.evidence(key)))
        self.assertEqual(2, len(self.a.snapshot()[key]["approvals"]))

    def test_duplicate_and_repeat_raise(self):
        key, e = self.raised("Critical")
        u = {"id": "a", "role": "Administrator"}
        self.a.acknowledge(key, u)
        self.a.evidence(key, self.evidence(key))
        self.a.approve(key, u, self.evidence(key))
        self.assertFalse(self.a.raise_alarm(e))
        self.assertEqual(1, len(self.a.snapshot()[key]["approvals"]))
        self.a.raise_alarm({**e, "id": uid()})
        self.assertEqual([], self.a.snapshot()[key]["approvals"])
        self.assertFalse(self.a.snapshot()[key]["ack"])

    def test_fault_and_expiry_prevent_resolution(self):
        key, _ = self.raised("Major system")
        u = {"id": "a", "role": "Administrator"}
        self.a.acknowledge(key, u)
        self.assertFalse(self.a.evidence(key, self.evidence(key, False)))
        self.a.evidence(key, self.evidence(key))
        self.time = 116
        with self.assertRaises(ValueError):
            self.a.approve(key, u, self.evidence(key))

    def test_transaction_failure_does_not_resolve(self):
        key, _ = self.raised("Minor system")
        original = self.r._append
        self.r._append = lambda *args: (_ for _ in ()).throw(
            RuntimeError("Injected storage failure")
        )
        with self.assertRaises(RuntimeError):
            self.a.evidence(key, self.evidence(key))
        self.assertEqual("Active", self.a.snapshot()[key]["state"])
        self.r._append = original
        self.a.evidence(key, self.evidence(key))
        self.assertEqual(1, len(reporting.select(self.r.rows(), "Alarm resolutions only")))

    def test_bad_timestamp_does_not_poison_revision(self):
        from datetime import timedelta
        from hospital_monitoring.common import utc

        clock = [0]
        m = CabinetMonitor(clock=lambda: clock[0])
        msg = {
            "sentAt": stamp(),
            "observedAt": stamp(),
            "revision": 1,
            "epoch": "x",
            "inventory": {"ITEM-A": 10},
            "mode": "Normal",
        }
        m.ingest("ADC-01", msg)
        with self.assertRaises(ValueError):
            m.ingest(
                "ADC-01", {**msg, "revision": 999, "sentAt": stamp(utc() + timedelta(seconds=10))}
            )
        self.assertTrue(m.ingest("ADC-01", {**msg, "revision": 2}))
        self.assertFalse(m.ingest("ADC-01", {**msg, "revision": 2}))
        clock[0] = 16
        self.assertEqual("Connection fault", m.status("ADC-01")[0])
        self.assertEqual("Stale", m.status("ADC-01")[1])

    def test_authentication_and_otp(self):
        auth = Access()
        self.assertEqual(
            "Administrator", auth.authenticate("admin", "AdminDemo2026!", otp())["role"]
        )
        with self.assertRaises(ValueError):
            auth.authenticate("admin", "AdminDemo2026!", "bad")

    def test_persistence(self):
        key, _ = self.raised("Minor mechanical")
        self.a.evidence(key, self.evidence(key))
        b = Alarms(self.r, lambda: 0)
        self.assertEqual("Resolved", b.snapshot()[key]["state"])

    def test_transport_and_request_response(self):
        from reference_simulator import Simulation, serve
        from hospital_monitoring.communication import ADCLink

        sim = Simulation()
        server = serve(sim, 0)
        try:
            link = ADCLink(server.server_address[1])
            self.assertEqual(3, len(link.snapshot()["cabinets"]))
            sim.raise_fault("ADC-01", "Critical")
            r = link.recovery("ADC-01", "Critical", "test")
            self.assertFalse(all(r["checks"].values()))
            sim.set_normal("ADC-01", "Critical")
            self.assertTrue(all(link.recovery("ADC-01", "Critical", "test")["checks"].values()))
            self.assertTrue(link.respond("r1", {"status": "Succeeded"})["received"])
            self.assertEqual({"status": "Succeeded"}, sim.response("r1"))
        finally:
            server.shutdown()
            server.server_close()

    def test_engine_end_to_end_auto_resolution_and_incidents(self):
        from reference_simulator import Simulation, serve
        from hospital_monitoring.engine import Engine
        import time

        sim = Simulation()
        server = serve(sim, 0)
        engine = Engine(self.r, server.server_address[1])
        engine.start()

        def until(predicate):
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                engine.process()
                if predicate():
                    return
                time.sleep(0.05)
            self.fail("Timed out waiting for engine scenario")

        try:
            until(
                lambda: engine.cabinet_views()[0]["inventory"].get("drug-001", {}).get("quantity")
                == 0
            )
            sim.raise_fault("ADC-01", "Minor mechanical")
            key = "ADC-01|Minor mechanical"
            until(lambda: any(a["id"] == key for a in engine.alarm_views()))
            sim.set_normal("ADC-01", "Minor mechanical")
            until(lambda: engine.alarm_view(key)["state"] == "Resolved")
            self.assertEqual(1, len(reporting.select(self.r.rows(), "Alarm resolutions only")))
            sim.set_clock_offset("ADC-01", 10)
            until(lambda: bool(engine.cabinet_views()[0]["warning"]))
            sim.set_clock_offset("ADC-01", 0)
            until(lambda: not engine.cabinet_views()[0]["warning"])
            self.assertTrue(reporting.select(self.r.rows(), "Incidents only"))
        finally:
            engine.close()
            server.shutdown()
            server.server_close()

    def test_five_second_tolerance_boundaries(self):
        from unittest.mock import patch
        from datetime import datetime, timezone, timedelta

        at = datetime(2026, 11, 5, tzinfo=timezone.utc)
        m = CabinetMonitor()
        with patch("hospital_monitoring.monitoring.utc", return_value=at):
            for offset in (-5, 5):
                age = m.validate(
                    {
                        "sentAt": stamp(at + timedelta(seconds=offset)),
                        "observedAt": stamp(at + timedelta(seconds=offset)),
                    }
                )
                self.assertGreaterEqual(age, 0)
            for offset in (-5.001, 5.001, -10, 10):
                with self.assertRaises(ValueError):
                    m.validate(
                        {"sentAt": stamp(at + timedelta(seconds=offset)), "observedAt": stamp(at)}
                    )

    def test_partial_cabinet_and_nickname_report_filter(self):
        self.r.record("inventory", "ADC-01", "ADC", "Updated", {})
        self.r.record("inventory", "ADC-09", "ADC", "Updated", {})
        self.assertEqual(
            "ADC-01",
            reporting.select(self.r.rows(), "Combined records", cabinet="01")[0]["cabinet"],
        )
        self.assertEqual(2, len(reporting.select(self.r.rows(), "Combined records", cabinet="adc")))
        self.assertEqual(
            "ADC-09",
            reporting.select(
                self.r.rows(), "Combined records", cabinet="north", names={"ADC-09": "North Ward"}
            )[0]["cabinet"],
        )

    def test_nickname_persistence_and_identity(self):
        from reference_simulator import Simulation

        path = Path(self.temp.name) / "nicknames.json"
        s = Simulation(path)
        s.set_nickname("ADC-01", "North Ward")
        snap = s.snapshot()
        self.assertEqual("North Ward", snap["cabinets"]["ADC-01"]["nickname"])
        self.assertIn("ADC-01", snap["cabinets"])
        self.assertEqual("North Ward", Simulation(path).cabinet_view("ADC-01")["nickname"])
        with self.assertRaises(ValueError):
            s.set_nickname("ADC-01", "bad\nname")
        s.set_nickname("ADC-01", "")
        self.assertEqual("", Simulation(path).cabinet_view("ADC-01")["nickname"])

    def test_contextual_alarm_actions(self):
        admin = {"id": "a", "role": "Administrator"}
        tech = {"id": "t", "role": "Technician"}
        key, _ = self.raised("Minor system")
        self.assertEqual((True, False, False), self.a.actions(key, admin))
        key, _ = self.raised("Critical")
        self.a.acknowledge(key, admin)
        self.assertEqual((False, True, False), self.a.actions(key, admin))
        self.a.evidence(key, self.evidence(key))
        self.assertEqual((False, False, True), self.a.actions(key, admin))
        self.a.approve(key, admin, self.evidence(key))
        self.assertEqual((False, False, False), self.a.actions(key, admin))
        self.assertEqual((False, False, True), self.a.actions(key, tech))
        self.time = 116
        self.assertEqual((False, True, False), self.a.actions(key, tech))

    def test_inventory_additive_restock_rename_dispense_and_persistence(self):
        from reference_simulator import Simulation

        path = Path(self.temp.name) / "inventory.json"
        s = Simulation(inventory_path=path)
        key = "ADC-01"
        item = "drug-001"
        self.assertEqual(5, len(s.cabinet_view(key)["inventory"]))
        self.assertTrue(
            all(
                v["quantity"] == 0 and v["last_restock"] is None
                for v in s.cabinet_view(key)["inventory"].values()
            )
        )
        s.inventory_action(key, "rename", item, "Pills")
        s.inventory_action(key, "amount", item, "1000")
        self.assertEqual(0, s.cabinet_view(key)["inventory"][item]["quantity"])
        s.inventory_action(key, "restock", item)
        s.inventory_action(key, "restock", item)
        self.assertEqual(2000, s.cabinet_view(key)["inventory"][item]["quantity"])
        restocked = s.cabinet_view(key)["inventory"][item]["last_restock"]
        s.inventory_action(key, "dispense", item, "2")
        s.inventory_action(key, "rename", item, "New Pills")
        self.assertEqual(1998, s.cabinet_view(key)["inventory"][item]["quantity"])
        self.assertEqual(restocked, s.cabinet_view(key)["inventory"][item]["last_restock"])
        added = s.inventory_action(key, "add")
        self.assertEqual("drug-006", added)
        self.assertEqual(0, s.cabinet_view(key)["inventory"][added]["quantity"])
        self.assertEqual(5, len(s.cabinet_view("ADC-02")["inventory"]))
        reloaded = Simulation(inventory_path=path)
        self.assertEqual(s.cabinet_view(key)["inventory"], reloaded.cabinet_view(key)["inventory"])

    def test_invalid_inventory_changes_do_not_change_stock(self):
        from reference_simulator import Simulation

        s = Simulation()
        key = "ADC-01"
        item = "drug-001"
        for invalid in ("-1", "0", "2.5", "text"):
            with self.assertRaises(ValueError):
                s.inventory_action(key, "amount", item, invalid)
        with self.assertRaises(ValueError):
            s.inventory_action(key, "dispense", item, "1")
        with self.assertRaises(ValueError):
            s.inventory_action(key, "rename", item, "")
        self.assertEqual(0, s.cabinet_view(key)["inventory"][item]["quantity"])
        self.assertEqual([], s.snapshot()["events"])

    def test_inventory_restock_event_reaches_history(self):
        from reference_simulator import Simulation
        from hospital_monitoring.engine import Engine

        s = Simulation()
        engine = Engine(self.r)
        s.inventory_action("ADC-01", "rename", "drug-001", "Pills")
        s.inventory_action("ADC-01", "restock", "drug-001")
        engine.accept_snapshot(s.snapshot())
        engine.process()
        self.assertEqual(20, engine.cabinet_views()[0]["inventory"]["drug-001"]["quantity"])
        self.assertEqual(1, len([r for r in self.r.rows() if r["kind"] == "restock"]))

    def test_freshness_and_connection_boundaries_are_independent(self):
        from unittest.mock import patch
        from datetime import datetime, timezone, timedelta

        at = datetime(2026, 11, 6, tzinfo=timezone.utc)
        m = CabinetMonitor()
        clock = [0]
        m.now = lambda: clock[0]
        msg = {
            "sentAt": stamp(at),
            "observedAt": stamp(at),
            "epoch": "x",
            "revision": 1,
            "inventory": {},
            "mode": "Normal",
        }
        with patch("hospital_monitoring.monitoring.utc", return_value=at):
            m.ingest("ADC-01", msg)
        c = "ADC-01"
        clock[0] = 5
        self.assertEqual(("Online", "Fresh", 5), m.status(c))
        clock[0] = 5.01
        self.assertEqual(("Online", "Stale"), m.status(c)[:2])
        clock[0] = 15
        self.assertEqual(("Connection fault", "Stale"), m.status(c)[:2])
        # A valid new contact with an old frozen observation restores Online only.
        with patch("hospital_monitoring.monitoring.utc", return_value=at + timedelta(seconds=15)):
            m.ingest("ADC-01", {**msg, "sentAt": stamp(at + timedelta(seconds=15)), "revision": 2})
        self.assertEqual(("Online", "Stale"), m.status(c)[:2])

    def test_alarm_category_explanations(self):
        from hospital_monitoring.common import alarm_category_help

        self.assertIn("No unresolved", alarm_category_help("Normal"))
        self.assertIn("System", alarm_category_help("Minor system"))
        self.assertIn("Administrator", alarm_category_help("Major system"))
        self.assertIn("Technician", alarm_category_help("Major mechanical"))
        self.assertIn("Nurse", alarm_category_help("Operational"))
        self.assertIn("two different people", alarm_category_help("Critical"))


if __name__ == "__main__":
    unittest.main()
