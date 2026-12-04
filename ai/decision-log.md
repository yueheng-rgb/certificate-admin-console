# AI Decision Log — candidate review required

This file is a scaffold, not a claim that the native AI evidence has already been exported. Replace each bracketed field with the real session ID from the native export and the actual commit SHA. Keep decisions that genuinely occurred; do not invent an AI mistake.

## Decision 1 — accepted implementation suggestion

- Decision: Use FastAPI + SQLite for the assessment implementation, with explicit SQLite transactions and tenant-scoped queries.
- Rationale: The assessment permits Python and SQLite; this keeps the product runnable with a small dependency footprint.
- Session ID: [fill from native AI export]
- Verification evidence: `tests/test_acceptance.py` (A1, A2, A3, A7); `README.md` data/concurrency notes.
- Commit: `e8d2be4` (backend/API implementation)

## Decision 2 — verification/correction record (candidate review required)

- Decision: Enforce idempotency in the backend using a tenant-scoped key, request hash, transaction, and unique enrollment constraint; do not rely on a disabled frontend button as the correctness boundary.
- Rationale: Clients can retry after timeouts or submit concurrently, so the server must enforce the invariant.
- Evidence status: This build interaction did not establish a specific erroneous AI suggestion that was rejected. This entry records the design correction and its verification; it must not be represented as an AI mistake. If the native session contains a genuine rejected/corrected suggestion, replace this note with that exact evidence. Otherwise follow the assessment's instruction to show verification rather than fabricate an AI mistake.
- Session ID: [fill from native AI export]
- Verification evidence: A2 concurrent retry and A3 key-misuse tests.
- Commit: `e8d2be4` (backend/API implementation); `70fec49` (acceptance tests)

## Decision 3 — scope/design tradeoff

- Decision: Use SQLite WAL and batched streaming for the assessment's 100,000-row export, while documenting PostgreSQL as the production choice for higher write concurrency.
- Rationale: SQLite is explicitly permitted and simplifies the one-command local assessment build; it is not presented as the final high-concurrency production database.
- Session ID: [fill from native AI export]
- Verification evidence: A6 100,000-row export test and list-read-while-export check.
- Commit: `70fec49` (load generator, A6 verification, and README)
