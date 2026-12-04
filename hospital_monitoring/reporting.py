"""Report selection and exports, independent of the presentation."""

import csv
import json
from .common import partial_match, cabinet_label

SCOPES = [
    "Operational records",
    "Combined records",
    "Incidents only",
    "Alarm resolutions only",
    "Resolution attempts",
]


def select(rows, scope, cabinet="", actor="", category="", start="", end="", names=None, patient="", medication=""):
    from datetime import datetime, timezone
    def instant(value):
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        if parsed.tzinfo is None:raise ValueError('Use timezone-aware timestamps')
        return parsed.astimezone(timezone.utc)
    lower=instant(start) if start else None;upper=instant(end) if end else None
    if lower and upper and lower>=upper:raise ValueError('End must follow start')
    result = []
    for r in rows:
        if scope == "Operational records" and r["kind"] == "incident":
            continue
        if scope == "Incidents only" and r["kind"] != "incident":
            continue
        if scope == "Alarm resolutions only" and r["kind"] != "resolution":
            continue
        if scope == "Resolution attempts" and r["kind"] not in {"resolution", "alarm", "access"}:
            continue
        if cabinet and not partial_match(
            cabinet, cabinet_label(r["cabinet"], (names or {}).get(r["cabinet"], ""))
        ):
            continue
        if actor and actor not in (r["actor"] + " " + r["detail"]):
            continue
        if category and category not in r["detail"]:
            continue
        detail=json.loads(r['detail']) if isinstance(r['detail'],str) else r['detail']
        if patient and patient.casefold() not in str(detail.get('patient','')).casefold():continue
        if medication and medication.casefold() not in (str(detail.get('item',''))+' '+str(detail.get('drug_name',''))).casefold():continue
        if lower and instant(r['time']) < lower:
            continue
        if upper and instant(r["time"]) >= upper:
            continue
        result.append(r)
    return result


def summary(row):
    """One human action/change, without serialization or internal identifiers."""
    try:
        d = json.loads(row["detail"]) if isinstance(row["detail"], str) else row["detail"]
    except (ValueError, TypeError):
        return str(row["outcome"])
    if not isinstance(d, dict):
        return row["outcome"]
    kind = row["kind"]
    if kind == "low_inventory":
        payload = d.get("detail", {})
        return f"LOW INVENTORY: {payload.get('item', '?')}; remaining {payload.get('quantity', '?')}"
    if kind == "event_log":
        return d.get("event", row["outcome"])
    category = d.get("category", "Alarm")
    if kind in ("restock", "dispensing"):
        name = d.get("drug_name", d.get("item", "Drug"))
        quantity = d.get("quantity", "?")
        remaining = d.get("stock_after")
        action = f"{name}: {'added' if kind=='restock' else 'dispensed'} {quantity}"
        return action + (f"; stock {remaining}" if remaining is not None else "")
    if kind == "inventory":
        if d.get("initial"):
            return f"Initial inventory received ({d.get('item_count',0)} items)"
        changes = d.get("changes", [])
        text = []
        for change in changes:
            field = change["field"]
            if field == "last_restock":
                continue
            text.append(
                f"{change['drug_name']}: {field} {change.get('before')} → {change.get('after')}"
            )
        return (
            "; ".join(text[:2]) + (f"; +{len(text)-2} more" if len(text) > 2 else "")
            or "Restock time updated"
        )
    if kind == "resolution":
        people = " + ".join(p["id"] for p in d.get("approvals", [])) or row["actor"]
        return f"{category}: resolved by {people}; recovery verified"
    if kind == "alarm":
        return f"{category}: {row['outcome'].lower()}"
    if kind == "access":
        return (
            ("Signed in as " + d.get("role", "user"))
            if row["outcome"] == "Login"
            else d.get("reason", row["outcome"])
        )
    if kind == "request":
        return (
            "MS status response received by ADC"
            if row["outcome"] == "Receipt confirmed"
            else (
                "ADC requested MS availability" if row["outcome"] == "Succeeded" else row["outcome"]
            )
        )
    if kind == "incident":
        return d.get("reason", row["outcome"])[:180]
    return row["outcome"]


def present(rows, names=None):
    return [
        {
            **r,
            "label": cabinet_label(r["cabinet"], (names or {}).get(r["cabinet"], "")),
            "change": summary(r),
        }
        for r in rows
    ]


def export(path, rows, full=False):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        fields = ["time", "kind", "cabinet", "actor", "outcome", "change"] + (
            ["detail"] if full else []
        )
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({**r, "change": r.get("change", summary(r))})
