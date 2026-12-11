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
| RM-05 | 400 MiB overflow (high) | Bounded, measured: S11 artefact-residency fixed 0.719 MiB on migrated schema; marginal 161.7/170.7 B/job; displacement PASS all regimes @p=1 both densities/engines. Gate 5 realized-density measurement COMPLETE (gate5perf @ `f8acf8c`, ACCEPTANCE_MATRIX.md §4 filled): fixed 0.711/0.719 MiB PASS, marginal PASS at realized densities (packed worst 193.92), displacement PASS all; density-12.013 sensitivity FAILED 215.22/216.01 — RM-C-G5-03 (binds >≈10.2). Real admitted-corpus density remains final authority. | gate3a-authoring REGISTER_DELTA (M18 update); checkpoint §29/§34.3 |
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
| F-3B-4 | Ordered-lock + CAS worker contract | CLOSED by contract: Gate 3c worker contract FROZEN, clause-aligned to B Gate 5 contracts §2 (AL-1…AL-9; AL-3/AL-4 divergences dispositioned); adaptive `choose_segment_size` adopted (B §39.48). Pin now B V3.2 remotely verified @ `d659d051`, §2A byte-identical (§34.1); B53 `R_part` NOT adopted. Integrated re-proof retained. | gate3a-duties REGISTER_DELTA; checkpoint §34.1 |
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

## RM-C-3C series (Gate 3c ingestion, folded 2026-12-11)

Source: `c7-gate3-entry/gate3c/GATE3C_REPORT.md` §6; checkpoint §27.
Harness 40/40 PASS both engines (run19), re-verified merged (§32)
and at Gate 5 integration (§33).

| ID | Finding (severity) | Disposition | Source |
|---|---|---|---|
| RM-C-3C-01 | Artefact `context_rule_ref` had no engine mapping; context-required aliases would emit unconditionally (medium) | **Open, bounded**: ref-level mapping in `worker._context_rule` (unknown → req-vocab, fail-closed); per-alias curated neighbour sets remain dictionary-activation scope | GATE3C_REPORT §6 |
| RM-C-3C-02 | Dictionary artefact path resolved against process cwd; worker outside repo root silently deferred all extraction (high) | **Closed**: resolve against repository root via `Path(__file__).parents[3]`; harness from harness cwd extracts | GATE3C_REPORT §6 |
| RM-C-3C-03 | Identical refresh churns epoch (+2: stale-mark + recompute) (low) | **Open, bounded**: no 3c fix (schema-owned); extraction skip + fingerprint stability preserved; recompute no-op skip when evidence unchanged. Trigger column refinement is a Gate 5 / E-budget schema decision; cost bounded by segment sizing | GATE3C_REPORT §6 |
| RM-C-3C-04 | 3 artefact token-mode aliases (`C/C++` etc.) normalize to multiple tokens; `AliasRecord` construction raised (medium) | **Open (dictionary v2)**: retry as NGRAM at load, 0 skipped / 3 reclassified of 32,576; dictionary v2 should emit ngram (T1 finding carried) | GATE3C_REPORT §6 |
| RM-C-3C-05 | Canonical recompute unioned only the canonical job's own occurrences; merge losers' evidence dropped (high) | **Closed**: locked set expanded to cluster members; union over members' live occurrences (C-1 order preserved) | GATE3C_REPORT §6 |
| RM-C-3C-06 | Dedup cluster merge violated `job_cluster_canonical_job_id_key` with ≥3 duplicates in one run (high) | **Closed**: merge all touched clusters; delete absorbed cluster rows before repointing canonical. Pre-existing defect, fixed as real-path blocker | GATE3C_REPORT §6 |
| RM-C-3C-07 | `unavailable_retryable` records could never converge (medium) | **Closed**: availability re-eligibility transitions in the hook; G4 convergence PASS; X3-05 re-proven | GATE3C_REPORT §6 |
| RM-C-3C-08 | Permission grant write violated purge-shape CHECK (medium) | **Closed**: `PURGE_COMPLETED` composed with the grant; G5 PASS; X3-04 re-proven | GATE3C_REPORT §6 |
| RM-C-3C-09 | Harness defects (seed FK order, stale identity-map reads, G8 self-deadlock, SCALE seed NOT NULL, X12 precondition) (low) | **Closed**: harness-only fixes, each re-proven by rerun (run19 40/40 both engines); no product-code impact | GATE3C_REPORT §6 |

## RM-C-G4 series (Gate 4 matching API, folded 2026-12-11)

