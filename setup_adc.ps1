# Run from the root of your cloned Git repository.
# This creates/overwrites the D2 simulator source files, tests, and README.
$ErrorActionPreference = 'Stop'
$root = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
if (Test-Path -LiteralPath (Join-Path $root 'main.py')) {
    throw 'The simulator already exists. This original bootstrap would overwrite local fixes. Run main.py instead.'
}
$utf8 = New-Object System.Text.UTF8Encoding($false)

$file = Join-Path $root '.gitignore'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
.venv/
__pycache__/
*.pyc
.pytest_cache/
adc_state.json
adc_state.json.tmp
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'README.md'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
# SFWRENG 3K04 — Automated Dispensing Cabinet (ADC), Deliverable 2

**Educational software simulator only.** The program controls no real medication drawers, provides no medical guidance, and does not connect to a hospital system. `ITEM-A` and `ITEM-B` are fictional sample items.

## Run on Windows (Python 3.9+)

From the repository root in PowerShell:

```powershell
py main.py
```

For a quick scripted demonstration:

```powershell
py main.py --demo
```

Run automated checks:

```powershell
py -m unittest discover -s tests -v
```

No third-party dependencies are needed.

## Demo credentials

- Employee ID `N001`, PIN `1234`
- Employee ID `N002`, PIN `4321`

PIN entry displays `*` on Windows terminals. PINs are fictional test credentials stored locally for easy demonstration **and are not appropriate for real clinical authentication**.

## Demonstration walkthrough

1. Choose **1** to log in (N001 / 1234).
2. Choose **2** to request ITEM-A, quantity 1. A virtual drawer unlocks and its LED is on.
3. Choose **3** to simulate removing 1 item. Choose **4** to close the drawer; inventory updates now.
4. Choose **6** to end the session, which sends the inventory update to the mock Hospital Monitoring System. Choose **8** to view event logs.
5. Choose **9** to simulate loss of the HMS connection. The system goes OFFLINE; logs/messages queue and authenticated local dispensing remains available.
6. Choose **9** again to reconnect; queued messages are delivered and mode returns to NORMAL.
7. Choose **10** to inject a maintenance-required hardware fault, choose **11** to verify maintenance is permitted, then choose **12** to finish repair.
8. Choose **13** to switch to simulated battery power; view power status with **14**.
9. Optional: Open a drawer and choose **5** to advance simulated time by 15 seconds, triggering automatic closure.

## Architecture ↔ code mapping

| D2 Module | Python file | Main class |
|---|---|---|
| User Interface | `modules/user_interface.py` | `UserInterface` |
| Authentication and Access Control | `modules/authentication.py` | `AuthenticationAndAccessControl` |
| Dispensing Controller | `modules/dispensing.py` | `DispensingController` |
| Inventory Manager | `modules/inventory.py` | `InventoryManager` |
| Event Logger | `modules/event_logger.py` | `EventLogger` |
| Fault and Operational Mode Manager | `modules/operational_modes.py` | `FaultAndOperationalModeManager` |
| Communication Manager | `modules/communication.py` | `CommunicationManager` |
| Local Data Store | `modules/data_store.py` | `LocalDataStore` |
| User I/O Adapter | `modules/user_io_adapter.py` | `UserIOAdapter` |
| Medication Drawer Adapter | `modules/drawer_adapter.py` | `MedicationDrawerAdapter` |
| Power Monitor | `modules/power_monitor.py` | `PowerMonitor` |

`main.py` composes the modules and runs the demo; `tests/test_adc.py` contains integration checks.

## D2 limitations and design assumptions

