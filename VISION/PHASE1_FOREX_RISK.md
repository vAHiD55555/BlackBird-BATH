# Phase 1A — Forex contract-aware risk foundation

## Implemented
- Explicit instrument metadata: base/quote currencies, contract size, pip/tick size, minimum lot and lot step; no assumed pair defaults.
- Explicit account currency.
- Side-specific market entry: BUY uses ask; SELL uses bid.
- Directional stop validation against the opposite side of the current quote.
- Bid, ask and stop prices must align to the instrument tick size.
- Decimal arithmetic for position sizing and risk amounts.
- Adverse bid/ask conversion for stop-loss liabilities: direct quote/account uses ask; inverse account/quote uses reciprocal bid.
- Freshness checks for both market quotes and conversion rates.
- Two-sided slippage allowance and round-turn commission explicitly denominated in account currency.
- Forex calculator integrated into the deterministic policy gate.
- Generic policy path fails closed without contract/account metadata.

## Safety and scope
This is a risk-calculation primitive, not a broker or a complete order approval path. It does not estimate margin, financing/swap, gaps, partial fills, liquidity impact, or broker-specific stop execution rules. A production-quality paper broker must model those separately.

No live trading integration is permitted. No credentials or provider-specific assumptions are included.

## Important implementation detail
When the instrument quote currency equals the account currency, conversion is exactly 1. Otherwise a fresh, explicitly sourced bid/ask conversion quote is mandatory. Missing or stale conversion data must reject the calculation; no fallback or guessed rate is allowed.

## Automated verification
The previous 61-test matrix passed on Python 3.10 and 3.12. The current dual-source policy integration requires a fresh CI run; see [CI_STATUS.md](CI_STATUS.md).

## Remaining work
1. Add validated instrument/account configuration loading with strict Decimal parsing.
2. Implement the deterministic paper broker with separately itemized spread, slippage, commission and financing.
3. Add independent supervisor and agent authority controls.
4. Add integration tests for risk, execution, account state and recovery.
