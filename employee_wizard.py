"""Temporary employee wizard: roles, credentials, review, explicit confirmation."""
import tkinter as tk
from tkinter import ttk,messagebox

class EmployeeWizard(tk.Toplevel):
    def __init__(self,parent,create):
        super().__init__(parent);self.title('Add employee');self.transient(parent);self.grab_set();self.resizable(False,False)
        self.create=create;self.role=None;self.username=tk.StringVar();self.password=tk.StringVar();self.repeat=tk.StringVar();self.pin=tk.StringVar()
        self.page=ttk.Frame(self,padding=20);self.page.pack(fill='both',expand=True);self.protocol('WM_DELETE_WINDOW',self.cancel);self.roles()
    def reset(self):
        for child in self.page.winfo_children():child.destroy()
    def roles(self):
        self.reset();ttk.Label(self.page,text='1. Choose employee role',font=('Segoe UI',14,'bold')).pack(anchor='w',pady=8)
        row=ttk.Frame(self.page);row.pack()
        for role in ['Nurse','Pharmacist','Technician']:ttk.Button(row,text=role,command=lambda r=role:self.credentials(r)).pack(side='left',padx=4)
        ttk.Button(self.page,text='Cancel',command=self.cancel).pack(anchor='e',pady=12)
    def credentials(self,role=None):
        if role:self.role=role
        self.reset();ttk.Label(self.page,text='2. '+self.role+' credentials',font=('Segoe UI',14,'bold')).grid(row=0,column=0,columnspan=2,sticky='w',pady=8)
        for n,(label,var,hidden) in enumerate([('Username (MS and ADC)',self.username,False),('MS password',self.password,True),('Repeat MS password',self.repeat,True),('ADC PIN (4 digits)',self.pin,True)],1):
            ttk.Label(self.page,text=label).grid(row=n,column=0,sticky='w',padx=8,pady=5);ttk.Entry(self.page,textvariable=var,show='*' if hidden else '',width=30).grid(row=n,column=1,pady=5)
        ttk.Button(self.page,text='Back',command=self.roles).grid(row=5,column=0,pady=12);ttk.Button(self.page,text='Next',command=self.review).grid(row=5,column=1,pady=12)
        ttk.Button(self.page,text='Cancel',command=self.cancel).grid(row=6,column=1)
    def review(self):
        if not self.username.get().strip() or not self.password.get() or self.password.get()!=self.repeat.get():messagebox.showerror('Check credentials','Enter a username and matching passwords.',parent=self);return
        pin=self.pin.get()
        if len(pin)!=4 or not pin.isascii() or not pin.isdigit():messagebox.showerror('Check PIN','ADC PIN must contain exactly four digits.',parent=self);return
        self.reset();ttk.Label(self.page,text='3. Confirm employee',font=('Segoe UI',14,'bold')).pack(anchor='w')
        ttk.Label(self.page,text='Role: '+self.role+'\nUsername: '+self.username.get().strip()+'\nMS password: set\nADC PIN: set\n\nAvailable in this MS and its connected ADCs only.\nNew ADCs receive access when they connect.\nAccount expires when MS closes (ADC expiry within 5 seconds).\nNo password or PIN is saved to disk.',wraplength=470).pack(anchor='w',pady=15)
        row=ttk.Frame(self.page);row.pack(fill='x');ttk.Button(row,text='Back',command=self.credentials).pack(side='left');ttk.Button(row,text='Confirm',command=self.confirm).pack(side='right');ttk.Button(row,text='Cancel',command=self.cancel).pack(side='right',padx=8)
    def confirm(self):
        try:self.create(self.role,self.username.get(),self.password.get(),self.repeat.get(),self.pin.get())
        except Exception as exc:messagebox.showerror('Employee not created',str(exc),parent=self);return
        self.cancel()
    def cancel(self):
        self.password.set('');self.repeat.set('');self.pin.set('');self.username.set('');self.destroy()