Source: `gate4/GATE4_REPORT.md` §8; checkpoint §28. Activation
DISABLED throughout; DB 15/15 both engines, offline 154.

| ID | Finding | Disposition | Source |
|---|---|---|---|
| RM-C-G4-01 | Cursor `job_id` type: prototypes used bigint; production `job.id` is UUID | **Superseded at §32 merge**: F-3B-7 pin (`job_id = UUID.int`) governs; service mints via `CursorPosition.from_job_uuid`, UUID-text payloads rejected. Not forked | GATE4_REPORT §8; checkpoint §28 |
| RM-C-G4-02 | Weights-array subscript off-by-one (asyncpg 1-indexed; score 3329 vs 3333) | **Closed**: fixed, re-verified exact via API-path exactness | GATE4_REPORT §8 |
| RM-C-G4-03 | Latency targets unmet on contended cell (load 14–22): broad classes breach 2 s timeout share; median/p95 targets not met | **Open by design (FAILED criterion)**: activation disabled; V6 hosted benchmark is the gate; criteria not relaxed. DEP-C-FIN-07 | GATE4_REPORT §§6,8 |
| RM-C-G4-04 | Superseded-dictionary pinned sessions fail closed (503) when pinned retained artefact not loaded (only active artefact loaded) | **Open, fail-closed**: multi-artefact runtime loading is candidate/activation work; 503 is the safe bound | GATE4_REPORT §8 |
| RM-C-G4-05 | `match:{client}` rate quota reuses search limiter dependency (key-prefixed); per-client match quota (30/min default) needs hosted wiring review | **Open**: hosted shared-backend enforcement rides the Postgres limiter table; review at V6 | GATE4_REPORT §8 |
| RM-C-G4-06 | Publication-policy condition 1 (C6 §1) is F-owned wiring consumed via `skill_match_eligible` derivation | **Open, F-coordinated**: candidate must re-prove predicate end-to-end (QF-14(a) extends to skill/epoch tables) | GATE4_REPORT §8 |
| RM-C-G4-07 | A-pruned proof structurally impossible for small-`user_w` queries (bound ≥ S5 by construction); pruned attempt runs, proof fails, A_ARR fallback re-runs — doubling page cost | **Open**: correctness unaffected (fallback exact); Gate 5 routing refinement candidate: cheap proof-likelihood precheck before selecting A-pruned | GATE4_REPORT §8 |

## RM-C-G5I series (Gate 5 integration, folded 2026-12-11)

Source: `c7-gate3-entry/gate5-int/GATE5_INTEGRATION_REPORT.md` §8 +
`REGISTER_DELTA.md` §4; checkpoint §33. Harness 41/41 both engines.

| ID | Finding | Disposition | Source |
|---|---|---|---|
| RM-C-G5I-01 | C assembled chain lagged B head (stopped at `0032_staging_bound`; B limiter requires `rate_domain.last_poll_at` from B60 `0034_poll_anchor`) — integration-blocking for X4 | **Closed (local)**: chain extended to B `0035_reconcile_sweep`, F mf2 relinked in copy; Step 6 assembly inherits the extension; C 0035 renumber duty stands (→0044) | GATE5_INTEGRATION_REPORT §§1.3,8 |
| RM-C-G5I-02 | Dict-bump re-extraction breaks on retired skills in existing evidence (snapshot diverged from staged fenced write; registry fence rejected) — high | **Fixed + verified both engines**: snapshot mirrors staged write exactly (`worker.py`); regression unit test + E2E-11/12/13 | GATE5_INTEGRATION_REPORT §§4.3,8 |
| RM-C-G5I-03 | Greenhouse-scale ingest ceiling under cell contention: 63.7 s vs 60 s ceiling, identical on pre-Gate-5 chain; all functional assertions pass | **Open (integration-gate re-verification)**: environmental contention (shared-DB signature, Track D ERR-183 same class); bound unchanged; controlled-load re-run with B35/ERR-183. DEP-C-FIN-09. Does not block X3/X4/M24 | GATE5_INTEGRATION_REPORT §§6,8 |

Gate 5 perf/storage findings (security_barrier/GIN candidate
generation; corpus marginals incl. PG17 high12 216.01 B/job FAIL)
are tracked as ACCEPTANCE_MATRIX.md §4 PENDING-PERF slots until
the gate5perf final report lands; no RM-C-G5 ID is assigned here
before that evidence exists.

## RM-C-SEC series (Workstream E security, folded 2026-12-11)