- Hardware, HMS communications, and medication-removal information are **simulated**, not verified physically.
- The `advance simulated time` option drives the drawer timer and battery countdown. It is not a real-time guarantee.
- The backup battery starts with a simulated capacity of 10 hours. It is not a physical battery test.
- Restart readiness within 60 seconds is not timed/validated by these tests.
- Local event logs and inventory persist to `adc_state.json`, which is ignored by Git. No automatic log deletion is performed; at least 30 days of events remain retrievable when retained.
- The hospital-defined limits and low-inventory thresholds are **fictional test values**, not clinical dosage guidance.
- The latest authorized ID list persists locally; credentials for newly added IDs would require a separate secure provisioning mechanism in a real system.
- Messages generated offline are queued **in memory**, then flushed on reconnection. They do not survive program shutdown.
- Priority for overlapping conditions: Repair Mode takes precedence over Offline Mode; battery supply is tracked separately.
- Interface names intentionally match the draft D2 document where practical; confirm final documentation against code before submitting.
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'main.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Run with: python main.py | Demo: python main.py --demo

Educational simulator only: no real cabinet, medication, or hospital connection.
"""
import json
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


class ADCSystem:
    """Composition root: wires the defined modules together."""

    def __init__(self, state_path="adc_state.json"):
        self.store = LocalDataStore(state_path)
        self.communication = CommunicationManager(self.store)
        self.logger = EventLogger(self.store, self.communication)
        self.modes = FaultAndOperationalModeManager(self.logger)
        self.power = PowerMonitor()
        self.auth = AuthenticationAndAccessControl(self.store, self.logger)
        self.inventory = InventoryManager(self.store, self.communication)
        self.drawer = MedicationDrawerAdapter(open_time=15)
        self.dispensing = DispensingController(
            self.store, self.auth, self.inventory, self.drawer,
            self.logger, self.modes, self.power,
        )
        self.hardware_io = UserIOAdapter()
        self.ui = UserInterface(self.hardware_io)

    def set_connection(self, connected):
        self.communication.setConnection(connected)
        result = self.modes.setConnection(connected)
        self.logger.recordEvent("Monitoring connection restored" if connected else "Monitoring connection lost")
        return result

    def set_power(self, direct_power):
        self.power.setDirectPower(direct_power)
        self.logger.recordEvent("Direct power restored" if direct_power else "Switched to battery")
        return self.power.getPowerStatus()

    def advance_time(self, seconds):
        if seconds < 0:
            raise ValueError("Time cannot go backward")
        self.power.advanceTime(seconds)
        result = self.dispensing.advanceTime(seconds)
        return result

    def end_session(self):
        if self.dispensing.pending is not None:
            raise ValueError("Close the current drawer before ending this session")
        self.inventory.publishInventory()
        return self.auth.endSession()

    def status(self):
        return {
            "mode": self.modes.getMode(),
            "monitoring_connected": self.communication.getConnectionStatus(),
            "power": self.power.getPowerStatus(),
            "drawer": self.drawer.getDrawerStatus(),
            "session": self.auth.active_session,
            "queued_messages": len(self.communication.pending),
            "hms_messages_received": len(self.communication.received_by_hms),
        }


def run_interactive():
    adc = ADCSystem()
    adc.ui.displayStatus("Fictional sample items: ITEM-A, ITEM-B. Demo only; no real devices.")
    adc.ui.displayStatus("Demo credentials: N001 / 1234 or N002 / 4321")
    while True:
        try:
            choice = adc.ui.getUserRequest()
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
                session = adc.auth.active_session
                success, detail = adc.dispensing.dispense(item, count, session["id"] if session else None)
                adc.ui.displayStatus(("APPROVED: " if success else "REJECTED: ") + detail)
            elif choice == "3":
                count = int(adc.ui.prompt("Simulated quantity removed from open drawer: "))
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
                status = adc.set_power(not adc.power.direct_power)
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
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/__init__.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'

'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/authentication.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Classroom-only authentication: test credentials, no production security claims."""
import secrets


