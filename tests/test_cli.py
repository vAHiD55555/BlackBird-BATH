from datetime import datetime, timezone

import pytest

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


def test_supervisor_sync_command_reconciles_pending_reports(tmp_path, monkeypatch, capsys):
    import sys
    from bath.ledger import EventLedger

    path = str(tmp_path / "paper.sqlite3")
    ledger = EventLedger(path)
    ledger.append("paper.supervisor_outcome_pending", {
        "report_id": "pending-1", "agent_id": "trader-a",
        "success": False, "critical": False, "reason": "test",
    })
    monkeypatch.setenv("BATH_DB_PATH", path)
    monkeypatch.setattr(cli.SupervisorApprovalClient, "from_env", lambda: object())
    monkeypatch.setattr(cli, "sync_pending_supervisor_outcomes", lambda ledger, client: 1)
    monkeypatch.setattr(sys, "argv", ["bath", "supervisor-sync"])
    cli.main()
    output = capsys.readouterr().out
    assert '"synced": 1' in output


def test_supervisor_sync_without_pending_reports_does_not_need_supervisor(tmp_path, monkeypatch, capsys):
    import sys
    monkeypatch.setenv("BATH_DB_PATH", str(tmp_path / "empty.sqlite3"))
    monkeypatch.setattr(
        cli.SupervisorApprovalClient, "from_env",
        lambda: (_ for _ in ()).throw(AssertionError("must not connect")),
    )
    monkeypatch.setattr(sys, "argv", ["bath", "supervisor-sync"])
    cli.main()
    assert '"pending": 0' in capsys.readouterr().out


def test_history_check_cli_reports_closed_bar_dataset(tmp_path, monkeypatch, capsys):
    import sys
    from datetime import datetime, timedelta, timezone

    opened = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(second=0, microsecond=0)
    path = tmp_path / "history.csv"
    path.write_text(
        "timestamp,open,high,low,close,volume\n"
        f"{opened.isoformat()},1.1000,1.1010,1.0990,1.1005,100\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys, "argv",
        ["bath", "history-check", "EURUSD", "--csv", str(path), "--timeframe", "H1"],
    )
    cli.main()
    output = capsys.readouterr().out
    assert '"candle_count": 1' in output
    assert '"live_execution": false' in output


def test_history_check_cli_rejects_missing_csv(tmp_path, monkeypatch, capsys):
    import sys
    monkeypatch.setattr(
        sys, "argv",
        ["bath", "history-check", "EURUSD", "--csv", str(tmp_path / "missing.csv")],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert '"invalid_dataset"' in capsys.readouterr().out


def test_backtest_cli_runs_research_baseline_without_live_execution(tmp_path, monkeypatch, capsys):
    import sys
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    rows = ["timestamp,open,high,low,close,volume"]
    for index in range(25):
        opened = now - timedelta(hours=25 - index)
        rows.append(
            f"{opened.isoformat()},1.1000,1.1001,1.0999,1.1000,100"
        )
    path = tmp_path / "flat.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv",
        ["bath", "backtest", "EURUSD", "--csv", str(path),
         "--timeframe", "H1", "--price-type", "mid", "--fast", "2", "--slow", "3"],
    )
    cli.main()
    output = capsys.readouterr().out
    assert '"trade_count": 0' in output
    assert '"research_only": true' in output
    assert '"live_execution": false' in output


def test_backtest_cli_aggregates_bid_ask_ticks_before_research(tmp_path, monkeypatch, capsys):
    import sys
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(hours=5)
    rows = ["timestamp,askPrice,bidPrice,askVolume,bidVolume"]
    for index in range(5):
        tick_time = start + timedelta(hours=index)
        rows.append(
            f"{int(tick_time.timestamp()*1000)},1.1002,1.1000,1,1"
        )
    path = tmp_path / "ticks.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv",
        ["bath", "backtest", "EURUSD", "--ticks", str(path),
         "--timeframe", "H1", "--fast", "2", "--slow", "3"],
    )
    cli.main()
    output = capsys.readouterr().out
    assert '"price_type": "mid"' in output
    assert '"bar_count": 5' in output
    assert '"trade_count": 0' in output