Source: `c7-gate3-entry/sec-e/SECURITY_VERIFICATION_REPORT.md` §2;
checkpoint §30. Battery post-0035: PG16 20/20, PG17 20/20 (21/21
merged with RM-C-MERGE-02 regression); 0035 lifecycle PASS both
engines. 0035 lands as 0044 (DEP-C-FIN-03).

| ID | Finding (severity) | Disposition | Source |
|---|---|---|---|
| RM-C-SEC-01 | Epoch suspect-marking not atomic with revocation — weights-channel leak window (HIGH) | **Fixed (0035)**: definer suspect-marking triggers make current/superseded epochs unservable in the revoking transaction; extended oracle proves post-revoke weights unservable same-tx and next-tx | SEC report §2 |
| RM-C-SEC-02 | Bundle path traversal via manifest file names (medium) | **Fixed**: bundle confinement in manifest.py + regression | SEC report §2 |
| RM-C-SEC-03 | Unbounded bundle file read — load-time OOM (medium) | **Fixed**: size cap + regression | SEC report §2 |
| RM-C-SEC-04 | Duplicate JSON keys accepted; nesting bombs escaped as RecursionError (medium) | **Fixed**: duplicate-key/nesting-safe JSON, strict type guards | SEC report §2 |
| RM-C-SEC-05 | Pointer-less `load_dictionary` accepted self-consistent forged bundles (medium) | **Fixed**: mandatory PG pointer; dishonest/partial pins refused at load and gate | SEC report §2 |
| RM-C-SEC-06 | Malformed payload types escaped as TypeError/AttributeError (low) | **Fixed**: strict type guards | SEC report §2 |
| RM-C-SEC-07 | Weights verification leaked formula ValueErrors; lax integer parsing (medium) | **Fixed**: strict parsing, wrapped formula errors | SEC report §2 |
| RM-C-SEC-08 | Retired skills surfaced through aliases in picker/extraction indexes (low) | **Fixed**: retired-alias exclusion; picker returns `()` for unknown/retired/restricted-only alike | SEC report §2 |
| RM-C-SEC-09 | Codec decode unbounded; SQL twin quadratic (low) | **Fixed (Python) / proposed (SQL)**: decode caps in Python; SQL half remains bounded per-job cost, still proposed | SEC report §2 |
| RM-C-SEC-11 | Cursor base64 malleability (low) | **Fixed (§32)**: canonical b64 re-encoding check; un-xfailed, 83 cursor tests pass 0 xfail | SEC report §2; MERGE_REPORT §2(b) |
| RM-C-SEC-12 | Cursor payload ranges unbounded; mint accepts unvalidatable positions (low) | **Fixed (§32)**: payload/mint ranges under F-3B-7 pin | SEC report §2; MERGE_REPORT §2(b) |
| RM-C-SEC-13 | Previous kid valid indefinitely when rotation window is None (low) | **Fixed (§32)**: closed by F-3B-8 — unbounded window unconstructible (`ValueError` at construction) | SEC report §2; MERGE_REPORT §2(b) |
| RM-C-SEC-14 | Bare ValueError / struct.error escape cursor validation (low) | **Fixed (§32)**: canonicalisation failures → `SKILL_SET_CHANGED`; int32 range-check before packing | SEC report §2; MERGE_REPORT §2(b) |
| RM-C-SEC-15 | Future `superseded_at` classifies superseded-safe, Python ≡ SQL (low) | **Fixed**: future-`superseded_at` clamp both halves (0035 SQL + Python) | SEC report §2 |
| RM-C-SEC-16 | Mixed-snapshot recompute race can write revoked evidence (medium) | **Fixed (0035, definer-side)**: job-row lock + CAS + re-derivation closes the window; Gate 4 single-snapshot contract now defence-in-depth | SEC report §2 |
| RM-C-SEC-17 | Occurrence `source_id` reassignment does not stale-mark (medium) | **Fixed (0035)**: `source_id` in stale-mark trigger | SEC report §2 |
| RM-C-SEC-18 | Definer recompute trusts worker fold/union; no union cardinality cap (medium) | **Fixed (0035, strong form)**: definer re-derives union under job row lock, rejects duplicated/unsorted/over-cap/unknown-id unions; residual boundary: worker owns extraction of permitted sources' own text | SEC report §2 |
| RM-C-SEC-19 | Admission bound has no per-principal fairness; fixed Retry-After (low) | **Open**: 2-slot bound verified under races/cancellation/connection loss; fairness belongs to upstream per-principal limiter (B composition) + jitter at API mapping. Not a bound bypass | SEC report §2 |
| RM-C-SEC-20 | Deep-pagination cost O(E) per page by design (low) | **Open**: keyset correctness verified (SQL ≡ Python incl. NULL region); page-size caps + per-session page budgets are Gate 4 API duties; ≤2 admission bounds global impact | SEC report §2 |
| RM-C-SEC-21 | Owner-trust boundary: RLS without FORCE; owner bypasses policies (info) | **Documented, not counted as pass**: `match_eligible_job` security_barrier view verified to expose exactly its predicate rows to `search_reader`; owner compromise out of scope for these proofs | SEC report §2 |
| RM-C-SEC-22 | Staging trusts `staged.manifest` counts (low) | **Open (Gate 4 duty)**: flip verification + loader recompute counts from bytes and refuse (verified); stage only `build_manifest`/`verify_manifest` output | SEC report §2 |
| RM-C-SEC-23 | `dictionary.lookup` returns retired-skill aliases (low) | **Fixed**: lookup returns only visible-skill aliases; regression `test_lookup_excludes_retired_skill_aliases` | SEC report §2 |

