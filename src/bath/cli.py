import argparse
import json
import sqlite3
from pathlib import Path

from .config import Settings, load_dotenv
from .authority import SupervisorAuthority, SupervisorApprovalClient
from .supervisor import serve as serve_supervisor
from .ledger import EventLedger
from .broker import sync_pending_supervisor_outcomes
from .history import CsvCandleProvider
from .marketdata import (
    BiQuoteProvider, DataQualityGate, MarketDataError, TwelveDataMidProvider,
)


def health(settings: Settings) -> dict:
    settings.validate()
    parent = Path(settings.db_path).parent
    parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(settings.db_path) as con:
        con.execute("SELECT 1").fetchone()
    return {
        "status": "ok",
        "component": "bath-phase1b",
        "environment": settings.environment,
        "database": settings.db_path,
        "live_execution": False,
        "market_data": "biquote_candidate_twelvedata_optional_crosscheck",
    }


def marketdata_check(symbol: str) -> dict:
    snapshot = BiQuoteProvider().get_snapshot(symbol)
    return {
        "status": "ok",
        "symbol": snapshot.symbol,
        "bid": snapshot.bid,
        "ask": snapshot.ask,
        "timestamp": snapshot.timestamp.isoformat(),
        "source": snapshot.source,
        "live_execution": False,
    }


def marketdata_verify(symbol: str, pip_size: str) -> dict:
    load_dotenv()
    primary = BiQuoteProvider().get_snapshot(symbol)
    secondary = TwelveDataMidProvider.from_env().get_mid(symbol)
    report = DataQualityGate().compare(primary, secondary, pip_size=pip_size)
    return {
        "status": "verified",
        "symbol": report.symbol,
        "primary_mid": str(report.primary_mid),
        "secondary_mid": str(report.secondary_mid),
        "divergence_pips": str(report.divergence_pips),
        "timestamp_skew_seconds": report.timestamp_skew_seconds,
        "live_execution": False,
    }



def supervisor_sync(settings: Settings) -> dict:
    load_dotenv()
    ledger = EventLedger(settings.db_path)
    if not ledger.verify_integrity():
        raise RuntimeError("paper event ledger integrity failure")
    pending = [
        event for event in ledger.read_all()
        if event["event_type"] == "paper.supervisor_outcome_pending"
    ]
    if not pending:
        return {"status": "ok", "synced": 0, "pending": 0}
    client = SupervisorApprovalClient.from_env()
    synced = sync_pending_supervisor_outcomes(ledger, client)
    events = ledger.read_all()
    reported_ids = {
        event["payload"].get("report_id")
        for event in events
        if event["event_type"] == "paper.supervisor_outcome_reported"
    }
    remaining = sum(
        1 for event in events
        if event["event_type"] == "paper.supervisor_outcome_pending"
        and (event["payload"].get("report_id") or event["event_id"]) not in reported_ids
    )
    return {"status": "ok" if remaining == 0 else "pending",
            "synced": synced, "pending": remaining}


def main():
    parser = argparse.ArgumentParser(prog="bath")
    parser.add_argument(
        "command", choices=["health", "marketdata-check", "marketdata-verify", "generate-supervisor-key", "generate-agent-token", "generate-broker-token", "supervisor-serve", "supervisor-sync", "history-check"]
    )
    parser.add_argument("symbol", nargs="?")
    parser.add_argument("pip_size", nargs="?")
    parser.add_argument("--csv", dest="csv_path")
    parser.add_argument("--timeframe", default="H1")
    args = parser.parse_args()
    if args.command in {"generate-supervisor-key", "generate-agent-token", "generate-broker-token"}:
        print(SupervisorAuthority.generate_secret())
        return
    if args.command == "health":
        settings = Settings.from_env()
        print(json.dumps(health(settings), indent=2))
        return
    if args.command == "supervisor-serve":
        serve_supervisor()
        return
    if args.command == "supervisor-sync":
        settings = Settings.from_env()
        try:
            result = supervisor_sync(settings)
        except (RuntimeError, ValueError) as exc:
            print(json.dumps({"status": "error", "reason": str(exc)}, indent=2))
            raise SystemExit(2)
        print(json.dumps(result, indent=2))
        return
    if args.command == "history-check":
        if not args.symbol or not args.csv_path:
            parser.error("history-check requires SYMBOL and --csv PATH")
        try:
            series = CsvCandleProvider().load(
                args.csv_path, symbol=args.symbol, timeframe=args.timeframe
            )
        except (OSError, ValueError) as exc:
            print(json.dumps({
                "status": "invalid_dataset",
                "reason": str(exc),
                "live_execution": False,
            }, indent=2))
            raise SystemExit(2)
        print(json.dumps({
            "status": "ok",
            "symbol": series.symbol,
            "timeframe": series.timeframe,
            "candle_count": len(series.candles),
            "gap_count": series.gap_count,
            "first_open_time": series.candles[0].open_time.isoformat(),
            "last_close_time": series.candles[-1].close_time.isoformat(),
            "only_fully_closed_candles": True,
            "no_lookahead_view": True,
            "live_execution": False,
        }, indent=2))
        return
    if not args.symbol:
        parser.error(f"{args.command} requires a Forex symbol, e.g. EURUSD")
    try:
        if args.command == "marketdata-check":
            result = marketdata_check(args.symbol)
        else:
            if not args.pip_size:
                parser.error("marketdata-verify requires pip_size, e.g. 0.0001 for EURUSD")
            result = marketdata_verify(args.symbol, args.pip_size)
    except (MarketDataError, ValueError) as exc:
        print(json.dumps({
            "status": "unavailable",
            "symbol": args.symbol.upper(),
            "reason": str(exc),
            "live_execution": False,
        }, indent=2))
        raise SystemExit(2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
