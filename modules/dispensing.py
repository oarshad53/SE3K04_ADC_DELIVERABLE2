"""Dose validation, exclusive drawer access, and completion on drawer closure."""
from modules.drawer_adapter import HardwareFault
from uuid import uuid4


# This module approves or rejects medication requests, opens the drawer,
# and tells inventory how much was removed after the drawer closes.
class DispensingController:
    """Owns approval rules and the pending dispensing transaction.

    Opening grants access; successful closure commits the removal through
    InventoryManager. The controller does not own inventory storage.
    """

    def __init__(self, auth, inventory, drawer, logger, modes, power, store=None):
        self._auth = auth
        self._inventory = inventory
        self._drawer = drawer
        self._logger = logger
        self._modes = modes
        self._power = power
        self._store = store
        # The unfinished request is kept in _pending. Other modules use
        # hasPendingRequest() and recordRemoval() instead of editing this record.
        self._pending = store.getRecord("pending_dispense") if store else None
        if self._pending:
            self._drawer.unlockDrawer(self._pending["item"])
            self._drawer.setLED(self._pending["item"], True)
            self._modes.reportFault("Interrupted dispense restored; confirm removal and close drawer before repair")

    def hasPendingRequest(self):
        """Return whether drawer closure still needs to complete a request."""
        return self._pending is not None

    # Start here to change the approval rules. This checks login, repair mode,
    # power, drawer access, requested quantity, and available stock.
    def validateRequest(self, medication, dose, sessionId):
        """Return (allowed: bool, reason: str) without changing state.

        Check authentication, repair/power, exclusive access, item, dose and stock."""
        if not self._auth.isAuthenticated(sessionId):
            return False, "User is not authenticated"
        if self._modes.getMode() == "REPAIR":
            return False, "ADC is in Repair Mode"
        if not self._power.getPowerStatus()["operational"]:
            return False, "No power is available"
        if self._pending is not None or self._drawer.getDrawerStatus()["accessible_item"] is not None:
            return False, "Another drawer is already accessible"
        # The allowed quantity comes from inventory.getItemPolicy().
        # To change its starting value, see max_dose in data_store.py.
        maximum = self._inventory.getItemPolicy(medication).get("maximum")
        if maximum is None:
            return False, "Unknown medication/item"
        if isinstance(dose, bool) or not isinstance(dose, int) or dose <= 0:
            return False, "Requested quantity must be a positive integer"
        if dose > maximum:
            return False, "Requested quantity exceeds the allowed maximum"
        if dose > self._inventory.getQuantity(medication):
            return False, "Insufficient recorded inventory"
        return True, "Accepted"

    # gui.py GUIActions.dispense() and main.py run_interactive() call this.
    # They receive a success flag and a message explaining approval or rejection.
    def dispense(self, medication, dose, sessionId):
        """Return (accepted, detail); approved requests unlock and illuminate a drawer.

        Log rejection/success. HardwareFault enters REPAIR and returns False.
        Preserve a pending request if an actuator fails after unlocking."""
        allowed, reason = self.validateRequest(medication, dose, sessionId)
        if not allowed:
            self._logger.recordEvent(f"Dispensing request rejected: {reason}", sessionId)
            return False, reason
        candidate = {"item": medication, "requested": dose, "removed": 0, "session_id": sessionId,
                     "operator": (self._auth.getSession() or {}).get("employee_id"),
                     "transaction_id": str(uuid4())}
        if self._store:
            self._store.saveRecord("pending_dispense", candidate)
        try:
            self._drawer.unlockDrawer(medication)
            self._pending = candidate
            self._drawer.setLED(medication, True)
        except HardwareFault as exc:
            if self._pending is None and self._store:
                self._store.saveRecord("pending_dispense", None)
            self._modes.reportFault(str(exc))
            return False, str(exc)
        self._logger.recordEvent(f"Opened drawer for {medication} (request {dose})", sessionId)
        return True, "Approved drawer unlocked and illuminated"

    # This records the TOTAL removed during one drawer opening.
    # Calling it again replaces that total; stock has not changed yet.
    def recordRemoval(self, count):
        """Set and return total removed for this opening, not an incremental count.

        Log the change; inventory updates on closure. Raise ValueError if no
        request is pending or count is not an integer within 0..approved quantity.
        """
        if self._pending is None:
            raise ValueError("No drawer is open")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError("Removed quantity must be a nonnegative integer")
        if count > self._pending["requested"]:
            raise ValueError("Removed quantity cannot exceed the approved request")
        candidate = dict(self._pending, removed=count)
        if self._store:
            self._store.saveRecord("pending_dispense", candidate)
        self._pending = candidate
        self._logger.recordEvent(
            f"Recorded removal total for {self._pending['item']}: {count}", self._pending["session_id"]
        )
        return count

    # Manual closure and timed closure both finish here. This is where
    # updateQuantity() subtracts the recorded removal from inventory.
    def _finish_close(self, item):
        """Commit matching removal, log closure, clear pending state; return stock.

        Raise RuntimeError if item does not match a pending request."""
        if self._pending is None or self._pending["item"] != item:
            raise RuntimeError("Closed drawer has no matching request")
        pending = self._pending
        if self._store:
            remaining = self._inventory.getQuantity(item) - pending["removed"]
            event = self._logger.createEvent(
                f"Closed drawer {item}; removed {pending['removed']}; remaining {remaining}", pending["session_id"],
                type="dispensing", item=item, quantity=pending["removed"], stock_after=remaining,
                operator=pending.get("operator"), transaction_id=pending["transaction_id"])
            try:
                result = self._inventory.completeDispense(item, pending["removed"], pending["transaction_id"], event)
            except Exception:
                if self._store.getRecord("pending_dispense") is None:
                    self._pending = None
                raise
            # Stock+audit already committed; a later transport error must never subtract twice.
            self._pending = None
            self._logger.forwardEvent(event)
        else:
            result = self._inventory.updateQuantity(item, pending["removed"])
            self._logger.recordEvent(
                f"Closed drawer {item}; removed {pending['removed']}; remaining {result}", pending["session_id"],
                type="dispensing", item=item, quantity=pending["removed"], stock_after=result,
                operator=pending.get("operator"))
        self._pending = None
        return result

    def closeDrawer(self):
        """Close the drawer and commit removal; return remaining item quantity.

        No open drawer raises ValueError; hardware failure enters REPAIR and
        raises RuntimeError. Inventory remains unchanged until successful closure."""
        try:
            closed = self._drawer.closeDrawer()
        except HardwareFault as exc:
            self._modes.reportFault(str(exc))
            raise RuntimeError(f"Drawer closure failed: {exc}") from exc
        if closed is None:
            if self._pending is not None:
                return self._finish_close(self._pending["item"])
            raise ValueError("No drawer is open")
        return self._finish_close(closed)

    def advanceTime(self, seconds):
        """Advance drawer time; return remaining quantity on closure, otherwise None.

        Invalid time raises ValueError; hardware closure failure raises RuntimeError."""
        try:
            closed = self._drawer.advanceTime(seconds)
        except HardwareFault as exc:
            self._modes.reportFault(str(exc))
            raise RuntimeError(f"Timed drawer closure failed: {exc}") from exc
        if closed is not None:
            return self._finish_close(closed)
        return None