(RM-C-SEC-10 is not referenced in the in-tree report; no
disposition is invented for it.) Activation-phase re-proof duties
(kill-switch live re-proof, production-secret vectors, salt drill,
epoch-manager automation, Gate 4 worker proof, integrated definer
re-verification) are BLOCKED_APPROVAL — DEPENDENCY_REGISTER.md
ACT-01…06.

## RM-C-MERGE series (overnight merge, folded 2026-12-11)

Source: `c7-gate3-entry/overnight-merge/MERGE_REPORT.md` §3;
checkpoint §32. Merged-tree verification: offline 1,894/0/1/303
(→1,895 at §33), DB A 265/0 at merge, B 17/17, C 21/21, Gate 3c
40/40, M24 matrix 121/121, zero xfails remain in `tests/`.

| ID | Finding | Disposition | Source |
|---|---|---|---|
| RM-C-MERGE-01 | s11 retention tests vs 0035 suspect triggers: suspect-marking during proof tests left unresolved suspects blocking retention publishes (6 failures) | **Fixed (`63158bc`)**: production semantics correct; test state resolves pre-existing suspects via M22 §4.2 clearing (never un-mark to serving); assertions unchanged; s11_m24 15/15 both engines | MERGE_REPORT §3 |
| RM-C-MERGE-02 | Worker/definer derivation divergence: 0035 hash pin compared 16-byte skill hash to 32-byte job sha256 (never equal on real paths; synthetic 16-byte hashes masked it); derivation missed cluster members; Greenhouse `description_hash` hashed raw HTML | **Fixed (`46f0689`)**: 16-byte prefix pin; derivation spans cluster members (RM-C-3C-05); GH hash aligned to normalized text; worker eligibility mirrors `skill_derive_eligible_union`; regression `test_derivation_hash_pin_is_16_byte_prefix` | MERGE_REPORT §3 |
| RM-C-MERGE-03 | M24 matrix harness vs 0035 suspect triggers (same class as -01) | **Fixed (`6b9670d`)**: M22 §4.2 resolution inside `publish_epoch` and around oracle phases; suspect-state behaviour remains proven by KS/C8; assertions unchanged | MERGE_REPORT §3 |

Merge reconciliations recorded with the series: RM-C-G4-01
superseded by F-3B-7 (§32); RM-C-SEC-11..14 fixed and un-xfailed
(`856dccc`); B pin V1→V2→V3→V3.1→V3.2 with §2A byte-identical at
every step (§34.1); mypy-strict `worker.py` fixes (`e666283`,
typing-only, runtime re-proven by Gate 3c harness).

## RM-C-G5 series (Gate 5 perf/storage, folded at final assembly 2026-12-11)

Source: `c7-gate3-entry/gate5perf/GATE5_PERF_STORAGE_REPORT.md` §4
(branch `track-c/overnight-gate5perf` @ `f8acf8c`). Labels:
disposable PG16/PG17 measured; latency verdicts only from
loadavg<1.5 repetitions; hosted not measured.

