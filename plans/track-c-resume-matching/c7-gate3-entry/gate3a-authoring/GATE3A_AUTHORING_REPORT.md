# Gate 3a authoring report — R-a/R-b migrations (Track C)

**Date:** 2026-12-10. **Reservation:** central, granted 2026-12-10.
**Branch:** `track-c/c7-gate3-entry`. **Verification:** disposable
PG16.16 + PG17.12 only; hosted not measured; no ingestion
integration (Gate 3c); dictionary DO NOT ACTIVATE.

## 1. What was authored

| Revision (provisional) | Content |
|---|---|
| `0033_c_skill_dictionary` (R-a) | `intarray` extension; `skill_dictionary_version` registry + DO-NOT-ACTIVATE guard; `skill_id_registry` slim registry; `skill_weights_epoch` + two-epoch retention + publish guard + `skill_epoch_cursor_state`; `skill_approval_record` (`recorded_seq` identity, F-C7-1); `uq_publication_approval_record_seq` on F mf1's `record_seq`; roles + RLS SELECT policies |
| `0034_c_skill_evidence` (R-b) | VA codec functions; `job_occurrence` VA evidence columns; `job` derived union columns + eligibility CHECKs; `source` M23 basis; registry-check triggers; R1 stale-mark machinery; R2 epoch guard; DEP-E-I7 seam trigger; `match_eligible_job` (dict-currency predicate) + decoded view; partial GIN + stale indexes; SECURITY DEFINER recompute write path; `skill_worker` grants + RLS policies |

Split justification vs the C5 reservation text (§2.1/§2.2): the
C5 R-a/R-b boundary is retained (dictionary side standalone-safe,
evidence side touches hot tables). S11 reshaped R-a content
(artefact-residency: no `skill_dictionary`/`skill_alias`/
`skill_weights` tables — bulk data lives in versioned artefacts;
PG keeps registries, pins, approvals, epochs). Approval records
sit in R-a (new tables, standalone-safe); all triggers that touch
hot tables sit in R-b. R-b depends on R-a (FK + registry checks).

Models + fold + docs landed in the same milestone (`3222c50`):
SQLAlchemy models for the four new tables and all new columns,
publication fold moved to F mf1 ordering with ambiguity
fail-closed, new `skills/approval_fold.py` two-key eligibility,
`docs/schema.md` §16–§19, parity tests green (62 passed).

## 2. Chain verification (measured, both engines)

Assembled integrated tree (scratch copies; B `0026` relinked
0024->0025 and F mf2 relinked 0024->0032 in copy only — sibling
trees untouched). Explicit-revision upgrades only; applied-set
assertion after every step; `0018` present in the raw graph as
the retired terminal, never applied. Heads after assembly:
{`0018_task_e_eligibility_flag`, `0034_c_skill_evidence`} —
single applied lineage.

- **PG16: PASS** — 37 upgrades (0001 -> 0034), downgrade R-b
  (job.skill_ids absent), downgrade R-a (no skill_% tables),
  re-upgrade to 0034. (`chain_results_pg16.json`)
- **PG17: PASS** — identical sequence. (`chain_results_pg17.json`)

Findings during chain assembly (integration notes, not C defects):

1. B `0027_enrichment` revokes from `anon, authenticated,
   search_reader, search_limiter` unguarded. F mf2 creates
   `search_reader`/`search_limiter` but lands after B in the
   reserved order. Disposable harness pre-creates the roles;
   at landing, B 0027 needs the roles pre-created or a guard.
   Registered for the coordinator/B.
2. B `0033_storage_footprint`/`0034_e_s1_contract` duplicate
   E 0025's S-1 tables and are excluded from this chain per the
   reservation order (B 0026..0032); coordinator reconciles at
   landing.
3. C 0033 downgrade initially failed to drop `skill_worker`
   (dependent privileges); fixed with `DROP OWNED BY` before
   `DROP ROLE` and re-verified.

## 3. Publication-key ordering reconciliation (F-C7-1 / F-S11-3)

