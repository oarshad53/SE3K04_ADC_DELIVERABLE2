"""Simulated 10-hour backup power; no hardware control."""
import math


# This module tracks direct power and simulated battery time.
# It tells other modules whether the cabinet still has power.
class PowerMonitor:
    """Owns power-source state and simulated battery accounting.

    Consumers query availability without depending on the capacity calculation
    or the internal representation of remaining energy.
    """

    # Change this value to change the starting battery duration.
    # The current value represents ten hours.
    BATTERY_CAPACITY_SECONDS = 10 * 60 * 60

    def __init__(self):
        # The power source and remaining battery time are kept here.
        # Other modules call setDirectPower(), advanceTime(), and getPowerStatus().
        self._direct_power = True
        self._battery_remaining = self.BATTERY_CAPACITY_SECONDS

    def setDirectPower(self, available):
        """Set direct-power availability; return None; battery is not recharged."""
        self._direct_power = bool(available)

    # Battery time decreases only while using backup power.
    # Restoring direct power stops the decrease but does not recharge the battery.
    def advanceTime(self, seconds):
        """Consume battery for finite nonnegative seconds only on backup power.

        Clamp remaining capacity at zero; return None; invalid time raises ValueError."""
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and nonnegative")
        if not self._direct_power:
            self._battery_remaining = max(0, self._battery_remaining - seconds)

    # dispensing.py validateRequest() reads operational from this result
    # to reject requests when there is no power. The returned dictionary is a copy.
    def getPowerStatus(self):
        """Return detached source, battery_remaining_seconds and operational values."""
        return {
            "source": "DIRECT" if self._direct_power else "BATTERY",
            "battery_remaining_seconds": self._battery_remaining,
            "operational": self._direct_power or self._battery_remaining > 0,
        }
