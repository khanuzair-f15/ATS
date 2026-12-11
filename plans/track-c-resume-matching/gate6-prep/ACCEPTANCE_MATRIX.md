# Track C acceptance matrix — Gate 6 closure package (2026-12-11)

**Package status: PREP-COMPLETE. Gate 6 acceptance is PENDING** — final
Gate 5 acceptance (D-2 realized-density authority on the E integration
candidate) and the integrated candidate do not exist yet. Nothing in
this matrix claims integrated-candidate, hosted, or activation-ready
status. Every row carries an evidence pointer; a row without evidence
is `NOT_MEASURED`, never upgraded.

Baseline for this matrix: worktree `track-c-gate6` @ `b69a7c1`
(snapshot `ceb71ff`, checkpoint §34). Remote `track-c/c7-gate3-entry`
@ `257bd70b` (re-verified 2026-12-11 via `call-read-tool
list_commits`); Gate 3c–Gate 5 package manifest `cbf5c510` prepared,
NOT pushed (see RECOVERY_INSTRUCTIONS.md).

**Final-assembly fill (2026-12-11, JI-PROMPT-2026-12-10):** §4 PERF
slots filled from the final gate5perf report
(`gate5perf/GATE5_PERF_STORAGE_REPORT.md`, branch
`track-c/overnight-gate5perf` @ `f8acf8c`, merged at final
assembly). Dependent rows (G5-PERF, G5-SEC-BARRIER, D-2, M18, M21,
M22, G6-LAND, §8) updated to the filled evidence; statuses are
honest — measured failures stay FAILED. Candidate-integrated
re-runs remain retained (DEP-C-FIN-01).

## Status taxonomy (binding)

| Status | Meaning |
|---|---|
| `COMPLETE_VERIFIED` | Verified against a remotely read-back artifact (GitHub blob/SHA, CI run) — not merely local |
| `COMPLETE_LOCAL` | Implemented and verified on disposable local PG16/PG17 or offline; candidate/hosted re-proof retained where noted |
| `PARTIALLY_VERIFIED` | Some sub-criteria verified, named remainder open |
| `FAILED` | Measured against a frozen criterion and did not meet it; criterion not relaxed |
| `BLOCKED_DEPENDENCY` | Cannot proceed until a named prerequisite lands |
| `BLOCKED_APPROVAL` | Cannot proceed until a named human approval/decision |
| `NOT_MEASURED` | No measurement exists at the claimed scope |
| `PENDING-PERF` | Gate 5 storage/perf slot: measurement running in `track-c-gate5perf`; coordinator fills the exact slot — status assigned only from the filled evidence |

Evidence labels follow the source documents: disposable PG16.16 /
PG17.12 measured unless labelled otherwise; hosted not measured
throughout.

## 1. Gates 0–6

