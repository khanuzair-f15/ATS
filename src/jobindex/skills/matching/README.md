# matching

## Purpose and responsibilities

Matching core for Track C resume matching: the signed match-cursor
codec, NULL-aware keyset pagination, IDF rarity weights and integer
scoring, scoring shapes A/B/B2g over a frozen synthetic corpus, the
global match-admission bound, the 200-skill quota class, C6 API
boundary validation, the Gate 4 match execution service behind
`POST /api/match`, and the artefact-resident skill picker. Implements
the Gate 1 frozen matching contract (section 5) as amended by C3
Decision 3 and the C6 security specs; Gate 4 evidence lives in
`plans/track-c-resume-matching/gate4/`.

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
- `quota.py` — 200-skill quota class (C3 Decision 3): class-aware
  admission (<=1 quota execution within <=2 total), shape policy
  (A_ARR / A-pruned / B2g), 2 s statement timeout, time gates
  (quota numerics `not_frozen` until V6 evidence).
- `boundary.py` — C6 API-boundary validation: generic skill-set
  rejection (unknown/retired/restricted indistinguishable), sort-mode
  freeze, log-safe cursor summary, limiter-rejection mapping.
- `service.py` — Gate 4 match execution: single-transaction snapshot
  reads, W4 cursor validation, admission, exact integer scoring
  (A_ARR / A-pruned proof+fallback / B2g), 5,000 cap, NULL-aware
  keyset paging, QF-13a page-1 503, allowlisted logging.
- `picker.py` — artefact-resident skill picker: sorted normalized
  label/alias index, bisect prefix range + substring fallback, no
  trigram index (S11 trade-off documented in GATE4_REPORT.md).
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

- Activation-disabled by default: `POST /api/match` serves only with
  `JOBINDEX_MATCH_ENABLED` plus dictionary/weights/key config; the
  quota class has its own flag, off until performance gates pass.
- Cursor `job_id` carries the F-3B-7 pinned encoding: `UUID.int`
  (128-bit unsigned) of the Gate 3 `job.id` uuid; bound field set
  unchanged. This supersedes the Gate 4 UUID-text encoding
  (RM-C-G4-01) at the overnight merge reconciliation.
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
- 2026-12-10 — Gate 4: quota class + B2g (C3), boundary validation +
  cursor hardening (C6), match service + picker + `POST /api/match`
  wiring (activation-disabled), UUID cursor positions.
