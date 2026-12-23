# CI status

## Previous verified snapshot
- GitHub Actions run 78: Python 3.10 — 61 passed; Python 3.12 — 61 passed.
- That run predates the latest adverse-side conversion correction in the Forex stop-risk calculator.

## Current state
The conversion calculation was tightened after independent review:
- A positive stop-loss liability in quote currency converts at the adverse side of the conversion market.
- Direct quote/account conversion uses ask.
- Inverse account/quote conversion uses reciprocal bid.
- Direct and inverse conversion tests were updated.

A fresh Python 3.10/3.12 CI matrix is required. Do not treat run 78 as validation of this latest conversion correction.
