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


def test_marketdata_verify_requires_both_sources_and_returns_divergence(monkeypatch):
    from types import SimpleNamespace
    snapshot = MarketSnapshot(
        "EURUSD", 1.0999, 1.1001, datetime.now(timezone.utc), "biquote:feed"
    )
    class FakePrimary:
        def get_snapshot(self, symbol):
            assert symbol == "EURUSD"
            return snapshot
    class FakeSecondary:
        @classmethod
        def from_env(cls):
            return cls()
        def get_mid(self, symbol):
            assert symbol == "EURUSD"
            return object()
    class FakeGate:
        def compare(self, primary, secondary, *, pip_size):
            assert pip_size == "0.0001"
            return SimpleNamespace(
                symbol="EURUSD", primary_mid="1.1000", secondary_mid="1.1001",
                divergence_pips="1", timestamp_skew_seconds=1.0,
            )
    monkeypatch.setattr(cli, "BiQuoteProvider", FakePrimary)
    monkeypatch.setattr(cli, "TwelveDataMidProvider", FakeSecondary)
    monkeypatch.setattr(cli, "DataQualityGate", FakeGate)
    result = cli.marketdata_verify("EURUSD", "0.0001")
    assert result["status"] == "verified"
    assert result["live_execution"] is False


def test_generate_supervisor_key_command_prints_secret(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(cli.SupervisorAuthority, "generate_secret", lambda: "generated-test-secret")
    monkeypatch.setattr(sys, "argv", ["bath", "generate-supervisor-key"])
    cli.main()
    assert capsys.readouterr().out.strip() == "generated-test-secret"


def test_generate_agent_token_command_prints_secret(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(cli.SupervisorAuthority, "generate_secret", lambda: "generated-agent-token")
    monkeypatch.setattr(sys, "argv", ["bath", "generate-agent-token"])
    cli.main()
    assert capsys.readouterr().out.strip() == "generated-agent-token"


def test_generate_broker_token_command_prints_secret(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(cli.SupervisorAuthority, "generate_secret", lambda: "generated-broker-token")
    monkeypatch.setattr(sys, "argv", ["bath", "generate-broker-token"])
    cli.main()
    assert capsys.readouterr().out.strip() == "generated-broker-token"
