# Economic feasibility and operating doctrine

**Status:** design decision, not a profitability claim.  
**Currency note:** the 50,000,000 toman monthly living-cost target is the user's planning estimate, not an independently verified current poverty-line statistic.

## 1. First principle: trading is not emergency income

BATH must not be treated as a guaranteed salary replacement. Forex can lose capital, income is irregular, and a strategy that backtests well can fail live. Until a strategy has passed independent out-of-sample research and a long paper trial, its expected withdrawable income is **zero** for household budgeting.

Do not fund trading with rent, food, medical, pet-care, debt-service or relationship/living-transition money. Do not borrow to trade, increase leverage to meet a monthly income target, or increase risk after losses. A monthly cash need must never become a strategy signal.

A separate, lower-risk income path should be pursued in parallel. The harness must not become the only plan for meeting near-term living costs.

## 2. Capital arithmetic for a 50m toman monthly withdrawal

The simple capital requirement is:

`required_capital = monthly_withdrawal / sustainable_net_monthly_return`

The following are arithmetic scenarios, not return forecasts or promises. Returns are assumed to be net of spread, commission, slippage, financing, conversion and other trading costs, before any personal tax or reserve.

| Sustainable net monthly return | Capital for 50m toman/month |
|---:|---:|
| 0.5% | 10,000m toman (10bn) |
| 1.0% | 5,000m toman (5bn) |
| 2.0% | 2,500m toman (2.5bn) |
| 3.0% | 1,667m toman (about 1.67bn) |
| 5.0% | 1,000m toman (1bn) |

A sustained 3–5% net return every month is an extremely demanding assumption and must not be used as a planning baseline. Even 1–2% is uncertain and can include losing months and drawdowns. Withdrawals reduce compounding and can force liquidation during a drawdown. Inflation and FX conversion can also change the toman value of both capital and withdrawals.

**Decision:** do not set a monthly profit quota for the trading engine. First establish whether a repeatable positive edge exists. Only then calculate a conservative withdrawal policy from multi-year, risk-adjusted evidence and a separate cash reserve.

## 3. One objective, one evidence hierarchy

The system's optimization target is not win rate or gross return. It is robust net expectancy and capital survival after realistic costs.

Evidence is ranked in this order:
1. Data integrity, no look-ahead and reproducibility.
2. Net results after variable bid/ask spread, commission, slippage, financing and rollover.
3. Drawdown, tail loss, exposure, time-under-water and sensitivity to worse costs.
4. Stability across instruments, sessions and market regimes.
5. Untouched out-of-sample performance.
6. Forward paper results in the intended runtime.
7. Only after all gates: a separately reviewed decision about whether any real-money pilot should ever be considered. BATH v1 remains paper-only.

A green test suite proves code behavior for tested cases; it does not prove a trading edge. Three profitable trades, three correct model suggestions, or a high win rate are not evidence of durable profitability.

## 4. Research protocol

- Keep a simple no-trade baseline and a small set of transparent benchmark strategies.
- Freeze data snapshots by content hash; preserve provider, download time, timezone, price type, spread units and missing-data decisions.
- Use chronological splits only. Fit parameters on training data; use purged validation folds for selection; retain one final untouched test set.
- Avoid repeatedly inspecting the final test set. Any strategy change after seeing it invalidates that holdout.
- Include realistic variable bid/ask execution, spread widening, slippage, commission, swap/rollover and stop gaps. If a cost cannot be modeled, disclose it and reject claims that depend on ignoring it.
- Report every trial, including failed experiments, to reduce selection and survivorship bias.
- Compare candidate strategy to no-trade and simple baselines. Reject strategies whose apparent edge disappears under modest cost stress.
- Require a meaningful sample across multiple regimes. A preliminary gate is at least 100 out-of-sample closed trades plus at least 3 months of forward paper operation; this is a minimum screening gate, not proof by itself. Sparse strategies need longer observation.
- Use bootstrap or other uncertainty estimates for expectancy and drawdown. If uncertainty still includes no edge, remain in research.

## 5. Model and supervisor governance

Models are research assistants and proposal generators, never authorities over capital or safety rules.

- Provider-neutral model gateway: each adapter has explicit timeout, token/cost budget, schema, provenance and health state. API keys stay in environment secrets and are never written to logs or memory.
- Main model may explain market context and submit a structured proposal. It cannot place orders directly, edit limits, sign approvals or change its own score.
- Independent deterministic policy checks every proposal. An independent supervisor model may critique rationale, data consistency and policy adherence, but cannot override deterministic rejection.
- Two consecutive operational/policy failures, or three within a rolling 20 proposals, revoke proposal authority and move the agent to quarantine. Transport outages, provider rate limits and stale external services are infrastructure faults, not model misconduct.
- Market losses alone are not automatically model misconduct; classify forecast error, execution error, data error and policy violation separately.
- Recovery is staged: diagnose cause, fix or change model/version, shadow evaluation, then limited paper probation. Three winning trades never restore autonomy. Require a statistically meaningful shadow/paper sample and explicit policy compliance.
- Keep an append-only event ledger with proposal, model/provider/version, prompt/template version, input data IDs, response, validation, supervisor decision, execution simulation, costs and outcome. Store no secrets or unnecessary personal data.
- Memory is an auditable research record, not a mechanism for training a model automatically. Store lessons with evidence, confidence, scope and expiry; prevent leakage of future outcomes into past decisions.

## 6. Risk controls: proposed conservative paper defaults

These are proposed policy values for the next implementation phase, not a claim that every limit is already enforced in code. Keep them configurable and independently tested.

- Risk budget per paper trade: start at 0.10% equity; do not exceed 0.25% during initial validation.
- Aggregate open stop-risk: maximum 0.50% equity.
- Daily realized plus open loss stop: 1.0% equity; weekly stop: 2.0%; peak-to-trough drawdown stop: 5.0% pending calibration.
- Any missing, stale, contradictory or unverified market data: no new position. Existing risk is managed only under deterministic fail-safe rules.
- No martingale, grid averaging into losses, loss-recovery sizing, unlimited leverage or strategy-specific bypass.
- Circuit-breaker activation latches. Re-enabling requires a recorded review; the model cannot clear it.
- Risk is sized from stop distance and conservative costs, not from desired income.

## 7. Build order — avoid architecture before evidence

**Phase A — trust the data:** provider adapters, freshness/independence checks, immutable provenance, tick/bid/ask history, reproducible imports.

**Phase B — trust the simulator:** correct contract/account-currency conversion, margin and financing, bid/ask tick replay, stop/limit fill rules, partial fills and stress costs.

**Phase C — test for edge:** benchmark strategies, nested walk-forward selection, untouched holdout, uncertainty estimates, full experiment ledger and cost sensitivity.

**Phase D — supervised paper operation:** model gateway, independent policy/supervisor, quarantine/recovery, durable scheduling, restart/replay, alerts and human pause.

**Phase E — evidence review:** long forward paper run in the target Android/host environment, independent audit and written go/no-go. Version 1 has no live execution route.

Do not build a complex multi-agent swarm, dashboard polish or automatic strategy optimizer before Phases A–C produce trustworthy evidence. Complexity is not edge.

## 8. User-side responsibilities

The user should only need to:
- Keep essential living and pet-care money outside trading capital.
- Provide/authorize access to the intended market-data source and run the first target-environment verification when asked.
- Keep API keys in local environment secrets; never paste private keys into chat or commit them.
- Review exceptional safety decisions and any future request to change a hard risk limit.
- Continue a parallel non-trading income search and maintain contact with trusted people.

Everything else should be automated only after its failure behavior is tested. The user must retain a simple pause/stop control.
