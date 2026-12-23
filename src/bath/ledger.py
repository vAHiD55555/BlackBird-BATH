import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

class EventLedger:
    """SQLite event ledger. Public API only appends; no update/delete methods."""
    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    occurred_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
            """)

    def _connect(self):
        con = sqlite3.connect(self.db_path)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=FULL")
        return con

    def append(self, event_type: str, payload: dict[str, Any]) -> str:
        if not event_type.strip():
            raise ValueError("event_type is required")
        event_id = str(uuid4())
        body = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as con:
            con.execute(
                "INSERT INTO events(event_id, occurred_at, event_type, payload_json) VALUES(?,?,?,?)",
                (event_id, now, event_type, body),
            )
        return event_id

    def read_all(self) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT sequence,event_id,occurred_at,event_type,payload_json FROM events ORDER BY sequence"
            ).fetchall()
        return [
            {"sequence": r[0], "event_id": r[1], "occurred_at": r[2],
             "event_type": r[3], "payload": json.loads(r[4])}
            for r in rows
        ]
