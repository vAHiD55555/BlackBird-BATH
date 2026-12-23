# Phase 5 — Research backtester

## Implemented
- Provider-neutral strategy protocol receives only closed candle history.
- Signals are generated at a candle close and executed at the next candle open.
- One open position at a time; risk-based lot sizing is rounded down to the configured lot step.
- Side-aware entry/exit prices include half-spread and adverse slippage on each side.
- Round-turn commission, spread and slippage are separately reported.
- Stop-loss gap-through handling fills at the adverse bar open when the market gaps beyond the stop.
- Time exits and deterministic end-of-data liquidation.
- Equity curve, net/gross PnL, costs, win rate, profit factor and maximum drawdown.
- Walk-forward fold planner supports a purge gap between training and test windows.
- SMA crossover exists only as a transparent research baseline; it is not approved for paper deployment and makes no profitability claim.

## No-lookahead boundary
- A strategy sees only bars that have fully closed.
- The signal is acted on at the next bar open, never at the same bar close.
- The current incomplete candle is excluded by the history ingestion layer.
- Stop fills use only the execution bar's OHLC and adverse gap logic.
- Walk-forward folds keep an explicit purge interval between train and test segments.

## Cost assumptions
- Default spread: 1.2 pips.
- Default slippage: 0.5 pips per side.
- Default commission: USD 7 per lot round turn.
- Risk sizing includes the configured spread, two-sided slippage and round-turn commission.
- The engine accepts only explicitly declared mid-price candles. Bid/ask-only series are rejected rather than silently misinterpreted.
- CSV data currently contains OHLC only; spread is a configurable assumption, not historical observed spread.

## Not implemented yet
- Bid/ask merge with time-varying spread reconstruction and execution on observed bid/ask sides.
- Financing/swap, rollover, margin/leverage, partial fills and liquidity impact.
- Multi-position portfolio and correlated exposure simulation.
- Parameter search with strict nested walk-forward validation.
- Strategy performance reports with confidence intervals and benchmark comparisons.
- Production historical source adapters and provenance validation.

## Next steps
1. Add a verified free historical provider adapter and provenance metadata.
2. Add real bid/ask or spread history and explicit session/DST calendars.
3. Add portfolio-level exposure, financing and margin models before multi-position simulation.
4. Run nested walk-forward and untouched out-of-sample evaluation against a no-trade baseline.
5. Keep all strategies in research-only status until independent review accepts the evidence.
