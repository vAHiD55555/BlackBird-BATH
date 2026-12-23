# Phase 1B — Market data gateway candidate

## Implemented
- Provider-neutral MarketDataProvider protocol.
- Dependency-free BiQuote REST adapter using Python standard library only.
- Strict symbol validation and bounded HTTP timeout/response size.
- Requires bid, ask, UTC timestamp, provider source, market-open status and explicit non-stale flag.
- Enforces both provider-reported quote age and local timestamp age.
- Rejects future, stale, closed, malformed, mismatched and invalid-spread quotes.
- Direct and inverse currency-conversion quote retrieval.
- Read-only connectivity command: bath marketdata-check EURUSD.
- No credentials or external Python packages.

## Provider assessment

BiQuote is currently an adapter candidate, not an approved production dependency:
- Its public documentation describes unauthenticated REST endpoints and bid/ask tick data.
- Its sample tick includes a source field and UTC timestamp.
- The documentation says old quotes can be rejected with allowStale=false.
- Its terms provide no uptime/accuracy warranty or SLA and allow the free service to change or stop without notice.

References:
- https://biquote.io/docs/
- https://biquote.io/terms.html

Therefore:
- The adapter is not enabled as a default provider.
- The read-only connectivity command has not yet been run from the intended Android/Termux or hosting runtime.
- It is suitable only for controlled paper-data evaluation until uptime, source stability, timestamp behaviour and Isfahan/Iran network reachability are independently tested.
- No trading proposal may proceed on stale, closed, missing, malformed or future data.
- A second independent provider and divergence monitor are still required before the market-data layer can be considered resilient.

## Important limits
- A quote is indicative and provider-specific, not a guaranteed executable broker price.
- The adapter does not infer a conversion rate from a mid price.
- It does not silently substitute another provider when a quote is invalid.
- No live order or broker connection exists.

## Automated verification
Latest CI matrix: 61 tests passed on Python 3.10 and 61 tests passed on Python 3.12. These tests use mocked HTTP responses; they do not certify live endpoint availability or network reachability.

## Next steps
1. Verify the read-only connectivity command from the intended Android/Termux or hosting runtime.
2. Add an independent second source and a deterministic divergence gate.
3. Add validated instrument/account configuration.
4. Add historical candle ingestion with open-candle exclusion and gap detection.
5. Connect only validated snapshots to the Paper Broker.
