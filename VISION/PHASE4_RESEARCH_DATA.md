# Phase 4 — Historical Forex research data

## Implemented
- Offline CSV ingestion using only the Python standard library.
- Supported initial timeframes: M1, M5, M15, M30, H1, H4 and D1.
- Required columns: timestamp, open, high, low, close; volume is optional.
- Timestamps must be ISO-8601 with an explicit timezone and are normalized to UTC.
- Future-dated bars are rejected.
- Incomplete current bars are excluded; only fully closed candles enter the series.
- Duplicate timestamps and invalid OHLC/volume values are rejected.
- Candle gaps are reported, not silently filled. Weekend/session gaps are not automatically treated as corruption.
- Strategy visibility is time-bounded: only candles whose close time is at or before the decision time are returned.

## Safety boundary
- This is an offline ingestion layer, not a verified historical data provider.
- CSV provenance, broker alignment, bid/ask history, spread reconstruction and session calendars are not certified.
- No backtest or profitability claim is made from the ingestion layer alone.
- A strategy must not access the current unclosed candle or future bars.

## Not implemented yet
- Verified historical source adapters and data provenance checks.
- Bid/ask or spread history and realistic candle-level execution.
- Forex session calendar and explicit DST/holiday handling.
- Persistent normalized candle store and incremental update/reconciliation.
- Strategy protocol, event-driven backtester, walk-forward validation and out-of-sample evaluation.
- Data-quality reports with coverage, gaps, duplicate counts and source reconciliation.

## Next steps
1. Add a provider-neutral historical data interface and one verifiable free-source adapter.
2. Persist normalized candles and data provenance without silently overwriting prior versions.
3. Build a no-lookahead event-driven backtester with spread, slippage, commission and stop-gap modelling.
4. Add walk-forward/purged validation and compare against a no-trade baseline.
5. Reject any strategy that fails out-of-sample after realistic costs.
