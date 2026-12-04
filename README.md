# Certificate Admin Console

A small multi-tenant certificate administration product built for the Ocean AI Labs Beijing technical assessment brief. The implementation covers the product build scope and acceptance scenarios A1–A7. **The candidate-only written answers in Section 6 are intentionally not completed by AI.**

## Stack

- Frontend: React 18 + Vite
- Backend: Python 3 + FastAPI
- Database: SQLite file database with WAL mode, foreign keys, indexes, and explicit write transactions
- Tests: pytest + FastAPI TestClient

FastAPI supports SQLite through its SQL database integration; SQLite is used here as the assessment permits a relational file database. See the [FastAPI SQL database guide](https://fastapi.tiangolo.com/tutorial/sql-databases/).

## One-command startup

### Windows

From the project directory, run:

```bat
start.bat
```

### macOS / Linux

From the project directory, run:

```bash
./start.sh
```

The startup script creates a Python virtual environment if needed, installs declared Python dependencies, installs frontend dependencies if needed, starts the API, initializes the database and demo records, and starts Vite.

- Frontend: http://127.0.0.1:5173
- API: http://127.0.0.1:8000
- Interactive API docs: http://127.0.0.1:8000/docs

Stop the frontend terminal and the API terminal/process to stop the app. The Windows launcher opens the API in a second terminal.

## Demo actors

There is no production login UI. The UI actor selector sends the selected token in `X-Actor-Token`.

| Actor | Tenant | Time zone | Demo token |
|---|---|---|---|
| alice@east.test | Tenant East | Australia/Sydney | `alice-east-token` |
| bob@west.test | Tenant West | Australia/Perth | `bob-west-token` |

Both tenants have a `Safety 101` course, an `Alex Lee` learner, and completed, incomplete, and already-certified enrollment cases. Demo data is initialized only when the database has no tenants.

## Implemented workflows

- Certificate list with learner/serial search, stable sorting, pagination, loading, empty, and error states.
- Tenant actor selection in the UI.
- Bulk issue by course with per-learner `issued`, `skipped`, and `failed` outcomes.
- Required idempotency key handling. A matching retry returns the stored result; reuse with a different request body returns HTTP 409.
- Certificate detail, revocation confirmation, and audit events.
- Tenant-local issue date and datetime display.
- CSV export preserving the current search and sort. The CSV includes learner name, course title, serial number, and tenant-local issue date.
- CSV export streams rows in batches of 2,000. SQLite WAL allows list reads while the export holds a read cursor.

## Acceptance scenario verification

Run the automated suite:

```bash
./verify.sh
```

On Windows:

```bat
verify.bat
```

The tests map to the assessment scenarios:

| Scenario | Verification |
|---|---|
| A1 Tenant isolation | Bob cannot read East certificate details or issue against an East course; no West side effects are created by the rejected request. |
| A2 Retry safety | Sequential and concurrent requests with the same tenant/key/body return one operation result; only one new certificate and one issuance audit event are created. |
| A3 Key misuse | Reusing a key with a different course payload returns HTTP 409 and does not replace the original result. |
| A4 Learner outcomes | Eligible learner is issued; incomplete and already-certified learners are skipped with reasons. |
| A5 DST and local date | Same UTC instant displays as `2026-01-11 00:30` in Sydney and `2026-01-10 21:30` in Perth; local date is used for date sorting and CSV. |
| A6 Export growth | Test creates 100,000 generated certificate rows, exports twice, checks row count and stable tie ordering, and verifies list access while an export-style read cursor is open. |
| A7 Revocation audit | First revoke changes status and writes one event; repeat revoke does not add another event. |

### A6 manual data generation

The quick-start dataset remains small. Only run this command when you want the large export dataset:

```bash
python scripts/generate_100k.py --tenant east --count 100000
```

The command generates deterministic `A6-...` learners, enrollments, and certificates for the selected tenant. It deliberately gives generated rows equal issue timestamps to exercise deterministic tie ordering. To test West instead, use `--tenant west`.

The test suite includes the 100,000-row path; run `pytest -q tests/test_acceptance.py::test_a6_export_100k_stable_and_list_works_while_cursor_is_open` for only A6.

## API outline

All endpoints except `/api/health` require `X-Actor-Token`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Health check |
| GET | `/api/me` | Actor, tenant, courses, and counts |
| GET | `/api/certificates` | Search, sort, paginate |
| GET | `/api/certificates/export.csv` | Streaming CSV export |
| GET | `/api/certificates/{id}` | Tenant-scoped detail and audit events |
| POST | `/api/certificates/bulk-issue` | Bulk issue; requires `Idempotency-Key` |
| POST | `/api/certificates/{id}/revoke` | Idempotent revocation |
| GET | `/api/audit` | Tenant-scoped audit list |

Example:

```bash
curl -H 'X-Actor-Token: alice-east-token' \
  'http://127.0.0.1:8000/api/certificates?q=Alex&sort=issued_at&order=desc'
```

## Data and concurrency notes

- Every read and write is tenant-scoped using the tenant resolved from the actor token. A foreign-tenant detail lookup returns 404.
- Bulk issue uses `BEGIN IMMEDIATE` to serialize SQLite writers. The idempotency record, per-learner certificate inserts, and issuance audit events commit in the same transaction. A retry waits for the first writer and then reads the committed result.
- The idempotency key is unique within a tenant. The request body hash is checked before any second operation can execute.
- A unique enrollment-to-certificate constraint is a second line of defense against duplicate issuance.
- Revocation status change and audit insertion share one write transaction. Repeated revocation is a no-op for audit purposes.
- Certificate list and export sort by tenant-local calendar date for `issued_at`, then by immutable certificate ID as a stable tie-breaker.
- CSV uses a streaming response and fetches 2,000 records per batch rather than materializing the entire export in application memory.
- SQLite is suitable for this local assessment build. For a high-write multi-process production service, use PostgreSQL and keep the unique constraints/transactional idempotency design.

## Known limitations and risks

- Demo actor tokens are intentionally static and are not production authentication. The assessment explicitly does not require a production login system.
- SQLite serializes writers. WAL allows concurrent readers during an export, but high write concurrency across many application workers should move to PostgreSQL.
- The UI is a focused assessment console, not a production design system. No cloud deployment, notifications, or unrelated features are included.
- The bulk issue endpoint records a per-learner failure if an individual insert hits an integrity constraint; unexpected infrastructure errors roll back the whole operation.
- The UI creates a fresh idempotency key for each user-initiated bulk operation. Network retry of one operation should reuse the same key; the API supports that, but the demo UI does not persist a key across browser reloads.
- CSV output is UTF-8 with BOM for spreadsheet compatibility.

## AI evidence and candidate-owned material

See `ai/` for the session index, decision-log scaffold, and completeness declaration. This generated project does **not** claim that a native ChatGPT session export or external IDE agent activity logs have been attached. Add the original exports from the tools actually used, then complete the index and declaration accurately. Do not fabricate missing transcripts or activity logs.

`written-answers.md` is intentionally left for the candidate to complete independently. The assessment brief prohibits AI assistance for all of Section 6, including translation and proofreading.

## Validation status

The backend acceptance suite was run successfully in the build environment. The frontend JSX syntax was checked, but a Vite production build could not be run in that environment because the React/Vite packages were not cached and outbound package installation was unavailable. Run the one-command startup or `npm install && npm run build` in `frontend/` on a network-enabled machine to complete the frontend build check.

## Git

The repository is initialized with implementation commits. Before submission, review the complete history and create a final commit containing any candidate-owned changes and evidence exports. Do not submit this scaffold as if it were a timed interview transcript; the interview instructions require a complete, truthful record of the actual work session.
