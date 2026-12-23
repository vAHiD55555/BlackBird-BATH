# CI status

## Previous verified snapshot
- GitHub Actions run 246.
- Python 3.10: PASS — 97 tests passed.
- Python 3.12: PASS — 97 tests passed.
- That run predates automatic mark-to-market before each additional entry.

## Current state
The current branch adds:
- New entries automatically re-mark all existing positions using fresh provider data.
- A persistent daily-loss/drawdown circuit breaker blocks new entries.
- Circuit-breaker state is restored from the event ledger after restart.
- No automatic reset exists; recovery must be added as a supervisor-reviewed operation.

A fresh Python 3.10/3.12 CI matrix is required. Do not treat run 246 as validation of the current branch head.
