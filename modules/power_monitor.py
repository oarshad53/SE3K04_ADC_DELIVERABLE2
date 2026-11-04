"""Simulated 10-hour backup power; no hardware control."""
import math


class PowerMonitor:
    """Owns power-source state and simulated battery accounting.

    Consumers query availability without depending on the capacity calculation
    or the internal representation of remaining energy.
    """

    BATTERY_CAPACITY_SECONDS = 10 * 60 * 60

    def __init__(self):
        self._direct_power = True
        self._battery_remaining = self.BATTERY_CAPACITY_SECONDS

    def setDirectPower(self, available):
        """Set direct-power availability; return None; battery is not recharged."""
        self._direct_power = bool(available)

    # Capacity changes are local to BATTERY_CAPACITY_SECONDS; callers depend on
    # the operational flag rather than the battery calculation. At exhaustion,
    # dispensing is blocked. Restoring direct power does not recharge this model.
    def advanceTime(self, seconds):
        """Consume battery for finite nonnegative seconds only on backup power.

        Clamp remaining capacity at zero; return None; invalid time raises ValueError."""
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and nonnegative")
        if not self._direct_power:
            self._battery_remaining = max(0, self._battery_remaining - seconds)

    def getPowerStatus(self):
        """Return detached source, battery_remaining_seconds and operational values."""
        return {
            "source": "DIRECT" if self._direct_power else "BATTERY",
            "battery_remaining_seconds": self._battery_remaining,
            "operational": self._direct_power or self._battery_remaining > 0,
        }
