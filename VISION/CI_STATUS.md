# CI status

## Latest verified PR #6 run
- GitHub Actions pull-request run [51700891748](https://github.com/vAHiD55555/BlackBird-BATH/actions/runs/51700891748).
- Validated PR head: `5f0865529ca0e7c5e4488ca3658094795a1d4ac1`.
- Python 3.10: PASS — 246 tests passed.
- Python 3.12: PASS — 246 tests passed.
- CodeRabbit check: completed with neutral conclusion because the review was rate-limited; this is not a successful code review of the current head.
- PR #6 remains open and unmerged. User review is required before merge.
- No live execution path is included or enabled.

## Episode-memory hardening verified in PR #6
- Forecast retries without explicit timestamps return the original event ID when the immutable forecast content matches, including concurrent retries.
- Explicitly changed forecast content remains rejected.
- Outcome retry comparison uses canonical JSON for metrics, preserving JSON type distinctions such as boolean versus number.
- Complete serialized outcome records are size-bounded before append.
- Event types containing the idempotency delimiter are rejected.
- Regression tests cover the above cases alongside chronology, immutable outcomes, bounded payloads, and concurrent forecast retries.

## Existing correctness and safety controls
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
- Provider freshness and market reachability must be verified from the intended Termux/host runtime; no live provider certification is claimed.
- Dukascopy downloader runtime, historical source provenance, incremental reconciliation and broker alignment remain unverified.
- Backtests use aggregated OHLC bars; exact tick-level execution, bid/ask stop triggering, liquidity impact and partial fills are not implemented.
- Cross-currency account risk in the independent supervisor, margin/leverage, financing and rollover remain incomplete.
- The current walk-forward CLI evaluates a fixed SMA baseline across purged, non-overlapping test windows. Nested parameter optimization, portfolio-level evaluation and untouched final out-of-sample validation remain outstanding.
- Automatic supervisor-sync scheduling, full LIMITED-state operations, model gateway and dashboard remain outstanding.
- 246 passing tests establish code-level regression coverage only. They do not prove provider availability, operational reliability, strategy edge or profitability.

## Scope of verification
The suite covers configuration, Forex contract risk, policy, market-data parsing/divergence, ledger integrity, paper fills, broker persistence/replay, circuit-breaker latching, signed and remote supervisor approvals, agent probation/quarantine/recovery, idempotent outcomes, account-risk reconstruction, historical candle parsing, epoch timestamps, tick aggregation, immutable history storage, source/spread provenance, hash/metadata tamper detection, reproducible dataset-ID backtests, no-lookahead visibility, variable-spread fills/costs/stops, purged walk-forward windows, concurrency controls, CLI commands and episode-memory invariants.
