"""Persistence boundary. Only this module imports sqlite3 or owns transactions."""

import json
import sqlite3
from .common import stamp, uid


class Records:
    """Public operations return detached records; SQL and connections stay private."""

    def __init__(self, path):
        self._db = sqlite3.connect(str(path))
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(
            "CREATE TABLE IF NOT EXISTS logs(id TEXT PRIMARY KEY,time TEXT,kind TEXT,cabinet TEXT,actor TEXT,outcome TEXT,detail TEXT); CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE IF NOT EXISTS daily(day TEXT PRIMARY KEY,content TEXT);"
        )
        self._db.commit()
        self._db.execute("CREATE TABLE IF NOT EXISTS received_events(id TEXT PRIMARY KEY)")
        self._db.commit()

    def record_event(self, event):
        """Commit an inbound event and receipt ID together; retries have no new effect."""
        with self._db:
            inserted = self._db.execute("INSERT OR IGNORE INTO received_events VALUES (?)", (event["id"],))
            if inserted.rowcount:
                self._append(event.get("type", "event"), event["cabinet"],
                             event.get("operator") or "ADC", "Recorded", event)
        return bool(inserted.rowcount)

    def _save(self, key, value):
        self._db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (key, json.dumps(value)))

    def _append(self, kind, cabinet, actor, outcome, detail):
        self._db.execute(
            "INSERT INTO logs VALUES (?,?,?,?,?,?,?)",
            (uid(), stamp(), kind, cabinet, actor, outcome, json.dumps(detail)),
        )

    def load_state(self, key, default):
        row = self._db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else json.loads(json.dumps(default))

    def save_states(self, states):
        with self._db:
            for key, value in states.items():
                self._save(key, value)

    def record(self, kind, cabinet, actor, outcome, detail):
        with self._db:
            self._append(kind, cabinet, actor, outcome, detail)

    def commit_alarm(self, checkpoint, kind, cabinet, actor, outcome, detail):
        """Persist alarm state and audit evidence atomically, or change neither."""
        with self._db:
            self._save("alarms", checkpoint)
            self._append(kind, cabinet, actor, outcome, detail)

    def rows(self):
        return [
            dict(zip(["id", "time", "kind", "cabinet", "actor", "outcome", "detail"], row))
            for row in self._db.execute("SELECT * FROM logs ORDER BY time DESC")
        ]

    def daily(self):
        from datetime import date, timedelta

        yesterday = date.fromisoformat(stamp()[:10]) - timedelta(days=1)
        earliest = self._db.execute("SELECT min(substr(time,1,10)) FROM logs").fetchone()[0]
        if not earliest:
            return
        day = date.fromisoformat(earliest)
        with self._db:
            entries = self.rows()
            while day <= yesterday:
                content = [row for row in entries if row["time"][:10] == day.isoformat()]
                self._db.execute(
                    "INSERT OR IGNORE INTO daily VALUES (?,?)",
                    (day.isoformat(), json.dumps(content)),
                )
                day += timedelta(days=1)

    def close(self):
        self._db.close()
