"""Time validation, inventory and connectivity policy."""

import time
from copy import deepcopy
from .common import parse, utc, SKEW_TOLERANCE, FRESHNESS_LIMIT, CONNECTION_TIMEOUT
from .inventory import normalize_items


class CabinetMonitor:
    def __init__(self, clock=None):
        self._clock = clock or time.monotonic
        self._cabinets = {
            f"ADC-{i:02}": {
                "nickname": "",
                "inventory": {},
                "mode": "Unknown",
                "last_contact": None,
                "sample_at": None,
                "age_at_receipt": 0,
                "warning": "",
                "revision": -1,
                "epoch": None,
                "connectivity": "Unknown",
            }
            for i in range(1, 11)
        }

    def now(self):
        return self._clock()

    def validate(self, message):
        if not isinstance(message, dict):
            raise ValueError("Observation must be an object")
        sent = parse(message["sentAt"])
        observed = parse(message["observedAt"])
        delta = (utc() - sent).total_seconds()
        if not -SKEW_TOLERANCE <= delta <= SKEW_TOLERANCE:
            raise ValueError(
                f"Timestamp outside +/-{SKEW_TOLERANCE}-second tolerance ({delta:.1f}s)"
            )
        if (observed - sent).total_seconds() > SKEW_TOLERANCE:
            raise ValueError("Observation timestamp is too far in the future")
        return max(0, (utc() - observed).total_seconds())

    def ingest(self, cabinet, message):
        c = self._cabinets[cabinet]
        age = self.validate(message)
        epoch = message["epoch"]
        revision = message["revision"]
        if not isinstance(epoch, str) or not epoch or type(revision) is not int or revision < 0:
            raise ValueError("Epoch and revision are invalid")
        if not isinstance(message.get("mode"), str) or not isinstance(message.get("inventory"), dict):
            raise ValueError("Mode and inventory have invalid types")
        if c["epoch"] == epoch and revision <= c["revision"]:
            return False
        inventory = normalize_items(message["inventory"])
        c.update(
            last_contact=self.now(),
            sample_at=self.now(),
            age_at_receipt=age,
            warning="",
            revision=revision,
            epoch=epoch,
            inventory=inventory,
            mode=message["mode"],
            nickname=message.get("nickname", ""),
            telemetry=deepcopy(message.get("telemetry", {})),
        )
        return True

    def _status(self, c):
        contact = c["last_contact"]
        sample = c["sample_at"]
        connection = (
            "Unknown"
            if contact is None
            else ("Online" if self.now() - contact < CONNECTION_TIMEOUT else "Connection fault")
        )
        age = None if sample is None else c["age_at_receipt"] + self.now() - sample
        return (
            connection,
            ("Unavailable" if age is None else ("Stale" if age > FRESHNESS_LIMIT else "Fresh")),
            age,
        )

    def snapshot(self):
        result = {}
        for key, c in self._cabinets.items():
            connection, freshness, age = self._status(c)
            result[key] = {
                "id": key,
                "nickname": c["nickname"],
                "inventory": deepcopy(c["inventory"]),
                "mode": c["mode"],
                "warning": c["warning"],
                "connection": connection,
                "freshness": freshness,
                "age": age,
                "telemetry": deepcopy(c.get("telemetry",{})),
            }
        return result

    def restore(self, saved):
        for key, c in saved.items():
            if key in self._cabinets:
                self._cabinets[key].update(
                    inventory=normalize_items(c["inventory"]),
                    nickname=c.get("nickname", ""),
                    mode=c["mode"],
                    sample_at=self.now(),
                    age_at_receipt=6,
                    warning="Last session data; waiting for fresh observation",
                )

    def checkpoint(self):
        return deepcopy(
            {
                key: {"inventory": c["inventory"], "mode": c["mode"], "nickname": c["nickname"]}
                for key, c in self._cabinets.items()
                if c["inventory"]
            }
        )

    def set_warning(self, key, message):
        self._cabinets[key]["warning"] = message

    def connection_changes(self):
        changes = []
        for key, c in self._cabinets.items():
            connection = self._status(c)[0]
            if connection != c["connectivity"]:
                changes.append((key, c["connectivity"], connection))
                c["connectivity"] = connection
        return changes

    def status(self, key):
        return self._status(self._cabinets[key])
