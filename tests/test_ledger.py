from datetime import datetime, timezone
from bath.ledger import EventLedger

def test_events_append_and_preserve_order(tmp_path):
    ledger = EventLedger(str(tmp_path / "events.sqlite3"))
    first = ledger.append("proposal.created", {"proposal_id": "p1"})
    second = ledger.append("policy.rejected", {"reason": "test"})
    events = ledger.read_all()
    assert [e["event_id"] for e in events] == [first, second]
    assert events[0]["payload"]["proposal_id"] == "p1"

def test_nan_payload_rejected(tmp_path):
    ledger = EventLedger(str(tmp_path / "events.sqlite3"))
    try:
        ledger.append("bad", {"value": float("nan")})
        assert False, "NaN must be rejected"
    except ValueError:
        pass

import sqlite3


def test_ledger_hash_chain_verifies_and_links_events(tmp_path):
    ledger = EventLedger(str(tmp_path / "chain.sqlite3"))
    ledger.append("one", {"n": 1})
    ledger.append("two", {"n": 2})
    events = ledger.read_all()
    assert ledger.verify_integrity()
    assert events[0]["prev_hash"] == "0" * 64
    assert events[1]["prev_hash"] == events[0]["event_hash"]


def test_sqlite_update_and_delete_are_blocked(tmp_path):
    path = str(tmp_path / "immutable.sqlite3")
    ledger = EventLedger(path)
    event_id = ledger.append("safe", {"ok": True})
    with sqlite3.connect(path) as con:
        try:
            con.execute("UPDATE events SET event_type='tampered' WHERE event_id=?", (event_id,))
            assert False, "UPDATE must be blocked"
        except sqlite3.IntegrityError:
            pass
        try:
            con.execute("DELETE FROM events WHERE event_id=?", (event_id,))
            assert False, "DELETE must be blocked"
        except sqlite3.IntegrityError:
            pass
    assert ledger.verify_integrity()


def test_hash_chain_detects_tampering_if_triggers_are_removed(tmp_path):
    path = str(tmp_path / "tamper.sqlite3")
    ledger = EventLedger(path)
    event_id = ledger.append("original", {"value": 1})
    with sqlite3.connect(path) as con:
        con.execute("DROP TRIGGER events_block_update")
        con.execute("UPDATE events SET payload_json=? WHERE event_id=?", ('{"value":2}', event_id))
    assert not ledger.verify_integrity()


def test_legacy_ledger_schema_is_migrated(tmp_path):
    path = str(tmp_path / "legacy.sqlite3")
    with sqlite3.connect(path) as con:
        con.execute("""
            CREATE TABLE events (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL UNIQUE,
                occurred_at TEXT NOT NULL,
                event_type TEXT NOT NULL,
                payload_json TEXT NOT NULL
            )
        """)
        con.execute(
            "INSERT INTO events(event_id,occurred_at,event_type,payload_json) VALUES(?,?,?,?)",
            ("old-event", datetime.now(timezone.utc).isoformat(), "legacy", '{"ok":true}'),
        )
    ledger = EventLedger(path)
    assert ledger.verify_integrity()
    assert ledger.read_all()[0]["event_id"] == "old-event"

def test_append_is_blocked_after_tampering(tmp_path):
    path = str(tmp_path / "blocked.sqlite3")
    ledger = EventLedger(path)
    event_id = ledger.append("original", {"value": 1})
    with sqlite3.connect(path) as con:
        con.execute("DROP TRIGGER events_block_update")
        con.execute("UPDATE events SET payload_json=? WHERE event_id=?",
                    ('{"value":2}', event_id))
    try:
        ledger.append("next", {"value": 3})
        assert False, "append must fail after chain corruption"
    except RuntimeError as exc:
        assert "integrity failure" in str(exc)
