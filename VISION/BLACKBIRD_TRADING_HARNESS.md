# BlackBird Trading Harness — BATH Vision

**Status:** Architectural direction approved  
**Runtime target:** Server (provider and region not selected)  
**Execution scope:** Paper trading only

## 1. Purpose

BlackBird is the trading harness: the shared execution, validation, observability, governance and recovery environment in which autonomous AI traders can operate.

BlackBird is not intended to prescribe how an AI must think, discover opportunities or construct strategies. It defines the market standards every proposed trade must satisfy and the constitutional invariants that no participant may bypass.

The harness should enable capable AI systems, not become an unnecessary strategy bottleneck.

## 2. Separation of responsibilities

### 2.1 Market Framework — common standards for every trade

The Market Framework defines the versioned, explicit and auditable standards used to validate all trade proposals, regardless of which AI, strategy or technique produced them.

A proposal is eligible for paper execution only after it passes every applicable required standard in the active framework profile. Standards are evaluated consistently and their outcomes are recorded.

The framework should cover, as applicable to the instrument and market:

- Instrument identity, contract specifications, tick/pip/lot precision and trading constraints.
- Market-data integrity, provenance, source independence, timestamp alignment, freshness and completeness.
- Market state, session/calendar status and tradability.
- Quote quality, bid/ask spread, liquidity and execution-cost assumptions.
- Entry, exit, stop, target and position-sizing validity.
- Exposure, portfolio concentration, aggregate risk and account-level impact.
- Slippage, commission, financing and other applicable costs.
- Strategy evidence, backtest integrity, no-lookahead discipline and out-of-sample validation where required by the operating mode.
- Execution result, reconciliation, accounting and post-trade measurement.

The exact checks must be instrument-aware and mode-aware. A standard that is not applicable must be explicitly marked not applicable with a reason; it must not be silently skipped. Framework profiles and versions must be identifiable in every decision record.

### 2.2 Constitution — one transparent governing law

The Constitution is the single authoritative source for system-wide invariants. It replaces scattered, overlapping and preference-based restrictions.

It must be concise enough to audit and complete enough to protect the system. At minimum it guarantees:

1. **Capital and account integrity:** no action may exceed the authorized account, exposure or risk boundaries.
2. **Data and evidence integrity:** no fabricated, corrupted, stale or materially inconsistent evidence may be represented as valid.
3. **Authorization integrity:** no AI may approve its own proposal or bypass the independent execution authorization path.
4. **Auditability:** proposals, framework results, approvals, rejections, fills, costs, state changes and model decisions must be traceable.
5. **Fail-safe behavior:** uncertainty, critical dependency failure, broken accounting or failed safety checks must stop the affected action safely.
6. **Recoverability and idempotency:** retries and restarts must not create duplicate orders, fills or accounting events.
7. **Human control:** an authorized operator can pause or stop paper operations and inspect the reason.
8. **Paper-only boundary:** this project has no live-money execution. No live broker, real-order route or hidden live-mode switch may be introduced.

Constitutional rules are not optional model preferences. Changes require explicit review, versioning, tests and an auditable record.

### 2.3 AI autonomy — freedom inside the Constitution and Framework

AI participants may independently:

- Research markets and generate hypotheses.
- Invent, combine, compare and retire strategies and techniques.
- Choose their own analytical methods and indicators.
- Disagree with other agents and submit competing proposals.
- Adapt parameters and propose new techniques based on evidence.
- Learn from wins, losses, rejected proposals and missed opportunities.

BlackBird must not impose arbitrary strategy preferences, hard-code a favored indicator or constrain an AI's reasoning merely because its method is unfamiliar.

AI autonomy does not include authority to alter the Constitution, falsify evidence, waive required framework checks, self-authorize execution or change the Paper-only boundary.

A failed trade or one losing sample must not automatically eliminate a technique. Technique evaluation should account for sample size, market regime, costs, drawdown, uncertainty and out-of-sample evidence.

## 3. Harness decision and execution flow

1. An AI independently identifies an opportunity and submits a structured proposal with its rationale and evidence.
2. BlackBird validates the proposal schema and records its origin.
3. The active Market Framework evaluates every applicable required standard.
4. The independent authorization and account-risk controls evaluate eligibility under the Constitution.
5. The Paper Broker executes only an authorized, valid proposal.
6. The ledger records the complete decision path, simulated fills, costs and resulting account state.
7. Monitoring and post-trade evaluation return evidence to the participating AI systems and technique research bank.

Every rejection must identify the failed standard or constitutional invariant. No model output can directly mutate broker state or bypass this flow.

## 4. Roles

- **BlackBird:** harness, framework validator, constitutional guardian, execution coordinator, auditor and recovery controller.
- **BATH:** paper execution, account state, accounting, event ledger and operational services.
- **AI traders:** autonomous research, opportunity discovery, strategy design and proposal generation.
- **Independent Supervisor:** authorization and account-risk enforcement; it is not a strategy author and cannot waive constitutional requirements.
- **AngryBird / Technique Bank:** research and learning environment for technique discovery, evaluation, ranking and evidence-based improvement.

Gemini may serve as a dedicated trade operator/agent when integrated: identify opportunities, provide reasoned proposals and communicate exit conditions. It remains an AI participant, not a privileged bypass around the harness.

## 5. Learning and performance governance

All proposals and outcomes—including rejected, losing, winning and missed opportunities—should be recorded with sufficient context for later analysis.

Technique scores should be evidence-weighted rather than based on a single outcome. Evaluation should consider sample size, regime, net costs, drawdown, risk-adjusted results, recency and out-of-sample performance. Negative results must be retained, not hidden. New or weakly evidenced techniques may be explored in paper/sandbox evaluation without being misrepresented as proven.

## 6. Server-first operating environment

The intended persistent runtime for BATH is a **server**, not an always-on process dependent on the Android phone.

The server choice, region, credentials and provider remain undecided. Do not provision a paid service or activate a timed trial until the deployment package, configuration templates, runbook, security review and basic tests are complete and reviewed.

The Android device remains a control and monitoring client. Secrets stay in server-side environment configuration and must never be committed to the repository or exposed in logs.

## 7. Delivery sequence

1. Reconcile this vision with the existing broker, supervisor, ledger and policy implementation.
2. Define the Market Framework interface, versioned profiles, standard result schema and complete decision report.
3. Define and test the single Constitution; identify and remove duplicated or non-constitutional restrictions without weakening safety.
4. Build the minimal server-ready paper runner that connects market data, AI proposals, framework validation, independent authorization and Paper Broker.
5. Add restart-safe scheduling, monitoring, recovery, kill/pause controls and operational reporting.
6. Validate the deployment package and basic tests before selecting/activating a server.
7. Integrate Gemini as an autonomous participant and AngryBird/Technique Bank as the learning environment.
8. Run a monitored paper soak and publish evidence-based performance reports.

## 8. Non-negotiable boundaries

- Paper trading only; no real-money orders.
- No AI bypass of the Market Framework or Constitution.
- No arbitrary restrictions on AI research or strategy design.
- No silent skipping of applicable standards.
- No claim of autonomous readiness, provider reliability or profitability without operational and statistical evidence.
- No server purchase or timed-trial activation before deployment readiness review.
