import unittest,tempfile,time
from pathlib import Path
from fleet import Cabinet,FleetLink,serve_adc
from hospital_monitoring.engine import Engine
from hospital_monitoring.storage import Records
class FleetTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.adcs={k:Cabinet(Path(self.tmp.name)/k/'adc.json',k) for k in ['ADC-01','ADC-02']};self.servers={k:serve_adc(a.bridge,0) for k,a in self.adcs.items()};self.link=FleetLink({k:s.server_address[1] for k,s in self.servers.items()});self.records=Records(Path(self.tmp.name)/'ms.db');self.engine=Engine(self.records,link=self.link);self.engine.start();self.wait(lambda:all(c['connection']=='Online' for c in self.engine.cabinet_views()[:2]))
 def tearDown(self):
  self.engine.close()
  for i in range(15):
   for a in self.adcs.values():a.bridge.pump()
   time.sleep(.01)
  for s in self.servers.values():s.shutdown();s.server_close()
  self.records.close();self.tmp.cleanup()
 def wait(self,p):
  end=time.monotonic()+9
  while time.monotonic()<end:
   for a in self.adcs.values():a.bridge.pump()
   self.engine.process()
   if p():return
   time.sleep(.01)
  self.fail('Multi ADC condition timeout')
 def request(self,fn):
  results=[];fn(lambda ok,error:results.append((ok,error)));self.wait(lambda:results);self.assertTrue(results[0][0],results[0])
 def test_inventory_management_is_targeted(self):
  self.request(lambda cb:self.engine.manage_cabinet({'id':'admin','role':'Administrator'},'ADC-02','restock','Item00',25,cb));self.assertEqual(37,self.adcs['ADC-02'].inventory.getQuantity('Item00'));self.assertEqual(12,self.adcs['ADC-01'].inventory.getQuantity('Item00'));self.wait(lambda:self.engine.cabinet_views()[1]['inventory']['Item00']['quantity']==37)
  self.request(lambda cb:self.engine.manage_cabinet({'id':'admin','role':'Administrator'},'ADC-02','rename','Item00','Pills',cb));self.wait(lambda:self.engine.cabinet_views()[1]['inventory']['Item00']['name']=='Pills')
  self.adcs['ADC-02'].manage('nickname',value='North');self.wait(lambda:self.engine.cabinet_views()[1]['label']=='ADC-02-North')
 def test_failure_isolation_and_replay(self):
  self.adcs['ADC-02'].bridge.set_enabled(False);self.adcs['ADC-01'].manage('restock','Item00',5);self.wait(lambda:self.engine.cabinet_views()[0]['inventory']['Item00']['quantity']==17)
  self.adcs['ADC-02'].manage('restock','Item00',3);self.adcs['ADC-02'].bridge.set_enabled(True);self.wait(lambda:self.engine.cabinet_views()[1]['inventory']['Item00']['quantity']==15);self.wait(lambda:self.adcs['ADC-02'].communication.getDeliveryStatus()['queued_messages']==0)
 def test_recovery_identity_and_telemetry(self):
  a=self.adcs['ADC-02'];a.modes.reportFault('fault',category='Major mechanical');self.wait(lambda:any(x['cabinet']=='ADC-02' for x in self.engine.alarm_views()));alarm=next(x for x in self.engine.alarm_views() if x['cabinet']=='ADC-02');a.modes.completeRepair();user={'id':'tech','role':'Technician'};self.engine.acknowledge(alarm['id'],user)
  self.request(lambda cb:self.engine.request_recovery(alarm['id'],user,cb));self.request(lambda cb:self.engine.approve_alarm(alarm['id'],user,cb));self.assertEqual('Resolved',self.engine.alarm_view(alarm['id'])['state']);self.assertIn('power',self.engine.cabinet_views()[1]['telemetry'])
 def test_employee_target_and_schedule(self):
  self.request(lambda cb:self.engine.distribute_authorized_ids({'id':'admin','role':'Administrator'},['N001'],cb,cabinet='ADC-02'));self.assertEqual(['N001'],self.adcs['ADC-02'].store.getRecord('authorized_ids'));self.assertEqual(['N001','N002'],self.adcs['ADC-01'].store.getRecord('authorized_ids'))
  self.request(lambda cb:self.engine.manage_cabinet({'id':'admin','role':'Administrator'},'ADC-02','schedules',None,[{'item':'Item00','time':'2026-12-04T09:00:00Z','quantity':1}],cb));self.assertEqual(1,len(self.adcs['ADC-02'].store.getRecord('schedules')))
 def test_adc_requests_ms_status(self):
  self.adcs['ADC-02'].request_status();self.wait(lambda:bool(self.adcs['ADC-02'].store.getRecord('status_responses')))
  self.assertEqual('Succeeded',next(iter(self.adcs['ADC-02'].store.getRecord('status_responses').values()))['status'])
 def test_new_procedure_stock_reaches_ms_before_close(self):
  adc=self.adcs['ADC-02'];session=adc.auth.authenticate('N001','1234');adc.dispensing.requestQuantity('Item00',2,session);adc.dispensing.openApproved();adc.dispensing.dispenseApproved()
  self.wait(lambda:self.engine.cabinet_views()[1]['inventory']['Item00']['quantity']==10)
  self.assertEqual('Item00',adc.drawer.getDrawerStatus()['accessible_item']);adc.dispensing.closeDrawer();self.assertEqual(10,adc.inventory.getQuantity('Item00'))
 def test_invalid_inventory_preserves_stock(self):
  a=self.adcs['ADC-01'];before=a.inventory.getInventory()
  with self.assertRaises(ValueError):a.manage('restock','Item00',-1)
  self.assertEqual(before,a.inventory.getInventory());self.assertTrue(all(x['estimated_units_per_day'] is None for x in self.engine.usage_forecast()))
