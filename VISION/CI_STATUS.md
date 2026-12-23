# CI status

## Previous verified snapshot
- GitHub Actions run 190: Python 3.10 — 93 passed; Python 3.12 — 93 passed.
- That run predates the broker read-only state views, fuller audit payloads, and latest additional safety tests.

## Current state
The current branch includes:
- Read-only public balance/position/used-proposal views.
- Audited rejected proposals, including missing secondary data.
- Complete quote, conversion and policy context in paper events.
- Strict positive-price checks in the paper fill model.
- Stateful position/account replay and stop monitoring.

A fresh Python 3.10/3.12 CI matrix is required. Do not treat run 190 as validation of the current branch head.
