import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

GENESIS_HASH = "0" * 64


def _event_hash(sequence: int, event_id: str, occurred_at: str,
                event_type: str, payload_json: str, prev_hash: str) -> str:
    canonical = json.dumps(
        {
            "sequence": sequence,
            "event_id": event_id,
            "occurred_at": occurred_at,
            "event_type": event_type,
            "payload_json": payload_json,
            "prev_hash": prev_hash,
        },
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class EventLedger:
    """SQLite append-only event ledger with a tamper-evident SHA-256 chain."""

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
                    payload_json TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL
                )
            """)
            columns = {row[1] for row in con.execute("PRAGMA table_info(events)")}
            migrated = False
            if "prev_hash" not in columns:
                con.execute("ALTER TABLE events ADD COLUMN prev_hash TEXT NOT NULL DEFAULT ''")
                migrated = True
            if "event_hash" not in columns:
                con.execute("ALTER TABLE events ADD COLUMN event_hash TEXT NOT NULL DEFAULT ''")
                migrated = True
            if migrated:
                previous = GENESIS_HASH
                rows = con.execute(
                    "SELECT sequence,event_id,occurred_at,event_type,payload_json "
                    "FROM events ORDER BY sequence"
                ).fetchall()
                for row in rows:
                    seq, event_id, occurred_at, event_type, payload_json = row
                    digest = _event_hash(seq, event_id, occurred_at, event_type,
                                         payload_json, previous)
                    con.execute(
                        "UPDATE events SET prev_hash=?,event_hash=? WHERE sequence=?",
                        (previous, digest, seq),
                    )
                    previous = digest
            con.execute("""
                CREATE TRIGGER IF NOT EXISTS events_block_update
                BEFORE UPDATE ON events
                BEGIN SELECT RAISE(ABORT, 'event ledger is immutable'); END
            """)
            con.execute("""
                CREATE TRIGGER IF NOT EXISTS events_block_delete
                BEFORE DELETE ON events
                BEGIN SELECT RAISE(ABORT, 'event ledger is immutable'); END
            """)

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.db_path, timeout=30)
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=FULL")
            con.execute("PRAGMA foreign_keys=ON")
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    @staticmethod
    def _verify_connection(con: sqlite3.Connection) -> bool:
        previous = GENESIS_HASH
        rows = con.execute(
            "SELECT sequence,event_id,occurred_at,event_type,payload_json,prev_hash,event_hash "
            "FROM events ORDER BY sequence"
        ).fetchall()
        for row in rows:
            sequence, event_id, occurred_at, event_type, payload_json, prev_hash, digest = row
            if prev_hash != previous:
                return False
            expected = _event_hash(
                sequence, event_id, occurred_at, event_type, payload_json, previous
            )
            if digest != expected:
                return False
            previous = expected
        return True

    def append(self, event_type: str, payload: dict[str, Any]) -> str:
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type is required")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a dictionary")
        body = json.dumps(
            payload, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        )
        event_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if not self._verify_connection(con):
                raise RuntimeError("event ledger integrity failure; append blocked")
            last = con.execute(
                "SELECT sequence,event_hash FROM events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            sequence = (last[0] + 1) if last else 1
            previous = last[1] if last else GENESIS_HASH
            digest = _event_hash(sequence, event_id, now, event_type, body, previous)
            con.execute(
                "INSERT INTO events(sequence,event_id,occurred_at,event_type,payload_json,prev_hash,event_hash) "
                "VALUES(?,?,?,?,?,?,?)",
                (sequence, event_id, now, event_type, body, previous, digest),
            )
        return event_id

    def append_once(self, event_type: str, payload: dict[str, Any], *,
                    idempotency_key: str) -> str:
        """Append one immutable event for a stable caller-supplied key.

        Repeating the same key and payload returns the original event ID. Reusing
        a key with different content fails closed. The deterministic UUID plus
        SQLite's immediate transaction makes this safe across processes.
        """
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type is required")
        if ":" in event_type:
            raise ValueError("event_type cannot contain ':'")
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise ValueError("idempotency_key is required")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a dictionary")
        body = json.dumps(
            payload, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        )
        event_id = str(uuid5(NAMESPACE_URL, f"bath-ledger:{event_type}:{idempotency_key}"))
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if not self._verify_connection(con):
                raise RuntimeError("event ledger integrity failure; append blocked")
            existing = con.execute(
                "SELECT event_type,payload_json FROM events WHERE event_id=?",
                (event_id,),
            ).fetchone()
            if existing is not None:
                if existing != (event_type, body):
                    raise ValueError("idempotency key was already used with different event content")
                return event_id
            last = con.execute(
                "SELECT sequence,event_hash FROM events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            sequence = (last[0] + 1) if last else 1
            previous = last[1] if last else GENESIS_HASH
            digest = _event_hash(sequence, event_id, now, event_type, body, previous)
            con.execute(
                "INSERT INTO events(sequence,event_id,occurred_at,event_type,payload_json,prev_hash,event_hash) "
                "VALUES(?,?,?,?,?,?,?)",
                (sequence, event_id, now, event_type, body, previous, digest),
            )
        return event_id

    def read_all(self) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT sequence,event_id,occurred_at,event_type,payload_json,prev_hash,event_hash "
                "FROM events ORDER BY sequence"
            ).fetchall()
        return [
            {
                "sequence": row[0], "event_id": row[1], "occurred_at": row[2],
                "event_type": row[3], "payload": json.loads(row[4]),
                "prev_hash": row[5], "event_hash": row[6],
            }
            for row in rows
        ]

    def verify_integrity(self) -> bool:
        with self._connect() as con:
            return self._verify_connection(con)
