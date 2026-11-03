"""Records local events; optionally forwards them through the communications interface."""
from datetime import datetime, timezone, timedelta


class EventLogger:
    def __init__(self, store, communication=None):
        self.store = store
        self.communication = communication

    def recordEvent(self, event, sessionId=None):
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "session_id": sessionId,
            "event": str(event),
        }
        self.store.saveRecord("events", entry)
        if self.communication is not None:
            self.communication.sendEvent(entry)
        return entry

    def getEvents(self, days=30):
        if not isinstance(days, (int, float)) or days < 0:
            raise ValueError("days must be nonnegative")
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        result = []
        for event in self.store.getRecord("events"):
            timestamp = datetime.fromisoformat(event["timestamp"])
            if timestamp >= cutoff:
                result.append(event)
        return result
