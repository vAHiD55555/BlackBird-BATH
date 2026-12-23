# CI status

## Previous verified snapshot
- Workflow run 20: Python 3.10 — 33 passed; Python 3.12 — 33 passed.
- That run verified the prior Forex risk implementation before the latest conversion-spread and commission-currency hardening.

## Current state
The risk model has since been tightened:
- Direct quote-to-account conversion now uses bid; inverse conversion uses reciprocal ask.
- Commission is explicitly denominated in account currency.
- Instrument pip/tick and minimum-lot/lot-step relationships are validated.
- Tests were updated to cover conservative conversion and commission treatment.

A fresh CI matrix is required. Do not treat the previous green run as validation of the current branch head.
