import argparse
import json
import sqlite3
from pathlib import Path
from decimal import Decimal, InvalidOperation

from .config import Settings, load_dotenv
from .authority import SupervisorAuthority, SupervisorApprovalClient
from .supervisor import serve as serve_supervisor
from .ledger import EventLedger
from .broker import sync_pending_supervisor_outcomes
from .history import CsvCandleProvider, DukascopyTickCsvProvider
from .history_store import CandleStore
from .research import BacktestConfig, BacktestEngine, SmaCrossStrategy, WalkForwardEvaluator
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
        "command", choices=["health", "marketdata-check", "marketdata-verify", "generate-supervisor-key", "generate-agent-token", "generate-broker-token", "supervisor-serve", "supervisor-sync", "history-check", "backtest", "history-import", "walk-forward"]
    )
    parser.add_argument("symbol", nargs="?")
    parser.add_argument("verify_pip_size", nargs="?")
    parser.add_argument("--csv", dest="csv_path")
    parser.add_argument("--ticks", dest="tick_csv_path")
    parser.add_argument("--pip-size")
    parser.add_argument("--store", dest="store_path", default="data/history.sqlite3")
    parser.add_argument("--dataset-id")
    parser.add_argument("--timeframe", default="H1")
    parser.add_argument("--price-type", choices=["unknown", "mid", "bid", "ask"], default="unknown")
    parser.add_argument("--fast", type=int, default=5)
    parser.add_argument("--slow", type=int, default=20)
    parser.add_argument("--stop-pips", default="20")
    parser.add_argument("--initial-equity", default="10000")
    parser.add_argument("--risk-per-trade", default="0.0025")
    parser.add_argument("--spread-pips", default="1.2")
    parser.add_argument("--slippage-pips-per-side", default="0.5")
    parser.add_argument("--commission-per-lot", default="7")
    parser.add_argument("--train-bars", type=int, default=500)
    parser.add_argument("--test-bars", type=int, default=100)
    parser.add_argument("--purge-bars", type=int, default=20)
    parser.add_argument("--step-bars", type=int)
    args = parser.parse_args()
    normalized_symbol = (args.symbol or "").strip().upper().replace("/", "")
    pip_size = args.pip_size or (
        "0.01" if len(normalized_symbol) == 6 and normalized_symbol.endswith("JPY")
        else "0.0001"
    )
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
    if args.command == "history-import":
        source_count = sum(bool(value) for value in (args.csv_path, args.tick_csv_path))
        if not args.symbol or source_count != 1:
            parser.error("history-import requires SYMBOL and exactly one of --csv or --ticks")
        try:
            if args.tick_csv_path:
                series = DukascopyTickCsvProvider().load_candles(
                    args.tick_csv_path, symbol=args.symbol,
                    timeframe=args.timeframe, pip_size=pip_size,
                )
            else:
                series = CsvCandleProvider().load(
                    args.csv_path, symbol=args.symbol, timeframe=args.timeframe,
                    price_type=args.price_type,
                )
            info = CandleStore(args.store_path).import_series(series)
        except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError) as exc:
            print(json.dumps({
                "status": "invalid_dataset",
                "reason": str(exc),
                "live_execution": False,
            }, indent=2))
            raise SystemExit(2)
        print(json.dumps({
            "status": "imported",
            "dataset_id": info.dataset_id,
            "symbol": info.symbol,
            "timeframe": info.timeframe,
            "price_type": info.price_type,
            "source": info.source,
            "bar_count": info.bar_count,
            "gap_count": info.gap_count,
            "first_open_time": info.first_open_time,
            "last_close_time": info.last_close_time,
            "store": args.store_path,
            "live_execution": False,
        }, indent=2))
        return
    if args.command == "walk-forward":
        source_count = sum(bool(value) for value in (
            args.csv_path, args.tick_csv_path, args.dataset_id
        ))
        if not args.symbol or source_count != 1:
            parser.error("walk-forward requires SYMBOL and exactly one of --csv, --ticks or --dataset-id")
        try:
            if args.dataset_id:
                series = CandleStore(args.store_path).load_series(args.dataset_id)
                if series.symbol != args.symbol.strip().upper():
                    raise ValueError("dataset symbol does not match requested symbol")
            elif args.tick_csv_path:
                series = DukascopyTickCsvProvider().load_candles(
                    args.tick_csv_path, symbol=args.symbol,
                    timeframe=args.timeframe, pip_size=pip_size,
                )
            else:
                series = CsvCandleProvider().load(
                    args.csv_path, symbol=args.symbol, timeframe=args.timeframe,
                    price_type=args.price_type,
                )
            strategy_factory = lambda training: SmaCrossStrategy(
                fast_period=args.fast, slow_period=args.slow,
                stop_distance_pips=args.stop_pips, pip_size=pip_size,
            )
            config = BacktestConfig(
                initial_equity=Decimal(args.initial_equity),
                risk_per_trade=Decimal(args.risk_per_trade),
                pip_size=Decimal(pip_size),
                spread_pips=Decimal(args.spread_pips),
                slippage_pips_per_side=Decimal(args.slippage_pips_per_side),
                commission_per_lot_round_turn=Decimal(args.commission_per_lot),
            )
            report = WalkForwardEvaluator(config).evaluate(
                series, strategy_factory,
                train_bars=args.train_bars,
                test_bars=args.test_bars,
                purge_bars=args.purge_bars,
                step_bars=args.step_bars,
            )
        except (OSError, ValueError, InvalidOperation, KeyError, RuntimeError, sqlite3.DatabaseError) as exc:
            print(json.dumps({
                "status": "invalid_walk_forward_input",
                "reason": str(exc),
                "research_only": True,
                "live_execution": False,
            }, indent=2))
            raise SystemExit(2)
        print(json.dumps({
            "status": "ok",
            "strategy": "sma-crossover-baseline",
            "symbol": series.symbol,
            "timeframe": series.timeframe,
            "source": series.source,
            "pip_size": pip_size,
            "dataset_id": args.dataset_id,
            "fold_count": len(report.folds),
            "total_trades": report.total_trades,
            "total_gross_pnl": str(report.total_gross_pnl),
            "total_spread_cost": str(report.total_spread_cost),
            "total_slippage_cost": str(report.total_slippage_cost),
            "total_commission": str(report.total_commission),
            "total_net_pnl": str(report.total_net_pnl),
            "profitable_folds": report.profitable_folds,
            "mean_fold_return": str(report.mean_fold_return),
            "worst_fold_drawdown": str(report.worst_fold_drawdown),
            "no_trade_baseline_net_pnl": "0",
            "folds": [
                {
                    "train_start": item.fold.train_start,
                    "train_end": item.fold.train_end,
                    "test_start": item.fold.test_start,
                    "test_end": item.fold.test_end,
                    "training_bars": item.training_bar_count,
                    "test_bars": item.test_bar_count,
                    "trades": len(item.result.trades),
                    "gross_pnl": str(item.result.gross_pnl),
                    "spread_cost": str(item.result.spread_cost),
                    "slippage_cost": str(item.result.slippage_cost),
                    "commission": str(item.result.commission),
                    "net_pnl": str(item.result.net_pnl),
                    "return_fraction": str(item.result.total_return_fraction),
                    "max_drawdown_fraction": str(item.result.max_drawdown_fraction),
                }
                for item in report.folds
            ],
            "research_only": True,
            "live_execution": False,
        }, indent=2))
        return
    if args.command == "backtest":
        source_count = sum(bool(value) for value in (
            args.csv_path, args.tick_csv_path, args.dataset_id
        ))
        if not args.symbol or source_count != 1:
            parser.error("backtest requires SYMBOL and exactly one of --csv, --ticks or --dataset-id")
        try:
            if args.dataset_id:
                series = CandleStore(args.store_path).load_series(args.dataset_id)
                if series.symbol != args.symbol.strip().upper():
                    raise ValueError("dataset symbol does not match requested symbol")
            elif args.tick_csv_path:
                series = DukascopyTickCsvProvider().load_candles(
                    args.tick_csv_path, symbol=args.symbol,
                    timeframe=args.timeframe, pip_size=pip_size,
                )
            else:
                series = CsvCandleProvider().load(
                    args.csv_path, symbol=args.symbol, timeframe=args.timeframe,
                    price_type=args.price_type,
                )
            strategy = SmaCrossStrategy(
                fast_period=args.fast,
                slow_period=args.slow,
                stop_distance_pips=args.stop_pips,
                pip_size=pip_size,
            )
            config = BacktestConfig(
                initial_equity=Decimal(args.initial_equity),
                risk_per_trade=Decimal(args.risk_per_trade),
                pip_size=Decimal(pip_size),
                spread_pips=Decimal(args.spread_pips),
                slippage_pips_per_side=Decimal(args.slippage_pips_per_side),
                commission_per_lot_round_turn=Decimal(args.commission_per_lot),
            )
            result = BacktestEngine(config).run(series, strategy)
        except (OSError, ValueError, InvalidOperation, KeyError, RuntimeError, sqlite3.DatabaseError) as exc:
            print(json.dumps({
                "status": "invalid_backtest_input",
                "reason": str(exc),
                "research_only": True,
                "live_execution": False,
            }, indent=2))
            raise SystemExit(2)
        print(json.dumps({
            "status": "ok",
            "strategy": result.strategy,
            "symbol": series.symbol,
            "timeframe": series.timeframe,
            "price_type": series.price_type,
            "pip_size": pip_size,
            "source": series.source,
            "dataset_id": args.dataset_id,
            "bar_count": len(series.candles),
            "gap_count": series.gap_count,
            "trade_count": len(result.trades),
            "initial_equity": str(result.initial_equity),
            "ending_equity": str(result.ending_equity),
            "gross_pnl": str(result.gross_pnl),
            "spread_cost": str(result.spread_cost),
            "slippage_cost": str(result.slippage_cost),
            "commission": str(result.commission),
            "net_pnl": str(result.net_pnl),
            "total_return_fraction": str(result.total_return_fraction),
            "max_drawdown_fraction": str(result.max_drawdown_fraction),
            "win_rate": str(result.win_rate),
            "profit_factor": str(result.profit_factor) if result.profit_factor is not None else None,
            "research_only": True,
            "live_execution": False,
        }, indent=2))
        return
    if args.command == "history-check":
        if not args.symbol or not args.csv_path:
            parser.error("history-check requires SYMBOL and --csv PATH")
        try:
            series = CsvCandleProvider().load(
                args.csv_path, symbol=args.symbol, timeframe=args.timeframe,
                price_type=args.price_type,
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
            "price_type": series.price_type,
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
            if not args.verify_pip_size:
                parser.error("marketdata-verify requires pip_size, e.g. 0.0001 for EURUSD")
            result = marketdata_verify(args.symbol, args.verify_pip_size)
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
