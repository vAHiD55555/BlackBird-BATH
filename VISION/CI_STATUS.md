# CI status

## Latest verified run
- GitHub Actions run 622.
- Python 3.10: PASS — 199 tests passed.
- Python 3.12: PASS — 199 tests passed.
- Validated code commit: 938faeee18b02db78caba64348dac32ad5728be7.
- Includes immutable content-addressed research storage, reproducible dataset-ID backtests and the full supervisor/tick-history path.

## Regressions found and corrected
- Broker default verifier was loading the signing key; corrected to use the remote verifier client.
- Probation success counts reset on failure; reviewed recovery resets history and requires evidence.
- Global account-state blocks no longer count as agent misconduct; proposal-specific risk violations remain auditable.
- Supervisor account guard fails closed on missing/corrupt ledger, stale/incomplete marks, latched circuit breaker, daily-loss/drawdown limits and excessive per-trade/aggregate exposure.
- Pending outcome reports use stable IDs and can be retried without duplicate governance events; supervisor-sync provides manual reconciliation.
- Paper broker and supervisor risk guard use the same configurable commission/slippage assumptions; supervisor adds a spread buffer.
- Historical CSV ingestion rejects naive/future/duplicate/malformed bars and hides incomplete candles from strategy views.
- Tick ingestion rejects crossed markets, out-of-order/future ticks and incomplete current bars; it derives average observed spread per completed bar.
- Backtest requires explicit mid-price data, supports tick-derived variable spread, and executes signals on the next bar open with costs and gap-aware stops.
- Research history is stored immutably by content hash; duplicate imports are idempotent and out-of-band content/metadata changes are detected.

## Scope of verification
The 199 tests cover configuration, Forex risk, policy, market-data parsing/divergence, ledger integrity, paper fills, broker persistence/replay, circuit-breaker latching, signed approvals, remote supervisor authentication, agent probation/quarantine/recovery, outcome reporting and idempotent retry, account-risk reconstruction, cost-aware risk checks, historical candle parsing, epoch timestamps, tick aggregation and validation, immutable history storage, hash/metadata tamper detection, reproducible dataset-ID backtests, no-lookahead visibility, data-gap reporting, variable-spread fills/costs/stops, walk-forward split boundaries, loopback/TLS constraints and CLI commands. They do not prove live provider availability, network reachability from the intended deployment environment, long-duration paper performance, or profitability.
