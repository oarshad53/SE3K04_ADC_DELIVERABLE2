"""Run with: python main.py | Demo: python main.py --demo

Educational simulator only: no real cabinet, medication, or hospital connection.
"""
import json
import math
import sys
import tempfile
from pathlib import Path

from modules.authentication import AuthenticationAndAccessControl
from modules.communication import CommunicationManager
from modules.data_store import LocalDataStore
from modules.dispensing import DispensingController
from modules.drawer_adapter import MedicationDrawerAdapter
from modules.event_logger import EventLogger
from modules.inventory import InventoryManager
from modules.operational_modes import FaultAndOperationalModeManager
from modules.power_monitor import PowerMonitor
from modules.user_interface import UserInterface
from modules.user_io_adapter import UserIOAdapter


# This class creates the cabinet modules and connects them to each other.
# gui.py main() creates an ADCSystem for the window to use.
class ADCSystem:
    """Composition root: wires modules and coordinates system-wide actions.

    Module objects are public collaborators; their state is private. System-wide
    actions coordinate their interfaces without taking ownership of module state.
    """

    def __init__(self, state_path="adc_state.json", communication_factory=CommunicationManager, ordered_items=False):
        self.store = LocalDataStore(state_path, ordered_items=ordered_items)
        self.communication = communication_factory(self.store)
        self.logger = EventLogger(self.store, self.communication)
        self.modes = FaultAndOperationalModeManager(self.logger, self.store)
        self.power = PowerMonitor()
        self.auth = AuthenticationAndAccessControl(self.store, self.logger)
        self.inventory = InventoryManager(self.store, self.communication)
        # Change open_time here to change how long a drawer may stay open.
        # The drawer adapter currently accepts a value greater than zero and at most 15.
        self.drawer = MedicationDrawerAdapter(open_time=15)
        self.dispensing = DispensingController(
            self.auth, self.inventory, self.drawer,
            self.logger, self.modes, self.power,
            store=self.store,
        )
        self.hardware_io = UserIOAdapter()
        self.ui = UserInterface(self.hardware_io)

    # GUIActions.toggle_connection() in gui.py calls this. Both message delivery
    # and NORMAL/OFFLINE mode must be told about the connection change.
    def set_connection(self, connected):
        """Set mock transport and mode connectivity, log transition; return mode."""
        self.communication.setConnection(connected)
        result = self.modes.setConnection(connected)
        self.logger.recordEvent("Monitoring connection restored" if connected else "Monitoring connection lost")
        return result

    def set_power(self, direct_power):
        """Set power source, log transition; return detached power status."""
        self.power.setDirectPower(direct_power)
        self.logger.recordEvent("Direct power restored" if direct_power else "Switched to battery")
        return self.power.getPowerStatus()

    def advance_time(self, seconds):
        """Advance finite nonnegative simulated time; return closure quantity or None. Invalid time raises ValueError."""
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and nonnegative")
        self.power.advanceTime(seconds)
        result = self.dispensing.advanceTime(seconds)
        return result

    # Start here to change what happens when a user finishes.
    # The drawer must be closed before inventory is sent and the user is logged out.
    def end_session(self):
        """Publish inventory and end session; return session ID. Raise ValueError if absent or a drawer request remains pending."""
        if self.auth.getSession() is None:
            raise ValueError("No authenticated session is active")
        if self.dispensing.hasPendingRequest():
            raise ValueError("Close the current drawer before ending this session")
        self.inventory.publishInventory()
        return self.auth.endSession()

    # gui.py GUIActions.snapshot() reads this combined status for the screen.
    # The modules return copies; changing this result cannot change cabinet state.
    def status(self):
        """Return detached mode, connection, power, drawer, session and delivery-count views."""
        return {
            "mode": self.modes.getMode(),
            "monitoring_connected": self.communication.getConnectionStatus(),
            "power": self.power.getPowerStatus(),
            "drawer": self.drawer.getDrawerStatus(),
            "session": self.auth.getSession(),
            **self.communication.getDeliveryStatus(),
        }


