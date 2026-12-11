# Migration reservation coordination package — Track C (C7)

**Date:** 2026-12-09 (package time). **Status:** send-ready for the
master integration coordinator. **No migration authored by Track C**;
allocation is centrally coordinated. C renumbers onto the actual
head at reservation (freeze §6; GATE3_ENTRY_CHECKLIST §2).

## 1. Current heads (verified at package time, 2026-12-09)

| Ref | State |
|---|---|
| `final-backend-integration` | `e17b5633cc5d720f7e91a4737274c40c62271520` (list_commits read-back); Alembic head `0024_s7_coverage`; hosted Supabase at 0021 (untouched) |
| Track E | `0025_storage_retention` authored (down `0024_s7_coverage`), preserved remotely on `ji-2026-12-08-02-storage-retention-e1` @ `0d278116effcc8f6e44ae2be2c933a94a79bb761` (file blob `0ea0757f…` read back remotely). **Not integrated** — integration head is still 0024 |
| Track B | Provisional chain authored: `0026_limiter` (down `0024_s7_coverage` — **must relink to 0025 at reservation**), `0027_enrichment`, `0028_cluster_canonical_fix`, `0029_limiter_wal_opt`, `0030_staged_ingestion`. **B18–B27 consolidated preservation LANDED remotely**: `track-b/gate2-limiter-2026-12-08` @ `0ce1f427825dc69e52d5a9e04aa401aaac690d4d` (2026-12-09T09:32:30Z, manifest `c5287df5`, "Phase D staged persistence, PERF-04 fix, reserve re-derivation + approved pairs coefficient, PERF-02 union completeness"). The earlier "B18–B25 preservation pending" flag is therefore **resolved** — B's exact remotely verified implementation SHA for the reserve contract is `0ce1f427…` |
| Track C | No migration authored. C5 design + Gate 3a S1 measurement (this package's sibling evidence) ready for authoring at reservation |
| Track D | Wave coverage migrations reserve centrally per registry (D provisional numbering superseded at Step 6 refresh) |
| Track F | Migrations renumber at integration per registry |

**Lineage hazard to resolve at reservation:** B's chain currently
forks from `0024` in parallel with E's `0025`. Integration order
must relink `0026_limiter.down_revision → 0025_storage_retention`
(single-head lineage; explicit-revision protocol; retired
`0018_task_e_eligibility_flag` terminal retained; never bare
`alembic upgrade head`). E's chain verification caveat (0029-on-0027
vs remote 0029-on-0028, schema diff-proven identical) closes with
full-chain verification at reservation.

## 2. Track C reservation request (text for the central registry)

> **Requester:** Track C (JI-PROMPT-2026-12-08-05), Gate 3 entry (C7).
> **Requested slots:** two sequential revisions after the B chain
> lands on the E 0025 head — **R-a** (dictionary side) then **R-b**
> (evidence side), numbered onto the actual head at authoring time
> (provisionally 0031/0032 if the B chain lands as authored; C does
> not pre-claim numbers).
> **R-a content:** `intarray` extension; `skill_dictionary_version`,
> `skill_dictionary`, `skill_label_history`, `skill_alias`,
> `skill_upstream_mapping`, `skill_weights_epoch`, `skill_weights`
> (+ indexes, immutability/activation-guard triggers, RLS/grants).
> Standalone-safe: touches no hot table.
> **R-b content:** `job_occurrence` evidence columns, `job` derived
> columns, `skill_approval_record`, `source` M23 columns,
> `match_eligible_job` view, partial GIN `job_skill_ids_gin` +
> `job_skill_stale` index, grants. Depends on R-a.
> **Authoring discipline:** models + migration together; M24 S1–S6
> parity (explicit-revision upgrade/downgrade/re-upgrade +
> applied-set assertion, PG16+PG17); S1 guard collection
> re-measured after schema tests land (operator patch route at
> Gate 6c; no workflow edits by C).
> **Lock inventory:** admission namespace `20261208` + M17 lock
> order registered against B's merged lock order (match admission
> before B-domain row locks; invariant tested).
> **Preconditions C acknowledges:** E 0025 integrated → B chain
> relinked+integrated → C reservation granted → authoring. Gate 3a
> S1 storage verdict (strict 8 MiB stop-and-report) may reshape
> R-a content (S2/S3/S5 options) before authoring — reservation
> request stands, content finalizes on the S1 decision.
> **Ingestion order:** -02 → -01 → -05 → -03 (C extraction hook
> after B persist-deadline work; 3c only after 3a+3b M24 green).

## 3. Coordination note (send-ready, parent sends)

> Master coordinator — Track C C7 entry package ready.
> DEP-C-32 locally supported (reserve params fixed 0.001/12 s/15 s;
> B remotely verified implementation `0ce1f427…` on
> `track-b/gate2-limiter-2026-12-08`, B18–B27 consolidated
> preservation landed 2026-12-09). S_skill=20 cap-bound derived;
> tiered-H numerics finalized. Gate 3a S1 storage measurement
> results attached (strict 8 MiB stop-and-report applied as
> recorded). Requesting central migration reservation per §2:
> E 0025 → B chain (0026 relink to 0025) → C R-a/R-b onto actual
> head. No C migration authored pending reservation. Integrated
> (Step 6) + hosted verification retained for the reserve contract;
> dictionary DO NOT ACTIVATE; v2 unapproved.

## 4. What C does next (on reservation grant)

Author R-a/R-b + models, M24 S1–S6 parity on PG16+PG17, then 3b
provenance/concurrency/epoch/cursor matrix, then 3c ingestion
integration. Each step preserves per milestone (one consolidated
push-files call per verified milestone + checkpoint, per
write-optimization). Gate 6a integration push requires its own
explicit approval.

## 5. Addendum (2026-12-10, checkpoint §34.2)

C now owns THREE provisional migrations (R-a, R-b, plus
`0035_c_epoch_suspect_atomicity` from the §30 security remediation).
Landing targets under the E-candidate allocation: R-a → 0042,
R-b → 0043, suspect-atomicity → **0044 (third slot requested from
the coordinator)**. Files are not renumbered until landing; the
head-relative renumber map, procedure, and re-verification
checklist are in checkpoint §34.2, and the allocation decision is
D-1 in `../DECISIONS_PACKET.md`.
