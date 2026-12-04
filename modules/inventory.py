"""Tracks recorded item counts and reports changes through CommunicationManager."""


# This module reads medication quantities, subtracts removed items,
# and decides when to send a low-inventory warning.
class InventoryManager:
    """Owns quantity updates, item-policy lookup, and low-stock notification rules.

    Callers work with quantities and policy snapshots without knowing how those
    values map to persistence records.
    """

    def __init__(self, store, communication):
        self._store = store
        self._communication = communication

    # This hides which stored records hold the maximum quantity and warning level.
    # To change their starting values, see max_dose and low_threshold in data_store.py.
    def getItemPolicy(self, medication):
        """Return a detached policy mapping with maximum and low_threshold when configured.

        Missing settings are omitted; explicitly stored None values remain None.
        """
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

    # Other modules get a copy of the quantities here. Editing that copy
    # does not change saved stock; updateQuantity() performs the stock update.
    def getInventory(self):
        """Return a detached item-to-quantity mapping."""
        return self._store.getRecord("inventory")

    # dispensing.py _finish_close() calls updateQuantity() after the drawer
    # closes, passing the item and the total number removed.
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
        # This sends a warning only when stock crosses from at or above the
        # threshold to BELOW it. Start here to change when warnings are sent.
        if threshold is not None and before >= threshold and after < threshold:
            self._communication.sendLowInventory(medication, after)
        return after

    # main.py end_session() calls this to send the current quantities
    # to the simulated hospital system, or queue them while offline.
    def publishInventory(self):
        """Send/queue the current inventory snapshot; return delivery-status text."""
        return self._communication.sendInventory(self.getInventory())

    def completeDispense(self, medication, removed, transaction_id, event, keep_pending=False):
        """Persist one completed dispense together with its audit record."""
        before = self.getQuantity(medication)
        after = self._store.commitDispense(medication, removed, transaction_id, event, keep_pending=True) if keep_pending else self._store.commitDispense(medication, removed, transaction_id, event)
        threshold = self._store.getRecord("low_threshold", medication)
        if threshold is not None and before >= threshold and after < threshold:
            self._communication.sendLowInventory(medication, after)
        return after