class AuthenticationAndAccessControl:
    def __init__(self, store, logger):
        self.store = store
        self.logger = logger
        self.active_session = None

    def authenticate(self, employee_id, pin):
        employee_id = str(employee_id).strip()
        pin = str(pin)
        authorized = employee_id in self.store.getRecord("authorized_ids")
        if not authorized:
            self.logger.recordEvent(f"Unsuccessful employee ID authentication: {employee_id}")
            return None
        # Real ADCs require a hardened credential provider. These are dummy demo PINs.
        valid_pin = len(pin) == 4 and pin.isdigit() and (
            self.store.getRecord("demo_pins", employee_id) == pin
        )
        if not valid_pin:
            return None
        if self.active_session:
            raise ValueError("End the existing session before logging in again")
        session_id = secrets.token_hex(6)
        self.active_session = {"id": session_id, "employee_id": employee_id}
        self.store.saveRecord("sessions", {"id": session_id, "employee_id": employee_id})
        self.logger.recordEvent("Authentication succeeded", session_id)
        return session_id

    def isAuthenticated(self, sessionId):
        return self.active_session is not None and self.active_session["id"] == sessionId

    def endSession(self):
        if not self.active_session:
            raise ValueError("No authenticated session is active")
        old = self.active_session
        self.logger.recordEvent("Session ended", old["id"])
        self.active_session = None
        return old["id"]
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/communication.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Simulated ADC ↔ Hospital Monitoring System messages. No network access."""
from copy import deepcopy


class CommunicationManager:
    def __init__(self, store):
        self.store = store
        self.connected = True
        self.received_by_hms = []
        self.pending = []

    def getConnectionStatus(self):
        return self.connected

    def setConnection(self, connected):
        was_connected = self.connected
        self.connected = bool(connected)
        if self.connected and not was_connected:
            # A simulated immediate reconnection satisfies the 10-second requirement.
            self.received_by_hms.extend(self.pending)
            self.pending.clear()
        return self.connected

    def _send(self, kind, payload):
        message = {"type": kind, "payload": deepcopy(payload)}
        if self.connected:
            self.received_by_hms.append(message)
            return "sent"
        self.pending.append(message)
        return "queued (offline)"

    def sendInventory(self, inventory):
        return self._send("inventory_update", inventory)

    def sendLowInventory(self, medication, quantity):
        return self._send("low_inventory", {"item": medication, "quantity": quantity})

    def sendEvent(self, event):
        return self._send("event_log", event)

    def receiveAuthorizedIDs(self, identifiers):
        if not self.connected:
            raise ConnectionError("Monitoring system is offline")
        if not isinstance(identifiers, (list, set, tuple)):
            raise ValueError("Identifiers must be a list or set")
        cleaned = sorted(set(str(value).strip() for value in identifiers))
        if not cleaned or any(not value for value in cleaned):
            raise ValueError("Authorized ID list must not be empty")
        self.store.saveRecord("authorized_ids", cleaned)
        return cleaned
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/data_store.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Local JSON persistence for a fictional ADC classroom simulation."""
import json
from copy import deepcopy
from pathlib import Path


