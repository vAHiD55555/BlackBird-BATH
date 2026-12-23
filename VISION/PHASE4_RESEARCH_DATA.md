# Phase 4 — Historical Forex research data

## Implemented
- Offline CSV ingestion using only the Python standard library.
- Dukascopy tick CSV adapter parses Unix-millisecond bid/ask ticks and aggregates them into UTC mid OHLC bars with average observed spread per bar.
- Supported initial timeframes: M1, M5, M15, M30, H1, H4 and D1.
- Required columns: timestamp, open, high, low, close; volume is optional.
- Timestamps may be ISO-8601 with an explicit timezone or Unix epoch seconds/milliseconds; all are normalized to UTC.
- Dataset price type is explicit: unknown, mid, bid or ask. The generic importer never guesses.
- Future-dated bars are rejected.
- Incomplete current bars are excluded; only fully closed candles enter the series.
- Duplicate timestamps, overlapping candle intervals and invalid OHLC/volume values are rejected.
- Candle gaps are reported, not silently filled. Weekend/session gaps are not automatically treated as corruption.
- Strategy visibility is time-bounded: only candles whose close time is at or before the decision time are returned.

## Safety boundary
- This is an offline ingestion layer, not a verified historical data provider.
- CSV provenance and broker alignment are not certified. Bid/ask series are tagged but not yet merged into a variable-spread mid series.
- No backtest or profitability claim is made from the ingestion layer alone.
- A strategy must not access the current unclosed candle or future bars.

## Not implemented yet
- Verified historical source adapters and data provenance checks.
- Dukascopy tick-derived mid bars retain observed spread and the exact pip-size unit used; separate bid-only/ask-only candle files are tagged and are not accepted as mid data.
- Tick-to-bar OHLC execution remains approximate; full tick-level event execution and exact bid/ask stop triggering are not implemented.
- Forex session calendar and explicit DST/holiday handling.
 Per-candle source and observed-spread pip-size provenance are preserved and integrity-checked.
- Incremental provider refresh/reconciliation, source-file provenance hashing and provider-to-provider historical reconciliation remain outstanding.
- Nested parameter search, portfolio-level evaluation and untouched final out-of-sample evidence. The current purged walk-forward evaluator runs a fixed strategy configuration across non-overlapping test windows; it is not an optimizer or profitability proof.
- Data-quality reports with coverage, gaps, duplicate counts and source reconciliation.

## Candidate free source (not yet runtime-verified)
Dukascopy's public historical data can be downloaded through the independent open-source dukascopy-node CLI. Its documentation describes CSV candle output with Unix-millisecond UTC timestamps, bid candles by default and ask candles with the -p ask option. Weekend gaps are expected and must not be filled. This tool is not affiliated with or vetted by Dukascopy; validate provenance and data quality before research use.

The CLI requires Node.js 20+ and npm. Example from a Termux shell with Node/npm available:
```bash
npx --yes dukascopy-node@1.52.0 -i eurusd -from 2023-01-01 -to 2023-01-02 -t tick -f csv -v --retries 3 --cache
```
Tick files contain both bid and ask prices with Unix-millisecond UTC timestamps. Start with one day because tick files can be large. The package is third-party and may be blocked by network/WAF conditions; successful downloads from the target Termux/host environment have not yet been verified. Aggregate them into H1 mid bars and backtest with:
```bash
bath backtest EURUSD --ticks ./download/eurusd-tick-2023-01-01-2023-01-02.csv --timeframe H1 --pip-size 0.0001
```
Separate bid-only/ask-only candle files can be inspected with `history-check`, but the fixed-spread backtester will not accept them as mid prices.

Source documentation: https://www.dukascopy-node.app/download-free-forex-tick-data

## Next steps
0. Add incremental import/reconciliation and source-file provenance hashes to the immutable dataset store.
1. Add a provider-neutral historical data interface and one verifiable free-source adapter.
2. Persist normalized candles and data provenance without silently overwriting prior versions.
3. Build a no-lookahead event-driven backtester with spread, slippage, commission and stop-gap modelling.
4. Add walk-forward/purged validation and compare against a no-trade baseline.
5. Reject any strategy that fails out-of-sample after realistic costs.
