"""D3 loopback adapter for the actual ADC. Domain work stays on the UI thread.

HTTP handlers enqueue operations and wait for the application thread to pump them.
No handler reads cabinet state or writes its JSON file concurrently with Tk.
"""
from concurrent.futures import Future, TimeoutError as FutureTimeout
from copy import deepcopy
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Queue, Empty
import json
import threading
import time
from uuid import uuid4

from modules.communication import CommunicationManager
from hospital_monitoring.common import TOKEN, FAULTS, stamp, uid


class ReliableCommunication(CommunicationManager):
    """Persist outgoing envelopes; only an HMS durable receipt marks them sent."""

    def __init__(self, store):
        super().__init__(store)
        self._connected = False
        self._enabled = True
        saved = store.getRecord("transport")
        self._outbox = saved["pending"]
        self._acknowledged = saved["acknowledged"]
        self._received_by_hms = saved.get("sent", [])
        known = set(self._acknowledged) | {m["id"] for m in self._outbox}
        # Recover a crash after an event was saved but before it was enqueued.
        for event in store.getRecord("events"):
            if event.get("id") and event["id"] not in known:
                self._outbox.append({"id": event["id"], "type": "event_log", "payload": event})
        self._persist()

    def _persist(self):
        self._store.saveRecord("transport", {"pending": self._outbox,
            "acknowledged": self._acknowledged, "sent": self._received_by_hms[-200:]})

    def _send(self, kind, payload):
        event_id = payload.get("id") if kind == "event_log" else None
        message = {"id": event_id or str(uuid4()), "type": kind, "payload": deepcopy(payload)}
        self._outbox.append(message)
        try:
            self._persist()
        except Exception:
            self._outbox.pop()
            raise
        return "queued (awaiting HMS receipt)"

    def getMessages(self):
        return {"sent": deepcopy(self._received_by_hms), "queued": deepcopy(self._outbox)}

    def getDeliveryStatus(self):
        return {"queued_messages": len(self._outbox), "hms_messages_received": len(self._acknowledged)}

    def pending(self):
        return deepcopy(self._outbox)

    def acknowledge(self, identifiers):
        if not isinstance(identifiers, list) or any(not isinstance(x, str) for x in identifiers):
            raise ValueError("Receipt IDs must be a list of strings")
        ids = set(identifiers)
        before = (deepcopy(self._outbox), list(self._acknowledged), deepcopy(self._received_by_hms))
        accepted = [m for m in self._outbox if m["id"] in ids]
        self._outbox = [m for m in self._outbox if m["id"] not in ids]
        self._acknowledged.extend(m["id"] for m in accepted)
        self._received_by_hms.extend(accepted)
        try:
            self._persist()
        except Exception:
            self._outbox, self._acknowledged, self._received_by_hms = before
            raise
        return {"received": True, "count": len(accepted)}

    def setConnection(self, connected):
        self._connected = bool(connected)
        return self._connected

    def setEnabled(self, enabled):
        self._enabled = bool(enabled)
        if not self._enabled:
            self._connected = False

    def isEnabled(self):
        return self._enabled

    def receiveAuthorizedIDs(self, identifiers):
        if not self._connected:
            raise ConnectionError("Monitoring system is offline")
        if not isinstance(identifiers, list) or not identifiers or any(
            not isinstance(x, str) or not x.strip() for x in identifiers
        ):
            raise ValueError("Authorized employee IDs must be nonempty strings")
        cleaned = sorted({x.strip() for x in identifiers})
        configured = self._store.getRecord("demo_pins")
        if any(x not in configured for x in cleaned):
            raise ValueError("Only locally provisioned demo identities may be authorized")
        self._store.saveRecord("authorized_ids", cleaned)
        return cleaned