class LocalDataStore:
    def __init__(self, path="adc_state.json"):
        self.path = Path(path)
        self.data = {
            "inventory": {"ITEM-A": 12, "ITEM-B": 8},
            "max_dose": {"ITEM-A": 2, "ITEM-B": 3},
            "low_threshold": {"ITEM-A": 3, "ITEM-B": 2},
            "authorized_ids": ["N001", "N002"],
            "demo_pins": {"N001": "1234", "N002": "4321"},
            "events": [],
            "sessions": [],
        }
        if self.path.exists():
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                raise ValueError("The saved ADC state must be a JSON object")
            self.data.update(saved)
        self._save()

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    def saveRecord(self, record_type, data):
        if record_type in ("events", "sessions"):
            self.data[record_type].append(deepcopy(data))
        elif record_type in ("inventory", "max_dose", "low_threshold", "authorized_ids", "demo_pins"):
            self.data[record_type] = deepcopy(data)
        else:
            raise ValueError(f"Unknown data record type: {record_type}")
        self._save()

    def getRecord(self, record_type, record_id=None):
        if record_type not in self.data:
            raise ValueError(f"Unknown data record type: {record_type}")
        result = self.data[record_type]
        if record_id is not None:
            if not isinstance(result, dict):
                raise ValueError("Individual record lookup requires a mapping")
            result = result.get(record_id)
        return deepcopy(result)
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/dispensing.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Dose validation, exclusive drawer access, and completion on drawer closure."""
from modules.drawer_adapter import HardwareFault


class DispensingController:
    def __init__(self, store, auth, inventory, drawer, logger, modes, power):
        self.store = store
        self.auth = auth
        self.inventory = inventory
        self.drawer = drawer
        self.logger = logger
        self.modes = modes
        self.power = power
        self.pending = None

    def validateRequest(self, medication, dose, sessionId):
        if not self.auth.isAuthenticated(sessionId):
            return False, "User is not authenticated"
        if self.modes.getMode() == "REPAIR":
            return False, "ADC is in Repair Mode"
        if not self.power.getPowerStatus()["operational"]:
            return False, "No power is available"
        if self.drawer.open_item is not None:
            return False, "Another drawer is already accessible"
        maximum = self.store.getRecord("max_dose", medication)
        if maximum is None:
            return False, "Unknown medication/item"
        if isinstance(dose, bool) or not isinstance(dose, int) or dose <= 0:
            return False, "Requested quantity must be a positive integer"
        if dose > maximum:
            return False, "Requested quantity exceeds the allowed maximum"
        if dose > self.inventory.getQuantity(medication):
            return False, "Insufficient recorded inventory"
        return True, "Accepted"

    def dispense(self, medication, dose, sessionId):
        allowed, reason = self.validateRequest(medication, dose, sessionId)
        if not allowed:
            self.logger.recordEvent(f"Dispensing request rejected: {reason}", sessionId)
            return False, reason
        try:
            self.drawer.unlockDrawer(medication)
            self.drawer.setLED(medication, True)
        except HardwareFault as exc:
            self.modes.reportFault(str(exc))
            return False, str(exc)
        self.pending = {"item": medication, "requested": dose, "removed": 0, "session_id": sessionId}
        self.logger.recordEvent(f"Opened drawer for {medication} (request {dose})", sessionId)
        return True, "Approved drawer unlocked and illuminated"

    def recordRemoval(self, count):
        if self.pending is None:
            raise ValueError("No drawer is open")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError("Removed quantity must be a nonnegative integer")
        if count > self.pending["requested"]:
            raise ValueError("Removed quantity cannot exceed the approved request")
        self.pending["removed"] = count
        return count

    def _finish_close(self, item):
        if self.pending is None or self.pending["item"] != item:
            raise RuntimeError("Closed drawer has no matching request")
        result = self.inventory.updateQuantity(item, self.pending["removed"])
        self.logger.recordEvent(
            f"Closed drawer {item}; removed {self.pending['removed']}; remaining {result}",
            self.pending["session_id"],
        )
        self.pending = None
        return result

    def closeDrawer(self):
        closed = self.drawer.closeDrawer()
        if closed is None:
            raise ValueError("No drawer is open")
        return self._finish_close(closed)

    def advanceTime(self, seconds):
        closed = self.drawer.advanceTime(seconds)
        if closed is not None:
            return self._finish_close(closed)
        return None
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/drawer_adapter.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Mock hardware adapter: controls one simulated drawer and its LED."""


class HardwareFault(Exception):
    pass


