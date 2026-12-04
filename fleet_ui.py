"""Separate native interfaces. No hardware or clinical execution is connected."""
import argparse,json,sys,time,socket
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox,simpledialog
from fleet import Cabinet,FleetLink,IDS,port_for,serve_adc
from hospital_monitoring.common import CATEGORIES,stamp
from hospital_monitoring.storage import Records
from hospital_monitoring.engine import Engine
from hospital_monitoring.widgets import Tooltip
from hospital_monitoring.access import otp
from monitoring_gui import MonitoringWindow
from app_style import apply_style

def home():
    if getattr(sys,'frozen',False):return Path(sys.executable).parent
    directory=Path(__file__).resolve().parent
    return directory.parent if directory.name=='source' else directory

def button(parent,text,command,helptext):
    b=ttk.Button(parent,text=text,command=command);b.pack(side='left',padx=3,pady=3);Tooltip(b,helptext);return b

def field(parent,label,var,width=12,show=""):
    ttk.Label(parent,text=label).pack(side='left');ttk.Entry(parent,textvariable=var,width=width,show=show).pack(side='left',padx=4)

class ADCWindow:
    def __init__(self,root,system,server):
        from gui import GUIActions
        self.root=root;self.system=system;self.server=server;self.actions=GUIActions(system);self.closed=False
        apply_style(root)
        root.title(system.cabinet+' | ADC');root.geometry(f'{min(1240,root.winfo_screenwidth()-40)}x{min(940,root.winfo_screenheight()-85)}');root.minsize(900,650)
        main=ttk.Frame(root,padding=12);main.pack(fill='both',expand=True)
        self.cabinet_title=tk.StringVar(value=system.cabinet+' - Automated Dispensing Cabinet')
        ttk.Label(main,textvariable=self.cabinet_title,font=('Segoe UI',19,'bold')).pack(anchor='w')
        naming=ttk.LabelFrame(main,text='Cabinet identity',padding=5);naming.pack(fill='x',pady=4)
        self.cabinet_name=tk.StringVar();ttk.Label(naming,textvariable=self.cabinet_name).pack(side='left',padx=5)
        button(naming,'Set cabinet nickname',self.nickname_dialog,'Name this ADC. Its permanent ADC number stays unchanged; MS shows the nickname after it.')
        self.summary=tk.StringVar();ttk.Label(main,textvariable=self.summary).pack(anchor='w',pady=5)
        self.feedback=tk.StringVar(value='Ready. Log in with N001 / 1234 or N002 / 4321.');ttk.Label(main,textvariable=self.feedback,foreground='#125c90',wraplength=1000).pack(anchor='w')
        tabs=ttk.Notebook(main);tabs.pack(fill='both',expand=True)
        logins=ttk.Frame(tabs,padding=10);control=ttk.Frame(tabs,padding=10);stock=ttk.Frame(tabs,padding=10);stats=ttk.Frame(tabs,padding=10)
        tabs.add(logins,text='Logins');tabs.add(control,text='Dispensing');tabs.add(stock,text='Inventory & configuration');tabs.add(stats,text='All statistics & event history')
        row=ttk.Frame(logins);row.pack(fill='x');self.employee=tk.StringVar(value='N001');self.pin=tk.StringVar(value='1234')
        field(row,'Employee',self.employee);field(row,'PIN',self.pin,show='*')
        button(row,'Login',lambda:self.run(lambda:self.actions.login(self.employee.get(),self.pin.get())),'Validate employee and PIN; establish an ADC session.')
        button(row,'End session',lambda:self.run(self.actions.end_session),'Require closed drawer, publish inventory and end session.')
        ttk.Label(logins,text='Demo: N001 / 1234 or N002 / 4321. Temporary employees created in MS use their username and ADC PIN.\nTemporary access expires within five seconds when MS closes or stops refreshing it.',wraplength=1050).pack(anchor='w',pady=12)
        self.adc_login_status=tk.StringVar();ttk.Label(logins,textvariable=self.adc_login_status,font=('Segoe UI',12,'bold')).pack(anchor='w')
        row=ttk.Frame(control);row.pack(fill='x',pady=10);self.item=tk.StringVar(value='Item00');self.removed=tk.StringVar(value='0')
        ttk.Label(row,text='Item ID').pack(side='left');self.items=ttk.Combobox(row,textvariable=self.item,state='readonly',width=18);self.items.pack(side='left')
        self.request_button=button(row,'Request dispense',self.request_dispense,'Select item, then enter a quantity in a popup showing its maximum and current stock. This does not open the drawer.')
        self.workflow_controls=ttk.Frame(control)
        self.open_button=button(self.workflow_controls,'Open',self.open_drawer,'Open the drawer for the approved request. Stock is unchanged.')
        self.dispense_button=button(self.workflow_controls,'Dispense',self.dispense_requested,'Dispense the approved quantity exactly once; update inventory and show completion.')
        self.close_button=button(self.workflow_controls,'Close',self.close_drawer,'Secure the drawer. A completed dispense is never subtracted again. Closing before Dispense cancels the unused opening.')
        self.current=tk.StringVar();self.current_widget=ttk.Label(control,textvariable=self.current,font=('Segoe UI',12),wraplength=980);self.current_widget.pack(anchor='w',pady=15)
        self.inventory=ttk.Treeview(stock,columns=('id','name','stock','amount','max','low','time'),show='headings',height=6)
        for key,title,w in [('id','Item ID',135),('name','Name',170),('stock','Stock',65),('amount','Restock +',80),('max','Maximum',70),('low','Low threshold',90),('time','Last restock',190)]:self.inventory.heading(key,text=title);self.inventory.column(key,width=w)
        self.inventory.pack(fill='both',expand=True);self.inventory.bind('<<TreeviewSelect>>',self.choose_item)
        edits=ttk.LabelFrame(stock,text='Selected item actions',padding=5);edits.pack(fill='x',pady=5)
        self.selected_label=tk.StringVar();ttk.Label(edits,textvariable=self.selected_label).pack(anchor='w')
        row=ttk.Frame(edits);row.pack(fill='x')
        button(row,'Rename',lambda:self.edit_item('rename'),'Open a dialog to rename this item; keep its ID and quantity.')
        button(row,'Set restock amount',lambda:self.edit_item('amount'),'Choose how many units future Restock clicks will ADD; no stock change now.')
        self.restock_button=button(row,'Restock +20',self.restock_selected,'Immediately ADD the saved restock amount to this item, and record its time.')
        button(row,'Set maximum',lambda:self.edit_item('maximum'),'Choose the maximum units allowed per dispensing request.')
        button(row,'Set low-stock threshold',lambda:self.edit_item('threshold'),'Choose the threshold; a crossing strictly below it generates a low-stock event.')
        additions=ttk.LabelFrame(stock,text='Add inventory item',padding=5);additions.pack(fill='x',pady=5)
        ttk.Label(additions,text='Creates the next Item number, with the same initial name and zero stock.').pack(side='left')
        button(additions,'Add item',self.add_item,'Create the next sequential item. Its initial name equals its ID; rename it separately.')
        self.items.bind('<<ComboboxSelected>>',self.select_from_dropdown)
        self.details=tk.Text(stats,wrap='word',font=('Consolas',10));self.details.pack(fill='both',expand=True)
        self.tests=ttk.LabelFrame(main,text='TESTS / ALARMS / SPECIAL EVENTS — simulation only',padding=6);self.tests.pack(fill='x',pady=(8,0))
        row=ttk.Frame(self.tests);row.pack(fill='x');self.category=tk.StringVar(value='Major mechanical');ttk.Combobox(row,textvariable=self.category,values=CATEGORIES,state='readonly',width=20).pack(side='left')
        button(row,'Raise / raise again',lambda:self.run(lambda:self.actions.inject_category(self.category.get())),'Raise a new alarm occurrence; a repeated Raise reactivates sound.')
        button(row,'Restore minor',lambda:self.run(lambda:self.actions.restore_minor(self.category.get())),'Restore selected Minor diagnostic; MS auto-resolves after verification.')
        button(row,'Replay duplicate',lambda:self.run(self.replay),'Replay the exact previous alarm event ID; no duplicate business effect.')
        button(row,'Toggle connection',lambda:self.run(system.toggle_link),'Disable/restore this cabinet HTTP link. Local dispensing remains available offline.')
        row=ttk.Frame(self.tests);row.pack(fill='x')
        button(row,'Record removal for timed-close test',self.record_test_removal,'Record the TOTAL removed shown on Dispensing before advancing time; stock commits on timed closure.')
        button(row,'Simulate repair completed',lambda:self.run(self.actions.complete_repair),'Close the drawer first, then restore ADC fault conditions. MS checks and approvals are still required.')
        row=ttk.Frame(self.tests);row.pack(fill='x');self.seconds=tk.StringVar(value='15');field(row,'Simulated seconds',self.seconds,7)
        button(row,'Advance time',lambda:self.run(lambda:self.actions.advance_time(self.seconds.get())),'Advance drawer and battery simulated time. Record removal first.')
        button(row,'Toggle power',lambda:self.run(self.actions.toggle_power),'Switch direct/battery power. Restoring direct power does not recharge battery.')
        button(row,'Clock +20s',lambda:self.run(lambda:setattr(system,'offset',20)),'Inject future transmission timestamps rejected by MS.')
        button(row,'Reset clock',lambda:self.run(lambda:setattr(system,'offset',0)),'Return future transmissions to current UTC; later valid updates can pass.')
        button(row,'Freeze / resume',lambda:self.run(self.freeze),'Freeze observation time while communication continues; MS should show stale data.')
        button(row,'Unlock fault',lambda:self.run(system.drawer.injectUnlockFault),'Fail next unlock attempt and enter repair when dispensing is attempted.')
        button(row,'Request MS status',lambda:self.run(system.request_status),'Queue a cabinet status request; inspect response in All statistics.')
        root.protocol('WM_DELETE_WINDOW',self.close);self.tick()
    def replay(self):
        events=[e for e in self.system.store.getRecord('events') if e.get('category')]
        if not events:raise ValueError('Raise an alarm first')
        self.system.communication.sendEvent(events[-1]);return 'Exact alarm ID replay queued'
    def freeze(self):self.system.frozen=None if self.system.frozen else stamp();return 'Observation freeze toggled'
    def choose_item(self,event=None):
        selection=self.inventory.selection()
        if selection:self.item.set(selection[0]);self.update_selection()
    def select_from_dropdown(self,event=None):
        key=self.item.get()
        if self.inventory.exists(key):self.inventory.selection_set(key);self.inventory.see(key)
        self.update_selection()
    def update_selection(self):
        key=self.item.get();meta=self.system.store.getRecord('metadata').get(key,{})
        self.selected_label.set('Selected: '+key+' / '+meta.get('name',key))
        self.restock_button.configure(text='Restock +'+str(meta.get('restock_amount',20)))
    def nickname_dialog(self):
        old=self.system.store.getRecord('metadata').get('nickname','')
        value=simpledialog.askstring('Cabinet nickname','Nickname for '+self.system.cabinet+' (empty clears it):',initialvalue=old,parent=self.root)
        if value is not None:self.run(lambda:self.system.manage('nickname',value=value))
    def edit_item(self,operation):
        key=self.item.get();meta=self.system.store.getRecord('metadata').get(key,{})
        policy=self.system.inventory.getItemPolicy(key)
        if operation=='rename':
            value=simpledialog.askstring('Rename '+key,'New drug name:',initialvalue=meta.get('name',key),parent=self.root)
        else:
            label,initial,minimum={'amount':('Restock amount to ADD',meta.get('restock_amount',20),1),'maximum':('Maximum per request',policy.get('maximum',2),1),'threshold':('Low-stock threshold',policy.get('low_threshold',3),0)}[operation]
            value=simpledialog.askinteger(label+' - '+key,label+':',initialvalue=initial,minvalue=minimum,parent=self.root)
        if value is not None:self.run(lambda:self.system.manage(operation,key,value))
    def add_item(self):
        def action():
            key=self.system.manage('add');self.item.set(key)
            return key+' added with zero stock; use Rename to change its name.'
        self.run(action)
    def restock_selected(self):
        key=self.item.get();amount=self.system.store.getRecord('metadata').get(key,{}).get('restock_amount',20)
        self.run(lambda:self.system.manage('restock',key,amount))
    def request_dispense(self):
        item=self.item.get()
        while True:
            maximum=self.system.inventory.getItemPolicy(item).get('maximum',0)
            stock=self.system.inventory.getQuantity(item)
            name=self.system.store.getRecord('metadata').get(item,{}).get('name',item)
            value=simpledialog.askinteger('Request dispense - '+item,f'{name} ({item})\nMaximum per request: {maximum}\nCurrent inventory: {stock}\n\nHow many units do you request?',parent=self.root,initialvalue=1)
            if value is None:return
            session=self.system.auth.getSession()
            try:
                self.system.dispensing.requestQuantity(item,value,session['id'] if session else None)
                self.feedback.set(f'Approved {value} units of {name}. Click Open, then Dispense, then Close.')
                self.update_workflow();return
            except ValueError as exc:
                messagebox.showerror('Request rejected',str(exc)+'\nEnter a valid quantity or Cancel.',parent=self.root)
                if not self.system.auth.getSession() or self.system.modes.getMode()=='REPAIR' or not self.system.power.getPowerStatus()['operational']:
                    self.update_workflow();return
    def open_drawer(self):
        self.run(self.system.dispensing.openApproved);self.update_workflow()
    def dispense_requested(self):
        try:
            result=self.system.dispensing.dispenseApproved()
            message=f"Dispensing complete: {result['quantity']} units of {result['item']}. Remaining inventory: {result['remaining']}. Close the drawer."
            self.feedback.set(message);messagebox.showinfo('Dispensing complete',message,parent=self.root)
        except Exception as exc:
            self.feedback.set('Not completed: '+str(exc));messagebox.showerror('Dispense not completed',str(exc),parent=self.root)
        self.update_workflow()
    def close_drawer(self):
        def action():
            self.system.dispensing.closeDrawer()
            return 'Drawer closed. Ready for a new dispense request.'
        self.run(action);self.update_workflow()
    def record_test_removal(self):
        flow=self.system.dispensing.workflowView()
        if flow['stage']!='Drawer open':self.feedback.set('Open a requested drawer before recording test removal.');return
        value=simpledialog.askinteger('Timed-close test','TOTAL units removed for the simulated timed-close test:',minvalue=0,maxvalue=flow['requested'],initialvalue=0,parent=self.root)
        if value is not None:self.run(lambda:self.system.dispensing.recordRemoval(value))
    def update_workflow(self):
        flow=self.system.dispensing.workflowView();stage=flow['stage']
        if stage=='Request dispense':
            self.workflow_controls.pack_forget()
            if not self.request_button.winfo_manager():self.request_button.pack(side='left',padx=3,pady=3)
            self.items.configure(state='readonly')
        else:
            self.request_button.pack_forget();self.workflow_controls.pack(fill='x',before=self.current_widget)
            self.items.configure(state='disabled')
            self.open_button.configure(state='normal' if stage=='Approved - open drawer' else 'disabled')
            self.dispense_button.configure(state='normal' if stage=='Drawer open' else 'disabled')
            self.close_button.configure(state='normal' if stage in ('Drawer open','Dispensed - close drawer') else 'disabled')
    def run(self,action):
        try:self.feedback.set(str(action() or 'Completed'));return True
        except Exception as exc:self.feedback.set('Not completed: '+str(exc));return False
    def tick(self):
        if self.closed:return
        try:
            self.system.auth.expireTemporaryAccounts()
            self.system.bridge.pump();status=self.system.status();items=self.system.inventory.getInventory();meta=self.system.store.getRecord('metadata')
            if self.item.get() not in items:self.item.set(next(iter(items),''))
            self.items.configure(values=list(items));self.update_selection()
            nickname=meta.get('nickname','');label=self.system.cabinet+('-'+nickname if nickname else '')
            self.cabinet_title.set(label+' - Automated Dispensing Cabinet');self.cabinet_name.set('Cabinet: '+label);self.root.title(label+' | ADC')
            self.summary.set(f"Mode {status['mode']} | MS {'connected' if status['monitoring_connected'] else 'offline'} | Power {status['power']['source']} | Battery {status['power']['battery_remaining_seconds']/3600:.2f}h | Pending receipts {status['queued_messages']}")
            self.adc_login_status.set('Signed in: '+str((status['session'] or {}).get('employee_id','None')))
            self.update_workflow();flow=self.system.dispensing.workflowView()
            item=self.item.get();self.current.set(f"Selected {item} / {meta.get(item,{}).get('name',item)} | Current stock: {items.get(item,'?')}\nStep: {flow['stage']} | Approved amount: {flow.get('requested','-')} | Request item: {flow.get('item','-')}\nDrawer: {'OPEN' if status['drawer']['accessible_item'] else 'CLOSED'}\nSession: {status['session'] or 'Signed out'}")
            for key,count in items.items():
                m=meta.get(key,{});p=self.system.inventory.getItemPolicy(key);v=(key,m.get('name',key),count,m.get('restock_amount',20),p.get('maximum'),p.get('low_threshold'),m.get('last_restock') or 'Not recorded')
                if self.inventory.exists(key):self.inventory.item(key,values=v)
                else:self.inventory.insert('','end',iid=key,values=v)
            if self.inventory.exists(item) and self.inventory.selection()!=(item,):self.inventory.selection_set(item);self.inventory.see(item)
            text=json.dumps({'status':status,'metadata':meta,'policies':{k:self.system.inventory.getItemPolicy(k) for k in items},'schedules':self.system.store.getRecord('schedules'),'ms_status_responses':self.system.store.getRecord('status_responses'),'recent_events':self.system.logger.getEvents()[-30:]},indent=2)
            self.details.configure(state='normal');self.details.delete('1.0','end');self.details.insert('end',text);self.details.configure(state='disabled')
        except Exception as exc:self.feedback.set('Processing fault: '+str(exc))
        self.root.after(300,self.tick)
    def close(self):
        self.closed=True;self.server.shutdown();self.server.server_close();self.root.destroy()

