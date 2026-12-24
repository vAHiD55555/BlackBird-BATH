# Phase 1B — Market data gateway

## Implemented
- Provider-neutral MarketDataProvider protocol.
- Dependency-free BiQuote REST adapter for bid/ask tick quotes.
- Optional Twelve Data REST adapter for an independent 1-minute mid-price cross-check.
- DataQualityGate compares distinct providers, timestamps and price divergence.
- Forex policy now refuses approval if the secondary source is missing, stale, misaligned or divergent.
- Read-only commands:
  - bath marketdata-check EURUSD
  - bath marketdata-verify EURUSD 0.0001
- Standard-library .env loader; API key stays local and is not committed.

## Provider assessment

### BiQuote — primary candidate
- Public documentation describes unauthenticated REST endpoints and bid/ask tick data.
- The sample tick includes source and UTC timestamp.
- allowStale=false is used, followed by local age checks.
- Its terms provide no uptime/accuracy warranty or SLA and allow the free service to change or stop without notice.

References:
- https://biquote.io/docs/
- https://biquote.io/terms.html

BiQuote is not yet approved as a production dependency. Its live reachability, source stability, data quality and availability from the intended Android/Termux or hosting environment remain unverified.

### Twelve Data — secondary mid-price cross-check
- Basic is free for personal/internal use, supports real-time Forex data, provides 8 API credits per minute and 800 per day, and does not require a credit card.
- An API key is required and must be placed only in local .env as BATH_TWELVE_DATA_API_KEY.
- The REST time_series endpoint is used at 1-minute granularity. Twelve Data states REST candle delivery may lag candle close by roughly 0.3–2 minutes; the adapter allows up to 180 seconds and still rejects older data.
- Twelve Data reports a composite mid-price by default. It is not treated as an executable bid/ask quote.
- Basic is for internal use only; no redistribution or customer-facing display is permitted under that tier.

References:
- https://twelvedata.com/pricing
- https://twelvedata.com/forex
- https://support.twelvedata.com/en/articles/11850499-understanding-price-deviations-in-commodities-and-forex-data
- https://support.twelvedata.com/en/articles/5203307-data-delays
- https://support.twelvedata.com/en/articles/18932660-how-you-can-use-the-data

## Data-quality rules
- Primary bid/ask must be no more than 10 seconds old.
- Secondary mid may be up to 180 seconds old due to documented REST latency.
- Timestamp skew must not exceed 180 seconds.
- Primary and secondary provider identifiers must differ.
- Mid-price divergence must not exceed 3 pips by default.
- Missing key, API limit, provider error, stale data or divergence => NO TRADE.
- The secondary feed is only a sanity check; it never replaces the primary executable bid/ask.

## Limits
- No live endpoint reachability has been certified from the intended runtime.
- The Twelve Data Basic daily quota is not sufficient for continuous polling of many symbols every minute. It is intended for on-demand candidate validation, with later caching/rate-budget work.
- No broker or live order connection exists.

## Automated verification
The full suite is run in GitHub Actions for Python 3.10 and 3.12. See [CI_STATUS.md](CI_STATUS.md) for the latest verified commit and count.
