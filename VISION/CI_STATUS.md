# CI status

## Latest verified run
- GitHub Actions push run 51433683484 and pull-request run 51433691557.
- Validated implementation commit: `df947e7b3bd94ae114e22cf30d90eeef2544badb`; follow-up test/documentation commits also passed.
- Python 3.10: PASS — 222 tests passed.
- Python 3.12: PASS — 220 tests passed.
- No live execution path is included or enabled.

## Correctness and safety regressions addressed
- Broker position admission, close, stop checks and mark-to-market are serialized with a re-entrant state lock.
- Per-symbol stop checks continue when one symbol's quote or conversion is unavailable.
- Supervisor transport outages are distinguished from invalid approvals and do not count as agent misconduct.
- Durable source-event IDs back supervisor outcomes; sync can reconstruct a missing outbox record after a process interruption.
- Scaled approval quantities are rounded down to the instrument lot step; below-minimum sizes are rejected without treating the agent as malicious.
- Supervisor governance report-ID deduplication and state transitions are serialized; a committed outcome is replayed from the ledger if the following state-change append fails.
- Account preflight rejects non-USD accounts until currency conversion is implemented there.
- Instrument base/quote currencies must match the six-letter symbol; inverse conversion is validated before reciprocal calculation.
- JPY pip-size defaults are pair-aware in research CLI; users can override explicitly.
- Backtest maximum lot caps are applied before lot-step rounding.
- Walk-forward reports expose gross PnL and spread, slippage and commission costs per fold and in aggregate.
- Observed spread pip-size must match the backtest pip-size; the immutable store preserves per-candle source and spread units.
- Candle intervals cannot overlap; early Unix epoch seconds and milliseconds are parsed.
- Paper fill timestamps use the execution clock, not the quote-generation timestamp.
- Loss circuit breakers are evaluated immediately after a position closes.
- Explicit broker clocks are threaded into Forex policy checks; implicit live-provider calls validate against receipt-time clocks.
- SQLite connections are explicitly closed; supervisor secret ignore rules and setup permissions are corrected.

## Remaining material risks and work
- Supervisor outbox recovery now reconstructs missing pending reports from durable rejection/close events using the source event ID; supervisor-side report IDs remain idempotent.
- Provider freshness and market reachability must be verified from the intended Termux/host runtime; no live provider certification is claimed.
- Dukascopy downloader runtime, historical source provenance, incremental reconciliation and broker alignment remain unverified.
- Backtests use aggregated OHLC bars; exact tick-level execution, bid/ask stop triggering, liquidity impact and partial fills are not implemented.
- Cross-currency account risk in the independent supervisor, margin/leverage, financing and rollover remain incomplete.
- The current walk-forward CLI evaluates a fixed SMA baseline across purged, non-overlapping test windows. Nested parameter optimization, portfolio-level evaluation and untouched final out-of-sample validation remain outstanding.
- Automatic supervisor-sync scheduling, full LIMITED-state operations, model gateway and dashboard remain outstanding.
- 220 passing tests establish code-level regression coverage only. They do not prove provider availability, operational reliability, strategy edge or profitability.

## Scope of verification
The suite covers configuration, Forex contract risk, policy, market-data parsing/divergence, ledger integrity, paper fills, broker persistence/replay, circuit-breaker latching, signed and remote supervisor approvals, agent probation/quarantine/recovery, idempotent outcomes, account-risk reconstruction, historical candle parsing, epoch timestamps, tick aggregation, immutable history storage, source/spread provenance, hash/metadata tamper detection, reproducible dataset-ID backtests, no-lookahead visibility, variable-spread fills/costs/stops, purged walk-forward windows, concurrency controls and CLI commands.