| ID | Finding | Disposition | Source |
|---|---|---|---|
| RM-C-G5-01 | Candidate generation through `security_barrier` view: partial GIN unreachable (`&&` not leakproof); rare E=335 processes 126,698 rows/7,556 buffers vs W1 ≤6,000/≤700 — FAIL rows/buffers every class (flat full-scan signature) | **Open (adoption decision)**: V2 direct-table generation measured — passes all frozen rows criteria both engines (rare 2,727/336), buffers still FAIL common classes (7,517 vs ≤4,000); V4 narrow candidate table passes common buffers (1,664), rare buffers 1,664 FAIL vs ≤700, storage 140.71 B/corpus-job copy price (move-net priced). Priced options: (a) V2 only, (b) V2+V4 move (C recommends, measured at Step 6), (c) V2 + buffers-criteria amendment (Uzair/parent), (d) V3 barrier removal (F-owned). As-migrated view path FAILED — criterion not relaxed | GATE5 report §§2,4; ACCEPTANCE_MATRIX PERF-CANDGEN |
| RM-C-G5-02 | Shape-B recall at pre-rank bound 5,000: seq-overlap ≥0.75 floor FAILs on bounded classes (mixed10 0.562, mixed20 0.4756, max100 0.6678, max200 0.4944) while R@20/R@100 pass | **Open (frozen-rule amendment decision)**: bound sweep 5K/10K/20K/40K priced on V2 (rows/buffers/latency/recall); C recommends shape A exact for E<25,000 + per-class B bound from sweep; adoption is Uzair/parent decision, not C unilateral. Shape B remains conditional; failures retained | GATE5 report §§2,4; V1-SHAPEB |
| RM-C-G5-03 | Density sensitivity: at density 12.013 s(1)=215.22 (PG16)/216.01 (PG17) B/job exceeds 200 ceiling | **Open (stop-and-report, priced)**: linear fit slope 8.43 B/job per skill/job → s(1)=200 at density ≈10.2, s(1)=189 (E charge) at ≈8.9 (labelled projection from measured points). W1 8.497 passes with margin; binds only if real admitted-corpus density >≈10.2. Options if exceeded: displacement re-derivation at measured s; drop low-value occ evidence (priced, correctness cost); narrower union encoding (unmeasured). D-2 admitted-corpus density is final authority | GATE5 report §§1,4; PERF-MARGINAL |
| RM-C-G5-04 | Eligibility coverage: packed s(1) at full canonical eligibility, W1 worst = 193.92 B/job vs ceiling 200 (PASS) and vs E 189 charge (+4.92) | **Bounded PASS**: full matrix in report §1; if FAIL at candidate re-run, options = RM-C-G5-03 (b)/(c) + GIN predicate narrowing; E charge re-calibration at freeze is the D-2 path | GATE5 report §§1,4 |
| RM-C-G5-05 | Latency evidence partial: uncontended verdicts only where loadavg<1.5 reps captured; view-path FAILs PG16 commonA/B, mixed10A; PG17 max100A, max200A | **Open (Step 6 re-measurement)**: all other class latencies contention-labelled indicative; V2 exec percentiles are the remediation price; clean uncontended verdicts require quiet-host rerun (Step 6 integrated re-measurement retained). Rows/buffers verdicts stand | GATE5 report §§2,4; G4-LAT |
| RM-C-G5-06 | Timeout bound: max200 B under 2 s statement timeout completed 506.9 ms PG16 / 543.5 ms PG17 (view path, contention-labelled) | **Bounded**: cancellation clean both engines (57014, no partial result, no SET LOCAL leak, slot released — PERF-TIMEOUT PASS); timeout compliance at max200 depends on RM-C-G5-01/02 adoption; fail-closed behaviour verified regardless | GATE5 report §§2,4 |
| RM-C-G5-07 | Evidence limits: hosted/Supabase, Vercel cold start, Supavisor-under-cancellation, real admitted-corpus density not measured; 500K latency contention-labelled; dictionary v11 pending=0 simulated | **Open (labelled)**: disposable local clusters only per scope; each item retained at its named gate (V6 hosted, DEP-C-FIN-01 candidate density, activation) | GATE5 report §§4,5 |

## RM-C-M24RES series (M24 residuals, folded at final assembly 2026-12-11)

Source: `c7-gate3-entry/m24res/M24_RESIDUAL_REPORT.md` (branch
`track-c/final-m24res` @ `99c57fe`). Epoch-manager automation
implemented + proven PG16+PG17 (migration renumbered 0036→0037 at
final assembly; candidate 0047).