F mf1 lands before C and adds `publication_approval_record.
record_seq` with fold ordering (decided_at, recorded_at,
record_seq) plus ambiguity fail-closed. C therefore does not add
a second sequence column; R-a adds only the uniqueness guarantee
(`uq_publication_approval_record_seq`). The F-C7-1 defect
(arbitrary UUID tie-break folding same-stamp approve+revoke to
'approve') is cured for post-mf1 rows by the `record_seq`
tie-break. Remaining divergence, flagged for Gate 3b
coordinator/F confirmation: the publication key orders by
decision time primary (F D3), while the C-owned skill key folds
by `recorded_seq` total order (recording order is authority for
operational skill decisions). Two-key eligibility requires both
folds to approve and the M23 basis to be `permitted`; any
ambiguity fails closed.

## 4. Gate 3b re-proof on the migrated schema

Re-proof on the migrated schema (`run_reproof.py`, fresh
clusters, chain upgraded explicitly to `0034`): **259/259 PASS on
PG16 and PG17** — duties D1–D13 (72 checks: R1/R2, triggers,
CAS, epoch guard, dict flip, interrupted tx, retry storm, race
readers, roles, lifecycle, purge, source-key escaping), DEP-E-I7
seam X1–X14 post-seam form (40), M24 subset adapted (81: codec/
registry, defaults, guards/immutability, two-key fold incl.
publication `record_seq` ordering + ambiguity fail-closed, epoch
servability, reader non-bypass, IDF spot check), m24-3b B1–B13
adapted (66). Real-schema adaptations exercised: `job_status`
closure-evidence CHECKs, deferred liveness guard +
`live_occurrence_count` counter, merge-loser cluster shape,
source-key escaping with a hyphenated platform key (D13).

Defects found by the first re-proof run and fixed in `e680553`
(regression probes retained, now PASS): (1) dictionary/epoch
guards were BEFORE UPDATE/DELETE only — INSERT-as-active /
INSERT-as-current bypassed the DO-NOT-ACTIVATE and publish
guards; both now enforce INSERT-starts-`building`. (2) Worker
extraction writes were denied (`permission denied for function
skill_stale_mark_jobs`): trigger-nested stale-mark calls checked
the invoker's EXECUTE and job-UPDATE privileges. Stale-mark
machinery is now SECURITY DEFINER (owner = migration role);
EXECUTE stays revoked from PUBLIC and ungranted to
`skill_worker`, so direct calls are denied while trigger-driven
stale-marking works for every writer. P11 unfenced-overwrite
exposure is now measurable and bounded by the in-tx stale-mark
(F-3B-6: generation CAS remains a Gate 3c worker-contract duty).

Not-run in this pass, reasons preserved: C6b stored-weights
(no `skill_weights` table under S11 residency; formula + df
spot check run), P9 tombstone-write (E worker behaviour;
FK/lock/no-resurrection run), E3/E4/E7/E8 full API oracle
(serving stack, F; SQL mini-oracle B13 run), C1–C5/C7/C8/X3/X4
(app-layer / Gate 5 scale), S1/S6 downgrade cycle (covered by
`run_chain.py` on the same assembled chain).

## 5. Storage re-measure on the migrated schema

M18 measured-capacity-difference on the migrated schema
(`run_storage.py`, `STORAGE_REMEASURE.md`): **every ceiling
passes on both engines at both densities.**

| Criterion | Ceiling | PG16 | PG17 |
|---|---|---|---|
| Fixed one-dictionary | ≤8 MiB | 0.719 MiB | 0.719 MiB |
| Fixed two-dict coexistence | ≤8 MiB | 0.727 MiB | 0.727 MiB |
| Marginal @5.911 skills/job | ≤200 B/job | 161.71 | 161.38 |
| Marginal @W1 8.494 | ≤200 B/job | 170.72 | 170.56 |
| Displacement @p=1 5.911 | 7,900/8,400/7,300/11,200 | 5072/5374/4534/7374 | 5063/5364/4526/7361 |
| Displacement @p=1 W1 | 7,900/8,400/7,300/11,200 | 5331/5648/4763/7747 | 5326/5643/4759/7740 |

