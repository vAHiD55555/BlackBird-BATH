from datetime import datetime, timezone
from decimal import Decimal

from bath.config import Settings
from bath.forex import AccountSpec, InstrumentSpec
from bath.marketdata import MarketMidSnapshot
from bath.models import MarketSnapshot, Side, TradeProposal
from bath.policy import PolicyEngine


def secondary(symbol, mid, now):
    return MarketMidSnapshot(symbol, Decimal(mid), now, "twelvedata:mid_1min")


def eurusd_instrument():
    return InstrumentSpec(
        "EURUSD", "EUR", "USD", Decimal("100000"), Decimal("0.0001"),
        Decimal("0.00001"), Decimal("0.01"), Decimal("0.01"),
    )


def test_forex_policy_uses_contract_aware_risk_and_blocks_over_limit():
    now = datetime.now(timezone.utc)
    quote = MarketSnapshot("EURUSD", 1.0999, 1.1001, now, "biquote:feed")
    proposal = TradeProposal("p1", "trader-a", "EURUSD", Side.BUY,
                             1.1001, 1.0990, 0.10, now)
    decision = PolicyEngine(Settings()).evaluate_forex(
        proposal, quote, eurusd_instrument(), AccountSpec("USD"),
        equity=10_000, slippage_pips_per_side="0.5",
        commission_per_lot_round_turn_account="7",
        secondary_mid=secondary("EURUSD", "1.1000", now),
    )
    assert decision.approved
    assert decision.estimated_risk_amount > 0


def test_forex_policy_requires_conversion_when_account_currency_differs():
    now = datetime.now(timezone.utc)
    quote = MarketSnapshot("EURJPY", 160.00, 160.02, now, "biquote:feed")
    proposal = TradeProposal("p2", "trader-a", "EURJPY", Side.BUY,
                             160.01, 159.90, 0.10, now)
    instrument = InstrumentSpec(
        "EURJPY", "EUR", "JPY", Decimal("100000"), Decimal("0.01"),
        Decimal("0.001"), Decimal("0.01"), Decimal("0.01"),
    )
    decision = PolicyEngine(Settings()).evaluate_forex(
        proposal, quote, instrument, AccountSpec("USD"), equity=10_000,
        secondary_mid=secondary("EURJPY", "160.01", now),
    )
    assert not decision.approved
    assert decision.reason.startswith("forex_risk_invalid:")


def test_forex_policy_fails_closed_when_supervisor_unavailable():
    now = datetime.now(timezone.utc)
    quote = MarketSnapshot("EURUSD", 1.0999, 1.1001, now, "biquote:feed")
    proposal = TradeProposal("p3", "trader-a", "EURUSD", Side.BUY,
                             1.1001, 1.0990, 0.10, now)
    decision = PolicyEngine(Settings()).evaluate_forex(
        proposal, quote, eurusd_instrument(), AccountSpec("USD"),
        equity=10_000, supervisor_available=False,
    )
    assert not decision.approved
    assert decision.reason == "supervisor_unavailable"


def test_forex_policy_rejects_non_finite_equity():
    now = datetime.now(timezone.utc)
    quote = MarketSnapshot("EURUSD", 1.0999, 1.1001, now, "biquote:feed")
    proposal = TradeProposal("p4", "trader-a", "EURUSD", Side.BUY,
                             1.1001, 1.0990, 0.10, now)
    decision = PolicyEngine(Settings()).evaluate_forex(
        proposal, quote, eurusd_instrument(), AccountSpec("USD"),
        equity=float("nan"),
    )
    assert not decision.approved
    assert decision.reason == "invalid_non_finite_account_metric"


def test_forex_policy_blocks_per_trade_risk_cap():
    now = datetime.now(timezone.utc)
    quote = MarketSnapshot("EURUSD", 1.0999, 1.1001, now, "biquote:feed")
    proposal = TradeProposal("p5", "trader-a", "EURUSD", Side.BUY,
                             1.1001, 1.0990, 1.0, now)
    decision = PolicyEngine(Settings()).evaluate_forex(
        proposal, quote, eurusd_instrument(), AccountSpec("USD"),
        equity=10_000, secondary_mid=secondary("EURUSD", "1.1000", now),
    )
    assert not decision.approved
    assert decision.reason == "per_trade_risk_exceeded"


def test_forex_policy_blocks_aggregate_open_risk_cap():
    now = datetime.now(timezone.utc)
    quote = MarketSnapshot("EURUSD", 1.0999, 1.1001, now, "biquote:feed")
    proposal = TradeProposal("p6", "trader-a", "EURUSD", Side.BUY,
                             1.1001, 1.0990, 0.10, now)
    decision = PolicyEngine(Settings()).evaluate_forex(
        proposal, quote, eurusd_instrument(), AccountSpec("USD"),
        equity=10_000, current_open_risk=0.009,
        secondary_mid=secondary("EURUSD", "1.1000", now),
    )
    assert not decision.approved
    assert decision.reason == "aggregate_open_risk_exceeded"


def test_forex_policy_requires_independent_secondary_source():
    now = datetime.now(timezone.utc)
    quote = MarketSnapshot("EURUSD", 1.0999, 1.1001, now, "biquote:feed")
    proposal = TradeProposal("p7", "trader-a", "EURUSD", Side.BUY,
                             1.1001, 1.0990, 0.10, now)
    decision = PolicyEngine(Settings()).evaluate_forex(
        proposal, quote, eurusd_instrument(), AccountSpec("USD"),
        equity=10_000,
    )
    assert not decision.approved
    assert decision.reason == "independent_data_source_missing"

def test_forex_policy_rejects_divergent_secondary_market_data():
    now = datetime.now(timezone.utc)
    quote = MarketSnapshot("EURUSD", 1.0999, 1.1001, now, "biquote:feed")
    proposal = TradeProposal("p8", "trader-a", "EURUSD", Side.BUY,
                             1.1001, 1.0990, 0.10, now)
    decision = PolicyEngine(Settings()).evaluate_forex(
        proposal, quote, eurusd_instrument(), AccountSpec("USD"),
        equity=10_000, secondary_mid=secondary("EURUSD", "1.1005", now),
    )
    assert not decision.approved
    assert decision.reason.startswith("market_data_quality_rejected:")
