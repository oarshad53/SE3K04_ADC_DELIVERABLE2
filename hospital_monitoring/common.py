"""Shared demonstration wire contract and alarm policy."""

import datetime as dt
import uuid

PORT = 18765
SKEW_TOLERANCE = 5
FRESHNESS_LIMIT = 5
CONNECTION_TIMEOUT = 15
APPROVAL_WINDOW = 120 - SKEW_TOLERANCE
TOKEN = "3k04-local-demo-peer"
CATEGORIES = [
    "Minor system",
    "Minor mechanical",
    "Major system",
    "Major mechanical",
    "Operational",
    "Critical",
]
FAULTS = {
    "Minor system": ("Temporary diagnostic failure", ["diagnostic_ok"]),
    "Minor mechanical": ("Drawer sensor unavailable", ["sensor_ok"]),
    "Major system": ("Local storage write failure", ["storage_ok"]),
    "Major mechanical": ("Drawer lock fault", ["lock_ok"]),
    "Operational": ("Drawer left open", ["door_closed"]),
    "Critical": ("Cabinet security failure", ["door_closed", "lock_ok"]),
}
ROLES = {
    "Major system": {"Administrator"},
    "Major mechanical": {"Technician"},
    "Operational": {"Nurse"},
    "Critical": {"Administrator", "Technician"},
}


def uid():
    return str(uuid.uuid4())


def utc():
    return dt.datetime.now(dt.timezone.utc)


def stamp(value=None):
    return (value or utc()).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("Expected UTC timestamp ending in Z")
    return dt.datetime.fromisoformat(value[:-1] + "+00:00")


def cabinet_label(cabinet, nickname=""):
    return cabinet + ("-" + nickname if nickname else "")


def partial_match(query, value):
    return query.strip().casefold() in value.casefold()


def alarm_category_help(category):
    return {
        "Normal": "No unresolved alarms are reported for this cabinet. No acknowledgement or resolution is required.",
        "Minor system": "Automatically resolved by System after newer validated diagnostic evidence confirms recovery. No human approval is required.",
        "Minor mechanical": "Automatically resolved by System after newer validated sensor evidence confirms recovery. No human approval is required.",
        "Major system": "An Administrator must resolve this alarm: acknowledge it, verify normal recovery inputs, then authenticate approval.",
        "Major mechanical": "A Technician must resolve this alarm: acknowledge it, verify normal recovery inputs, then authenticate approval.",
        "Operational": "A Nurse must resolve this alarm: acknowledge it, verify normal recovery inputs, then authenticate approval.",
        "Critical": "Requires separate approvals from two different people: one Administrator and one Technician. Acknowledge first; fresh normal recovery evidence is required.",
    }.get(category, "Inspect this alarm and its recorded recovery policy.")
