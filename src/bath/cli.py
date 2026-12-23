import argparse
import json
import sqlite3
from pathlib import Path

from .config import Settings
from .marketdata import BiQuoteProvider, MarketDataError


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
        "market_data": "biquote_adapter_candidate_not_live_verified",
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


def main():
    parser = argparse.ArgumentParser(prog="bath")
    parser.add_argument("command", choices=["health", "marketdata-check"])
    parser.add_argument("symbol", nargs="?")
    args = parser.parse_args()
    if args.command == "health":
        settings = Settings.from_env()
        print(json.dumps(health(settings), indent=2))
        return
    if not args.symbol:
        parser.error("marketdata-check requires a Forex symbol, e.g. EURUSD")
    try:
        result = marketdata_check(args.symbol)
    except MarketDataError as exc:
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
