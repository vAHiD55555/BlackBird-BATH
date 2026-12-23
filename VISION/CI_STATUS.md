# CI status

## Latest verified run
- GitHub Actions run 253.
- Python 3.10: PASS — 97 tests passed.
- Python 3.12: PASS — 97 tests passed.
- Validated commit: 39026d7656cb07112fdf5c357409c434420c30db.
- Includes automatic fresh mark-to-market before additional entries and persistent circuit-breaker checks.

## Regressions found and corrected
- CI caught an unsupported TradeProposal audit field; removed and verified.
- Broker fetches primary/secondary data through provider interfaces rather than accepting caller-supplied snapshots.
- Missing Twelve Data credentials/provider fail closed and the rejection is audited.
- Stop trigger and simulated fill use the same observed market quote.
- Daily-loss/drawdown circuit breaker is persistent and blocks new entries.
- Account/position public views are read-only.

## Scope of verification
The 97 tests cover configuration, risk, policy, market-data parsing/divergence, ledger integrity, paper fills, stateful broker persistence/replay, stop monitoring, circuit-breaker latching and audited rejection paths. They do not prove live provider availability, data quality, network reachability from Iran, or long-duration paper performance.
