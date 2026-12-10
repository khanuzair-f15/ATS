> Folded into `PRESERVATION_CHECKPOINT_2026-12-08.md` §27 at the overnight merge (§32); this draft is retained as the authoring record.

## §27 (draft §26) — Gate 3c ingestion integration (2026-12-10)

Gate 3c complete on `track-c/overnight-3c` (local commit, no push):
shared extraction hook after normalization on both real persist
paths (generic + Greenhouse) per GATE3C_WORKER_CONTRACT; B sizing
consumed faithfully (`choose_segment_size` normative, pairs 0.001,
12 s/15 s, T=S fallback, 64 MB admission, fail-closed deferral,
oversized liveness retained); contract v1 declarations consumed;
VA encode on persist; canonical recompute via the definer path
with epoch CAS and cluster-expanded union; generation-fenced
staged persistence per frozen F-3B-6; durable `fetch_run`
checkpoints + interrupted-run recovery; M19 retryable/terminal
states (≤5/scope) with content/dictionary/route/permission
re-eligibility; shared 20/run detail-budget convergence; no skill
change_events (audit-verified). F-3B-7 pinned: cursor `job_id` =
`UUID.int`, range-validated, uuid-typed keyset binding (regression
tests + PG order-equivalence proof). F-3B-8 not re-fixed (3b fix;
coordinator merges). Seam X1–X14 re-proven on the real persist
path (same-row-write clearing, triggers enabled, no
`session_replication_role` suppression); harness + results
shareable with E for the integration-candidate DEP-E-I7 re-proof.

Measured (disposable PG16.16/PG17.12, hosted untouched):
harness 40/40 PASS both engines; offline regression 149 passed.
Recompute cost inside B reserve at every measured scale, both
engines (N=44: 1.42/2.40 s vs 4.39 s; pool 1,044: 4.92/7.02 s vs
11.41 s; pool 6,044: 1.93/3.01 s vs 11.99 s); segment peak memory
1.09 MB; VA decode 10–100 ms/2,000 occurrences.

Problem register RM-C-3C-01…09 (report): closed 02/05/06/07/08
(06 = pre-existing dedup cluster-merge UniqueViolation fixed);
open: 01 per-alias context curation (dictionary-activation
scope), 03 identical-refresh epoch churn (Gate 5 schema
decision), 04 dictionary v2 ngram emission.

Remaining: Gate 5 (X3/X4 PARTIALs, realized-density costs,
integrated B fencing); E candidate re-proof; dictionary
activation still prohibited (production extraction defers
fail-closed); permanent migration numbers + landing renumber;
B V2 remote pin verification rides B preservation. Hosted
production untouched (0021, extraction off) — carried, not
re-measured. Report: `gate3c/GATE3C_REPORT.md`.
