"""Verify that public observations cannot mutate the state owned by modules."""
import tempfile
import unittest
from pathlib import Path

from main import ADCSystem
from modules.user_interface import UserInterface


# These checks mutate returned snapshots, then query public interfaces again.
# They make state ownership observable without accessing private attributes.
class TestInterfaceIsolation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.adc = ADCSystem(Path(self.temp.name) / 'state.json')

    def test_session_and_system_status_cannot_change_authentication_or_hardware(self):
        session_id = self.adc.auth.authenticate('N001', '1234')
        self.adc.auth.getSession()['id'] = 'forged'
        status = self.adc.status()
        status['session']['id'] = 'forged'
        status['power']['operational'] = False
        status['drawer']['accessible_item'] = 'ITEM-B'
        self.assertTrue(self.adc.auth.isAuthenticated(session_id))
        self.assertFalse(self.adc.auth.isAuthenticated('forged'))
        self.assertTrue(self.adc.power.getPowerStatus()['operational'])
        self.assertIsNone(self.adc.drawer.getDrawerStatus()['accessible_item'])
        self.assertTrue(self.adc.dispensing.dispense('ITEM-A', 1, session_id)[0])

    def test_message_snapshots_cannot_rewrite_or_discard_offline_delivery(self):
        self.adc.set_connection(False)
        self.adc.inventory.publishInventory()
        before = self.adc.communication.getMessages()
        view = self.adc.communication.getMessages()
        view['queued'][-1]['payload']['ITEM-A'] = -99
        view['queued'].clear()
        self.adc.communication.getDeliveryStatus()['queued_messages'] = 0
        self.assertEqual(self.adc.communication.getMessages(), before)
        self.adc.set_connection(True)
        delivered = self.adc.communication.getMessages()
        self.assertEqual(delivered['queued'], [])
        self.assertEqual(delivered['sent'][:len(before['queued'])], before['queued'])
        delivered['sent'][-1]['payload']['event'] = 'tampered'
        self.assertNotEqual(self.adc.communication.getMessages(), delivered)

    def test_inventory_policy_and_storage_copies_preserve_validation(self):
        configured = {'ITEM-A': 2, 'ITEM-B': 3}
        self.adc.store.saveRecord('max_dose', configured)
        configured['ITEM-A'] = 999
        self.adc.store.getRecord('max_dose')['ITEM-A'] = 999
        self.adc.inventory.getItemPolicy('ITEM-A')['maximum'] = 999
        self.adc.inventory.getInventory()['ITEM-A'] = 0
        session_id = self.adc.auth.authenticate('N001', '1234')
        self.assertFalse(self.adc.dispensing.dispense('ITEM-A', 3, session_id)[0])
        self.assertTrue(self.adc.dispensing.dispense('ITEM-A', 2, session_id)[0])
        self.assertEqual(self.adc.inventory.getQuantity('ITEM-A'), 12)

    def test_terminal_presentation_uses_only_the_io_adapter(self):
        class RecordingAdapter:
            def __init__(self):
                self.prompts = []
                self.output = []

            def readText(self, prompt):
                self.prompts.append(prompt)
                return '2'

            def writeDisplay(self, message):
                self.output.append(message)

        adapter = RecordingAdapter()
        ui = UserInterface(adapter)
        self.assertEqual(ui.getUserRequest(), '2')
        self.assertEqual(ui.prompt('Quantity: '), '2')
        ui.displayStatus('Ready')
        self.assertEqual(adapter.prompts, ['Select an option: ', 'Quantity: '])
        self.assertEqual(adapter.output, [UserInterface.MENU, 'Ready'])


if __name__ == '__main__':
    unittest.main()
