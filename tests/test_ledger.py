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
