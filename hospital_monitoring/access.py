"""Owns password verification, role checks and demonstration TOTP."""

import hashlib
import hmac
import struct
import time
import secrets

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
        self._temporary_salts = {}
        self._hashes = {
            u: (hashlib.pbkdf2_hmac("sha256", p.encode(), ("demo-" + u).encode(), 120000), r)
            for u, (p, r) in ACCOUNTS.items()
        }

    def check_password(self, username, password):
        record = self._hashes.get(username)
        if not record:
            raise ValueError("Incorrect account or password")
        value = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), self._temporary_salts.get(username,("demo-" + username).encode()), 120000
        )
        if not hmac.compare_digest(record[0], value):
            raise ValueError("Incorrect account or password")
        return {"id": username, "role": record[1]}

    def create_employee(self,user,role,username,password,confirmation):
        if not user or user.get('role')!='Administrator':raise ValueError('Administrator required')
        username=username.strip()
        if role not in {'Nurse','Pharmacist','Technician'}:raise ValueError('Choose Nurse, Pharmacist or Technician')
        if not username or len(username)>32 or any(c.isspace() or ord(c)<32 for c in username):raise ValueError('Username must be 1-32 characters without whitespace')
        if username.casefold() in {u.casefold() for u in self._hashes}|{'n001','n002'}:raise ValueError('Username is already in use')
        if not password or len(password)>128 or password!=confirmation:raise ValueError('Passwords must match and contain 1-128 characters')
        salt=secrets.token_bytes(16)
        self._temporary_salts[username]=salt
        self._hashes[username]=(hashlib.pbkdf2_hmac('sha256',password.encode(),salt,120000),role)
        return {'id':username,'role':role}

    def remove_employee(self,username):
        if username in self._temporary_salts:
            self._temporary_salts.pop(username);self._hashes.pop(username,None)

    def clear_employees(self):
        for username in list(self._temporary_salts):self.remove_employee(username)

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
