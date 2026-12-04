"""Local JSON persistence for a fictional ADC classroom simulation."""
import json
from copy import deepcopy
from pathlib import Path


# This module saves and loads cabinet data in a local JSON file.
# Other modules call saveRecord() and getRecord() without opening the file.
class LocalDataStore:
    """Owns JSON serialization, file replacement, and stored-object ownership.

    Logical record names form the storage contract; serialization details stay
    here. Copies on input and output prevent shared mutable records.
    """

    def __init__(self, path="adc_state.json", ordered_items=False):
        self.path = Path(path)
        # The stored records are kept in _data; callers receive copies.
        # Change max_dose or low_threshold here to change the starting item limits.
        # An existing saved file overrides these starting values.
        self._data = {
            "inventory": {"ITEM-A": 12, "ITEM-B": 8},
            "max_dose": {"ITEM-A": 2, "ITEM-B": 3},
            "low_threshold": {"ITEM-A": 3, "ITEM-B": 2},
            "authorized_ids": ["N001", "N002"],
            "demo_pins": {"N001": "1234", "N002": "4321"},
            "events": [],
            "sessions": [],
            "transport": {"pending": [], "acknowledged": []},
            "fault_state": {},
            "pending_dispense": None,
            "completed_dispenses": [],
            "metadata": {}, "configuration": {}, "schedules": [], "status_requests": [], "status_responses": {},
        }
        if self.path.exists():
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                raise ValueError("The saved ADC state must be a JSON object")
            self._data.update(saved)
        if ordered_items:
            self.migrateItemIDs()
        self._save()

    # The file-writing details are hidden here. To replace JSON storage,
    # start with this method and the file-loading code in __init__().
    def _save(self):
        """Serialize state to a sibling temporary file, then replace the saved file.

        Create parent directories as needed; filesystem errors propagate."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    # event_logger.py recordEvent() calls saveRecord("events", entry).
    # Events and sessions are added to their lists; other records are replaced.
    def saveRecord(self, record_type, data):
        """Copy and persist data; append events/sessions, replace other known records.

        Return None. Unknown record types raise ValueError; filesystem errors propagate."""
        previous = deepcopy(self._data)
        if record_type in ("events", "sessions"):
            self._data[record_type].append(deepcopy(data))
        elif record_type in ("inventory", "max_dose", "low_threshold", "authorized_ids", "demo_pins", "transport", "fault_state", "pending_dispense", "metadata", "configuration", "schedules", "status_requests", "status_responses"):
            self._data[record_type] = deepcopy(data)
        else:
            raise ValueError(f"Unknown data record type: {record_type}")
        try:
            self._save()
        except Exception:
            self._data = previous
            raise

    def migrateItemIDs(self):
        """Migrate live item references atomically; preserve original audit/outbox payloads."""
        import re, shutil
        inventory=self._data['inventory']
        used={key for key in inventory if re.fullmatch(r'Item[0-9]{2,}',key)}
        mapping={};number=0
        for key in inventory:
            if key in used: mapping[key]=key;continue
            while f'Item{number:02}' in used:number+=1
            mapping[key]=f'Item{number:02}';used.add(mapping[key]);number+=1
        if all(old==new for old,new in mapping.items()):return {}
        previous=deepcopy(self._data)
        backup=self.path.with_name(self.path.name+'.pre-item-ids.bak')
        if self.path.exists() and not backup.exists():shutil.copy2(self.path,backup)
        try:
            for field in ('inventory','max_dose','low_threshold'):
                self._data[field]={mapping.get(key,key):value for key,value in self._data[field].items()}
            metadata=self._data['metadata'];updated={}
            for key,value in metadata.items():
                if key in mapping:
                    value=deepcopy(value)
                    if value.get('name',key)==key:value['name']=mapping[key]
                updated[mapping.get(key,key)]=value
            self._data['metadata']=updated
            for key,new in mapping.items():self._data['metadata'].setdefault(new,{}).setdefault('name',new)
            pending=self._data.get('pending_dispense')
            if pending:pending['item']=mapping.get(pending['item'],pending['item'])
            for schedule in self._data.get('schedules',[]):
                schedule['item']=mapping.get(schedule.get('item'),schedule.get('item'))
            self._data['configuration']['item_id_migration']=mapping
            self._save()
        except Exception:
            self._data=previous
            raise
        return mapping

    def updateInventoryConfiguration(self, inventory, metadata, maximum, thresholds):
        previous = deepcopy(self._data)
        self._data.update(inventory=deepcopy(inventory),metadata=deepcopy(metadata),max_dose=deepcopy(maximum),low_threshold=deepcopy(thresholds))
        try: self._save()
        except Exception:
            self._data=previous
            raise

    def commitDispense(self, item, removed, transaction_id, event, keep_pending=False):
        """Atomically commit stock, audit event and transaction completion exactly once."""
        if transaction_id in self._data["completed_dispenses"]:
            return self._data["inventory"][item]
        if type(removed) is not int or removed < 0 or removed > self._data["inventory"][item]:
            raise ValueError("Invalid removal quantity")
        previous = deepcopy(self._data)
        self._data["inventory"][item] -= removed
        self._data["events"].append(deepcopy(event))
        self._data["pending_dispense"] = dict(self._data["pending_dispense"], dispensed=True, removed=removed) if keep_pending else None
        self._data["completed_dispenses"].append(transaction_id)
        try:
            self._save()
        except Exception:
            self._data = previous
            raise
        return self._data["inventory"][item]

    # This returns a copy, including any lists or dictionaries inside it.
    # Callers must use saveRecord() to change the saved data.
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
