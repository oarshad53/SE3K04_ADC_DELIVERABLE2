"""Records local events; optionally forwards them through the communications interface."""
from datetime import datetime, timezone, timedelta
from uuid import uuid4


# This module records what happened, when it happened, and the session involved.
# It saves events locally and can send them to the hospital system.
class EventLogger:
    """Owns event construction, UTC timestamps, and date filtering.

    Callers provide event text and an optional session ID. Storage and forwarding
    use the datastore and communication interfaces.
    """

    def __init__(self, store, communication=None):
        self._store = store
        self._communication = communication

    # authentication.py authenticate() calls recordEvent() after a successful login.
    # Callers provide the event text and session ID; this method adds the time.
    def recordEvent(self, event, sessionId=None, **fields):
        """Persist/forward a UTC timestamped event; return its detached event dictionary."""
        # The event fields and timestamp format are chosen here.
        # Start here if each recorded event needs another piece of information.
        entry = self.createEvent(event, sessionId, **fields)
        self._store.saveRecord("events", entry)
        self.forwardEvent(entry)
        return entry

    def createEvent(self, event, sessionId=None, **fields):
        """Construct an event without writing, for an atomic dispensing commit."""
        return {
            **fields,
            "id": str(uuid4()),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "session_id": sessionId,
            "event": str(event),
        }

    def forwardEvent(self, entry):
        """Forward a previously committed event; durable transport recovers enqueue gaps."""
        if self._communication is not None:
            self._communication.sendEvent(entry)

    # gui.py GUIActions.snapshot() calls getEvents(30) to read recent events.
    # Change the days argument to show a different time window; it does not delete logs.
    def getEvents(self, days=30):
        """Return copied events within the last days days, in storage order.

        Negative/non-numeric days raise ValueError; default window is 30 days."""
        if not isinstance(days, (int, float)) or days < 0:
            raise ValueError("days must be nonnegative")
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        result = []
        # The data store supplies copies, so changing a returned event
        # does not alter the saved log.
        for event in self._store.getRecord("events"):
            timestamp = datetime.fromisoformat(event["timestamp"])
            if timestamp >= cutoff:
                result.append(event)
        return result
