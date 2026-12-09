# Documentation — Architecture Decisions, Schema, and Platform Inventory

**Purpose**: Authoritative source of truth for JobIndex architecture, data model, and platform scope.

**Responsibilities**:
- Architecture Decision Records (ADRs)
- Database schema specification
- Platform inventory (frozen, brief-exact)
- Build plan and mutation log

**Architecture**:
```
docs/
├── adr/
│   ├── 0001-tech-stack.md          # Python/FastAPI/Postgres/Playwright decision
│   ├── 0002-deduplication.md       # Blocking keys, similarity, precision-first policy
│   ├── 0003-scheduling-and-queue.md # Postgres SKIP LOCKED, tiered refresh, circuit breaker
│   ├── 0004-search.md              # Postgres FTS + pg_trgm, ranking, cursor pagination
│   ├── 0005-tenants-and-secrets.md # Platform coverage (A), tenant discovery (B), 500k benchmark (C)
│   └── 0006-frontend-api-contract.md # Public API contract, Next.js frontend, publication policy (Accepted, backend implementation only)
├── benchmark/                       # S4-D large-scale search performance verification docs
│   ├── README.md                    # This folder index
│   ├── DATASET_METHODOLOGY.md       # 500k synthetic dataset generation
│   ├── WORKLOADS.md                 # 17 search workloads inventory
│   └── MEASUREMENT_METHODOLOGY.md   # Warm-up/measured protocol, acceptance criteria
├── openapi.yaml                    # Versioned public API contract (GET /v1/jobs, /v1/jobs/{id}, /v1/sources, /v1/coverage)
├── brief-platforms.txt              # Frozen manifest: 58 ATS + 20 BOARD = 78
├── platforms.md                     # v1.0 — 78 rows with class, wave, transport, coverage
├── schema.md                        # v2 — Complete DB schema with invariants
├── database/
│   └── SQL-QUERIES-README.md       # Source inventory of SQL statements, migrations, and measurement limits
├── track-d/                         # Track D permanent error register, 78-platform coverage matrix, closure review, Step 6 handoff
│   ├── README.md                    # Folder index and register-maintenance procedure
│   ├── ERROR_AND_DEFECT_REGISTER.md # Permanent error/defect register (187 entries, ERR-D-2026-001…187)
│   ├── error_register.json          # Machine-readable register twin
│   ├── PLATFORM_COVERAGE_MATRIX.md  # Authoritative 78-platform coverage matrix
│   ├── TEST_COLLECTION_RECONCILIATION.md # Skipped-test ledger + S1 guard reconciliation
│   ├── FINAL_CLOSURE_REVIEW.md      # Consolidated Track D closure review
│   └── STEP6_HANDOFF.md             # Step 6 central-integration handoff
└── README.md                        # This file
```

**Key Documents**:

### `brief-platforms.txt` (Frozen Manifest)
- **Authority**: Single source of truth for platform names
- **Format**: `<family>\t<exact platform name>` (family: ATS | BOARD)
- **Totals**: ATS = 58, BOARD = 20, total = 78
- **Immutable**: Changes require `plans/MUTATIONS.md` entry

### `platforms.md` (v1.0 — Brief-Exact Inventory)
- 78 rows matching `brief-platforms.txt` row-for-row (both directions)
- Columns: Platform, Family, Class (C1–C4), Wave (S3/S7/S8/S10/S11/S12/S13), Transport, Auth, Risk, Coverage
- **Coverage states**: `outstanding` (Phase 0), `implemented`, `tested`, `verified`
- **Wave ownership**: S3=1, S7=10, S8=6, S10=8, S11=7, S12=20, S13=26 (sums to 78)
- **Class distribution**: C1=11, C2=21, C3=26, C4=20
- **No EX class** — All 78 required (ADR 0005 §A)
- **Coverage is generated** — `jobindex.cli coverage` (S2+) regenerates from DB evidence

### `schema.md` (v2 — Complete DB Schema)
- 7 tables, 14 enums, all constraints, indexes, triggers, views
- Invariants encoded as CHECK constraints and deferred triggers
- Closure state machine: `unverified → open → stale → closed`
- **Invariant**: Failed/incomplete fetch never closes a job
- **Liveness**: Deferred triggers on `job_occurrence.is_live` and `job.status`
- **Canonical consistency**: `job_cluster.canonical_job_id` is authority
- **S1 baseline**: Explicit table set (§13) — no queue/dedup tables