if __name__=='__main__':unittest.main()
class ForecastAndFilterTests(unittest.TestCase):
 def test_normalized_interval_and_medication_filters(self):
  from hospital_monitoring.reporting import select
  rows=[{'time':'2026-12-01T10:00:00.000Z','kind':'dispensing','cabinet':'ADC-01','actor':'N001','outcome':'Recorded','detail':'{"item":"Item00","drug_name":"Pills","patient":"P1"}'}]
  self.assertEqual(1,len(select(rows,'Combined records',start='2026-12-01T11:00:00+01:00',end='2026-12-01T10:00:01Z',patient='P1',medication='pills')))
  self.assertEqual([],select(rows,'Combined records',end='2026-12-01T10:00:00Z'))
 def test_seven_complete_day_average_excludes_today(self):
  import datetime as dt
  with tempfile.TemporaryDirectory() as directory:
   records=Records(Path(directory)/'ms.db');engine=Engine(records);today=dt.datetime.now(dt.timezone.utc).date()
   rows=[{'time':(today-dt.timedelta(days=8)).isoformat()+'T00:00:00Z','kind':'inventory','cabinet':'ADC-01','detail':'{}'}, {'time':(today-dt.timedelta(days=1)).isoformat()+'T00:00:00Z','kind':'dispensing','cabinet':'ADC-01','detail':'{"item":"Item00","quantity":14}'}]
   from unittest.mock import patch
   with patch.object(records,'rows',return_value=rows),patch.object(engine,'cabinet_views',return_value=[{'id':'ADC-01','inventory':{'Item00':{}}}]):self.assertEqual(2,engine.usage_forecast()[0]['estimated_units_per_day'])
   records.close()

class TenCabinetTests(unittest.TestCase):
 def test_ten_independent_endpoints(self):
  from fleet import IDS
  with tempfile.TemporaryDirectory() as directory:
   cabinets={k:Cabinet(Path(directory)/k/'adc.json',k) for k in IDS};servers={k:serve_adc(a.bridge,0) for k,a in cabinets.items()};link=FleetLink({k:s.server_address[1] for k,s in servers.items()});records=Records(Path(directory)/'ms.db');engine=Engine(records,link=link);engine.start()
   try:
    until=time.monotonic()+10
    while time.monotonic()<until:
     for a in cabinets.values():a.bridge.pump()
     engine.process()
     if all(c['connection']=='Online' for c in engine.cabinet_views()):break
     time.sleep(.01)
    self.assertEqual(10,sum(c['connection']=='Online' for c in engine.cabinet_views()))
    cabinets['ADC-10'].manage('restock','Item01',100)
    self.assertEqual(108,cabinets['ADC-10'].inventory.getQuantity('Item01'));self.assertEqual(8,cabinets['ADC-01'].inventory.getQuantity('Item01'))
   finally:
    engine.close()
    for _ in range(20):
     for a in cabinets.values():a.bridge.pump()
     time.sleep(.01)
    for server in servers.values():server.shutdown();server.server_close()
    records.close()
