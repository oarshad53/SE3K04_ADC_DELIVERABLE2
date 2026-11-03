"""Classroom-only authentication: test credentials, no production security claims."""
import secrets


class AuthenticationAndAccessControl:
    def __init__(self, store, logger):
        self.store = store
        self.logger = logger
        self.active_session = None

    def authenticate(self, employee_id, pin):
        employee_id = str(employee_id).strip()
        pin = str(pin)
        authorized = employee_id in self.store.getRecord("authorized_ids")
        if not authorized:
            self.logger.recordEvent(f"Unsuccessful employee ID authentication: {employee_id}")
            return None
        # Real ADCs require a hardened credential provider. These are dummy demo PINs.
        valid_pin = len(pin) == 4 and pin.isdigit() and (
            self.store.getRecord("demo_pins", employee_id) == pin
        )
        if not valid_pin:
            return None
        if self.active_session:
            raise ValueError("End the existing session before logging in again")
        session_id = secrets.token_hex(6)
        self.active_session = {"id": session_id, "employee_id": employee_id}
        self.store.saveRecord("sessions", {"id": session_id, "employee_id": employee_id})
        self.logger.recordEvent("Authentication succeeded", session_id)
        return session_id

    def isAuthenticated(self, sessionId):
        return self.active_session is not None and self.active_session["id"] == sessionId

    def endSession(self):
        if not self.active_session:
            raise ValueError("No authenticated session is active")
        old = self.active_session
        self.logger.recordEvent("Session ended", old["id"])
        self.active_session = None
        return old["id"]
