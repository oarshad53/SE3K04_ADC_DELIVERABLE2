"""Tk widget checks. Requires a Windows desktop with Tkinter."""

import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk
from hospital_monitoring.access import Access, otp
from hospital_monitoring.storage import Records
from hospital_monitoring.widgets import Tooltip
from hospital_monitoring.common import uid
from hospital_monitoring.alarms import Alarms
from hospital_monitoring.engine import Engine
from hospital_monitoring.monitoring import CabinetMonitor
from monitoring_gui import MonitoringWindow, Login, AdminFactor
from reference_simulator import Simulation, SimulatorWindow


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


class WidgetTests(unittest.TestCase):
    def test_inline_login_keeps_authentication_in_main_window(self):
        self.records = Records(Path(self.temp.name) / "inline.db")
        self.app = MonitoringWindow(self.root, self.records, port=1)
        self.app.submit_login()
        self.assertEqual("Nurse", self.app.user["role"])
        self.assertEqual(1, self.app.tabs.index(self.app.tabs.select()))
        self.assertFalse(any(isinstance(w, tk.Toplevel) for w in self.root.winfo_children()))

    def test_inline_admin_still_requires_correct_factor(self):
        self.records = Records(Path(self.temp.name) / "inline-admin.db")
        self.app = MonitoringWindow(self.root, self.records, port=1)
        self.app.fill_demo("admin")
        self.app.factor.set("bad")
        self.app.submit_login()
        self.assertIsNone(self.app.user)
        self.assertIn("not completed", self.app.feedback.get())
        self.app.factor.set(otp())
        self.app.submit_login()
        self.assertEqual("Administrator", self.app.user["role"])
        self.assertFalse(any(isinstance(w, tk.Toplevel) for w in self.root.winfo_children()))

    def test_inline_approval_reauthenticates_and_guide_names_next_step(self):
        from unittest.mock import patch
        self.records = Records(Path(self.temp.name) / "inline-approval.db")
        alarms = Alarms(self.records, lambda: 0)
        engine = Engine(self.records, port=1, alarms=alarms)
        self.app = MonitoringWindow(self.root, self.records, engine=engine)
        self.app.fill_demo("tech")
        self.app.submit_login()
        event = {"id": uid(), "cabinet": "ADC-01", "category": "Major mechanical"}
        alarms.raise_alarm(event)
        key = "ADC-01|Major mechanical"
        self.app.tick()
        self.app.alarmtree.selection_set(key)
        self.app.update_buttons()
        self.assertIn("Step 1", self.app.alarm_guide.get())
        alarms.acknowledge(key, self.app.user)
        self.app.update_buttons()
        self.assertIn("Step 2", self.app.alarm_guide.get())
        alarms.evidence(key, {"occurrence": event["id"], "checks": {"lock_ok": True}})
        self.app.update_buttons()
        self.assertIn("Step 3", self.app.alarm_guide.get())
        with patch.object(engine, "approve_alarm") as approve:
            self.app.password.set("incorrect")
            self.app.approve()
            approve.assert_not_called()
            self.app.password.set("TechDemo2026!")
            self.app.approve()
            self.assertEqual("tech", approve.call_args.args[1]["id"])
        self.assertFalse(any(isinstance(w, tk.Toplevel) for w in self.root.winfo_children()))

    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.temp = tempfile.TemporaryDirectory()
        self.records = None
        self.app = None

    def tearDown(self):
        if self.app:
            self.app.engine.close()
        for callback in self.root.tk.call("after", "info"):
            try:
                self.root.after_cancel(callback)
            except tk.TclError:
                pass
        self.root.update_idletasks()
        self.root.destroy()
        if self.records:
            self.records.close()
        self.temp.cleanup()

    def test_simulator_help_and_set_nickname(self):
        sim = Simulation(Path(self.temp.name) / "names.json")
        window = SimulatorWindow(self.root, sim)
        self.assertTrue(
            all(hasattr(w, "tooltip") for w in descendants(self.root) if isinstance(w, ttk.Button))
        )
        window.nickname_dialog()
        dialog = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))
        entry = next(w for w in descendants(dialog) if isinstance(w, ttk.Entry))
        entry.delete(0, "end")
        entry.insert(0, "North Ward")
        next(
            w for w in descendants(dialog) if isinstance(w, ttk.Button) and w.cget("text") == "SET"
        ).invoke()
        self.assertEqual("ADC-01-North Ward", window.cab.get())
        self.assertEqual("ADC-01", window.current_cabinet())
        window.request()
        self.assertIn("WAITING", window.request_status.get())
        req = sim.snapshot()["requests"][-1]
        sim.receive_response(req["id"], {"status": "Succeeded"})
        window.refresh()
        self.assertIn("SUCCESS", window.request_status.get())

    def test_administrator_only_factor_dialog(self):
        result = []
        access = Access()
        login = Login(self.root, access, result.append)
        self.assertEqual(2, len(login.values))
        login.values[0].set("nurse")
        login.values[1].set("NurseDemo2026!")
        login.submit()
        self.assertEqual("Nurse", result[-1]["role"])
        self.assertFalse(any(isinstance(w, AdminFactor) for w in self.root.winfo_children()))
        result.clear()
        login = Login(self.root, access, result.append)
        login.values[0].set("admin")
        login.values[1].set("AdminDemo2026!")
        login.submit()
        self.assertEqual([], result)
        factor = next(w for w in self.root.winfo_children() if isinstance(w, AdminFactor))
        self.assertTrue(
            all(hasattr(w, "tooltip") for w in descendants(factor) if isinstance(w, ttk.Button))
        )
        factor.code.set(otp())
        factor.submit()
        self.assertEqual("Administrator", result[0]["role"])

    def test_monitor_button_visibility_system_approval_and_search(self):
        self.records = Records(Path(self.temp.name) / "gui.db")
        alarms = Alarms(self.records, lambda: 0)
        monitor = CabinetMonitor()
        engine = Engine(self.records, port=1, alarms=alarms, monitor=monitor)
        self.app = MonitoringWindow(self.root, self.records, engine=engine)
        app = self.app
        user = {"id": "admin", "role": "Administrator"}
        app.signed_in(user)
        e = {"id": uid(), "cabinet": "ADC-01", "category": "Minor system"}
        alarms.raise_alarm(e)
        key = "ADC-01|Minor system"
        evidence = {"occurrence": e["id"], "checks": {"diagnostic_ok": True}}
        alarms.evidence(key, evidence)
        monitor.restore({"ADC-01": {"nickname": "North Ward", "inventory": {}, "mode": "Unknown"}})
        app.cab_filter.set("01")
        app.tick()
        self.assertEqual(("ADC-01",), app.cabtree.get_children())
        self.assertEqual("ADC-01-North Ward", app.cabtree.item("ADC-01", "values")[0])
        self.assertEqual("System", app.alarmtree.item(key, "values")[5])
        self.assertEqual("Resolved", app.alarmtree.item(key, "values")[3])
        app.alarmtree.selection_set(key)
        app.update_buttons()
        self.assertEqual("", app.resolve_button.winfo_manager())
        self.assertEqual("", app.approve_button.winfo_manager())
        e = {"id": uid(), "cabinet": "ADC-01", "category": "Major system"}
        alarms.raise_alarm(e)
        key = "ADC-01|Major system"
        alarms.acknowledge(key, user)
        app.tick()
        app.alarmtree.selection_set(key)
        app.update_buttons()
        self.assertEqual("pack", app.resolve_button.winfo_manager())
        self.assertEqual("", app.approve_button.winfo_manager())
        alarms.evidence(key, {"occurrence": e["id"], "checks": {"storage_ok": True}})
        app.update_buttons()
        self.assertEqual("", app.resolve_button.winfo_manager())
        self.assertEqual("pack", app.approve_button.winfo_manager())
        self.assertTrue(
            all(hasattr(w, "tooltip") for w in descendants(self.root) if isinstance(w, ttk.Button))
        )

    def test_tooltip_opens_and_hides(self):
        button = ttk.Button(self.root, text="Example")
        button.pack()
        tip = Tooltip(button, "Example explanation")
        self.root.deiconify()
        self.root.update()
        tip.show()
        self.assertIsNotNone(tip.window)
        tip.hide()
        self.assertIsNone(tip.window)

    def test_inventory_page_order_expansion_and_cabinet_columns(self):
        from reference_simulator import Simulation

        self.records = Records(Path(self.temp.name) / "inventory-gui.db")
        self.app = MonitoringWindow(self.root, self.records, port=1)
        app = self.app
        self.assertEqual(
            ["Cabinets", "Inventory", "Alarms & approvals", "History & reports"],
            [app.tabs.tab(tab, "text") for tab in app.tabs.tabs()],
        )
        sim = Simulation()
        sim.inventory_action("ADC-01", "rename", "drug-001", "Pills")
        sim.inventory_action("ADC-01", "amount", "drug-001", "1000")
        sim.inventory_action("ADC-01", "restock", "drug-001")
        app.engine.accept_snapshot(sim.snapshot())
        app.signed_in({"id": "nurse", "role": "Nurse"})
        app.tick()
        self.assertEqual(10, len(app.inventory_tree.get_children("")))
        self.assertEqual(5, len(app.inventory_tree.get_children("ADC-01")))
        row = "ADC-01|drug-001"
        self.assertEqual("Pills", app.inventory_tree.item(row, "text"))
        self.assertEqual("1000", app.inventory_tree.item(row, "values")[0])
        self.assertNotEqual("Never", app.inventory_tree.item(row, "values")[1])
        app.inventory_tree.item("ADC-01", open=True)
        app.tick()
        self.assertTrue(app.inventory_tree.item("ADC-01", "open"))
        self.assertEqual(
            ("Freshness", "Alarm category", "Timestamp warning"), app.cabtree["columns"][-3:]
        )
        self.assertEqual("Normal", app.cabtree.item("ADC-01", "values")[-2])
        self.assertFalse(
            any(
                isinstance(w, ttk.Button) and "Advance" in w.cget("text")
                for w in descendants(self.root)
            )
        )

    def test_simulator_drug_dialogs_and_restock(self):
        sim = Simulation()
        window = SimulatorWindow(self.root, sim)

        def submit_dialog(text, button):
            dialog = next(w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel))
            entry = next(w for w in descendants(dialog) if isinstance(w, ttk.Entry))
            entry.delete(0, "end")
            entry.insert(0, text)
            next(
                w
                for w in descendants(dialog)
                if isinstance(w, ttk.Button) and w.cget("text") == button
            ).invoke()

        window.rename_item()
        submit_dialog("Pills", "Save drug name")
        window.set_restock_amount()
        submit_dialog("1000", "Save restock amount")
        self.assertEqual(0, sim.cabinet_view("ADC-01")["inventory"]["drug-001"]["quantity"])
        window.restock()
        window.restock()
        self.assertIn("2000 units", window.stock_status.get())
        self.assertEqual(2000, sim.cabinet_view("ADC-01")["inventory"]["drug-001"]["quantity"])
        window.qty.set("3")
        window.dispense()
        self.assertEqual(1997, sim.cabinet_view("ADC-01")["inventory"]["drug-001"]["quantity"])
        window.add_item()
        self.assertEqual("drug-006", window.selected_item())
        self.assertEqual(0, sim.cabinet_view("ADC-01")["inventory"]["drug-006"]["quantity"])
        self.assertTrue(
            all(hasattr(w, "tooltip") for w in descendants(self.root) if isinstance(w, ttk.Button))
        )


if __name__ == "__main__":
    unittest.main()
