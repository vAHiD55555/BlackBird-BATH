# CI status

## Latest verified run
- GitHub Actions run 527.
- Python 3.10: PASS — 180 tests passed.
- Python 3.12: PASS — 180 tests passed.
- Validated code commit: a2d80db5424e7299ecd796b03494878890ea3c22.
- Includes offline CSV candle ingestion, the no-lookahead backtester and its research-only CLI, alongside supervisor and paper-risk controls.

## Regressions found and corrected
- Broker default verifier was loading the signing key; corrected to use the remote verifier client.
- Probation success counts reset on failure; reviewed recovery resets history and requires evidence.
- Global account-state blocks no longer count as agent misconduct; proposal-specific risk violations remain auditable.
- Supervisor account guard fails closed on missing/corrupt ledger, stale/incomplete marks, latched circuit breaker, daily-loss/drawdown limits and excessive per-trade/aggregate exposure.
- Pending outcome reports use stable IDs and can be retried without duplicate governance events; supervisor-sync provides manual reconciliation.
- Paper broker and supervisor risk guard use the same configurable commission/slippage assumptions; supervisor adds a spread buffer.
- Historical CSV ingestion rejects naive/future/duplicate/malformed bars and hides incomplete candles from strategy views.
- Backtest signals are generated only from closed history and execute at the next bar open; spread, slippage, commission and gap-through stops are modelled.

## Scope of verification
The 180 tests cover configuration, Forex risk, policy, market-data parsing/divergence, ledger integrity, paper fills, broker persistence/replay, circuit-breaker latching, signed approvals, remote supervisor authentication, agent probation/quarantine/recovery, outcome reporting and idempotent retry, account-risk reconstruction, cost-aware risk checks, historical candle parsing, no-lookahead visibility, data-gap reporting, backtest fills/costs/stops, walk-forward split boundaries, loopback/TLS constraints and CLI commands. They do not prove live provider availability, network reachability from the intended deployment environment, long-duration paper performance, or profitability.
