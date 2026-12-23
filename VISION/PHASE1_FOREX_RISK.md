# Phase 1A — Forex contract-aware risk foundation

## Implemented
- Explicit instrument metadata: base/quote currencies, contract size, pip/tick size, minimum lot and lot step; no assumed pair defaults.
- Explicit account currency.
- Side-specific market entry: BUY uses ask; SELL uses bid.
- Directional stop validation against the opposite side of the current quote.\n- Bid, ask and stop prices must align to the instrument tick size.
- Decimal arithmetic for position sizing and risk amounts.
- Conservative bid/ask quote-currency to account-currency conversion, direct or inverse, only when explicitly supplied.
- Freshness checks for both market quotes and conversion rates.
- Conservative two-sided slippage allowance and round-turn commission explicitly denominated in account currency.
- Tests for BUY/SELL, conversion, missing conversion, stale data, invalid lot increments and non-finite costs.

## Safety and scope
This is a risk-calculation primitive, not a broker or a complete order approval path. It does not estimate margin, financing/swap, gaps, partial fills, liquidity impact, or broker-specific stop execution rules. A production-quality paper broker must model those separately. The calculator is now wired into the deterministic policy gate. The legacy generic policy method fails closed unless contract/account metadata is supplied through the Forex-specific method.

No live trading integration is permitted. No credentials or provider-specific assumptions are included.

## Important implementation detail
When the instrument quote currency equals the account currency, conversion is exactly 1. Otherwise a fresh, explicitly sourced conversion rate is mandatory. Missing or stale conversion data must reject the calculation; no fallback or guessed rate is allowed.

## Next steps
1. Complete independent review of the integrated policy gate and its account-equity risk caps.
2. Add validated instrument/account configuration loading with strict Decimal parsing.
3. Add a market-data gateway contract, provider timestamp semantics and stale/future-data tests.
4. Implement a paper-only broker with deterministic fills and separately itemized spread, slippage, commission and financing.
5. Add an independent supervisor and append-only tamper-evident audit chain.


## Automated verification
Latest GitHub Actions matrix completed successfully: 33 tests passed on Python 3.10 and 33 tests passed on Python 3.12. See [CI_STATUS.md](CI_STATUS.md).


## Review hardening
- Conversion from quote currency to account currency uses the conversion bid; inverse conversion uses the reciprocal of the conversion ask.
- Round-turn commission is explicitly denominated in account currency, not silently mixed with quote-currency price risk.
- Instrument metadata validates pip/tick relationships and lot-step alignment.
- The latest CI run predates these additional changes; a new Python 3.10/3.12 run is required before this review is complete.
