"""Records local events; optionally forwards them through the communications interface."""
from datetime import datetime, timezone, timedelta


class EventLogger:
    """Owns event construction, UTC timestamps, and date filtering.

    Callers provide event text and an optional session ID. Storage and forwarding
    use the datastore and communication interfaces.
    """

    def __init__(self, store, communication=None):
        self._store = store
        self._communication = communication

    # A shared event format keeps session activity comparable across modules.
    # Changing public event fields also affects GUI formatting and persisted-record
    # readers; changing timestamp handling must preserve date filtering.
    def recordEvent(self, event, sessionId=None):
        """Persist/forward a UTC timestamped event; return its detached event dictionary."""
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "session_id": sessionId,
            "event": str(event),
        }
        self._store.saveRecord("events", entry)
        if self._communication is not None:
            self._communication.sendEvent(entry)
        return entry

    def getEvents(self, days=30):
        """Return copied events within the last days days, in storage order.

        Negative/non-numeric days raise ValueError; default window is 30 days."""
        if not isinstance(days, (int, float)) or days < 0:
            raise ValueError("days must be nonnegative")
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        result = []
        for event in self._store.getRecord("events"):
            timestamp = datetime.fromisoformat(event["timestamp"])
            if timestamp >= cutoff:
                result.append(event)
        return result
