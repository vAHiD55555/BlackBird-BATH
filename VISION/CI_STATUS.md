# CI status

## Previous verified snapshot
- GitHub Actions run 97: Python 3.10 — 61 passed; Python 3.12 — 61 passed.
- That run predates the independent Twelve Data mid-price adapter, .env loader, dual-source policy requirement and updated market-data tests.

## Current state
The current branch now requires:
- Fresh primary bid/ask data from BiQuote.
- A separate, recent Twelve Data 1-minute mid-price snapshot.
- Distinct provider identifiers, timestamp alignment and maximum 3-pip divergence.
- Missing/invalid/stale secondary data => policy rejection.
- API key loaded only from local .env; no key is committed.

A fresh Python 3.10/3.12 CI matrix is required. Do not treat run 97 as validation of the current branch head.
