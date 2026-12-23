# CI status

## Previous verified snapshot
- GitHub Actions run 190: Python 3.10 — 93 passed; Python 3.12 — 93 passed.
- That run predates broker-owned provider fetching, read-only state hardening and the latest broker tests.

## Current state
The current branch adds:
- PaperBroker fetches primary and secondary market data internally; entry/exit/mark APIs do not accept caller-supplied quotes.
- Missing Twelve Data credentials/provider fail closed and the rejection is audited.
- Provider injection remains available only as a test seam.
- Stop trigger and simulated stop fill use the same observed quote.
- Account and position views are read-only.

A fresh Python 3.10/3.12 CI matrix is required. Do not treat run 190 as validation of the current branch head.
