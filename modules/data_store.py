"""Local JSON persistence for a fictional ADC classroom simulation."""
import json
from copy import deepcopy
from pathlib import Path


class LocalDataStore:
    def __init__(self, path="adc_state.json"):
        self.path = Path(path)
        self.data = {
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
            self.data.update(saved)
        self._save()

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    def saveRecord(self, record_type, data):
        if record_type in ("events", "sessions"):
            self.data[record_type].append(deepcopy(data))
        elif record_type in ("inventory", "max_dose", "low_threshold", "authorized_ids", "demo_pins"):
            self.data[record_type] = deepcopy(data)
        else:
            raise ValueError(f"Unknown data record type: {record_type}")
        self._save()

    def getRecord(self, record_type, record_id=None):
        if record_type not in self.data:
            raise ValueError(f"Unknown data record type: {record_type}")
        result = self.data[record_type]
        if record_id is not None:
            if not isinstance(result, dict):
                raise ValueError("Individual record lookup requires a mapping")
            result = result.get(record_id)
        return deepcopy(result)