| ID | Criterion | Status | Evidence |
|---|---|---|---|
| G0 | Shared baseline pin `e17b5633`, S1 both legs green, RM-19 named test green at pin | COMPLETE_VERIFIED | GATE1_ARCHITECTURE_FREEZE.md header (S1 run 47900828363); docs/jobindex-resume-matching-implementation-review-2026-12-08.md §0 |
| G1 | Architecture freeze: V1 thresholds + matching criteria accepted; D-2 Option A bands accepted; sort_at NULLS LAST; integer IDF smoothing | COMPLETE_VERIFIED | GATE1_ARCHITECTURE_FREEZE.md §§5,8,9,14 (Uzair acceptance 2026-12-08 01:55–02:15 IST recorded verbatim) |
| G2-T1 | Dictionary build: ESCO v1.2.1 + O*NET 31.0 seed, int32 IDs, licence conditions; v1 built 6,309 skills / 32,576 aliases | COMPLETE_LOCAL | Checkpoint §15–§16; FINAL_REGRESSION_BASELINE.md §31 fresh-checkout (v2 rebuild byte-identical across PYTHONHASHSEED 0/1/42); canonical v1 SHA-256 `3b9f3598…` |
| G2-T1-ACT | Dictionary activation (C2 human review: timed 50-alias pilot → conditional Option B1, 600 sample, 95% defect UCB ≤1%, κ ≥0.60) | BLOCKED_APPROVAL | Checkpoint §34.4 DEP-C-FIN-05; DECISIONS_PACKET.md D-3; 33,222 aliases pending review — DO NOT ACTIVATE |
| G2-T2 | Pure extraction engine + synthetic labelled set + V1 metric harness | COMPLETE_LOCAL | Checkpoint §15; GATE5_INTEGRATION_REPORT.md §5 (simulated P=R=1.0 on 532 held-out, leakage 0) |
| G2-T3 | Independent tests: cursor salt/domain-separation/tamper, NULLS LAST keyset, IDF bounds, Shape A/B gates, admission design | COMPLETE_LOCAL | Checkpoint §15–§16; sec-e/SECURITY_VERIFICATION_REPORT.md §3 (cursor verified properties) |
| G2-C1 | Dictionary build determinism: byte-exact reproduction | FAILED | Checkpoint §31 (build nondeterminism; ID-stability PASS; canonical = preserved artifact `3b9f3598…`). Failure retained, not relabelled |
| G3a | Schema duties F-3B-1/2/3/5 (stale-mark + epoch bump, dict-currency predicate, worker/reader roles) spec-schema proof 56/56 | COMPLETE_LOCAL | Checkpoint §20; gate3a-duties/REGISTER_DELTA.md |
| G3a-AUTH | Migrations R-a `0033_c_skill_dictionary` + R-b `0034_c_skill_evidence` authored, migrated-schema re-proof 259/259, lifecycle 15/15, schema parity 0 diffs | COMPLETE_LOCAL | Checkpoint §24, §31; gate6-prep FINAL_REGRESSION_BASELINE.md §§5–6, lifecycle_results_pg16/17.json, schema_parity_results.json |
| G3b | Full M24 matrix on migrated schema (39 PASS / 2 PARTIAL at milestone) | COMPLETE_LOCAL | Checkpoint §25; m24-3b-full/M24_3B_FULL_MATRIX.md §41-ID mapping |
| G3b-FOLD | F publication-fold no-conflation countersignature | COMPLETE_LOCAL | Checkpoint §26; PROBLEM_REGISTER_CONSOLIDATED.md F-C7-1 (ordering divergence recorded for coordinator/F confirmation — see §6 below) |
| G3c | Ingestion integration on real persist paths (generic + Greenhouse): harness 40/40 both engines, seam X1–X14 real-path, F-3B-7 `UUID.int` pin | COMPLETE_LOCAL | Checkpoint §27; gate3c/GATE3C_REPORT.md §§2–4; candidate re-proof DEP-C-FIN-02 |
| G4-API | Matching API `POST /api/match` + `GET /api/skills/search`, activation DISABLED: DB 15/15 both engines, offline 154, Shape A exact 5/5 classes, B2g meets frozen floors | COMPLETE_LOCAL | Checkpoint §28; gate4/GATE4_REPORT.md §§1–3,7 |
| G4-LAT | Latency targets median ≤500 ms / p95 ≤1,000 ms per class (binding, §5) | FAILED | gate4/GATE4_REPORT.md §6 + checkpoint §28: contended cell (load 12–22) — common/single/max200 miss; max200 11/11 timeouts both engines. Criteria not relaxed; V6 hosted benchmark is the gate (RM-C-G4-03) |
| G4-RES | Resource criteria: rows/buffers per class (e.g. common A_ARR 2,312 buffers ≤4,000) | COMPLETE_LOCAL | gate4/GATE4_REPORT.md §4 (hardware-independent rows/buffers) |
| G4-PICK | Picker on real dictionary_v1 (6,309 visible): p95 7.41 ms / 60.75 ms, no trigram | COMPLETE_LOCAL | Checkpoint §28; DECISIONS_PACKET.md D-5 (trigram CLOSED BY EVIDENCE, +98 MB avoided) |
| G5-INT | Gate 5 integration verification: X3 13/13, X4 9/9, E2E 15/15, harness 41/41 both engines; M24 41/41 at local integrated-disposable scope | COMPLETE_LOCAL | Checkpoint §33; gate5-int/GATE5_INTEGRATION_REPORT.md §§2–4,7. Candidate-integrated re-proof pending (DEP-C-FIN-01) |
| G5-PERF | Gate 5 perf/storage completion (125K+500K corpora, both engines, realized density) | PARTIALLY_VERIFIED | Measurement COMPLETE (gate5perf @ `f8acf8c`): fixed 0.711/0.719 MiB PASS; marginal PASS at realized densities (W1 s(1) 187.37 PG16, packed full-eligibility 193.92), density-12.013 sensitivity corpus FAILED 215.22/216.01 (RM-C-G5-03, binds >≈10.2); displacement PASS all regimes; view-path candidate generation FAILED W1 rows/buffers (RM-C-G5-01, V2/V4 remediation priced, adoption decision pending). §4 slots filled |
| G5-SEC-BARRIER | `security_barrier` view defeats GIN candidate generation (15,076 buffers flat, 414,902 rows) | BLOCKED_APPROVAL | Measured + priced (GATE5 report §2, RM-C-G5-01): V2 direct-table generation passes all frozen rows criteria (rare 2,727 rows/336 buffers both engines) but buffers still FAIL on common classes (7,517 vs ≤4,000); V4 narrow candidate table passes common buffers (1,664) at 140.71 B/corpus-job copy price (move-net priced); V3 barrier removal = F decision. Adoption (V2 / V2+V4 move / buffers-criteria amendment) is a Uzair/parent decision at Step 6; B53 relief not assumed |
| G6-PREP | Gate 6 landing prep: baseline, handoff, registers, this closure package | COMPLETE_LOCAL | gate6-prep/ (this package); checkpoint §31, §34.3 |
| G6-LAND | Gate 6 landing executed (renumber 0043–0047 onto candidate F head 0042, candidate assembly, S1 dispatch) | BLOCKED_DEPENDENCY | Checkpoint §34.3–34.4 (DEP-C-FIN-01/03/08); INTEGRATION_HANDOFF.md |
| G6-PUSH | Gate 3c–Gate 5 preservation push (manifest `cbf5c510`, 149 files) | BLOCKED_APPROVAL | c7-gate3-entry/C7_GATE3C_GATE5_PUSH_PACKAGE.md — prepared, hash-bound, awaiting Uzair approval; NOT pushed |

