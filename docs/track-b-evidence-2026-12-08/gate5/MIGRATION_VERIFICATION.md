# B63 — Migration & Schema Verification (Workstream E, overnight directive §9)

Date: 2026-12-10. Candidate: `ji-2026-12-08-01-gate5` @ `f6b5138` (B66
head at verification start; B63 adds only the regression test + docs).
Chain under test: baseline `0001`→`0024_s7_coverage`, Track E `0025`
canonical storage seeded from E DDL verbatim (test setup only, as in
`tests/db/conftest.py::_E_S1_DDL`), then B chain `0026_limiter` →
`0033_lone_reservation_token`. Environments: disposable PG16.15
(:55497) and PG17.12 (:55498), loopback, `postgres` OS user, proxy
variables unset. Hosted NOT measured. No migration was executed
against hosted Supabase.

## Per-check verdicts (PG16 / PG17)

| Check | PG16 | PG17 | Notes |
|---|---|---|---|
| Fresh install: empty DB → 0024 → E 0025 seed → 0033 | PASS | PASS | head `0033_lone_reservation_token` |
| Downgrade B chain 0033 → 0024 | PASS | PASS | B tables 0, canonical trigger 0 after downgrade |
| Re-upgrade 0024 → 0033 | PASS | PASS | |
| Downgrade to `base` and back to 0033 | PASS | PASS | 1 table remains at base (`alembic_version`) |
| Upgrade from each predecessor 0026, 0027, 0028, 0029, 0030, 0031, 0032 → 0033 | PASS (7/7) | PASS (7/7) | fresh DB per predecessor |
| Index definitions | PASS | PASS | see index note below |
| Constraints (FK/unique/check) | PASS | PASS | 29 B-table constraints; `fk_ingest_generation_lone_reservation` present (E tables seeded first) |
| Canonical triggers exist (0028) | PASS | PASS | `cluster_has_canonical`, `job_cluster_membership_canonical` |
| Canonical triggers fire | PASS | PASS | valid canonical accepted; second canonical rejected (partial unique); canonical removal rejected (deferred membership trigger); non-member `canonical_job_id` rejected |
| RLS enabled on B tables | PASS | PASS | `relrowsecurity=true` on all 6 B tables; 0 policies = deny-by-default for non-owner roles (intended) |
| Privileges, roles created AFTER chain | PASS | PASS | `search_reader`/`search_limiter`/`anon`/`authenticated` hold no SELECT/INSERT/UPDATE/DELETE on B or S-1 tables; PUBLIC holds none |
| Privileges, roles created BEFORE chain | PASS | PASS | identical matrix; guarded REVOKEs idempotent under both orders |
| Default ACLs | PASS | PASS | `pg_default_acl` empty — later-created roles gain nothing by default |
| F bootstrap positive grants | PASS | PASS | `GRANT SELECT ON job TO search_reader` takes effect; `SET ROLE search_reader` reads `job`, denied on `rate_domain` |
| Schema parity ORM vs migrated DB | PASS (B scope) | PASS (B scope) | exceptions below |
| New regression test `tests/db/test_migration_b63_db.py` | PASS 3/3 | PASS 3/3 | head revision, RLS+PUBLIC, index/trigger/FK state |
| Impacted regression `tests/db/test_index_parity_db.py` | PASS 3/3 | not run | PG17 parity covered by B59 suites on merged tree |

## Index note (initial FAIL, resolved as harness error)

The first harness run flagged `rate_reservation_source_idx` missing.
Root cause: migration `0029_limiter_wal_opt` intentionally drops it
(approved C7/C8 WAL index removal, B14) and recreates
`rate_reservation_dispatch_idx` as a partial index
`WHERE state IN ('reserved','dispatched','completed')`. Verified in
catalog on both engines; the 0029 downgrade restores both original
indexes (exercised by the downgrade/re-upgrade cycle). No product
defect; the regression test now pins the post-0029 state.

## Schema-parity exceptions (all pre-B or by design)

ORM-vs-catalog column comparison shows zero diffs on B-owned ORM
tables (`job_enrichment`, `ingest_generation`,
`ingest_staged_posting`, `storage_budget_state`,
`storage_admission_reservation`). Documented exceptions:

- `source.claimed_task_token` — added by 0004 (pre-B), accessed via
  raw SQL claim fencing (`enrichment.py`), intentionally not an ORM
  attribute.
- `rate_domain`, `rate_reservation`, `rate_waiter` — no ORM models
  by design; `ratelimit.py` uses raw SQL throughout (39 `text()`
  call sites). Catalog definitions verified directly instead.
- `job_closure_candidates` — a VIEW (0001), not a table.
- `search_rate_limit_bucket` (0021), `serverless_execution_log`,
  `serverless_task_queue` (0004) — pre-B, outside Track B scope.

## Defects found

None in the migration chain. Two harness defects (probe inserted
NULL `canonical_job_id`; expected-index list predated 0029) were
fixed in the harness and are recorded here as evidence hygiene, not
product defects. No `PERF-2026-12-10-NN` identifier was required.

## Remaining blocker (not B63-caused)

The remote preservation branch still contains the stale files
`migrations/versions/0033_storage_footprint.py` and
`0034_e_s1_contract.py` (B58 deleted them locally; the remote
deletion approval expired — §39.68). Until both deletions land, the
remote tree carries two `0033` revisions and must not be used as a
migration source. This verification ran against the local candidate
tree, which is correct. Deletion re-issue is approval-gated (B66).

## Reproduction

```bash
# clusters (as postgres user; LD_LIBRARY_PATH to extracted libpq)
initdb -D <data> -U jobindex --auth=trust   # PG16 :55497, PG17 :55498
# per disposable DB (name must be disposable):
JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex@127.0.0.1:<port>/<db> \
  PYTHONPATH=src python -m alembic upgrade 0024_s7_coverage
# seed E 0025 DDL (tests/db/conftest.py _E_S1_DDL), then:
  python -m alembic upgrade 0033_lone_reservation_token
  python -m alembic downgrade 0024_s7_coverage   # and: downgrade base
# regression test:
JOBINDEX_DATABASE_URL=... PYTHONPATH=src \
  python -m pytest tests/db/test_migration_b63_db.py -q
```

Clusters stopped after the run; 0 test databases remain.