class MSWindow(MonitoringWindow):
    def __init__(self,root,records,link):
        self.link=link;engine=Engine(records,link=link);super().__init__(root,records,engine=engine)
        root.title('Hospital Monitoring System | Multi ADC')
        page=self.tabs.master
        telemetry=ttk.Frame(self.tabs,padding=8);self.tabs.add(telemetry,text='All statistics & forecast')
        self.telemetry=tk.Text(telemetry,font=('Consolas',10),wrap='word');self.telemetry.pack(fill='both',expand=True)
        self.build_management()
        self.testbox=ttk.LabelFrame(page,text='TESTS / DIAGNOSTICS / SPECIAL EVENTS',padding=5);self.testbox.pack(side='bottom',fill='x',pady=(6,0),before=self.tabs)
        row=ttk.Frame(self.testbox);row.pack(fill='x')
        button(row,'Pause / resume polling',self.pause,'Pause all MS polls; ADCs go offline independently. Resume to replay retained events.')
        button(row,'Refresh now',self.refresh_now,'Queue immediate polling without changing accepted timestamps.')
        button(row,'Inspect connections',lambda:self.feedback.set(json.dumps(self.link.errors)),'Show failures for each independent ADC endpoint.')
        button(row,'Record MS test event',lambda:self.attempt(lambda:records.record('test','',self.require()['id'],'Manual test marker',{})),'Append an attributable monitoring-side test marker.')
        row=ttk.Frame(self.testbox);row.pack(fill='x');self.test_category=tk.StringVar(value='Major mechanical')
        ttk.Combobox(row,textvariable=self.test_category,values=CATEGORIES,state='readonly',width=20).pack(side='left')
        for label,action in [('Raise target alarm','alarm'),('Restore target condition','normal'),('Freeze target data','freeze'),('Target clock +20s','skew'),('Reset target clock','reset'),('Toggle target power','power')]:
            button(row,label,lambda a=action:self.remote_test(a),'Admin-only simulation on the explicitly selected ADC; receipt is logged.')
        root.after(600,self.update_stats)
    def add_employee(self):
        if not self.user or self.user['role']!='Administrator':
            messagebox.showerror('Administrator required','Sign in as Administrator first.',parent=self.root);return
        from employee_wizard import EmployeeWizard
        EmployeeWizard(self.root,self.create_employee)
    def create_employee(self,role,username,password,confirmation,pin):
        if len(pin)!=4 or not pin.isascii() or not pin.isdigit():raise ValueError('PIN must be four digits')
        user=self.access.create_employee(self.require(),role,username,password,confirmation)
        self.link.add_employee(user['id'],pin,role)
        self.feedback.set('Employee '+user['id']+' created for this MS session; ADC access arrives on the next poll.')
        self.engine.refresh_now(lambda ok,error:None)
    def logout(self):
        super().logout();self.update_employee_button()
    def close(self):
        if self._closed:return
        self.access.clear_employees();self.link.clear_employees();super().close()
    def pause(self):self.link.paused=not self.link.paused;self.feedback.set('Polling paused' if self.link.paused else 'Polling resumed')
    def refresh_now(self):self.engine.refresh_now(lambda ok,error:self.feedback.set('Refresh accepted' if ok else str(error)))
    def authorize_employees(self):
        def run():
            if self.require()['role']!='Administrator':raise ValueError('Administrator required')
            user=self.access.authenticate(self.account.get().strip(),self.password.get(),self.factor.get().strip())
            self.engine.distribute_authorized_ids(user,[x.strip() for x in self.employee_ids.get().split(',')],lambda ok,error:self.feedback.set('Employee list confirmed' if ok else str(error)),cabinet=self.target.get())
        self.attempt(run)
    def build_management(self):
        outer=ttk.Frame(self.tabs);self.tabs.add(outer,text='Cabinet management')
        canvas=tk.Canvas(outer,highlightthickness=0);scroll=ttk.Scrollbar(outer,orient='vertical',command=canvas.yview);canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
        management=ttk.Frame(canvas,padding=8);content=canvas.create_window(0,0,window=management,anchor='nw')
        management.bind('<Configure>',lambda event:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda event:canvas.itemconfigure(content,width=event.width))
        targetbar=ttk.Frame(management);targetbar.pack(fill='x')
        self.target=tk.StringVar(value='ADC-01');ttk.Label(targetbar,text='Target cabinet for management:').pack(side='left')
        ttk.Combobox(targetbar,textvariable=self.target,values=IDS,state='readonly',width=12).pack(side='left')
        self.management_status=tk.StringVar(value='Administrator sign-in required. Select a cabinet and an item row, then choose an action.')
        ttk.Label(management,textvariable=self.management_status,wraplength=1100,foreground='#125c90').pack(anchor='w',pady=5)
        identity=ttk.LabelFrame(management,text='Cabinet identity',padding=4);identity.pack(fill='x')
        self.managed_name=tk.StringVar();ttk.Label(identity,textvariable=self.managed_name).pack(side='left')
        button(identity,'Set cabinet nickname',lambda:self.manage_dialog('nickname'),'Rename the selected cabinet. Its permanent ADC number stays the same.')
        self.management_tree=ttk.Treeview(management,columns=('id','name','stock','amount','max','low','time'),show='headings',height=4)
        for key,label,width in [('id','Item ID',125),('name','Name',175),('stock','Stock',70),('amount','Restock +',85),('max','Maximum',85),('low','Low threshold',100),('time','Last restock',200)]:
            self.management_tree.heading(key,text=label);self.management_tree.column(key,width=width)
        self.management_tree.pack(fill='both',expand=True,pady=5)
        edits=ttk.LabelFrame(management,text='Selected item actions',padding=4);edits.pack(fill='x')
        self.managed_restock=None
        for label,op in [('Rename','rename'),('Set restock amount','amount'),('Restock +20','restock'),('Set maximum','maximum'),('Set low-stock threshold','threshold')]:
            b=button(edits,label,lambda o=op:self.manage_dialog(o),'Apply '+op+' to the selected item on the selected ADC. Administrator sign-in required.')
            if op=='restock':self.managed_restock=b
        additions=ttk.LabelFrame(management,text='Add inventory item',padding=4);additions.pack(fill='x',pady=4)
        ttk.Label(additions,text='Create the next Item number with matching name and zero stock.').pack(side='left')
        button(additions,'Add item',lambda:self.manage_dialog('add'),'Create the next sequential Item ID on this ADC.')
        row=ttk.Frame(management);row.pack(fill='x')
        button(row,'Send informational schedule',self.schedule_dialog,'Open a dialog to send item/time/quantity schedule records; never auto-dispenses.')
        button(row,'Set ADC allowed IDs',self.authorization_dialog,'Set the selected ADC cached ID/PIN access list; distinct from temporary MS accounts.')
        self._management_signature=None
    def managed_cabinet(self):
        return next(c for c in self.engine.cabinet_views() if c['id']==self.target.get())
    def refresh_management(self):
        if not self.user:
            self.management_tree.delete(*self.management_tree.get_children());self.managed_name.set('Signed out');self._management_signature=None;return
        c=self.managed_cabinet();signature=json.dumps(c,sort_keys=True)
        self.managed_name.set(c['label']+' | '+c['connection']+' | '+c['freshness'])
        if self.management_status.get().startswith('Administrator sign-in required') and self.user['role']=='Administrator':self.management_status.set('Ready. Select an item row; actions use pop-up inputs and show confirmation here.')
        if signature!=self._management_signature:
            selection=self.management_tree.selection();self.management_tree.delete(*self.management_tree.get_children())
            for key,item in c['inventory'].items():
                policy=c.get('telemetry',{}).get('policies',{}).get(key,{})
                self.management_tree.insert('','end',iid=key,values=(key,item['name'],item['quantity'],item.get('restock_amount',20),policy.get('maximum','Not provided'),policy.get('low_threshold','Not provided'),item.get('last_restock') or 'Not provided'))
            if selection and self.management_tree.exists(selection[0]):self.management_tree.selection_set(selection)
            elif self.management_tree.get_children():self.management_tree.selection_set(self.management_tree.get_children()[0])
            self._management_signature=signature
        selection=self.management_tree.selection()
        if selection and selection[0] in c['inventory']:self.managed_restock.configure(text='Restock +'+str(c['inventory'][selection[0]].get('restock_amount',20)))
    def management_user(self):
        user=self.require()
        if user['role']!='Administrator':raise ValueError('Sign in as Administrator first')
        if self.managed_cabinet()['connection']!='Online':raise ValueError('Open/connect the selected ADC first')
        return user
    def send_management(self,operation,item,value):
        user=self.management_user();cabinet=self.target.get()
        self.management_status.set('Sending '+operation+' to '+cabinet+'...')
        def finished(ok,error):
            text=cabinet+': '+operation+' confirmed by ADC.' if ok else cabinet+': action NOT confirmed: '+str(error)
            self.management_status.set(text);self.feedback.set(text)
            if ok:self.engine.refresh_now(lambda valid,problem:None)
            else:messagebox.showerror('Cabinet action not completed',text,parent=self.root)
        self.engine.manage_cabinet(user,cabinet,operation,item,value,finished)
    def manage_dialog(self,operation):
        try:
            self.management_user();c=self.managed_cabinet();selection=self.management_tree.selection();item=selection[0] if selection else None
            if operation not in ('nickname','add') and item is None:raise ValueError('Select an item row first')
            value=None
            if operation=='add':pass
            elif operation=='nickname':value=simpledialog.askstring('Cabinet nickname','Nickname (empty clears it):',initialvalue=c['nickname'],parent=self.root)
            elif operation=='rename':value=simpledialog.askstring('Rename '+item,'New name:',initialvalue=c['inventory'][item]['name'],parent=self.root)
            elif operation=='restock':value=c['inventory'][item].get('restock_amount',20)
            else:
                policy=c.get('telemetry',{}).get('policies',{}).get(item,{})
                initial={'amount':c['inventory'][item].get('restock_amount',20),'maximum':policy.get('maximum',2),'threshold':policy.get('low_threshold',3)}[operation]
                value=simpledialog.askinteger('Set '+operation+' - '+item,'Enter whole-number value:',initialvalue=initial,minvalue=0 if operation=='threshold' else 1,parent=self.root)
            if operation=='add' or value is not None:self.send_management(operation,item,value)
        except Exception as exc:
            self.management_status.set('Not completed: '+str(exc));messagebox.showerror('Cabinet action not completed',str(exc),parent=self.root)
    def schedule_dialog(self):
        try:
            self.management_user()
            value=simpledialog.askstring('Informational schedule','JSON list of item/time/quantity records (does not dispense):',initialvalue='[]',parent=self.root)
            if value is not None:self.send_management('schedules',None,json.loads(value))
        except Exception as exc:messagebox.showerror('Schedule not sent',str(exc),parent=self.root)
    def authorization_dialog(self):
        try:
            self.management_user();value=simpledialog.askstring('ADC access list','Allowed locally provisioned IDs, separated by commas:',initialvalue='N001,N002',parent=self.root)
            if value is not None:self.engine.distribute_authorized_ids(self.require(),[x.strip() for x in value.split(',')],lambda ok,error:self.management_status.set('ADC access list confirmed' if ok else 'Update unconfirmed: '+str(error)),cabinet=self.target.get())
        except Exception as exc:messagebox.showerror('Access list not sent',str(exc),parent=self.root)
    def remote_test(self,action):
        def run():
            if self.require()['role']!='Administrator':raise ValueError('Administrator required')
            user=self.access.authenticate(self.account.get().strip(),self.password.get(),self.factor.get().strip())
            value={'action':'skew' if action=='reset' else action,'category':self.test_category.get(),'seconds':0 if action=='reset' else 20}
            chosen=self.cabtree.selection()
            number=int(chosen[0][-2:]) if chosen else simpledialog.askinteger('Test target','ADC number (1-10):',minvalue=1,maxvalue=10,parent=self.root)
            if number is None:return
            self.engine.manage_cabinet(user,IDS[number-1],'test',None,value,lambda ok,error:self.feedback.set('Test accepted' if ok else str(error)))
        self.attempt(run)
    def update_stats(self):
        if self._closed:return
        text='Sign in to inspect protected cabinet details.'
        if self.user:
            views=self.engine.cabinet_views();lines=[]
            for c in views:
                t=c.get('telemetry',{});power=t.get('power',{});drawer=t.get('drawer',{});session=t.get('session') or {}
                lines.extend([c['label']+' | '+c['connection']+' | '+c['mode'], '  Data: '+c['freshness']+' | Alarms: '+c['alarm_category'], '  Power: '+str(power.get('source','Not provided'))+' | Battery seconds: '+str(power.get('battery_remaining_seconds','Not provided')), '  Drawer: '+str(drawer.get('accessible_item') or 'Closed')+' | LED: '+str(drawer.get('led_on_item') or 'Off')+' | Elapsed: '+str(drawer.get('elapsed_seconds','Not provided')), '  Active employee: '+str(session.get('employee_id','None'))+' | Pending receipts: '+str(t.get('queued_messages','Not provided'))])
                for item,value in c['inventory'].items():
                    policy=t.get('policies',{}).get(item,{})
                    lines.append('  '+item+' / '+value['name']+': stock '+str(value['quantity'])+'; maximum '+str(policy.get('maximum','?'))+'; low threshold '+str(policy.get('low_threshold','?'))+'; restock '+str(value.get('last_restock') or 'Not provided'))
                lines.append('  Informational schedules: '+str(t.get('schedules',[]))+'\n')
            text='\n'.join(lines)
            text+='\n\nNEXT-DAY USAGE ESTIMATES (seven complete UTC days):\n'+json.dumps(self.engine.usage_forecast(),indent=2)
        self.refresh_management()
        self.telemetry.configure(state='normal');self.telemetry.delete('1.0','end');self.telemetry.insert('end',text);self.telemetry.configure(state='disabled');self.root.after(1000,self.update_stats)