## 2. Decisions D-1…D-8 (JI-PROMPT-2026-12-08-05 §6)

> Namespace warning: DECISIONS_PACKET.md reuses "D-1…D-6" for the
> 2026-12-10 final-completion decisions. This section is the -05
> architecture decisions; packet items are cited as "Packet D-n".

| ID | Criterion | Status | Evidence |
|---|---|---|---|
| D-1 | Two-key skill approval, default-none (publication fold AND skill fold AND M23 basis `permitted`) | COMPLETE_LOCAL | GATE1_ARCHITECTURE_FREEZE.md §12; 0033/0034 fold + RM-01 disposition (PROBLEM_REGISTER_CONSOLIDATED.md); sec-e §3 fold verified properties |
| D-2 | Displacement estimate only; Option A ceilings 7,900 / 8,400 / 7,300 / 11,200 independent maxima; 400 MiB binding, 340 usable, ≤200 B/job marginal, ≤8 MiB fixed; Gate 5 measured capacity difference is final authority | PARTIALLY_VERIFIED | GATE1_ARCHITECTURE_FREEZE.md §8 (accepted 2026-12-08); Gate 5 measured verdict §4: every binding ceiling PASS at realized densities 5.916/8.497 (125K+500K, both engines, packed full-eligibility worst 193.92 ≤200); density-12.013 sensitivity corpus marginal FAILED (RM-C-G5-03, fitted threshold ≈10.2 skills/job). Final authority = real admitted-corpus density (not yet measured) + candidate re-run (DEP-C-FIN-01) |
| D-3 | ESCO v1.2.1 + O*NET 31.0 seed, CC BY 4.0 conditions; transversal CC BY-SA subset excluded by default; no ISCO-08 codes/titles; immutable JobIndex int32 IDs | COMPLETE_LOCAL | GATE1_ARCHITECTURE_FREEZE.md §1; dictionary v1 build (G2-T1); RM-14 closed by design |
| D-4 | Manual-first Phase 0 backend only (no frontend, no resume parsing) | COMPLETE_LOCAL | Checkpoint §28 (backend-only API delivered; frontend out of scope); RM-03 phase-gated |
| D-5 | Detail budget 20/run max (shared) | COMPLETE_LOCAL | gate5-int X3-01 (max/run=20, 38 runs, both engines); tiered-H finalized (DEP-C-33) |
| D-6 | Candidate cap 5,000 + bounded flag + 2 s timeout + separate match quota (≤2 concurrent / ≤1 quota-class) | PARTIALLY_VERIFIED | Cap/bounded/timeout/admission mechanism COMPLETE_LOCAL (gate4 §3; X4 9/9); quota-class numerics `not_frozen` — V6 hosted benchmark required (DEP-C-FIN-07, RM-C-G4-03/05) |
| D-7 | RM-19 closed by verification (generic ingestion `_event(session)` crash) | COMPLETE_VERIFIED | PROBLEM_REGISTER_CONSOLIDATED.md RM-19 (Track A Phase H fix landed before branch point `e17b5633`; S1 CI acceptance at Gate 0 pin) |
| D-8 | Skill extraction before initial full-extraction activation | BLOCKED_DEPENDENCY | Extraction implemented (G3c) but production extraction defers fail-closed until dictionary activation (DEP-C-FIN-05) and hosted activation phase; ordering constraint honoured, activation itself not yet reachable |

