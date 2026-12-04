import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
from fleet import Cabinet
from main import ADCSystem

class MigrationTests(unittest.TestCase):
 def test_existing_state_keeps_stock_names_and_original_audit(self):
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'adc.json';old=ADCSystem(path)
   old.store.updateInventoryConfiguration({'ITEM-A':9,'ITEM-B':8,'ITEM-legacy':7},{'nickname':'Ward','ITEM-A':{'name':'Pills','restock_amount':40,'last_restock':'2026-12-03T10:00:00Z'}},{'ITEM-A':2,'ITEM-B':3,'ITEM-legacy':4},{'ITEM-A':3,'ITEM-B':2,'ITEM-legacy':1})
   event=old.logger.recordEvent('Original event',item='ITEM-A');a=Cabinet(path,'ADC-01')
   self.assertEqual({'Item00':9,'Item01':8,'Item02':7},a.inventory.getInventory())
   self.assertEqual('Pills',a.store.getRecord('metadata')['Item00']['name']);self.assertEqual('Ward',a.store.getRecord('metadata')['nickname'])
   self.assertEqual(event,a.store.getRecord('events')[0]);self.assertTrue(path.with_name('adc.json.pre-item-ids.bak').exists())
   self.assertEqual('Item03',a.manage('add',value='Should not become the name'));self.assertEqual('Item03',a.store.getRecord('metadata')['Item03']['name']);self.assertEqual(0,a.inventory.getQuantity('Item03'))
   again=Cabinet(path,'ADC-01');self.assertEqual(a.inventory.getInventory(),again.inventory.getInventory());self.assertEqual('Item04',again.manage('add'))
 def test_pending_drawer_and_schedule_migrate_without_double_stock_change(self):
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'adc.json';old=ADCSystem(path);session=old.auth.authenticate('N001','1234');old.dispensing.dispense('ITEM-A',2,session);old.dispensing.recordRemoval(1)
   old.store.saveRecord('schedules',[{'item':'ITEM-A','time':'2026-12-04T09:00:00Z','quantity':1}])
   a=Cabinet(path,'ADC-01');self.assertEqual('Item00',a.drawer.getDrawerStatus()['accessible_item']);self.assertEqual('REPAIR',a.modes.getMode());self.assertEqual('Item00',a.store.getRecord('schedules')[0]['item']);self.assertEqual(11,a.dispensing.closeDrawer());self.assertEqual(11,Cabinet(path,'ADC-01').inventory.getQuantity('Item00'))
 def test_cancel_dialog_no_change_and_restocks_saved_amount(self):
  import tkinter as tk
  from fleet_ui import ADCWindow
  with tempfile.TemporaryDirectory() as tmp:
   a=Cabinet(Path(tmp)/'adc.json','ADC-01');root=tk.Tk();root.withdraw()
   class Server:
    def shutdown(self):pass
    def server_close(self):pass
   app=ADCWindow(root,a,Server())
   try:
    with patch('fleet_ui.simpledialog.askstring',return_value=None):app.edit_item('rename')
    self.assertEqual('Item00',a.store.getRecord('metadata')['Item00']['name'])
    with patch('fleet_ui.simpledialog.askinteger',return_value=45):app.edit_item('amount')
    app.restock_selected();self.assertEqual(57,a.inventory.getQuantity('Item00'))
    with patch('fleet_ui.simpledialog.askstring',return_value='North'):app.nickname_dialog()
    app.tick();self.assertIn('ADC-01-North',root.title())
    app.add_item();self.assertEqual('Item02',app.item.get());self.assertEqual('Item02',a.store.getRecord('metadata')['Item02']['name'])
   finally:app.close()
