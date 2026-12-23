# CI status

## Previous verified snapshot
- GitHub Actions run 156: Python 3.10 — 73 passed; Python 3.12 — 73 passed.
- That run predates the new deterministic paper fill model and its tests.

## Current state
The latest branch adds:
- Deterministic entry/exit fills with bid/ask and adverse slippage.
- Gap-aware stop-loss fills.
- Contract-based gross PnL and signed quote-to-account currency conversion.
- Round-turn commission split across entry and exit.
- Tests for BUY/SELL, gaps, currency conversion, stale/future data and lot-step validation.

A fresh Python 3.10/3.12 CI matrix is required. Do not treat run 156 as validation of the current branch head.