## 3. Mandatory criteria M13–M26

| ID | Criterion | Status | Evidence |
|---|---|---|---|
| M13 | Parallel subagents under one coordinator; coordinator single-writer for shared files | COMPLETE_LOCAL | Checkpoint §34.3–34.4 process record; overnight merge §32 (four branches, one coordinator merge) |
| M14 | Isolated branch/worktree + central migration reservation; no subagent pushes | COMPLETE_LOCAL | Checkpoint §24 (reservation granted 2026-12-10); §34.2 (0042–0044 head-relative map; files NOT renumbered pre-landing) |
| M15 | Dependency-correct sequencing (schema → provenance/tests → API → security → perf) | COMPLETE_LOCAL | Checkpoint §§20–33 gate order; GATE1_ARCHITECTURE_FREEZE.md §13 |
| M16 | Deterministic candidate selection, integer score/tie-breaks, top-K recall vs uncapped, authenticated cursor/keyed fingerprint without retaining raw skill arrays | COMPLETE_LOCAL | gate4 §§2–3 (Shape A exact prefix; keyset walk no dup/gaps; cursor tamper rejection); sec-e §3 cursor properties. Shape B conditional: frozen Shape B failures (mixed10/max200/mixed20/pair) unchanged — see V1-SHAPEB row §5 |
| M17 | Transactional provenance: restricted skills never influence score/rank/presence/metadata or rarity weights; fail closed | COMPLETE_LOCAL | sec-e §3 differential oracle (restricted-present ≡ restricted-absent, offline + PG16/PG17, oracle detects all-base df leak); F-SEAM-1/2 closed; candidate re-proof DEP-C-FIN-02 |
| M18 | Storage reconciliation on one consistent basis with Track E handoff (400 MiB; stop-and-report band) | PARTIALLY_VERIFIED | One-basis reconciliation measured (GATE5 report §1): fixed 0.711/0.719 MiB, marginal + displacement matrices both engines/scales; E eight-field handoff delivered (`gate5perf/E_HANDOFF_GATE5.md`). Stop-and-report band: density-12 marginal breach priced (RM-C-G5-03); E freeze calibration at candidate remains (DEP-C-FIN-01) |
| M19 | Extraction-state convergence: failed/deferred stay retry-eligible | COMPLETE_LOCAL | X3-05/X3-06 (transient failures re-extract; deadline exhaustion consumes no attempts; poison stays `unavailable_retryable`); RM-C-3C-07 closed |
| M20 | README in every new folder; V1 thresholds frozen before calibration; Gate 6 push needs its own approval | COMPLETE_LOCAL | FINAL_REGRESSION_BASELINE.md §31 README audit 38/38; GATE1 §9 thresholds accepted pre-calibration; G6-PUSH BLOCKED_APPROVAL (own card) |
| M21 | Computational bounds incl. worst-case common-skill, cancellation, EXPLAIN (ANALYZE, BUFFERS) | PARTIALLY_VERIFIED | Rows/buffers bounds measured at 125K/500K (GATE5 report §2): view path FAILS W1 rows/buffers (RM-C-G5-01), V2 direct path passes rows, buffers FAIL common classes; cancellation clean both engines (57014, no residue, PERF-TIMEOUT); max200 B completes 506.9/543.5 ms under 2 s (contention-labelled, RM-C-G5-06); 200-skill latency verdicts partial (RM-C-G5-05) — G4-LAT FAILED stands |
| M22 | Revocation-safe weight epochs: historical cursors fail closed with pagination restart; suspect-marking atomic with revocation | COMPLETE_LOCAL | RM-C-SEC-01 FIXED via 0035 (same-tx suspect-marking, extended oracle); epoch parity Python≡SQL (sec-e §3); epoch-manager automation IMPLEMENTED + proven locally (m24res: definer resolve/publish, PG16+PG17; migration 0037 after assembly renumber) — activation-phase items (scheduling wiring, F production-secret re-runs, hosted proof) remain BLOCKED_APPROVAL |
| M23 | Collect/derive/retain permission distinguished from publish/use; absent/uncertain fails closed; figma/boulevard `restricted_no_retain` | COMPLETE_LOCAL | GATE1 §12 matrix (0 permitted / 19 not permitted / 21 uncertain fail-closed); X3-04 restricted fail-closed → grant; basis columns default `restricted_no_retain` (0034). Clarification briefs await Uzair approval to send (F item) |
| M24 | PG16+PG17 schema/provenance/concurrency tests before persistent ingestion; matrix repeated Gate 5 | COMPLETE_LOCAL | §6 below: 41/41 PASS at local integrated-disposable scope (matrix repeat 121/121 both engines, §33). Candidate repeat retained at landing (§34.2 checklist) |
| M25 | Convergence under stated capacity/arrival assumptions (production-shaped: shared budget, deadlines, restrictions, transient failures, fairness) | COMPLETE_LOCAL | X3 13/13 both engines incl. tier drains inside frozen W (T7 unbounded-lag label confirmed by X3-13, not violated); production scheduler must preserve claims budget + aging (B35 integrated proof, coordinator) |
| M26 | Validation integrity: calibration vs held-out V1, per-class thresholds frozen pre-calibration, Recall@500 reconciled | PARTIALLY_VERIFIED | Harness + split protocol + leakage-0 verified on synthetic (gate5-int §5); production V1 NOT_MEASURED (§5) — insufficient permitted real support never passes |

