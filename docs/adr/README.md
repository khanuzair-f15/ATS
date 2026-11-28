# docs/adr — Architecture Decision Records

## 1. Purpose and responsibilities
This directory holds the JobIndex Architecture Decision Records (ADRs). Each ADR records a
significant architectural decision: its context, the options considered, the decision,
its consequences, and its reversal cost. ADRs are the project's decision memory and are
append-only once a status is assigned (Proposed → Accepted → Superseded).

## 2. Files contained in this directory
- `0001-tech-stack.md` — Python/FastAPI/Postgres/Playwright decision (Accepted).
- `0002-deduplication.md` — Blocking keys, similarity, precision-first policy (Proposed).
- `0003-scheduling-and-queue.md` — Postgres `SKIP LOCKED` queue, refresh tiers, circuit breaker (Accepted).
- `0004-search.md` — Postgres FTS + `pg_trgm`, ranking, cursor pagination; amended for
  approved-fields-only keyword search and no-400/403 ordinary keyword search (Accepted).
- `0005-tenants-and-secrets.md` — Platform coverage (A), tenant discovery (B), 500k
  benchmark (C), secret handling (Accepted).
- `0006-frontend-api-contract.md` — Public OpenAPI contract, Next.js frontend,
  deny-by-default publication, signed/versioned cursors, security and performance
  criteria (Accepted, backend implementation only; frontend implementation blocked pending owner approval).

## 3. Subdirectories and their responsibilities
None. This directory contains files only.

## 4. How the directory's components work
- Each ADR is a self-contained Markdown file with a header block (Status, Date, Affects,
  Deciders, Supersedes, Affects, Scope).
- ADRs are cross-referenced from `docs/schema.md`, `plans/jobindex-blueprint.md`,
  `docs/openapi.yaml`, `docs/README.md`, and `README.md`.
- Changing an accepted decision requires a new ADR or an explicit amendment recorded in
  `plans/MUTATIONS.md`.

## 5. Dependencies and interfaces
- `0004-search.md` depends on `docs/schema.md` §5 (`search_tsv`, indexes) and
  `docs/openapi.yaml` (search contract).
- `0006-frontend-api-contract.md` depends on `docs/openapi.yaml` and
  `plans/jobindex-blueprint.md` §4.
- Numbering is sequential; gaps are not reused.

## 6. Relevant configuration
None. No runtime configuration lives here.

## 7. Usage, development and testing instructions
- Read ADRs in numerical order when onboarding to the architecture.
- Before implementing a feature that touches an ADR's scope, re-read the relevant ADR
  and confirm the implementation does not contradict its decision.
- ADR statuses are governed by the project owner; engineering proposes amendments.
- No build step or test runs against this directory directly; `scripts/verify_phase0.py`
  validates schema references cross-cutting ADRs.

## 8. Known limitations and useful maintenance information
- `0006-frontend-api-contract.md` is Accepted for backend implementation only; `docs/openapi.yaml` is the accepted backend contract. Frontend implementation remains blocked pending project owner approval (required stop point).
- `openapi-spec-validator` and Spectral are not installed offline; OpenAPI validation is
  limited to PyYAML structural parsing plus manual ref/consistency checks.

## 9. Dated change history
- 2026-11-28: Amended as part of S4-B2 contract corrections — `0004-search.md` updated
  for approved-fields-only keyword search (issue 1) and `0006-frontend-api-contract.md`
  updated for canonical visibility predicate, pagination cursor content, salary
  semantics, and security caching/revocation controls (issues 2, 5, 6, 10).
