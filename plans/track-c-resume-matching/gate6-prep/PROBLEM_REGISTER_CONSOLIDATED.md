# Track C problem register — consolidated (Workstream F, 2026-12-10)

Consolidation of RM-01…RM-19 and the F-series findings (F-3B, F-S11,
F-C7, F-SEAM) into one register with dispositions, gathered from
existing Track C documents at baseline `69585f4`. Nothing here is new:
every disposition cites its source document. The shared cross-track
register remains coordinator single-writer; this file is the Track C
consolidated view for Gate 6.

Sources:

- RM register: `docs/RM_INVESTIGATION_EXCERPT_2026-12-07.md` §1.4
  (summary of the S5 full register), dispositions updated by
  `GATE1_ARCHITECTURE_FREEZE.md`, `c7-gate3-entry/s11/REGISTER_DELTA.md`,
  `c7-gate3-entry/gate3a-duties/REGISTER_DELTA.md`,
  `c7-gate3-entry/gate3a-authoring/REGISTER_DELTA.md`,
  `c7-gate3-entry/seam-e-i7/REGISTER_DELTA.md`,
  `c7-gate3-entry/bgperf/REGISTER_DELTA.md`.
- Evidence labels follow the source documents: disposable
  PG16.16/PG17.12 measured unless labelled otherwise; hosted not
  measured; integrated (Step 6 / Gate 5) re-proof retained wherever
  the source says so.

## RM-01…RM-19

| ID | Problem (severity) | Disposition at 69585f4 | Source |
|---|---|---|---|
| RM-01 | Unapproved-source influence on matching (high) | Closed by design + schema: Architecture D, two-key eligibility (publication fold AND skill fold AND M23 basis `permitted`), fail-closed; re-proved on migrated schema (Gate 3b re-proof 259/259). Integrated re-proof at Gate 3c/5 retained. | RM excerpt §1.4; gate3a-authoring REGISTER_DELTA |
| RM-02 | Matching-query interference with search (high) | Open (launch gate): separate `match:` quota, 2 s timeout, candidate cap designed; hosted NOT MEASURED — V6 before launch. | RM excerpt §1.4 |
| RM-03 | Malicious resumes (medium) | Open (phase-gated): Phase-0 manual; Phase-1 browser-worker parsing; server validates IDs only. No resume parsing in Track C scope. | RM excerpt §1.4 |
| RM-04 | Skills derived from restricted descriptions (high) | Closed by design + schema: skill approval distinct from metadata approval; skills never in approved tsvector; M23 basis columns default `restricted_no_retain` (0034). | RM excerpt §1.4; 0034 docstring |
| RM-05 | 400 MiB overflow (high) | Bounded, measured: S11 artefact-residency fixed 0.719 MiB on migrated schema; marginal 161.7/170.7 B/job; displacement PASS all regimes @p=1 both densities/engines. Gate 5 realized-density measurement remains final authority. | gate3a-authoring REGISTER_DELTA (M18 update) |
| RM-06 | Detail-request amplification (medium) | Open (bounded by design): bounded budget + gradual convergence, or D-5 budget raise; freshness mechanics measured (DEP-C-33), tiered H finalized. | RM excerpt §1.4; depc32-final REGISTER_DELTA |
| RM-07 | Dictionary re-extraction (high) | Closed by design: `(description_hash, dict_version)` skip rule; ride normal refresh; mixed versions normal. | RM excerpt §1.4 |
| RM-08 | Extraction accuracy/ambiguity (high) | Open (launch gate V1): section weighting, stoplists, negation windows, ESCO-scale dictionary; no launch before V1 labelled-set thresholds. Dictionary v1 built, DO NOT ACTIVATE pending reviewers. | RM excerpt §1.4; s11 REGISTER_DELTA |
| RM-09 | ORM drift vs future skill indexes (medium) | Closed: skill columns+indexes in models+migration together; Workstream F schema-parity check (this baseline) verifies definition-level agreement for 0033/0034. | RM excerpt §1.4; FINAL_REGRESSION_BASELINE.md |
| RM-10 | Misleading scores (medium) | Closed by design: coverage × confidence, "matched X of Y" display, rarity weights. Frontend out of scope. | RM excerpt §1.4 |
| RM-11 | Post-dedup aggregation (high) | Closed by design + schema: Architecture D derived union over eligible occurrences; VA occurrence encoding lossless + ranking parity measured. | RM excerpt §1.4; VA checkpoint §17 |
| RM-12 | Privacy leakage (high) | Open (launch gate V8 audit): POST body, hash-fingerprinted cursor, log scrubbing, stateless requests designed; audit retained. | RM excerpt §1.4 |
| RM-13 | Ranking/cursor consistency (medium) | Closed by design: integer score; `(score, sort_at, id, dict_version)` cursor; version pin; two-epoch retention cursor compatibility proved (M22). | RM excerpt §1.4; s11 REGISTER_DELTA |
| RM-14 | Skill-ID collisions (medium) | Closed by design: own int32 IDs, immutable, retired flag, mapping table; ID-stability verified in artefact manifest. | RM excerpt §1.4; skills/artifacts README |
| RM-15 | Spurious change events from re-extraction (medium) | Closed by design: skill writes never emit `change_event` rows; only `description_hash` marks employer change. | RM excerpt §1.4 |
| RM-16 | Operational-record growth with matching (low) | Closed by design: aggregate-only match metrics; bucket pruning exists. | RM excerpt §1.4 |
| RM-17 | GIN write amplification / bloat (medium) | Bounded: skip rule bounds churn; scheduled REINDEX in maintenance windows. VA encoding reduces occurrence write size (measured). | RM excerpt §1.4 |
| RM-18 | Valid jobs excluded without skills (medium) | Closed by design: matching additive only; general search unchanged; explicit no-data state. | RM excerpt §1.4 |
| RM-19 | Generic ingestion crashes on description change — `_event(session)` AttributeError (high, live defect) | **Closed** (Track A Phase H, §29 checkpoint: "RM-19 closed"; S1 CI acceptance achieved §34). One-word fix + regression test landed before Track C branch point `e17b5633`. | RM excerpt §1.3/§1.4; IMPLEMENTATION_CHECKPOINT §29/§34 |

