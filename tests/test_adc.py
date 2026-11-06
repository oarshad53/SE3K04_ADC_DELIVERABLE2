"""Run from project root with: python -m unittest discover -s tests -v"""
import tempfile
import unittest
from pathlib import Path

from main import ADCSystem
from modules.data_store import LocalDataStore


# These end-to-end checks call main.py ADCSystem and its public collaborators.
# Use closure, reconnect, and repair scenarios to check a changed contract.
class TestADC(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "adc_state.json"
        self.adc = ADCSystem(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def login(self):
        session = self.adc.auth.authenticate("N001", "1234")
        self.assertTrue(session)
        return session

    def test_valid_and_invalid_authentication(self):
        self.assertIsNone(self.adc.auth.authenticate("UNKNOWN", "1234"))
        self.assertIsNone(self.adc.auth.authenticate("N001", "0000"))
        self.assertTrue(self.adc.logger.getEvents(30))
        self.login()

    def test_dispense_and_persist_inventory_after_closure(self):
        session = self.login()
        ok, _ = self.adc.dispensing.dispense("ITEM-A", 2, session)
        self.assertTrue(ok)
        self.adc.dispensing.recordRemoval(2)
        self.assertEqual(self.adc.inventory.getQuantity("ITEM-A"), 12)
        self.adc.dispensing.closeDrawer()
        self.assertEqual(self.adc.inventory.getQuantity("ITEM-A"), 10)
        self.adc.end_session()
        self.assertEqual(LocalDataStore(self.path).getRecord("inventory", "ITEM-A"), 10)

    def test_reject_excess_quantity_and_double_drawer(self):
        session = self.login()
        self.assertFalse(self.adc.dispensing.dispense("ITEM-A", 3, session)[0])
        self.assertTrue(self.adc.dispensing.dispense("ITEM-A", 1, session)[0])
        self.assertFalse(self.adc.dispensing.dispense("ITEM-B", 1, session)[0])
        self.assertEqual(self.adc.drawer.getDrawerStatus()["accessible_item"], "ITEM-A")

    def test_timer_closes_drawer_and_does_not_change_inventory_if_none_removed(self):
        session = self.login()
        self.assertTrue(self.adc.dispensing.dispense("ITEM-A", 1, session)[0])
        self.adc.advance_time(14)
        self.assertEqual(self.adc.drawer.getDrawerStatus()["accessible_item"], "ITEM-A")
        self.adc.advance_time(1)
        self.assertIsNone(self.adc.drawer.getDrawerStatus()["accessible_item"])
        self.assertEqual(self.adc.inventory.getQuantity("ITEM-A"), 12)

    def test_monitoring_offline_and_recovery(self):
        self.adc.set_connection(False)
        self.assertEqual(self.adc.modes.getMode(), "OFFLINE")
        self.adc.logger.recordEvent("An offline event")
        self.assertGreater(len(self.adc.communication.getMessages()["queued"]), 0)
        self.assertEqual(self.adc.auth.authenticate("N001", "1234") is not None, True)
        self.adc.set_connection(True)
        self.assertEqual(self.adc.modes.getMode(), "NORMAL")
        self.assertEqual(len(self.adc.communication.getMessages()["queued"]), 0)
        self.assertTrue(self.adc.communication.getMessages()["sent"])

    def test_fault_and_repair_guard(self):
        self.assertFalse(self.adc.modes.maintenancePermitted())
        self.adc.modes.reportFault("Simulated fault")
        self.assertEqual(self.adc.modes.getMode(), "REPAIR")
        self.assertTrue(self.adc.modes.maintenancePermitted())
        self.adc.modes.completeRepair()
        self.assertEqual(self.adc.modes.getMode(), "NORMAL")

    def test_backup_power_duration(self):
        self.adc.set_power(False)
        self.assertTrue(self.adc.power.getPowerStatus()["operational"])
        self.adc.advance_time(9 * 3600)
        self.assertEqual(self.adc.power.getPowerStatus()["battery_remaining_seconds"], 3600)
        self.assertTrue(self.adc.power.getPowerStatus()["operational"])

    def test_unauthorized_id_list_update_requires_connection(self):
        self.adc.set_connection(False)
        with self.assertRaises(ConnectionError):
            self.adc.communication.receiveAuthorizedIDs(["N001"])
        self.adc.set_connection(True)
        self.adc.communication.receiveAuthorizedIDs(["N001"])
        self.assertIsNone(self.adc.auth.authenticate("N002", "4321"))


if __name__ == "__main__":
    unittest.main()
