from datetime import datetime, timezone
from decimal import Decimal

import pytest

from bath.broker import PaperBroker, PaperExecutionRejected
from bath.config import Settings
from bath.forex import AccountSpec, ConversionRate, InstrumentSpec
from bath.ledger import EventLedger
from bath.marketdata import MarketMidSnapshot
from bath.models import MarketSnapshot, Side, TradeProposal

NOW = datetime.now(timezone.utc)


def instrument():
    return InstrumentSpec(
        "EURUSD", "EUR", "USD", Decimal("100000"), Decimal("0.0001"),
        Decimal("0.00001"), Decimal("0.01"), Decimal("0.01"),
    )


def quote(bid=1.0999, ask=1.1001, timestamp=NOW):
    return MarketSnapshot("EURUSD", bid, ask, timestamp, "biquote:feed")


def secondary(mid="1.1000", timestamp=NOW):
    return MarketMidSnapshot("EURUSD", Decimal(mid), timestamp, "twelvedata:mid_1min")


def proposal(proposal_id="p1", quantity=0.10):
    return TradeProposal(
        proposal_id, "trader-a", "EURUSD", Side.BUY,
        1.1001, 1.0990, quantity, NOW,
    )


def broker(tmp_path, initial_equity=10000):
    ledger = EventLedger(str(tmp_path / "paper.sqlite3"))
    settings = Settings(initial_equity=float(initial_equity))
    return PaperBroker(
        ledger=ledger, settings=settings, account=AccountSpec("USD"),
        commission_per_lot_round_turn_account="7",
        slippage_pips_per_side="0.5",
    )


def test_open_position_uses_policy_and_persists_paper_fill(tmp_path):
    instance = broker(tmp_path)
    position = instance.open_position(
        proposal=proposal(), snapshot=quote(), instrument=instrument(),
        secondary_mid=secondary(), now=NOW,
    )
    assert position.entry_price == Decimal("1.10015")
    assert position.entry_commission == Decimal("0.35")
    assert position.risk_amount > 0
    assert instance.balance == Decimal("9999.65")
    assert position.position_id in instance.positions
    assert instance.ledger.verify_integrity()
    events = instance.ledger.read_all()
    assert any(e["event_type"] == "paper.position_opened" for e in events)


def test_policy_rejection_is_audited_and_does_not_open_position(tmp_path):
    instance = broker(tmp_path)
    with pytest.raises(PaperExecutionRejected, match="supervisor_unavailable"):
        instance.open_position(
            proposal=proposal(), snapshot=quote(), instrument=instrument(),
            secondary_mid=secondary(), supervisor_available=False, now=NOW,
        )
    assert not instance.positions
    assert instance.balance == Decimal("10000.0")
    assert instance.ledger.read_all()[-1]["event_type"] == "paper.proposal_rejected"


def test_duplicate_proposal_id_is_rejected(tmp_path):
    instance = broker(tmp_path)
    instance.open_position(
        proposal=proposal(), snapshot=quote(), instrument=instrument(),
        secondary_mid=secondary(), now=NOW,
    )
    with pytest.raises(PaperExecutionRejected, match="already consumed"):
        instance.open_position(
            proposal=proposal(), snapshot=quote(), instrument=instrument(),
            secondary_mid=secondary(), now=NOW,
        )


def test_mark_to_market_calculates_equity_and_open_risk(tmp_path):
    instance = broker(tmp_path)
    position = instance.open_position(
        proposal=proposal(), snapshot=quote(), instrument=instrument(),
        secondary_mid=secondary(), now=NOW,
    )
    metrics = instance.mark_to_market(
        quotes={"EURUSD": quote(1.0998, 1.1000)},
        now=NOW,
    )
    assert metrics.balance == Decimal("9999.65")
    assert metrics.unrealized_pnl == Decimal("-4.35")
    assert metrics.equity == Decimal("9995.30")
    assert metrics.open_risk_amount == position.risk_amount
    assert metrics.open_risk_fraction > 0