## 4. Gate 5 storage/perf slots — FILLED (final assembly, 2026-12-11)

Source: `gate5perf/GATE5_PERF_STORAGE_REPORT.md` (branch
`track-c/overnight-gate5perf` @ `f8acf8c`; disposable PG16/PG17,
migrated schema 0033+0034, ports 55551/55552; hosted not measured;
latency verdicts only from loadavg<1.5 repetitions, rows/buffers
contention-invariant). Corpora: c125_5911 (density 5.916), c125_w1
(8.497), c125_high12 (12.013 sensitivity), c500_5911 (5.919),
c500_w1 (8.492). Candidate-integrated re-runs retained
(DEP-C-FIN-01); no criterion relaxed.

| Slot | Criterion (frozen) | Status | Evidence |
|---|---|---|---|
| PERF-FIXED-1 | Fixed one-dictionary ≤8 MiB | COMPLETE_LOCAL | 0.711 MiB PG16 and PG17 (11.3× margin); components tabled in report §1 |
| PERF-FIXED-2 | Fixed two-dictionary ≤8 MiB | COMPLETE_LOCAL | 0.719 MiB PG16 and PG17 (delta +8,192 B) |
| PERF-MARGINAL | Marginal s(1) ≤200 B/job per corpus, both engines | FAILED | Realized densities PASS: 5.916 → 163.84/161.48; W1 8.497 → 187.37/182.26 (125K), 173.52/172.18 (500K); packed full-eligibility worst 193.92 (W1 125K, both engines). Density-12.013 sensitivity corpus FAILS: 215.22 PG16 / 216.01 PG17 (packed 232.46/233.24). Recorded FAILED per-corpus; RM-C-G5-03: linear fit (slope 8.43 B/job per skill/job) puts s(1)=200 at density ≈10.2 — ceiling binds only if real admitted-corpus density exceeds ≈10.2 (D-2 final authority, not yet measured on real corpus) |
| PERF-DISPLACE | Displacement all-pass at p∈{0,0.5,1} vs D-2 Option A ceilings (7,900/8,400/7,300/11,200) | COMPLETE_LOCAL | PASS every corpus × p × regime × engine, one- and two-dictionary fixed (report §1 matrix); packed full-eligibility displacement also PASS all (worst REINDEX@340 10,264 ≤11,200, high12 PG17) |
| PERF-CAPACITY | D-2 final verdict: measured capacity difference (400 MiB binding, 340 usable basis) | PARTIALLY_VERIFIED | At realized densities every binding ceiling passes (fixed, marginal ≤193.92 packed, displacement all-pass). Direct synthetic cross-check (labelled): displacement @400 MiB 39,914 (PG16) / 39,410 (PG17) jobs, @340 MiB 34,151 / 33,650. Stop-and-report: marginal breach priced above density ≈10.2 (RM-C-G5-03); final authority = real admitted-corpus density + E freeze calibration at candidate (DEP-C-FIN-01) |
| PERF-C7-125K | C7 at 125K scale (deep-page parity) | PARTIALLY_VERIFIED | Parity confirmed at 125K: deep page (keyset after rank 4,000) cost ≈ first-page cost on both engines — per-page O(E) on migrated schema (common A 406,902 vs 414,902 rows PG16 view path; direct path 326,707). Absolute buffers on view path FAIL W1 buffers criteria (RM-C-G5-01); candidate re-run retained |
| PERF-CANDGEN | Candidate-generation cost (security_barrier/GIN finding) | FAILED | As-migrated view path FAILS W1 rows/buffers on every class (rare E=335: 126,698 rows/7,556 buffers vs ≤6,000/≤700; `&&` not leakproof, GIN unreachable through barrier). Remediation measured + priced (RM-C-G5-01): V2 direct-table passes all frozen rows criteria both engines (rare 2,727/336), buffers still FAIL common classes (7,517 vs ≤4,000); V4 narrow candidate table passes common buffers (1,664), rare buffers 1,664 FAIL vs ≤700 (V2 retained for rare profiles), storage 140.71 B/corpus-job as copy, move-net priced. Adoption (V2 / V2+V4 move / criteria amendment / V3 F decision) pending Uzair/parent at Step 6 |
| PERF-RECOMPUTE | Recompute cost inside B reserve at realized density (12 s/15 s, 64 MB) | PARTIALLY_VERIFIED | Segment reserve evidence stands (Gate 3c scales inside reserve §27; X3-09 5.14 s ≤ 5.82 s reserve). Gate 5 measured churn restore waves (6,877–27,512 jobs/wave, stale→0) and full-corpus dictionary-flip recompute-restore at 125K (48.01 s PG16 / 36.18 s PG17 for 125,000 jobs) and 500K; a reserve-shaped segment run at realized density on the integrated candidate remains retained (Step 6) |
| PERF-TIMEOUT | Timeout cycles cancel cleanly (57014, advisory reacquire, no residue) | COMPLETE_LOCAL | PASS both engines: 3/3 cycles cancelled at 50 ms (57014), no partial result, no SET LOCAL leak, connection reusable, admission slot released; max200 B under 2 s timeout completed 506.9 ms PG16 / 543.5 ms PG17 (contention-labelled, RM-C-G5-06) |

