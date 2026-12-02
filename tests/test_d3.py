"""D3 isolated unit tests and actual ADC -> HTTP -> HMS acceptance scenarios."""
from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection

from main import ADCSystem
from modules.dispensing import DispensingController
from modules.drawer_adapter import HardwareFault
from modules.data_store import LocalDataStore
from integration import ReliableCommunication, serve_adc
from run_d3 import IntegratedADC
from hospital_monitoring.common import stamp, utc, uid
from hospital_monitoring.monitoring import CabinetMonitor
from hospital_monitoring.communication import ADCLink
from hospital_monitoring.engine import Engine
from hospital_monitoring.storage import Records


class ADCUnitTests(unittest.TestCase):
    """Real controller with stubbed USES collaborators, no other ADC modules."""
    def setUp(self):
        self.auth, self.inventory, self.drawer, self.logger, self.modes, self.power = [Mock() for _ in range(6)]
        self.auth.isAuthenticated.return_value = True
        self.inventory.getItemPolicy.return_value = {"maximum": 2}
        self.inventory.getQuantity.return_value = 12
        self.drawer.getDrawerStatus.return_value = {"accessible_item": None}
        self.modes.getMode.return_value = "NORMAL"
        self.power.getPowerStatus.return_value = {"operational": True}
        self.controller = DispensingController(self.auth, self.inventory, self.drawer, self.logger, self.modes, self.power)

    def test_adc_u01_unauthenticated_never_unlocks(self):
        self.auth.isAuthenticated.return_value = False
        self.assertFalse(self.controller.dispense("ITEM-A", 1, "forged")[0])
        self.drawer.unlockDrawer.assert_not_called()

    def test_adc_u02_repair_and_no_power_block_access(self):
        self.modes.getMode.return_value = "REPAIR"
        self.assertFalse(self.controller.dispense("ITEM-A", 1, "s")[0])
        self.modes.getMode.return_value = "NORMAL"
        self.power.getPowerStatus.return_value = {"operational": False}
        self.assertFalse(self.controller.dispense("ITEM-A", 1, "s")[0])
        self.drawer.unlockDrawer.assert_not_called()

    def test_adc_u03_maximum_and_invalid_dose_boundaries(self):
        for dose in (-1, 0, True, 1.5, "1", 3):
            with self.subTest(dose=dose):
                self.assertFalse(self.controller.validateRequest("ITEM-A", dose, "s")[0])
        self.assertTrue(self.controller.validateRequest("ITEM-A", 2, "s")[0])

    def test_adc_u04_existing_drawer_is_exclusive(self):
        self.drawer.getDrawerStatus.return_value = {"accessible_item": "ITEM-B"}
        self.assertFalse(self.controller.dispense("ITEM-A", 1, "s")[0])
        self.drawer.unlockDrawer.assert_not_called()

    def test_adc_u05_unknown_or_insufficient_stock(self):
        self.inventory.getItemPolicy.return_value = {}
        self.assertFalse(self.controller.validateRequest("UNKNOWN", 1, "s")[0])
        self.inventory.getItemPolicy.return_value = {"maximum": 2}
        self.inventory.getQuantity.return_value = 0
        self.assertFalse(self.controller.validateRequest("ITEM-A", 1, "s")[0])

    def test_adc_u06_unlock_fault_enters_repair(self):
        self.drawer.unlockDrawer.side_effect = HardwareFault("Actuator failed")
        self.assertFalse(self.controller.dispense("ITEM-A", 1, "s")[0])
        self.modes.reportFault.assert_called_once_with("Actuator failed")
        self.assertFalse(self.controller.hasPendingRequest())

    def test_adc_u07_led_failure_preserves_pending_transaction(self):
        self.drawer.setLED.side_effect = HardwareFault("LED failed")
        self.assertFalse(self.controller.dispense("ITEM-A", 1, "s")[0])
        self.assertTrue(self.controller.hasPendingRequest())
        self.inventory.updateQuantity.assert_not_called()

    def test_adc_u08_stock_commits_on_closure_once(self):
        self.assertTrue(self.controller.dispense("ITEM-A", 2, "s")[0])
        self.controller.recordRemoval(1)
        self.inventory.updateQuantity.assert_not_called()
        self.drawer.closeDrawer.return_value = "ITEM-A"
        self.inventory.updateQuantity.return_value = 11
        self.assertEqual(11, self.controller.closeDrawer())
        self.inventory.updateQuantity.assert_called_once_with("ITEM-A", 1)
        self.assertFalse(self.controller.hasPendingRequest())


class DurableTransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "adc.json"
        self.adc = IntegratedADC(self.path)

    def test_transport_pending_survives_restart_and_requires_ack(self):
        self.adc.logger.recordEvent("Offline event")
        queued = self.adc.communication.pending()
        restarted = IntegratedADC(self.path)
        self.assertEqual(queued, restarted.communication.pending())
        restarted.communication.setConnection(True)
        self.assertEqual(queued, restarted.communication.pending())
        restarted.communication.acknowledge([m["id"] for m in queued])
        self.assertEqual([], IntegratedADC(self.path).communication.pending())

    def test_transport_ack_is_idempotent(self):
        self.adc.logger.recordEvent("one")
        ids = [m["id"] for m in self.adc.communication.pending()]
        self.assertEqual(1, self.adc.communication.acknowledge(ids)["count"])
        self.assertEqual(0, self.adc.communication.acknowledge(ids)["count"])

    def test_transport_failed_ack_keeps_pending(self):
        self.adc.logger.recordEvent("one")
        queued = self.adc.communication.pending()
        with patch.object(self.adc.store, "_save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.adc.communication.acknowledge([queued[0]["id"]])
        self.assertEqual(queued, self.adc.communication.pending())
        self.assertEqual(queued, IntegratedADC(self.path).communication.pending())

    def test_fault_persists_and_reconnect_cannot_clear_it(self):
        self.adc.modes.reportFault("lock fault")
        restarted = IntegratedADC(self.path)
        restarted.bridge.handle("snapshot", {})
        self.assertEqual("REPAIR", restarted.modes.getMode())

    def test_revocation_blocks_existing_session(self):
        session = self.adc.auth.authenticate("N002", "4321")
        self.adc.communication.setConnection(True)
        self.adc.communication.receiveAuthorizedIDs(["N001"])
        self.assertFalse(self.adc.auth.isAuthenticated(session))
        self.assertFalse(self.adc.dispensing.dispense("ITEM-A", 1, session)[0])

    def test_unprovisioned_identity_does_not_replace_ids(self):
        self.adc.communication.setConnection(True)
        for values in (["UNKNOWN"], [], [None]):
            with self.assertRaises(ValueError):
                self.adc.communication.receiveAuthorizedIDs(values)
        self.assertEqual(["N001", "N002"], self.adc.store.getRecord("authorized_ids"))

    def test_interrupted_dispense_restores_repair_and_commits_once(self):
        session = self.adc.auth.authenticate("N001", "1234")
        self.adc.dispensing.dispense("ITEM-A", 2, session)
        self.adc.dispensing.recordRemoval(2)
        restarted = IntegratedADC(self.path)
        self.assertEqual("REPAIR", restarted.modes.getMode())
        self.assertTrue(restarted.dispensing.hasPendingRequest())
        self.assertEqual(10, restarted.dispensing.closeDrawer())
        again = IntegratedADC(self.path)
        self.assertEqual(10, again.inventory.getQuantity("ITEM-A"))
        self.assertFalse(again.dispensing.hasPendingRequest())
        self.assertEqual(1, sum(e.get("type") == "dispensing" for e in again.logger.getEvents()))

    def test_failed_dispense_commit_retries_without_double_subtraction(self):
        session = self.adc.auth.authenticate("N001", "1234")
        self.adc.dispensing.dispense("ITEM-A", 2, session)
        self.adc.dispensing.recordRemoval(2)
        with patch.object(self.adc.store, "_save", side_effect=OSError("Disk full")):
            with self.assertRaises(OSError):
                self.adc.dispensing.closeDrawer()
        self.assertEqual(12, self.adc.inventory.getQuantity("ITEM-A"))
        self.assertTrue(self.adc.dispensing.hasPendingRequest())
        self.assertEqual(10, self.adc.dispensing.closeDrawer())
        with self.assertRaises(ValueError):
            self.adc.dispensing.closeDrawer()
        self.assertEqual(10, IntegratedADC(self.path).inventory.getQuantity("ITEM-A"))


class MonitoringInputTests(unittest.TestCase):
    """Input-boundary tests with a fixture observation and no real ADC/network."""
    def setUp(self):
        self.records = Records(":memory:")
        self.addCleanup(self.records.close)
        self.engine = Engine(self.records, link=Mock())
        now = stamp()
        self.snapshot = {"cabinets": {"ADC-01": {"epoch": "test", "revision": 1,
            "sentAt": now, "observedAt": now, "inventory": {"ITEM-A": 12}, "mode": "NORMAL", "faults": {}}}}
        self.engine.accept_snapshot(self.snapshot)

    def evidence(self):
        return {"cabinet": "ADC-01", "category": "Major mechanical", "occurrence": "o",
                "sentAt": stamp(), "observedAt": stamp(), "checks": {"lock_ok": True}}

    def test_hms_u01_old_diagnostic_cannot_clear_alarm(self):
        evidence = self.evidence()
        evidence["observedAt"] = stamp(utc() - timedelta(hours=1))
        with self.assertRaisesRegex(ValueError, "stale"):
            self.engine._validate_evidence(evidence)

    def test_hms_u02_wrong_correlation_is_rejected(self):
        evidence = self.evidence()
        with self.assertRaisesRegex(ValueError, "match"):
            self.engine._validate_evidence(evidence, {**evidence, "occurrence": "different"})

    def test_hms_u03_nonboolean_diagnostic_rejected(self):
        evidence = self.evidence()
        evidence["checks"] = {"lock_ok": 1}
        with self.assertRaisesRegex(ValueError, "booleans"):
            self.engine._validate_evidence(evidence)

    def test_hms_u04_malformed_event_is_logged_without_crash(self):
        self.engine.accept_snapshot({"cabinets": {}, "events": [{}]})
        self.assertTrue(any(r["outcome"] == "Malformed events" for r in self.records.rows()))

    def test_hms_u05_unknown_category_quarantined(self):
        event = {"id": uid(), "cabinet": "ADC-01", "category": "invented", "sentAt": stamp(), "observedAt": stamp()}
        self.engine.accept_snapshot({**self.snapshot, "events": [event]})
        self.assertEqual([], self.engine.alarm_views())
        self.assertTrue(any(r["outcome"] == "Unsupported alarm category" for r in self.records.rows()))

    def test_hms_u06_repeated_generic_event_has_one_durable_record(self):
        event = {"id": uid(), "cabinet": "ADC-01", "type": "event_log", "sentAt": stamp(), "observedAt": stamp()}
        self.assertTrue(self.records.record_event(event))
        self.assertFalse(self.records.record_event(event))
        self.assertEqual(1, sum(r["kind"] == "event_log" for r in self.records.rows()))

    def test_hms_u07_nonadmin_employee_update_denied(self):
        with self.assertRaises(ValueError):
            self.engine.distribute_authorized_ids({"id": "nurse", "role": "Nurse"}, ["N001"], Mock())

    def test_hms_u08_missing_receipt_not_reported_successful(self):
        self.engine._delivery({"id": "r", "cabinet": "ADC-01"}, {"received": False}, None)
        requests = [r for r in self.records.rows() if r["kind"] == "request"]
        self.assertEqual(1, len(requests))
        self.assertEqual("Delivery unconfirmed", requests[0]["outcome"])


class EndToEndTests(unittest.TestCase):
    """Actual ADC modules + actual loopback HTTP + actual HMS modules/database."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.adc = IntegratedADC(Path(self.tmp.name) / "adc.json")
        self.server = serve_adc(self.adc.bridge, 0)
        self.records = Records(Path(self.tmp.name) / "hms.sqlite3")
        self.clock = [0]
        self.engine = Engine(self.records, self.server.server_address[1], monitor=CabinetMonitor(clock=lambda: self.clock[0]))
        self.engine.start()
        self.until(lambda: self.engine.cabinet_views()[0]["connection"] == "Online")

    def tearDown(self):
        self.engine.close()
        # Drain any in-flight handler so server close never strands a UI dispatch.
        until = time.monotonic() + 0.15
        while time.monotonic() < until:
            self.adc.bridge.pump()
            time.sleep(.005)
        self.server.shutdown()
        self.server.server_close()
        self.records.close()
        self.tmp.cleanup()

    def until(self, condition, timeout=6):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.adc.bridge.pump()
            self.engine.process()
            if condition():
                return
            time.sleep(.01)
        self.fail("Integrated condition timed out")

    def request(self, fn):
        result = []
        fn(lambda ok, error: result.append((ok, error)))
        self.until(lambda: bool(result))
        self.assertIsNone(result[0][1])
        return result[0][0]

    def test_e2e01_dispense_inventory_history_and_receipt(self):
        session = self.adc.auth.authenticate("N001", "1234")
        self.assertTrue(self.adc.dispensing.dispense("ITEM-A", 2, session)[0])
        self.adc.dispensing.recordRemoval(2)
        self.adc.dispensing.closeDrawer()
        self.adc.end_session()
        self.until(lambda: self.engine.cabinet_views()[0]["inventory"]["ITEM-A"]["quantity"] == 10)
        self.until(lambda: self.adc.communication.getDeliveryStatus()["queued_messages"] == 0)
        rows = [r for r in self.records.rows() if r["kind"] == "dispensing"]
        self.assertEqual(1, len(rows))
        event = json.loads(rows[0]["detail"])
        self.assertEqual((2, 10, "N001", session), (event["quantity"], event["stock_after"], event["operator"], event["session_id"]))

    def test_e2e02_offline_operation_recovery_and_replay(self):
        self.adc.bridge.set_enabled(False)
        self.clock[0] = 16
        self.engine.process()
        self.assertEqual("Connection fault", self.engine.cabinet_views()[0]["connection"])
        session = self.adc.auth.authenticate("N001", "1234")
        self.adc.dispensing.dispense("ITEM-A", 1, session)
        self.adc.dispensing.recordRemoval(1)
        self.adc.dispensing.closeDrawer()
        self.adc.end_session()
        self.assertGreater(self.adc.communication.getDeliveryStatus()["queued_messages"], 0)
        self.adc.bridge.set_enabled(True)
        self.until(lambda: self.engine.cabinet_views()[0]["connection"] == "Online")
        self.until(lambda: self.adc.communication.getDeliveryStatus()["queued_messages"] == 0)
        self.assertEqual(11, self.engine.cabinet_views()[0]["inventory"]["ITEM-A"]["quantity"])
        self.assertEqual(1, sum(r["kind"] == "dispensing" for r in self.records.rows()))

    def test_e2e03_major_alarm_requires_repair_and_technician(self):
        self.adc.modes.reportFault("lock failed")
        key = "ADC-01|Major mechanical"
        self.until(lambda: bool(self.engine.alarm_views()))
        tech = {"id": "tech", "role": "Technician"}
        self.engine.acknowledge(key, tech)
        self.assertFalse(self.request(lambda cb: self.engine.request_recovery(key, tech, cb)))
        self.adc.modes.completeRepair()
        self.assertTrue(self.request(lambda cb: self.engine.request_recovery(key, tech, cb)))
        self.assertTrue(self.request(lambda cb: self.engine.approve_alarm(key, tech, cb)))
        self.assertEqual("Resolved", self.engine.alarm_view(key)["state"])

    def test_e2e04_critical_two_distinct_roles(self):
        self.adc.modes.reportFault("security condition", category="Critical")
        key = "ADC-01|Critical"
        self.until(lambda: bool(self.engine.alarm_views()))
        admin = {"id": "admin", "role": "Administrator"}
        tech = {"id": "tech", "role": "Technician"}
        self.engine.acknowledge(key, admin)
        self.adc.modes.completeRepair()
        self.assertTrue(self.request(lambda cb: self.engine.request_recovery(key, admin, cb)))
        self.assertFalse(self.request(lambda cb: self.engine.approve_alarm(key, admin, cb)))
        self.assertEqual("Awaiting second approval", self.engine.alarm_view(key)["state"])
        self.assertTrue(self.request(lambda cb: self.engine.approve_alarm(key, tech, cb)))
        self.assertEqual(2, len(self.engine.alarm_view(key)["approvals"]))

    def test_e2e05_minor_fault_automatically_resolves(self):
        self.adc.modes.reportFault("diagnostic condition", maintenance_required=False, category="Minor system")
        key = "ADC-01|Minor system"
        self.until(lambda: bool(self.engine.alarm_views()))
        self.adc.modes.clearMinorFault("Minor system")
        self.until(lambda: self.engine.alarm_view(key)["state"] == "Resolved")
        self.assertEqual("System", self.engine.alarm_view(key)["approver_label"])

    def test_e2e06_authorized_ids_cross_http_and_persist(self):
        admin = {"id": "admin", "role": "Administrator"}
        self.assertTrue(self.request(lambda cb: self.engine.distribute_authorized_ids(admin, ["N001"], cb)))
        self.assertEqual(["N001"], LocalDataStore(self.adc.store.path).getRecord("authorized_ids"))
        self.assertIsNone(self.adc.auth.authenticate("N002", "4321"))

    def test_e2e07_low_stock_event_reaches_hms(self):
        self.adc.store.saveRecord("inventory", {"ITEM-A": 3, "ITEM-B": 8})
        session = self.adc.auth.authenticate("N001", "1234")
        self.adc.dispensing.dispense("ITEM-A", 1, session)
        self.adc.dispensing.recordRemoval(1)
        self.adc.dispensing.closeDrawer()
        self.adc.end_session()
        self.until(lambda: any(r["kind"] == "low_inventory" for r in self.records.rows()))
        self.assertTrue(any("LOW INVENTORY" in r["change"] for r in self.engine.report_rows("Combined records")))

    def test_e2e08_http_rejects_bad_token_shape_and_route(self):
        from hospital_monitoring.common import TOKEN
        def send(method, route, body=None, token=TOKEN):
            connection = HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=3)
            try:
                connection.request(method, route, body=body,
                    headers={"X-Demo-Token": token, "Content-Type": "application/json"})
                response = connection.getresponse()
                status, result = response.status, json.loads(response.read())
                return status, result
            finally:
                connection.close()
        with ThreadPoolExecutor(max_workers=1) as pool:
            for args, expected in [(("GET", "/snapshot", None, "wrong"), 403),
                                   (("POST", "/authorized-ids", "[]"), 400),
                                   (("POST", "/ack", '{"ids":"wrong"}'), 400),
                                   (("POST", "/missing", "{}"), 404),
                                   (("POST", "/authorized-ids", '{"identifiers":["UNKNOWN"]}'), 400)]:
                future = pool.submit(send, *args)
                self.until(future.done)
                self.assertEqual(expected, future.result()[0])
        self.assertEqual(["N001", "N002"], self.adc.store.getRecord("authorized_ids"))

    def test_e2e09_hms_restart_preserves_history_without_duplicate_effects(self):
        self.adc.logger.recordEvent("restart marker")
        self.until(lambda: self.adc.communication.getDeliveryStatus()["queued_messages"] == 0)
        before = len(self.records.rows())
        self.engine.close()
        self.records.close()
        self.records = Records(Path(self.tmp.name) / "hms.sqlite3")
        self.engine = Engine(self.records, self.server.server_address[1], monitor=CabinetMonitor(clock=lambda: self.clock[0]))
        self.engine.start()
        self.until(lambda: self.engine.cabinet_views()[0]["connection"] == "Online")
        markers = [r for r in self.records.rows() if "restart marker" in r["detail"]]
        self.assertEqual(1, len(markers))
        self.assertGreaterEqual(len(self.records.rows()), before)


if __name__ == "__main__":
    unittest.main()
