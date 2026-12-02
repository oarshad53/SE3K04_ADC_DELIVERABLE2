"""Owns password verification, role checks and demonstration TOTP."""

import hashlib
import hmac
import struct
import time

ACCOUNTS = {
    "admin": ("AdminDemo2026!", "Administrator"),
    "tech": ("TechDemo2026!", "Technician"),
    "nurse": ("NurseDemo2026!", "Nurse"),
    "pharm": ("PharmDemo2026!", "Pharmacist"),
}
SECRET = b"3K04-demo-TOTP-secret"


def otp(at=None):
    count = int((time.time() if at is None else at) // 30)
    digest = hmac.new(SECRET, struct.pack(">Q", count), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f'{(struct.unpack(">I", digest[offset:offset+4])[0] & 0x7fffffff) % 1000000:06d}'


class Access:
    def __init__(self):
        self._hashes = {
            u: (hashlib.pbkdf2_hmac("sha256", p.encode(), ("demo-" + u).encode(), 120000), r)
            for u, (p, r) in ACCOUNTS.items()
        }

    def check_password(self, username, password):
        record = self._hashes.get(username)
        if not record:
            raise ValueError("Incorrect account or password")
        value = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), ("demo-" + username).encode(), 120000
        )
        if not hmac.compare_digest(record[0], value):
            raise ValueError("Incorrect account or password")
        return {"id": username, "role": record[1]}

    def check_factor(self, code):
        if not any(hmac.compare_digest(code, otp(time.time() + offset)) for offset in (-30, 0, 30)):
            raise ValueError(
                "Administrator requires the current demo authenticator code from the simulator"
            )

    def authenticate(self, username, password, code=""):
        user = self.check_password(username, password)
        if user["role"] == "Administrator":
            self.check_factor(code)
        return user


class Session:
    """Owns identity copies and inactivity policy, independent of GUI events."""

    def __init__(self, clock=time.monotonic, timeout=900):
        self._clock = clock
        self._timeout = timeout
        self._identity = None
        self._last_interaction = 0

    def start(self, user):
        self._identity = dict(user)
        self._last_interaction = self._clock()

    def clear(self):
        self._identity = None

    def identity(self):
        if self._identity and self._clock() - self._last_interaction >= self._timeout:
            self.clear()
        return dict(self._identity) if self._identity else None

    def touch(self):
        if self.identity():
            self._last_interaction = self._clock()

    def require(self):
        user = self.identity()
        if not user:
            raise ValueError("Session is signed out or expired; sign in again")
        return user
