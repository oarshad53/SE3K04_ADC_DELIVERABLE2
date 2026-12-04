import unittest,tempfile,time
from pathlib import Path
from unittest.mock import patch
from fleet import Cabinet,FleetLink,serve_adc
from hospital_monitoring.storage import Records
from hospital_monitoring.access import Access,otp
from fleet_ui import MSWindow,ADCWindow
class InterfaceRevisionTests(unittest.TestCase):
 def test_temporary_account_ms_and_adc_pin_expiry(self):
  with tempfile.TemporaryDirectory() as tmp:
   access=Access();admin={'id':'admin','role':'Administrator'};access.create_employee(admin,'Nurse','newuser','unique-MS-password','unique-MS-password')
   self.assertEqual('Nurse',access.authenticate('newuser','unique-MS-password')['role'])
   with self.assertRaises(ValueError):Access().authenticate('newuser','unique-MS-password')
   adc=Cabinet(Path(tmp)/'state.json','ADC-01');adc.auth.replaceTemporaryAccounts([{'username':'newuser','pin':'7890','role':'Nurse'}]);session=adc.auth.authenticate('newuser','7890');self.assertTrue(adc.auth.isAuthenticated(session))
   self.assertNotIn('newuser',adc.store.getRecord('authorized_ids'));self.assertNotIn('newuser',adc.store.getRecord('demo_pins'))
   with patch('modules.authentication.time.monotonic',return_value=time.monotonic()+6):self.assertFalse(adc.auth.isAuthenticated(session))
   access.clear_employees()
   with self.assertRaises(ValueError):access.authenticate('newuser','unique-MS-password')
 def test_admin_only_and_duplicate_account_validation(self):
  access=Access()
  with self.assertRaises(ValueError):access.create_employee({'role':'Nurse'},'Nurse','new','pw','pw')
  for role,name,pw,repeat in [('Administrator','new','pw','pw'),('Nurse','admin','pw','pw'),('Nurse','new','pw','other')]:
   with self.assertRaises(ValueError):access.create_employee({'role':'Administrator'},role,name,pw,repeat)
 def test_management_and_battery_and_logins_layout(self):
  import tkinter as tk
  with tempfile.TemporaryDirectory() as tmp:
   root=tk.Tk();root.withdraw();adc=Cabinet(Path(tmp)/'adc.json','ADC-02');server=serve_adc(adc.bridge,0);view=ADCWindow(root,adc,server)
   window=tk.Toplevel(root);records=Records(Path(tmp)/'ms.db');link=FleetLink({'ADC-02':server.server_address[1]});ms=MSWindow(window,records,link)
   def pump(predicate):
    end=time.monotonic()+9
    while time.monotonic()<end:
     root.update()
     if predicate():return
     time.sleep(.01)
    self.fail('UI integration timeout')
   try:
    pump(lambda:ms.engine.cabinet_views()[1]['connection']=='Online')
    self.assertEqual('Logins',view.inventory.master.master.tab(0,'text'));self.assertEqual('Battery',ms.cabtree['columns'][3]);self.assertEqual('100%',ms.battery_label(ms.engine.cabinet_views()[1]))
    ms.signed_in({'id':'admin','role':'Administrator'});ms.target.set('ADC-02');ms.refresh_management();self.assertEqual('Item00',ms.management_tree.selection()[0])
    self.assertEqual(str(ms.target._tk),str(window.tk))
    ms.send_management('restock','Item00',23);pump(lambda:adc.inventory.getQuantity('Item00')==35 and 'confirmed' in ms.management_status.get())
    ms.create_employee('Technician','newtech','techpassword','techpassword','6789');pump(lambda:adc.auth.authenticate('newtech','6789') is not None)
    self.assertEqual('Technician',ms.access.authenticate('newtech','techpassword')['role'])
    self.assertEqual('pack',ms.employee_button.winfo_manager());ms.logout();self.assertEqual('',ms.employee_button.winfo_manager())
   finally:
    ms.close();records.close();view.close()