## F-3B series (Gate 3b M24 findings → Gate 3a/3c duties)

| ID | Finding | Disposition at 69585f4 | Source |
|---|---|---|---|
| F-3B-1 | Stale-mark trigger + provenance-epoch bump (high) | CLOSED at spec-schema level (R1/R2, 56/56 PG16+PG17); implemented in 0034 and re-proved on migrated schema (Gate 3b re-proof). Integrated re-proof at Gate 3c/5 retained. | gate3a-duties REGISTER_DELTA |
| F-3B-2 | Dict-currency serving predicate | CLOSED: `match_eligible_job` F-3B-2 predicate in 0034 (only jobs materialized under the ACTIVE dictionary version servable). | gate3a-duties REGISTER_DELTA; 0034 docstring |
| F-3B-3 | Worker/reader roles | CLOSED at spec level; `skill_worker` least-privilege role + RLS in 0033/0034; reader surface re-asserted. | gate3a-duties REGISTER_DELTA; 0034 docstring |
| F-3B-4 | Ordered-lock + CAS worker contract | CLOSED by contract: Gate 3c worker contract FROZEN, clause-aligned to B Gate 5 contracts §2 (AL-1…AL-9; AL-3/AL-4 divergences dispositioned); adaptive `choose_segment_size` adopted (B §39.48). Integrated re-proof retained. | gate3a-duties REGISTER_DELTA |
| F-3B-5 | Provenance-epoch bump on stale transitions (paired with F-3B-1) | CLOSED with F-3B-1 (R2 epoch guard; CAS epoch = OLD+1 via SECURITY DEFINER write-back). | gate3a-duties REGISTER_DELTA |
| F-3B-6 | Occurrence generation candidate / fencing predicate | Dispositioned: fencing predicate in Gate 3c worker contract; `job_occurrence(job_id)` index priced 33.59 B/job, NOT adopted (would re-breach ≤200 B/job at W1 density) — Gate 3c decision if profiling requires, via Track E budget process. | bgperf REGISTER_DELTA; gate3a-duties REGISTER_DELTA |

## F-S11 series (S11 artefact-residency findings)

| ID | Finding | Disposition at 69585f4 | Source |
|---|---|---|---|
| F-S11-2 | PG-pinned counts/gates not cross-checked (dishonest staging could be served) | CLOSED: pointer reads carry pins; load/gate/flip recomputation cross-check refuses dishonest staging fail-closed (M24 proof 1b). | s11 REGISTER_DELTA; skills/artifacts README |
| F-S11-3 | `recorded_seq` missing on approval folds (timestamp/UUID tie) | CLOSED in spec and migration: `skill_approval_record.recorded_seq` identity in 0033; publication side reconciled via F mf1 `record_seq` + 0033 uniqueness guarantee (see F-C7-1). | s11 REGISTER_DELTA; 0033 docstring |