### [`database/SQL-QUERIES-README.md`](database/SQL-QUERIES-README.md)
- Searchable inventory of SQL-bearing application paths, generated SQL families, migrations (0008–0011, including pending liveness and counter migrations), scripts, tests and Supabase Cron
- Distinguishes source SQL, PostgreSQL-dialect SQLAlchemy compilation, and captured/measured database evidence
- Reports static census counts, relevant existing indexes and the limits of static query resolution

### `openapi.yaml` (Public API Contract — v1.0.0)
- Versioned, stable read-only public contract
- `GET /v1/jobs` — search open canonical jobs with signed, versioned cursor pagination
- `GET /v1/jobs/{id}` — single canonical job with occurrences and attribution
- `GET /v1/sources` — published sources under the deny-by-default allowlist
- `GET /v1/coverage` — aggregated public coverage statistics
- Defines request parameters, response schemas, nullable fields, examples,
  validation rules, limits, and error responses
- Description-based search restricted pending content-policy approval

### ADRs (Architecture Decision Records)
| ADR | Title | Status | Key Decision |
|-----|-------|--------|--------------|
| 0001 | Tech Stack | Accepted | Python/FastAPI/Postgres/Playwright |
| 0002 | Deduplication | Proposed | Blocking keys, precision-first, Wilson 95% LB ≥ 0.95 |
| 0003 | Scheduling & Queue | Accepted | Postgres SKIP LOCKED, tiered refresh |
| 0004 | Search | Accepted | Postgres FTS + pg_trgm, cursor pagination |
| 0005 | Tenants & Secrets | Accepted | A=78 platforms (contractual), B=8-10k tenants (feasibility), C=500k (benchmark) |
| 0006 | Frontend & API contract | Accepted (backend only) | Public OpenAPI contract; Next.js frontend; deny-by-default publication; keyset + signed cursors; 5s UI polling; security and perf criteria |

**Verification**:
- `scripts/verify_phase0.py` — Asserts manifest ↔ inventory row-for-row, class/wave sums, schema refs
- `tests/test_schema_parity.py` — ORM ↔ `docs/schema.md` column parity
- `tests/test_platform_inventory.py` — 78 rows, correct class/wave, all `outstanding`

**Mutation Protocol**:
- All changes to plan, inventory, or schema require `plans/MUTATIONS.md` entry
- Silent reordering or substitution is a process defect
- Platform name changes are scope changes, not edits

**Runtime documentation**

See [coverage](coverage.md) for connector evidence, [the Greenhouse guide](connectors/greenhouse/README.md) for board onboarding, and [the acceptance audit](../S3C2_FINAL_ACCEPTANCE_AUDIT.md) for the Production gate. The seven-table schema description above refers to the S1 baseline. Later migrations through 0007 add serverless execution and strategy coordination. Confirm the frozen inventory with `python scripts/verify_phase0.py`.

**Future Documentation Requirements** (planned):
| Step | Document | Description |
|------|----------|-------------|
| S2 | `docs/adding-a-connector.md` | "Add a platform in an afternoon" guide |
| S9 | `docs/dedup.md` | Labeled set, threshold sweep, failure modes |
| S14 | `docs/coverage.md` | Per-platform status, live example, forecast vs measured |
| S14 | `docs/nfr.md` | Actuals vs targets with queries |
| S15 | `docs/runbook.md` | Add/disable source, read failures, rotate credentials |
| S15 | `docs/cost-model.md` | Arithmetic at 500k jobs / 6-24h refresh |
| S15 | `docs/limitations.md` | Top 5 fragility risks + mitigations |

---

## Folder documentation rule (permanent)

Every newly created authored project folder and subfolder must contain its own
`README.md`. This applies to frontend, backend, workers, packages, tests, tools,
scripts, configuration and documentation directories.

Each directory README must document:

1. Purpose and responsibilities.
2. Files contained in that directory.
3. Subdirectories and their responsibilities.
4. How the directory's components work.
5. Dependencies and interfaces.
6. Relevant configuration.
7. Usage, development and testing instructions.
8. Known limitations and useful maintenance information.
9. A dated change history describing changes and their reasons.

Whenever a folder's files, responsibilities or interfaces change, update its README
accordingly. Whenever subdirectories are added, removed or reorganized, update the
parent README. Where an existing directory is modified but lacks folder documentation,
add an appropriate README during implementation. Exclude generated, vendor, virtual
environment and cache directories. Never put credentials or sensitive information in
documentation.

Future implementation plans must include folder-level README creation and update tasks.
Propose an automated offline documentation completeness check for future implementation.

The [Stage I.11 checkpoint](audit/overnight-optimization/I11_CHECKPOINT.md) records the local search acceptance gate and its outstanding evidence.
