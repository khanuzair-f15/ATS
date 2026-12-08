# matching

## Purpose and responsibilities

Schema-free matching prototypes for Track C resume matching (Gate 2
workstream T3, JI-PROMPT-2026-12-08-05): the signed match-cursor codec,
NULL-aware keyset pagination, IDF rarity weights and integer scoring,
scoring shapes A/B over a frozen synthetic corpus, and the global
match-admission bound. This package implements the Gate 1 frozen
matching contract as pure prototypes; persistent schema, provenance
storage and the `POST /api/match` route arrive at Gates 3-4.

## Files contained in this directory

- `__init__.py` — package marker re-exporting the five modules.
- `cursor.py` — `m1:` signed cursors: domain-separated MAC + salted
  skill fingerprint, kid rotation, W4 validation order and restart
  codes, bound-field enumeration (`BOUND_FIELDS`, `PARAMETER_BINDINGS`).
- `keyset.py` — `final_score DESC, sort_at DESC NULLS LAST, id ASC`
  keyset: SQL predicate builder with explicit NULL branches plus the
  pure-Python reference (`is_after`, `page_after`).
- `idf.py` — frozen `idf1000_ln_v1` weights and single-floor integer
  scoring with proven int64/int32 bounds.
- `shapes.py` — deterministic 125K synthetic corpus (seed 20261208),
  W1 query classes, shape A / shape B / uncapped reference, recall and
  capped-sequence-overlap metrics against the accepted thresholds.
- `admission.py` — at-most-2 concurrent match executions: two
  transaction-scoped PostgreSQL advisory locks, plus the pure-logic
  `AdmissionGate` twin for offline tests.
- `boundary.py` — API-boundary validation (C6): generic skill-set
  rejection against the pinned dictionary's visible set, sort-mode
  freeze, log-safe cursor summaries, limiter-rejection state mapping.
- `README.md` — this file.

## Subdirectories and their responsibilities

None.

## How the components work

A match request canonicalizes its skill set, computes the salted
fingerprint, and scores candidates with frozen integer weights under
the pinned `(dict_version, weights_epoch)`. Shape A scores every
candidate; shape B pre-ranks by overlap count to 5,000 and rescores
exactly (conditional on the recall/overlap thresholds — see
`plans/track-c-resume-matching/gate2-t3/`). Pages continue through
signed cursors binding every result-affecting parameter; validation
follows the W4 order (structure, kid, MAC, fingerprint, dict, epoch,
query) and restarts fail-closed with W4 codes. Admission (two advisory
locks) bounds global match concurrency before candidate generation.

## Dependencies and interfaces

- Standard library only, plus `asyncpg` connection objects passed to
  `admission.try_acquire_pg` (duck-typed via `PgConnection` protocol).
- `keyset.keyset_predicate` emits PostgreSQL `$n` placeholders over
  columns `final_score`, `sort_at`, `id`.
- No database access at import time; no hosted/Supabase access anywhere
  in this package. Disposable PostgreSQL only for db-marked tests and
  benchmarks.

## Configuration

None. Key material (`KeyBundle` secrets, session salts) is supplied by
callers; production provisioning is Track F (DEP-C-21). Constants:
cursor size caps 2048, salt minimum 16 bytes, admission slots 2,
advisory-lock namespace 20261208, score cap 5,000.

## Usage, development and testing instructions

Offline tests: `python -m pytest tests/skills/matching -m "not db"`.
Disposable-PostgreSQL tests:
`JOBINDEX_DATABASE_URL=postgresql://postgres@127.0.0.1:55436/<fresh_db> python -m pytest tests/skills/matching -m db`.
Benchmarks and design evidence live in
`plans/track-c-resume-matching/gate2-t3/`.

## Known limitations and maintenance information

- Prototypes only: no route wiring, no schema, no epoch storage; epoch
  servability is a caller-supplied callback.
- Shape B fails the accepted capped-sequence-overlap floor for
  mixed10/max200 and R@500 for mixed10 on the frozen synthetic corpus
  (measured; thresholds unchanged) — shape A remains the default.
- The 200-skill worst case is UNRESOLVED against the time targets
  until an uncontended measured pass exists (see M21 re-measurement).
- Hosted behaviour is not measured; all numbers are disposable or
  synthetic and labelled as such.

## Change history

- 2026-12-08 — Package created (Gate 2 T3): cursor codec, keyset, IDF,
  shapes, admission prototypes with offline + disposable-PG tests.
