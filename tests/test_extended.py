"""Boundary, fault, persistence, and menu checks using isolated state files."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from main import ADCSystem, run_interactive
from modules.drawer_adapter import HardwareFault, MedicationDrawerAdapter
from modules.user_io_adapter import UserIOAdapter


# Boundary and injected-fault checks exercise public module operations.
# Start here when changing timers, limits, or repair policy.
class ExtendedADC(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'state.json'
        self.adc = ADCSystem(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def open_drawer(self, item='ITEM-A', dose=2):
        session = self.adc.auth.authenticate('N001', '1234')
        self.assertTrue(self.adc.dispensing.dispense(item, dose, session)[0])
        return session

    def test_dose_boundaries_and_authentication(self):
        self.assertFalse(self.adc.dispensing.dispense('ITEM-A', 1, None)[0])
        for pin in ('', '123', '12345', 'abcd', '0000'):
            self.assertIsNone(self.adc.auth.authenticate('N001', pin))
        session = self.adc.auth.authenticate('N001', '1234')
        for dose in (0, -1, True, 1.5, '1', 3):
            self.assertFalse(self.adc.dispensing.dispense('ITEM-A', dose, session)[0])
        self.assertFalse(self.adc.dispensing.dispense('UNKNOWN', 1, session)[0])
        self.assertTrue(self.adc.dispensing.dispense('ITEM-A', 2, session)[0])
        self.assertEqual(self.adc.drawer.getDrawerStatus()['led_on_item'], 'ITEM-A')

    def test_other_drawer_and_insufficient_stock(self):
        session = self.open_drawer('ITEM-B', 3)
        self.assertEqual(self.adc.drawer.getDrawerStatus()['accessible_item'], 'ITEM-B')
        self.assertEqual(self.adc.drawer.getDrawerStatus()['led_on_item'], 'ITEM-B')
        self.adc.dispensing.closeDrawer()
        self.adc.inventory.updateQuantity('ITEM-B', 8)
        self.assertFalse(self.adc.dispensing.dispense('ITEM-B', 1, session)[0])

    def test_timer_limits_early_close_and_removal(self):
        for duration in (0, -1, 16, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                MedicationDrawerAdapter(duration)
        self.open_drawer()
        self.adc.dispensing.recordRemoval(2)
        self.adc.advance_time(14.9)
        self.assertEqual(self.adc.inventory.getQuantity('ITEM-A'), 12)
        self.adc.advance_time(.1)
        self.assertEqual(self.adc.inventory.getQuantity('ITEM-A'), 10)
        self.assertIsNone(self.adc.drawer.getDrawerStatus()['led_on_item'])
        session = self.adc.auth.getSession()['id']
        self.adc.dispensing.dispense('ITEM-A', 1, session)
        self.adc.dispensing.closeDrawer()
        self.adc.advance_time(15)
        self.assertEqual(self.adc.inventory.getQuantity('ITEM-A'), 10)

    def test_invalid_time_cannot_poison_timer_or_battery(self):
        self.open_drawer()
        self.adc.set_power(False)
        for target in (self.adc.advance_time, self.adc.drawer.advanceTime, self.adc.power.advanceTime):
            for seconds in (-1, float('nan'), float('inf'), float('-inf')):
                with self.subTest(target=target.__qualname__, seconds=seconds):
                    with self.assertRaises(ValueError):
                        target(seconds)
        self.assertEqual(self.adc.drawer.getDrawerStatus()['elapsed_seconds'], 0)
        self.assertEqual(self.adc.power.getPowerStatus()['battery_remaining_seconds'], 36000)

    def test_removal_validation_and_session_logging(self):
        session = self.open_drawer()
        for count in (-1, True, 1.5, 3):
            with self.assertRaises(ValueError):
                self.adc.dispensing.recordRemoval(count)
        self.adc.dispensing.recordRemoval(1)
        events = self.adc.logger.getEvents(30)
        self.assertTrue(any('removal' in e['event'].lower() and e['session_id'] == session for e in events))
        self.adc.dispensing.closeDrawer()
        self.assertEqual(self.adc.inventory.getQuantity('ITEM-A'), 11)

    def test_failed_ids_logged_individually_without_pin(self):
        for _ in range(2):
            self.assertIsNone(self.adc.auth.authenticate('UNKNOWN', '9876'))
        events = self.adc.logger.getEvents(30)
        self.assertEqual(sum('Unsuccessful employee ID' in e['event'] for e in events), 2)
        self.assertNotIn('9876', json.dumps(events))
        for e in events:
            self.assertIsNotNone(datetime.fromisoformat(e['timestamp']).tzinfo)

    def test_unlock_fault_is_logged_and_blocks_dispensing(self):
        session = self.adc.auth.authenticate('N001', '1234')
        self.adc.drawer.injectUnlockFault()
        self.assertFalse(self.adc.dispensing.dispense('ITEM-A', 1, session)[0])
        self.assertEqual(self.adc.modes.getMode(), 'REPAIR')
        self.assertIsNone(self.adc.drawer.getDrawerStatus()['accessible_item'])
        self.assertTrue(any('actuator' in e['event'] for e in self.adc.logger.getEvents(30)))

    def test_close_fault_is_logged_and_enters_repair(self):
        self.open_drawer()
        with patch.object(self.adc.drawer, 'closeDrawer', side_effect=HardwareFault('Close actuator failed')):
            with self.assertRaises(RuntimeError):
                self.adc.dispensing.closeDrawer()
        self.assertEqual(self.adc.modes.getMode(), 'REPAIR')
        self.assertEqual(self.adc.drawer.getDrawerStatus()['accessible_item'], 'ITEM-A')
        self.assertTrue(self.adc.dispensing.hasPendingRequest())

    def test_timed_close_fault_is_logged_and_enters_repair(self):
        self.open_drawer()
        with patch.object(self.adc.drawer, 'closeDrawer', side_effect=HardwareFault('Timed close failed')):
            with self.assertRaises(RuntimeError):
                self.adc.advance_time(15)
        self.assertEqual(self.adc.modes.getMode(), 'REPAIR')

    def test_led_failure_preserves_request_for_safe_closure(self):
        session = self.adc.auth.authenticate('N001', '1234')
        with patch.object(self.adc.drawer, 'setLED', side_effect=HardwareFault('LED failed')):
            self.assertFalse(self.adc.dispensing.dispense('ITEM-A', 1, session)[0])
        self.adc.dispensing.closeDrawer()
        self.assertFalse(self.adc.dispensing.hasPendingRequest())
        self.assertEqual(self.adc.inventory.getQuantity('ITEM-A'), 12)

    def test_repair_offline_precedence_and_power_exhaustion(self):
        session = self.adc.auth.authenticate('N001', '1234')
        self.adc.modes.reportFault('minor', maintenance_required=False)
        self.assertEqual(self.adc.modes.getMode(), 'NORMAL')
        self.adc.modes.reportFault('major')
        self.adc.set_connection(False)
        self.assertEqual(self.adc.modes.getMode(), 'REPAIR')
        self.assertFalse(self.adc.dispensing.dispense('ITEM-A', 1, session)[0])
        self.adc.modes.completeRepair()
        self.assertEqual(self.adc.modes.getMode(), 'OFFLINE')
        with self.assertRaises(ValueError):
            self.adc.modes.completeRepair()
        self.adc.set_power(False)
        self.adc.advance_time(35999)
        self.assertTrue(self.adc.power.getPowerStatus()['operational'])
        self.adc.advance_time(1)
        self.assertFalse(self.adc.power.getPowerStatus()['operational'])
        self.assertFalse(self.adc.dispensing.dispense('ITEM-A', 1, session)[0])
        self.adc.set_power(True)
        self.assertTrue(self.adc.power.getPowerStatus()['operational'])

    def test_no_inventory_message_for_nonexistent_session(self):
        before = len(self.adc.communication.getMessages()["sent"])
        with self.assertRaises(ValueError):
            self.adc.end_session()
        self.assertEqual(len(self.adc.communication.getMessages()["sent"]), before)

    def test_low_threshold_and_offline_delivery(self):
        self.adc.set_connection(False)
        self.adc.inventory.updateQuantity('ITEM-A', 9)
        self.assertFalse(any(m['type'] == 'low_inventory' for m in self.adc.communication.getMessages()["queued"]))
        self.adc.inventory.updateQuantity('ITEM-A', 1)
        self.assertEqual(sum(m['type'] == 'low_inventory' for m in self.adc.communication.getMessages()["queued"]), 1)
        self.adc.inventory.publishInventory()
        self.adc.set_connection(True)
        self.assertEqual(self.adc.communication.getMessages()["queued"], [])
        self.assertTrue(any(m['type'] == 'inventory_update' for m in self.adc.communication.getMessages()["sent"]))

    def test_persistence_across_actual_process_restart_and_old_logs(self):
        session = self.open_drawer()
        self.adc.dispensing.recordRemoval(2)
        self.adc.dispensing.closeDrawer()
        self.adc.end_session()
        self.adc.communication.receiveAuthorizedIDs(['N001'])
        self.adc.store.saveRecord('events', {'timestamp': (datetime.now(timezone.utc)-timedelta(days=31)).isoformat(),
                                            'session_id': session, 'event': 'old retained event'})
        code = ('import json,sys; from main import ADCSystem; a=ADCSystem(sys.argv[1]); '
                'print(json.dumps([a.inventory.getQuantity("ITEM-A"),a.logger.getEvents(32),'
                'a.store.getRecord("authorized_ids"),a.auth.getSession()]))')
        proc = subprocess.run([sys.executable, '-c', code, str(self.path)], capture_output=True, text=True, check=True)
        quantity, events, ids, active = json.loads(proc.stdout)
        self.assertEqual(quantity, 10)
        self.assertTrue(any(e['event'] == 'old retained event' for e in events))
        self.assertEqual(ids, ['N001'])
        self.assertIsNone(active)

    def test_windows_pin_masks_and_backspaces(self):
        with patch('modules.user_io_adapter.os.name', 'nt'), patch('msvcrt.getwch', side_effect=list('12\b234\r')):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(UserIOAdapter().readPIN(), '1234')
        self.assertEqual(output.getvalue().count('*'), 5)
        self.assertNotIn('1234', output.getvalue())

    def test_windows_pin_ctrl_c_cancels(self):
        with patch('modules.user_io_adapter.os.name', 'nt'), patch('msvcrt.getwch', side_effect=['\x03', '\r']):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
                UserIOAdapter().readPIN()

    def test_interactive_normal_and_invalid_inputs(self):
        answers = ['nonsense', '2', 'ITEM-A', 'oops', '5', 'nan', '5', '-1',
                   '1', 'N001', '2', 'ITEM-A', '2', '3', '1', '4', '7', '8', '14', '6',
                   '9', '9', '10', '11', '12', '13', '15', '0']
        with patch('main.ADCSystem', return_value=self.adc), patch('builtins.input', side_effect=answers), \
             patch.object(self.adc.hardware_io, 'readPIN', return_value='1234'), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            run_interactive()
        text = output.getvalue()
        self.assertIn('Unknown menu choice', text)
        self.assertIn('APPROVED', text)
        self.assertIn('Simulation closed.', text)
        self.assertEqual(self.adc.inventory.getQuantity('ITEM-A'), 11)
        events = self.adc.logger.getEvents(30)
        for choice in ('7', '8', '14'):
            self.assertTrue(any(e['event'] == f'Menu action selected: {choice}' and e['session_id'] for e in events))


if __name__ == '__main__':
    unittest.main()