def main(default=None):
    parser=argparse.ArgumentParser();parser.add_argument('--mode',choices=['adc','ms'],default=default);parser.add_argument('--cabinet',choices=IDS);parser.add_argument('--data-dir',type=Path,default=home()/'data');args=parser.parse_args()
    root=tk.Tk()
    if args.mode=='adc':
        cabinet=args.cabinet
        if cabinet is None:
            root.withdraw()
            n=simpledialog.askinteger('Open ADC','Cabinet number (1–10). Each number may be opened once.',minvalue=1,maxvalue=10,parent=root)
            if n is None:root.destroy();return
            cabinet=IDS[n-1];root.deiconify()
        try:
            # Reserve the endpoint before opening/writing the cabinet data.
            sock=socket.socket();sock.bind(('127.0.0.1',port_for(cabinet)));sock.close()
            system=Cabinet(args.data_dir/cabinet/'state.json',cabinet);server=serve_adc(system.bridge,port_for(cabinet));ADCWindow(root,system,server)
        except Exception as exc:messagebox.showerror('Cannot open ADC',str(exc),parent=root);root.destroy();return
    else:
        args.data_dir.mkdir(parents=True,exist_ok=True);records=Records(args.data_dir/'monitoring.sqlite3');MSWindow(root,records,FleetLink())
    root.mainloop()
if __name__=='__main__':main()
