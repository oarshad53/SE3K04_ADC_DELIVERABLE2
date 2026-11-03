"""Simulated ADC <-> Hospital Monitoring System messages. No network access."""
from copy import deepcopy


class CommunicationManager:
    def __init__(self, store):
        self.store = store
        self.connected = True
        self.received_by_hms = []
        self.pending = []

    def getConnectionStatus(self):
        return self.connected

    def setConnection(self, connected):
        was_connected = self.connected
        self.connected = bool(connected)
        if self.connected and not was_connected:
            # Immediate in this simulation; this does not prove real-time performance.
            self.received_by_hms.extend(self.pending)
            self.pending.clear()
        return self.connected

    def _send(self, kind, payload):
        message = {"type": kind, "payload": deepcopy(payload)}
        if self.connected:
            self.received_by_hms.append(message)
            return "sent"
        self.pending.append(message)
        return "queued (offline)"

    def sendInventory(self, inventory):
        return self._send("inventory_update", inventory)

    def sendLowInventory(self, medication, quantity):
        return self._send("low_inventory", {"item": medication, "quantity": quantity})

    def sendEvent(self, event):
        return self._send("event_log", event)

    def receiveAuthorizedIDs(self, identifiers):
        if not self.connected:
            raise ConnectionError("Monitoring system is offline")
        if not isinstance(identifiers, (list, set, tuple)):
            raise ValueError("Identifiers must be a list or set")
        cleaned = sorted(set(str(value).strip() for value in identifiers))
        if not cleaned or any(not value for value in cleaned):
            raise ValueError("Authorized ID list must not be empty")
        self.store.saveRecord("authorized_ids", cleaned)
        return cleaned
