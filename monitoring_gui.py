"""Tkinter monitoring presentation. Domain modules contain the policies."""

import argparse
import json
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from hospital_monitoring.access import Access, Session, ACCOUNTS, otp
from hospital_monitoring.storage import Records
from hospital_monitoring.engine import Engine
from hospital_monitoring.common import CATEGORIES, PORT
from hospital_monitoring import reporting
from hospital_monitoring.widgets import attach_tooltips, CategoryTooltip


def base_dir():
    return (
        Path(sys.executable).parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent.parent
    )


class AdminFactor(tk.Toplevel):
    def __init__(self, parent, access, user, callback):
        super().__init__(parent)
        self.title("Administrator verification")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.access = access
        self.user = user
        self.callback = callback
        box = ttk.Frame(self, padding=20)
        box.pack()
        ttk.Label(box, text="Administrator verification", font=("Segoe UI", 15, "bold")).pack(
            anchor="w"
        )
        ttk.Label(
            box,
            text="Enter the current six-digit code shown at the top of the simulator.\nOnly administrator accounts require this step.",
            wraplength=380,
        ).pack(anchor="w", pady=12)
        self.code = tk.StringVar()
        entry = ttk.Entry(box, textvariable=self.code, width=20)
        entry.pack(anchor="w")
        entry.focus_set()
        buttons = ttk.Frame(box)
        buttons.pack(fill="x", pady=(15, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="left")
        ttk.Button(buttons, text="Verify code", command=self.submit).pack(side="right")
        self.bind("<Return>", lambda event: self.submit())
        attach_tooltips(self)

    def submit(self):
        try:
            self.access.check_factor(self.code.get().strip())
        except ValueError as e:
            messagebox.showerror("Verification failed", str(e), parent=self)
            return
        self.destroy()
        self.callback(self.user)


class Login(tk.Toplevel):
    def __init__(self, parent, access, callback, title="Sign in"):
        super().__init__(parent)
        self.owner = parent
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.access = access
        self.callback = callback
        box = ttk.Frame(self, padding=20)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=title, font=("Segoe UI", 15, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12)
        )
        self.values = []
        for i, (label, hidden) in enumerate([("Account", False), ("Password", True)], 1):
            ttk.Label(box, text=label).grid(row=i, column=0, sticky="w", padx=(0, 12), pady=5)
            v = tk.StringVar()
            entry = ttk.Entry(box, textvariable=v, show="*" if hidden else "", width=28)
            entry.grid(row=i, column=1, pady=5)
            self.values.append(v)
            if i == 1:
                entry.focus_set()
        ttk.Label(
            box,
            text="Administrator accounts have a separate code-verification step.\nOther roles need only their account and password.",
            foreground="#526174",
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=10)
        ttk.Button(box, text="Cancel", command=self.destroy).grid(row=4, column=0, sticky="w")
        ttk.Button(box, text="Authenticate", command=self.submit).grid(row=4, column=1, sticky="e")
        self.bind("<Return>", lambda event: self.submit())
        attach_tooltips(self)

    def submit(self):
        try:
            user = self.access.check_password(*(v.get() for v in self.values))
        except ValueError as e:
            messagebox.showerror("Sign-in failed", str(e), parent=self)
            return
        owner = self.owner
        callback = self.callback
        self.destroy()
        if user["role"] == "Administrator":
            AdminFactor(owner, self.access, user, callback)
        else:
            callback(user)


