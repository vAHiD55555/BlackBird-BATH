# CI status

## Latest verified run
- GitHub Actions run 440.
- Python 3.10: PASS — 151 tests passed.
- Python 3.12: PASS — 151 tests passed.
- Validated commit: 3520d22e747ea278cce088298bf07c3dbb785a74.
- Includes the isolated supervisor signer/verifier, persistent agent governance, broker outcome reporting, independent account-risk preflight and shared execution-cost assumptions.

## Regressions found and corrected
- Broker default verifier was loading the signing key; corrected to use the remote verifier client.
- Probation success counts reset on failure; reviewed recovery resets history and requires evidence.
- Global account-state blocks no longer count as agent misconduct; proposal-specific risk violations remain auditable.
- Supervisor account guard fails closed on missing/corrupt ledger, stale/incomplete marks, latched circuit breaker, daily-loss/drawdown limits and excessive per-trade/aggregate exposure.
- Broker positions persist agent identity and report completed execution/policy outcomes to the supervisor.
- Paper broker and supervisor risk guard use the same configurable commission/slippage assumptions; supervisor adds a spread buffer.
- CLI generates supervisor signing keys, agent tokens and broker-report tokens separately.

## Scope of verification
The 151 tests cover configuration, Forex risk, policy, market-data parsing/divergence, ledger integrity, paper fills, broker persistence/replay, circuit-breaker latching, signed approvals, remote supervisor authentication, agent probation/quarantine/recovery, outcome reporting, account-risk reconstruction, cost-aware risk checks, freshness/symbol policy, replay protection, loopback/TLS constraints and CLI commands. They do not prove live provider availability, network reachability from the intended deployment environment, long-duration paper performance, or profitability.
