# Q07 Evidence — Write amplification, freshness, sustainable capacity

**Date:** 2026-12-03 · **Method:** code-path review + existing lifecycle test evidence + measured capacity (Q06). Full 500K refresh cycles NOT run (time budget); all capacity statements labelled accordingly.

## Write-path review (`greenhouse_ingestion.py` re-ingest path, lines 196–254)

Observed behavior on re-ingest of an existing, unchanged posting:
- All content fields (title, company, description_hash, location, posted_at, content_hash, occurrence.title_as_posted/source_url/apply_urls) are **assigned but not updated when values are equal** — SQLAlchemy's unit of work value-compares on flush, so equal content emits no UPDATE.
- `occurrence.last_seen_at = now` and `job.last_checked_at = now` are new timestamps every cycle → exactly **1 occurrence UPDATE + 1 job UPDATE per unchanged posting per cycle**.

Disposition per spec: `last_seen_at` / `last_checked_at` are explicitly required freshness fields ("Do not stop freshness writes simply because content is unchanged"). These are the designed freshness writes, not amplification. **No change implemented** — trimming them would break freshness/liveness semantics.

Missing-posting handling: absences mark `is_live=False` (flush), then survivors are checked via one set-based query (`other_live`) before stale-marking — set-based, not per-row recomputation. Closure candidates come from the `job_closure_candidates` view scoped by source.

## Lifecycle invariants — verified by the passing suite (194 DB tests, 2026-12-03)

Relevant node IDs (all passing):
- `test_invariants.py::test_liveness_only_validates_affected_jobs`, `test_liveness_write_skew_across_isolation_levels[READ COMMITTED/REPEATABLE READ]`, `test_concurrent_deactivation_cannot_leave_open_job_without_live_occurrence`, `test_occurrence_delete_triggers_liveness`, `test_multiple_occurrence_changes_batch_validated`
- `test_invariants.py::test_partial_listing_does_not_close`, `test_closure_candidate_excludes_incomplete_listing/partial_listing/failed_fetch/abandoned_fetch`, `test_failed_fetch_never_closes`, `test_timeout_does_not_close`, `test_abandoned_fetch_does_not_close`, `test_reopen_path`, `test_absence_requires_confirmation...` (greenhouse), `test_explicit_closure_evidence`
- `test_greenhouse_ingestion.py::test_insert_repeat_changes_and_provenance` (unchanged-cycle semantics), `test_live_occurrence_on_another_source_protects_origin_job`
- `test_benchmark_generator.py::test_liveness_trigger_only_scans_affected_jobs`
- Idempotency: `test_invariants.py::test_change_event_idempotent`

No false-closure regression: every closure requires complete-listing + confirmation semantics per the above nodes.

## Refresh-cycle measurements — NOT RUN at full scale (labelled)

5–10 full-dataset refresh cycles were NOT executed (time budget; a 500K cycle is a multi-hour operation on this hardware). **No steady-state growth rate is claimed.** The historical 10-cycle measurement (~1 MB/cycle growth on a disposable copy) is treated as reported-only, not current evidence.

## Capacity (measured, cross-referenced with Q06)

- Two independent ~500K databases: 1,809.9 / 1,831.9 MiB → ~3,756–3,840 bytes per physical job.
- **400 MiB operating budget ⇒ ~105–110K physical jobs** at current representation (fixed overhead included). Headroom: 20% ⇒ ~87K; 30% ⇒ ~76K.
- **Conditional:** retained history (change_event, fetch_run) was empty on both measured databases; under real refresh traffic those tables grow and capacity shrinks accordingly. Historical post-VACUUM-FULL claims (941 MiB / 212K jobs) are unverifiable — the compacted database no longer exists (see q06_storage_evidence.md).
- Autovacuum: `pg_stat_user_tables` shows last_autoanalyze/last_analyze values on both databases (worker activity present); exact tuning not measured.

## Gate check

- ✅ No lifecycle regression (full suite passing)
- ✅ Real write reduction: none implemented — none justified (freshness writes are required; content writes already value-suppressed)
- ✅ Raw evidence: code review + test node IDs; capacity measured on two databases
- ⚠️ Steady-state capacity: CONDITIONAL (no full refresh cycles run; labelled subset coverage)
