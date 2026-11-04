"""ADC operational state; the battery supply is tracked separately."""


class FaultAndOperationalModeManager:
    """Owns operational transitions and repair precedence over connectivity.

    Fault recovery and connection recovery are separate transitions; neither
    the transport nor the UI decides when a repair-required fault is cleared.
    """

    MODES = ("NORMAL", "OFFLINE", "REPAIR")

    def __init__(self, logger):
        self._logger = logger
        self._connected = True
        self._repair_required = False
        self._mode = "NORMAL"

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

    def setConnection(self, connected):
        """Update connectivity; return REPAIR if faulted, otherwise NORMAL/OFFLINE."""
        self._connected = bool(connected)
        self._mode = "REPAIR" if self._repair_required else ("NORMAL" if connected else "OFFLINE")
        return self._mode

    # A repair-required fault takes precedence over connectivity. Reconnecting
    # cannot clear it; completing repair returns to OFFLINE if the link is still down.
    # Adding a mode also affects callers that interpret mode names, including the GUI.
    def reportFault(self, fault, maintenance_required=True):
        """Log fault; enter REPAIR if maintenance_required; return resulting mode."""
        self._logger.recordEvent(f"Detected fault: {fault}")
        if maintenance_required:
            self._repair_required = True
            self._mode = "REPAIR"
        return self._mode

    def maintenancePermitted(self):
        """Return True only in REPAIR mode."""
        return self._mode == "REPAIR"

    def completeRepair(self):
        """Clear repair state, log completion, return NORMAL/OFFLINE by connectivity.

        Raise ValueError unless maintenance is currently permitted."""
        if not self.maintenancePermitted():
            raise ValueError("Maintenance is only permitted in Repair Mode")
        self._repair_required = False
        self._mode = "NORMAL" if self._connected else "OFFLINE"
        self._logger.recordEvent("Repair completed")
        return self._mode
