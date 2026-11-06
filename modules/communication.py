"""Simulated ADC <-> Hospital Monitoring System messages. No network access."""
from copy import deepcopy


# This module simulates sending messages to the hospital system.
# When the connection is down, it saves messages to send later.
class CommunicationManager:
    """Owns mock delivery, buffering, and reconnection.

    Send operations hide whether a message is delivered immediately or queued.
    Observation methods return copies rather than exposing the transport queues.
    """

    def __init__(self, store):
        self._store = store
        self._connected = True
        # Sent and waiting messages are kept in these private lists.
        # They are held in memory and are lost when the program closes.
        self._received_by_hms = []
        self._pending = []

    def getDeliveryStatus(self):
        """Return {queued_messages, hms_messages_received} integer counts."""
        return {"queued_messages": len(self._pending),
                "hms_messages_received": len(self._received_by_hms)}

    # gui.py GUIActions.monitoring_messages() reads these copies for the display.
    # Changing a returned list cannot remove or rewrite the stored messages.
    def getMessages(self):
        """Return detached sent/queued lists of {type, payload} message snapshots.

        Lists preserve delivery order. Reading or editing them cannot send, delete,
        or alter transport messages. No network connection is made by this mock.
        """
        return {"sent": deepcopy(self._received_by_hms), "queued": deepcopy(self._pending)}

    def getConnectionStatus(self):
        """Return whether the mock monitoring connection is available."""
        return self._connected

    # main.py set_connection() calls this. Reconnecting sends all waiting
    # messages in order and empties the waiting list.
    def setConnection(self, connected):
        """Set connection availability; flush queued messages on reconnect; return bool."""
        was_connected = self._connected
        self._connected = bool(connected)
        if self._connected and not was_connected:
            self._received_by_hms.extend(self._pending)
            self._pending.clear()
        return self._connected

    # sendInventory(), sendLowInventory(), and sendEvent() all use this helper.
    # Start here to change how messages are sent or held while offline.
    def _send(self, kind, payload):
        """Copy payload into a typed message; append to delivery or pending list.

        Return "sent" or "queued (offline)" according to connection availability."""
        message = {"type": kind, "payload": deepcopy(payload)}
        if self._connected:
            self._received_by_hms.append(message)
            return "sent"
        self._pending.append(message)
        return "queued (offline)"

    # inventory.py publishInventory() calls sendInventory() with current stock.
    # The caller does not need to decide whether to send now or wait.
    def sendInventory(self, inventory):
        """Send/queue an inventory mapping snapshot; return delivery-status text."""
        return self._send("inventory_update", inventory)

    def sendLowInventory(self, medication, quantity):
        """Send/queue item and quantity; return delivery-status text."""
        return self._send("low_inventory", {"item": medication, "quantity": quantity})

    def sendEvent(self, event):
        """Send/queue an event snapshot; return delivery-status text."""
        return self._send("event_log", event)

    def receiveAuthorizedIDs(self, identifiers):
        """Replace authorized IDs with a cleaned list and return it.

        Raise ConnectionError offline; ValueError for an invalid or empty collection."""
        if not self._connected:
            raise ConnectionError("Monitoring system is offline")
        if not isinstance(identifiers, (list, set, tuple)):
            raise ValueError("Identifiers must be a list or set")
        cleaned = sorted(set(str(value).strip() for value in identifiers))
        if not cleaned or any(not value for value in cleaned):
            raise ValueError("Authorized ID list must not be empty")
        self._store.saveRecord("authorized_ids", cleaned)
        return cleaned
