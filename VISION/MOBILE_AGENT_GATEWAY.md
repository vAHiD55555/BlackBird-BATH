# Mobile Agent and Model Gateway — Phase 1

## Objective

Build a provider-neutral agent runtime that can later be paired with a user-authorized Android control bridge. The first deliverable is deliberately narrower: a model gateway that can produce a strictly typed research signal without receiving device, broker, supervisor, database, or filesystem tools.

## Current implementation

`src/bath/model_gateway.py` provides an OpenAI-compatible chat-completions adapter with:

- HTTPS-only remote endpoints; plain HTTP is accepted only for loopback development.
- Explicit timeout, output-size and token limits.
- A configured symbol allowlist.
- JSON-only response parsing and an exact four-field schema: `symbol`, `side`, `stop_loss`, `rationale`.
- No model-controlled quantity, leverage, entry price, account state, or execution command.
- Validation against the supplied market snapshot; invalid, stale, future-dated, mismatched or unsafe signals fail closed.
- Secret-safe error messages; provider response bodies and credentials are not logged.

The output is a `ModelSignal`, not a `TradeProposal`. It cannot be submitted directly to the paper broker. A later deterministic planner must derive entry and quantity from verified quotes, account state and hard risk limits, then request the independent supervisor's signed approval.

## Configuration

Add these values to the local `.env` only. Never commit actual credentials:

```dotenv
BATH_MODEL_BASE_URL=https://api.example.com/v1
BATH_MODEL_API_KEY=
BATH_MODEL_NAME=
BATH_MODEL_TIMEOUT_SECONDS=20
BATH_MODEL_MAX_TOKENS=400
BATH_MODEL_MAX_SNAPSHOT_AGE_SECONDS=120
BATH_MODEL_ALLOWED_SYMBOLS=EURUSD,GBPUSD
```

The example URL is a placeholder. Use a provider endpoint that implements the OpenAI chat-completions API. The gateway is not yet wired into the broker or CLI.

## Mobile control boundary

The Android bridge is a separate capability and must not be conflated with model inference. The intended design is:

1. A local Termux bridge exposes a narrow, authenticated tool API.
2. The agent runtime receives only explicitly granted tools (initially read-only status, screenshots, logs and selected file reads).
3. Every tool has a declared risk class and auditable request/response record.
4. App installation, file modification, shell execution, account changes, external submissions and financial actions require explicit user confirmation.
5. The model never receives unrestricted shell access, signing keys, broker credentials, or direct database credentials.
6. Revocation, pause and kill controls remain available to the user.

The bridge protocol and Android-side implementation are not yet present. This phase does not claim that ChatGPT itself is connected to the phone.

## Persistence plan

- Keep the existing SQLite hash-chained paper event ledger as the canonical trading audit record.
- Use PostgreSQL only for shared agent sessions, memory records, evaluations and operational metadata after credentials have been rotated and a least-privilege database role is provisioned.
- Do not store API keys, supervisor signing keys, bearer tokens or raw secrets in agent memory.
- Use TLS, bounded connection/query timeouts, schema migrations, retention rules and append-only audit semantics for PostgreSQL.
- The model gateway does not connect to either database.

## Verification and release gates

- Unit tests use a local fake OpenAI-compatible endpoint; no external model key is required.
- The gateway remains proposal-only and is not enabled for unattended paper operation.
- Before adding a mobile bridge: threat model, local-only binding by default, per-tool authorization, request size/time limits, replay protection and explicit confirmation for side effects.
- Before using PostgreSQL: rotate the exposed credential, create a restricted role/database, verify TLS and network reachability from the target runtime, then add integration tests without embedding credentials in the repository.
- No live broker or live execution path is permitted in BATH v1.
