"""Classroom-only authentication: test credentials, no production security claims."""
import secrets


# This module checks employee IDs and PINs and remembers who is logged in.
class AuthenticationAndAccessControl:
    """Owns credential validation and active-session state.

    Consumers receive an opaque session ID or a detached session snapshot.
    Credential-provider changes can preserve these operations.
    """

    def __init__(self, store, logger):
        self._store = store
        self._logger = logger
        # The current session is kept in _active_session. Other modules use
        # getSession(), isAuthenticated(), and endSession() instead of editing it.
        self._active_session = None

    # This returns a copy of the session. Changing that copy does not
    # change who is actually logged in.
    def getSession(self):
        """Return a detached {id, employee_id} snapshot, or None when logged out."""
        return dict(self._active_session) if self._active_session is not None else None

    # gui.py GUIActions.login() calls authenticate() with an ID and PIN.
    # It gets a session ID on success or None when the login is rejected.
    def authenticate(self, employee_id, pin):
        """Validate ID/PIN; return a new session ID or None on rejection.

        Persist/log success; invalid IDs are logged. A valid login while already
        authenticated raises ValueError. Invalid PINs return None without logging
        or clearing an active session."""
        employee_id = str(employee_id).strip()
        pin = str(pin)
        authorized = employee_id in self._store.getRecord("authorized_ids")
        if not authorized:
            self._logger.recordEvent(f"Unsuccessful employee ID authentication: {employee_id}")
            return None
        # To change the four-digit PIN rule, start with this check.
        # The sample PIN values are stored in data_store.py under demo_pins.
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

    # dispensing.py validateRequest() calls isAuthenticated() before
    # approving a request. It checks the session ID without seeing the PIN.
    def isAuthenticated(self, sessionId):
        """Return True only if sessionId matches the current active session."""
        return (self._active_session is not None and self._active_session["id"] == sessionId
                and self._active_session["employee_id"] in self._store.getRecord("authorized_ids"))

    def endSession(self):
        """Log and clear the active session; return its ID, or raise ValueError if absent."""
        if not self._active_session:
            raise ValueError("No authenticated session is active")
        old = self._active_session
        self._logger.recordEvent("Session ended", old["id"])
        self._active_session = None
        return old["id"]
