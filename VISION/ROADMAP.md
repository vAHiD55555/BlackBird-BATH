# BATH — Continuation roadmap

## Mission and hard boundary
BlackBird Autonomous Trading Harness (BATH) is a provider-agnostic Forex research and paper-trading system with independent governance, persistent audit history and fail-closed controls.

Version 1 remains **paper-only**. Do not add a live broker, live order route, or a switch that can activate real-money execution. Model output is untrusted input and cannot override deterministic policy or the independent supervisor.

## Current verified baseline

- `master` includes PR #1 and PR #5; PR #5 is merged. See [PR #5](https://github.com/vAHiD55555/BlackBird-BATH/pull/5).
- The model gateway is implemented but remains isolated: it is not wired to the planner, paper broker, CLI, or supervisor. It returns a validated research signal only.
- Current agent work is isolated on `agent/episode-memory`, proposed by [PR #6](https://github.com/vAHiD55555/BlackBird-BATH/pull/6). PR #6 remains open and unmerged.
- PR #6 adds append-only forecast and outcome events, deterministic idempotency keys, context hashes, bounded payloads and integrity checks. It does not add model invocation, strategy learning, broker access, scheduling, or unattended operation.
- Latest PR #6 head at verification: `5f0865529ca0e7c5e4488ca3658094795a1d4ac1`. GitHub Actions run [51700891748](https://github.com/vAHiD55555/BlackBird-BATH/actions/runs/51700891748) passed: **246 tests on Python 3.10 and 246 on Python 3.12**.
- The latest CodeRabbit check was rate-limited, so it is not a completed review of the current head. Prior findings were addressed in code and tests, but independent review remains pending. Do not merge PR #6 without the user's review.
- The Android bridge is design-only; no device connection or unattended agent loop exists yet.
- Detailed evidence: [CI_STATUS.md](CI_STATUS.md).
- Economic constraints, capital arithmetic, risk doctrine and model-governance rules: [ECONOMIC_REALITY.md](ECONOMIC_REALITY.md).

## Next work, in priority order

### P0 — Preserve trustworthy data and recoverability
0. Keep trading classified as research until a positive, robust net edge is demonstrated; do not treat it as near-term household income. Follow [ECONOMIC_REALITY.md](ECONOMIC_REALITY.md).
1. Add a regression test for source-event outbox recovery under an interrupted broker process and verify supervisor idempotency end-to-end.
2. Validate schema migration against a real pre-upgrade SQLite file and verify that old datasets remain readable without weakening hash checks.
3. Add historical source-file SHA-256, download metadata and provider identity to dataset provenance.
4. Add incremental import/reconciliation without overwriting existing immutable dataset versions.

### P1 — Complete realistic Forex accounting and execution
1. Add account-currency conversion to the independent supervisor preflight; until then keep its USD-only restriction.
2. Model margin, leverage, financing/swap, rollover and market-session calendars.
3. Add exact bid/ask tick replay and stop triggering; current aggregated OHLC backtests are approximate.
4. Verify quote freshness and provider independence from the actual Termux/host runtime, not only mocked tests.
5. Add per-symbol error and stale-data tests for stop monitoring and mark-to-market.

### P2 — Prove or reject strategy edge
0. Apply the economic feasibility and evidence hierarchy in [ECONOMIC_REALITY.md](ECONOMIC_REALITY.md); never set a monthly profit quota.
1. Keep the SMA crossover as a baseline only.
2. Implement nested walk-forward parameter selection using training-only data and non-overlapping purged test windows.
3. Reserve an untouched final out-of-sample segment; do not use it for tuning.
4. Compare every candidate against a no-trade baseline after spread, slippage, commission and financing.
5. Report trade count, exposure, drawdown, tail loss, cost sensitivity and per-regime performance. Reject insufficient evidence; do not optimize for a single headline return.
6. No profitability claim without a sufficiently large, independently reproducible out-of-sample sample.

### P3 — Autonomous paper operations
1. Build a model gateway with strict timeouts, schema validation and provider-independent adapters. (Implemented in merged PR #5; remains isolated from broker/supervisor.)
2. Add immutable, outcome-linked episode memory with process-safe idempotent writes and tests. (Implemented in PR #6; awaiting user review and merge.)
3. Add Trader, Quant Researcher, Supervisor and Recovery roles with least privilege.
4. Keep the independent supervisor as the sole authority that signs paper approvals; models cannot self-approve.
5. Schedule health checks, mark-to-market, stop monitoring and supervisor-sync with restart-safe idempotency.
6. Add an audit-first dashboard and human pause/disable controls.
7. Run a long-duration paper soak before considering any unattended paper mode.

## Release gates
A phase is not complete because code exists. It is complete only when:
- CI is green on supported Python versions.
- Independent tests cover failure paths and concurrency.
- Data provenance and cost assumptions are explicit.
- Operational behavior is verified in the target runtime.
- The VISION status document is updated with evidence and residual risks.

Never merge to `master`, deploy unattended, or relax a fail-closed rule solely to make a demo work. No live trading in v1.
