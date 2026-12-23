# Phase 4 — Historical Forex research data

## Implemented
- Offline CSV ingestion using only the Python standard library.
- Supported initial timeframes: M1, M5, M15, M30, H1, H4 and D1.
- Required columns: timestamp, open, high, low, close; volume is optional.
- Timestamps may be ISO-8601 with an explicit timezone or Unix epoch seconds/milliseconds; all are normalized to UTC.
- Dataset price type is explicit: unknown, mid, bid or ask. The generic importer never guesses.
- Future-dated bars are rejected.
- Incomplete current bars are excluded; only fully closed candles enter the series.
- Duplicate timestamps and invalid OHLC/volume values are rejected.
- Candle gaps are reported, not silently filled. Weekend/session gaps are not automatically treated as corruption.
- Strategy visibility is time-bounded: only candles whose close time is at or before the decision time are returned.

## Safety boundary
- This is an offline ingestion layer, not a verified historical data provider.
- CSV provenance and broker alignment are not certified. Bid/ask series are tagged but not yet merged into a variable-spread mid series.
- No backtest or profitability claim is made from the ingestion layer alone.
- A strategy must not access the current unclosed candle or future bars.

## Not implemented yet
- Verified historical source adapters and data provenance checks.
- Bid/ask candle merge with per-bar spread reconstruction; the current fixed-spread backtester accepts only explicitly declared mid-price candles.
- Bid/ask or spread history and realistic candle-level execution.
- Forex session calendar and explicit DST/holiday handling.
- Persistent normalized candle store and incremental update/reconciliation.
- Strategy protocol, event-driven backtester, walk-forward validation and out-of-sample evaluation.
- Data-quality reports with coverage, gaps, duplicate counts and source reconciliation.

## Candidate free source (not yet runtime-verified)
Dukascopy's public historical data can be downloaded through the independent open-source dukascopy-node CLI. Its documentation describes CSV candle output with Unix-millisecond UTC timestamps, bid candles by default and ask candles with the -p ask option. Weekend gaps are expected and must not be filled. This tool is not affiliated with or vetted by Dukascopy; validate provenance and data quality before research use.

Example from a Termux shell with Node/npm available:
```bash
npx dukascopy-node -i eurusd -from 2023-01-01 -to 2023-02-01 -t h1 -p bid -f csv -v --retries 3 --cache
```
Then inspect it with `bath history-check EURUSD --csv <downloaded-file> --timeframe H1 --price-type bid`. The current backtester will reject this bid-only series until bid/ask merge and variable-spread execution are implemented.

Source documentation: https://www.dukascopy-node.app/download-free-forex-tick-data

## Next steps
1. Add a provider-neutral historical data interface and one verifiable free-source adapter.
2. Persist normalized candles and data provenance without silently overwriting prior versions.
3. Build a no-lookahead event-driven backtester with spread, slippage, commission and stop-gap modelling.
4. Add walk-forward/purged validation and compare against a no-trade baseline.
5. Reject any strategy that fails out-of-sample after realistic costs.
