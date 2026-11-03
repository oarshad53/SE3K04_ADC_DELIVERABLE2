"""Simulated 10-hour backup power; no hardware control."""
import math


class PowerMonitor:
    BATTERY_CAPACITY_SECONDS = 10 * 60 * 60

    def __init__(self):
        self.direct_power = True
        self.battery_remaining = self.BATTERY_CAPACITY_SECONDS

    def setDirectPower(self, available):
        self.direct_power = bool(available)

    def advanceTime(self, seconds):
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and nonnegative")
        if not self.direct_power:
            self.battery_remaining = max(0, self.battery_remaining - seconds)

    def getPowerStatus(self):
        return {
            "source": "DIRECT" if self.direct_power else "BATTERY",
            "battery_remaining_seconds": self.battery_remaining,
            "operational": self.direct_power or self.battery_remaining > 0,
        }