def test_close_position_records_net_pnl_and_replays_balance(tmp_path):
    instance = broker(tmp_path)
    position = instance.open_position(
        proposal=proposal(), snapshot=quote(), instrument=instrument(),
        secondary_mid=secondary(), now=NOW,
    )
    result = instance.close_position(
        position_id=position.position_id,
        snapshot=quote(1.1010, 1.1012), now=NOW,
    )
    assert result.pnl_quote == Decimal("8.00000")
    assert result.entry_commission == Decimal("0.35")
    assert result.exit_commission == Decimal("0.35")
    assert result.net_trade_pnl == Decimal("7.30000")
    assert result.balance_after == Decimal("10007.30000")
    assert not instance.positions

    restored = PaperBroker(
        ledger=instance.ledger, settings=instance.settings,
        account=AccountSpec("USD"),
        commission_per_lot_round_turn_account="7",
        slippage_pips_per_side="0.5",
    )
    assert restored.balance == result.balance_after
    assert not restored.positions
    assert "p1" in restored.used_proposal_ids


def test_stop_monitor_closes_gap_through_position(tmp_path):
    instance = broker(tmp_path)
    position = instance.open_position(
        proposal=proposal(), snapshot=quote(), instrument=instrument(),
        secondary_mid=secondary(), now=NOW,
    )
    results = instance.check_stops(
        quotes={"EURUSD": quote(1.0980, 1.0982)}, now=NOW,
    )
    assert len(results) == 1
    assert results[0].fill.price == Decimal("1.09795")
    assert results[0].fill.reason == "stop_loss"
    assert position.position_id not in instance.positions


def test_restart_requires_fresh_marks_before_adding_second_position(tmp_path):
    instance = broker(tmp_path)
    instance.open_position(
        proposal=proposal("p1"), snapshot=quote(), instrument=instrument(),
        secondary_mid=secondary(), now=NOW,
    )
    restored = PaperBroker(
        ledger=instance.ledger, settings=instance.settings,
        account=AccountSpec("USD"),
        commission_per_lot_round_turn_account="7",
        slippage_pips_per_side="0.5",
    )
    with pytest.raises(PaperExecutionRejected, match="mark_to_market required"):
        restored.open_position(
            proposal=proposal("p2"), snapshot=quote(), instrument=instrument(),
            secondary_mid=secondary(), now=NOW,
        )
    restored.mark_to_market(quotes={"EURUSD": quote()}, now=NOW)
    second = restored.open_position(
        proposal=proposal("p2"), snapshot=quote(), instrument=instrument(),
        secondary_mid=secondary(), now=NOW,
    )
    assert second.position_id in restored.positions
    assert len(restored.positions) == 2


def test_ledger_account_currency_mismatch_fails_closed(tmp_path):
    instance = broker(tmp_path)
    with pytest.raises(PaperExecutionRejected, match="currency mismatch"):
        PaperBroker(
            ledger=instance.ledger, settings=instance.settings,
            account=AccountSpec("EUR"),
        )


def test_non_integral_or_non_positive_equity_is_rejected_by_metrics(tmp_path):
    instance = broker(tmp_path)
    instance._balance = Decimal("-1")
    with pytest.raises(PaperExecutionRejected, match="non-positive"):
        instance.mark_to_market(quotes={}, now=NOW)

def test_broker_public_state_views_are_read_only(tmp_path):
    instance = broker(tmp_path)
    position = instance.open_position(
        proposal=proposal(), snapshot=quote(), instrument=instrument(),
        secondary_mid=secondary(), now=NOW,
    )
    exposed = instance.positions
    exposed.clear()
    assert position.position_id in instance.positions
    with pytest.raises(AttributeError):
        instance.balance = Decimal("1")

def test_missing_secondary_source_is_audited_and_blocks_entry(tmp_path):
    instance = broker(tmp_path)
    with pytest.raises(PaperExecutionRejected, match="independent_data_source_missing"):
        instance.open_position(
            proposal=proposal(), snapshot=quote(), instrument=instrument(),
            secondary_mid=None, now=NOW,
        )
    rejected = instance.ledger.read_all()[-1]
    assert rejected["event_type"] == "paper.proposal_rejected"
    assert rejected["payload"]["secondary_source"] is None
    assert not instance.positions
