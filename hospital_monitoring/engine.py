"""Application facade and orchestration. No SQL, alarm rules or Tk widgets."""

import queue
import threading
import time
from .common import cabinet_label, PORT, partial_match, FAULTS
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
        if not isinstance(data, dict) or not isinstance(data.get("cabinets"), dict):
            raise ValueError("Snapshot must contain a cabinet mapping")
        if data.get("schemaVersion", 1) != 1:
            raise ValueError("Unsupported ADC schema version")
        cleaned = dict(data)
        for collection in ("events", "requests"):
            values = data.get(collection, [])
            if not isinstance(values, list):
                raise ValueError(collection + " must be a list")
            cleaned[collection] = []
            for value in values:
                required = ("id", "cabinet", "sentAt", "observedAt")
                if not isinstance(value, dict) or any(not isinstance(value.get(k), str) or not value[k] for k in required):
                    self._records.record("incident", "", "System", "Malformed " + collection, {"reason": "Missing required string fields"})
                    continue
                if value["cabinet"] not in self._monitor.snapshot():
                    self._records.record("incident", "", "System", "Unverified source", {"cabinet": value["cabinet"]})
                    continue
                if value.get("category") and value["category"] not in FAULTS:
                    self._records.record("incident", value["cabinet"], "System", "Unsupported alarm category", {"category": value["category"]})
                    continue
                if collection == "requests" and not isinstance(value.get("operation"), str):
                    self._records.record("incident", value["cabinet"], "System", "Malformed request", {})
                    continue
                cleaned[collection].append(value)
        data = cleaned
        self._link_up = True
        sounds = []
        for key, message in data["cabinets"].items():
            previous = self._monitor.snapshot().get(key)
            if previous is None:
                continue
            if not isinstance(message, dict):
                self._monitor.set_warning(key, "Cabinet observation must be an object")
                self._incident(key, "Malformed observation", {})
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
                self._records.record_event(event)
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
        # Only receipt IDs with durable effects are acknowledged. A lost ack is retried.
        if hasattr(self._link, "acknowledge") and data.get("peer") == "team39-adc":
            accepted = [event["id"] for event in data.get("events", []) if event["id"] in self._seen]
            if accepted:
                self._call(self._link.acknowledge, (accepted,), self._receipt_result)
        return sounds

    def _receipt_result(self, value, error):
        if error or not isinstance(value, dict) or value.get("received") is not True:
            self._last_error = "ADC event receipt unconfirmed; pending messages will be retried"

    def distribute_authorized_ids(self, user, identifiers, callback, cabinet="ADC-01"):
        if not user or user.get("role") != "Administrator":
            raise ValueError("Only an authenticated administrator may distribute employee IDs")
        if not isinstance(identifiers, list) or not identifiers or any(not isinstance(x, str) or not x.strip() for x in identifiers):
            raise ValueError("Provide a nonempty list of employee IDs")
        self._records.record("authorization", cabinet, user["id"], "Distribution requested", {"identifiers": identifiers})
        def received(value, error):
            ok = not error and isinstance(value, dict) and value.get("received") is True
            self._records.record("authorization", cabinet, user["id"], "Receipt confirmed" if ok else "Delivery unconfirmed", {"error": error, "identifiers": identifiers})
            callback(ok, error if error else (None if ok else "ADC did not confirm receipt"))
        self._call(self._link.authorize_ids_for, (cabinet, identifiers), received) if hasattr(self._link,"authorize_ids_for") else self._call(self._link.authorize_ids, (identifiers,), received)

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

    def _validate_evidence(self, value, alarm=None):
        if not isinstance(value, dict) or not isinstance(value.get("checks"), dict):
            raise ValueError("Malformed recovery evidence")
        if alarm and any(value.get(k) != alarm.get(k) for k in ("cabinet", "category", "occurrence")):
            raise ValueError("Recovery evidence does not match the requested cabinet/category/occurrence")
        if self._monitor.validate(value) > 5:
            raise ValueError("Recovery observation is stale")
        if self._monitor.snapshot()[value["cabinet"]]["connection"] != "Online":
            raise ValueError("Cabinet connection is unavailable")
        category = value.get("category")
        if category not in FAULTS or any(type(value["checks"].get(k)) is not bool for k in FAULTS[category][1]):
            raise ValueError("Recovery predicates must be explicit booleans")

    def request_recovery(self, key, user, callback):
        alarm = self._alarms.begin_recovery(key, user)

        def received(value, error):
            try:
                if error:
                    raise ValueError(error)
                self._validate_evidence(value, alarm)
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
                self._validate_evidence(value, alarm)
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
            self._validate_evidence(value, self._alarms.snapshot(key))
            self._alarms.evidence(key, value)
        except (ValueError, KeyError) as e:
            self._incident(
                value.get("cabinet", "") if isinstance(value, dict) else "", "Recovery validation failure", {"reason": str(e)}
            )

    def _delivery(self, request, value, error):
        if not error and (not isinstance(value, dict) or value.get("received") is not True):
            error = "Peer did not confirm receipt"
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

    def refresh_now(self, callback):
        def received(value,error):
            if error: callback(False,error)
            else:
                self.accept_snapshot(value)
                callback(True,None)
        self._call(self._link.snapshot,(),received)

    def manage_cabinet(self,user,cabinet,operation,item,value,callback):
        if not user or user.get('role')!='Administrator': raise ValueError('Administrator required')
        self._records.record('management',cabinet,user['id'],'Requested',{'operation':operation,'item':item,'value':value})
        def received(result,error):
            ok=not error and isinstance(result,dict) and result.get('received') is True
            self._records.record('management',cabinet,user['id'],'Receipt confirmed' if ok else 'Outcome unconfirmed',{'operation':operation,'item':item,'error':error})
            callback(ok,error or (None if ok else 'No confirmed receipt'))
        self._call(self._link.manage,(cabinet,operation,item,value),received)

    def usage_forecast(self):
        import datetime as dt, json
        today=dt.datetime.now(dt.timezone.utc).date();start=today-dt.timedelta(days=7)
        rows=self._records.rows();totals={};dates={}
        for row in rows:
            try:
                day=dt.datetime.fromisoformat(row['time'].replace('Z','+00:00')).date()
                cabinet=row['cabinet']
                if cabinet:dates[cabinet]=min(day,dates.get(cabinet,day))
                detail=json.loads(row['detail'])
                if row['kind']=='dispensing':
                    observed=detail.get('observedAt',row['time'])
                    day=dt.datetime.fromisoformat(observed.replace('Z','+00:00')).astimezone(dt.timezone.utc).date()
                    if start<=day<today:
                        key=(cabinet,detail.get('item','?'));totals[key]=totals.get(key,0)+detail.get('quantity',0)
            except (ValueError,TypeError,KeyError):continue
        return [{'cabinet':c['id'],'item':item,'estimated_units_per_day':round(totals.get((c['id'],item),0)/7,2) if dates.get(c['id'],today)<=start else None,'status':'Estimate from recorded history; gaps may undercount' if dates.get(c['id'],today)<=start else 'Insufficient history: seven complete UTC days required'} for c in self.cabinet_views() for item in c['inventory']]
