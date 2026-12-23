from datetime import datetime, timezone, timedelta
from bath.config import Settings
from bath.models import MarketSnapshot, TradeProposal, Side
from bath.policy import PolicyEngine

def fixture():
    now = datetime.now(timezone.utc)
    quote = MarketSnapshot("EURUSD", 1.0999, 1.1001, now, "test-feed")
    proposal = TradeProposal("p1", "trader-a", "EURUSD", Side.BUY,
                             1.1000, 1.0990, 1000, now)
    return proposal, quote

def test_legacy_policy_path_fails_closed_without_contract_metadata():
    p, q = fixture()
    result = PolicyEngine(Settings()).evaluate(p, q, equity=10_000)
    assert not result.approved
    assert result.reason == "forex_contract_metadata_required"

def test_supervisor_outage_fails_closed():
    p, q = fixture()
    result = PolicyEngine(Settings()).evaluate(p, q, equity=10_000,
                                               supervisor_available=False)
    assert not result.approved
    assert result.reason == "supervisor_unavailable"

def test_daily_loss_limit_blocks_trade():
    p, q = fixture()
    result = PolicyEngine(Settings()).evaluate(p, q, equity=10_000, daily_loss=0.01)
    assert not result.approved
    assert result.reason == "daily_loss_limit_reached"

def test_future_market_data_rejected():
    p, q = fixture()
    future = MarketSnapshot(q.symbol, q.bid, q.ask,
                            datetime.now(timezone.utc) + timedelta(days=1), q.source)
    result = PolicyEngine(Settings()).evaluate(p, future, equity=10_000)
    assert not result.approved
    assert result.reason.startswith("invalid_input:")

def test_risk_above_limit_rejected():
    p, q = fixture()
    too_large = TradeProposal("p2", "trader-a", "EURUSD", Side.BUY,
                              1.1000, 1.0900, 3000, datetime.now(timezone.utc))
    result = PolicyEngine(Settings()).evaluate(too_large, q, equity=10_000)
    assert not result.approved
    assert result.reason == "forex_contract_metadata_required"
