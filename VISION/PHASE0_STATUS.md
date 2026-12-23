# BATH implementation status

## Implemented foundation
- Typed settings with fail-fast validation, including NaN/Infinity rejection.
- Market snapshot and trade proposal validation.
- Deterministic policy gate with supervisor-availability fail-closed behavior.
- Forex-specific policy path using explicit contract/account metadata.
- Legacy generic policy path fails closed without Forex contract metadata.
- SQLite event ledger with SHA-256 chain, immutable UPDATE/DELETE triggers, integrity verification and append lockout.
- Minimal health CLI and read-only market-data connectivity check.
- Unit tests and GitHub Actions matrix.

## Phase 1A — Forex risk
- Explicit instrument/account specifications; no assumed pair metadata.
- Decimal risk calculations using side-specific entry quotes.
- Tick/pip/lot-step validation.
- Conservative direct/inverse bid/ask currency conversion.
- Account-currency round-turn commission and two-sided slippage.
- Stale/future quote and conversion rejection.

See [PHASE1_FOREX_RISK.md](PHASE1_FOREX_RISK.md).

## Phase 1B — Market data
- Provider-neutral protocol and strict BiQuote REST adapter candidate.
- Validates bid/ask, timestamp, source, market state, provider freshness and local freshness.
- Direct/inverse conversion quote retrieval.
- Read-only command: bath marketdata-check EURUSD.

BiQuote is not yet approved as a production dependency. Live reachability, data quality and network availability from the intended Android/Termux or hosting environment remain unverified. A second independent source and divergence gate are required.

See [PHASE1B_MARKET_DATA.md](PHASE1B_MARKET_DATA.md).

## Phase 1C — Audit ledger
- Append-only API, hash-linked events and SQLite mutation-blocking triggers.
- Detects tampering and blocks new appends if the chain is invalid.
- Migrates the original Phase 0 schema.

See [PHASE1C_LEDGER.md](PHASE1C_LEDGER.md).

## Verification
Latest CI matrix: **61 tests passed on Python 3.10 and 61 tests passed on Python 3.12**. See [CI_STATUS.md](CI_STATUS.md).

## Not implemented
- Independently validated primary/secondary live market data and divergence monitoring.
- Historical data ingestion and Forex strategy engine.
- Paper broker, margin, financing/swap, gaps, partial fills and persistent positions.
- Agent authority/supervisor state machine and model gateway.
- Dashboard and operational deployment.
- Live execution is excluded from v1.

## Next engineering sequence
1. Validate provider reachability and source behaviour from the intended runtime.
2. Add a second independent market-data source and divergence gate.
3. Add validated instrument/account configuration.
4. Implement deterministic Paper Broker and persistent position/account state.
5. Add supervisor state machine, agent permissions and independent recovery.
6. Build walk-forward evaluation, demo dataset and reproducible reports.
7. Integrate dashboard only after the backend contracts stabilize.