## 5. Launch-gate slots V1 / V6 / V8

| ID | Criterion (frozen thresholds, never lowered) | Status | Evidence |
|---|---|---|---|
| V1-SYNTH | V1 harness on synthetic: overall P≥0.85/R≥0.75, boilerplate P≥0.90 + per-source FP ≤0.10, negation ≥0.90, ambiguity P≥0.90/R≥0.70, multilingual P≥0.80/R≥0.60 + EN-parity gap ≤0.15 (support ≥30/class) | COMPLETE_LOCAL | gate5-int §5: simulated P=R=1.0 on 532 held-out, leakage 0; watchlist not_measured (support <30) — synthetic only, never substituted for production accuracy |
| V1-PROD | Production V1 on permitted real descriptions vs frozen thresholds | NOT_MEASURED | DEP-C-FIN-06: M23-permitted real classes unavailable (figma/boulevard restricted; ~25 usable real vs ≥300 anchor, GATE1 §9). Insufficient support never passes |
| V1-RECALL | Recall R@20≥0.95 / R@100≥0.90 / R@500≥0.85 + capped-sequence-overlap floor ≥0.75 | PARTIALLY_VERIFIED | Shape A exact vs uncapped PASS; B2g meets all floors through API path (gate4 §2). W1 record: mixed10 R@500 0.870 (thin margin), overlap mixed10 0.604 / max200 0.659 FAIL floor — Shape B conditional, failures retained (GATE1 §5) |
| V1-SHAPEB | Shape B conditional acceptance (every applicable recall+overlap threshold) | FAILED | Frozen Shape B failures unchanged (mixed10/max200/mixed20/pair, checkpoint §28) — recorded, not re-litigated; Shape A is the default path |
| V6 | Hosted benchmark: quota-class numerics freeze, latency targets, search-interference ≤+5/+40 ms at ≤2 match clients, Vercel cold start | NOT_MEASURED | GATE1 §10 slots M-W1…M-W5 filled, all hosted NOT MEASURED; DEP-C-FIN-07; RM-02 launch gate. Runs only under Track F authorization U-06 |
| V8 | Privacy audit (POST body, hash-fingerprinted cursor, log scrubbing, stateless requests) | NOT_MEASURED | RM-12: design implemented + logging capture clean locally (sec-e §3); launch-gate audit retained, not run |

## 6. M24 41-ID matrix (final mapping)

Source of record: m24-3b-full/M24_3B_FULL_MATRIX.md §41-ID mapping
(39 PASS / 2 PARTIAL at Gate 3b milestone), updated by
gate5-int/GATE5_INTEGRATION_REPORT.md §7 + REGISTER_DELTA.md §3
(X3, X4 → PASS; other 39 re-proven, matrix repeat 121/121 both
engines on the integrated chain). Overall M24: **PASS at local
integrated-disposable scope** — not a hosted, candidate, or
activation claim. Activation-phase items remain `BLOCKED_APPROVAL`
(gate5-int §7 list; DEPENDENCY_REGISTER.md).

