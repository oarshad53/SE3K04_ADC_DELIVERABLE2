"""Six-category alarm lifecycle and independently authenticated approvals."""

from copy import deepcopy
from .common import FAULTS, ROLES, stamp, uid, APPROVAL_WINDOW


class Alarms:
    def __init__(self, records, clock):
        self._records = records
        self._clock = clock
        self._items = records.load_state("alarms", {})
        for a in self._items.values():
            if a["state"] != "Resolved":
                a.update(approvals=[], evidence=None, state="Active", ack=False)

    def _commit(self, a, actor, outcome, detail, kind="alarm"):
        # Memory changes occur only after the transaction succeeds.
        candidate = deepcopy(self._items)
        candidate[a["id"]] = a
        audit_detail = (
            {**detail, "category": a["category"]}
            if isinstance(detail, dict)
            else {"category": a["category"], "approvals": detail}
        )
        self._records.commit_alarm(candidate, kind, a["cabinet"], actor, outcome, audit_detail)
        self._items = candidate

    def raise_alarm(self, event):
        if event["category"] not in FAULTS:
            raise ValueError("Unsupported alarm category")
        key = event["cabinet"] + "|" + event["category"]
        old = self._items.get(key)
        if old and event["id"] in old.get("raise_ids", []):
            return False
        a = {
            "id": key,
            "cabinet": event["cabinet"],
            "category": event["category"],
            "occurrence": event["id"],
            "state": "Active",
            "ack": False,
            "approvals": [],
            "evidence": None,
            "raised": stamp(),
            "raise_ids": ([] if old is None else old.get("raise_ids", [])) + [event["id"]],
        }
        self._commit(a, "ADC", "Raised", event)
        return True

    def acknowledge(self, key, user):
        a = deepcopy(self._items[key])
        if a["state"] == "Resolved":
            raise ValueError("Alarm is already resolved")
        if user["role"] not in {"Administrator", "Technician", "Nurse"}:
            raise ValueError("Role cannot acknowledge alarms")
        a["ack"] = True
        if a["state"] == "Active":
            a["state"] = "Acknowledged"
        self._commit(a, user["id"], "Acknowledged", {"alarm": key, "occurrence": a["occurrence"]})

    def evidence(self, key, result):
        a = deepcopy(self._items[key])
        if a["state"] == "Resolved":
            return False
        if result["occurrence"] != a["occurrence"]:
            raise ValueError("Recovery result belongs to an older alarm occurrence")
        if not all(result["checks"].get(k) is True for k in FAULTS[a["category"]][1]):
            a.update(evidence=None, approvals=[], state="Acknowledged" if a["ack"] else "Active")
            self._commit(a, "ADC", "Recovery failed", result)
            return False
        a["evidence"] = {"result": result, "verified_at": self._clock()}
        if a["category"].startswith("Minor"):
            self._resolve(a, "System")
            return True
        if not a["ack"]:
            raise ValueError("Acknowledge the alarm first")
        a["state"] = "Awaiting second approval" if a["approvals"] else "Awaiting approval"
        self._commit(a, "ADC", "Recovery verified", result)
        return True

    def approve(self, key, user, final_result):
        a = deepcopy(self._items[key])
        if a["state"] == "Resolved":
            raise ValueError("Already resolved")
        if not a["ack"]:
            raise ValueError("Acknowledge first")
        if user["role"] not in ROLES.get(a["category"], set()):
            raise ValueError("This role cannot resolve this category")
        if not a["evidence"] or self._clock() - a["evidence"]["verified_at"] >= APPROVAL_WINDOW:
            raise ValueError("Recovery evidence expired; check again")
        if final_result["occurrence"] != a["occurrence"] or not all(
            final_result["checks"].get(k) is True for k in FAULTS[a["category"]][1]
        ):
            self.invalidate(key, "Recovery check failed before approval")
            raise ValueError("Fault is not fixed; approvals reset")
        if any(
            p["id"] == user["id"] or (a["category"] == "Critical" and p["role"] == user["role"])
            for p in a["approvals"]
        ):
            raise ValueError("Critical requires a different person with the other role")
        a["approvals"].append({**user, "time": stamp()})
        a["evidence"] = {"result": final_result, "verified_at": self._clock()}
        if a["category"] == "Critical" and len(a["approvals"]) < 2:
            a["state"] = "Awaiting second approval"
            self._commit(a, user["id"], "First approval", a["approvals"])
            return False
        self._resolve(a, user["id"])
        return True

    def _resolve(self, a, actor):
        a = deepcopy(a)
        a["state"] = "Resolved"
        a["resolved"] = stamp()
        a["resolution_id"] = uid()
        evidence = {
            key: deepcopy(a[key])
            for key in (
                "id",
                "cabinet",
                "category",
                "occurrence",
                "ack",
                "approvals",
                "raised",
                "resolved",
                "resolution_id",
            )
        }
        evidence["mode"] = "automatic" if actor == "System" else "manual"
        evidence["evidence"] = deepcopy(a["evidence"]["result"])
        self._commit(a, actor, "Resolved", evidence, "resolution")

    def invalidate(self, key, reason):
        a = deepcopy(self._items[key])
        if a["state"] == "Resolved" or (not a["approvals"] and not a["evidence"]):
            return
        a.update(approvals=[], evidence=None, state="Acknowledged" if a["ack"] else "Active")
        self._commit(
            a, "System", "Approvals invalidated", {"reason": reason, "occurrence": a["occurrence"]}
        )

    def snapshot(self, key=None):
        """Detached read models; no deduplication lists or internal clock values."""

        def view(a):
            return {
                k: deepcopy(a[k])
                for k in (
                    "id",
                    "cabinet",
                    "category",
                    "occurrence",
                    "state",
                    "ack",
                    "approvals",
                    "raised",
                    "resolved",
                    "resolution_id",
                )
                if k in a
            } | {"evidence": deepcopy(a["evidence"]["result"]) if a.get("evidence") else None}

        if key is not None:
            return view(self._items[key])
        return {key: view(a) for key, a in self._items.items()}

    @staticmethod
    def priority(category):
        return {
            "Critical": 0,
            "Major system": 1,
            "Major mechanical": 1,
            "Operational": 2,
            "Minor system": 3,
            "Minor mechanical": 3,
        }.get(category, 0)

    def actions(self, key, user):
        a = self._items.get(key)
        if not a or not user or a["state"] == "Resolved":
            return (False, False, False)
        role = user["role"]
        ack = not a["ack"] and role in {"Nurse", "Administrator", "Technician"}
        if a["category"].startswith("Minor") or not a["ack"] or role not in ROLES[a["category"]]:
            return ack, False, False
        if any(
            p["id"] == user["id"] or (a["category"] == "Critical" and p["role"] == role)
            for p in a["approvals"]
        ):
            return ack, False, False
        evidence = a.get("evidence")
        fresh = bool(evidence and self._clock() - evidence["verified_at"] < APPROVAL_WINDOW)
        if a["state"] == "Verifying recovery":
            return ack, False, False
        return ack, not fresh, fresh

    def begin_recovery(self, key, user):
        if not self.actions(key, user)[1]:
            raise ValueError("Recovery check is not permitted for this role or alarm state")
        a = deepcopy(self._items[key])
        a["state"] = "Verifying recovery"
        self._commit(
            a,
            user["id"],
            "Recovery requested",
            {"alarm": key, "occurrence": a["occurrence"], "category": a["category"]},
        )
        return self.snapshot(key)

    def validate_approver(self, key, user):
        if not self.actions(key, user)[2]:
            raise ValueError(
                "Approval is not permitted, already supplied, or recovery evidence has expired"
            )

    def recovery_failed(self, key, reason):
        a = deepcopy(self._items[key])
        if a["state"] == "Resolved":
            return
        a.update(evidence=None, approvals=[], state="Acknowledged" if a["ack"] else "Active")
        self._commit(
            a,
            "System",
            "Recovery failed",
            {"alarm": key, "category": a["category"], "reason": reason},
        )

    def expire_evidence(self):
        for key, a in list(self._items.items()):
            if (
                a.get("evidence")
                and self._clock() - a["evidence"]["verified_at"] >= APPROVAL_WINDOW
            ):
                self.invalidate(key, "Recovery evidence expired")

    def repeat_sound_required(self):
        return any(
            a["category"] == "Critical" and not a["ack"] and a["state"] != "Resolved"
            for a in self._items.values()
        )
