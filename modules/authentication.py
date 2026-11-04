"""Classroom-only authentication: test credentials, no production security claims."""
import secrets


class AuthenticationAndAccessControl:
    """Owns credential validation and active-session state.

    Consumers receive an opaque session ID or a detached session snapshot.
    Credential-provider changes can preserve these operations.
    """

    def __init__(self, store, logger):
        self._store = store
        self._logger = logger
        self._active_session = None

    def getSession(self):
        """Return a detached {id, employee_id} snapshot, or None when logged out."""
        # session representation belongs here; editing a snapshot cannot log in a user.
        return dict(self._active_session) if self._active_session is not None else None

    # Credential-provider changes stay behind authenticate(); consumers only need
    # its session ID and isAuthenticated(). A rejected login must not create a session.
    def authenticate(self, employee_id, pin):
        """Validate ID/PIN; return a new session ID or None on rejection.

        Persist/log success; invalid IDs are logged. A valid login while already
        authenticated raises ValueError. Invalid PINs retain the existing behavior."""
        employee_id = str(employee_id).strip()
        pin = str(pin)
        authorized = employee_id in self._store.getRecord("authorized_ids")
        if not authorized:
            self._logger.recordEvent(f"Unsuccessful employee ID authentication: {employee_id}")
            return None
        # Real ADCs require a hardened credential provider. These are dummy demo PINs.
        valid_pin = len(pin) == 4 and pin.isdigit() and (
            self._store.getRecord("demo_pins", employee_id) == pin
        )
        if not valid_pin:
            return None
        if self._active_session:
            raise ValueError("End the existing session before logging in again")
        session_id = secrets.token_hex(6)
        self._active_session = {"id": session_id, "employee_id": employee_id}
        self._store.saveRecord("sessions", {"id": session_id, "employee_id": employee_id})
        self._logger.recordEvent("Authentication succeeded", session_id)
        return session_id

    def isAuthenticated(self, sessionId):
        """Return True only if sessionId matches the current active session."""
        return self._active_session is not None and self._active_session["id"] == sessionId

    def endSession(self):
        """Log and clear the active session; return its ID, or raise ValueError if absent."""
        if not self._active_session:
            raise ValueError("No authenticated session is active")
        old = self._active_session
        self._logger.recordEvent("Session ended", old["id"])
        self._active_session = None
        return old["id"]
