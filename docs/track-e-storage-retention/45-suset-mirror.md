# 45 — SUSET GUC mirror fix: deadlock_timeout removal + 40P01 classification (§60)

Date: 2026-12-10. Status: **pass** (disposable PG16+PG17, non-superuser
role). Hosted: **not measured**. Decision: D-E-38. Commit: `b1c25d3`
(local; rides next preservation batch). Collection: **412**.

## 1. Finding (B73, mirrored)

Track B's Workstream F found its vendored `storage_admission` issued
`SET LOCAL deadlock_timeout = …`. `deadlock_timeout` is a **SUSET** GUC:
only superusers may set it. Under a hosted-faithful non-superuser role
every such call raises 42501 (permission denied), crashing admission;
superuser test roles masked it. B removed the SET and classified 40P01
(deadlock_detected) with admission timeouts.

Canonical E code carried the same defect at **four sites** in
`src/jobindex/db/retention.py`:

| Site | Path |
|---|---|
| `prune_closed_job_occurrences` batch loop | P2 pruning |
| `evict_closed_jobs` batch loop | P1 eviction |
| `_set_admission_timeouts` | admission reserve/revalidate, lone reserve/revalidate/release, op reservations, refresh (all callers) |
| `shed_tombstone_fields` batch loop | tombstone field-shedding |

Under the hosted app role, every E admission, eviction, prune and shed
batch would have crashed on its first statement — the same failure class
as B73, wider blast radius.

## 2. Audit of remaining GUC / superuser reliance

- Remaining `SET LOCAL` in E-owned code: `lock_timeout` and
  `statement_timeout` only — both USERSET, settable by any role.
  (`strategy_worker.py` also sets only USERSET GUCs:
  lock/statement/idle_in_transaction_session_timeout.)
- No `session_replication_role`, `pg_terminate_backend`, VACUUM/REINDEX
  execution, or extension creation in E paths. `pg_stat_activity` /
  `pg_stat_user_tables` reads are permitted for non-superusers (rows for
  other backends may be partially masked; no error).

## 3. Fix (smallest complete change)

1. Removed all four `SET LOCAL deadlock_timeout` statements.
2. Added `"40P01"` to `_TIMEOUT_SQLSTATES` (was `{55P03, 57014}`), the
   single classification point behind `_is_timeout`, which every E
   batch/admission handler already funnels through.
3. Corrected the module docstring (it previously claimed
   `deadlock_timeout` was raised above `lock_timeout`).

Semantics: with the server-default `deadlock_timeout` (1 s) below
`lock_timeout` (2 s), a contention cycle now aborts as 40P01 instead of
resolving as a lock timeout. PostgreSQL has already rolled the
transaction back, so classifying 40P01 with timeouts preserves the
existing contract exactly: fail-closed deferral, no partial charge,
exactly-once intact, batch retry bounded by the existing
consecutive-timeout stop rules. Gate C lock order unchanged (no new lock
positions; the ordered acquisition that prevents most cycles is
untouched).

## 4. Verification (pass, disposable)

Fresh databases `s60_pg16` / `s60_pg17` at explicit revision
`0027_change_event_index_diet` (read back), PG16.16 + PG17.12 harnesses.
New regression file `tests/db/test_suset_nonsuperuser_db.py` (3 tests)
runs through a separate engine logged in as `e_app_s60`
(NOSUPERUSER, BYPASSRLS, granted table access — Supabase `postgres`-role
semantics):

1. Role sanity: `rolsuper = false`; `SET LOCAL deadlock_timeout` raises
   42501 — proves the SUSET block is real for this role.
2. E paths as non-superuser, no permission errors: lone
   reserve → revalidate (growth) → release; storage-operation
   reserve → release; footprint snapshot; `refresh_lone_footprint`;
   `reconcile_storage_budget`; `evict_closed_jobs`;
   `prune_closed_job_occurrences`.
3. Deadlock handling: a genuine 40P01 forced by inverted lock order
   (harness only: budget row vs retention_state row) is classified by
   `_is_timeout` as a timeout; product-path contention (budget lock held
   externally) makes `reserve_lone_board` defer fail-closed with
   `reserved_bytes` unchanged and zero reservation rows written — no
   crash, no partial charge.

Results: new file **3/3 PG16, 3/3 PG17**. Affected suites PG16:
lone+reconciliation+crash+D4 **29/29**; admission+safeguards+eviction+
P2+retry-bound **39/39**. PG17 spot: lone+safeguards+admission **24/24**.
Ruff clean; Mypy clean on `retention.py`. Collection **412**
(409 + 3 new). One test-authoring correction during development
(`release_storage_operation` must be called inside the reservation TTL;
expiry-then-release returning False is correct exactly-once behavior).

Skipped / not measured: Gate C matrix re-run (no new lock positions;
rides E-R10/Phase 5); hosted execution (not measured — hosted app role
is non-superuser by Supabase design, which is exactly the condition
verified here); B's vendored copy replacement (B-owned; canonical
semantics now match B73's fix, so replacement is safe).

## 5. Candidate prep record (B final candidate)

- B final candidate: **`3492041`** (B73), superseding `d7960d77`
  (B68). Chain head `0035_reconcile_sweep`; includes B53 flag-OFF, B60
  `0034_poll_anchor`, B61 sweep, B63–B65 fixes, B64 -07/-08/-09,
  B73 SUSET fix. Full regression on that SHA: offline 1,434/1,434;
  DB 418/420 both engines (4 timing-class failures → controlled-load
  re-verification at integration gate).
- B cumulative DB collection **420** is recorded as a B-side reference
  only. The integrated guard count is re-measured once on the assembled
  candidate (file 25 procedure); track counts are never summed.
- Migration allocation unchanged from §59-era record: E 0025 → E 0026 →
  B 0027–0035 → E index-diet 0036 → D 0037 → F 0038–0041 → C 0042–0043
  (final numbers/down_revisions verified at assembly).
- E-R10 acceptance addition: non-superuser role execution of all E paths
  is now regression-covered; integrated run must execute under the
  candidate's final role grants (F positive grants land with the
  operator patch), not superuser.

## 6. Status after §60

G5 **partial**; E-R06 armed; E-R08 open pending E-R10 integrated
closure. Freeze blockers unchanged: Uzair change-event policy decision,
E-R08 integration, E-R10, Gate 5 realized density, integrated chain +
Gate C rewiring + S1. Hosted untouched (0021, 152 jobs, extraction
off). No push in §60; rides next preservation batch with §58/§59.