class MonitoringWindow:
    def __init__(self, root, records, port=PORT, engine=None):
        self.root = root
        self._closed = False
        self.access = Access()
        self.engine = engine or Engine(records, port)
        self.session = Session(clock=self.engine.elapsed_time)
        self._showing_private = False
        self.report_rows = []
        self.last_sound = 0
        self.waiting = False
        root.title("Hospital Monitoring System | Deliverable 3")
        root.geometry(f"{min(1240, root.winfo_screenwidth()-40)}x{min(940, root.winfo_screenheight()-85)}+10+10")
        root.minsize(900, 600)
        from app_style import apply_style
        apply_style(root)
        page = ttk.Frame(root, padding=18)
        page.pack(fill="both", expand=True)
        header = ttk.Frame(page)
        header.pack(fill="x")
        ttk.Label(header, text="Hospital Monitoring System", font=("Segoe UI", 22, "bold")).pack(
            side="left"
        )
        self.user_label = tk.StringVar(value="Signed out")
        ttk.Label(header, textvariable=self.user_label).pack(side="right", padx=8)
        authbox = ttk.LabelFrame(page, text="1. Sign in / switch role — demo credentials", padding=8)
        self.authbox=authbox
        authbox.pack(fill="x", pady=(8, 4))
        self.account = tk.StringVar(value="nurse")
        self.password = tk.StringVar(value="NurseDemo2026!")
        self.factor = tk.StringVar()
        self.demo_code = tk.StringVar(value="Admin code: " + otp())
        for col, (label, variable, width, hidden) in enumerate([
            ("Account", self.account, 10, False), ("Password", self.password, 22, True),
            ("Admin code", self.factor, 9, False)]):
            ttk.Label(authbox, text=label).grid(row=0, column=col*2, padx=(0, 4))
            ttk.Entry(authbox, textvariable=variable, width=width, show="*" if hidden else "").grid(row=0, column=col*2+1, padx=(0, 8))
        ttk.Button(authbox, text="Sign in with these credentials", command=self.submit_login).grid(row=0, column=6)
        ttk.Label(authbox, textvariable=self.demo_code, font=("Consolas", 11, "bold")).grid(row=0, column=7, padx=8)
        quick = ttk.Frame(authbox)
        quick.grid(row=1, column=0, columnspan=8, sticky="w", pady=5)
        for username, (_, role) in ACCOUNTS.items():
            ttk.Button(quick, text="Use " + role, command=lambda u=username: self.fill_demo(u)).pack(side="left", padx=(0, 6))
        ttk.Label(quick, text="Choose role, then Sign in. Admin enters the displayed code.").pack(side="left")
        ttk.Label(authbox, text="nurse / NurseDemo2026!    tech / TechDemo2026!    admin / AdminDemo2026!    pharm / PharmDemo2026!", foreground="#475569").grid(row=2, column=0, columnspan=8, sticky="w")
        self.employee_ids = tk.StringVar(value="N001,N002")
        controls=ttk.Frame(authbox);controls.grid(row=3,column=0,columnspan=8,sticky='w',pady=4)
        ttk.Button(controls,text='Sign out / switch',command=self.logout).pack(side='left')
        self.employee_button=ttk.Button(controls,text='Add employee',command=self.add_employee)
        from hospital_monitoring.widgets import Tooltip
        Tooltip(self.employee_button,'Create a temporary employee account using the role, credentials and confirmation wizard.')
        self.connection = tk.StringVar(value="Waiting for virtual ADC simulator…")
        ttk.Label(page, textvariable=self.connection).pack(anchor="w", pady=(8, 4))
        self.request_status = tk.StringVar(value="2. Dispense in ADC > view Inventory here > see History. Raise a fault in ADC > open Alarms & approvals.")
        ttk.Label(
            page,
            textvariable=self.request_status,
            foreground="#126245",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 8))
        self.feedback = tk.StringVar(value="Ready: nurse credentials are filled in. Click Sign in with these credentials.")
        ttk.Label(page, textvariable=self.feedback, wraplength=1100, foreground="#1e40af", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 6))
        self.tabs = ttk.Notebook(page)
        self.tabs.pack(fill="both", expand=True)
        dash = ttk.Frame(self.tabs, padding=12)
        inventory = ttk.Frame(self.tabs, padding=12)
        alarm = ttk.Frame(self.tabs, padding=12)
        reports = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(dash, text="Cabinets")
        self.tabs.add(inventory, text="Inventory")
        self.tabs.add(alarm, text="Alarms & approvals")
        self.tabs.add(reports, text="History & reports")
        cabfilters = ttk.Frame(dash)
        cabfilters.pack(fill="x", pady=(0, 8))
        self.cab_filter = tk.StringVar()
        self.connection_filter = tk.StringVar(value="All")
        self.alarm_filter = tk.StringVar(value="All")
        self.sort_filter = tk.StringVar(value="Cabinet ID")
        ttk.Label(cabfilters, text="Cabinet ID").pack(side="left")
        ttk.Entry(cabfilters, textvariable=self.cab_filter, width=10).pack(side="left", padx=5)
        ttk.Label(cabfilters, text="Connection").pack(side="left")
        ttk.Combobox(
            cabfilters,
            textvariable=self.connection_filter,
            values=["All", "Online", "Connection fault", "Unknown"],
            state="readonly",
            width=15,
        ).pack(side="left", padx=5)
        ttk.Label(cabfilters, text="Alarm category").pack(side="left")
        ttk.Combobox(
            cabfilters,
            textvariable=self.alarm_filter,
            values=["All", "Normal"] + CATEGORIES,
            state="readonly",
            width=18,
        ).pack(side="left", padx=5)
        ttk.Label(cabfilters, text="Sort").pack(side="left")
        ttk.Combobox(
            cabfilters,
            textvariable=self.sort_filter,
            values=["Cabinet ID", "Connection", "Alarm priority"],
            state="readonly",
            width=14,
        ).pack(side="left", padx=5)
        self.cabtree = self.tree(
            dash,
            ["Cabinet", "Connection", "State", "Battery", "Freshness", "Alarm category", "Timestamp warning"],
            [165, 130, 90, 90, 145, 200, 220],
        )
        self.cab_category_help = CategoryTooltip(self.cabtree, "#6")
        ttk.Label(
            dash,
            text="Open ADC-01 through ADC-10 independently. Lose Connection in ADC: Stale above 5 seconds, Connection fault at 15.",
        ).pack(anchor="w", pady=8)
        ttk.Label(
            dash,
            text="Acknowledgement is not repair. Complete Repair in ADC, then check and approve recovery in HMS.",
        ).pack(anchor="w")
        ttk.Label(
            inventory,
            text="Live inventory from connected ADCs. Close a dispensing drawer in ADC to see its quantity change here.",
        ).pack(anchor="w", pady=(0, 10))
        inventory_frame = ttk.Frame(inventory)
        inventory_frame.pack(fill="both", expand=True)
        self.inventory_tree = ttk.Treeview(
            inventory_frame,
            columns=["Quantity", "Last restocked (UTC)"],
            show="tree headings",
            selectmode="browse",
        )
        self.inventory_tree.heading("#0", text="ADC / drug name")
        self.inventory_tree.column("#0", width=430)
        for column, width in [("Quantity", 120), ("Last restocked (UTC)", 320)]:
            self.inventory_tree.heading(column, text=column)
            self.inventory_tree.column(column, width=width)
        inventory_scroll = ttk.Scrollbar(
            inventory_frame, orient="vertical", command=self.inventory_tree.yview
        )
        self.inventory_tree.configure(yscrollcommand=inventory_scroll.set)
        self.inventory_tree.pack(side="left", fill="both", expand=True)
        inventory_scroll.pack(side="right", fill="y")
        ttk.Label(
            inventory,
            text="Last known inventory remains visible during disconnection. Check Cabinets for data freshness.",
        ).pack(anchor="w", pady=8)
        self.alarmtree = self.tree(
            alarm,
            [
                "Cabinet",
                "Category",
                "State",
                "Resolution",
                "Acknowledged",
                "Approvals",
                "Raised (UTC)",
            ],
            [160, 140, 170, 110, 100, 110, 185],
        )
        self.alarmtree.bind("<<TreeviewSelect>>", self.detail)
        self.alarm_category_help = CategoryTooltip(self.alarmtree, "#2")
        self.alarm_guide = tk.StringVar(value="Select an alarm to see the next required step and role.")
        ttk.Label(alarm, textvariable=self.alarm_guide, wraplength=1100, foreground="#1e40af", font=("Segoe UI", 11, "bold")).pack(fill="x", pady=6)
        buttons = ttk.Frame(alarm)
        buttons.pack(fill="x", pady=10)
        self.ack_button = ttk.Button(buttons, text="Acknowledge", command=self.acknowledge)
        self.resolve_button = ttk.Button(
            buttons, text="Resolve: check recovery", command=self.check_recovery
        )
        self.approve_button = ttk.Button(
            buttons, text="Authenticate approval", command=self.approve
        )
        ttk.Label(buttons, text="Minor alarms resolve automatically.").pack(side="left", padx=12)
        self.details = tk.Text(alarm, height=3, font=("Consolas", 9), state="disabled")
        self.details.pack(fill="x")
        filters = ttk.Frame(reports)
        filters.pack(fill="x", pady=(0, 10))
        self.scope = tk.StringVar(value="Combined records")
        ttk.Combobox(
            filters, textvariable=self.scope, values=reporting.SCOPES, state="readonly", width=25
        ).grid(row=0, column=0, padx=3)
        self.filter_cab = tk.StringVar()
        self.filter_actor = tk.StringVar()
        self.filter_category = tk.StringVar()
        self.start = tk.StringVar()
        self.end = tk.StringVar()
        for col, (label, v) in enumerate(
            [
                ("Cabinet ID", self.filter_cab),
                ("Actor ID", self.filter_actor),
                ("Category", self.filter_category),
            ],
            1,
        ):
            ttk.Label(filters, text=label).grid(row=0, column=col * 2 - 1, padx=4)
            ttk.Entry(filters, textvariable=v, width=13).grid(row=0, column=col * 2)
        for col, (label, v) in enumerate(
            [("From UTC (inclusive)", self.start), ("To UTC (exclusive)", self.end)]
        ):
            ttk.Label(filters, text=label).grid(row=1, column=col * 3, pady=8)
            ttk.Entry(filters, textvariable=v, width=23).grid(
                row=1, column=col * 3 + 1, columnspan=2
            )
        ttk.Button(filters, text="Apply", command=self.load_reports).grid(row=1, column=6, padx=4)
        self.filter_patient=tk.StringVar();self.filter_medication=tk.StringVar()
        for col,(label,var) in enumerate([('Patient',self.filter_patient),('Medication',self.filter_medication)]):
            ttk.Label(filters,text=label).grid(row=2,column=col*3)
            ttk.Entry(filters,textvariable=var,width=23).grid(row=2,column=col*3+1,columnspan=2)
        self.reporttree = self.tree(
            reports,
            ["UTC time", "Type", "Cabinet", "Actor", "What changed"],
            [195, 95, 150, 90, 450],
        )
        self.reporttree.bind("<<TreeviewSelect>>", self.report_detail)
        actions = ttk.Frame(reports)
        actions.pack(fill="x", pady=8)
        ttk.Button(actions, text="Export matching rows to CSV", command=self.export).pack(
            side="left"
        )
        ttk.Button(actions, text="Inspect full evidence", command=self.full_evidence).pack(
            side="left", padx=8
        )
        ttk.Button(
            actions, text="Export full audit evidence", command=lambda: self.export(full=True)
        ).pack(side="left", padx=8)
        ttk.Button(actions, text="Generate completed-day reports", command=self.daily).pack(
            side="left", padx=8
        )
        self.report_detail_text = tk.Text(reports, height=4, font=("Consolas", 9), state="disabled")
        self.report_detail_text.pack(fill="x")
        self.tabs.bind("<<NotebookTabChanged>>", lambda event:
            self.load_reports() if self.user and self.tabs.index(self.tabs.select()) == 3 else None)
        root.bind_all("<KeyPress>", self.touch, add="+")
        root.bind_all("<ButtonPress>", self.touch, add="+")
        attach_tooltips(root)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.engine.start()
        self._tick_timer = root.after(300, self.tick)
        self._login_timer = root.after(400, self.login)

    def tree(self, parent, columns, widths):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse", height=5)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        for c, w in zip(columns, widths):
            tree.heading(c, text=c)
            tree.column(c, width=w, minwidth=50)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        return tree

    @property
    def user(self):
        return self.session.identity()

    def touch(self, event=None):
        if event is not None and event.widget.winfo_toplevel() != self.root:
            return
        self.session.touch()

    def authorize_employees(self):
        def run():
            if self.require()["role"] != "Administrator":
                raise ValueError("Sign in as Administrator to change employee authorization")
            user = self.access.authenticate(self.account.get().strip(), self.password.get(), self.factor.get().strip())
            identifiers = [v.strip() for v in self.employee_ids.get().split(",")]
            self.engine.distribute_authorized_ids(user, identifiers, lambda ok, error:
                self.feedback.set("Employee list saved by ADC." if ok else "Update unconfirmed: " + str(error)))
        self.attempt(run)

    def require(self):
        return self.session.require()

    def login(self):
        self.feedback.set("Choose a demo role above and click Sign in. Administrator also needs the displayed code.")

    def fill_demo(self, username):
        self.account.set(username)
        self.password.set(ACCOUNTS[username][0])
        self.factor.set("")
        self.feedback.set("Credentials filled. " + ("Enter the displayed admin code, then Sign in." if username == "admin" else "Click Sign in."))

    def submit_login(self):
        self.attempt(lambda: self.signed_in(self.access.authenticate(
            self.account.get().strip(), self.password.get(), self.factor.get().strip())))

    def signed_in(self, user):
        switching_role = self.user is not None
        self.session.start(user)
        self._showing_private = True
        self.touch()
        self.user_label.set(user["id"] + " · " + user["role"])
        self.engine.record_login(user)
        self.update_employee_button()
        self.load_reports()
        if not switching_role:
            self.tabs.select(1)
        self.feedback.set("Signed in as " + user["role"] + ". Inventory is live. Open Alarms & approvals for faults.")

    def logout(self):
        self.session.clear()
        self._showing_private = False
        self.user_label.set("Signed out")
        for tree in (self.cabtree, self.inventory_tree, self.alarmtree, self.reporttree):
            tree.delete(*tree.get_children())
        for widget in (self.details, self.report_detail_text):
            self.show_text(widget, "")
        self.report_rows = []
        self.update_buttons()

    def selected(self):
        self.require()
        sel = self.alarmtree.selection()
        if not sel:
            raise ValueError("Select an alarm first")
        return sel[0]

    def attempt(self, fn):
        try:
            fn()
        except Exception as e:
            try:
                self.engine.record_failure(self.user, e)
            except Exception:
                pass
            self.feedback.set("Action not completed: " + str(e))

    def acknowledge(self):
        self.attempt(lambda: self.engine.acknowledge(self.selected(), self.require()))

    def check_recovery(self):
        def run():
            key = self.selected()
            self.feedback.set("Checking fresh recovery inputs from the simulator…")
            self.engine.request_recovery(key, self.require(), self.recovery_result)

        self.attempt(run)

    def recovery_result(self, ok, error):
        if error:
            self.attempt(lambda: (_ for _ in ()).throw(ValueError(error)))
            return
        self.feedback.set(
            "Recovery verified. Click Authenticate approval."
            if ok
            else "Inputs are still faulty; alarm remains unresolved."
        )

    def approve(self):
        def run():
            key = self.selected()
            user = self.access.authenticate(self.account.get().strip(), self.password.get(), self.factor.get().strip())
            self.approval_authenticated(key, user)
        self.attempt(run)

    def approval_authenticated(self, key, user):
        self.attempt(lambda: self.engine.approve_alarm(key, user, self.approval_result))

    def approval_result(self, done, error):
        if error:
            self.attempt(lambda: (_ for _ in ()).throw(ValueError(error)))
            return
        self.feedback.set(
            "Resolved and logged with recovery evidence."
            if done
            else "First approval logged. Waiting for the other required role."
        )

    def update_buttons(self):
        selection = self.alarmtree.selection()
        flags = (False, False, False)
        if selection:
            try:
                flags = self.engine.alarm_view(selection[0], self.user)["actions"]
            except StopIteration:
                pass
        for button, visible in zip(
            (self.ack_button, self.resolve_button, self.approve_button), flags
        ):
            if visible and not button.winfo_manager():
                button.pack(side="left", padx=3)
            elif not visible and button.winfo_manager():
                button.pack_forget()
        self.update_alarm_guide()

    def update_alarm_guide(self):
        selection = self.alarmtree.selection()
        if not selection:
            text = "Select an alarm row. Minor faults clear automatically after restoration in ADC."
        else:
            alarm = self.engine.alarm_view(selection[0], self.user)
            ack, check, approve = alarm["actions"]
            if alarm["state"] == "Resolved":
                text = "Complete: resolved and saved in History & reports."
            elif alarm["state"] == "Verifying recovery":
                text = "Checking current ADC recovery evidence… please wait."
            elif alarm["category"].startswith("Minor"):
                text = "Restore this minor condition in ADC. HMS checks it and resolves automatically."
            elif ack:
                text = "Step 1: Acknowledge. This silences attention; it does not repair or clear the fault."
            elif check:
                text = "Step 2: close drawer and Complete Repair in ADC, then click Resolve: check recovery here."
            elif approve:
                text = "Step 3: Authenticate approval using credentials above. Admin needs the current code."
            else:
                role = {"Major system": "Administrator", "Major mechanical": "Technician", "Operational": "Nurse", "Critical": "Administrator AND Technician, two different accounts"}.get(alarm["category"], "required role")
                text = "Required: " + role + ". Choose role above and Sign in. Critical needs the other role after its first approval."
        self.alarm_guide.set(text)

    def detail(self, event=None):
        selection = self.alarmtree.selection()
        if selection:
            try:
                self.show_text(
                    self.details,
                    json.dumps(self.engine.alarm_view(selection[0], self.user), indent=2),
                )
            except StopIteration:
                pass
        self.update_buttons()

    def show_text(self, w, s):
        w.config(state="normal")
        w.delete("1.0", "end")
        w.insert("1.0", s)
        w.config(state="disabled")

    def load_reports(self):
        def run():
            self.require()
            from hospital_monitoring.common import parse

            for value in (self.start.get(), self.end.get()):
                if value:
                    parse(value)
            if self.start.get() and self.end.get() and parse(self.start.get()) >= parse(self.end.get()):
                raise ValueError("End time must be after start time")
            self.report_rows = self.engine.report_rows(
                self.scope.get(),
                cabinet=self.filter_cab.get(),
                actor=self.filter_actor.get(),
                category=self.filter_category.get(),
                start=self.start.get(),
                end=self.end.get(),
                patient=self.filter_patient.get(), medication=self.filter_medication.get(),
            )
            self.reporttree.delete(*self.reporttree.get_children())
            for i, r in enumerate(self.report_rows):
                self.reporttree.insert(
                    "",
                    "end",
                    iid=str(i),
                    values=[r["time"], r["kind"], r["label"], r["actor"], r["change"]],
                )
            self.feedback.set(
                f"{len(self.report_rows)} matching records. Select a row to inspect its full evidence. Reports refresh when Apply is clicked."
            )

        self.attempt(run)

    def report_detail(self, event=None):
        sel = self.reporttree.selection()
        if sel:
            row = self.report_rows[int(sel[0])]
            self.show_text(
                self.report_detail_text,
                f"{row['time']} | {row['label']} | {row['actor']}\n{row['change']}\nOutcome: {row['outcome']}\nUse Inspect full evidence for the original audit record.",
            )

    def full_evidence(self):
        def run():
            self.require()
            selection = self.reporttree.selection()
            if not selection:
                raise ValueError("Select a report row first")
            row = dict(self.report_rows[int(selection[0])])
            row["detail"] = json.loads(row["detail"])
            self.show_text(self.report_detail_text, json.dumps(row, indent=2))
            self.feedback.set("Full evidence is in the panel below. Scroll to inspect it.")
        self.attempt(run)

    def export(self, full=False):
        def run():
            self.require()
            path = filedialog.asksaveasfilename(
                defaultextension=".csv", filetypes=[("CSV", "*.csv")], initialdir=base_dir()
            )
            if path:
                self.engine.export_report(path, self.report_rows, full=full)
                self.feedback.set("Export saved: " + path)

        self.attempt(run)

    def daily(self):
        def run():
            self.require()
            self.engine.generate_daily_reports()
            self.feedback.set(
                "Completed UTC days generated in the local database. Today is not yet a completed day."
            )

        self.attempt(run)

    def refresh_inventory(self):
        for c in self.engine.cabinet_views():
            key = c["id"]
            label = c["label"]
            if self.inventory_tree.exists(key):
                self.inventory_tree.item(key, text=label)
            else:
                self.inventory_tree.insert(
                    "", "end", iid=key, text=label, values=["", ""], open=(key == "ADC-01")
                )
            wanted = set()
            if not c["inventory"]:
                iid = key + "|unavailable"
                wanted.add(iid)
                if not self.inventory_tree.exists(iid):
                    self.inventory_tree.insert(
                        key,
                        "end",
                        iid=iid,
                        text="Awaiting inventory — connect this ADC in the simulator",
                        values=["—", "—"],
                    )
            for item_id, item in c["inventory"].items():
                iid = key + "|" + item_id
                wanted.add(iid)
                values = [item["quantity"], item.get("last_restock") or "Not provided"]
                if self.inventory_tree.exists(iid):
                    self.inventory_tree.item(iid, text=item["name"], values=values)
                else:
                    self.inventory_tree.insert(
                        key, "end", iid=iid, text=item["name"], values=values
                    )
            for iid in self.inventory_tree.get_children(key):
                if iid not in wanted:
                    self.inventory_tree.delete(iid)

    def battery_label(self, cabinet):
        power=cabinet.get('telemetry',{}).get('power',{})
        remaining=power.get('battery_remaining_seconds')
        if not isinstance(remaining,(int,float)):return 'Unavailable'
        return f'{max(0,min(100,remaining/36000*100)):.0f}%'

    def update_employee_button(self):
        if self.user and self.user['role']=='Administrator':
            if not self.employee_button.winfo_manager():self.employee_button.pack(side='left',padx=8)
        else:self.employee_button.pack_forget()

    def add_employee(self):
        self.feedback.set('Employee wizard is available in the current multi-ADC launcher.')

    def freshness_label(self, fresh, age):
        return "Unavailable" if age is None else f"{fresh} ({age:.1f}s old)"

    def tick(self):
        if self._closed:
            return
        try:
            sounds = self.engine.process()
            if sounds:
                self.root.bell()
            now = self.engine.elapsed_time()
            if self.engine.repeat_sound_required() and now - self.last_sound > 3:
                self.root.bell()
                self.last_sound = now
            self.connection.set("CONNECTED to available ADCs — stock, events and alarms arrive automatically." if self.engine.connection_view()["connected"] else "NO ADC LINK AVAILABLE — last stock retained. Restore Connection in ADC.")
            self.demo_code.set("Admin code: " + otp())
            if self._showing_private and not self.user:
                self.logout()
                self.feedback.set("Signed out after 15 minutes of inactivity.")
            if self.user:
                selection = self.alarmtree.selection()
                self.cabtree.delete(*self.cabtree.get_children())
                self.alarmtree.delete(*self.alarmtree.get_children())
                for c in self.engine.cabinet_views(
                    self.cab_filter.get(),
                    self.connection_filter.get(),
                    self.alarm_filter.get(),
                    self.sort_filter.get(),
                ):
                    self.cabtree.insert(
                        "",
                        "end",
                        iid=c["id"],
                        values=[
                            c["label"],
                            c["connection"],
                            c["mode"],
                            self.battery_label(c),
                            self.freshness_label(c["freshness"], c["age"]),
                            c["alarm_category"],
                            c["warning"],
                        ],
                    )
                self.refresh_inventory()
                for a in self.engine.alarm_views(self.user):
                    self.alarmtree.insert(
                        "",
                        "end",
                        iid=a["id"],
                        values=[
                            a["label"],
                            a["category"],
                            a["state"],
                            a["resolution"],
                            "Yes" if a["ack"] else "No",
                            a["approver_label"],
                            a["raised"],
                        ],
                    )
                if selection and self.alarmtree.exists(selection[0]):
                    self.alarmtree.selection_set(selection[0])
            self.update_buttons()
            self.update_employee_button()
            if int(now) % 30 == 0:
                self.engine.generate_daily_reports()
        except Exception as e:
            self.feedback.set(
                "Processing / storage fault: "
                + str(e)
                + "; do not assume the last action completed."
            )
        self._tick_timer = self.root.after(500, self.tick)

    def close(self):
        if self._closed:
            return
        self._closed = True
        self.engine.close()
        for timer in (self._tick_timer, self._login_timer):
            try:
                self.root.after_cancel(timer)
            except tk.TclError:
                pass
        self.root.unbind_all("<KeyPress>")
        self.root.unbind_all("<ButtonPress>")
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    root = tk.Tk()
    data = base_dir() / "data"
    data.mkdir(exist_ok=True)
    try:
        records = Records(
            data / ("smoke-test.sqlite3" if args.smoke_test else "monitoring.sqlite3")
        )
        app = MonitoringWindow(root, records, args.port)
        if args.smoke_test:

            def finish_smoke():
                (data / "smoke-result.json").write_text(
                    json.dumps({**app.engine.diagnostics(), "status": app.feedback.get()}),
                    encoding="utf-8",
                )
                app.close()

            root.after(4000, finish_smoke)
        root.mainloop()
        records.close()
    except Exception as e:
        messagebox.showerror("Monitoring System could not start", str(e))
        root.destroy()
        raise


if __name__ == "__main__":
    main()
