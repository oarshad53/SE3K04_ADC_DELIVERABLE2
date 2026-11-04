"""Tracks recorded item counts and reports changes through CommunicationManager."""


class InventoryManager:
    """Owns quantity updates, item-policy lookup, and low-stock notification rules.

    Callers work with quantities and policy snapshots without knowing how those
    values map to persistence records.
    """

    def __init__(self, store, communication):
        self._store = store
        self._communication = communication

    def getItemPolicy(self, medication):
        """Return a detached policy mapping with maximum and low_threshold when configured.

        Missing settings are omitted; explicitly stored None values remain None.
        """
        # callers know policy names, not persistence record names or layout.
        policy = {}
        for field, record in (("maximum", "max_dose"), ("low_threshold", "low_threshold")):
            values = self._store.getRecord(record)
            if medication in values:
                policy[field] = values[medication]
        return policy

    def getQuantity(self, medication):
        """Return recorded quantity for medication; raise ValueError for unknown item."""
        quantity = self._store.getRecord("inventory", medication)
        if quantity is None:
            raise ValueError("Unknown medication/item")
        return quantity

    def getInventory(self):
        """Return a detached item-to-quantity mapping."""
        return self._store.getRecord("inventory")

    # The controller supplies the removal total; this module owns the stock update
    # and threshold comparison. Changing the equality boundary affects when alerts
    # are emitted, including alerts queued while the monitoring connection is offline.
    def updateQuantity(self, medication, removed):
        """Subtract a nonnegative integer removal; persist and return remaining quantity.

        Raise ValueError for invalid removal/item or insufficient stock. Send/queue
        a low-stock notification only when crossing strictly below the threshold."""
        if isinstance(removed, bool) or not isinstance(removed, int) or removed < 0:
            raise ValueError("Removed quantity must be a nonnegative integer")
        inventory = self.getInventory()
        if medication not in inventory:
            raise ValueError("Unknown medication/item")
        before = inventory[medication]
        if removed > before:
            raise ValueError("Cannot remove more than the recorded inventory")
        after = before - removed
        inventory[medication] = after
        self._store.saveRecord("inventory", inventory)
        threshold = self._store.getRecord("low_threshold", medication)
        if threshold is not None and before >= threshold and after < threshold:
            self._communication.sendLowInventory(medication, after)
        return after

    def publishInventory(self):
        """Send/queue the current inventory snapshot; return delivery-status text."""
        return self._communication.sendInventory(self.getInventory())
