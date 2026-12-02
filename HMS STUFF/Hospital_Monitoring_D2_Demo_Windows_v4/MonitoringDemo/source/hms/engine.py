"""Application facade and orchestration. No SQL, alarm rules or Tk widgets."""

import queue
import threading
import time
from .common import cabinet_label, PORT, partial_match
from .communication import ADCLink
from .monitoring import CabinetMonitor
from .alarms import Alarms
from . import reporting


class Engine:
    def __init__(self, records, port=PORT, link=None, monitor=None, alarms=None):
        self._records = records
        self._monitor = monitor or CabinetMonitor()
        self._alarms = alarms or Alarms(records, self._monitor.now)
        self._link = link or ADCLink(port)
        self._queue = queue.Queue()
        self._commands = queue.Queue()
        self._stop = threading.Event()
        self._seen = set(records.load_state("seen", []))
        self._requests = set()
        self._incidents = {}
        self._link_up = False
        self._last_error = ""
        self._request_feedback = "No ADC status request received yet."
        self._monitor.restore(records.load_state("cabinet_snapshots", {}))

    def start(self):
        threading.Thread(target=self._worker, daemon=True).start()

    def close(self):
        self._stop.set()

    def elapsed_time(self):
        return self._monitor.now()

    def connection_view(self):
        return {
            "connected": self._link_up,
            "request_feedback": self._request_feedback,
            "error": self._last_error,
        }

    def _worker(self):
        while not self._stop.is_set():
            try:
                while True:
                    fn, args, callback = self._commands.get_nowait()
                    try:
                        value = fn(*args)
                        self._queue.put(("callback", (callback, value, None)))
                    except Exception as e:
                        self._queue.put(("callback", (callback, None, str(e))))
            except queue.Empty:
                pass
            try:
                self._queue.put(("snapshot", self._link.snapshot()))
            except Exception as e:
                self._last_error = str(e)
                self._queue.put(("offline", None))
            self._stop.wait(1)

    def _call(self, fn, args, callback):
        self._commands.put((fn, args, callback))

    def _incident(self, cabinet, reason, detail):
        if self._incidents.get((cabinet, reason)):
            return
        self._incidents[(cabinet, reason)] = True
        self._records.record("incident", cabinet, "System", reason, detail)

    def _inventory_change(self, key, old, new):
        changes = []
        for item_id, item in new.items():
            prior = old.get(item_id, {})
            for field in ("name", "quantity", "last_restock"):
                if prior.get(field) != item.get(field):
                    changes.append(
                        {
                            "item": item_id,
                            "drug_name": item["name"],
                            "field": field,
                            "before": prior.get(field),
                            "after": item.get(field),
                        }
                    )
        if changes:
            self._records.record(
                "inventory",
                key,
                "ADC",
                "Updated",
                {"initial": not old, "changes": changes, "item_count": len(new)},
            )

    def process(self):
        """Drain worker results on the caller thread; return new sound categories."""
        sounds = []
        while True:
            try:
                kind, data = self._queue.get_nowait()
            except queue.Empty:
                break
            if kind == "callback":
                callback, value, error = data
                callback(value, error)
                continue
            if kind == "offline":
                self._link_up = False
                continue
            sounds.extend(self.accept_snapshot(data))
        for key, previous, current in self._monitor.connection_changes():
            if current != "Unknown":
                self._records.record("incident", key, "System", current, {"previous": previous})
        for key, c in self._monitor.snapshot().items():
            if c["connection"] != "Online" or c["warning"]:
                for alarm in self._alarms.snapshot().values():
                    if alarm["cabinet"] == key:
                        self._alarms.invalidate(
                            alarm["id"], "Connection or timing evidence unavailable"
                        )
        self._alarms.expire_evidence()
        return sounds

    def accept_snapshot(self, data):
        """Adapter input boundary, also used by deterministic tests."""
        self._link_up = True
        sounds = []
        for key, message in data["cabinets"].items():
            previous = self._monitor.snapshot().get(key)
            if previous is None:
                continue
            try:
                if self._monitor.ingest(key, message):
                    current = self._monitor.snapshot()[key]
                    self._inventory_change(key, previous["inventory"], current["inventory"])
                    if previous["warning"]:
                        self._records.record(
                            "incident", key, "System", "Valid communication restored", {}
                        )
                    self._incidents = {k: v for k, v in self._incidents.items() if k[0] != key}
            except (ValueError, KeyError, TypeError) as e:
                self._monitor.set_warning(key, str(e))
                self._incident(
                    key,
                    "Timestamp / validation failure",
                    {
                        "reason": str(e),
                        "sentAt": message.get("sentAt"),
                        "observedAt": message.get("observedAt"),
                    },
                )
        for event in data.get("events", []):
            if event["id"] in self._seen or event["cabinet"] not in data["cabinets"]:
                continue
            try:
                self._monitor.validate(event)
            except (ValueError, KeyError) as e:
                self._incident(
                    event["cabinet"],
                    "Rejected event timestamp",
                    {"id": event["id"], "reason": str(e)},
                )
                if event.get("category") != "Critical":
                    continue
            if event.get("category"):
                if self._alarms.raise_alarm(event):
                    sounds.append(event["category"])
            else:
                self._records.record(
                    event.get("type", "event"),
                    event["cabinet"],
                    event.get("operator", "Simulator"),
                    "Recorded",
                    event,
                )
            self._seen.add(event["id"])
        for request in data.get("requests", []):
            if request["id"] in self._requests or request["cabinet"] not in data["cabinets"]:
                continue
            try:
                self._monitor.validate(request)
            except ValueError as e:
                self._incident(request["cabinet"], "Rejected request timestamp", {"reason": str(e)})
                continue
            result = (
                {"status": "Succeeded", "operation": "get_monitor_status", "monitor": "Available"}
                if request["operation"] == "get_monitor_status"
                else {"status": "Failed", "error": "Unsupported operation"}
            )
            self._records.record("request", request["cabinet"], "ADC", result["status"], request)
            self._request_feedback = (
                f"Received status request from {self._label(request['cabinet'])}; sending response…"
            )
            self._requests.add(request["id"])
            self._call(
                self._link.respond,
                (request["id"], result),
                lambda value, error, r=request: self._delivery(r, value, error),
            )
        for alarm in self._alarms.snapshot().values():
            if (
                alarm["state"] != "Resolved"
                and alarm["category"].startswith("Minor")
                and alarm["cabinet"] in data["cabinets"]
                and not data["cabinets"][alarm["cabinet"]]["faults"].get(alarm["category"], False)
            ):
                self._call(
                    self._link.recovery,
                    (alarm["cabinet"], alarm["category"], alarm["occurrence"]),
                    lambda value, error, key=alarm["id"]: self._minor_result(key, value, error),
                )
        self._records.save_states(
            {"seen": list(self._seen), "cabinet_snapshots": self._monitor.checkpoint()}
        )
        return sounds

    def _label(self, key):
        c = self._monitor.snapshot().get(key, {})
        return cabinet_label(key, c.get("nickname", ""))

    def cabinet_views(self, query="", connection="All", category="All", sort="Cabinet ID"):
        result = []
        alarms = self._alarms.snapshot()
        for key, c in self._monitor.snapshot().items():
            active = sorted(
                {
                    a["category"]
                    for a in alarms.values()
                    if a["cabinet"] == key and a["state"] != "Resolved"
                },
                key=self._alarms.priority,
            )
            label = self._label(key)
            if (
                not partial_match(query, label)
                or (connection != "All" and connection != c["connection"])
                or (category != "All" and category not in (active or ["Normal"]))
            ):
                continue
            result.append(
                {
                    **c,
                    "label": label,
                    "alarm_category": ", ".join(active) if active else "Normal",
                    "alarm_priority": min([self._alarms.priority(a) for a in active] or [9]),
                }
            )
        field = {"Connection": "connection", "Alarm priority": "alarm_priority"}.get(sort, "id")
        return sorted(result, key=lambda c: (c[field], c["id"]))

    def alarm_views(self, user=None):
        result = []
        for key, a in self._alarms.snapshot().items():
            result.append(
                {
                    **a,
                    "label": self._label(a["cabinet"]),
                    "resolution": "Resolved" if a["state"] == "Resolved" else "Not Resolved",
                    "approver_label": (
                        "System"
                        if a["category"].startswith("Minor") and a["state"] == "Resolved"
                        else ", ".join(p["id"] for p in a["approvals"]) or "—"
                    ),
                    "actions": self._alarms.actions(key, user),
                }
            )
        return sorted(
            result,
            key=lambda a: (
                a["state"] == "Resolved",
                self._alarms.priority(a["category"]),
                a["raised"],
            ),
        )

    def alarm_view(self, key, user=None):
        return next(a for a in self.alarm_views(user) if a["id"] == key)

    def repeat_sound_required(self):
        return self._alarms.repeat_sound_required()

    def acknowledge(self, key, user):
        self._alarms.acknowledge(key, user)

    def _validate_evidence(self, value):
        self._monitor.validate(value)
        if self._monitor.snapshot()[value["cabinet"]]["connection"] != "Online":
            raise ValueError("Cabinet connection is unavailable")

    def request_recovery(self, key, user, callback):
        alarm = self._alarms.begin_recovery(key, user)

        def received(value, error):
            try:
                if error:
                    raise ValueError(error)
                self._validate_evidence(value)
                ok = self._alarms.evidence(key, value)
                callback(ok, None)
            except (ValueError, KeyError) as e:
                self._alarms.recovery_failed(key, str(e))
                callback(False, str(e))

        self._call(
            self._link.recovery,
            (alarm["cabinet"], alarm["category"], alarm["occurrence"]),
            received,
        )

    def approve_alarm(self, key, user, callback):
        self._alarms.validate_approver(key, user)
        alarm = self._alarms.snapshot(key)

        def received(value, error):
            try:
                if error:
                    raise ValueError(error)
                self._validate_evidence(value)
                callback(self._alarms.approve(key, user, value), None)
            except (ValueError, KeyError) as e:
                self._alarms.recovery_failed(key, str(e))
                callback(False, str(e))

        self._call(
            self._link.recovery,
            (alarm["cabinet"], alarm["category"], alarm["occurrence"]),
            received,
        )

    def _minor_result(self, key, value, error):
        if error:
            return
        try:
            self._validate_evidence(value)
            self._alarms.evidence(key, value)
        except (ValueError, KeyError) as e:
            self._incident(
                value.get("cabinet", ""), "Recovery validation failure", {"reason": str(e)}
            )

    def _delivery(self, request, value, error):
        self._records.record(
            "request",
            request["cabinet"],
            "System",
            "Delivery unconfirmed" if error else "Receipt confirmed",
            {"request_id": request["id"], "error": error},
        )
        self._request_feedback = (
            f"Status request SUCCESS: {self._label(request['cabinet'])} received the MS response."
            if not error
            else f"Status request from {self._label(request['cabinet'])}: response delivery not confirmed."
        )

    def record_login(self, user):
        self._records.record("access", "", user["id"], "Login", {"role": user["role"]})

    def record_failure(self, user, error):
        self._records.record(
            "access",
            "",
            user["id"] if user else "Unauthenticated",
            "Denied / failed",
            {"reason": str(error)},
        )

    def report_rows(self, scope, **filters):
        names = {c["id"]: c["nickname"] for c in self.cabinet_views()}
        return reporting.present(
            reporting.select(self._records.rows(), scope, names=names, **filters), names
        )

    def export_report(self, path, rows, full=False):
        reporting.export(path, rows, full=full)

    def generate_daily_reports(self):
        self._records.daily()

    def diagnostics(self):
        return {
            "link_up": self._link_up,
            "transport_error": self._last_error,
            "queue_size": self._queue.qsize(),
            "rows": len(self._records.rows()),
        }