class MedicationDrawerAdapter:
    def __init__(self, open_time=15):
        if not (0 < open_time <= 15):
            raise ValueError("Configured drawer open time must be 1–15 seconds")
        self.open_time = open_time
        self.open_item = None
        self.led_item = None
        self.elapsed = 0.0
        self.fail_next_unlock = False

    def unlockDrawer(self, item):
        if self.fail_next_unlock:
            self.fail_next_unlock = False
            raise HardwareFault("Drawer lock actuator did not respond")
        if self.open_item is not None:
            raise ValueError("Another drawer is already accessible")
        self.open_item = item
        self.elapsed = 0.0
        return True

    def setLED(self, item, state):
        self.led_item = item if state else None

    def closeDrawer(self, item=None):
        if self.open_item is None:
            return None
        if item is not None and item != self.open_item:
            raise ValueError("Incorrect drawer selected")
        closed = self.open_item
        self.open_item = None
        self.elapsed = 0.0
        self.setLED(closed, False)
        return closed

    def advanceTime(self, seconds):
        if seconds < 0:
            raise ValueError("Time cannot go backward")
        if self.open_item is None:
            return None
        self.elapsed += seconds
        if self.elapsed >= self.open_time:
            return self.closeDrawer()
        return None

    def getDrawerStatus(self):
        return {
            "accessible_item": self.open_item,
            "led_on_item": self.led_item,
            "elapsed_seconds": self.elapsed,
            "configured_open_time": self.open_time,
        }
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/event_logger.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Records local events; optionally forwards them through the communications interface."""
from datetime import datetime, timezone, timedelta


class EventLogger:
    def __init__(self, store, communication=None):
        self.store = store
        self.communication = communication

    def recordEvent(self, event, sessionId=None):
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "session_id": sessionId,
            "event": str(event),
        }
        self.store.saveRecord("events", entry)
        if self.communication is not None:
            self.communication.sendEvent(entry)
        return entry

    def getEvents(self, days=30):
        if not isinstance(days, (int, float)) or days < 0:
            raise ValueError("days must be nonnegative")
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        result = []
        for event in self.store.getRecord("events"):
            timestamp = datetime.fromisoformat(event["timestamp"])
            if timestamp >= cutoff:
                result.append(event)
        return result
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/inventory.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Tracks recorded item counts and reports changes through CommunicationManager."""


class InventoryManager:
    def __init__(self, store, communication):
        self.store = store
        self.communication = communication

    def getQuantity(self, medication):
        quantity = self.store.getRecord("inventory", medication)
        if quantity is None:
            raise ValueError("Unknown medication/item")
        return quantity

    def getInventory(self):
        return self.store.getRecord("inventory")

    def updateQuantity(self, medication, removed):
        if isinstance(removed, bool) or not isinstance(removed, int) or removed < 0:
            raise ValueError("Removed quantity must be a nonnegative integer")
        inventory = self.getInventory()
        if medication not in inventory:
            raise ValueError("Unknown medication/item")
        before = inventory[medication]
        if removed > before:
            raise ValueError("Cannot remove more than the recorded inventory")
        after = before - removed
        inventory[medication] = after
        self.store.saveRecord("inventory", inventory)
        threshold = self.store.getRecord("low_threshold", medication)
        if threshold is not None and before >= threshold and after < threshold:
            self.communication.sendLowInventory(medication, after)
        return after

    def publishInventory(self):
        return self.communication.sendInventory(self.getInventory())
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/operational_modes.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""ADC operational state; the battery supply is tracked separately."""


class FaultAndOperationalModeManager:
    MODES = ("NORMAL", "OFFLINE", "REPAIR")

    def __init__(self, logger):
        self.logger = logger
        self.connected = True
        self.repair_required = False
        self.mode = "NORMAL"

    def getMode(self):
        return self.mode

    def setMode(self, mode):
        if mode not in self.MODES:
            raise ValueError("Unknown ADC mode")
        if self.repair_required and mode != "REPAIR":
            raise ValueError("Cannot exit Repair Mode until the fault is cleared")
        self.mode = mode
        return mode

    def setConnection(self, connected):
        self.connected = bool(connected)
        self.mode = "REPAIR" if self.repair_required else ("NORMAL" if connected else "OFFLINE")
        return self.mode

    def reportFault(self, fault, maintenance_required=True):
        self.logger.recordEvent(f"Detected fault: {fault}")
        if maintenance_required:
            self.repair_required = True
            self.mode = "REPAIR"
        return self.mode

    def maintenancePermitted(self):
        return self.mode == "REPAIR"

    def completeRepair(self):
        if not self.maintenancePermitted():
            raise ValueError("Maintenance is only permitted in Repair Mode")
        self.repair_required = False
        self.mode = "NORMAL" if self.connected else "OFFLINE"
        self.logger.recordEvent("Repair completed")
        return self.mode
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/power_monitor.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Simulated 10-hour backup power; no hardware control."""


