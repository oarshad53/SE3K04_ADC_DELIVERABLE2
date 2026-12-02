"""Virtual ADC window and loopback-only demonstration server."""

import argparse
import json
import time
import sys
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from hospital_monitoring.common import PORT, CATEGORIES, cabinet_label
from hospital_monitoring.simulation import Simulation
from hospital_monitoring.simulator_transport import serve
from hospital_monitoring.widgets import attach_tooltips
from hospital_monitoring.access import otp


class SimulatorWindow:
    def __init__(self, root, sim):
        self.root = root
        self.sim = sim
        self.pending_request = None
        root.title("ADC Simulator | D2 virtual cabinets")
        root.geometry("1060x880")
        root.minsize(980, 820)
        ttk.Style().theme_use("clam")
        page = ttk.Frame(root, padding=20)
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="Virtual ADC simulator", font=("Segoe UI", 21, "bold")).pack(
            anchor="w"
        )
        ttk.Label(
            page, text="Local demonstration only • No Part A hardware or software is connected"
        ).pack(anchor="w", pady=(2, 14))
        self.code = ttk.Label(page, font=("Consolas", 13, "bold"))
        self.code.pack(anchor="w")
        row = ttk.Frame(page)
        row.pack(fill="x", pady=12)
        self.cab = tk.StringVar(
            value=cabinet_label("ADC-01", sim.cabinet_view("ADC-01")["nickname"])
        )
        ttk.Label(row, text="Cabinet").pack(side="left")
        self.cab_selector = ttk.Combobox(
            row,
            textvariable=self.cab,
            values=[
                cabinet_label(k, c["nickname"])
                for k, c in ((key, sim.cabinet_view(key)) for key in sim.cabinet_ids())
            ],
            state="readonly",
            width=30,
        )
        self.cab_selector.pack(side="left", padx=8)
        ttk.Button(row, text="Set nickname", command=self.nickname_dialog).pack(side="left", padx=3)
        for text, fn in [
            ("Connect", lambda: self.connection(True)),
            ("Disconnect", lambda: self.connection(False)),
            ("Connect all 10", self.all_online),
        ]:
            ttk.Button(row, text=text, command=fn).pack(side="left", padx=3)
        box = ttk.LabelFrame(page, text="Fault and recovery inputs", padding=12)
        box.pack(fill="x", pady=5)
        self.category = tk.StringVar(value="Minor system")
        ttk.Combobox(
            box, textvariable=self.category, values=CATEGORIES, state="readonly", width=24
        ).grid(row=0, column=0, padx=5)
        ttk.Button(box, text="Raise / raise again", command=self.raise_alarm).grid(
            row=0, column=1, padx=5
        )
        ttk.Button(box, text="Set recovery inputs NORMAL", command=self.normal).grid(
            row=0, column=2, padx=5
        )
        ttk.Button(box, text="Resend same alarm message", command=self.duplicate).grid(
            row=1, column=1, pady=8
        )
        ttk.Label(
            box,
            text="Raise marks inputs faulty. Normal changes only evidence; MS applies resolution rules.",
        ).grid(row=2, column=0, columnspan=3, sticky="w")
        stock = ttk.LabelFrame(page, text="Inventory / dispensing for the selected ADC", padding=12)
        stock.pack(fill="x", pady=5)
        self.item = tk.StringVar()
        self.qty = tk.StringVar(value="1")
        self.restock_amount = tk.StringVar(value="20")
        self.item_ids = []
        self.inventory_cabinet = None
        self.item_selector = ttk.Combobox(stock, textvariable=self.item, state="readonly", width=30)
        self.item_selector.grid(row=0, column=0, padx=4, sticky="w")
        ttk.Button(stock, text="SET name", command=self.rename_item).grid(row=0, column=1, padx=4)
        ttk.Button(stock, text="Add item", command=self.add_item).grid(row=0, column=2, padx=4)
        ttk.Label(stock, text="Dispense quantity").grid(row=1, column=0, sticky="w", padx=4, pady=6)
        ttk.Entry(stock, textvariable=self.qty, width=9).grid(row=1, column=1, padx=4)
        ttk.Button(stock, text="Simulate dispense", command=self.dispense).grid(
            row=1, column=2, padx=4
        )
        ttk.Button(stock, text="Restock", command=self.restock).grid(
            row=2, column=0, sticky="w", padx=4
        )
        ttk.Label(stock, textvariable=self.restock_amount, font=("Segoe UI", 12, "bold")).grid(
            row=2, column=1, padx=4
        )
        ttk.Button(stock, text="SET amount", command=self.set_restock_amount).grid(
            row=2, column=2, padx=4
        )
        ttk.Label(
            stock, text="Restock ADDS the displayed amount. New drugs start with 0 stock."
        ).grid(row=3, column=0, columnspan=3, sticky="w", padx=4, pady=(8, 0))
        self.stock_status = tk.StringVar()
        ttk.Label(
            stock,
            textvariable=self.stock_status,
            font=("Segoe UI", 12, "bold"),
            foreground="#126245",
            wraplength=900,
        ).grid(row=4, column=0, columnspan=3, sticky="w", padx=4, pady=(8, 0))
        self.item_selector.bind("<<ComboboxSelected>>", lambda event: self.refresh_items())
        self.refresh_items()
        timing = ttk.LabelFrame(page, text="Timestamp / freshness tests", padding=12)
        timing.pack(fill="x", pady=5)
        for text, skew in [
            ("Clock ahead +10s", 10),
            ("Clock behind -10s", -10),
            ("Restore valid clock", 0),
        ]:
            ttk.Button(timing, text=text, command=lambda s=skew: self.skew(s)).pack(
                side="left", padx=4
            )
        ttk.Button(timing, text="Toggle frozen observations", command=self.freeze).pack(
            side="left", padx=4
        )
        req = ttk.Frame(page)
        req.pack(fill="x", pady=8)
        ttk.Button(req, text="Send status request to MS", command=self.request).pack(side="left")
        self.request_status = tk.StringVar(value="No status request sent yet.")
        ttk.Label(
            page,
            textvariable=self.request_status,
            foreground="#126245",
            font=("Segoe UI", 11, "bold"),
            wraplength=930,
        ).pack(anchor="w", pady=5)
        self.feedback = tk.StringVar(
            value="Start Monitoring System.exe. Select a cabinet and raise a fault."
        )
        ttk.Label(page, textvariable=self.feedback, wraplength=850).pack(anchor="w", pady=5)
        self.view = tk.Text(page, height=12, font=("Consolas", 10), state="disabled")
        self.view.pack(fill="both", expand=True, pady=5)
        attach_tooltips(root)
        root.after(300, self.refresh)

    def current_cabinet(self):
        for key in self.sim.cabinet_ids():
            c = self.sim.cabinet_view(key)
            if self.cab.get() in (key, cabinet_label(key, c["nickname"])):
                return key
        raise ValueError("Select a registered cabinet")

    def nickname_dialog(self):
        key = self.current_cabinet()
        dialog = tk.Toplevel(self.root)
        dialog.title("Set cabinet nickname")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        box = ttk.Frame(dialog, padding=20)
        box.pack()
        ttk.Label(box, text="Nickname for " + key, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(box, text="Up to 32 characters. Leave empty to remove the nickname.").pack(
            anchor="w", pady=10
        )
        name = tk.StringVar(value=self.sim.cabinet_view(key)["nickname"])
        entry = ttk.Entry(box, textvariable=name, width=38)
        entry.pack(fill="x")
        entry.focus_set()
        preview = tk.StringVar()
        name.trace_add("write", lambda *args: preview.set(cabinet_label(key, name.get().strip())))
        preview.set(cabinet_label(key, name.get().strip()))
        ttk.Label(box, textvariable=preview).pack(anchor="w", pady=8)

        def save():
            try:
                self.sim.set_nickname(key, name.get())
            except (ValueError, OSError) as e:
                messagebox.showerror("Nickname not saved", str(e), parent=dialog)
                return
            self.cab_selector["values"] = [
                cabinet_label(k, c["nickname"])
                for k, c in ((key, self.sim.cabinet_view(key)) for key in self.sim.cabinet_ids())
            ]
            self.cab.set(cabinet_label(key, self.sim.cabinet_view(key)["nickname"]))
            self.note(
                "Nickname saved. The stable cabinet ID stays "
                + key
                + ". MS displays the name on its next valid update."
            )
            dialog.destroy()

        buttons = ttk.Frame(box)
        buttons.pack(fill="x", pady=8)
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="left")
        ttk.Button(buttons, text="SET", command=save).pack(side="right")
        dialog.bind("<Return>", lambda event: save())
        attach_tooltips(dialog)

    def note(self, s):
        self.feedback.set(s)

    def connection(self, value):
        self.sim.set_online(self.current_cabinet(), value)
        self.note(
            "Connection changed. MS marks data stale after 5 seconds and a missing cabinet offline after 15 seconds without valid contact."
        )

    def all_online(self):
        self.sim.connect_all()

    def raise_alarm(self):
        self.sim.raise_fault(self.current_cabinet(), self.category.get())
        self.note("Fault raised. A new occurrence will reactivate sound and reset approvals.")

    def normal(self):
        self.sim.set_normal(self.current_cabinet(), self.category.get())
        self.note(
            "Recovery inputs are normal. Minor alarms auto-resolve; other categories await MS action."
        )

    def duplicate(self):
        if not self.sim.replay_alarm(self.current_cabinet()):
            self.note("Raise an alarm for this cabinet first; there is no alarm message to resend.")
            return
        self.note(
            "Same alarm message resent with unchanged event ID. MS should keep its existing alarm, sound and approvals unchanged."
        )

    def refresh_items(self, selected=None):
        key = self.current_cabinet()
        items = self.sim.cabinet_view(key)["inventory"]
        prior = self.item_selector.current()
        old_id = (
            self.item_ids[prior]
            if key == self.inventory_cabinet and 0 <= prior < len(self.item_ids)
            else None
        )
        self.item_ids = list(items)
        self.inventory_cabinet = key
        self.item_selector["values"] = [
            f"{items[item]['name']} [{index+1}]" for index, item in enumerate(self.item_ids)
        ]
        wanted = selected or old_id
        self.item_selector.current(self.item_ids.index(wanted) if wanted in self.item_ids else 0)
        item = items[self.selected_item()]
        self.restock_amount.set(str(item["restock_amount"]))
        self.stock_status.set(
            f"Current inventory: {item['quantity']} units of {item['name']} | Last restocked: {item['last_restock'] or 'Never'}"
        )

    def selected_item(self):
        index = self.item_selector.current()
        if index < 0 or index >= len(self.item_ids):
            raise ValueError("Select a drug first")
        return self.item_ids[index]

    def item_dialog(self, title, initial, button_text, save):
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        frame = ttk.Frame(dialog, padding=20)
        frame.pack()
        ttk.Label(frame, text=title, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        value = tk.StringVar(value=str(initial))
        entry = ttk.Entry(frame, textvariable=value, width=40)
        entry.pack(fill="x", pady=12)
        entry.focus_set()
        entry.selection_range(0, "end")

        def submit():
            try:
                save(value.get())
            except (ValueError, OSError) as e:
                messagebox.showerror("Change not saved", str(e), parent=dialog)
                return
            dialog.destroy()

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="left")
        ttk.Button(buttons, text=button_text, command=submit).pack(side="right")
        dialog.bind("<Return>", lambda event: submit())
        attach_tooltips(dialog)

    def rename_item(self):
        key = self.current_cabinet()
        item = self.selected_item()

        def save(name):
            self.sim.inventory_action(key, "rename", item, name)
            self.refresh_items(item)
            self.note("Drug renamed; quantity and restock history are unchanged.")

        self.item_dialog(
            "Drug name for " + key,
            self.sim.cabinet_view(key)["inventory"][item]["name"],
            "Save drug name",
            save,
        )

    def set_restock_amount(self):
        key = self.current_cabinet()
        item = self.selected_item()

        def save(value):
            self.sim.inventory_action(key, "amount", item, value)
            self.refresh_items(item)
            self.note(
                "Restock amount saved. Stock has not changed; click Restock to add these units."
            )

        self.item_dialog(
            "Units to ADD when restocking",
            self.sim.cabinet_view(key)["inventory"][item]["restock_amount"],
            "Save restock amount",
            save,
        )

    def add_item(self):
        try:
            item = self.sim.inventory_action(self.current_cabinet(), "add")
            self.refresh_items(item)
            self.note(
                "New unnamed drug added with 0 stock. Use SET name and Restock to configure it."
            )
        except (ValueError, OSError) as e:
            messagebox.showerror("Item not added", str(e))

    def dispense(self):
        try:
            key = self.current_cabinet()
            item = self.selected_item()
            self.sim.inventory_action(key, "dispense", item, self.qty.get())
            self.refresh_items(item)
            self.note("Dispensing event recorded; inventory updates on the next MS poll.")
        except (ValueError, OSError) as e:
            messagebox.showerror("Invalid dispensing", str(e))

    def restock(self):
        try:
            key = self.current_cabinet()
            item = self.selected_item()
            self.sim.inventory_action(key, "restock", item)
            self.refresh_items(item)
            drug = self.sim.cabinet_view(key)["inventory"][item]
            self.note(
                f"Added {drug['restock_amount']} units to {drug['name']}; total is now {drug['quantity']}. Restock time recorded."
            )
        except (ValueError, OSError) as e:
            messagebox.showerror("Restock not completed", str(e))

    def skew(self, s):
        self.sim.set_clock_offset(self.current_cabinet(), s)
        self.note(
            (
                "Clock restored: new valid updates can be accepted normally."
                if s == 0
                else f"Clock shifted {s:+d}s, outside the +/-5s tolerance. MS should show a timestamp warning and log an incident. Last accepted inventory is retained."
            )
        )

    def freeze(self):
        frozen = self.sim.toggle_freeze(self.current_cabinet())
        self.note(
            "Inventory observation time is FROZEN; messages still arrive. Data becomes stale after 5 seconds while the ADC stays online."
            if frozen
            else "Inventory observations are updating again."
        )

    def request(self):
        key = self.current_cabinet()
        request = self.sim.request_status(key)
        self.pending_request = {**request, "started": time.monotonic()}
        self.request_status.set(
            "WAITING: "
            + cabinet_label(key, self.sim.cabinet_view(key)["nickname"])
            + " asked whether MS is available…"
        )

    def refresh(self):
        self.refresh_items()
        self.code.config(
            text=f"Demo administrator second factor: {otp()}  (changes every 30 seconds)"
        )
        c = self.sim.cabinet_view(self.current_cabinet())
        s = json.dumps({"cabinet": self.current_cabinet(), **c}, indent=2)
        if self.pending_request:
            request = self.pending_request
            response = self.sim.response(request["id"])
            label = cabinet_label(
                request["cabinet"], self.sim.cabinet_view(request["cabinet"])["nickname"]
            )
            if response:
                self.request_status.set(
                    "SUCCESS: " + label + " received MS response — Monitoring System is AVAILABLE."
                    if response.get("status") == "Succeeded"
                    else "MS returned an error: " + str(response)
                )
                self.pending_request = None
            elif time.monotonic() - request["started"] > 5:
                self.request_status.set(
                    "Still waiting: connect this cabinet, start MS, and use valid timestamps. No response confirmed yet."
                )
        self.view.config(state="normal")
        self.view.delete("1.0", "end")
        self.view.insert("1.0", s)
        self.view.config(state="disabled")
        self.root.after(500, self.refresh)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    root = tk.Tk()
    base = (
        Path(sys.executable).parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent.parent
    )
    sim = Simulation(
        None if args.smoke_test else base / "data/simulator_nicknames.json",
        None if args.smoke_test else base / "data/simulator_inventory.json",
    )
    try:
        server = serve(sim, args.port)
    except OSError:
        messagebox.showerror(
            "Simulator already running",
            f"Port {args.port} is in use. Close the other simulator first.",
        )
        root.destroy()
        return
    SimulatorWindow(root, sim)
    if args.smoke_test:
        root.after(10000, root.destroy)
    try:
        root.mainloop()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
