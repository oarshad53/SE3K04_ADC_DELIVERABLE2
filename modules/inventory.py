"""Tracks recorded item counts and reports changes through CommunicationManager."""


class InventoryManager:
    def __init__(self, store, communication):
        self.store = store
        self.communication = communication

    def getQuantity(self, medication):
        quantity = self.store.getRecord("inventory", medication)
        if quantity is None:
            raise ValueError("Unknown medication/item")
        return quantity

    def getInventory(self):
        return self.store.getRecord("inventory")

    def updateQuantity(self, medication, removed):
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
        self.store.saveRecord("inventory", inventory)
        threshold = self.store.getRecord("low_threshold", medication)
        if threshold is not None and before >= threshold and after < threshold:
            self.communication.sendLowInventory(medication, after)
        return after

    def publishInventory(self):
        return self.communication.sendInventory(self.getInventory())
