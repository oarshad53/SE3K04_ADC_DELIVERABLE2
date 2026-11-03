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
