import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from fleet import Cabinet
class ProcedureTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'adc.json';self.a=Cabinet(self.path,'ADC-01');self.session=self.a.auth.authenticate('N001','1234');self.d=self.a.dispensing
 def tearDown(self):self.tmp.cleanup()
 def prepare(self):self.d.requestQuantity('Item00',2,self.session);self.d.openApproved()
 def test_request_open_dispense_close_and_duplicate_prevention(self):
  self.d.requestQuantity('Item00',2,self.session);self.assertIsNone(self.a.drawer.getDrawerStatus()['accessible_item']);self.assertEqual(12,self.a.inventory.getQuantity('Item00'))
  self.d.openApproved();self.assertEqual('Item00',self.a.drawer.getDrawerStatus()['accessible_item']);self.assertEqual(12,self.a.inventory.getQuantity('Item00'))
  self.assertEqual(10,self.d.dispenseApproved()['remaining']);self.assertEqual('Item00',self.a.drawer.getDrawerStatus()['accessible_item'])
  with self.assertRaises(ValueError):self.d.dispenseApproved()
  self.d.closeDrawer();self.assertIsNone(self.a.drawer.getDrawerStatus()['accessible_item']);self.assertEqual(10,self.a.inventory.getQuantity('Item00'));self.assertEqual(1,len([e for e in self.a.store.getRecord('events') if e.get('type')=='dispensing']))
 def test_invalid_request_and_close_without_dispensing(self):
  for count in [0,-1,True,3,1.2]:
   with self.assertRaises(ValueError):self.d.requestQuantity('Item00',count,self.session)
   self.assertEqual('Request dispense',self.d.workflowView()['stage'])
  self.prepare();self.d.closeDrawer();self.assertEqual(12,self.a.inventory.getQuantity('Item00'))
 def test_lost_authorization_blocks_actual_dispense(self):
  self.prepare();self.a.store.saveRecord('authorized_ids',['N002'])
  with self.assertRaises(ValueError):self.d.dispenseApproved()
  self.assertEqual(12,self.a.inventory.getQuantity('Item00'));self.d.closeDrawer()
 def test_restart_after_dispense_never_subtracts_twice(self):
  self.prepare();self.d.dispenseApproved();b=Cabinet(self.path,'ADC-01')
  self.assertEqual('REPAIR',b.modes.getMode());self.assertEqual(10,b.inventory.getQuantity('Item00'))
  with self.assertRaises(ValueError):b.dispensing.dispenseApproved()
  b.dispensing.closeDrawer();self.assertEqual(10,b.inventory.getQuantity('Item00'))
 def test_failed_commit_preserves_stock_and_can_retry(self):
  self.prepare()
  with patch.object(self.a.store,'_save',side_effect=OSError('disk full')):
   with self.assertRaises(OSError):self.d.dispenseApproved()
  self.assertEqual(12,self.a.inventory.getQuantity('Item00'));self.assertEqual('Drawer open',self.d.workflowView()['stage']);self.assertEqual(10,self.d.dispenseApproved()['remaining'])
 def test_timed_close_after_dispense_does_not_repeat(self):
  self.prepare();self.d.dispenseApproved();self.d.advanceTime(15);self.assertEqual(10,self.a.inventory.getQuantity('Item00'));self.assertEqual('Request dispense',self.d.workflowView()['stage'])
 def test_popup_retry_controls_and_completion(self):
  import tkinter as tk
  from fleet_ui import ADCWindow
  class Server:
   def shutdown(self):pass
   def server_close(self):pass
  root=tk.Tk();root.withdraw();app=ADCWindow(root,self.a,Server())
  try:
   with patch('fleet_ui.simpledialog.askinteger',side_effect=[3,2]) as ask,patch('fleet_ui.messagebox.showerror') as error:
    app.request_dispense();self.assertEqual(2,ask.call_count);error.assert_called_once();self.assertIn('Maximum per request: 2',ask.call_args.args[1]);self.assertIn('Current inventory: 12',ask.call_args.args[1])
   app.open_drawer();self.assertEqual('normal',str(app.dispense_button['state']))
   with patch('fleet_ui.messagebox.showinfo') as complete:app.dispense_requested();complete.assert_called_once()
   self.assertEqual(10,self.a.inventory.getQuantity('Item00'));app.close_drawer();self.assertEqual('Request dispense',self.d.workflowView()['stage'])
  finally:app.close()
