# Phase 5 — Research backtester

## Implemented
- Provider-neutral strategy protocol receives only closed candle history.
- Signals are generated at a candle close and executed at the next candle open.
- One open position at a time; risk-based lot sizing is rounded down to the configured lot step.
- Side-aware entry/exit prices include half-spread and adverse slippage on each side.
- If tick-derived candles contain per-bar observed spread, entry and exit costs use those values; otherwise the configured fixed spread is used.
- Round-turn commission, spread and slippage are separately reported.
- Stop-loss gap-through handling fills at the adverse bar open when the market gaps beyond the stop.
- Time exits and deterministic end-of-data liquidation.
- Equity curve, net/gross PnL, costs, win rate, profit factor and maximum drawdown.
- Walk-forward fold planner and evaluator use a purge gap between training and test windows.
- Each strategy factory receives only its fold training slice; the backtest engine starts trading at the isolated test window while exposing only bars closed up to each decision.
- The CLI reports per-fold results and a zero-return no-trade baseline; this is a basic evaluator, not nested validation or parameter optimization.
- Backtests can load an immutable content-addressed dataset ID from the SQLite history store, making repeated runs use the same normalized candle snapshot.
- SMA crossover exists only as a transparent research baseline; it is not approved for paper deployment and makes no profitability claim.

## No-lookahead boundary
- A strategy sees only bars that have fully closed.
- The signal is acted on at the next bar open, never at the same bar close.
- The current incomplete candle is excluded by the history ingestion layer.
- Stop fills use only the execution bar's mid OHLC and adverse gap logic. Exact bid/ask stop triggering at tick resolution remains future work.
- Walk-forward folds keep an explicit purge interval between train and test segments.

## Cost assumptions
- Default spread: 1.2 pips.
- Default slippage: 0.5 pips per side.
- Default commission: USD 7 per lot round turn.
- Risk sizing includes the configured spread, two-sided slippage and round-turn commission.
- The engine accepts only explicitly declared mid-price candles. Bid/ask-only candle series are rejected rather than silently misinterpreted; Dukascopy bid/ask tick files can be aggregated into mid bars with observed average spread.
- Generic mid CSV data can use a configured spread assumption; tick-derived mid bars carry an observed average spread for each bar.

## Not implemented yet
- Bid/ask merge with time-varying spread reconstruction and execution on observed bid/ask sides.
- Financing/swap, rollover, margin/leverage, partial fills and liquidity impact.
- Multi-position portfolio and correlated exposure simulation.
- Parameter search with strict nested walk-forward validation and untouched final out-of-sample evaluation.
- Strategy performance reports with confidence intervals and benchmark comparisons.
- Production historical source adapters and provenance validation.

## Next steps
1. Add a verified free historical provider adapter and provenance metadata.
2. Add real bid/ask or spread history and explicit session/DST calendars.
3. Add portfolio-level exposure, financing and margin models before multi-position simulation.
4. Extend the basic purged evaluator into nested walk-forward and untouched final out-of-sample evaluation against a no-trade baseline.
5. Keep all strategies in research-only status until independent review accepts the evidence.
