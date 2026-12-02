"""Tkinter presentation for the existing ADC simulation. Run: python gui.py."""
import tkinter as tk
import tempfile
from pathlib import Path
from tkinter import ttk

from main import ADCSystem


# This class turns form values into cabinet actions such as login and dispensing.
# The cabinet modules still decide whether each action is allowed.
class GUIActions:
    """Translate form input into existing system calls; contains no dispensing rules.

    Kept separate from widgets so normal unit tests need no desktop or Tk root.
    """

    def __init__(self, system):
        self.system = system

    def login(self, employee_id, pin):
        """Strip employee_id and validate PIN; return success text or raise ValueError."""
        status = self.system.status()
        if status['mode'] == 'REPAIR' or not status['power']['operational']:
            raise ValueError('ADC is not available for authenticated dispensing')
        if not self.system.auth.authenticate(employee_id.strip(), pin):
            raise ValueError('Authentication rejected. Check your employee ID and four-digit PIN.')
        return 'Authenticated. Select an item and request a quantity.'

    # ADCGUI._dispense() calls this with the selected item and quantity text.
    # This converts the quantity to a number, then asks DispensingController to approve it.
    def dispense(self, item, quantity):
        """Parse quantity as an integer and request item; return approval text.

        Raise ValueError for invalid text or a rejected dispensing request."""
        try:
            count = int(quantity)
        except ValueError:
            raise ValueError('Requested quantity must be a whole number.') from None
        session = self.system.status()['session']
        accepted, detail = self.system.dispensing.dispense(item, count, session['id'] if session else None)
        if not accepted:
            raise ValueError(detail)
        return detail

    def record_removal(self, quantity):
        """Parse quantity as the total removed; return confirmation text.

        Raise ValueError for invalid input or a total outside the approved request."""
        try:
            count = int(quantity)
        except ValueError:
            raise ValueError('Total removed must be a whole number.') from None
        self.system.dispensing.recordRemoval(count)
        return f'Recorded total removed: {count}. Inventory updates when the drawer closes.'

    def close_drawer(self, quantity):
        """Record quantity, close the drawer, and return remaining-stock text.

        Propagate removal ValueError or hardware closure RuntimeError."""
        self.record_removal(quantity)
        remaining = self.system.dispensing.closeDrawer()
        return f'Drawer closed. Remaining inventory for that item: {remaining}.'

    def advance_time(self, seconds):
        """Parse seconds as a float; advance simulation and return closure feedback.

        Invalid time raises ValueError; failed closure raises RuntimeError."""
        try:
            elapsed = float(seconds)
        except ValueError:
            raise ValueError('Enter a number of simulated seconds.') from None
        result = self.system.advance_time(elapsed)
        return ('Time advanced; drawer automatically closed.' if result is not None
                else 'Time advanced; drawer unchanged.')

    def end_session(self):
        """End the active session and return feedback; propagate invalid-state ValueError."""
        self.system.end_session()
        if hasattr(self.system.communication, 'pending'):
            return 'Session ended. Inventory queued until HMS confirms durable receipt.'
        return 'Session ended. Inventory sent or queued for the monitoring system.'

    def toggle_connection(self):
        """Invert connection availability through ADCSystem; return connection feedback."""
        if hasattr(self.system, 'toggle_link'):
            return self.system.toggle_link()
        connected = not self.system.communication.getConnectionStatus()
        self.system.set_connection(connected)
        return 'Monitoring connection restored.' if connected else 'Monitoring connection lost.'

    # The Inject Hardware Fault button calls this to enter REPAIR mode.
    # It reports a fault directly; it does not simulate a failed unlock attempt.
    def inject_fault(self):
        """Report a maintenance-required fault and return repair feedback."""
        self.system.modes.reportFault('Simulated drawer lock hardware fault', maintenance_required=True)
        return 'Fault logged. Repair Mode is active.'

    def inject_category(self, category):
        self.system.modes.reportFault('Demo ' + category + ' fault',
            maintenance_required=not category.startswith('Minor'), category=category)
        return category + ' raised. Open HMS Alarms & approvals to see it.'

    def restore_minor(self, category):
        self.system.modes.clearMinorFault(category)
        return 'Minor condition restored. HMS will verify it and resolve automatically.'

    def maintenance(self):
        """Return permission text in REPAIR; otherwise raise ValueError."""
        if not self.system.modes.maintenancePermitted():
            raise ValueError('Maintenance denied: only permitted in Repair Mode.')
        return 'Maintenance permitted. Use Complete Repair when finished.'

    def complete_repair(self):
        """Clear the fault and return resulting-mode text; propagate ValueError if denied."""
        if self.system.dispensing.hasPendingRequest():
            raise ValueError('Close the pending drawer before completing repair.')
        mode = self.system.modes.completeRepair()
        return f'Repair completed. Mode: {mode}.'

    def toggle_power(self):
        """Invert direct-power availability and return the selected-source text."""
        direct = self.system.status()['power']['source'] == 'DIRECT'
        status = self.system.set_power(not direct)
        return f"Power source: {status['source']}."

    def snapshot(self):
        """Return detached system status, inventory, and up to 200 events from 30 days."""
        return (self.system.status(), self.system.inventory.getInventory(),
                self.system.logger.getEvents(30)[-200:])

    def monitoring_messages(self):
        """Format detached delivery snapshots for the existing monitoring panel."""
        rows = []
        delivery = self.system.communication.getMessages()
        pending_label = ('PENDING RECEIPT' if hasattr(self.system.communication, 'pending')
                         and self.system.communication.getConnectionStatus() else 'QUEUED (offline)')
        for status, messages in (('SENT', delivery['sent']),
                                 (pending_label, delivery['queued'])):
            for message in messages[-100:]:
                kind, payload = message['type'], message['payload']
                if kind == 'low_inventory':
                    detail = f"{payload['item']} | quantity: {payload['quantity']}"
                elif kind == 'inventory_update':
                    detail = ', '.join(f'{item}: {quantity}' for item, quantity in payload.items())
                else:
                    detail = payload.get('event', str(payload))
                rows.append((status, kind, detail))
        return rows