# This loop turns terminal menu choices into calls to the cabinet modules.
# Start here to add or change what a terminal option does.
def run_interactive():
    """Dispatch terminal choices until exit, EOF, or keyboard interruption.

    Report rejected operations and continue; return None on normal exit."""
    adc = ADCSystem()
    adc.ui.displayStatus("Fictional sample items: ITEM-A, ITEM-B. Demo only; no real devices.")
    adc.ui.displayStatus("Demo credentials: N001 / 1234 or N002 / 4321")
    while True:
        try:
            choice = adc.ui.getUserRequest()
            if adc.auth.getSession():
                adc.logger.recordEvent(f"Menu action selected: {choice}", adc.auth.getSession()["id"])
            if choice == "0":
                adc.ui.displayStatus("Simulation closed.")
                return
            elif choice == "1":
                if adc.modes.getMode() == "REPAIR" or not adc.power.getPowerStatus()["operational"]:
                    raise ValueError("ADC is not available for authenticated dispensing")
                identifier = adc.hardware_io.readID()
                pin = adc.hardware_io.readPIN()
                session = adc.auth.authenticate(identifier, pin)
                adc.ui.displayStatus("Authenticated" if session else "Authentication rejected")
            elif choice == "2":
                item = adc.ui.prompt("Item (ITEM-A or ITEM-B): ").upper()
                count = int(adc.ui.prompt("Quantity requested: "))
                session = adc.auth.getSession()
                success, detail = adc.dispensing.dispense(item, count, session["id"] if session else None)
                adc.ui.displayStatus(("APPROVED: " if success else "REJECTED: ") + detail)
            elif choice == "3":
                count = int(adc.ui.prompt("Simulated total quantity removed from this opening: "))
                adc.dispensing.recordRemoval(count)
                adc.ui.displayStatus(f"Recorded {count} unit(s) removed (inventory updates on close)")
            elif choice == "4":
                remaining = adc.dispensing.closeDrawer()
                adc.ui.displayStatus(f"Drawer closed; new recorded inventory: {remaining}")
            elif choice == "5":
                seconds = float(adc.ui.prompt("Simulated seconds to advance: "))
                result = adc.advance_time(seconds)
                adc.ui.displayStatus("Timer advanced. Drawer automatically closed." if result is not None
                                     else "Timer advanced. Drawer unchanged.")
            elif choice == "6":
                adc.end_session()
                adc.ui.displayStatus("Session ended; inventory update sent or queued")
            elif choice == "7":
                adc.ui.displayStatus(json.dumps(adc.inventory.getInventory(), indent=2))
            elif choice == "8":
                adc.ui.displayStatus(json.dumps(adc.logger.getEvents(30)[-20:], indent=2))
            elif choice == "9":
                connected = not adc.communication.getConnectionStatus()
                adc.set_connection(connected)
                adc.ui.displayStatus(f"Monitoring connected: {connected}; ADC mode: {adc.modes.getMode()}")
            elif choice == "10":
                adc.modes.reportFault("Simulated drawer lock hardware fault", maintenance_required=True)
                adc.ui.displayStatus("Fault logged. ADC is in REPAIR mode")
            elif choice == "11":
                adc.ui.displayStatus("Maintenance permitted" if adc.modes.maintenancePermitted()
                                     else "Maintenance denied: not in Repair Mode")
            elif choice == "12":
                mode = adc.modes.completeRepair()
                adc.ui.displayStatus(f"Repair completed. ADC mode: {mode}")
            elif choice == "13":
                status = adc.set_power(adc.power.getPowerStatus()["source"] != "DIRECT")
                adc.ui.displayStatus(json.dumps(status, indent=2))
            elif choice == "14":
                adc.ui.displayStatus(json.dumps(adc.status(), indent=2))
            elif choice == "15":
                sample = ["N001", "N002"]
                adc.communication.receiveAuthorizedIDs(sample)
                adc.logger.recordEvent("Authorized employee ID list received")
                adc.ui.displayStatus("Received example authorized ID list from mock HMS")
            else:
                adc.ui.displayStatus("Unknown menu choice")
        except (ValueError, ConnectionError, RuntimeError) as exc:
            adc.ui.displayStatus(f"Operation not completed: {exc}")
        except (EOFError, KeyboardInterrupt):
            adc.ui.displayStatus("\nSimulation closed.")
            return


# This runs a fixed example. run_interactive() and gui.py let a person
# choose actions during the demonstration.
def run_demo():
    """Quick repeatable scenario without changing the user's saved inventory."""
    with tempfile.TemporaryDirectory() as temp_dir:
        adc = ADCSystem(Path(temp_dir) / "demo_state.json")
        print("=== AUTOMATED ADC DEMO (FAKE ITEMS / NO PHYSICAL HARDWARE) ===")
        session = adc.auth.authenticate("N001", "1234")
        print("1. Valid ID + PIN ->", "authenticated" if session else "rejected")
        accepted, detail = adc.dispensing.dispense("ITEM-A", 1, session)
        print("2. Dispensing request ->", accepted, detail)
        adc.dispensing.recordRemoval(1)
        adc.dispensing.closeDrawer()
        adc.end_session()
        print("3. Inventory ITEM-A ->", adc.inventory.getQuantity("ITEM-A"))
        print("4. Event log entries ->", len(adc.logger.getEvents(30)))
        adc.set_connection(False)
        print("5. Simulated connection loss ->", adc.modes.getMode())
        adc.set_connection(True)
        print("6. Simulated reconnect ->", adc.modes.getMode())
        adc.modes.reportFault("Simulated hardware fault")
        print("7. Fault ->", adc.modes.getMode(), "maintenance:", adc.modes.maintenancePermitted())
        adc.modes.completeRepair()
        adc.set_power(False)
        print("8. Direct power lost ->", adc.power.getPowerStatus()["source"])
        print("9. Simulation complete. No real medication or hospital system used.")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        run_demo()
    else:
        run_interactive()
