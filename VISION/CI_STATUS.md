# CI status

## Previous verified snapshot
- Workflow run 20: Python 3.10 — 33 passed; Python 3.12 — 33 passed.
- That run predates the latest bid/ask conversion, account-currency commission, and additional risk-cap tests.

## Current state
The current branch adds:
- Conservative direct conversion at bid and inverse conversion at reciprocal ask.
- Explicit account-currency commission treatment.
- Pip/tick and lot-step metadata validation.
- Tests for invalid conversion spreads, per-trade risk caps and aggregate open-risk caps.

A fresh CI matrix is required. Do not treat the previous green run as validation of the current branch head.
