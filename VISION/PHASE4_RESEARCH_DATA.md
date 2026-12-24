# Phase 4 — Historical Forex research data

## Implemented
- Offline CSV ingestion using the Python standard library.
- Dukascopy-compatible bid/ask tick CSV aggregation into UTC mid OHLC bars.
- Observed per-bar spread retained together with the exact pip-size unit used to derive it.
- Supported initial timeframes: M1, M5, M15, M30, H1, H4 and D1.
- ISO-8601 timezone-aware timestamps and Unix epoch seconds/milliseconds normalized to UTC.
- Explicit dataset price type: unknown, mid, bid or ask; the generic importer never guesses.
- Future-dated and incomplete bars rejected/excluded.
- Duplicate timestamps, overlapping candle intervals and invalid OHLC/volume values rejected.
- Gaps reported, not silently filled; weekend/session gaps are not automatically treated as corruption.
- Strategy visibility is time-bounded to fully closed candles.
- Immutable content-addressed SQLite store: identical imports are idempotent and changed content creates a new dataset version.
- Stored candle-level source and spread pip-size provenance are preserved and integrity-checked.
- Backtests can load a fixed dataset ID for reproducible runs.
- Deterministic no-lookahead backtester uses next-bar-open entries, costs, variable observed spread, stop-gap handling and metrics.
- Basic purged walk-forward evaluator runs non-overlapping test windows and reports per-fold results against a zero-return no-trade baseline.

## Safety boundary
- Offline historical ingestion is not proof that a source is authentic, complete or aligned to broker execution.
- Generic bid-only/ask-only candle files remain separately tagged and are not accepted as mid-price data.
- Tick-derived OHLC execution is still approximate; exact tick-level event execution and bid/ask stop triggering are not implemented.
- The current walk-forward CLI evaluates a fixed SMA baseline configuration; it is not parameter optimization, nested validation or evidence of profitability.
- No performance claim is made without verified data, realistic costs and untouched out-of-sample evidence.

## Not implemented yet
- Incremental provider refresh/reconciliation and source-file provenance hashing.
- Provider-to-provider historical reconciliation and independent data-quality coverage reports.
- Forex session calendar and explicit DST/holiday handling.
- Exact tick-level execution, liquidity/market-impact modelling and bid/ask stop triggering.
- Nested parameter search, portfolio-level evaluation and untouched final out-of-sample evaluation.

## Candidate free source (not yet runtime-verified)
Dukascopy's public historical data can be downloaded through the independent open-source dukascopy-node CLI. Its documentation describes CSV candle output with Unix-millisecond UTC timestamps, bid candles by default and ask candles with the `-p ask` option. Weekend gaps are expected and must not be filled. This tool is third-party and not affiliated with or vetted by Dukascopy; validate provenance and data quality before research use.

The CLI requires Node.js 20+ and npm. Example from a Termux shell with Node/npm available:
```bash
npx --yes dukascopy-node@1.52.0 -i eurusd -from 2023-01-01 -to 2023-01-02 -t tick -f csv -v --retries 3 --cache
```
Tick files contain both bid and ask prices with Unix-millisecond UTC timestamps. Start with one day because tick files can be large. Successful downloads from the target Termux/host environment have not yet been verified.

## Next steps
1. Add incremental import/reconciliation and source-file provenance hashes.
2. Build a verified provider-neutral historical source adapter.
3. Add nested walk-forward optimization and untouched final out-of-sample evaluation.
4. Add exact tick-level execution and session/holiday-aware data validation.
5. Reject any strategy that fails out-of-sample after realistic costs.