| ID | Status | Evidence |
|---|---|---|
| S1 | COMPLETE_LOCAL | Gate 3a chain cycle (prior, re-proven in 121/121 repeat §33) |
| S2 | COMPLETE_LOCAL | Gate 3a parity (prior, re-proven §33) |
| S3 | COMPLETE_LOCAL | Gate 3a (prior, re-proven §33) |
| S4 | COMPLETE_LOCAL | Prior (re-proven §33) |
| S5 | COMPLETE_LOCAL | Prior (re-proven §33) |
| S6 | COMPLETE_LOCAL | Gate 3a chain (prior, re-proven §33) |
| P1 | COMPLETE_LOCAL | Prior, re-proved 3a (§33 repeat) |
| P2 | COMPLETE_LOCAL | Prior, R1 schema-enforced (§33 repeat) |
| P3 | COMPLETE_LOCAL | Prior (§33 repeat) |
| P4 | COMPLETE_LOCAL | Batch versioning run, 14 checks (m24-3b-full) |
| P5 | COMPLETE_LOCAL | Prior (§33 repeat) |
| P6 | COMPLETE_LOCAL | Prior (§33 repeat) |
| P7 | COMPLETE_LOCAL | Prior (§33 repeat) |
| P8 | COMPLETE_LOCAL | Prior (§33 repeat) |
| P9 | COMPLETE_LOCAL | Tombstone semantics run, 12 checks (m24-3b-full) |
| P10 | COMPLETE_LOCAL | Prior (§33 repeat) |
| P11 | COMPLETE_LOCAL | Generation fencing run, 10 checks (m24-3b-full); F-3B-6 fencing predicate in Gate 3c worker contract |
| P12 | COMPLETE_LOCAL | Prior (§33 repeat) |
| E1 | COMPLETE_LOCAL | Prior (§33 repeat) |
| E2 | COMPLETE_LOCAL | Prior + retired-cursor oracle path (m24-3b-full) |
| E3 | COMPLETE_LOCAL | Spec-API oracle ≥50 queries + walks + errors (m24-3b-full) |
| E4 | COMPLETE_LOCAL | Oracle at every servable epoch 2,3,4 (m24-3b-full) |
| E5 | COMPLETE_LOCAL | Prior (§33 repeat) |
| E6 | COMPLETE_LOCAL | Prior + suspect 503 in C8/KS runs; QF-13a page-1 503 implemented §28 |
| E7 | COMPLETE_LOCAL | Ordering inside byte-identical oracle (m24-3b-full) |
| E8 | COMPLETE_LOCAL | Error bodies byte-identical (m24-3b-full) |
| C1 | COMPLETE_LOCAL | Tamper matrix + F vectors, 22 checks C1–C3 (m24-3b-full) |
| C2 | COMPLETE_LOCAL | Cross-session run (m24-3b-full) — M24 ID C2; not the dictionary-review C2 (DEP-C-FIN-05) |
| C3 | COMPLETE_LOCAL | Rotation run + F-3B-8 fix (m24-3b-full) |
| C4 | COMPLETE_LOCAL | NULL walk + generated-column fact (m24-3b-full); NULL `sort_at` region served (gate4 §2) |
| C5 | COMPLETE_LOCAL | Mid-walk eviction/publish run (m24-3b-full) |
| C6 | COMPLETE_LOCAL | Prior (§33 repeat) |
| C7 | COMPLETE_LOCAL | Deep-page buffers parity at 5K scale (m24-3b-full); 125K = PERF-C7-125K slot |
| C8 | COMPLETE_LOCAL | PG admission + cursor retry run (m24-3b-full); admission 2+1 saturation (gate4 §3) |
| X1 | COMPLETE_LOCAL | 140-pair transition table + DB persistence (m24-3b-full) |
| X2 | COMPLETE_LOCAL | Prior (§33 repeat) |
| X3 | COMPLETE_LOCAL | Production-shaped convergence X3-01…13, 13/13 PG16+PG17 (gate5-int §2) |
| X4 | COMPLETE_LOCAL | Integrated admission conformance X4-00…08, 9/9 PG16+PG17 (gate5-int §3) |
| R1 | COMPLETE_LOCAL | Prior (§33 repeat) |
| R2 | COMPLETE_LOCAL | Prior (§33 repeat) |
| R3 | COMPLETE_LOCAL | Prior (§33 repeat) |