# This class keeps the window layout, buttons, and displayed values together.
# Start in __init__() to change the controls, or refresh() to change their display.
class ADCGUI:
    """Build and refresh Tk widgets around an injected or default ADCSystem."""
    def __init__(self, root, system=None):
        self.root = root
        self.system = system if system is not None else ADCSystem()
        self.actions = GUIActions(self.system)
        root.title('Automated Dispensing Cabinet')
        root.geometry('1060x880')
        root.minsize(900, 600)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        style = ttk.Style(root)
        style.configure('Title.TLabel', font=('Segoe UI', 20, 'bold'))
        style.configure('Heading.TLabel', font=('Segoe UI', 11, 'bold'))
        style.configure('TButton', padding=(9, 5))

        viewport = tk.Canvas(root, highlightthickness=0)
        viewport.grid(row=0, column=0, sticky='nsew')
        page_scroll = ttk.Scrollbar(root, orient='vertical', command=viewport.yview)
        page_scroll.grid(row=0, column=1, sticky='ns')
        viewport.configure(yscrollcommand=page_scroll.set)
        page = ttk.Frame(viewport, padding=18)
        page_id = viewport.create_window((0, 0), window=page, anchor='nw')
        page.bind('<Configure>', lambda event: viewport.configure(scrollregion=viewport.bbox('all')))
        viewport.bind('<Configure>', lambda event: viewport.itemconfigure(page_id, width=event.width))
        root.bind('<MouseWheel>', lambda event: viewport.yview_scroll(-int(event.delta / 120), 'units'), add='+')
        page.columnconfigure(0, weight=1)
        page.columnconfigure(1, weight=1)
        page.rowconfigure(6, weight=1)
        ttk.Label(page, text='Automated Dispensing Cabinet', style='Title.TLabel').grid(
            row=0, column=0, columnspan=2, sticky='w')
        self.mode_indicator = tk.Label(page, anchor='w', padx=10, pady=6,
                                       font=('Segoe UI', 11, 'bold'))
        self.mode_indicator.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(8, 10))

        self.status_text = tk.StringVar(root)
        ttk.Label(page, textvariable=self.status_text, style='Heading.TLabel', justify='left').grid(
            row=2, column=0, columnspan=2, sticky='w', pady=(0, 12))

        login = ttk.LabelFrame(page, text='1. Authenticate', padding=12)
        login.grid(row=3, column=0, sticky='nsew', padx=(0, 6))
        login.columnconfigure(1, weight=1)
        self.employee = tk.StringVar(root, value='N001')
        self.pin = tk.StringVar(root)
        self._entry(login, 'Employee ID', self.employee, 0)
        self.pin_entry = self._entry(login, 'PIN', self.pin, 1, show='*')
        self.pin_entry.bind('<Return>', lambda event: self._login())
        ttk.Button(login, text='Login', command=self._login).grid(row=2, column=0, sticky='w', pady=(8, 0))
        self._button(login, 'End Session', self.actions.end_session, 2, 1)
        ttk.Label(login, text='Demo credentials: N001 / 1234 or N002 / 4321').grid(
            row=3, column=0, columnspan=2, sticky='w', pady=(8, 0))

        request = ttk.LabelFrame(page, text='2. Dispense and record removal', padding=12)
        request.grid(row=3, column=1, sticky='nsew', padx=(6, 0))
        request.columnconfigure(1, weight=1)
        self.item = tk.StringVar(root, value='ITEM-A')
        self.quantity = tk.StringVar(root, value='1')
        self.removed = tk.StringVar(root, value='0')
        ttk.Label(request, text='Medication').grid(row=0, column=0, sticky='w')
        ttk.Combobox(request, textvariable=self.item, values=('ITEM-A', 'ITEM-B'), state='readonly', width=15).grid(
            row=0, column=1, sticky='ew', padx=(8, 0))
        self._entry(request, 'Requested quantity', self.quantity, 1)
        ttk.Button(request, text='Dispense', command=self._dispense).grid(row=2, column=0, sticky='w')
        self._entry(request, 'Total removed', self.removed, 3)
        self._button(request, 'Record Removal', lambda: self.actions.record_removal(self.removed.get()), 4, 0)
        self._button(request, 'Close Drawer', lambda: self.actions.close_drawer(self.removed.get()), 4, 1)

        drawers = ttk.Frame(page)
        drawers.grid(row=4, column=0, columnspan=2, sticky='ew', pady=12)
        self.drawer_cards = {}
        for column, item in enumerate(('ITEM-A', 'ITEM-B')):
            drawers.columnconfigure(column, weight=1)
            card = tk.Label(drawers, anchor='w', justify='left', padx=16, pady=12,
                            font=('Segoe UI', 11), relief='solid', borderwidth=1)
            card.grid(row=0, column=column, sticky='ew', padx=(0, 6) if column == 0 else (6, 0))
            self.drawer_cards[item] = card

        controls = ttk.LabelFrame(page, text='Simulation / Testing Controls', padding=10)
        self.simulation_controls = controls
        controls.grid(row=5, column=0, columnspan=2, sticky='ew')
        self.seconds = tk.StringVar(root, value='15')
        ttk.Label(controls, text='Seconds').grid(row=0, column=0, sticky='w')
        ttk.Entry(controls, textvariable=self.seconds, width=9).grid(row=0, column=1, padx=6)
        self._button(controls, 'Advance Simulated Time', lambda: self.actions.advance_time(self.seconds.get()), 0, 2)
        ttk.Label(controls, text='Record removal first if testing timed closure.').grid(row=0, column=3, columnspan=2, padx=10)
        self.connection_button = self._button(controls, 'Lose Connection', self.actions.toggle_connection, 1, 0, columnspan=2)
        self.fault_button = self._button(controls, 'Inject Hardware Fault', self.actions.inject_fault, 1, 2)
        self._button(controls, 'Request Maintenance', self.actions.maintenance, 1, 3)
        self._button(controls, 'Complete Repair', self.actions.complete_repair, 1, 4)
        self.power_button = self._button(controls, 'Lose Direct Power', self.actions.toggle_power, 2, 0, columnspan=2)
        self._button(controls, 'Refresh Display', lambda: 'Display refreshed.', 2, 2)

        logs = ttk.LabelFrame(page, text='Event log | recent events (UTC)', padding=8)
        logs.grid(row=6, column=0, sticky='nsew', padx=(0, 6), pady=(12, 8))
        logs.rowconfigure(0, weight=1)
        logs.columnconfigure(0, weight=1)
        self.log = tk.Text(logs, width=35, height=5, wrap='word', state='disabled', font=('Consolas', 9))
        self.log.grid(row=0, column=0, sticky='nsew')
        scrollbar = ttk.Scrollbar(logs, command=self.log.yview)
        scrollbar.grid(row=0, column=1, sticky='ns')
        self.log.configure(yscrollcommand=scrollbar.set)
        monitor = ttk.LabelFrame(page, text='Monitoring system | outgoing messages', padding=8)
        monitor.grid(row=6, column=1, sticky='nsew', padx=(6, 0), pady=(12, 8))
        monitor.rowconfigure(0, weight=1)
        monitor.columnconfigure(0, weight=1)
        self.messages = ttk.Treeview(monitor, columns=('status', 'type', 'detail'), show='headings', height=3)
        for name, title, width in (('status', 'Delivery', 115), ('type', 'Message', 105), ('detail', 'Item / details', 200)):
            self.messages.heading(name, text=title)
            self.messages.column(name, width=width, minwidth=70)
        self.messages.tag_configure('low', background='#fef3c7', foreground='#78350f')
        self.messages.grid(row=0, column=0, sticky='nsew')
        message_scroll = ttk.Scrollbar(monitor, command=self.messages.yview)
        message_scroll.grid(row=0, column=1, sticky='ns')
        self.messages.configure(yscrollcommand=message_scroll.set)
        ttk.Label(monitor, text='Latest 100 sent + 100 queued; low_inventory highlighted.').grid(
            row=1, column=0, columnspan=2, sticky='w')
        self.feedback = ttk.Label(page, text='Ready. Log in to begin.', wraplength=950)
        self.feedback.grid(row=7, column=0, columnspan=2, sticky='ew')
        self.refresh()

    @staticmethod
    def _entry(parent, label, variable, row, **options):
        """Create a labeled entry bound to variable; forward options and return the widget."""
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky='w', pady=3)
        entry = ttk.Entry(parent, textvariable=variable, **options)
        entry.grid(row=row, column=1, sticky='ew', padx=(8, 0), pady=3)
        return entry

    def _button(self, parent, text, action, row, column, **grid_options):
        """Create a button routed through perform(); apply grid options and return it."""
        button = ttk.Button(parent, text=text, command=lambda: self.perform(text, action))
        button.grid(row=row, column=column, sticky='w', padx=(0, 8), pady=4, **grid_options)
        return button

    def _login(self):
        """Run login feedback and clear the PIN field even after rejection."""
        try:
            self.perform('Login', lambda: self.actions.login(self.employee.get(), self.pin.get()))
        finally:
            self.pin.set('')

    def _dispense(self):
        """Request the selected item and reset removed text only after approval."""
        if self.perform('Dispense', lambda: self.actions.dispense(self.item.get(), self.quantity.get())):
            self.removed.set('0')

    # Buttons use perform() to run an action, show success or failure,
    # and refresh the screen. The window does not change stock directly.
    def perform(self, label, action):
        """One callback boundary for errors, session audit, and display refresh."""
        success = False
        try:
            session = self.system.status()['session']
            if session:
                self.system.logger.recordEvent(f'GUI action selected: {label}', session['id'])
            message = action()
            self.feedback.configure(text=message, foreground='#166534')
            success = True
        except (ValueError, RuntimeError, OSError) as exc:
            self.feedback.configure(text=f'Operation not completed: {exc}', foreground='#b91c1c')
        finally:
            self.refresh()
        return success

    # This reads copies of cabinet status and stock. The window stores display
    # values, while the cabinet modules keep the actual session and drawer state.
    def refresh(self):
        """Rebuild status, drawer cards, event log, and message rows from current snapshots."""
        status, inventory, events = self.actions.snapshot()
        power = status['power']
        session = status['session']
        user = f"{session['employee_id']} ({session['id']})" if session else 'Not authenticated'
        hours = power['battery_remaining_seconds'] / 3600
        self.status_text.set(
            f"Mode: {status['mode']}    |    Monitoring: {'CONNECTED' if status['monitoring_connected'] else 'OFFLINE'}"
            f"    |    Power: {power['source']}    |    Battery: {hours:.2f} h remaining\n"
            f"Session: {user}    |    {'Operational' if power['operational'] else 'NO POWER'}"
            f"    |    Queued messages: {status['queued_messages']}")
        drawer = status['drawer']
        mode_styles = {
            'NORMAL': ('NORMAL MODE', '#e2e8f0', '#142b3f'),
            'OFFLINE': ('OFFLINE MODE | Monitoring connection unavailable', '#fef3c7', '#78350f'),
            'REPAIR': ('REPAIR MODE | Maintenance required - dispensing blocked', '#fee2e2', '#991b1b'),
        }
        label, background, foreground = mode_styles[status['mode']]
        self.mode_indicator.configure(text=label, background=background, foreground=foreground)
        for item, card in self.drawer_cards.items():
            opened = drawer['accessible_item'] == item
            led = drawer['led_on_item'] == item
            remaining = max(0, drawer['configured_open_time'] - drawer['elapsed_seconds'])
            timer = f'Remaining open time: {remaining:g} simulated seconds' if opened else 'Drawer secured'
            policy = self.system.inventory.getItemPolicy(item)
            threshold = policy.get('low_threshold')
            warning = '    |    LOW INVENTORY' if threshold is not None and inventory[item] < threshold else ''
            card.configure(text=f"{item}    |    Inventory: {inventory[item]}{warning}\n"
                                f"Maximum quantity: {policy.get('maximum', 'Not configured')}    |    Low-inventory threshold: {policy.get('low_threshold', 'Not configured')}\n"
                                f"{'UNLOCKED' if opened else 'LOCKED'}    |    LED: {'ON' if led else 'OFF'}\n{timer}",
                           background='#dcfce7' if opened else '#f1f5f9', foreground='#142b3f')
        enabled = (self.system.communication.isEnabled() if hasattr(self.system.communication, 'isEnabled')
                   else status['monitoring_connected'])
        self.connection_button.configure(text='Lose Connection' if enabled else 'Restore Connection')
        self.power_button.configure(text='Lose Direct Power' if power['source'] == 'DIRECT' else 'Restore Direct Power')
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.insert('end', '\n'.join(f"{e['timestamp']}  [{e['session_id'] or 'system'}]  {e['event']}" for e in events))
        self.log.configure(state='disabled')
        self.log.see('end')
        for row in self.messages.get_children():
            self.messages.delete(row)
        latest_low = None
        for values in self.actions.monitoring_messages():
            low = values[1] == 'low_inventory'
            row = self.messages.insert('', 'end', values=values, tags=('low',) if low else ())
            if low:
                latest_low = row
        if latest_low is not None:
            self.messages.see(latest_low)


# Each launch uses a fresh temporary state file that is deleted on exit.
# Start here to change whether GUI sessions keep their data between launches.
def main():
    """Run Tk with fresh temporary state; discard it after the window closes.

    Ignore TclError from destroying an already closed root."""
    with tempfile.TemporaryDirectory(prefix='adc_gui_') as directory:
        root = tk.Tk()
        try:
            ADCGUI(root, ADCSystem(Path(directory) / 'state.json'))
            root.mainloop()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass


if __name__ == '__main__':
    main()
