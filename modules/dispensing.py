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
        if self.pending is not None or self.drawer.getDrawerStatus()["accessible_item"] is not None:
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
            # Keep the request if a later actuator fails after access was granted.
            self.pending = {"item": medication, "requested": dose, "removed": 0, "session_id": sessionId}
            self.drawer.setLED(medication, True)
        except HardwareFault as exc:
            self.modes.reportFault(str(exc))
            return False, str(exc)
        self.logger.recordEvent(f"Opened drawer for {medication} (request {dose})", sessionId)
        return True, "Approved drawer unlocked and illuminated"

    def recordRemoval(self, count):
        """Set the total removed for this opening (not an incremental count)."""
        if self.pending is None:
            raise ValueError("No drawer is open")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError("Removed quantity must be a nonnegative integer")
        if count > self.pending["requested"]:
            raise ValueError("Removed quantity cannot exceed the approved request")
        self.pending["removed"] = count
        self.logger.recordEvent(
            f"Recorded removal total for {self.pending['item']}: {count}", self.pending["session_id"]
        )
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
        try:
            closed = self.drawer.closeDrawer()
        except HardwareFault as exc:
            self.modes.reportFault(str(exc))
            raise RuntimeError(f"Drawer closure failed: {exc}") from exc
        if closed is None:
            raise ValueError("No drawer is open")
        return self._finish_close(closed)

    def advanceTime(self, seconds):
        try:
            closed = self.drawer.advanceTime(seconds)
        except HardwareFault as exc:
            self.modes.reportFault(str(exc))
            raise RuntimeError(f"Timed drawer closure failed: {exc}") from exc
        if closed is not None:
            return self._finish_close(closed)
        return None