class PowerMonitor:
    BATTERY_CAPACITY_SECONDS = 10 * 60 * 60

    def __init__(self):
        self.direct_power = True
        self.battery_remaining = self.BATTERY_CAPACITY_SECONDS

    def setDirectPower(self, available):
        self.direct_power = bool(available)

    def advanceTime(self, seconds):
        if seconds < 0:
            raise ValueError("Time cannot go backward")
        if not self.direct_power:
            self.battery_remaining = max(0, self.battery_remaining - seconds)

    def getPowerStatus(self):
        return {
            "source": "DIRECT" if self.direct_power else "BATTERY",
            "battery_remaining_seconds": self.battery_remaining,
            "operational": self.direct_power or self.battery_remaining > 0,
        }
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/user_interface.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Text-based interactive UI; the mock I/O adapter handles the terminal device."""


class UserInterface:
    MENU = """
=== ADC CLASSROOM SIMULATOR ===
 1. Log in (ID + PIN)
 2. Request medication/item
 3. Simulate number of units removed
 4. Close drawer
 5. Advance simulated time
 6. End dispensing session
 7. View inventory
 8. View local event logs
 9. Toggle monitoring-system connection
10. Inject maintenance-required drawer fault
11. Request maintenance
12. Complete repair
13. Toggle direct power
14. View current system status
15. Simulate receiving authorized ID list
 0. Exit
"""

    def __init__(self, adapter):
        self.adapter = adapter

    def getUserRequest(self):
        self.adapter.writeDisplay(self.MENU)
        return input("Select an option: ").strip()

    def prompt(self, label):
        return input(label).strip()

    def displayStatus(self, message):
        self.adapter.writeDisplay(message)
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'modules/user_io_adapter.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Simulated scanner/keypad/display, with star-masked PIN input on Windows."""
from getpass import getpass
import os


class UserIOAdapter:
    def readID(self):
        return input("Employee ID: ").strip()

    def readPIN(self):
        if os.name != "nt":
            # Cross-platform fallback hides the characters rather than echoing stars.
            return getpass("4-digit PIN (hidden): ")
        import msvcrt
        print("4-digit PIN: ", end="", flush=True)
        digits = []
        while True:
            key = msvcrt.getwch()
            if key in ("\r", "\n"):
                print()
                return "".join(digits)
            if key == "\x08":
                if digits:
                    digits.pop()
                    print("\b \b", end="", flush=True)
            elif key in ("\x00", "\xe0"):
                msvcrt.getwch()  # discard a special-key sequence
            elif key.isdigit() and len(digits) < 4:
                digits.append(key)
                print("*", end="", flush=True)

    def writeDisplay(self, message):
        print(message)
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'tests/__init__.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'

'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

$file = Join-Path $root 'tests/test_adc.py'
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($file)) | Out-Null
$text = @'
"""Run from project root with: python -m unittest discover -s tests -v"""
import tempfile
import unittest
from pathlib import Path

from main import ADCSystem
from modules.data_store import LocalDataStore


