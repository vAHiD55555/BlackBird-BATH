# Phase 1C — Tamper-evident event ledger

## Implemented
- SQLite event storage with ordered sequence numbers.
- SHA-256 hash chain linking each event to its predecessor.
- SQLite triggers reject ordinary UPDATE and DELETE attempts.
- Integrity verification recomputes the entire chain.
- Appending is blocked when the existing chain fails verification.
- Existing Phase 0 databases are migrated and their prior events are chained.
- WAL mode and FULL synchronous writes are enabled.

## Security boundary
This is tamper-evident, not tamper-proof. A database owner with sufficient access can drop triggers or rewrite the entire database and recompute the unkeyed hashes. The chain detects accidental edits and partial/local tampering; stronger remote anchoring or keyed signatures are future hardening tasks.

## Verification
Unit tests cover ordering, append, NaN rejection, immutable triggers, tamper detection, append lockout and legacy-schema migration.


## Automated verification
The current ledger implementation passed the full 61-test Python 3.10 and Python 3.12 matrix. See [CI_STATUS.md](CI_STATUS.md).