| ID | Finding | Disposition | Source |
|---|---|---|---|
| RM-C-M24RES-01 | Match service read candidates from `job` directly, but `search_reader` is deliberately denied `job.skill_ids` — match pool as `search_reader` failed candidate generation (permission denied); owner-connection harnesses masked it | **Fixed**: migration 0037 adds `match_candidate_job` security_barrier view (eligibility predicates DB-side, no active-dict pin) granted to `search_reader`; service reads through it; reader denial on `job` unchanged (sec battery 21/21). F confirms production match-pool role at activation. Final-assembly reconciliation: view + `skill_live_df` widened to 0036 self-canonical predicate, view exposes cluster columns (regression `test_singleton_epoch_base_pg.py`) | M24_RESIDUAL_REPORT; checkpoint §36 |
| RM-C-M24RES-02 | Service `_epoch_state_of` ranked dropped above unsafe, mislabelling condemned-epoch cursor restarts `EPOCH_RETIRED` vs SQL authority `EPOCH_UNSAFE` | **Fixed**: reordered to mirror the SQL authority, regression-pinned (kill-switch vectors PG) | M24_RESIDUAL_REPORT; checkpoint §36 |

## B-CAND series (candidate integration, folded at final assembly 2026-12-11)

Source: `c7-gate3-entry/candidate-prep/CANDIDATE_PREP_REPORT.md`
(branch `track-c/final-candprep` @ `01087e2`).

| ID | Finding | Disposition | Source |
|---|---|---|---|
| B-CAND-01 | Candidate dedup partition detaches singleton groups from any cluster (`cluster_id IS NULL`, `is_canonical=false`): C inline recompute never fired for singletons; they stayed stale/ineligible until a segment drain | **Fixed C-side route (b)**: clusterless job with no merge evidence is self-canonical for recompute firing + eligibility (worker servable mirror, segment pool, generic/GH firing incl. loser→canonical mapping, matching `_ELIGIBLE`, ORM parity, migration 0036 → candidate 0046: CHECK/seam-widened/definer clamp/view/indexes); B/E dedup + admission untouched; losers never eligible. Verified PG16+PG17: chain parity 0-diff, singleton scenarios 14/14, candidate harness 38/38 with `canonical_of` correction, gate3c 40/40, sec 21/21. B-side remainder: search visibility of clusterless singletons (D-CAND-03, B/E decision) | CANDIDATE_PREP_REPORT; checkpoint §35 |

## D-PRES series (preservation tooling, folded at final assembly 2026-12-11)

Source: `c7-gate3-entry/presprep/PRESERVATION_READINESS.md` §1
(branch `track-c/final-presprep` @ `8d4ee42`).

| ID | Finding | Disposition | Source |
|---|---|---|---|
| D-PRES-01 | Pending cbf5c510 package doc's literal `verify_tree` command crashes on the manifest schema (`TypeError: unhashable type: 'dict'`) — verification *procedure* defect, payload/approval binding unaffected | **Fixed (runbook)**: executable form verifies against the generated verify manifest (simulated 149/149); `presprep/push_delta.py` generates paths + verify manifest from the frozen export (dry-run reproduces cbf5c510 payload 147/147, zero divergence; scan clean). Record D-PRES-01 in the push record at landing | PRESERVATION_READINESS §§1,3,5 |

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
3. **M24 overall — SUPERSEDED 2026-12-11:** the 24/9/8 figure
   above (69585f4 era) was superseded by Gate 3b-full 39/2/0
   (checkpoint §25) and then by Gate 5 integration **41 PASS /
   0 PARTIAL / 0 NOT-RUN — overall M24 PASS at local
   integrated-disposable scope** (checkpoint §33; matrix repeat
   121/121 both engines). Candidate-scope repeat retained at
   landing; activation-phase items remain BLOCKED_APPROVAL
   (DEPENDENCY_REGISTER.md ACT-01…06). Full mapping:
   ACCEPTANCE_MATRIX.md §6.
4. **DEP-C-32:** segment re-proof PASS (local) at Gate 5
   integration (X3-09); B pin now V3.2 remotely verified @
   `d659d051` (§34.1, DEP-C-FIN-04 CLOSED); integrated Step 6 +
   hosted verification retained; pairs coefficient 0.001
   (estimated) skew-verified at integration.

## Open launch gates (not defects; retained by decision)

V1 (extraction labelled-set thresholds, RM-08), V6 (hosted matching
interference measurement, RM-02), V8 (privacy audit, RM-12),
dictionary activation (DO NOT ACTIVATE pending confirmed reviewers),
Gate 5 realized-density storage authority (RM-05), hosted migration
application (separate explicit approval; 0033/0034 existence does
not authorize it).
