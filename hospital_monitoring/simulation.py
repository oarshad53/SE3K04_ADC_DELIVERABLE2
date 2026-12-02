"""Virtual ADC model. GUI and HTTP handlers only call its public operations."""

import datetime as dt
import json
import threading
from copy import deepcopy
from .common import FAULTS, uid, stamp, utc
from .inventory import InventoryBook


class Simulation:
    def __init__(self, nickname_path=None, inventory_path=None):
        self._nickname_path = nickname_path
        self._inventory_path = inventory_path
        self._lock = threading.RLock()
        self._epoch = uid()
        self._revision = 0
        self._events = []
        self._requests = []
        self._responses = {}
        self._last_event = None
        self._cabinets = {
            f"ADC-{i:02}": {
                "nickname": "",
                "online": i <= 3,
                "inventory": InventoryBook(),
                "faults": {},
                "skew": 0,
                "freeze": False,
                "observedAt": stamp(),
            }
            for i in range(1, 11)
        }
        if nickname_path and nickname_path.exists():
            try:
                names = json.loads(nickname_path.read_text(encoding="utf-8"))
                for key, name in names.items():
                    if key in self._cabinets and isinstance(name, str):
                        self._cabinets[key]["nickname"] = name[:32]
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        if inventory_path and inventory_path.exists():
            try:
                inventories = json.loads(inventory_path.read_text(encoding="utf-8"))
                for key, items in inventories.items():
                    if key in self._cabinets:
                        self._cabinets[key]["inventory"] = InventoryBook(items)
            except (OSError, ValueError, TypeError, AttributeError):
                pass

    def inventory_action(self, key, operation, item_id=None, value=None):
        with self._lock:
            c = self._cabinets[key]
            if operation == "dispense" and not c["online"]:
                raise ValueError("Connect this cabinet first")
            book = c["inventory"].clone()
            item_id, event = book.apply(operation, item_id, value)
            if self._inventory_path:
                self._inventory_path.parent.mkdir(parents=True, exist_ok=True)
                all_items = {k: v["inventory"].snapshot() for k, v in self._cabinets.items()}
                all_items[key] = book.snapshot()
                temporary = self._inventory_path.with_suffix(".tmp")
                temporary.write_text(json.dumps(all_items), encoding="utf-8")
                temporary.replace(self._inventory_path)
            c["inventory"] = book
            if event:
                now = stamp(utc() + dt.timedelta(seconds=c["skew"]))
                event["session_id"] = uid() if operation == "dispense" else None
                self._events.append(
                    {
                        **event,
                        "id": uid(),
                        "cabinet": key,
                        "item": item_id,
                        "drug_name": book.snapshot()[item_id]["name"],
                        "sentAt": now,
                        "observedAt": now,
                    }
                )
            return item_id

    def set_nickname(self, key, name):
        name = name.strip()
        if len(name) > 32 or any(ord(c) < 32 for c in name):
            raise ValueError("Use at most 32 characters, without line breaks or control characters")
        with self._lock:
            if self._nickname_path:
                self._nickname_path.parent.mkdir(parents=True, exist_ok=True)
                names = {k: c["nickname"] for k, c in self._cabinets.items()}
                names[key] = name
                temporary = self._nickname_path.with_suffix(".tmp")
                temporary.write_text(json.dumps(names), encoding="utf-8")
                temporary.replace(self._nickname_path)
            self._cabinets[key]["nickname"] = name
        return name

    def snapshot(self):
        with self._lock:
            self._revision += 1
            result = {}
            for key, c in self._cabinets.items():
                if not c["online"]:
                    continue
                now = utc() + dt.timedelta(seconds=c["skew"])
                if not c["freeze"]:
                    c["observedAt"] = stamp(now)
                result[key] = {
                    "epoch": self._epoch,
                    "revision": self._revision,
                    "sentAt": stamp(now),
                    "observedAt": c["observedAt"],
                    "inventory": c["inventory"].snapshot(),
                    "mode": "Fault" if any(c["faults"].values()) else "Normal",
                    "faults": dict(c["faults"]),
                    "nickname": c["nickname"],
                }
            events = [
                {
                    **e,
                    "sentAt": stamp(
                        utc() + dt.timedelta(seconds=self._cabinets[e["cabinet"]]["skew"])
                    ),
                }
                for e in self._events
            ]
            return deepcopy(
                {
                    "peer": "virtual-adc-demo",
                    "cabinets": result,
                    "events": events,
                    "requests": self._requests,
                }
            )

    def raise_fault(self, key, category):
        with self._lock:
            self._cabinets[key]["faults"][category] = True
            e = {
                "id": uid(),
                "cabinet": key,
                "category": category,
                "sentAt": stamp(utc() + dt.timedelta(seconds=self._cabinets[key]["skew"])),
                "observedAt": stamp(utc() + dt.timedelta(seconds=self._cabinets[key]["skew"])),
            }
            self._events.append(e)
            self._last_event = e

    def recover(self, data):
        with self._lock:
            key = data["cabinet"]
            c = self._cabinets[key]
            if not c["online"]:
                raise ValueError("Cabinet is disconnected")
            # Recovery is a fresh diagnostic reading, not an instruction to repair.
            normal = not c["faults"].get(data["category"], False)
            now = stamp(utc() + dt.timedelta(seconds=c["skew"]))
            return {
                **data,
                "checks": {k: normal for k in FAULTS[data["category"]][1]},
                "sentAt": now,
                "observedAt": now,
                "evidence_id": uid(),
            }

    def cabinet_ids(self):
        with self._lock:
            return tuple(self._cabinets)

    def cabinet_view(self, key):
        with self._lock:
            c = self._cabinets[key]
            return {
                **deepcopy({k: v for k, v in c.items() if k != "inventory"}),
                "inventory": c["inventory"].snapshot(),
            }

    def set_online(self, key, value):
        with self._lock:
            self._cabinets[key]["online"] = bool(value)

    def connect_all(self):
        with self._lock:
            for c in self._cabinets.values():
                c["online"] = True

    def set_normal(self, key, category):
        with self._lock:
            self._cabinets[key]["faults"][category] = False

    def replay_alarm(self, key):
        with self._lock:
            event = next(
                (e for e in reversed(self._events) if e.get("category") and e["cabinet"] == key),
                None,
            )
            if not event:
                return False
            self._events.append(deepcopy(event))
            return True

    def set_clock_offset(self, key, seconds):
        with self._lock:
            self._cabinets[key]["skew"] = seconds

    def toggle_freeze(self, key):
        with self._lock:
            c = self._cabinets[key]
            c["freeze"] = not c["freeze"]
            return c["freeze"]

    def request_status(self, key):
        with self._lock:
            now = stamp(utc() + dt.timedelta(seconds=self._cabinets[key]["skew"]))
            request = {
                "id": uid(),
                "cabinet": key,
                "operation": "get_monitor_status",
                "sentAt": now,
                "observedAt": now,
            }
            self._requests.append(request)
            return deepcopy(request)

    def receive_response(self, request_id, result):
        with self._lock:
            self._responses[request_id] = deepcopy(result)

    def response(self, request_id):
        with self._lock:
            return deepcopy(self._responses.get(request_id))
