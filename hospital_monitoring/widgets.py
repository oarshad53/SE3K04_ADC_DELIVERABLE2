"""Reusable hover help and alarm-action presentation rules."""

import tkinter as tk
from tkinter import ttk
from .common import alarm_category_help


class Tooltip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.pending = None
        self.window = None
        widget.bind("<Enter>", self.schedule, add="+")
        for event in ("<Leave>", "<ButtonPress>", "<Destroy>"):
            widget.bind(event, self.hide, add="+")

    def schedule(self, event=None):
        self.hide()
        self.pending = self.widget.after(500, self.show)

    def show(self):
        self.pending = None
        if not self.widget.winfo_exists() or not self.widget.winfo_ismapped():
            return
        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        label = tk.Label(
            self.window,
            text=self.text,
            justify="left",
            wraplength=370,
            padx=10,
            pady=8,
            background="#fff9dc",
            foreground="#182334",
            relief="solid",
            borderwidth=1,
        )
        label.pack()
        self.window.update_idletasks()
        anchor = getattr(
            self,
            "anchor",
            (
                self.widget.winfo_rootx() + 12,
                self.widget.winfo_rooty() + self.widget.winfo_height() + 6,
            ),
        )
        x = min(anchor[0], self.widget.winfo_screenwidth() - self.window.winfo_reqwidth() - 12)
        y = min(anchor[1], self.widget.winfo_screenheight() - self.window.winfo_reqheight() - 12)
        self.window.geometry(f"+{max(0,x)}+{max(0,y)}")

    def hide(self, event=None):
        if self.pending:
            try:
                self.widget.after_cancel(self.pending)
            except tk.TclError:
                pass
            self.pending = None
        if self.window:
            try:
                self.window.destroy()
            except tk.TclError:
                pass
            self.window = None


