"""Mock hardware adapter: controls one simulated drawer and its LED."""
import math


class HardwareFault(Exception):
    pass


# This module simulates a drawer lock, its light, and its closing timer.
# It does not operate real hardware.
class MedicationDrawerAdapter:
    """Isolates simulated actuators, LED state, and elapsed-time accounting.

    Time advances explicitly. Hardware implementations can preserve the drawer
    operations without exposing their actuator or timer representation.
    """

    def __init__(self, open_time=15):
        if not (0 < open_time <= 15):
            raise ValueError("Configured drawer open time must be 1–15 seconds")
        self._open_time = open_time
        # The open drawer, light, and elapsed time are kept here.
        # getDrawerStatus() returns their values in a new dictionary.
        self._open_item = None
        self._led_item = None
        self._elapsed = 0.0
        self._fail_next_unlock = False

    def injectUnlockFault(self):
        """Arm one simulated HardwareFault on the next unlock attempt; return None."""
        self._fail_next_unlock = True

    # dispensing.py dispense() calls unlockDrawer() and setLED() after approval.
    # The controller asks for those actions without managing the drawer fields.
    def unlockDrawer(self, item):
        """Unlock item and reset timer; return True.

        Raise HardwareFault for an armed fault or ValueError if another drawer is open."""
        if self._fail_next_unlock:
            self._fail_next_unlock = False
            raise HardwareFault("Drawer lock actuator did not respond")
        if self._open_item is not None:
            raise ValueError("Another drawer is already accessible")
        self._open_item = item
        self._elapsed = 0.0
        return True

    def setLED(self, item, state):
        """Set the illuminated item when state is true, otherwise clear it; return None."""
        self._led_item = item if state else None

    def closeDrawer(self, item=None):
        """Secure the open drawer and clear LED/timer; return item, or None if closed.

        A supplied item that differs from the open drawer raises ValueError."""
        if self._open_item is None:
            return None
        if item is not None and item != self._open_item:
            raise ValueError("Incorrect drawer selected")
        closed = self._open_item
        self.setLED(closed, False)
        self._open_item = None
        self._elapsed = 0.0
        return closed

    # To change the open duration, start with open_time in main.py ADCSystem.__init__().
    # This class checks the allowed range in __init__() and closes the drawer below.
    def advanceTime(self, seconds):
        """Advance finite nonnegative seconds; close at the limit and return item or None.

        Invalid time raises ValueError. This is simulated time, not a background timer."""
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and nonnegative")
        if self._open_item is None:
            return None
        self._elapsed += seconds
        # Time moves only when advanceTime() is called. Reaching the configured
        # duration closes the drawer; there is no background countdown.
        if self._elapsed >= self._open_time:
            return self.closeDrawer()
        return None

    def getDrawerStatus(self):
        """Return a detached view: accessible_item, led_on_item, elapsed_seconds,
        configured_open_time. Item values are None when closed/unlit."""
        return {
            "accessible_item": self._open_item,
            "led_on_item": self._led_item,
            "elapsed_seconds": self._elapsed,
            "configured_open_time": self._open_time,
        }
