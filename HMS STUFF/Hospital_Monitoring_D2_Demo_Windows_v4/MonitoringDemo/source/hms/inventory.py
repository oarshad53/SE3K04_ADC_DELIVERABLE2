"""Virtual inventory policy: stable IDs, display names and additive restocking."""

from copy import deepcopy
from .common import stamp


def initial_items():
    return {
        f"drug-{i:03}": {
            "name": f"Unnamed drug {i}",
            "quantity": 0,
            "last_restock": None,
            "restock_amount": 20,
        }
        for i in range(1, 6)
    }


def normalize_items(items):
    result = {}
    for key, value in items.items():
        if isinstance(value, dict):
            quantity = value.get("quantity")
            if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
                raise ValueError("Inventory quantity must be a nonnegative integer")
            name = value.get("name", key)
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Drug name is required")
            result[key] = {
                "name": name,
                "quantity": quantity,
                "last_restock": value.get("last_restock"),
                "restock_amount": value.get("restock_amount", 20),
            }
        else:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("Inventory quantity must be a nonnegative integer")
            result[key] = {
                "name": key,
                "quantity": value,
                "last_restock": None,
                "restock_amount": 20,
            }
    return result


def positive_integer(value):
    if isinstance(value, bool):
        raise ValueError("Enter a positive whole number")
    if isinstance(value, str):
        if not value.strip().isdigit():
            raise ValueError("Enter a positive whole number")
        value = int(value.strip())
    if not isinstance(value, int) or value <= 0:
        raise ValueError("Enter a positive whole number")
    return value


def rename(items, item_id, name):
    name = name.strip()
    if not name or len(name) > 50 or any(ord(c) < 32 for c in name):
        raise ValueError("Use a drug name of 1 to 50 characters without control characters")
    items[item_id]["name"] = name


def add(items):
    number = 1
    while f"drug-{number:03}" in items:
        number += 1
    key = f"drug-{number:03}"
    items[key] = {
        "name": f"Unnamed drug {number}",
        "quantity": 0,
        "last_restock": None,
        "restock_amount": 20,
    }
    return key


def restock(items, item_id):
    item = items[item_id]
    amount = positive_integer(item["restock_amount"])
    item["quantity"] += amount
    item["last_restock"] = stamp()
    return amount


def dispense(items, item_id, amount):
    amount = positive_integer(amount)
    item = items[item_id]
    if amount > item["quantity"]:
        raise ValueError("Cannot dispense more than the available stock")
    item["quantity"] -= amount
    return amount


class InventoryBook:
    """Owns item representation. Callers exchange detached wire/view records."""

    def __init__(self, items=None):
        self._items = normalize_items(items if items is not None else initial_items())

    def snapshot(self):
        return deepcopy(self._items)

    def clone(self):
        return InventoryBook(self.snapshot())

    def apply(self, operation, item_id=None, value=None):
        candidate = self.snapshot()
        event = None
        if operation == "add":
            item_id = add(candidate)
        elif operation == "rename":
            rename(candidate, item_id, value)
        elif operation == "amount":
            candidate[item_id]["restock_amount"] = positive_integer(value)
        elif operation == "restock":
            count = restock(candidate, item_id)
            event = {
                "type": "restock",
                "quantity": count,
                "stock_after": candidate[item_id]["quantity"],
                "restocked_at": candidate[item_id]["last_restock"],
            }
        elif operation == "dispense":
            count = dispense(candidate, item_id, value)
            event = {
                "type": "dispensing",
                "quantity": count,
                "stock_after": candidate[item_id]["quantity"],
                "operator": "N001",
                "patient": "DEMO-P001",
                "session_id": None,
            }
        else:
            raise ValueError("Unsupported inventory operation")
        self._items = candidate
        return item_id, event