HELP = {
    "Sign out / switch": "End this MS session; enter another account in the sign-in section. Monitoring continues.",
    "Add employee": "Create a temporary employee account using the guided role, password and confirmation pages.",
    "Sign in with these credentials": "Validate the account and password shown above. Administrator also requires the current displayed verification code.",
    "Use Administrator": "Fill the administrator demo account and password. Enter the live code, then click Sign in.",
    "Use Technician": "Fill tech / TechDemo2026!. Click Sign in, then handle Major mechanical alarms or the technician part of Critical approval.",
    "Use Nurse": "Fill nurse / NurseDemo2026!. Click Sign in to monitor inventory or handle Operational alarms.",
    "Use Pharmacist": "Fill pharm / PharmDemo2026!. Click Sign in to view inventory and reports.",
    "Authorize ADC employees": "Administrator-only: select locally provisioned ADC employee IDs and reauthenticate before sending the list. The ADC confirms its saved update.",
    "Authenticate": "Check your account and password. Administrator accounts then open a separate six-digit verification-code window. Other roles do not need a code.",
    "Verify code": "Verify the administrator-only six-digit code shown at the top of the simulator. A valid code completes this sign-in or alarm approval.",
    "Cancel": "Close this dialog without signing in, changing the nickname, or approving an alarm.",
    "SET": "Save this nickname for the selected cabinet. It appears after the cabinet ID in both windows. The permanent cabinet ID and its history stay unchanged. Leave empty to remove the nickname.",
    "Set nickname": "Open a small dialog to name the selected virtual cabinet, for example ADC-01-North Ward. This does not change its underlying identity.",
    "Sign in / switch": "Sign in with a demo account or switch the current dashboard user. Administrator login includes a separate second-factor step.",
    "Sign out": "End the current dashboard session and hide protected cabinet, alarm and report details. Monitoring and logging continue in the background.",
    "Acknowledge": "Record that you have seen this alarm and silence its current sound. Acknowledgement does not fix or resolve the alarm.",
    "Resolve: check recovery": "Ask the selected virtual ADC for fresh recovery evidence. Only normal, validated inputs enable authenticated approval; faulty or missing inputs keep the alarm unresolved.",
    "Authenticate approval": "Re-enter the authorized approver account. Recovery is checked again before approval. Critical alarms need two different people: an administrator and a technician.",
    "Apply": "Refresh the report using the selected record scope and filters. Cabinet search accepts partial IDs such as 01 and nicknames. Filters combine; the end time is exclusive.",
    "Export matching rows to CSV": "Save the currently displayed report rows as a concise CSV: time, cabinet, actor, outcome and what changed. Full internal evidence is excluded.",
    "Inspect full evidence": "Open the selected row's original audit evidence in a separate window. The normal report stays concise.",
    "Export full audit evidence": "Export the matching rows with their full evidence. Use this for audit inspection; the normal CSV export contains only concise changes.",
    "Generate completed-day reports": "Create missing daily reports for completed UTC days in the local database. Today is not complete until midnight; existing reports are not duplicated.",
    "Connect": "Connect the selected virtual cabinet. Its valid observations can appear in the Monitoring System on the next poll.",
    "Disconnect": "Stop sending observations for the selected cabinet. MS retains last known data, marks it stale after 5 seconds, and flags a connection fault after 15 seconds without valid contact.",
    "Connect all 10": "Connect all ten registered virtual cabinets so the Monitoring System can display and monitor them together.",
    "Raise / raise again": "Make this fault active and send a NEW alarm event. Raising it again reactivates sound and resets pending recovery evidence and approvals.",
    "Set recovery inputs NORMAL": "Make the selected fault's diagnostic or sensor inputs normal. Minor alarms resolve automatically. Other alarms still need acknowledgement, verified recovery and authorized approval in MS.",
    "Resend same alarm message": "Resend the last raised alarm for the SELECTED cabinet with the SAME event ID. MS should ignore the duplicate: no new alarm, repeated sound or reset approvals. Raise an alarm first.",
    "Simulate dispense": "Subtract the entered quantity of the selected drug and send a fictional dispensing record. The quantity must be positive and no greater than available stock.",
    "SET name": "Rename the selected drug in a small dialog. Its stable item ID, quantity and restock history stay unchanged.",
    "SET amount": "Set how many units the Restock button will ADD to this item. This changes the future restock amount only; it does not change stock now.",
    "Restock": "ADD the displayed restock amount to the selected drug's current stock. Record the restock time and send the event to MS. This does not set the total stock.",
    "Add item": "Add another drug to the selected cabinet, initially named Unnamed drug N, with zero stock and no restock time. You can rename and restock it afterward.",
    "Save drug name": "Save the selected drug's new display name. Its item ID and existing stock and history stay unchanged.",
    "Save restock amount": "Set the number of units to ADD on each future click of Restock for this drug. Existing inventory is not changed by saving this setting.",
    "Restore stock to 20": "Set the selected cabinet/item stock to 20 units. The Monitoring System sees the updated inventory on its next poll.",
    "Clock ahead +10s": "Move the selected ADC's outgoing timestamps ten seconds ahead of actual UTC. This exceeds the +/-5-second tolerance, so MS logs a timestamp incident and retains accepted data.",
    "Clock behind -10s": "Move the selected ADC's outgoing timestamps ten seconds behind actual UTC. This exceeds the +/-5-second tolerance, so MS logs a timestamp incident and retains accepted data.",
    "Restore valid clock": "Remove the selected ADC's test clock offset. Later valid updates pass independently; an earlier bad timestamp does not block them.",
    "Toggle frozen observations": "Freeze or resume when inventory was observed while messages continue. After more than 5 seconds the inventory is stale, even though the ADC remains online. No extra clock allowance is added.",
    "Send status request to MS": "Send a virtual ADC request asking whether MS is available. Watch the request-status banner here for the response and the MS banner for confirmation of receipt.",
}


class CategoryTooltip:
    """Hover help only over a Treeview's alarm-category cells."""

    def __init__(self, tree, column):
        self.tree = tree
        self.column = column
        self.cell = None
        self.tip = Tooltip(tree, "")
        # Tooltip's default Enter binding is unnecessary for cell-specific help.
        tree.unbind("<Enter>")
        tree.bind("<Motion>", self.motion, add="+")
        tree.bind("<Leave>", self.leave, add="+")

    def leave(self, event=None):
        self.cell = None
        self.tip.hide()

    def motion(self, event):
        row = self.tree.identify_row(event.y)
        column = self.tree.identify_column(event.x)
        cell = (row, column)
        if cell == self.cell:
            return
        self.cell = cell
        self.tip.hide()
        if row and column == self.column and self.tree.identify_region(event.x, event.y) == "cell":
            category = self.tree.set(row, self.tree["columns"][int(column[1:]) - 1])
            self.tip.text = "\n\n".join(
                alarm_category_help(c.strip()) for c in category.split(", ")
            )
            self.tip.anchor = (event.x_root + 12, event.y_root + 20)
            self.tip.schedule()


def attach_tooltips(parent):
    for child in parent.winfo_children():
        if isinstance(child, (ttk.Button, tk.Button)):
            text = str(child.cget("text"))
            if text not in HELP:
                raise ValueError("Missing button help: " + text)
            if not hasattr(child, "tooltip"):
                child.tooltip = Tooltip(child, HELP[text])
        attach_tooltips(child)
