"""Independent ADC instances, routed HTTP and authoritative cabinet management."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import datetime as dt
import time
from uuid import uuid4
from main import ADCSystem
from integration import ReliableCommunication, ADCBridge, serve_adc
from hospital_monitoring.communication import ADCLink
from hospital_monitoring.common import stamp, utc

IDS=[f'ADC-{i:02}' for i in range(1,11)]
def port_for(cabinet): return 18800+IDS.index(cabinet)+1

class Cabinet(ADCSystem):
    def __init__(self,path,cabinet):
        if cabinet not in IDS: raise ValueError('Choose ADC-01 through ADC-10')
        super().__init__(path,communication_factory=ReliableCommunication,ordered_items=True)
        self.cabinet=cabinet;self.offset=0;self.frozen=None
        self.bridge=CabinetBridge(self);self.modes.setConnection(False)
    def toggle_link(self):
        self.bridge.set_enabled(not self.communication.isEnabled())
        return 'Link enabled' if self.communication.isEnabled() else 'Link disabled'
    def request_status(self):
        request={'id':str(uuid4()),'cabinet':self.cabinet,'operation':'get_monitor_status','sentAt':stamp(),'observedAt':stamp()}
        pending=self.store.getRecord('status_requests');pending.append(request);self.store.saveRecord('status_requests',pending)
        return 'MS status request queued'
    def manage(self,operation,item=None,value=None):
        if self.dispensing.hasPendingRequest(): raise ValueError('Close the drawer before changing inventory/configuration')
        inventory=self.inventory.getInventory();meta=self.store.getRecord('metadata');policy=self.store.getRecord('max_dose');threshold=self.store.getRecord('low_threshold')
        if operation=='nickname':
            name=str(value).strip()
            if len(name)>32 or any(ord(c)<32 for c in name):raise ValueError('Nickname: up to 32 printable characters')
            meta['nickname']=name
        elif operation=='add':
            import re
            number=max((int(key[4:]) for key in inventory if re.fullmatch(r'Item[0-9]{2,}',key)),default=-1)+1
            item=f'Item{number:02}'
            inventory[item]=0;policy[item]=2;threshold[item]=3
            meta[item]={'name':item,'last_restock':None,'restock_amount':20}
        elif item not in inventory:raise ValueError('Unknown item')
        elif operation=='rename':
            name=str(value).strip()
            if not name or len(name)>50 or any(ord(c)<32 for c in name):raise ValueError('Name: 1-50 printable characters')
            meta.setdefault(item,{})['name']=name
        elif operation in ('amount','restock','maximum','threshold'):
            if type(value) is not int or value<0 or (operation!='threshold' and value==0):raise ValueError('Enter a valid whole number')
            if operation=='amount':meta.setdefault(item,{})['restock_amount']=value
            if operation=='restock':
                inventory[item]+=value;meta.setdefault(item,{})['last_restock']=stamp()
            if operation=='maximum':policy[item]=value
            if operation=='threshold':threshold[item]=value
        else:raise ValueError('Unknown operation')
        # Single file replacement for the related records, through datastore-owned transaction.
        self.store.updateInventoryConfiguration(inventory,meta,policy,threshold)
        self.logger.recordEvent('Cabinet management: '+operation,type='restock' if operation=='restock' else 'configuration',item=item,quantity=value if operation=='restock' else None,stock_after=inventory.get(item),drug_name=meta.get(item,{}).get('name',item),change={'operation':operation,'value':value})
        return item

class CabinetBridge(ADCBridge):
    def handle(self,operation,data):
        cabinet=self.system.cabinet
        if operation=='temporary_accounts':
            if not self.system.communication.isEnabled():raise ConnectionError('ADC link disabled')
            return self.system.auth.replaceTemporaryAccounts(data.get('accounts'))
        if operation=='response':
            responses=self.system.store.getRecord('status_responses');responses[data['request_id']]=data['result'];self.system.store.saveRecord('status_responses',responses)
            pending=self.system.store.getRecord('status_requests');self.system.store.saveRecord('status_requests',[r for r in pending if r['id']!=data['request_id']])
            return {'received':True}
        if operation=='manage':
            if not self.system.communication.isEnabled():raise ConnectionError('ADC link disabled')
            if data.get('cabinet')!=cabinet:raise ValueError('Wrong cabinet')
            # Local demo token only. UI requires admin reauthentication for management.
            op=data.get('operation')
            if op=='test':
                v=data.get('value',{});action=v.get('action')
                if action=='alarm':self.system.modes.reportFault('Remote demo fault',maintenance_required=not v['category'].startswith('Minor'),category=v['category'])
                elif action=='normal':
                    if v['category'].startswith('Minor'):self.system.modes.clearMinorFault(v['category'])
                    else:
                        if self.system.dispensing.hasPendingRequest():raise ValueError('Close drawer first')
                        self.system.modes.completeRepair()
                elif action=='freeze':self.system.frozen=None if self.system.frozen else stamp()
                elif action=='skew':self.system.offset=v.get('seconds',0)
                elif action=='power':self.system.set_power(self.system.power.getPowerStatus()['source']!='DIRECT')
                else:raise ValueError('Unsupported test')
                return {'received':True}
            if op=='schedules':
                entries=data.get('value')
                if not isinstance(entries,list) or any(not isinstance(x,dict) or not all(k in x for k in ('item','time','quantity')) or x['item'] not in self.system.inventory.getInventory() or type(x['quantity']) is not int or x['quantity']<=0 for x in entries):raise ValueError('Schedules require item, time and positive quantity')
                for entry in entries:dt.datetime.fromisoformat(entry['time'].replace('Z','+00:00'))
                self.system.store.saveRecord('schedules',entries)
                self.system.logger.recordEvent('Schedule received (informational only)',type='schedule',entries=entries)
                return {'received':True}
            result=self.system.manage(op,data.get('item'),data.get('value'))
            return {'received':True,'item':result}
        # Base adapter validates ADC-01; translate only at this boundary, not in domain identity.
        translated=dict(data)
        if operation=='recovery':
            if data.get('cabinet')!=cabinet:raise ValueError('Wrong cabinet')
            translated['cabinet']='ADC-01'
        value=super().handle(operation,translated)
        if operation=='snapshot':
            c=value['cabinets'].pop('ADC-01');value['cabinets'][cabinet]=c
            for e in value['events']:e['cabinet']=cabinet
            value['requests']=[{**r,'sentAt':stamp()} for r in self.system.store.getRecord('status_requests')]
            meta=self.system.store.getRecord('metadata');status=self.system.status()
            c['nickname']=meta.get('nickname','')
            c['inventory']={key:{'name':meta.get(key,{}).get('name',key),'quantity':count,'last_restock':meta.get(key,{}).get('last_restock'),'restock_amount':meta.get(key,{}).get('restock_amount',20)} for key,count in self.system.inventory.getInventory().items()}
            c['telemetry']={**status,'policies':{key:self.system.inventory.getItemPolicy(key) for key in c['inventory']},'schedules':self.system.store.getRecord('schedules'),'status_responses':self.system.store.getRecord('status_responses')}
            sent=stamp(utc()+dt.timedelta(seconds=self.system.offset));c['sentAt']=sent;c['observedAt']=self.system.frozen or sent
            for event in value['events']:event['sentAt']=sent
        if operation=='recovery':value['cabinet']=cabinet
        return value

class FleetLink:
    def __init__(self,endpoints=None):
        self.links={key:ADCLink(port) for key,port in (endpoints or {key:port_for(key) for key in IDS}).items()}
        self.temporary_accounts=[];self.target=IDS[0];self.paused=False;self.routes={};self.errors={}
    def snapshot(self):
        if self.paused:raise ConnectionError('MS polling paused by test control')
        result={'schemaVersion':1,'peer':'team39-adc','cabinets':{},'events':[],'requests':[]}
        def read(pair):
            key,link=pair
            try:
                link.request('/temporary-accounts',{'accounts':list(self.temporary_accounts)})
                return key,link.snapshot(),None
            except Exception as exc:return key,None,str(exc)
        # Independent endpoints sampled concurrently; a failed ADC does not serialize ten timeouts.
        with ThreadPoolExecutor(max_workers=10) as pool:
            for key,data,error in pool.map(read,self.links.items()):
                if error:self.errors[key]=error;continue
                if set(data.get('cabinets',{}))!={key}:self.errors[key]='Cabinet identity mismatch';continue
                self.errors.pop(key,None);result['cabinets'].update(data['cabinets'])
                for event in data.get('events',[]):
                    if event.get('cabinet')==key:self.routes[event['id']]=key;result['events'].append(event)
                for request in data.get('requests',[]):
                    if request.get('cabinet')==key:self.routes[request['id']]=key;result['requests'].append(request)
        if not result['cabinets']:raise ConnectionError('No ADC endpoints available')
        return result
    def recovery(self,cabinet,category,occurrence):return self.links[cabinet].recovery(cabinet,category,occurrence)
    def acknowledge(self,identifiers):
        groups={}
        for event in identifiers:
            if event in self.routes:groups.setdefault(self.routes[event],[]).append(event)
        for key,ids in groups.items():
            if self.links[key].acknowledge(ids).get('received') is not True:raise ConnectionError('Receipt unconfirmed')
        return {'received':True}
    def authorize_ids(self,identifiers):return self.authorize_ids_for(self.target,identifiers)
    def authorize_ids_for(self,cabinet,identifiers):return self.links[cabinet].authorize_ids(identifiers)
    def manage(self,cabinet,operation,item,value):return self.links[cabinet].request('/manage',{'cabinet':cabinet,'operation':operation,'item':item,'value':value})
    def respond(self,request_id,result):return self.links[self.routes[request_id]].respond(request_id,result)

    def add_employee(self,username,pin,role):
        self.temporary_accounts.append({'username':username,'pin':pin,'role':role})

    def clear_employees(self):
        self.temporary_accounts.clear()