def test_marketdata_verify_cli_keeps_legacy_positional_pip_size(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(
        cli, "marketdata_verify",
        lambda symbol, pip_size: {
            "status": "verified", "symbol": symbol, "pip_size": pip_size,
            "live_execution": False,
        },
    )
    monkeypatch.setattr(
        sys, "argv", ["bath", "marketdata-verify", "EURUSD", "0.0001"]
    )
    cli.main()
    assert '"pip_size": "0.0001"' in capsys.readouterr().out


def test_history_import_and_backtest_reuse_immutable_dataset_id(tmp_path, monkeypatch, capsys):
    import json
    import sys
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    rows = ["timestamp,open,high,low,close,volume"]
    for index in range(25):
        opened = now - timedelta(hours=25 - index)
        rows.append(f"{opened.isoformat()},1.1000,1.1001,1.0999,1.1000,100")
    csv_path = tmp_path / "flat.csv"
    csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    store_path = str(tmp_path / "history.sqlite3")

    monkeypatch.setattr(
        sys, "argv",
        ["bath", "history-import", "EURUSD", "--csv", str(csv_path),
         "--timeframe", "H1", "--price-type", "mid", "--store", store_path],
    )
    cli.main()
    imported = json.loads(capsys.readouterr().out)
    dataset_id = imported["dataset_id"]
    assert imported["bar_count"] == 25

    monkeypatch.setattr(
        sys, "argv",
        ["bath", "backtest", "EURUSD", "--dataset-id", dataset_id,
         "--store", store_path, "--fast", "2", "--slow", "3"],
    )
    cli.main()
    result = json.loads(capsys.readouterr().out)
    assert result["dataset_id"] == dataset_id
    assert result["trade_count"] == 0
    assert result["live_execution"] is False


def test_backtest_cli_rejects_unknown_dataset_id_cleanly(tmp_path, monkeypatch, capsys):
    import sys
    monkeypatch.setattr(
        sys, "argv",
        ["bath", "backtest", "EURUSD", "--dataset-id", "missing",
         "--store", str(tmp_path / "history.sqlite3")],
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert '"invalid_backtest_input"' in capsys.readouterr().out


def test_walk_forward_cli_reports_purged_fold_results(tmp_path, monkeypatch, capsys):
    import json
    import sys
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    rows = ["timestamp,open,high,low,close,volume"]
    for index in range(100):
        opened = now - timedelta(hours=100 - index)
        rows.append(f"{opened.isoformat()},1.1000,1.1001,1.0999,1.1000,100")
    path = tmp_path / "walk-forward.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv",
        ["bath", "walk-forward", "EURUSD", "--csv", str(path),
         "--timeframe", "H1", "--price-type", "mid",
         "--train-bars", "20", "--test-bars", "10",
         "--purge-bars", "5", "--step-bars", "10",
         "--fast", "2", "--slow", "3"],
    )
    cli.main()
    result = json.loads(capsys.readouterr().out)
    assert result["fold_count"] == 7
    assert result["total_trades"] == 0
    assert result["total_spread_cost"] == "0"
    assert "commission" in result["folds"][0]
    assert result["folds"][0]["test_start"] - result["folds"][0]["train_end"] == 5
    assert result["research_only"] is True
    assert result["live_execution"] is False


def test_walk_forward_cli_derives_jpy_pip_size(tmp_path, monkeypatch, capsys):
    import json
    import sys
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    rows = ["timestamp,open,high,low,close,volume"]
    for index in range(30):
        opened = now - timedelta(hours=30 - index)
        rows.append(f"{opened.isoformat()},150.000,150.010,149.990,150.000,100")
    path = tmp_path / "usdjpy.csv"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv",
        ["bath", "walk-forward", "USDJPY", "--csv", str(path),
         "--timeframe", "H1", "--price-type", "mid",
         "--train-bars", "10", "--test-bars", "5", "--purge-bars", "5",
         "--fast", "2", "--slow", "3"],
    )
    cli.main()
    result = json.loads(capsys.readouterr().out)
    assert result["pip_size"] == "0.01"
    assert result["fold_count"] == 3
