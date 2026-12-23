# BATH implementation status

## Foundation and Forex risk
- Typed settings, standard-library .env loading and fail-fast validation.
- Typed market snapshots and trade proposals.
- Deterministic Forex policy gate with explicit contract/account metadata.
- Adverse-side stop-risk currency conversion, slippage and commission.
- Independent primary bid/ask plus secondary mid-price gate; missing, stale or divergent data fails closed.
- SQLite immutable SHA-256 event chain, integrity verification and append lockout.

## Market data
- BiQuote bid/ask REST adapter candidate.
- Twelve Data 1-minute mid-price cross-check adapter.
- Read-only commands: bath marketdata-check EURUSD and bath marketdata-verify EURUSD 0.0001.
- Live reachability and provider quality from the intended runtime are not yet verified.

## Paper execution
- Deterministic entry/exit fills, slippage and gap-aware stop fills.
- Stateful paper broker with persisted positions, account balance/equity, mark-to-market, daily loss, drawdown and restart replay.
- Policy-gated entries, audited rejections and duplicate proposal protection.
- No live broker API or live execution path.

See [PHASE2_PAPER_EXECUTION.md](PHASE2_PAPER_EXECUTION.md) and [PHASE2B_PAPER_BROKER.md](PHASE2B_PAPER_BROKER.md).

## Verification
Previous CI run 190: 93 tests passed on Python 3.10 and 93 on Python 3.12. The latest broker hardening and tests require a fresh CI run; see [CI_STATUS.md](CI_STATUS.md).

## Not implemented
- Live provider reachability/quality validation from Android/Termux or the intended host.
- Historical candle ingestion and tested Forex strategies.
- Margin, leverage, financing/swap, rollover, partial fills and liquidity impact.
- Autonomous scheduler, supervisor/agent authority state machine and model gateway.
- Dashboard and operational deployment.
- Live execution is excluded from v1.

## Next engineering sequence
1. Verify both market-data providers from the intended runtime and document actual response age/source.
2. Add validated instrument/account configuration and rate-budget/cache controls.
3. Add margin, leverage, financing/swap and trading-session models.
4. Add independent supervisor/agent permissions, probation and quarantine.
5. Add strategy interface, event-driven paper scheduler and recovery loop.
6. Run long-duration paper tests and walk-forward/out-of-sample evaluation.
7. Build reporting/dashboard after backend contracts stabilize.