(F-S11-1 is not referenced in the in-tree deltas; no disposition is
invented for it. STOP-1/2/3 rulings from the same workstream are
RESOLVED per the s11 delta: fresh-read servability, publish blocked
with 2 unresolved suspects, dict-retention in
`skill_epoch_cursor_state`.)

## F-C7 series

| ID | Finding | Disposition at 69585f4 | Source |
|---|---|---|---|
| F-C7-1 | Approval-fold timestamp-tie ordering undefined (spec defect candidate) | CLOSED for the skill key (`recorded_seq` total order, 0033). Publication key folds `(decided_at, recorded_at, record_seq)` per F mf1 (F D3 ordering); the ordering divergence between the two keys is recorded for Gate 3b coordinator/F confirmation — both fail closed on ambiguity; two-key eligibility requires both folds approve + M23 basis `permitted`. | gate3a-s1 S1_MEASUREMENT_REPORT; gate3a-authoring REGISTER_DELTA item 3 |

## F-SEAM series (DEP-E-I7 seam)

| ID | Finding | Disposition at 69585f4 | Source |
|---|---|---|---|
| F-SEAM-1 | `skill_recompute_write(eligible=true)` on a closed job raised the CHECK instead of failing closed cleanly | CLOSED by delta: recompute write-back clamps eligibility for non-servable canonical shapes; CHECK retained as defense in depth. Seam trigger absorbed into 0034, re-proved X1–X14 (40 checks, PG16+PG17). | seam-e-i7 SEAM_E_I7_VERIFICATION; gate3a-authoring REGISTER_DELTA |
| F-SEAM-2 | "Eligibility clears in the same transaction" wording insufficient (immediate CHECK; close-then-clear in one tx aborts) | CLOSED as wording: binding form is "in the same row write as the canonical transition, or an earlier statement of the same transaction"; E persist must run with triggers enabled, M17 lock order. Gate 3c re-proves on the real persist path. | seam-e-i7 REGISTER_DELTA |

## RM-C-F series (DB-suite failure remediation, 2026-12-10)

Remediation of the 19 DB-suite failures triaged in
FINAL_REGRESSION_BASELINE.md §2 (246 passed / 19 failed, identical
sets PG16+PG17 at 69585f4). No test was weakened or deleted; bounds
were not loosened. Verification counts: baseline addendum §13.

