# Phase 0 — Initial implementation status

## Implemented in this bootstrap
- Typed settings with fail-fast validation.
- Market snapshot and trade proposal validation.
- Deterministic policy gate with supervisor-availability fail-closed behavior.
- SQLite append-only event ledger interface.
- Minimal health CLI.
- Unit tests.

## Deliberate limitations
- No live execution code.
- No paper broker yet.
- No real market feed yet.
- No AI provider integration.
- The policy gate is a foundation, not a complete Forex risk model. Contract size, pip value, account currency conversion, margin, commissions, and slippage must be incorporated before real paper execution.

## Next engineering tasks
1. Define Forex instrument metadata and account-currency risk calculation.
2. Add market-data provider interface and stale-data policy.
3. Add deterministic paper broker and execution-cost model.
4. Add agent authority state machine and event-based audit tests.
5. Add integration tests and a reproducible demo dataset.


## Phase 1A update
The contract-aware Forex risk primitive and its deterministic policy integration are now implemented on branch gpt-6. See [PHASE1_FOREX_RISK.md](PHASE1_FOREX_RISK.md). This remains a calculation and policy foundation: no market provider or paper execution adapter has been connected. The GitHub Actions test workflow has been added; remote test status must be checked separately and is not assumed to be passing.