Counts: 41 COMPLETE_LOCAL · 0 PARTIAL · 0 NOT-RUN. The §31-era
24/9/8 figure and the Gate 3b 39/2/0 figure are superseded by this
mapping (checkpoint §31, §33).

## 7. Regression baseline (Gate 6 comparison point)

| Suite | Status | Evidence |
|---|---|---|
| Offline canonical | COMPLETE_LOCAL | **Final assembly: 1,913 passed / 0 failed / 1 skipped / 319 deselected** (merged tree §§35–38; §33 baseline 1,895/0/1/303, delta = new m24res/singleton tests); FINAL_REGRESSION_BASELINE.md §§1,13 |
| DB segment A | COMPLETE_LOCAL | **Final assembly: 265/265 both engines** (chain incl. 0037). RM-C-G5I-03 greenhouse-scale test passed in this run (quiet host); disposition stands — closure only on controlled-load integrated evidence, 60 s bound unchanged (DEP-C-FIN-09). §33 state was 264/265 under contention |
| DB segment B (Gate 4) | COMPLETE_LOCAL | 17/17 both engines (final assembly; mirror view aligned to 0037) |
| DB segment C (sec battery) | COMPLETE_LOCAL | 21/21 both engines (final assembly, chain incl. 0037) |
| DB segment D (m24res PG proofs) | COMPLETE_LOCAL | 16/16 both engines (final assembly; fresh-DB isolation — shared-DB interference with s11_m24 diagnosed and isolated, no test dropped) |
| Schema parity ORM vs 0033/0034 | COMPLETE_LOCAL | 0 diffs, 6 expected notes (FINAL_REGRESSION_BASELINE.md §6); candidate chain structural parity 0-diff at 0047 (final assembly) |
| Migration lifecycle 0001→0037 (candidate 0047) | COMPLETE_LOCAL | Final assembly: 0035+0036+0037 upgrade/downgrade/re-upgrade PASS PG16+PG17; candidate chain 46 steps, cycle parity 0-diff; 0018 never applied (FINAL_REGRESSION_BASELINE.md §5; §30 for 0035) |
| Secret/restricted-data scan | COMPLETE_LOCAL | Clean; 0 hits on 147-file payload (push package scan; FINAL_REGRESSION_BASELINE.md §8) |
| Ruff / Mypy strict | COMPLETE_LOCAL | Final assembly: Ruff clean canonical scope (skills+api; src+tests 43 = pre-existing base, zero new); Mypy strict clean skills 33 + api 9 files |
| S1 CI on landed chain | NOT_MEASURED | Workflow still targets 0024; operator patch + Uzair dispatch required (DEP-C-FIN-08; INTEGRATION_HANDOFF.md §4) |

## 8. What Gate 6 acceptance still requires

1. PERF slots (§4) FILLED from the final gate5perf report
   (2026-12-11); re-run on the E integration candidate
   (DEP-C-FIN-01) still required — D-2 final verdict from real
   admitted-corpus density. RM-C-G5-01 adoption decision (V2 /
   V2+V4 / criteria amendment) is a Uzair/parent decision.
2. DEP-E-I7 seam re-proof on the candidate, E countersigned
   (DEP-C-FIN-02).
3. 0044 allocation (Packet D-1) → renumber + §34.2 re-verification
   checklist on the candidate (DEP-C-FIN-03).
4. RM-C-G5I-03 controlled-load re-run with B35/ERR-183 at the
   integration gate (DEP-C-FIN-09).
5. Operator patch + Uzair S1 dispatch, green PG16+PG17
   (DEP-C-FIN-08).
6. Preservation push `cbf5c510` approved and landed, or a
   superseding consolidated batch including this package
   (G6-PUSH).

Until 1–6 hold, Gate 6 is **prep-complete, acceptance pending**.
Hosted application, dictionary activation, Gate 4 activation, and
V1/V6/V8 launch gates remain separately gated after Gate 6.

Skipped/not checked: no test was re-run for the Gate 6 package
itself (evidence cited, not regenerated); the §4 fill at final
assembly used the final gate5perf report @ `f8acf8c`, superseding
this package's partial-state note. Final-assembly verification
counts are recorded in checkpoint §38 and
`final-assembly/FINAL_ASSEMBLY_REPORT.md` (offline 1,913/0/1/319;
DB A 265/265, B 17/17, C 21/21, D 16/16; gate3c 40/40; matrix
121/121; gate5int 41/41; candidate 38/38 — PG16+PG17).