| ID | Finding | Disposition | Source |
|---|---|---|---|
| RM-C-F-01 | Cross-track ON CONFLICT drift (8 failures): B 0027 replaced 0004's `serverless_task_one_live_per_source` with `serverless_task_one_live_refresh_per_source` (predicate adds `task_kind='refresh'`); C's dispatcher inserts in `cloud/queue.py` and `scheduler/__init__.py` still targeted the 0004 predicate → `ProgrammingError: no unique or exclusion constraint matching the ON CONFLICT specification` | **Fixed**: both ON CONFLICT predicates now match B 0027's index predicate exactly (`state IN ('pending','running') AND task_kind='refresh'`); docstrings/README updated (pending non-refresh tasks no longer block a refresh enqueue, per B 0027 design). Genuine compatibility fix, no test change. | FINAL_REGRESSION_BASELINE §2.1, §13 |
| RM-C-F-02 | Index-parity expectations (3 failures): lineage-head expectation resolved to C-only `0024_s7_coverage` (0033's external F-mf1 ancestry was invisible to `_lineage_chain`); B 0031's `job_dedup_prefix_gin` (+ `dedup_prefix`/`dedup_token_count`) absent from C ORM | **Fixed**: `_lineage_chain` bridges the external integrated link (`f06_mf1_publication_policy` → `0024_s7_coverage`, assembled chain in run_lifecycle.py) so the head is the integrated `0034_c_skill_evidence` and 0034's job indexes are comparator-checked (stale PENDING exemption removed); ORM absorbs B 0031 columns + GIN index, documented in docs/schema.md citing B 0031; lineage-DDL comparator exempts only the external-DDL index with the catalog DB test checking it with no exemption. Assertions retained. | FINAL_REGRESSION_BASELINE §2.2, §13 |
| RM-C-F-03 | s11_m24 spec-schema fixtures vs migrated guards (4 failures): platform inserts missing NOT NULL `class`/`wave` (+ outstanding-reason CHECK), source inserts missing `entry_url`/`transport_class`/`connector`, weights epoch inserted directly as `suspect`, publication fold addressed `recorded_seq` (migrated column is `record_seq`, fold `(decided_at, recorded_at, record_seq)`), open job inserted without a live occurrence (deferred liveness guard), serving state inserted directly as `current` (occurrence stale-mark + epoch CAS refuse it) | **Fixed**: fixtures build valid state under the migrated 0033/0034 guards — full NOT NULL shapes; epoch reaches suspect via building→superseded→suspect UPDATE flips; publication fold uses the migrated ordering; proof3 builds serving state the production way on a distinct tenant (permitted basis + both approvals, job+live occurrence in one statement, `skill_recompute_write` materialization with reproof-formula fingerprint); proof5's job fixture is self-sufficient. All original assertions kept. | FINAL_REGRESSION_BASELINE §2.3, §13 |
| RM-C-F-04 | Test-order pollution (3 failures): `test_platform_seed` ×2 (79 vs 78 platforms; `fakeats` transport) and `test_due_sources_filters_and_orders_by_tier` (5 vs 2) | **Fixed at the leak**: root cause was `test_perf_deadline._due_source_commit` committing a due source (and the test-owned `fakeats` platform via `make_source`) before `enqueue_due`; when enqueue raised (RM-C-F-01), the tests' `finally` cleanup never ran because setup itself raised. `_due_source_commit` is now failure-atomic (rollback + `_cleanup_source` + re-raise). Proven in full-suite order on fresh DBs, both engines (§13). | FINAL_REGRESSION_BASELINE §2.4, §13 |
| RM-C-F-05 | Load-timing failure (1): `test_greenhouse_scale::test_1500_posting_parse_and_ingest_bounds` wall-clock bounds (parse <10 s, ingest <60 s) exceeded under VM host load | **Open, by decision**: bound not loosened; semantic assertions (parse/ingest correctness) pass; re-verify on CI (reference environment). Per-run pass/fail recorded in §13. | FINAL_REGRESSION_BASELINE §2.5, §13 |
| RM-C-F-06 | Load-sensitive lease windows: `test_strategy_worker::test_interrupted_claim_recovery_and_stale_owner` failed in 2 of 3 PG17 full-suite runs (`abandoned=1, succeeded=0`); passes PG16 full, PG17 isolated file (23/23), PG17 prefix subset (73/73), PG17 full run 3, and both baseline canonical runs | **Open, load-timing family (with RM-C-F-05)**: the strategy dispatch path enforces production wall-clock windows (`lock_timeout 500ms`, `statement_timeout 2500ms`, extraction deadline = lease TTL/2); under VM host load the reclaimed task's execution can exceed them and records a failure instead of succeeding. No bound loosened, no test changed; semantics verified by the passing runs. Re-verify on CI. | FINAL_REGRESSION_BASELINE §13 |

## Cross-track items carried into Gate 6 (from gate3a-authoring delta)

1. **B 0027 unguarded role REVOKE:** `0027_enrichment` revoked from
   `anon, authenticated, search_reader, search_limiter` unguarded; F
   mf2 creates those roles but lands after B (measured failure
   without them at Gate 3a authoring). **Closed B-side at F run
   time:** B `0026`/`0027` now wrap every role REVOKE in
   `IF EXISTS` guards; F's fresh-cluster lifecycle passed B 0027
   with no pre-created roles (both engines). Coordinator
   re-verifies the guards in the landing B tree.
2. **B 0033/0034 vs E 0025 duplication:** B's
   `0033_storage_footprint`/`0034_e_s1_contract` create E's S-1
   tables that E 0025 also creates. Excluded from the C chain per
   reservation order; coordinator reconciles at landing. Note B head
   at Workstream F run time is `0033_lone_reservation_token` — see
   GATE6_HANDOFF_PREP.md renumber procedure.
3. **M24 overall not PASS:** PASS 24 / PARTIAL 9 / NOT-RUN 8 at
   69585f4 (P4 held PARTIAL); full 41-ID matrix remains a
   Gate 3b-before-3c duty.
4. **DEP-C-32:** locally supported under adaptive sizing; integrated
   Step 6 + hosted verification retained; pairs coefficient 0.001
   (estimated) skew-verified at integration.

## Open launch gates (not defects; retained by decision)

V1 (extraction labelled-set thresholds, RM-08), V6 (hosted matching
interference measurement, RM-02), V8 (privacy audit, RM-12),
dictionary activation (DO NOT ACTIVATE pending confirmed reviewers),
Gate 5 realized-density storage authority (RM-05), hosted migration
application (separate explicit approval; 0033/0034 existence does
not authorize it).
