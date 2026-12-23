# CI status

## Latest verified run
- GitHub Actions run 233.
- Python 3.10: PASS — 96 tests passed.
- Python 3.12: PASS — 96 tests passed.
- Validated commit: c35b5ea994c5303a48f9c5d93255ae2d53d2a4b3.
- Includes broker-owned data fetching, fail-closed missing-secondary handling, event replay and read-only state views.

## Regressions found and corrected
- CI caught an unsupported TradeProposal.strategy_id audit field; removed and verified.
- Broker now obtains primary/secondary data through provider interfaces instead of accepting arbitrary quote arguments.
- Missing secondary API key/provider is recorded as a rejected proposal.
- Stop trigger and simulated fill use the same observed market quote.
- Account/position public views are read-only.

## Scope of verification
The 96 tests cover configuration, risk, policy, market-data parsing/divergence, ledger integrity, paper fills, stateful broker persistence/replay, stop monitoring and audited rejection paths. They do not prove live provider availability, data quality, network reachability from Iran, or long-duration paper performance.
