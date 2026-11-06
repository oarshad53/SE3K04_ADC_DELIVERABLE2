"""GUI action checks: real ADCSystem, no Tk root or visible desktop required."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from main import ADCSystem
from gui import ADCGUI, GUIActions, main as gui_main


# These callers exercise gui.py GUIActions and ADCGUI with mock widgets.
# They verify presentation behavior without requiring a visible Tk window.
class TestGUIActions(unittest.TestCase):
    def test_each_gui_launch_starts_fresh_and_discards_temporary_state(self):
        paths = []

        def simulate_window(root, system):
            paths.append(system.store.path)
            self.assertEqual(system.inventory.getQuantity('ITEM-A'), 12)
            self.assertEqual(system.inventory.getQuantity('ITEM-B'), 8)
            self.assertEqual(system.logger.getEvents(30), [])
            actions = GUIActions(system)
            actions.login('N001', '1234')
            actions.dispense('ITEM-A', '2')
            actions.close_drawer('2')
            self.assertEqual(system.inventory.getQuantity('ITEM-A'), 10)

        with patch('gui.tk.Tk', return_value=Mock()), patch('gui.ADCGUI', side_effect=simulate_window):
            gui_main()
            gui_main()
        self.assertNotEqual(paths[0], paths[1])
        self.assertTrue(all(not path.exists() for path in paths))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.system = ADCSystem(Path(self.temp.name) / 'state.json')
        self.actions = GUIActions(self.system)

    def tearDown(self):
        self.temp.cleanup()

    def test_full_session_uses_existing_inventory_and_logs(self):
        self.actions.login('N001', '1234')
        self.actions.dispense('ITEM-B', '3')
        status, inventory, _ = self.actions.snapshot()
        self.assertEqual(status['drawer']['accessible_item'], 'ITEM-B')
        self.assertEqual(status['drawer']['led_on_item'], 'ITEM-B')
        self.assertEqual(inventory['ITEM-B'], 8)
        self.actions.close_drawer('2')
        self.assertEqual(self.system.inventory.getQuantity('ITEM-B'), 6)
        self.actions.end_session()
        self.assertIsNone(self.system.status()['session'])
        self.assertTrue(any(m['type'] == 'inventory_update' for m in self.system.communication.getMessages()["sent"]))

    def test_authentication_dose_and_exclusivity_cannot_be_bypassed(self):
        with self.assertRaisesRegex(ValueError, 'not authenticated'):
            self.actions.dispense('ITEM-A', '1')
        with self.assertRaisesRegex(ValueError, 'Authentication rejected'):
            self.actions.login('N001', '0000')
        self.actions.login('N001', '1234')
        with self.assertRaisesRegex(ValueError, 'maximum'):
            self.actions.dispense('ITEM-A', '3')
        self.actions.dispense('ITEM-A', '1')
        with self.assertRaisesRegex(ValueError, 'accessible'):
            self.actions.dispense('ITEM-B', '1')
        with self.assertRaisesRegex(ValueError, 'Close the current drawer'):
            self.actions.end_session()

    def test_invalid_form_values_preserve_drawer_and_inventory(self):
        self.actions.login('N001', '1234')
        for quantity in ('abc', '1.5', '0', '-1'):
            with self.assertRaises(ValueError):
                self.actions.dispense('ITEM-A', quantity)
        self.actions.dispense('ITEM-A', '1')
        for quantity in ('abc', '-1', '2'):
            with self.assertRaises(ValueError):
                self.actions.close_drawer(quantity)
        self.assertEqual(self.system.status()['drawer']['accessible_item'], 'ITEM-A')
        self.assertEqual(self.system.inventory.getQuantity('ITEM-A'), 12)
        for seconds in ('abc', 'nan', 'inf', '-1'):
            with self.assertRaises(ValueError):
                self.actions.advance_time(seconds)

    def test_recorded_total_used_by_timed_closure(self):
        self.actions.login('N001', '1234')
        self.actions.dispense('ITEM-A', '2')
        self.actions.record_removal('2')
        self.actions.record_removal('1')
        self.actions.advance_time('15')
        self.assertIsNone(self.system.status()['drawer']['accessible_item'])
        self.assertEqual(self.system.inventory.getQuantity('ITEM-A'), 11)

    def test_repair_and_maintenance_guards(self):
        with self.assertRaises(ValueError):
            self.actions.maintenance()
        with self.assertRaises(ValueError):
            self.actions.complete_repair()
        self.actions.inject_fault()
        with self.assertRaises(ValueError):
            self.actions.login('N001', '1234')
        self.assertIn('permitted', self.actions.maintenance())
        self.actions.complete_repair()
        self.actions.login('N001', '1234')
        self.actions.inject_fault()
        with self.assertRaisesRegex(ValueError, 'Repair Mode'):
            self.actions.dispense('ITEM-A', '1')

    def test_connection_and_power_controls_use_system_state(self):
        self.actions.toggle_connection()
        self.assertEqual(self.system.status()['mode'], 'OFFLINE')
        self.actions.login('N001', '1234')
        self.actions.toggle_connection()
        self.assertEqual(self.system.status()['mode'], 'NORMAL')
        self.assertEqual(self.system.status()['queued_messages'], 0)
        self.actions.end_session()
        self.actions.toggle_power()
        self.actions.advance_time('36000')
        with self.assertRaises(ValueError):
            self.actions.login('N001', '1234')
        self.actions.toggle_power()
        self.actions.login('N001', '1234')

    def test_callback_refreshes_on_success_and_rejection(self):
        window = ADCGUI.__new__(ADCGUI)
        window.system = self.system
        window.feedback = Mock()
        window.refresh = Mock()
        self.assertFalse(window.perform('Dispense', lambda: self.actions.dispense('ITEM-A', '1')))
        self.assertIn('not authenticated', window.feedback.configure.call_args.kwargs['text'])
        self.assertEqual(window.refresh.call_count, 1)
        self.assertTrue(window.perform('Login', lambda: self.actions.login('N001', '1234')))
        self.assertEqual(window.refresh.call_count, 2)
        window.perform('Request Maintenance', self.actions.maintenance)
        events = self.system.logger.getEvents(30)
        self.assertTrue(any(e['event'] == 'GUI action selected: Request Maintenance' and e['session_id'] for e in events))
        self.assertNotIn('1234', str(events))

    def test_pin_cleared_after_failed_login_callback(self):
        window = ADCGUI.__new__(ADCGUI)
        window.pin = Mock()
        window.perform = Mock(return_value=False)
        window._login()
        window.pin.set.assert_called_once_with('')

    def test_panels_refresh_dynamic_limits_timers_and_mode_indicators(self):
        window = ADCGUI.__new__(ADCGUI)
        window.system = self.system
        window.actions = self.actions
        for name in ('status_text', 'mode_indicator', 'connection_button', 'power_button', 'log', 'messages'):
            setattr(window, name, Mock())
        window.messages.get_children.return_value = []
        window.drawer_cards = {'ITEM-A': Mock(), 'ITEM-B': Mock()}
        self.system.store.saveRecord('max_dose', {'ITEM-A': 4, 'ITEM-B': 5})
        self.system.store.saveRecord('low_threshold', {'ITEM-A': 6, 'ITEM-B': 7})
        self.system.store.saveRecord('inventory', {'ITEM-A': 20, 'ITEM-B': 30})
        window.refresh()
        for item, expected in (('ITEM-A', ('20', '4', '6')), ('ITEM-B', ('30', '5', '7'))):
            text = window.drawer_cards[item].configure.call_args.kwargs['text']
            self.assertIn(f'Inventory: {expected[0]}', text)
            self.assertIn(f'Maximum quantity: {expected[1]}', text)
            self.assertIn(f'Low-inventory threshold: {expected[2]}', text)
        locked_color = window.drawer_cards['ITEM-A'].configure.call_args.kwargs['background']
        self.actions.login('N001', '1234')
        self.actions.dispense('ITEM-A', '4')
        self.actions.advance_time('5')
        window.refresh()
        card = window.drawer_cards['ITEM-A'].configure.call_args.kwargs
        self.assertIn('Remaining open time: 10 simulated seconds', card['text'])
        self.assertIn('UNLOCKED    |    LED: ON', card['text'])
        self.assertNotEqual(card['background'], locked_color)
        self.actions.close_drawer('2')
        window.refresh()
        self.assertIn('Inventory: 18', window.drawer_cards['ITEM-A'].configure.call_args.kwargs['text'])
        self.actions.inject_fault()
        self.actions.toggle_connection()
        self.actions.toggle_connection()
        window.refresh()
        self.assertIn('REPAIR MODE', window.mode_indicator.configure.call_args.kwargs['text'])
        self.assertEqual(window.mode_indicator.configure.call_args.kwargs['background'], '#fee2e2')
        self.actions.complete_repair()
        window.refresh()
        self.assertEqual(window.mode_indicator.configure.call_args.kwargs['text'], 'NORMAL MODE')

    def test_low_inventory_crossings_and_delivery_visibility(self):
        window = ADCGUI.__new__(ADCGUI)
        window.system, window.actions = self.system, self.actions
        for name in ('status_text', 'mode_indicator', 'connection_button', 'power_button', 'log', 'messages'):
            setattr(window, name, Mock())
        window.messages.get_children.return_value = []
        window.drawer_cards = {'ITEM-A': Mock(), 'ITEM-B': Mock()}
        self.system.store.saveRecord('inventory', {'ITEM-A': 3, 'ITEM-B': 2})
        window.refresh()
        for card in window.drawer_cards.values():
            self.assertNotIn('LOW INVENTORY', card.configure.call_args.kwargs['text'])
        self.actions.login('N001', '1234')
        for item, quantity, delivery in (('ITEM-A', 2, 'SENT'), ('ITEM-B', 1, 'QUEUED (offline)')):
            if item == 'ITEM-B':
                self.actions.toggle_connection()
            self.actions.dispense(item, '1')
            self.actions.close_drawer('1')
            window.refresh()
            self.assertIn('LOW INVENTORY', window.drawer_cards[item].configure.call_args.kwargs['text'])
            self.assertIn((delivery, 'low_inventory', f'{item} | quantity: {quantity}'), self.actions.monitoring_messages())
        self.actions.toggle_connection()
        window.refresh()
        rows = self.actions.monitoring_messages()
        self.assertIn(('SENT', 'low_inventory', 'ITEM-B | quantity: 1'), rows)
        self.assertFalse(any(row[0].startswith('QUEUED') for row in rows))
        self.assertEqual(sum(row[1] == 'low_inventory' for row in rows), 2)


if __name__ == '__main__':
    unittest.main()