Fixed is 0.719 MiB vs the S11 spec-schema 0.625 MiB (empty
partial indexes + publication seq index + 100 approval records
now counted); W1 marginal improves to 170.7 from VA spec 188.3
(no int[] stage ever existed in the migrated occurrence table;
tuple-layout effect, GIN byte-identical). Churn (5% refresh)
and REINDEX workspace measured; GIN stable under churn. Gate 5
realized density remains the final authority (D-2).

## 6. M24 mapping movement

Prior mapping (§20): PASS 18 · PASS-PRIOR 2 · PARTIAL 11 ·
NOT-RUN 10. Genuine movement from this milestone's evidence
(reconciled against the re-proof worker's mapping proposal;
P4 held PARTIAL conservatively, see below):

- **S1/S6 (migration parity): NOT-RUN -> PASS.** Full-chain
  explicit-revision upgrade/downgrade/re-upgrade with
  applied-set assertions on PG16+PG17 (`run_chain.py`,
  re-run green after `e680553`).
- **S3: PARTIAL -> PASS.** GIN predicate/`&&`/sort behaviour
  and intarray install ordering proven via the migrated chain.
- **S2: PARTIAL -> PASS.** Migration side run on the migrated
  schema and schema-parity tests green (models/doc/migration
  column parity, `PENDING_LINEAGE_INDEXES` exemption recorded
  for the two C indexes until the F chain lands in-tree).
- **E2/E6: PASS-PRIOR -> PASS.** Full cursor-state matrix
  (current/superseded-safe/suspect/unsafe/dropped/retired)
  measured on the migrated schema; API 503 response bodies
  remain app-layer (F), recorded as a remainder outside the
  schema criterion.
- Entries previously PASS at spec-schema level (P2, duties,
  seam, epoch servability, reader non-bypass) are now re-proved
  on the migrated schema — strengthened evidence, category
  unchanged. F-3B-1/2/5 closed at schema level; F-3B-4 closed
  on the worker/definer path (owner direct writes remain a
  measured trust boundary); F-3B-3 remains a measured trust
  boundary; F-3B-6 remains a worker duty.
- P4 stays PARTIAL (dict-currency closed and re-proved;
  batch-scale row versioning / worker re-proof remains Gate
  3c/5 — the re-proof proposal to advance P4 on its schema
  criterion alone is not taken).
- All other PARTIAL/NOT-RUN entries preserved with original
  reasons (P9 tombstone-write E-worker behaviour, P11 F-3B-6,
  E3/E4/E7/E8 full API oracle, C5 mid-walk eviction, X1 worker
  logic; C1–C4/C7/C8/X3/X4 app-layer or Gate 5).

**New mapping: PASS 24 · PASS-PRIOR 0 · PARTIAL 9 · NOT-RUN 8
(= 41). Overall M24 is not declared PASS.** The full 41-ID
matrix must complete before Gate 3c ingestion integration.

## 7. Remaining gates

- Gate 3b: full 41-ID M24 matrix on the migrated schema before
  3c ingestion integration (this report advances only entries
  with genuine new evidence; PARTIAL/NOT-RUN reasons preserved).
- Gate 3c: ingestion integration on the real persist path
  (seam X1–X14 re-proof there; worker contract per
  `gate3a-duties/GATE3C_WORKER_CONTRACT.md`; B Gate 5 contract
  pinning; C-specific recompute cost measurement).
- Gate 5: realized-density storage measurement remains the final
  authority (D-2); trigger fan-out cost at realized source sizes.
- Landing: permanent revision numbers assigned by the central
  registry; renumber + rebase, then re-run lineage verification.
  `PENDING_LINEAGE_INDEXES` parity exemption removed when the F
  chain lands in-tree.
- Dictionary activation: still prohibited (C2 human review
  outstanding; DO-NOT-ACTIVATE guard enforces at DB layer).
