# tests/skills/matching

## Purpose and responsibilities

Tests for the schema-free matching prototypes in
`src/jobindex/skills/matching/` (Track C Gate 2 workstream T3,
JI-PROMPT-2026-12-08-05): cursor codec, NULLS LAST keyset, IDF bounds,
scoring shapes A/B, admission bound, and disposable-PostgreSQL proofs.

## Files contained in this directory

- `__init__.py` — package marker.
- `test_cursor.py` — round-trip, cross-session fingerprint inequality,
  per-bound-field tamper matrices (unsigned + re-signed), kid/salt
  rotation, W4 restart mapping, unbound-parameter enumeration check.
- `test_keyset.py` — Python-reference walks vs brute-force order,
  dated→NULL transition, all-NULL and mixed pages, SQL text structure.
- `test_idf.py` — formula, floor rounding, guard boundaries, overflow
  bound proofs, formula-version rejection.
- `test_shapes.py` — frozen 125K corpus: shape A sequence equality vs
  the uncapped reference; shape B recall/overlap verdicts against the
  accepted thresholds (mixed10/max200 failures asserted, not hidden).
- `test_admission.py` — pure-logic slot semantics, 32-thread contention,
  fake-connection checks of the PostgreSQL helper's call pattern.
- `test_cursor_hardening.py` — C6: payload range rejection, mint-side
  ranges, strict-JSON filter hashing, kid-rotation deadline
  discipline, frozen DEP-C-21 test vectors.
- `test_boundary_validation.py` — C6: generic skill-set rejection
  (unknown/retired/restricted indistinguishable), sort-mode freeze,
  log-safe summaries, limiter-rejection → retryable-state mapping.
- `test_db_pg.py` — db-marked: keyset SQL ≡ Python reference on real
  PostgreSQL, admission cross-connection behaviour, statement-timeout
  cancellation and cleanup.
- `README.md` — this file.

## Subdirectories and their responsibilities

None.

## How the components work

Offline tests run without a database or network. `test_shapes.py`
builds the 125K corpus once per module (seed 20261208) so the
mixed10/max200 classes exceed the 5,000 cap. db-marked tests read
`JOBINDEX_DATABASE_URL`, refuse non-loopback hosts and protected
database names, and create/drop only their own `t3_`-prefixed tables.

## Dependencies and interfaces

- `pytest`, `asyncpg` (db tests only).
- Disposable PostgreSQL harness: PG16 on 127.0.0.1:55436, PG17 on
  127.0.0.1:55437 (Track E S8/S9 clusters); use a fresh database name
  per run, never a protected name.

## Configuration

`JOBINDEX_DATABASE_URL` for db-marked tests (loopback disposable DSN).
No other configuration.

## Usage, development and testing instructions

- Offline: `python -m pytest tests/skills/matching -m "not db"`
- Disposable PG:
  `JOBINDEX_DATABASE_URL=postgresql://postgres@127.0.0.1:55436/<fresh_db> python -m pytest tests/skills/matching -m db`
- Lint/types: `ruff check src/jobindex/skills/matching tests/skills/matching`
  and `mypy src/jobindex/skills/matching`.

## Known limitations and maintenance information

- The 125K shape tests take ~80 s (corpus generation + scoring); that
  is the cost of exercising E > 5,000 classes honestly.
- Shape B verdicts are corpus-specific (synthetic distribution); Gate
  4/5 must re-measure on the integrated corpus before any shape-B
  enablement.
- db tests prove disposable-cluster behaviour only; hosted pooler
  behaviour is not measured.

## Change history

- 2026-12-08 — Suite created (Gate 2 T3) with the matching prototypes.
