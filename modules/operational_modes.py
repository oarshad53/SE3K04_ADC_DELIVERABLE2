"""ADC operational state; the battery supply is tracked separately."""


# This module decides whether the ADC is in NORMAL, OFFLINE, or REPAIR mode.
class FaultAndOperationalModeManager:
    """Owns operational transitions and repair precedence over connectivity.

    Fault recovery and connection recovery are separate transitions; neither
    the transport nor the UI decides when a repair-required fault is cleared.
    """

    MODES = ("NORMAL", "OFFLINE", "REPAIR")

    def __init__(self, logger, store=None):
        self._logger = logger
        self._store = store
        self._faults = store.getRecord("fault_state") if store else {}
        self._connected = True
        # The repair flag and current mode are kept here. Other modules use
        # getMode(), reportFault(), and completeRepair() instead of changing these fields.
        self._repair_required = any(f["maintenance_required"] for f in self._faults.values())
        self._mode = "REPAIR" if self._repair_required else "NORMAL"

    def getMode(self):
        """Return NORMAL, OFFLINE, or REPAIR."""
        return self._mode

    def setMode(self, mode):
        """Set an explicit valid mode and return it.

        Raise ValueError for an unknown mode or leaving an uncleared repair fault.
        Normal connection transitions should use ADCSystem.set_connection."""
        if mode not in self.MODES:
            raise ValueError("Unknown ADC mode")
        if self._repair_required and mode != "REPAIR":
            raise ValueError("Cannot exit Repair Mode until the fault is cleared")
        self._mode = mode
        return mode

    # main.py set_connection() calls this when the hospital connection changes.
    def setConnection(self, connected):
        """Update connectivity; return REPAIR if faulted, otherwise NORMAL/OFFLINE."""
        self._connected = bool(connected)
        # A restored connection cannot clear a repair fault. To change which
        # mode wins when problems overlap, start with this decision.
        self._mode = "REPAIR" if self._repair_required else ("NORMAL" if connected else "OFFLINE")
        return self._mode

    # A fault needing maintenance puts the cabinet in REPAIR mode.
    # dispensing.py dispense() calls this if the drawer fails to unlock.
    def reportFault(self, fault, maintenance_required=True, category="Major mechanical"):
        """Log fault; enter REPAIR if maintenance_required; return resulting mode."""
        categories = {"Minor system", "Minor mechanical", "Major system", "Major mechanical", "Operational", "Critical"}
        if category not in categories:
            raise ValueError("Unsupported alarm category")
        self._faults[category] = {"description": str(fault), "maintenance_required": bool(maintenance_required)}
        if maintenance_required:
            self._repair_required = True
            self._mode = "REPAIR"
        if self._store:
            self._store.saveRecord("fault_state", self._faults)
        self._logger.recordEvent(f"Detected fault: {fault}", category=category, type="alarm")
        return self._mode

    def getFaults(self):
        """Return category flags for current diagnostic conditions, not alarm clearance."""
        return {category: True for category in self._faults}

    def clearMinorFault(self, category):
        if not category.startswith("Minor") or category not in self._faults:
            raise ValueError("Select an active minor fault")
        candidate = dict(self._faults)
        del candidate[category]
        if self._store:
            self._store.saveRecord("fault_state", candidate)
        self._faults = candidate
        self._logger.recordEvent("Minor diagnostic condition restored", category_cleared=category)

    def maintenancePermitted(self):
        """Return True only in REPAIR mode."""
        return self._mode == "REPAIR"

    # gui.py GUIActions.complete_repair() calls this to clear the repair flag.
    # The cabinet returns to OFFLINE if the hospital connection is still down.
    def completeRepair(self):
        """Clear repair state, log completion, return NORMAL/OFFLINE by connectivity.

        Raise ValueError unless maintenance is currently permitted."""
        if not self.maintenancePermitted():
            raise ValueError("Maintenance is only permitted in Repair Mode")
        if self._store:
            self._store.saveRecord("fault_state", {})
        self._faults = {}
        self._repair_required = False
        self._mode = "NORMAL" if self._connected else "OFFLINE"
        self._logger.recordEvent("Repair completed")
        return self._mode
