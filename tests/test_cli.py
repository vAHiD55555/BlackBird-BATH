from datetime import datetime, timezone

from bath import cli
from bath.models import MarketSnapshot


def test_marketdata_check_returns_quote_without_execution(monkeypatch):
    snapshot = MarketSnapshot(
        "EURUSD", 1.1, 1.1002, datetime.now(timezone.utc), "biquote:feed"
    )
    class FakeProvider:
        def get_snapshot(self, symbol):
            assert symbol == "EURUSD"
            return snapshot
    monkeypatch.setattr(cli, "BiQuoteProvider", FakeProvider)
    result = cli.marketdata_check("EURUSD")
    assert result["status"] == "ok"
    assert result["live_execution"] is False
    assert result["source"] == "biquote:feed"
