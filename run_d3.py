"""Launch the real ADC and HMS over loopback HTTP: python run_d3.py."""
import argparse
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
import tempfile

from main import ADCSystem
from gui import ADCGUI
from integration import ADCBridge, ReliableCommunication, serve_adc
from hospital_monitoring.access import otp
from hospital_monitoring.common import CATEGORIES
from hospital_monitoring.storage import Records
from monitoring_gui import MonitoringWindow


class IntegratedADC(ADCSystem):
    def __init__(self, path):
        super().__init__(path, communication_factory=ReliableCommunication)
        self.bridge = ADCBridge(self)
        self.modes.setConnection(False)

    def toggle_link(self):
        enabled = not self.communication.isEnabled()
        self.bridge.set_enabled(enabled)
        return "ADC HTTP link enabled; awaiting HMS contact." if enabled else "ADC HTTP link disabled; local operation continues."


def launch(data_dir, port=18765, smoke_seconds=None):
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    root.withdraw()
    try:
        adc = IntegratedADC(data_dir / "adc.json")
        server = serve_adc(adc.bridge, port)
    except Exception:
        root.destroy()
        raise
    root.deiconify()
    cabinet = ADCGUI(root, adc)
    root.title("Automated Dispensing Cabinet | Deliverable 3")
    monitoring = {"window": None, "records": None, "app": None}
    root.geometry(f"{min(1060, root.winfo_screenwidth()-40)}x{min(960, root.winfo_screenheight()-85)}+20+20")
    panel = cabinet.simulation_controls
    category = tk.StringVar(root, value="Major mechanical")
    ttk.Label(panel, text="Alarm category").grid(row=3, column=0, sticky="w", pady=(8, 0))
    ttk.Combobox(panel, values=CATEGORIES, textvariable=category, state="readonly", width=20).grid(
        row=3, column=1, columnspan=2, sticky="w", pady=(8, 0))
    cabinet.fault_button.configure(text="Raise selected alarm", command=lambda:
        cabinet.perform("Raise selected alarm", lambda: cabinet.actions.inject_category(category.get())))
    cabinet._button(panel, "Restore minor condition", lambda: cabinet.actions.restore_minor(category.get()), 3, 3)
    ttk.Label(panel, text="Minor: restore condition here. Other alarms: close drawer > Complete Repair > approve in HMS.").grid(
        row=4, column=0, columnspan=5, sticky="w", pady=6)

    def close_monitor():
        if monitoring["app"]:
            monitoring["app"].close()
        if monitoring["records"]:
            monitoring["records"].close()
        monitoring.update(window=None, records=None, app=None)

    def open_monitor():
        if monitoring["window"] and monitoring["window"].winfo_exists():
            monitoring["window"].lift()
            return
        window = tk.Toplevel(root)
        records = Records(data_dir / "monitoring.sqlite3")
        app = MonitoringWindow(window, records, server.server_address[1])
        window.protocol("WM_DELETE_WINDOW", close_monitor)
        monitoring.update(window=window, records=records, app=app)

    running = [True]
    failures = []

    def tick():
        if not running[0]:
            return
        try:
            adc.bridge.pump()
            cabinet.refresh()

        except Exception as exc:
            failures.append(str(exc))
            cabinet.feedback.configure(text="ADC processing/storage failure: " + str(exc), foreground="#b91c1c")
        root.after(100, tick)

    def close():
        if not running[0]:
            return
        running[0] = False
        close_monitor()
        server.shutdown()
        server.server_close()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    cabinet._button(panel, "Show HMS window", open_monitor, 2, 3)
    open_monitor()
    tick()
    if smoke_seconds:
        def finish():
            app = monitoring["app"]
            views = app.engine.cabinet_views()
            observed = views[0]["inventory"].get("ITEM-A", {}).get("quantity")
            result = {"inventory_received": observed == 12,
                      "hms_inventory": observed, "failures": failures,
                      "queued_messages": adc.communication.getDeliveryStatus()["queued_messages"],
                      "main_windows": 1 + sum(isinstance(w, tk.Toplevel) for w in root.winfo_children())}
            (data_dir / "smoke-result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
            close()
        root.after(int(smoke_seconds * 1000), finish)
    try:
        root.mainloop()
    finally:
        if running[0]:
            close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18765)
    parser.add_argument("--data-dir", type=Path, default=Path(__file__).resolve().parent / "data" / "d3")
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()
    if args.smoke_test:
        with tempfile.TemporaryDirectory(prefix="d3_smoke_") as tmp:
            launch(tmp, args.port, smoke_seconds=5)
            result = json.loads((Path(tmp) / "smoke-result.json").read_text())
            output = Path(__file__).resolve().parent / "reports" / "gui-smoke.json"
            output.parent.mkdir(exist_ok=True)
            output.write_text(json.dumps(result, indent=2), encoding="utf-8")
            print(json.dumps(result))
            if not result["inventory_received"] or result["failures"] or result["main_windows"] != 2:
                raise SystemExit(1)
    else:
        launch(args.data_dir, args.port)


if __name__ == "__main__":
    main()