class ADCBridge:
    """Owner-thread adapter. Wire reads describe this ADC, never fixture stock."""

    def __init__(self, system, clock=time.monotonic):
        self.system = system
        self._clock = clock
        self._last_contact = None
        self._epoch = uid()
        self._revision = 0
        self._commands = Queue()
        self._owner = threading.get_ident()

    def dispatch(self, operation, data):
        future = Future()
        self._commands.put((future, operation, data))
        try:
            return future.result(timeout=2)
        except FutureTimeout:
            future.cancel()
            raise ValueError("ADC application is busy; operation outcome is unconfirmed") from None

    def pump(self):
        if threading.get_ident() != self._owner:
            raise RuntimeError("Pump must run on the ADC application thread")
        while True:
            try:
                future, operation, data = self._commands.get_nowait()
            except Empty:
                break
            if not future.set_running_or_notify_cancel():
                continue
            try:
                future.set_result(self.handle(operation, data))
            except Exception as exc:
                future.set_exception(exc)
        connected = (self.system.communication.isEnabled() and self._last_contact is not None
                     and self._clock() - self._last_contact < 5)
        if connected != self.system.communication.getConnectionStatus():
            self._connection(connected)

    def _connection(self, connected):
        self.system.communication.setConnection(connected)
        self.system.modes.setConnection(connected)
        self.system.logger.recordEvent("Monitoring connection restored" if connected else "Monitoring connection lost")

    def set_enabled(self, enabled):
        self.system.communication.setEnabled(enabled)
        self._connection(False)

    def handle(self, operation, data):
        if not self.system.communication.isEnabled():
            raise ConnectionError("ADC link is disabled by the demonstration control")
        if operation == "snapshot":
            self._last_contact = self._clock()
            if not self.system.communication.getConnectionStatus():
                self._connection(True)
            self._revision += 1
            now = stamp()
            cabinet = {"epoch": self._epoch, "revision": self._revision,
                "sentAt": now, "observedAt": now,
                "inventory": self.system.inventory.getInventory(),
                "mode": self.system.modes.getMode(), "faults": self.system.modes.getFaults(),
                "nickname": "Team 39 integrated cabinet"}
            events = [self._event(m, now) for m in self.system.communication.pending()]
            return {"schemaVersion": 1, "peer": "team39-adc", "cabinets": {"ADC-01": cabinet},
                    "events": events, "requests": []}
        if operation == "ack":
            return self.system.communication.acknowledge(data.get("ids"))
        if operation == "authorized_ids":
            result = self.system.communication.receiveAuthorizedIDs(data.get("identifiers"))
            self.system.logger.recordEvent("Authorized employee ID list received", type="authorization_update")
            return {"received": True, "identifiers": result}
        if operation == "recovery":
            if data.get("cabinet") != "ADC-01" or data.get("category") not in FAULTS:
                raise ValueError("Unknown cabinet or alarm category")
            category = data["category"]
            occurrence = data.get("occurrence")
            matches = [e for e in self.system.store.getRecord("events") if e.get("category") == category]
            if not matches or matches[-1].get("id") != occurrence:
                raise ValueError("Recovery occurrence does not match the current ADC fault")
            normal = not self.system.modes.getFaults().get(category, False)
            closed = self.system.drawer.getDrawerStatus()["accessible_item"] is None
            checks = {name: normal and (closed if name in {"door_closed", "lock_ok"} else True)
                      for name in FAULTS[category][1]}
            return {"cabinet": "ADC-01", "category": category, "occurrence": occurrence,
                    "checks": checks, "sentAt": stamp(), "observedAt": stamp(), "evidence_id": uid()}
        raise ValueError("Unsupported ADC operation")

    def _event(self, message, now):
        payload = message["payload"]
        event = {"id": message["id"], "cabinet": "ADC-01", "type": message["type"],
                 "sentAt": now, "observedAt": now}
        if message["type"] == "event_log":
            event.update(deepcopy(payload))
            event["id"] = message["id"]
            event["type"] = payload.get("type", "event_log")
            observed = datetime.fromisoformat(payload["timestamp"]).astimezone(timezone.utc)
            event["observedAt"] = stamp(observed)
            if event.get("item"):
                event["drug_name"] = event["item"]
        else:
            event["detail"] = deepcopy(payload)
        return event


def serve_adc(bridge, port=18765):
    """Start loopback-only HTTP; call bridge.pump regularly on its owner thread."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, result):
            body = json.dumps(result).encode('utf-8')
            try:
                self.send_response(status)
                self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(body)))
                self.end_headers();self.wfile.write(body)
            except OSError:
                # A client that timed out/closed cannot receive a reply; its action remains unconfirmed.
                return

        def route(self, operation, payload):
            if self.headers.get("X-Demo-Token") != TOKEN:
                return self.reply(403, {"error": "Invalid local peer token"})
            try:
                result = bridge.dispatch(operation, payload)
                self.reply(200, result)
            except ConnectionError as exc:
                self.reply(503, {"error": str(exc)})
            except (ValueError, KeyError, TypeError) as exc:
                self.reply(400, {"error": str(exc)})
            except Exception:
                self.reply(500, {"error": "ADC operation could not be committed"})

        def do_GET(self):
            if self.path != "/snapshot":
                return self.reply(404, {"error": "Unknown route"})
            self.route("snapshot", {})

        def do_POST(self):
            routes = {"/recovery": "recovery", "/ack": "ack", "/authorized-ids": "authorized_ids", "/manage": "manage", "/response": "response", "/temporary-accounts": "temporary_accounts"}
            if self.path not in routes:
                return self.reply(404, {"error": "Unknown route"})
            if self.headers.get("X-Demo-Token") != TOKEN:
                return self.reply(403, {"error": "Invalid local peer token"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536:
                    raise ValueError("JSON body must contain 1..65536 bytes")
                self.connection.settimeout(2)
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("JSON body must be an object")
            except (ValueError, OSError) as exc:
                return self.reply(400, {"error": str(exc)})
            self.route(routes[self.path], data)

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = False

    server = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
