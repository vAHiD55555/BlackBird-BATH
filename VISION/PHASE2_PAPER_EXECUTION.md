# Phase 2A — Deterministic paper fill model

## Implemented
- BUY entry fills use ask plus adverse slippage.
- SELL entry fills use bid minus adverse slippage.
- BUY exits use bid minus adverse slippage.
- SELL exits use ask plus adverse slippage.
- Stop-loss fills are gap-aware: a gap beyond the stop fills at the worse observed market side, plus slippage.
- Gross PnL is calculated using explicit contract size and lot increments.
- Signed quote-currency PnL is converted using the adverse bid/ask side appropriate to profit or loss.
- Round-turn commission is split equally between entry and exit fills.
- All price and money calculations use Decimal.

## Safety boundary
This is a deterministic fill model, not a stateful broker:
- It does not open or persist positions.
- It does not maintain account balance, equity, margin or drawdown.
- It does not simulate financing/swap, rollover, partial fills, liquidity impact or market halts.
- It has no broker connection and cannot send live orders.

## Verification
Dedicated tests cover both sides, slippage, gap-through stops, signed currency conversion, commissions and stale/future data. The complete CI status is recorded in [CI_STATUS.md](CI_STATUS.md).

## Next steps
1. Build the stateful paper broker around this fill model and the append-only ledger.
2. Persist account state and positions; rebuild state from verified events on restart.
3. Add mark-to-market, daily loss, drawdown and margin checks.
4. Add financing/swap, partial fills and trading-session rules.
5. Add deterministic integration tests across policy, dual-source data, fills and ledger.
