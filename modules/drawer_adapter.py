"""Mock hardware adapter: controls one simulated drawer and its LED."""
import math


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
        self.setLED(closed, False)
        self.open_item = None
        self.elapsed = 0.0
        return closed

    def advanceTime(self, seconds):
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and nonnegative")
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
