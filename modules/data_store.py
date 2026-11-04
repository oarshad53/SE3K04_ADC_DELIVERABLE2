"""Local JSON persistence for a fictional ADC classroom simulation."""
import json
from copy import deepcopy
from pathlib import Path


class LocalDataStore:
    """Owns JSON serialization, file replacement, and stored-object ownership.

    Logical record names form the storage contract; serialization details stay
    here. Copies on input and output prevent shared mutable records.
    """

    def __init__(self, path="adc_state.json"):
        self.path = Path(path)
        self._data = {
            "inventory": {"ITEM-A": 12, "ITEM-B": 8},
            "max_dose": {"ITEM-A": 2, "ITEM-B": 3},
            "low_threshold": {"ITEM-A": 3, "ITEM-B": 2},
            "authorized_ids": ["N001", "N002"],
            "demo_pins": {"N001": "1234", "N002": "4321"},
            "events": [],
            "sessions": [],
        }
        if self.path.exists():
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                raise ValueError("The saved ADC state must be a JSON object")
            self._data.update(saved)
        self._save()

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    def saveRecord(self, record_type, data):
        """Copy and persist data; append events/sessions, replace other known records.

        Return None. Unknown record types raise ValueError; filesystem errors propagate."""
        if record_type in ("events", "sessions"):
            self._data[record_type].append(deepcopy(data))
        elif record_type in ("inventory", "max_dose", "low_threshold", "authorized_ids", "demo_pins"):
            self._data[record_type] = deepcopy(data)
        else:
            raise ValueError(f"Unknown data record type: {record_type}")
        self._save()

    # Copying on both read and write prevents a caller from silently changing
    # stored records through an alias. Another storage backend can preserve these
    # operations, though existing-file migration would need separate handling.
    def getRecord(self, record_type, record_id=None):
        """Return a deep copy of a record or mapping entry (None if entry is absent).

        Unknown record types or entry lookup on a non-mapping raise ValueError."""
        if record_type not in self._data:
            raise ValueError(f"Unknown data record type: {record_type}")
        result = self._data[record_type]
        if record_id is not None:
            if not isinstance(result, dict):
                raise ValueError("Individual record lookup requires a mapping")
            result = result.get(record_id)
        return deepcopy(result)