class TestADC(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "adc_state.json"
        self.adc = ADCSystem(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def login(self):
        session = self.adc.auth.authenticate("N001", "1234")
        self.assertTrue(session)
        return session

    def test_valid_and_invalid_authentication(self):
        self.assertIsNone(self.adc.auth.authenticate("UNKNOWN", "1234"))
        self.assertIsNone(self.adc.auth.authenticate("N001", "0000"))
        self.assertTrue(self.adc.logger.getEvents(30))
        self.login()

    def test_dispense_and_persist_inventory_after_closure(self):
        session = self.login()
        ok, _ = self.adc.dispensing.dispense("ITEM-A", 2, session)
        self.assertTrue(ok)
        self.adc.dispensing.recordRemoval(2)
        self.assertEqual(self.adc.inventory.getQuantity("ITEM-A"), 12)
        self.adc.dispensing.closeDrawer()
        self.assertEqual(self.adc.inventory.getQuantity("ITEM-A"), 10)
        self.adc.end_session()
        self.assertEqual(LocalDataStore(self.path).getRecord("inventory", "ITEM-A"), 10)

    def test_reject_excess_quantity_and_double_drawer(self):
        session = self.login()
        self.assertFalse(self.adc.dispensing.dispense("ITEM-A", 3, session)[0])
        self.assertTrue(self.adc.dispensing.dispense("ITEM-A", 1, session)[0])
        self.assertFalse(self.adc.dispensing.dispense("ITEM-B", 1, session)[0])
        self.assertEqual(self.adc.drawer.open_item, "ITEM-A")

    def test_timer_closes_drawer_and_does_not_change_inventory_if_none_removed(self):
        session = self.login()
        self.assertTrue(self.adc.dispensing.dispense("ITEM-A", 1, session)[0])
        self.adc.advance_time(14)
        self.assertEqual(self.adc.drawer.open_item, "ITEM-A")
        self.adc.advance_time(1)
        self.assertIsNone(self.adc.drawer.open_item)
        self.assertEqual(self.adc.inventory.getQuantity("ITEM-A"), 12)

    def test_monitoring_offline_and_recovery(self):
        self.adc.set_connection(False)
        self.assertEqual(self.adc.modes.getMode(), "OFFLINE")
        self.adc.logger.recordEvent("An offline event")
        self.assertGreater(len(self.adc.communication.pending), 0)
        self.assertEqual(self.adc.auth.authenticate("N001", "1234") is not None, True)
        self.adc.set_connection(True)
        self.assertEqual(self.adc.modes.getMode(), "NORMAL")
        self.assertEqual(len(self.adc.communication.pending), 0)
        self.assertTrue(self.adc.communication.received_by_hms)

    def test_fault_and_repair_guard(self):
        self.assertFalse(self.adc.modes.maintenancePermitted())
        self.adc.modes.reportFault("Simulated fault")
        self.assertEqual(self.adc.modes.getMode(), "REPAIR")
        self.assertTrue(self.adc.modes.maintenancePermitted())
        self.adc.modes.completeRepair()
        self.assertEqual(self.adc.modes.getMode(), "NORMAL")

    def test_backup_power_duration(self):
        self.adc.set_power(False)
        self.assertTrue(self.adc.power.getPowerStatus()["operational"])
        self.adc.advance_time(9 * 3600)
        self.assertEqual(self.adc.power.getPowerStatus()["battery_remaining_seconds"], 3600)
        self.assertTrue(self.adc.power.getPowerStatus()["operational"])

    def test_unauthorized_id_list_update_requires_connection(self):
        self.adc.set_connection(False)
        with self.assertRaises(ConnectionError):
            self.adc.communication.receiveAuthorizedIDs(["N001"])
        self.adc.set_connection(True)
        self.adc.communication.receiveAuthorizedIDs(["N001"])
        self.assertIsNone(self.adc.auth.authenticate("N002", "4321"))


if __name__ == "__main__":
    unittest.main()
'@
[System.IO.File]::WriteAllText($file, $text + [Environment]::NewLine, $utf8)

Write-Host "ADC files created. Now run: py -m unittest discover -s tests -v"
Write-Host "Then run: py main.py --demo (or py main.py for the interactive menu)"
