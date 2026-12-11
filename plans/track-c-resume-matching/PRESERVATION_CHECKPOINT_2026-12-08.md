# Preservation Checkpoint — Track C Resume Matching (JI-PROMPT-2026-12-08-05), 2026-12-08

Milestone 1 preservation record. Branch `track-c/resume-matching-05`, worktree `~/workspace/jobindex-q22/worktrees/track-c-resume-matching-05`. **Milestone 1 PUSHED 2026-12-08: remote commit `6675d29c5d18d020540052dab0637aaa90a2d669`, 30/30 blobs verified** (manifest SHA-256 9481c560…; integration/main unchanged; zero deployments). This checkpoint is updated in-repo at milestone 2 preparation; the repo is self-contained for resume (§10) — evidence under `evidence/`, governing docs under `docs/`. Push route per milestone (on Uzair approval): push-files CLI raw bytes → remote branch `track-c/resume-matching-05` only (never final-backend-integration/main); per-file blob equality hard stop; fresh-checkout verification after push; sync recorded in `.muse-github-snapshot-sync.json`. Coordinate via integration coordinator (main chat); re-verify remote HEAD at push time. **Sibling landings:** Track A -07 LANDED — remote branch `track-a/perf-closure-docs-2026-12-08` @ `e736244cd1c46cf570d9f66b848a501a354838b3`, 7/7 blobs verified (checkpoint blob 189ecd65…); §37 remotely preserved; final-backend-integration unchanged at e17b5633… (A used an isolated branch; integration remote HEAD did not advance) — C milestone 1 remote-HEAD verification base remains e17b5633…; §38's reference to committed §37 `4032085d…` is now backed by remote preservation. Track B1: remote branch `track-b/gate1b-b1-2026-12-08` @ `0ccba171…`, blobs verified. Integration `IMPLEMENTATION_CHECKPOINT.md`/master plan are A-owned — C's branch checkpoint copy is branch-local and must not overwrite integration copies.

## 1. Completed + verified (milestone 1 scope)

| Item | Evidence |
|---|---|
| Gate 0 PASS; shared pin `e17b5633cc5d720f7e91a4737274c40c62271520` | S1 run 47900828363 (#65) PG16+PG17 green, guard 247; RM-19 named test green at pin (C 1 passed 3.52s; E read-back 1 passed 5.83s, no discrepancy); checkpoint §38; repo `evidence/t1-gate0/GATE0_PASS_RECORD.md` |
| Gate 1 freeze (W1–W5 integrated) | `GATE1_ARCHITECTURE_FREEZE.md` (this folder); W1–W5 evidence in repo `evidence/` (w1…w5) |
| V1 + matching ACCEPTED (2026-12-08 01:55–01:56 IST) | freeze §9/§5 verbatim + metric enforcement; commit 6098707 |
| D-2 revised package + Option A ACCEPTED (2026-12-08 02:15 IST) | `D2_REVISED_DECISION_PACKAGE_2026-12-08.md`; freeze §8; E inputs `track-e-consolidation-2026-12-08/10-phase0-anatomy.md` SHA-256 6fb94a93… |
| QF-01 P2 outcome recorded | freeze §12; M23 matrix §1.1a (repo `evidence/w4-m22-m23-design/M23_PERMISSION_MATRIX.md`); F evidence `integration/evidence/track-f-phase2-2026-12-08/ws-e-source-permission/`; commit 89f862b |
| Contract v1 frozen + supersession mapping | freeze §11; register DEP-C-15/16; D notified; commit a2333f6 |
| Cross-track register current | goal files `jobindex-cross-track-dependency-register-2026-12-08.md` |
| Skills package skeleton | `src/jobindex/skills/{__init__.py,README.md}` (committed 6098707) |

## 2. Workstream state

- **T0 (coordinator): complete** — acceptance recording, D-2 package, P2 record, contract reconciliation, this checkpoint.
- **T1 dictionary: COMPLETE + VERIFIED (milestone 2)** — dictionary v1 built (6,309 skills, 32,576 aliases; ESCO 13,485 harvested, 454 transversal excluded, 14 ISCO-screen flagged; O*NET 8,753 technologies, 2,652 wave-1; 51 merges; 20 coined). Gates Q1–Q6 pass (measured). **Activation verdict: DO NOT ACTIVATE** — 32,361 aliases `auto_generated_pending`, 215 single-reviewed, 0 double-reviewed (measured); double-review union 467 aliases + 7 stoplist forms; human throughput not measured (estimated 34–69 h QA-sample path / 274–547 h strict, assumed 30–60 s/touch). Coordinator re-verified: 22 dictionary tests passed, Ruff/Mypy clean. ID registry: 11,952 issued (5,643 not visible in v1 — accepted as issued, append-only, never renumbered; pre-report restarts disclosed in release notes). Frequency basis synthetic/dictionary-internal (M23: 0 permitted real classes; re-freeze at W2 calibration). ESCO via official API (portal CSV blocked by privacy/e-mail flow; English-trimmed; fail-closed on HTTP 500 records). Pilot: 200 skills/220 aliases, 16 flagged, agent-workflow 16.453 s measured; 403 O*NET generic category phrases excluded dictionary-wide.
- **T1↔T2 integration: COMPLETE + VERIFIED (milestone 2)** — `tests/skills/test_dictionary_extraction_integration.py` (6 passed): real dictionary loads via manifest-verifying loader into `AliasIndex.from_mappings` (context rules from handoffs); normalization parity T1/T2 on samples; extraction over real dictionary emits Python/PostgreSQL, suppresses negated Java, bare go/r/c emit nothing; DO NOT ACTIVATE guard asserted. Integration findings (v2 corrections): (1) 3 slash-compound token aliases (`C/C++`, `DATACOM/DB`, `GN&C`) carry multiple T2 keys (T1 keeps `c/c++` one string; T2 splits on `/`) — mapped as ngram at the seam; v2 build must emit ngram for slash-compound forms. (2) `tech-neighbour` context rule requires a neighbour token; co-occurring unambiguous tech skill alone does not satisfy it — v2 handoff should add any-tech-skill co-occurrence. (3) Two Python skills (O*NET 1967, ESCO 5534) share the `python` form (the 1 ambiguous merge not merged) — both context_required per Q6.
- **T2 extraction + harness: COMPLETE + VERIFIED (milestone 2)** — `src/jobindex/skills/extraction/` (engine, state machine, harness, synthetic generator, split), `tests/skills/extraction/`, `tests/skills/fixtures/synthetic_v1/`. Coordinator re-verified: 51 passed, Ruff/Mypy strict clean. Synthetic V1: 1,295 postings, leakage 0, calibration + fresh-partition held-out all-pass **simulated** (launch V1 not measured). Dictionary seam `AliasIndex.from_mappings` awaits T1 loader integration.
- **T3 tests/prototypes: COMPLETE + VERIFIED — joins milestone 1** — `src/jobindex/skills/matching/` (cursor codec, NULLS LAST keyset, IDF idf1000_ln_v1, Shapes A/B, admission prototype), `tests/skills/matching/`, `plans/track-c-resume-matching/gate2-t3/`. Coordinator re-verified: 87 passed (offline), Ruff + Mypy strict clean; db suite 3 passed PG16.15 + 3 passed PG17.12 (T3 run). Shape A exact vs uncapped reference (all classes pass); Shape B: common/single/rare pass, **mixed10 FAIL (R@500 0.818, overlap 0.605), max200 FAIL (overlap 0.609)** — thresholds untouched, B conditional, A default. M21 re-measurement partial (contended cell; rows FAIL on LATERAL-unnest SQL form — Gate 4 adopts W1 plan form; times not measured; 200-skill unresolved; cancellation/cleanup PASS).
- Gate 3 schema design: not started (prerequisites §5).

## 3. Remaining tasks (priority order)

1. ~~Milestone 1 push~~ DONE: remote `track-c/resume-matching-05` @ `6675d29c…`, 30/30 blobs verified, sync record written.
2. ~~Complete T1–T3 + integrate~~ DONE (Gate 2 complete; T1/T2/T3 + integration verified). Milestone 2 push package (this milestone): T2 + T1 + integration + self-contained evidence/docs + checkpoint updates. Snapshot exclusions (size ceiling, reproducible): `dictionary_v1.json` (21.6 MB) + upstream binaries — build via `scripts/skills/build_dictionary.py` from pinned upstream, manifest hashes pin outputs.
3. Dictionary alias review completion (second reviewer: 467-alias union + 7 stoplist; routine QA disposition) — activation prerequisite, human/agent review track, not measured throughput.
3. Gate 3 entry: migration reservation after E 0025 (explicit-revision lineage); schema implementation (freeze §1/§6 DDL); M24 PG16+17 provenance/concurrency proofs (3b) before ingestion integration (3c).
4. Gate 4: match API, M21 numerics on integrated corpus, Shape B re-proof, 200-skill resolution.
5. Gate 5: M18 measured displacement vs accepted ceilings; V1 on permitted real captures (as classes re-acknowledge); leakage oracle integrated.
6. Gate 6: handoff; V6 hosted (F U-06) + V1 launch gates.

## 4. Approved decisions (binding)

- Gate 1 partial acceptance Option 2 (01:55–01:56 IST): V1 thresholds (P≥0.85/R≥0.75; boilerplate P≥0.90 + per-source FP ≤0.10; negation ≥0.90; ambiguity P≥0.90/R≥0.70 per-token; multilingual P≥0.80/R≥0.60, EN-parity ≤15pp; support ≥30/class ≥20/language; κ<0.60 ⇒ not measured) + enforcement (denominators, Wilson CIs, zero-denominator ⇒ not measured, insufficient support never passes, fresh-eval-set rule); matching R@20≥0.95/R@100≥0.90/R@500≥0.85/overlap≥0.75 (single 0.802 passes; mixed10/max200 fail); sort_at DESC NULLS LAST; IDF idf1000_ln_v1; credits + coined skills; cursor per-session salt + domain-separated fingerprint; ≤2 global admission; median ≤500 ms / p95 ≤1,000 ms, 2 s timeout; extraction retryable/terminal states; V6 adaptive corpus; M18 measured-capacity-diff protocol.
- D-2 Option A (02:15 IST): ceilings 7,900 / 8,400 / 7,300 / 11,200 (independent maxima); 400 MiB binding, 340 usable, ≤200 B/job, ≤8 MiB fixed; corpus-shrink planning; Gate 5 measured difference final; stop-and-report on breach.
- Decisions D-1…D-8, M1–M26 (review doc `jobindex-resume-matching-implementation-review-2026-12-08.md`); landing order -02→-01→-05→-03; 0025 = E first.

## 5. Pending approvals / prerequisites

- Milestone 2 preservation push — **LANDED 2026-12-08** (see §8/§11). Gate 3-entry prep commits (DEP-C-30 recording, admission re-base, M24 plan, entry checklist) are local-only, preserve at next milestone.
- Dictionary activation — blocked until alias review completes + separate activation decision (never automatic).
- WIP push — no longer needed for T1 (verified); retained only as fallback route for future partial work.
- **Gate 3 prerequisite tracker (2026-12-08 14:50 IST): DEP-C-30 ✓ RELEASED** (B Gate 1B Option 1A + safeguards approved; limiter selection frozen; B Gate 2 publishes admission interface); **DEP-C-32 OPEN** (B Gate 3 Step 2 OP-1/2/3 + candidate reserve unapproved pending bounded dedup profiling, disposable PG); **DEP-C-33 OPEN** (B Gate 4 measured f + freshness freeze pending; C λ<S_skill(1−f) re-run on delivery); **M24 matrix pending** (plan `gate3-prep/M24_TEST_PLAN.md`); **migration reservation pending** (order: 0025 E → B limiter → C skill schema at Gate 3 entry onto actual head). Checklist: `gate3-prep/GATE3_ENTRY_CHECKLIST.md`.
- F clarification-brief sending (Uzair, F item); P4 dry-run execution (separate approval); QF-04/05/06 robots/Comeet policy (Uzair).
- Gate 6a-style approvals per future milestone; hosted steps (0022–0024, U-06 benchmark, activation) each separate.

## 6. Problem register state

RM-01…RM-19 dispositions maintained in review doc (RM sections) + this §6; **gap: no standalone problem-register CSV in repo tree** (dispositions summarized here + review doc; RM-19 closed, others tracked via freeze §14/review); RM-19 closed by verification at pin (fix f5531e5). Track B: PERF-06 (distributed limiter), PERF-07 (large-board persistence deadline), PERF-08 (deferred-enrichment convergence) OPEN — activation blockers, not C-code blockers. Known failures/unresolved: mixed10 overlap 0.604 + max200 0.659 FAIL vs 0.75 floor (W1 synthetic); mixed10 R@500 0.870 thin margin; 200-skill performance unresolved (W1 contended breach A 14.6 s / B 5.6 s); V1 real-description support insufficient ⇒ not measured (0 permitted classes; figma/boulevard `restricted_no_retain`); hosted performance not measured.

## 7. Cross-track dependencies (register is authoritative)

DEP-C-16…34 (contract v1 frozen; F re-acknowledgement 34 — P2 complete no flips). **Track B acknowledgement (2026-12-08):** D-2 Option A noted; DEP-C-33 confirmed (B Gate 4 publishes measured f with freshness freeze for C λ<S_skill(1−f) re-run); DEP-C-30 **RELEASED 2026-12-08 14:50 IST** (Gate 1B Option 1A + safeguards approved; one event recorded once; B-dependent C values un-provisional; T3 re-based in `gate2-t3/ADMISSION_DESIGN.md`); DEP-C-32 OPEN (Step 2 unapproved pending dedup profiling); DEP-C-33 OPEN (Gate 4 measured f pending); **T3 admission prototype concurred** — DB-internal concurrency control (two advisory locks, zero storage), distinct from upstream limiter domains, no limiter state-budget consumption; B Gate 5 contract restatement carries the interface (skill-derivation detail fetches admit via B limiter domains + enrichment follow-up contract; ≤2 match-execution bound C-owned); T3 design proceeds on that basis (`gate2-t3/ADMISSION_DESIGN.md`). **Sibling landing: B1 preservation on remote branch `track-b/gate1b-b1-2026-12-08` @ `0ccba171…`, blobs verified.** DEP-D-06/10 (D consumes v1 declarations; -03 approved 01:59 IST, U-D6 C owns bands — now accepted); **D sibling landing: remote `ji-2026-12-08-03-remaining67` @ `516512f1…` (28/28 blobs) preserves WIP state only — A21–A24 UNVERIFIED at preservation time; C consumes DEP-C-16 designations only from verified records (Wave 1a local completion = separate later record); A22 = F security-review item, not a pass; final limiter/extraction-contract re-verification at integration (B Gate 5; Wave 1a Step 6); C does not wait for Wave 1a**; DEP-F-02/04 (V6 slots M-W1…M-W5; M23 acknowledgement + privilege re-proof); ingestion order -02→-01→-05→-03. Migration reservations: 0025 = E (`down_revision="0024_s7_coverage"`, reserved-by-decision); **B limiter migration next after 0025; C skill schema at Gate 3 entry onto actual head (post-B)**; D waves + F migrations per central registry; explicit-revision lineage only (raw graph retains retired 0018 terminal; never bare `alembic upgrade head`); B conditional on Gate 1B; D one coverage migration per wave.

## 8. Exact SHAs

- Pin: `e17b5633cc5d720f7e91a4737274c40c62271520`; main: `58ba693eab9ca00247d7d00be57c3cf749f409ac` (untouched).
- Branch base (pin-tree-equal): `15754f5` + alignment `dc7ae80` (386 files tree-equal to pin; S1 guard blob 3351624a…).
- Branch commits: 7660340 (freeze draft + §38) → 240c40a (proposal-ready) → 0ef32fe (§38 pointer) → 6098707 (acceptance + D-2 package) → 89f862b (P2 record) → a2333f6 (v1 supersession) → milestone-1 commit (this checkpoint + acceptance record; SHA in package).
- Sibling landings: Track A -07 LANDED remote `track-a/perf-closure-docs-2026-12-08` @ `e736244cd1c46cf570d9f66b848a501a354838b3` (7/7 blobs; §37 `4032085d77e4a8b869b514025eaa901650c515d0` remotely preserved; final-backend-integration unchanged e17b5633…). Track B1 remote `track-b/gate1b-b1-2026-12-08` @ `0ccba171…` (blobs verified).

## 9. Tests + reproduction

- S1 run 47900828363: PG16+PG17, 247 DB tests ×2 passes/leg, head 0024 (CI evidence, Track A record f18d1e2a…).
- RM-19: `tests/db/test_ingestion_generic.py::test_full_run_persists_normalized_jobs_and_evidence` green at pin (disposable PG16.15 @0024).
- W1 M21 criteria: repo `evidence/w1-m21-resource-bounds/` (rows/buffers criteria; times contention-inflated).
- Local: `~/workspace/jobindex-q22/venv/bin/python -m pytest -m "not db" -q` (offline); DB tests need `JOBINDEX_DATABASE_URL` (disposable only). Milestone 1 verification results in the package.
- Gate 2 commands: `PYTHONPATH=src pytest tests/skills -m "not db"` (dictionary 22 + extraction 51 + matching 87 + integration 6 = 166 passed at milestone 2 verification) + Ruff/Mypy on `src/jobindex/skills` + `scripts/skills`.
- Dictionary build: `scripts/skills/download_upstream.py` then `scripts/skills/build_dictionary.py` (pinned ESCO v1.2.1 API harvest + O*NET 31.0 zip; manifest SHA-256 pins artefacts; `dictionary_v1.json` SHA-256 `3b9f3598…`).

## 10. Resume instructions (new session)

Read order (repo alone suffices): (1) this checkpoint; (2) `GATE1_ARCHITECTURE_FREEZE.md` (status + §8/§9/§14); (3) `D2_REVISED_DECISION_PACKAGE_2026-12-08.md`; (4) `docs/jobindex-cross-track-dependency-register-2026-12-08.md` (DEP-C rows + migration table; goal-file copy is the living record between milestones); (5) `docs/jobindex-resume-matching-implementation-review-2026-12-08.md` (M1–M26); (6) checkpoint §38–§39 in `IMPLEMENTATION_CHECKPOINT.md` (repo root); (7) `evidence/` W1–W5 + Gate 0 record. Branch/worktree above; venv `~/workspace/jobindex-q22/venv`; tests need `PYTHONPATH=src` (venv editable install points at a sibling checkout) and proxy vars unset (`env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u all_proxy -u NO_PROXY -u no_proxy`). Do not redo: Gate 0, Gate 1 freeze/acceptance recording, D-2 recomputation, P2 recording, contract reconciliation, milestone 1 push (remote 6675d29c…). Next actions: §3 priority order. Boundaries: no push without per-milestone approval; no hosted mutation/activation/deployment/frontend/resume parsing; no real description retention without M23 permission (synthetic only until re-acknowledgement); mandatory skills @ponytail/@karpathy-guidelines/@supabase/@supabase_postgres_best_practices (all available); README in every new folder; explicit staging only.

## 11. Milestone 2 preservation (2026-12-08)

- Approved snapshot: local HEAD `ebeee1eb8a95efe036388047ce4bb84178ab866a`, manifest SHA-256 `05b01f6c2710865977b3d247caa632e66d6cf7ec88a03688fe76722ee98a9ad0` (163 files + manifest = 164). Pre-push verification: manifest hash recomputed exact; 163/163 blobs exact at snapshot; destination remote HEAD was `6675d29c…`; integration `e17b5633…` + main `58ba693e…` unchanged; secret scan over 164 files clean; fixtures synthetic-labelled (`tests/skills/fixtures/synthetic_v1/`), no real description text (M23: 0 permitted classes).
- Push: single request exceeded MCP body limit (HTTP 413, content unchanged) → transported as 8 sequential chunk commits on `track-c/resume-matching-05`; **snapshot-final remote SHA `26a55a9cd9ee99474cd646d67648ff15cbb624d1`**; docs-only addendum on top: remote HEAD **`a274dce4d2cc0f2280c9d5253c9b254f7ed195ee`** (Gate 3-entry prep docs, local `2b99601`; verified parent chain a274dce4 → 26a55a9c); post-push verification **164/164 remote blobs exact** vs approved snapshot; integration/main re-verified unchanged after push.
- Fresh-checkout readback: checkpoint, freeze (`a66fb992…`), D-2 package (`66f493ba…`), dependency register, review doc (M1–M26 + RM dispositions), evidence/ (Gate 0 record, W1–W5) all remotely accessible at `26a55a9c…` with exact blob SHAs.
- Dictionary reproduction (C1, measured): **FAIL byte-exact** — regenerated `5cd5e519…` vs recorded `3b9f3598…`. O*NET re-download byte-exact; ESCO live-API drift (same counts/bytes, different raw SHA-256); licence-snapshot fetch failed. **ID stability PASS**: 11,952/11,952 original IDs unchanged, 0 lost, +163 append-only. Unresolved preservation gap: GitHub-only resume cannot reproduce dictionary v1 byte-exactly from re-download; artifact package prepared (`gate3-prep/ARTIFACT_PRESERVATION_PACKAGE.md`, dictionary gz `5045ede0…` decompressing to `3b9f3598…`) — push needs Uzair approval.
- Resume-from-GitHub test: followed §10 read order against the remote tree. Gaps found + fixed in this update: stale goal-`hidden_files` pointers replaced with repo `evidence/` paths; standalone RM problem-register CSV absent from repo (dispositions in review doc + §6 — recorded as gap, not silently assumed). No essential resume step requires Muse goal/hidden storage after these fixes; dictionary reproduction needs network re-download of pinned upstreams (checksums in provenance) **and currently fails byte-exact** (ESCO API drift; C1 verdict above) — artifact package approval closes the gap.
- Known failures carried forward (not passes): dictionary activation BLOCKED (32,361 aliases pending review, second reviewer outstanding — `DO NOT ACTIVATE`); production V1 **not measured** (synthetic harness results are simulated only); Shape B mixed10 (0.604) + max200 (0.659) overlap FAIL vs 0.75 floor; 200-skill performance unresolved; hosted V6 not measured; M23 binding (0 permitted classes).
- Next actions: Gate 3 prerequisites — DEP-C-32 (B reserve; Step 2 unapproved pending dedup profiling), DEP-C-33 (B Gate 4 measured f → λ<S_skill(1−f) re-run), M24 matrix at Gate 3 (plan `gate3-prep/M24_TEST_PLAN.md`), migration reservation after E 0025 → B limiter → C (checklist `gate3-prep/GATE3_ENTRY_CHECKLIST.md`). Preserve Gate 3-prep commits at next milestone.

## 12. Uzair consolidated decisions D1–D6 + C1–C6 preservation state (2026-12-08 18:40 IST; recorded 18:51 IST)

### 12.1 Decisions D1–D6 (verbatim-summary; Uzair, 2026-12-08 18:40 IST)

- **Decision 1 — C2 dictionary review resourcing:** Accept the timed 50-critical-alias human pilot followed by conditional Option B1. Prepare reviewer assignment, blind review batches, disposition schema, adjudication workflow, review instructions. AI/subagent adjudication must not be represented as independent human review. Before committing to full review workload, confirm two independent human reviewers + an adjudicator are available; replace estimated human throughput with measured pilot results. Retain critical 467-alias + seven-stoplist-form review requirements. For the 600-alias routine sample: freeze stratified sampling method + thresholds before sampling; require statistically appropriate 95% defect-rate upper confidence bound ≤1%; require Cohen's κ ≥0.60; report per-stratum results + insufficient-support cases honestly; resolve all critical defects + reviewer disagreements; do not modify population or sampling method retrospectively to manufacture a pass. B1 bulk acceptance requires a separate recorded residual-risk decision after actual human review evidence. Dictionary remains **DO NOT ACTIVATE**. Human review must not unnecessarily block independent backend implementation, synthetic verification, or preservation.
- **Decision 2 — C5 storage: S1.** Build + measure the existing schema design on disposable PG16+PG17 at the earliest authorized Gate 3a measurement point. Retain all D-2 Option A ceilings (D1 7,900; marginal @400 8,400; marginal @340 7,300; REINDEX @340 11,200; marginal ≤200 B/job; fixed ≤8 MiB; total budget 400 MiB). No ceiling amendment authorized. Measure individual tables, indexes, alias storage, mapping storage, epoch retention, one- + two-dictionary coexistence, schema-only overhead, maintenance workspace. Track E notified: previous fixed-overhead reserve superseded for interim planning by estimated 10.91 MiB central + 13.06 MiB two-dictionary figures — planning warnings, not accepted limits. If measured fixed storage exceeds 8 MiB, stop before dependent schema implementation and return an evidence-based optimization decision. Do not automatically adopt S2/S3/S4/S5. Preserve provenance enforcement, dictionary identity stability, M22 historical-epoch security throughout any optimization. (C5 fixed/marginal verdicts remain **estimated** until Gate 3a measures them.)
- **Decision 3 — C3 matching performance:** Accept continued development of a separate 200-skill quota class: ≤1 200-skill execution globally; ≤2 total concurrent matching executions remains binding; A-pruned or B2g permitted subject to their correctness/recall criteria; 2-second SQL statement timeout retained; accepted median/p95 latency targets retained; recall + sequence-overlap thresholds not reduced. Implementation + verification authorization, **not production acceptance**. 200-skill class unavailable for public activation until performance gates pass or Uzair separately approves revised product limits based on V6 evidence. (200-skill performance remains **not resolved** on this cell; hosted V6 **not measured**.)
- **Decision 4 — Freshness horizon:** Accept provisional tiered-H planning basis + 0.7 safety margin. Finalize numerical horizons against DEP-C-32's measured persistence reserve + effective skill service capacity. Record stability re-check, assumed arrival rates, measured failure mechanics, cohort-expiry spikes, per-board limits. Do not claim unconditional convergence for large detail-required boards. Disabling expiry must not bypass stale-evidence, provenance, or dictionary-version correctness. Website refresh, database visibility, upstream polling, skill freshness remain distinct latency metrics.
- **Decision 5 — Urgent preservation:** Direction approved to preserve all six C1–C6 assignments on dedicated isolated branches, priority C1 → C6. Each push only against its separately verified hash-bound approval package; where exact snapshot SHA / full manifest SHA-256 / destination-parent record not yet supplied, supply it immediately for that push's approval. Independent preparations concurrent; actual writes + shared records coordinated. C1 specifics: preserve exact original dictionary gzip + original ESCO upstream harvests; verify compressed + decompressed SHA-256; rebuild from preserved upstream inputs; require exact reproduction of original dictionary output + immutable ID registry; do not substitute the drifted rebuild for the original. Every push: remote blob equality, secret + restricted-data checks, checkpoint read-back, main + final-backend-integration verified unchanged. Record C3 benchmark-script style findings, unresolved performance acceptance, C5 estimated storage failures, C4 simulated accuracy as such.
- **Decision 6 — Continuation + integration:** C7 remains dependency-gated. Do not bypass DEP-C-32, central migration allocation, M24 PG16/17 provenance + concurrency proofs, or storage stop-and-report. Update master resume checkpoint with all six preserved branch SHAs, manifests, remaining dependencies, exact integration instructions (this §12). New session must recover all essential work from GitHub without Muse-specific hidden_files or goal storage. Retain mandatory skills, parallel subagents, README rules, M1–M26, permanent problem IDs, approval boundaries. No hosted mutation, extraction activation, dictionary activation, publication, frontend, resume-parsing implementation, production deployment, or unauthorized integration push approved. Preservation takes priority over additional tasks while token budget is critical.

### 12.2 Preservation landings (remote state, 2026-12-08)

| Assignment | Remote branch | Remote SHA | Blobs | Manifest SHA-256 | State |
|---|---|---|---|---|---|
| C1 artifacts | `track-c/depc33-recheck` (artifact commit; also carries DEP-C-33 re-check) | `10e2ff58ecf943f3b3c4c9c0b40bad59fa7a6e14` | 5 files, base64 wrappers, decode-verified | artifact package (`gate3-prep/ARTIFACT_PRESERVATION_PACKAGE.md`); dictionary gz `5045ede0…` → decompresses to `3b9f3598…` | LANDED. Rebuild-from-preserved-inputs byte-exact **FAIL** — build nondeterminism (measured); ID stability held (11,952/11,952, append-only). Canonical v1 = preserved gz; drifted rebuild must not substitute. Build-determinism fix running (uncommitted at this checkpoint). |
| C2 dictionary review prep | `track-c/c2-dict-review` | `0ef2d9b01ad52c11d92c433b0e73bb6433b15908` | 13/13 verified | `2d0329ec3c8d1a2772b9e695b8f7a4044663d7a09ed85a728b71505835ac9a22` | LANDED |
| C3 matching performance | `track-c/c3-matching-perf` | `49cc12f7f5af477ba9d886baf64130ce065d3dfe` | 16/16 verified | `e7ffe6938c602967552bb2cdbd002c60cc9bb8cab580f33fad730084cbd4c64e` | LANDED. Labels preserved: Shape A exactness PASS (measured); M21 rows fix PASS (measured); frozen Shape B fails mixed10/max200 (thresholds untouched; B2g/A-pruned measured replacements); 200-skill **not resolved**; C3 bench/proto evidence scripts carry 21 Ruff style findings (import order/E501) — evidence scripts only, src/tests clean. |
| C4 extraction accuracy/state | `track-c/c4-extraction` | `05fea28c602d538f30d4c959186295ef8d1d10b9` | 31/31 verified | `ac45c54dc23fe28e0ca35c9c1b04d26388abb109247df5636982ace0cce387c6` | LANDED. Accuracy results **simulated** (fresh M26 partition seed 20261209; production V1 not measured). |
| C5 schema prep + storage model | `track-c/c5-schema-prep` | stray branch @ main `58ba693eab9ca00247d7d00be57c3cf749f409ac` (wrong base; **zero files pushed**) | 0/13 | `9f04943f5d50a2c6a80d7dc4f76dc19ad3d8720378e14970a1cd85a2d207653e` (ready, local `e4363a1`) | **BLOCKED.** Recovery: Uzair deletes the stray branch, or approves a `-v2` branch name. Storage verdicts **estimated** (fixed ≈10.91 MiB vs ≤8 MiB ceiling FAIL estimated; marginal 178 B/job @p=1 passes centrally). |
| C6 security/pagination/privacy | `track-c/c6-security` | `e267454b80cd4b82a8b91e36ac66921b6f422863` | **16/16 verified** (zero mismatches) | `3cc1651b577db880f3c1f4f1d401503024401cf87ca3822ae058aeac5f96485a` | LANDED + VERIFIED (completion recorded 2026-12-08; the earlier 8/16 state was an HTTP 429 rate-limit stop mid-verification). Remote heads re-verified; fresh-checkout check 125 passed / 3 skipped; sync record advanced; local verification record `01ac0dc` in worktree `track-c-c6`. C6 counts as preserved. |
| C2 pilot pack | (branch per package) | not yet pushed | — | `4b42bc27…` (prefix as recorded; full hash in package) | Package ready, **push approval pending**. |

- Main `58ba693e…` + `final-backend-integration` `e17b5633…` verified unchanged through all landings above.
- This checkpoint §12 commit is local-only on `track-c/depc33-recheck` (from `628724f`); preservation of this update rides the next hash-bound package for that branch.

### 12.3 Assignment progress since §11

- **C2 pilot pack COMPLETE (local):** frozen 50-critical-alias pilot set + 600-alias stratified sample design over population N=32,109 (method + thresholds frozen before sampling per Decision 1); reviewer assignment / blind batches / disposition schema / adjudication workflow prepared. **Two independent human reviewers + adjudicator NOT yet confirmed** — pilot cannot start until confirmed; human throughput **not measured** (pilot replaces estimates). Dictionary stays DO NOT ACTIVATE.
- **C3 quota-class implementation RUNNING:** 200-skill quota class per Decision 3 (≤1 global 200-skill execution, ≤2 total, A-pruned/B2g, 2 s timeout, targets retained). Not production acceptance; public activation gated on performance gates / V6-based decision.
- **DEP-C-33 DELIVERED + stability re-check COMPLETE** (`91e7e0c`, `gate3-prep/depc33/STABILITY_RECHECK.md` `c8bcf28b…`): unified condition λ_new + f_fresh·N < S_skill(1−p_t); N_max = **70** at planning f=0.20 (47 at 0.30 cohort spike, 280 change-only); N=500 unsustainable at assumed c=5% (needs real c ≤2.8%/cycle; c **unmeasured** — binding unknown; B mechanics measured, change rates assumed). Tiered-H accepted as provisional planning basis (Decision 4): W=6 (N≤70) / 13 (≤110) / 20 (≤140) / per-board formula (≤250) / expiry disabled >250 with honest unbounded-lag label; 0.7 margin for pass/fail claims; numeric H finalizes at DEP-C-32. D-2 ceilings unchanged (freshness enters M18 via churn line only); freeze §8 f≤0.10 assumption superseded for convergence claims (disclosed, material for M25; no renewed D-2 approval needed). No unconditional convergence claim for large detail-required boards.
- **C1 determinism:** rebuild from preserved upstream inputs fails byte-exact due to build nondeterminism (measured); ID stability held; canonical v1 is the preserved gz. Determinism fix running; until it lands + re-verifies, reproduction requires the preserved artifact, not a rebuild.

### 12.4 Remaining dependencies (C7 / Gate 3 entry)

1. **DEP-C-32 OPEN** — B Gate 3 Step 2 derived reserve + operating points (dedup profiling → Step 2 decision). Gates numeric H finalization + Gate 3 entry.
2. **Migration chain** — E 0025 landing → B limiter migration → central migration reservation for C (renumber onto actual head; explicit-revision lineage only).
3. **M24** — PG16+PG17 provenance/concurrency proofs (specs execution-ready in C5 prep; execution at Gate 3).
4. **Gate 3a S1 measurement** — build + measure schema on disposable PG16/17; stop-and-report if fixed >8 MiB (Decision 2); no automatic S2–S5.
5. **Human reviewers** — two independent reviewers + adjudicator confirmation gates C2 pilot start (Decision 1).
6. **C5 preservation recovery** — stray-branch deletion or `-v2` name approval (Uzair), then hash-bound push of manifest `9f04943f…`.
7. **C6 verification completion — RESOLVED 2026-12-08** (16/16 blobs verified, zero mismatches; fresh-checkout 125 passed / 3 skipped; see §12.2). No longer a dependency.
8. **C2 pilot-pack push approval** — manifest `4b42bc27…`.
9. Unchanged boundaries: M23 0 permitted classes (F re-acknowledgement per class gates retained-evidence reliance); hosted V6 + production V1 **not measured** (launch gates); dictionary DO NOT ACTIVATE.

### 12.5 Exact integration instructions (Gate 6a-gated; nothing here authorizes integration)

Integration requires its own explicit **Gate 6a approval** (local HEAD + manifest named by Uzair) before any merge into `final-backend-integration`; main is never modified by Track C. When Gate 6a is approved, integrate in this order, re-verifying remote HEAD + blob equality per branch before merging:

1. Base: `final-backend-integration` @ `e17b5633cc5d720f7e91a4737274c40c62271520` (re-verify at integration time; reconcile sibling landings first).
2. `track-c/resume-matching-05` @ `a274dce4d2cc0f2280c9d5253c9b254f7ed195ee` (milestones 1–2; manifest `05b01f6c2710865977b3d247caa632e66d6cf7ec88a03688fe76722ee98a9ad0`).
3. `track-c/depc33-recheck` @ `10e2ff58ecf943f3b3c4c9c0b40bad59fa7a6e14` + later checkpoint/determinism commits on that branch (take branch HEAD at integration time; this §12 commit included).
4. `track-c/c2-dict-review` @ `0ef2d9b01ad52c11d92c433b0e73bb6433b15908` (manifest `2d0329ec3c8d1a2772b9e695b8f7a4044663d7a09ed85a728b71505835ac9a22`); C2 pilot pack after its push lands (manifest `4b42bc27…`).
5. `track-c/c3-matching-perf` @ `49cc12f7f5af477ba9d886baf64130ce065d3dfe` (manifest `e7ffe6938c602967552bb2cdbd002c60cc9bb8cab580f33fad730084cbd4c64e`); quota-class follow-ups after their own preservation.
6. `track-c/c4-extraction` @ `05fea28c602d538f30d4c959186295ef8d1d10b9` (manifest `ac45c54dc23fe28e0ca35c9c1b04d26388abb109247df5636982ace0cce387c6`).
7. `track-c/c5-schema-prep` (or approved `-v2` successor) after recovery push (manifest `9f04943f5d50a2c6a80d7dc4f76dc19ad3d8720378e14970a1cd85a2d207653e`).
8. `track-c/c6-security` @ `e267454b80cd4b82a8b91e36ac66921b6f422863` (manifest `3cc1651b577db880f3c1f4f1d401503024401cf87ca3822ae058aeac5f96485a`) — 16/16 blob verification complete 2026-12-08 (§12.2); no further C6 verification gate.
9. Migration landing order preserved: E 0025 → B limiter → C skill schema (renumber onto actual head at central reservation; C5 R-a/R-b split per its spec). Ingestion order -02→-01→-05→-03.
10. Post-integration: S1 dispatch is Uzair's manual step; hosted steps (0022–0024, U-06/V6, activation) each need separate approval. Never force-push; explicit staging only; record syncs in `.muse-github-snapshot-sync.json`.

### 12.6 GitHub-only resume statement

Recoverable from GitHub now (no Muse hidden_files/goal storage needed): milestones 1–2 (freeze, D-2 package, review doc M1–M26, register copy, W1–W5 + Gate 0 evidence, T1–T3 code + tests); C1 canonical dictionary v1 artifact + original ESCO harvests (base64 wrappers, decode-verified — canonical v1 is the preserved gz because rebuild is nondeterministic); C2 review prep (467-alias set, protocol, resourcing); C3 B2g/A-pruned code + measured evidence (incl. recorded failures); C4 v2 extraction + state hardening (**simulated** accuracy labels intact); C6 security/pagination/privacy (16/16 blobs verified @ `e267454b…`, fresh-checkout 125 passed / 3 skipped); DEP-C-33 stability re-check + tiered-H basis. Pending (not yet GitHub-recoverable): C5 schema prep (blocked, §12.2 — local `e4363a1`, manifest ready); C2 pilot pack (package ready, approval pending); this §12 checkpoint update + determinism fix (local commits on `track-c/depc33-recheck`, preserved at next hash-bound push). Resume read order: this checkpoint (§12 first for current state) → §10 read order → branch evidence dirs per assignment.

## 13. Preservation completion + GitHub-only recovery (2026-12-09 directives; recorded 2026-12-09)

### 13.1 Verified remote branch map (all blob-verified; main + integration untouched throughout)

| Branch | Remote SHA | Contents (verified) | Manifest SHA-256 |
|---|---|---|---|
| `track-c/resume-matching-05` | `10e2ff58ecf943f3b3c4c9c0b40bad59fa7a6e14` | Milestone 1 @ `6675d29c5d18d020540052dab0637aaa90a2d669` (30/30 blobs); milestone 2 snapshot-final @ `26a55a9cd9ee99474cd646d67648ff15cbb624d1` (164/164), milestone-2 HEAD @ `a274dce4d2cc0f2280c9d5253c9b254f7ed195ee`; C1 artifacts @ `10e2ff58…` (5 files under `data/skill_dictionary/preserved/`, base64 wrappers, decode-verified: gz `5045ede0…` → `3b9f3598…`; ESCO `6f9d18df…` / `cae8ccb6…`) | M1 `9481c5605827c6f7a1f772d26f10e489f88262698f5fb99a32eff0929ab2f1c5`; M2 `05b01f6c2710865977b3d247caa632e66d6cf7ec88a03688fe76722ee98a9ad0` |
| `track-c/depc33-recheck` | `46cdf4e6ee980c41c3d7adc2a695b0d17f2e4cdc` | DEP-C-33 stability re-check + C1 determinism fix + checkpoint §12 (13/13 blobs) | `fbf32cf131711ea479851acf32e95721d2d347fd4e6ad218152a7e39bd9bd1de` (superseded `0b74b9cd…` was never authorized for execution) |
| `track-c/c2-dict-review` | `79cfc0d453b66e17d4df0b349d8bf8a0b232ab1b` | C2 review prep @ `0ef2d9b01ad52c11d92c433b0e73bb6433b15908` (13/13) + C2 pilot pack @ `79cfc0d4…` (15/15) | C2 `2d0329ec3c8d1a2772b9e695b8f7a4044663d7a09ed85a728b71505835ac9a22`; pilot `4b42bc27b387dd36dafa71d1968fb27b913fb8fcb05a742a27a81079ea762974` |
| `track-c/c3-matching-perf` | `c74d9178e99002734e38c9d615f395fc20dacf0a` | C3 matching performance @ `49cc12f7f5af477ba9d886baf64130ce065d3dfe` (16/16) + 200-skill quota class @ `c74d9178…` (9/9) | C3 `e7ffe6938c602967552bb2cdbd002c60cc9bb8cab580f33fad730084cbd4c64e`; quota `02baf38c480a9474d6cb201b5816e2f8ee72fffaab7d32787768299aaac212af` |
| `track-c/c4-extraction` | `05fea28c602d538f30d4c959186295ef8d1d10b9` | C4 extraction v2 + state hardening (31/31) | `ac45c54dc23fe28e0ca35c9c1b04d26388abb109247df5636982ace0cce387c6` |
| `track-c/c5-schema-prep-v2` | `04b38876331e85649ffaa340c2d34bafa60db8ca` | C5 schema prep + storage model (13/13); parent `10e2ff58…` read back before push; base-tree delta `a274dce4…` → `10e2ff58…` verified disjoint from the C5 set (delta = exactly the 5 C1 preserved-artifact files; no C5 path overlaps); destination change required no manifest regeneration (manifest names content, not destination) | `9f04943f5d50a2c6a80d7dc4f76dc19ad3d8720378e14970a1cd85a2d207653e` |
| `track-c/c6-security` | `e267454b80cd4b82a8b91e36ac66921b6f422863` | C6 security/pagination/privacy (16/16, zero mismatches) | `3cc1651b577db880f3c1f4f1d401503024401cf87ca3822ae058aeac5f96485a` |
| `track-c/c5-schema-prep` | `58ba693eab9ca00247d7d00be57c3cf749f409ac` | **Abandoned, incorrectly based branch** (created on main by the first C5 attempt; contains no C5 content). Left untouched per Uzair 2026-12-09: no deletion, no force-push authorized. Do not use as a base. | — |

- `main` @ `58ba693eab9ca00247d7d00be57c3cf749f409ac` and `final-backend-integration` @ `e17b5633cc5d720f7e91a4737274c40c62271520` re-verified unchanged through every landing above.
- Snapshot pushes preserve file bytes, not local ancestry; local chains correspond to remote snapshots by blob equality (see §13.4).

### 13.2 Uzair directives 2026-12-09 (verbatim-summary)

- **§1 C5 branch recovery:** replacement destination `track-c/c5-schema-prep-v2` approved; created from the verified milestone-2 baseline (`10e2ff58…`, whose ancestry includes original package parent `a274dce4…`); exact parent SHA + base tree verified before pushing; incorrectly created `track-c/c5-schema-prep` left untouched and recorded abandoned (§13.1); no branch deletion or force-push authorized; original 13-file scope retained; destination change required no manifest regeneration (verified + recorded in `C5_PUSH_RECORD.md`, local `d03434c`).
- **§2 Three preservation packages approved + landed:** C2 pilot pack → `track-c/c2-dict-review` (15 files, manifest `4b42bc27…`, landed `79cfc0d4…`, 15/15); determinism + DEP-C-33 recheck → `track-c/depc33-recheck` (13 files, manifest `fbf32cf1…` only — superseded `0b74b9cd…` not authorized, landed `46cdf4e6…`, 13/13); C3 quota class → `track-c/c3-matching-perf` (9 files, manifest `02baf38c…`, landed `c74d9178…`, 9/9). Each push: every remote blob verified, checkpoint read-back done, final remote SHA recorded (§13.1), integration/main confirmed unchanged.
- **§3 Dictionary identity + determinism:** canonical v1 remains the original preserved artifact, output SHA-256 `3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e`. Reproducible candidate `f491ecea44555f888b26e02eab13fbefe233f3df9283da81b30d558d2c40ba03` remains **unapproved** for adoption or activation. Determinism fix, build tests, reproducibility commands + evidence preserved (on `track-c/depc33-recheck`). Do not replace v1, remap existing IDs, or silently migrate the review population to v2. Any future v2 adoption requires a separate reviewed dictionary decision (inclusion-set churn 1,902 v1-only / 2,019 v2-only skills needs curation review; C2's v1-based 467-alias set does not transfer to v2 without re-derivation).
- **§4 C2 human review:** pilot pack preserved + ready (landed `79cfc0d4…`). Human review must not begin until two independent reviewers + an adjudicator are explicitly confirmed. Reconcile the distinction between the entire routine alias population and pending routine aliases; freeze the intended sampling population before drawing any sample; verify the statistical confidence-bound method is appropriate for the actual stratified sampling design. (Reconciliation **running** at this checkpoint: uncommitted local edits in worktree `track-c-c2` — `pilot/review_stats.py`, `pilot/B1_RESIDUAL_RISK_DECISION_TEMPLATE.md` — not yet committed or preserved; the frozen 600 design's N=32,109 pending-routine population and exact Clopper–Pearson gate stand until that reconciliation freezes a successor.) AI review must not be represented as human review. Backend implementation is not blocked on reviewer availability.
- **§5 Quota-class acceptance:** quota class preserved (landed `c74d9178…`). Retained: ≤2 total concurrent matching executions; ≤1 quota-class execution; 2-second SQL statement timeout; existing recall + capped-sequence-overlap requirements; median ≤500 ms and p95 ≤1,000 ms targets **not withdrawn** (quota numerics remain `not_frozen` in code until a separate decision freezes them; a `not_frozen` verdict is never a pass). V6 may provide evidence for a separate numerical product decision. Quota-class production activation remains blocked until acceptance criteria pass or an explicit revised policy is approved. (200-skill hosted performance **not measured**; production acceptance not claimed.)
- **§6 Continuation:** C7 remains gated on DEP-C-32 + existing prerequisites. Once Track B publishes its verified persistence reserve + timeout basis: finalize numeric freshness horizons; re-run convergence + sustainability checks; coordinate the migration reservation after Track E + Track B; begin the authorized S1 disposable storage measurement at Gate 3a; stop and report if measured fixed overhead exceeds 8 MiB; retain M24 PG16/17 provenance + concurrency proofs before persistent ingestion integration. Master checkpoint updated with every verified remote branch SHA + complete GitHub-only recovery instructions (this §13). Mandatory skills @ponytail/@karpathy-guidelines/@supabase/@supabase_postgres_best_practices where applicable; parallel independent work + README rules retained. No dictionary activation, hosted mutation, frontend implementation, production deployment, integration merge, or unauthorized push approved. Preservation completed before additional implementation.

### 13.3 GitHub-only recovery instructions (fresh session; no Muse hidden_files/goal storage required)

1. **Clone + fetch:** clone `khanuzair-f15/ATS`; fetch the seven live Track C branches in §13.1 (ignore abandoned `track-c/c5-schema-prep`). Verify each remote head equals the §13.1 SHA before trusting it; verify `main` = `58ba693e…` and `final-backend-integration` = `e17b5633…`.
2. **Read order:** this checkpoint §13 → §12 → §10, then `plans/track-c-resume-matching/GATE1_ARCHITECTURE_FREEZE.md` (status + §8 D-2/§9 V1/§14), `D2_REVISED_DECISION_PACKAGE_2026-12-08.md`, `docs/jobindex-cross-track-dependency-register-2026-12-08.md` (DEP-C rows + migration table), `docs/jobindex-resume-matching-implementation-review-2026-12-08.md` (M1–M26 + RM dispositions), `IMPLEMENTATION_CHECKPOINT.md` §38–§39 (repo root), `evidence/` (Gate 0 record, W1–W5). Per-assignment evidence lives on each branch under `plans/track-c-resume-matching/` (`c2-dict-review/`, `c3-matching-perf/`, `c5-schema-prep/`, `c6-security/`, `gate3-prep/`).
3. **Dictionary v1 recovery (canonical; do not rebuild as a substitute):** on `track-c/resume-matching-05` @ `10e2ff58…`, decode `data/skill_dictionary/preserved/dictionary_v1.json.gz.b64` (base64-decode → `dictionary_v1.json.gz`, SHA-256 must equal `5045ede0d6da396c7c7f8032e0c6edea62b9e19bc267f39681ed88b7cdec509f`; gunzip → `dictionary_v1.json`, SHA-256 must equal `3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e`). Decode the ESCO wrappers the same way (`esco_skills_v1.2.1.jsonl.gz` = `6f9d18df77bc0c94ec6dbebf9acddb5e8e17c809d94c31df25576bc692a79418`; `esco_concepts_v1.2.1.jsonl.gz` = `cae8ccb6dadde15daab105cf0a6998d76e980d16366f02ee272a71b315141ed7`); `data/skill_dictionary/preserved/SHA256SUMS.txt` is the in-repo checklist. ID registry: `data/skill_dictionary/build/id_registry.json`, SHA-256 `dabc05461676b589e5b17bcb6d7aa774d0c972a4392c6eca6b1098536e6f8d8e` (11,952 IDs, append-only; never remap). O*NET 31.0 zip omitted by recorded decision; re-download must hash to `6883548adf5fde64cf6f801b35d15519c9225f2732c3cab0e281c652d16b23a9` before use.
4. **Build determinism (v2 candidate only):** `scripts/skills/build_dictionary.py` (on `track-c/depc33-recheck`) is hash-seed-independent (SHA-256 pseudo-hash subset order; concept-key tiebreaker; `PYTHONHASHSEED=0` documented as belt-and-braces only, not required). From the preserved inputs it reproducibly builds the v2 candidate `f491ecea…` (6,426 skills, 33,437 aliases; registry 0 remapped / 0 lost / +165 appended). Gates a–e (two consecutive builds byte-identical; identical across hash seeds; registry stability; Q1–Q6 pass; regression test) are recorded in `gate3-prep/c1-determinism/DETERMINISM_FIX.md`; regression test `tests/skills/dictionary/test_build_determinism.py`. v1 bytes are **not** code-reproducible (original hash seed unrecorded; no seed hunting) — canonical v1 is the preserved artifact in step 3. Dictionary remains **DO NOT ACTIVATE**.
5. **Test commands (disposable/local only; never live Supabase):** offline suites need `PYTHONPATH=src` and proxy variables unset (see §10). Core: `PYTHONPATH=src pytest tests/skills -m "not db"`. Per-branch verified suites: dictionary 25 passed (incl. determinism 3); C3 shapes 19 passed, quota 14 offline + 2/2 PG16 + 2/2 PG17; C4 `tests/skills -m "not db"` 205 passed / 3 deselected; C5 `tests/skills/schema_prep` 44 passed / 1 skipped; C6 `tests/skills/matching` 125 passed / 3 skipped. DB tests require a disposable `JOBINDEX_DATABASE_URL` (loopback PG16/PG17 harness only; hosted behaviour **not measured**). Ruff + Mypy strict scope is `src/` (clean); disclosed evidence-script style findings (C3 bench/proto 21, `stability_model.py` 4) are not gate failures. Evidence labels travel with the code: C4 accuracy **simulated**, C5 storage verdicts **estimated**, 200-skill performance **not resolved** hosted, production V1 + hosted V6 **not measured**.
6. **Integration (Gate 6a-gated; nothing here authorizes it):** integration requires Uzair's explicit Gate 6a approval naming local HEAD + manifest before any merge into `final-backend-integration`; Track C never modifies `main`. When approved, integrate in §12.5 order with final heads substituted: base `final-backend-integration` @ `e17b5633…` (re-verify + reconcile sibling landings first) → `track-c/resume-matching-05` @ `10e2ff58…` → `track-c/depc33-recheck` @ `46cdf4e6…` (plus this §13 package once approved + landed) → `track-c/c2-dict-review` @ `79cfc0d4…` → `track-c/c3-matching-perf` @ `c74d9178…` → `track-c/c4-extraction` @ `05fea28c…` → `track-c/c5-schema-prep-v2` @ `04b38876…` → `track-c/c6-security` @ `e267454b…`. Re-verify remote HEAD + per-file blob equality before each merge; explicit staging only; never force-push; record syncs in `.muse-github-snapshot-sync.json`. Migration landing order: E 0025 → B limiter → C skill schema (renumber onto actual head at central reservation; explicit-revision lineage only; C5 R-a/R-b split). Ingestion order -02→-01→-05→-03. S1 CI dispatch is Uzair's manual step; hosted steps (0022–0024, U-06/V6, activation) each need separate approval.
7. **Remaining dependencies (C7 / Gate 3 entry, unchanged in substance from §12.4):** DEP-C-32 OPEN (B verified persistence reserve + timeout basis; gates numeric-H finalization, convergence/sustainability re-run, Gate 3 entry); migration chain E 0025 → B limiter → central C reservation; M24 PG16+PG17 provenance/concurrency proofs before persistent ingestion integration; Gate 3a S1 storage measurement with stop-and-report above 8 MiB fixed (D-2 Option A ceilings retained: 7,900 / 8,400 / 7,300 / 11,200; ≤200 B/job; ≤8 MiB fixed; 400 MiB); C2 reviewer confirmation + population/UCB reconciliation freeze before any sample draw; M23 0 permitted classes (F per-class re-acknowledgement gates retained-evidence reliance); dictionary DO NOT ACTIVATE; v2 adoption separate decision; production V1 + hosted V6 launch gates not measured. C7 remains dependency-gated; do not bypass any prerequisite.
8. **Boundaries (binding):** no push without per-milestone hash-bound approval; no hosted mutation/migration, extraction or dictionary activation, publication, frontend, resume-parsing implementation, production deployment, or integration merge without its own approval; no real description retention without M23 permission (synthetic only); mandatory skills @ponytail/@karpathy-guidelines/@supabase/@supabase_postgres_best_practices; README in every new folder; permanent problem IDs (RM-01…RM-19, DEP-C rows) preserved; never describe Shape B/200-skill/simulated results as passed.

### 13.4 Preservation-complete statement + local-only records

- **Preservation complete:** all six assignments C1–C6, the C2 pilot pack, the DEP-C-33 recheck + determinism fix, and the C3 quota class are preserved on GitHub and blob-verified (§13.1: C1 5 files decode-verified; C2 13/13 + pilot 15/15; C3 16/16 + quota 9/9; C4 31/31; C5-v2 13/13; C6 16/16; recheck 13/13; milestones 1–2 30/30 + 164/164). A fresh session can recover all essential Track C work from GitHub alone via §13.3; no Muse hidden_files or goal storage is required.
- **Local-only records (bytes preserved remotely; these commits/records exist only in local worktrees and correspond by blob equality):** `track-c/depc33-recheck`: `a7522e6` (`DEPC33_PUSH_RECORD.md`) + this §13 (rides the §13 preservation package, approval pending). `track-c/c2-dict-review`: `28bcc57` (C2 landed record), `d602056` (pilot landed record), plus uncommitted §4 reconciliation edits (`pilot/review_stats.py`, `pilot/B1_RESIDUAL_RISK_DECISION_TEMPLATE.md`) — in progress, not preserved. `track-c/c3-matching-perf`: `f21cb16` (C3 sync record), `f45513a` (quota push record). `track-c/c4-extraction`: `880bf75` (sync record). `track-c/c5-schema-prep` (local branch): `305d3a6` (blocked-attempt record), `d03434c` (`C5_PUSH_RECORD.md` v2 landing record; the remote v2 branch carries the approved 13-file set, not this record). `track-c/c6-security`: `801ae57` (8/16 interim record), `01ac0dc` (16/16 verification record + sync advance). None of these local records is required for §13.3 recovery; each branch's remote tree + manifest is authoritative.

## 14. Final preservation verdict (2026-12-09)

- **Verdict:** Track C preservation is **complete**. All six assignments C1–C6, the C2 pilot pack, the DEP-C-33 stability recheck + determinism fix, the C3 quota class, checkpoint §13, and the C2 population/statistical reconciliation are preserved on GitHub and blob-verified (100% manifest coverage; bulk `verify_tree.py` verification per JI-PROMPT-2026-12-09-01 for the final two pushes). No further preservation action is pending for completed work; this §14 is a local doc-only record that rides the next verified milestone per write-optimization (no separate push, no manifest).
- **Exact verified remote SHAs (final heads):**
  - `track-c/resume-matching-05` @ `10e2ff58ecf943f3b3c4c9c0b40bad59fa7a6e14` — milestone 1 `6675d29c…` 30/30, milestone 2 snapshot-final `26a55a9c…` 164/164 (HEAD `a274dce4…`), C1 artifacts 5 files decode-verified (dictionary gz `5045ede0…` → canonical v1 `3b9f3598…`).
  - `track-c/c2-dict-review` @ `8faaab446075ceb6f2cd1417f5dfccfe308856c2` — C2 `0ef2d9b0…` 13/13, pilot pack `79cfc0d4…` 15/15, population/statistical reconciliation `8faaab44…` 7/7 (manifest `c813d0d8…`).
  - `track-c/c3-matching-perf` @ `c74d9178e99002734e38c9d615f395fc20dacf0a` — C3 `49cc12f7…` 16/16, quota class `c74d9178…` 9/9.
  - `track-c/c4-extraction` @ `05fea28c602d538f30d4c959186295ef8d1d10b9` — 31/31.
  - `track-c/c5-schema-prep-v2` @ `04b38876331e85649ffaa340c2d34bafa60db8ca` — 13/13 (parent `10e2ff58…`, base-disjointness verified; abandoned `track-c/c5-schema-prep` @ `58ba693e…` left untouched, no deletion/force-push authorized).
  - `track-c/c6-security` @ `e267454b80cd4b82a8b91e36ac66921b6f422863` — 16/16.
  - `track-c/depc33-recheck` @ `307aba081cb1f8ac6abb4383af87c496d1cd83f4` — recheck `46cdf4e6…` 13/13, checkpoint §13 `307aba08…` 2/2 (manifest `d3036fa3…`).
  - `main` `58ba693e…` and `final-backend-integration` `e17b5633…` verified unchanged throughout every push.
- **GitHub-only recoverability: confirmed.** Per §13.3, a fresh session can recover all completed Track C work from GitHub alone (branch map above, dictionary decode chain with SHA-256 checks, determinism gates, per-branch test commands, Gate 6a-gated integration order). Local-only records remain enumerated in §13.4 (per-branch push/sync-record commits); none is required for recovery — each remote tree + manifest is authoritative.
- **C2 statistical acceptance (recorded):** the corrected design-weighted approach is accepted for review preparation — frozen sampling population = 32,109 pending routine aliases (exact derivation, sampling probabilities, variance-floor formula, reproducible simulation inputs and tested coverage scenarios preserved on `track-c/c2-dict-review`); 95% UCB ≤1%, κ ≥0.60, per-stratum gates and independent human review retained. Simulated coverage is **not** proof of universal statistical validity. No sample draw, human review, bulk alias acceptance, dictionary v2 adoption or activation is authorized.
- **Unresolved items retained (verbatim status; preservation does not resolve them):** dictionary **DO NOT ACTIVATE** (canonical v1 = preserved artifact `3b9f3598…`); C2 human reviewers + adjudicator **unconfirmed** (pilot pack preserved and ready; human review not started; AI review never represented as human review); v2 candidate `f491ecea…` **unapproved** for adoption/activation (separate reviewed dictionary decision required; review population not migrated); C5 storage fixed ≈10.91 MiB vs ≤8 MiB ceiling **FAIL (estimated)** — S1 measure at Gate 3a on disposable PG16+PG17 with stop-and-report, D-2 Option A ceilings unchanged (7,900 / 8,400 / 7,300 / 11,200; ≤200 B/job; ≤8 MiB fixed; 400 MiB); 200-skill performance **not resolved** hosted, quota numerics `not_frozen`, production V1 + hosted V6 **not measured** (median ≤500 ms / p95 ≤1,000 ms targets retained; V6 is evidence for a separate product decision only); C4 accuracy **simulated**; DEP-C-32 **open** (B verified persistence reserve + timeout basis pending — gates numeric freshness-horizon finalization and Gate 3 entry); **C7 remains dependency-gated** (DEP-C-32, E 0025 → B limiter → central C migration reservation, M24 PG16/17 proofs, Gate 3a S1 measurement, M23 0 permitted classes).
- **Continuation:** C1–C6 preservation is marked complete; no completed audits are repeated and no documentation-only preservation cycles are created. Remaining substantive implementation and verification proceed once the named dependencies release, under all existing authorization boundaries (no dictionary activation, hosted mutation, frontend, production deployment, integration merge, or unauthorized push).

## 15. C7 Gate-3 entry execution (2026-12-09)

- **Branch:** `track-c/c7-gate3-entry` from `track-c/depc33-recheck` @ `34e35b48` (§14 rides this milestone's preservation push per write-optimization). Evidence: `plans/track-c-resume-matching/c7-gate3-entry/` (`depc32-final/`, `gate3a-s1/`, `migration-reservation/`).
- **DEP-C-32 disposition (locally supported; integrated + hosted verification retained):** reserve params fixed (pairs coefficient 0.001, 12 s ceiling, 15 s budget); B remotely verified implementation `0ce1f427825dc69e52d5a9e04aa401aaac690d4d` on `track-b/gate2-limiter-2026-12-08` (B18–B27 consolidated preservation landed 2026-12-09, manifest `c5287df5`). Derived **S_skill = 20** (D-5 cap-bound) under contract-v1 follow-up shape (cycle ≥300 s); legacy single-invocation shape 0–6 cannot sustain λ=5 at N_pool ≥1,500 — follow-up architecture load-bearing. Finalized tiered H (claims basis, 0.7 margin): T1 W=6 (N≤38), T2 W=15 (≤71), T3 W=40 (≤110), T4 W=108 (≤140), T5 formula 141–165, T6 boundary-only 166–280, T7 expiry-off >280. Stability: freshness guaranteed T1–T4 (margin) / T1–T6 (boundary); N=500 unsustainable at assumed c=5%. Register delta patch-ready in `depc32-final/REGISTER_DELTA.md` (shared register single-writer via coordinator).
- **Gate 3a S1 measurement — STOP-AND-REPORT (measured, disposable PG16.16+PG17.12):** fixed one-dictionary **16.727 MiB > 8 MiB FAIL** (both engines identical); two-dictionary 26.422 MiB; marginal s(1)=196.12/196.77 B/job PASS thin on mean-6.03 synthetic corpus (W1-density projection ≈251 would FAIL — corpus-conditional); displacement @p=1 FAIL all Option A ceilings (10,418/11,079/10,069/14,528). **No dependent schema implementation.** Optimization decision package in `gate3a-s1/S1_MEASUREMENT_REPORT.md`: C5 combos insufficient measured (S3+S5 = 9.511 FAIL); S11 artefact-residency (≈2.8 MiB, displacement PASS all) recommended for Uzair's decision, not adopted. M24 pre-reservation subset 22/22 PASS both engines; finding F-C7-1 (approval-fold timestamp-tie ordering undefined → `recorded_seq` candidate). M18 eight-field handoff to E in report §8 (interim 10.91/13.06 planning warnings superseded by measured 16.727/26.422 as-built).
- **Migration reservation package:** `migration-reservation/RESERVATION_PACKAGE.md` — heads verified 2026-12-09 (integration `e17b5633…` @0024; E `0025_storage_retention` preserved remote `0d278116…`, not integrated; B chain 0026–0030 provisional, 0026 must relink 0024→0025 at reservation; B18–B25 pending flag **resolved** by B18–B27 landing `0ce1f427…`). C requests R-a/R-b onto actual head after E+B land; no migration authored. Send-ready coordinator note in package §3 (parent sends).
- **Gates now:** Gate 3a authoring blocked on (a) Uzair storage-optimization decision (S11 vs S8-stack vs S4 ceiling amendment), (b) central migration reservation after E 0025 + B chain integration. Dictionary DO NOT ACTIVATE; v2 unapproved; no hosted mutation/publication/deployment. C2 human review still blocked on reviewer confirmation (independent of C7).

## 16. S11 artefact-residency integration + consolidated preservation (2026-12-09)

- **Branch + chain (local, unpushed at §16 authoring):** `track-c/c7-gate3-entry` — `1d8036a` C7 manifest → `811a4d9` A (artefact-residency design + `src/jobindex/skills/artifacts/`) → `2a914fb` A2 (two-epoch retention, Uzair Decision 2) → `1f140fd` A3 (residency matrix + divergence register) → `b80b2bb` C (M24 extension proofs) → `fe7dd6a` A4 (STOP-1/2/3 rulings + F-S11-2/3 closure) → `a8899ed` C2 (M24 A4 follow-up) → `c2177ac` B (measurement vs A schema). Evidence: `plans/track-c-resume-matching/c7-gate3-entry/s11/` (`design/`, `measure/`, `m24/`), `src/jobindex/skills/artifacts/`, `tests/skills/artifacts/`, `tests/skills/s11_m24/`. Labels throughout: disposable PG16.16 + PG17.12 **measured** unless labelled estimate/projection; hosted **not measured**; integrated (Step 6) verification retained.
- **Fixed storage — PASS (measured, both engines identical):** one dictionary at the 2-epoch-retention headline design point = **0.625 MiB ≤ 8 MiB ceiling (12.8× margin)** on PG16.16 and PG17.12. Components: `skill_id_registry` 0.492 MiB (6,309 rows, 80.5 B/row), `skill_weights_epoch` 0.063, `skill_dictionary_version` 0.039, `skill_approval_record` 0.031 (empty; 417.8 B/record populated); schema-only 0.094 MiB. Two-dictionary coexistence 0.633 MiB (+8 KiB — the C5 two-dictionary penalty of +9.695 MiB is gone); 5-epoch sensitivity 0.625 MiB (epoch rows ≈200 B). Full 11,952-ID registry allocation projects to ≈1.07 MiB fixed (labelled linear projection), still PASS. Evidence: `s11/measure/S11_MEASUREMENT_REPORT.md` §1–§2, `results_pg16.json` / `results_pg17.json`.
- **16.727 MiB failure retained permanently:** the §15 Gate 3a S1 verdict — C5 as-built fixed **16.727 MiB > 8 MiB FAIL** (two-dictionary 26.422 MiB; displacement FAIL all at p=1) — stands as the permanent measured record for the C5 residency. S11 supersedes it **for planning only** by moving dictionary bulk (aliases, labels + trigram index, upstream mappings, per-epoch weights) to SHA-pinned build artefacts while authorization-critical state stays in PostgreSQL; the C5 failure is not erased, re-measured away, or upgraded. Interim planning warnings (10.91/13.06 MiB) remain superseded by the measured 16.727/26.422 as-built figures.
- **Marginal storage — corpus-conditional (measured, packed basis, p=0.5 direct):** s(1) = **196.12 (PG16) / 196.28 (PG17) B/job PASS** vs ≤200 at the S1-corpus achieved density 5.911 skills/job (thin: 3.7–3.9 B/job headroom); s(1) = **232.98 B/job on both engines SENSITIVITY FAIL** (+32.98) at W1 achieved density 8.494 skills/job. The 200 B/job crossing sits at ≈6.18 skills/job (labelled linear fit between the two measured densities; slope 14.27 B/job per skill/job). **Priced reduction package delivered, nothing adopted** (`s11/measure/MARGINAL_REDUCTION_PACKAGE.md`): **VA** occurrence delta-varint encoding measured −44.7 → **188.25 B/job at W1 (PASS)**; **VD** hash truncation 16 B → 8 B measured incremental −25.7 → 162.53 (collision bound ~2^64 → ~2^32 rows — owner decision); **VB** drop occurrence arrays after materialization measured incremental −13.9 → 148.60 (highest semantic cost: per-occurrence recompute/audit evidence and M23 purge granularity lost); VC side-table measured 487.42 B/job **rejected**; VE stale-index removal prices transients only (0.16 B/job at p=1); VF coverage cap ≈80% listed for completeness. VA alone is the package recommendation **for Uzair's decision, not adopted**.
- **Displacement — PASS all (M18 corpus-shrink, headline fixed 0.625 MiB):** every measured scenario passes all four D-2 Option A ceilings (D1 7,900 / marg@400 8,400 / marg@340 7,300 / REINDEX@340 11,200), including W1 density at p=1: **7,062 / 7,472 / 6,286 / 10,223** (tightest headroom D1, 838 jobs). Displacement is insensitive to the marginal sensitivity FAIL because the fixed collapse dominates the corpus-shrink arithmetic; at W1 density the binding constraint is the 200 B/job marginal ceiling itself. Gate 5 measured sustainable-capacity difference remains final authority (D-2).
- **Two-epoch retention compatibility verdicts (A2, Decision 2 — exactly 2 epochs per dictionary: current + retained predecessor):** cursor validity **COMPATIBLE** (dropped epoch ⇒ `MATCH_CURSOR_EPOCH_RETIRED` restart, never a silent re-score; in-flight pinned operations complete on their snapshot); historical-epoch guarantees **NARROWED BY DECISION, COMPATIBLE** (servability window 5 → 2 epochs; no consumer requires more; M22 semantics are window-parameterized); rollback + epoch-drop **COMPATIBLE** (within-window flip-back unchanged; beyond-window rollback fails closed at both layers, recovery = publish a fresh epoch); reproducibility/audit (retained epochs recompute exactly against PG pins; **dropped epochs: reproducibility from PG alone ends at the drop** — `df_vector_hash`, weights SHA, N, fingerprints and lifecycle stamps survive permanently as audit evidence); security **COMPATIBLE** (no resurrection: `dropped_at` set-once, dropped epoch cannot become `current`, loader refuses dropped epochs regardless of bundle bytes). Retention trigger verified live: after 20 publish cycles, 26 epoch rows exist, 24 dropped, exactly 2 servable. Design record: `s11/design/S11_DESIGN.md` §11.
- **M24 proofs — 15/15 PASS both engines:** S11 extension proofs 1, 1b, STOP-2, STOP-1/3, 2–6 and retention (a)–(f) = **15/15 PASS on PG16.16 and PG17.12** (fresh `initdb` per run), plus baseline M24 subset regression 22/22 and offline loader proofs 8/8 on both engines. **F-S11-2 closed** (A4 carries PG-pinned counts/gates in pointer reads and compares them against recomputation at load/gate/flip verification — a dishonest staging write produces a version no honest instance will serve; C2 proof 1b re-verified) and **F-S11-3 closed** (A4 spec adds `recorded_seq` identity + fold index + append-only guard to `publication_approval_record`; both two-key folds order by `recorded_seq`; C2 proof 6 re-verified; production 0022 table unchanged — adding/backfilling `recorded_seq` there is reserved-migration scope, no migration authored here). F-S11-1 closed by A; F-S11-4 closed by A2. Not-run items (41-ID matrix items needing the authored migration / recompute worker / B fencing / F integration; hosted behaviour; concurrent multi-instance flip races) are recorded with reasons in `s11/m24/M24_S11_REPORT.md` — not run, not upgraded.
- **STOP-1/2/3 resolved (A4 coordinator rulings, C2 re-verified):** **STOP-1** fresh-read servability — suspect/unsafe markings stop serving from their commit, the next read reflects them with no TTL window; pointer TTL covers dictionary-version propagation for staging only, never servability. **STOP-2** publish blocked with unresolved suspects — with two unresolved suspects publish is refused pre-flip by `PublishBlocked` and, bypassing Python, by the PG publish-guard trigger; resolving one suspect publishes the same staged epoch. **STOP-3** dict-retention in cursor state — retiring a dictionary retires its epochs in `skill_epoch_cursor_state` (Python classifier parity incl. check order: suspect/unsafe outrank dict-retired); cursors fail `MATCH_CURSOR_EPOCH_RETIRED`.
- **App-side (local/disposable, A's real loader; hosted not measured):** bundle (dictionary + ID registry + manifest + weights epochs 1–2) 24,435,756 B raw / 1,618,975 B gz9 (1.544 MiB); cold load+verify dictionary 2,098–2,874 ms, weights epoch 22–74 ms, spawn→first lookup 3,214–4,206 ms (contention-labelled, no timing verdicts); picker `search_labels` p95 96–284 ms measured (linear scan over the sorted index — bisect prefix range identified as an open optimization decision for A/E, not adopted here). Track E handoff draft (M18 eight-field, patch-ready for E G5): `s11/measure/E_HANDOFF_DRAFT.md` — E budgets 0.63 MiB normal / 0.64 MiB coexistence / 1.1 MiB at full ID allocation, consumes s(1) at realized density, holds REINDEX workspace ≈ index size inside the 400 MiB envelope.
- **Gates now:** **Gate 3a authoring is unblocked on storage** — the §15 blocker (a) (Uzair storage-optimization decision) is discharged by the S11 adoption + measured fixed PASS + displacement PASS all; dependent schema authoring may proceed on the S11 residency within its authorization. **Migration reservation still central:** blocker (b) stands — C requests R-a/R-b onto the actual head after E `0025` + B chain integration (B 0026 must relink 0024→0025 at reservation); **no migration authored in S11** (spec schema `s11/design/s11_schema.sql` only; F-S11-3 production `recorded_seq` rides the reserved migration). Dictionary **DO NOT ACTIVATE**; v2 candidate `f491ecea…` **unapproved** (test fixture only); no hosted mutation/publication/deployment; C2 human review still blocked on reviewer confirmation (independent of C7/S11).
- **Marginal-density risk (named, binding):** the marginal PASS is density-conditional. **Gate 5 realized-density measurement on the admitted corpus is the final authority** (D-2) for s(1) against the 200 B/job ceiling. **VA adoption is a separate Uzair decision, triggered if realized density > 6.18 skills/job** (the measured crossing); if realized density exceeds ≈6.18 and no reduction option is adopted, the marginal ceiling fails regardless of the displacement PASS. This package prices VA/VD/VB; it does not close the sensitivity, and no reduction option is adopted by §16.
- **Preservation (this milestone):** one consolidated preservation push carries the C7 milestone (17 push files incl. `C7_PRESERVATION_MANIFEST.json`, SHA-256 `475241e73c551f6e86cbdac4b9ecd7ab0ac7df95c927353d5691b04c5e3b533f`) + the S11 milestone (design/src/tests/measure/m24) + checkpoint §14+§15+§16 (this file; the consolidated manifest supersedes the C7 manifest's checkpoint and C7 README entries — both updated in §16 — whose §15-snapshot SHAs remain the C7 milestone record; all other 14 C7 payload entries are byte-identical) + the S11 register delta (`s11/REGISTER_DELTA.md`, patch-ready; shared register single-writer via coordinator). Destination: **new branch `track-c/c7-gate3-entry`** from remote `track-c/depc33-recheck` @ `307aba081cb1f8ac6abb4383af87c496d1cd83f4`. Consolidated manifest: `plans/track-c-resume-matching/c7-gate3-entry/C7_S11_CONSOLIDATED_PRESERVATION_MANIFEST.json` (path + git blob SHA-1 + SHA-256 + bytes per payload file; manifest SHA-256 recorded in the manifest commit message and the coordinator preservation report — a manifest cannot carry its own hash). Local commits only at §16 authoring; push requires the fresh-consent approval card for the consolidated manifest, then 100% blob verification via `verify_tree.py` before any preserved claim.

## 17. VA occurrence delta-varint encoding — implementation + final measurement (2026-12-09)

- **Authorization:** Uzair 2026-12-09 19:20 IST (S11 + two-epoch architecture; disposable only). VA replaces `job_occurrence.skill_ids integer[]` with delta-varint `bytea` (sorted IDs, LEB128 deltas); job `int[]` + GIN and the matching path are untouched. VD/VB not adopted; no coverage cap; no ceiling amendment. The §16 marginal-density risk is discharged at both measured densities (Gate 5 realized-density measurement remains final authority, D-2). Evidence: `c7-gate3-entry/va/` (`schema/`, `measure/`), codec `src/jobindex/skills/occurrence_codec.py`, tests `tests/skills/test_occurrence_codec.py` + `test_va_ranking_parity.py`. Labels: disposable PG16.16 + PG17.12 **measured** unless labelled; hosted **not measured**; integrated (Step 6) verification retained.
- **Per-ceiling verdicts (measured, both engines agree):** fixed one-dictionary 2-epoch **0.625 MiB ≤ 8 PASS** (VA−OLD delta 0 B); two-dictionary coexistence 0.6328 MiB; marginal s(1) **159.42/159.25 B/job PASS @5.911** and **188.25/188.42 B/job PASS @W1 8.494** (pre-VA 196.28 PASS-thin / 232.98 FAIL reproduced exactly by the A/B OLD schema); displacement **PASS all** four regimes × p∈{0,0.5,1} × both densities × normal/coexistence (headline W1 p=1: 5,806/6,148/5,177/8,430 vs ceilings 7,900/8,400/7,300/11,200). 200 B/job crossing moves ≈6.18 → ≈9.3 skills/job (labelled linear fit).
- **Correctness preserved:** lossless round-trip over all 54,972/55,102 occurrence rows (Python + SQL); union recompute from decoded evidence 0 mismatches / 50,000 jobs pre- and post-churn; differential ranking parity (identical Shape A scores/orderings offline; identical top-50 SQL results VA vs OLD every run); bytea-aware registry trigger rejects invalid IDs and 9/9 malformed-encoding probes; NULL-vs-empty + M23 purge shapes preserved (`permission_blocked` requires enc NULL); epoch servability VA = OLD via real publish flip (M22 cursor behaviour unchanged); v1 activation guard still blocks. Tests: codec 12 + parity 1 passed; matching regression 100 passed/3 deselected; ruff + mypy strict clean.
- **Runtime costs (contention-labelled, no timing verdict):** matching medians at parity (job path untouched, GIN byte-identical); VA cost is on the background recompute path — SQL decode 38–53k rows/s, Python codec 140–175k rows/s, union recompute 2.3–3.6× slower (2,650 vs 744 ms @W1 PG16 / 50k jobs). Churn: occ heap growth lower under VA (−221/−246 KB per wave); WAL delta density-dependent (+2.2 MB @5.911, −0.24 MB @W1; mechanism not isolated — flagged for Gate 5, not a ceiling risk at measured scale). S11 artefact/runtime figures re-confirmed unchanged (bundle 1.544 MiB gz; VA adds no artefact bytes).
- **Final E handoff:** `va/measure/E_HANDOFF_FINAL.md` (M18 eight-field, patch-ready) supersedes the S11 draft §2–§4 figures. E budgets unchanged for fixed (0.63/0.64/1.1 MiB); marginal now passes at W1 density without a coverage cap.
- **Preservation:** VA rides the **next** consolidated batch — the C7+S11 consolidated manifest (`965bef70…`, 62 push files) is **not** regenerated and remains pending Uzair's fresh-consent approval. VA milestone committed locally on `track-c/c7-gate3-entry` on top of `8652548`. No migration authored (central reservation stands; reserved migration must batch the VA backfill + per-row decode verification); dictionary DO NOT ACTIVATE; v2 candidate unapproved; no hosted mutation/publication/deployment.

## 18. VA background-performance verification + Gate 3b M24 extension (2026-12-09)

- **Authorization:** Uzair directive 2026-12-09 (S11 + VA acceptance; 2.3–3.6× union-recompute slowdown registered as integration-performance risk; disposable only). Evidence: `c7-gate3-entry/bgperf/` (`BACKGROUND_PERF_VERIFICATION.md` consolidates Part 1 `f29b1fa`, app-side `aa4a2ea`) and `c7-gate3-entry/m24-3b/` (`d492a80`). Labels: disposable PG16.16 + PG17.12 measured; hosted not measured; integrated (Step 6/Gate 5) verification retained. Frozen C7+S11 manifest `965bef70…` untouched; §17+§18 ride the next consolidated batch.
- **Part 1 verdicts:** (a) VA segment recompute fits R + 15 s budget all scenarios (p95 ≤2.78 s PG16 contention-inflated); **12 s ceiling exceeded by the B formula itself at N≥5,000 pools (R 13.5–36.2 s), encoding-independent** — registered for B/coordinator, segment-level re-proof at Step 6/Gate 5. (b) boards: 20/run detail budget binds, recompute <1% of budget; tier convergence unaffected. (c) 0 deadlocks / 20 configs. (d) deadlock-free under ordered access (adversarial order → 40P01 detected). (e) **+2.2 MB WAL delta closed: not reproduced under matched conditions** (VA−OLD negative in 14/14 controlled cells; VA-report figure = uncontrolled background WAL); CPU VA 1.15 vs OLD 1.04 s/1,000 jobs. (f) dict-bump 50k: VA 192/55 s → 13/4 invocations @15 s, 0 mismatches. (g) deferral convergence 125 cycles, re-eligibility verified. (h) cancellation clean (57014, zero partial state, retry correct). Structural finding: no `job_occurrence(job_id)` index in spec schema → segment recompute is O(corpus); VA decode secondary.
- **Remediation:** Python-codec incremental recompute measured (segment 2.7× faster; dict-bump 50.5 vs 136.6 s) — Gate 3c worker default, no contract change. `job_occurrence(job_id)` index prototype measured (segment 1,040→285 ms PG16) at 33.59 B/job — **not adopted** (would re-breach ≤200 B/job at W1 density); Gate 3c decision package if profiling requires (VD pairing priced in §16, also unadopted). Full-view recompute rejected (10.7 s/segment).
- **Part 2 (Gate 3b M24):** 85/85 harness checks PASS both engines; 41-ID mapping PASS 17 / PASS-PRIOR 2 / PARTIAL 12 / NOT-RUN 10 with reasons. Findings **F-3B-1 (high)** stale-mark trigger absent — bare revoke serves revoked skills until recompute; **F-3B-5 (high)** stale-mark must bump `skill_provenance_epoch` or purged skills reintroduce (measured); F-3B-2 dict-currency predicate missing; F-3B-3 worker/reader roles absent in spec schema; F-3B-4 ordered-lock + CAS worker contract required (lost update measured); F-3B-6 occurrence generation candidate. F-3B-1/2/3/5 are Gate 3a schema duties; F-3B-4 is Gate 3c worker contract; integrated re-proof of PARTIAL/NOT-RUN at Gate 3c/5.
- **App-side (fresh, local):** cold load+verify→first lookup median 3.79 s raw / 5.07 s gz (contention band superseding S11 2.7–2.9 s, not a regression); bundle 1.544 MiB gz9 confirmed; memory steady-state ~80 MB (228 MB with trigram); picker linear p95 123–178 ms (typeahead risk, typo-blind), trigram prototype 82–84 ms prefix/substring (+98 MB) — no target frozen, no adoption; VA codec encode 42.5k rows/s, decode 28.8–34.2k rows/s app-side. Vercel cold start not measured (V6).
- **Gates now:** Gate 3a authoring proceeds on central reservation, absorbing F-3B-1/2/3/5; Gate 3c ingestion integration remains blocked on Gate 3b integrated re-proof + worker contract (F-3B-4) + B contract pinning. Gate 5 realized-density storage authority unchanged. Dictionary DO NOT ACTIVATE; v2 unapproved; C2 human review still blocked on reviewer confirmation; no hosted mutation/publication/deployment.

## 19. DEP-C-32 ceiling-addendum disposition — B §39.48 (2026-12-09)

- **Disposition (B §39.48, 2026-12-09):** the reserve is applied via adaptive `choose_segment_size` — S≈230–250 @N=10,000, with all segments inside the reserve (B20/B25). Fixed S=500 at N≥5,000 pools is **outside the approved operating point**; the §18 formula exceedance at fixed S=500 (R = 13.5–36.2 s at N≥5,000) is therefore **expected behaviour outside the operating point, not a reserve failure**. The §18 measured evidence stands unchanged; this disposition closes the ceiling addendum registered in §18 / `bgperf/REGISTER_DELTA.md`.
- **C Gate 3c worker contract:** adopts adaptive `choose_segment_size` (segment size chosen so each segment's reserve stays inside R and the 12 s ceiling / 15 s budget); B publishes `choose_segment_size` in the Gate 5 contract. The F-3B-4 worker contract (ordered job_id locking + CAS on `skill_provenance_epoch`) gains adaptive segment sizing as a binding clause.
- **DEP-C-32 status:** **locally supported under adaptive sizing** (pairs coefficient 0.001, 12 s ceiling, 15 s budget retained). Segment-level re-proof at Step 6 / Gate 5 retained; integrated + hosted verification retained. Labels unchanged: locally supported ≠ integrated ≠ hosted.
- **`job_occurrence(job_id)` index:** measured cost 33.59 B/job (§18) remains **not adopted**; if Gate 3c profiling requires it, its storage cost is funded through the Track E budget process (priced against the ≤200 B/job marginal ceiling and D-2 displacement), not silently absorbed.
- **Boundaries unchanged:** dictionary DO NOT ACTIVATE; v2 candidate unapproved; central migration allocation; Gate 5 realized-density storage authority (D-2); no hosted mutation/publication/deployment; no migration authored by this recording. This section is append-only; §18 evidence is not rewritten.

## 20. Gate 3a schema duties (F-3B-1/2/3/5) + Gate 3c worker contract (2026-12-09)

- **Authorization:** Uzair directive 2026-12-09 (VA background-perf + B adaptive-sizing disposition accepted; F-3B-1/F-3B-5 mandatory Gate 3a requirements; fixed-500 finding not reopened unless an adaptively sized segment violates its reserve). Evidence: `c7-gate3-entry/gate3a-duties/` (`duties_schema.sql`, `run_duties.py`, `GATE3A_SCHEMA_DUTIES.md`, `GATE3C_WORKER_CONTRACT.md`, `REGISTER_DELTA.md`). Labels: disposable PG16.16 + PG17.12 measured; hosted not measured; integrated (Step 6 / Gate 5) re-proof retained. Frozen C7+S11 manifest `965bef70…` untouched; §17–§20 ride the next consolidated batch. No migration authored (central reservation stands).
- **R1 (F-3B-1) CLOSED at spec-schema level:** same-transaction stale-mark triggers on both approval keys, M23 basis changes, occurrence lifecycle, description-hash changes, and dictionary flips — revoked skills are excluded from serving at the mutation's commit, before any recompute, without worker cooperation (D1/D2/D9/D11/D12).
- **R2 (F-3B-5) CLOSED at spec-schema level:** epoch guard auto-bumps `skill_provenance_epoch` on any current→stale transition (naive stale-mark cannot leave the CAS token unchanged), epoch never decreases, transitions into `current` require epoch = OLD+1; recompute write-back CASes through the definer function — outdated recomputation is fenced (0 rows) and cannot reintroduce revoked/purged skills (D3/D4/D5/D8/D12).
- **F-3B-2 CLOSED:** `match_eligible_job` carries a dict-currency predicate (active version only); flip stale-marks and the definer write rejects stale pins (D6). **F-3B-3 CLOSED at spec level:** `skill_worker` least-privilege role (extraction-column writes only; materialization solely via definer functions; RLS SELECT policies — grants alone return zero rows under RLS, measured), reader surface re-asserted post-VA (D10). Owner-forced flags remain an owner-trust boundary.
- **Verification:** 56/56 checks PASS both engines across concurrent reads, revocation racing recompute, dictionary change mid-flight, interrupted transactions (no partial stale/epoch state), and stale-worker retry storms. Snapshot-semantics boundary recorded: pre-commit reader snapshots may see prior serving state until refresh; serving read transactions must be short (worker contract clause).
- **M24 mapping:** PASS 18 / PASS-PRIOR 2 / PARTIAL 11 / NOT-RUN 10 (P2 PARTIAL→PASS at spec-schema level; P4 reason narrowed, batch-scale row versioning remains Gate 3c; all other §18 PARTIAL/NOT-RUN reasons preserved). **Overall M24 is not declared PASS**; integrated re-proof at Gate 3c/5 retained.
- **Gate 3c worker contract frozen (document):** inherits B's complete sizing logic (actual N at admission, touched count, pairs 0.001, remaining-deadline accounting, memory admission, fail-closed deferral) + C clauses (lock order, epoch CAS, `choose_segment_size` sole authority consumed from B's Gate 5 publication, Python-codec incremental recompute default, F-3B-6 fencing predicate). Oversized-pool liveness limitation (N≈18,298, estimated) retained separately — sizing compliance ≠ liveness guarantee. Fixed-500 finding re-open condition: an adaptively sized segment violating its reserve.
- **Gates now:** Gate 3a authoring absorbs `duties_schema.sql` content into the reserved migration on central reservation; Gate 3c ingestion integration remains blocked on reservation + integrated Gate 3b re-proof + B Gate 5 contract pinning. Dictionary DO NOT ACTIVATE; v2 unapproved; C2 human review still blocked on reviewer confirmation; no hosted mutation/publication/deployment.
## 21. DEP-E-I7 seam verification — canonical-change hook in persist transaction (2026-12-09)

- **Origin:** E-R01 re-proof seam finding (E file 34 §6): stale/closed transitions violate `ck_job_skill_eligible_implies_canonical_open` unless eligibility clears inside the persist transaction. Evidence: `c7-gate3-entry/seam-e-i7/` (`SEAM_E_I7_VERIFICATION.md`, `seam_schema_delta.sql`, `run_seam.py`, `REGISTER_DELTA.md`). Labels: disposable PG16.16 + PG17.12 **measured, 37/37 checks PASS both engines**; hosted not measured; integrated (Gate 3c/Step 6) re-proof retained. Frozen C7+S11 manifest `965bef70…` untouched; §17–§21 ride the next consolidated batch. No migration authored (central reservation stands).
- **Seam measured precisely:** the CHECK is immediate (statement-boundary, non-deferrable). Bare close of an eligible job violates it (X1); close-then-clear **in one transaction still aborts** at the close statement (X2a) — E's "same transaction" wording is necessary but not sufficient; the binding form is *same row write, or an earlier statement of the same transaction* (F-SEAM-2). Clear-then-close (X2b) and single-statement composed writes (X3) pass; bare bulk complete-listing close is blocked with no partial application (X4).
- **Seam design (C-owned, absorbed into reserved Gate 3a migration):** `trg_a_job_canonical_seam` BEFORE UPDATE OF status/is_canonical clears eligibility + stale-marks + epoch+1 in the same row write (sorts before the epoch guard; exactly +1, no double bump, no spurious bump on already-stale jobs — X13); `skill_recompute_write` clamps eligibility for non-servable canonical shapes instead of raising the CHECK (F-SEAM-1 closed; CHECK retained as defense in depth). E persist code unchanged; the hook fires inside E's statement, in-transaction by construction.
- **Ordering/ownership (binding for Gate 3c):** E owns canonical writes + persist-tx composition (M17 lock order, triggers enabled — `session_replication_role` suppression prohibited); C owns seam trigger, epoch guard, stale-mark chain, recompute CAS. Occurrence writes and canonical writes compose in either order within the persist tx (X14). Post-delta: bare close/merge-loser/bulk close pass with exclusion at commit (X5/X6/X8); promotion and reopen never auto-eligible (X6/X7); close-vs-recompute races fenced both orders, no closed+eligible state observable (X10); interrupted close leaves no partial state (X12).
- **Negative control (X9):** deferred/async hook is **not viable** — the close cannot commit, persist blocks, pre-close eligible state keeps serving; no committed closed+eligible state exists for later repair. Confirms and strengthens E §6: the DEP-E-I7 hook must be in-transaction at or before the canonical write.
- **Gates now:** Gate 3c integration re-proves X1–X14 on the real persist path (B staging + E promotion/eviction + C schema, joint M17 cases 9–10); spec-schema PASS does not upgrade integrated status; M24 mapping unchanged. Dictionary DO NOT ACTIVATE; v2 unapproved; C2 human review still blocked on reviewer confirmation; no hosted mutation/publication/deployment.
## 22. Gate 3c worker-contract alignment to B Gate 5 contracts §2 (2026-12-09)

- **Pin:** Track B published `GATE5_CONTRACTS_V1.md` §2 (adaptive segment-sizing contract, DEP-C-32) under Uzair Decision 5 (2026-12-09 23:48 IST): SHA-256 `e2c78dae39c4ebfe09c595a9c5919bfb1fc8ebeb774eab86ef1be2fec1c393ac`, commit B56 `21a1948359a2b6b06301fe7ce073c7e0e9c6a7f2` (local, `track-b-gate5` worktree; rides B's next preservation batch). B1–B50 remotely verified @ `3bb9c3a7dc182c969b608080d7200c1dfe8cac64`; the contracts document itself is **not yet remotely preserved** — C's §2.0 pin updates to the remotely verified SHA when B's batch lands. Labels: locally supported ≠ integrated ≠ hosted.
- **Alignment verdict:** `gate3a-duties/GATE3C_WORKER_CONTRACT.md` §2 aligned clause-by-clause to B §2A/§2B (Appendix A register AL-1…AL-9). **Two divergences found and dispositioned, none silently forked:** AL-3 — C's §20 B-2 forbade the `T = S` fallback and required deferral when T is not computable; B's normative algorithm prescribes the conservative fallback with `t = min(estimate, S)`. C aligned to B; the stricter §20 reading is superseded and recorded. AL-4 — C's §20 B-5 lacked B's normative 64 MB memory-admission arithmetic; B-5 now adopts B's budget + model unchanged, **flagged** that B's index term (2.1 KB/job dedup pool index) is a conservative proxy for C's recompute working set until Gate 3c profiling supplies a C-measured model via a B contract revision. Remaining items were gaps closed by amendment: pool≠board N rule (AL-2), normative search order B-7 (AL-5), duplicate-dense operating points + worst ratio 0.65 (AL-6), per-invocation index term (AL-7), B36 liveness bound set + structural blocking B-8 (AL-8), partitioned `N_eff` exclusion B-9 (AL-9), pairs implementation form (AL-1).
- **Confirmed:** fixed-500 is not an approved operating mode (B §2A binding disposition; C §5 re-open condition = adaptively sized segment violating its reserve in execution); partitioned `N_eff` pricing excluded from C sizing until the approved re-derivation returns; oversized-pool liveness limitation retained separately (B36 bounds 18,252/18,288/16,552/31,208; blocked recompute limits freshness progress, never serving exclusion — R1 stale-marks stand).
- **DEP-C-32 status unchanged:** locally supported under adaptive sizing (pairs 0.001 estimated multiplicity, 12 s ceiling, 15 s budget, 64 MB segment memory); segment-level re-proof at Step 6/Gate 5 retained (B §2C); hosted re-measurement retained (B §2D). Frozen C7+S11 manifest `965bef70…` untouched; §17–§22 ride the next consolidated batch. Dictionary DO NOT ACTIVATE; v2 unapproved; no migration authored; no hosted mutation/publication/deployment.
## 23. C7+S11 consolidated preservation LANDED (2026-12-10)

- **Remote:** `track-c/c7-gate3-entry@a6b8dcc6c23aad22fb0abf520a046c129ef5595d`, direct successor of base `track-c/depc33-recheck@307aba081cb1f8ac6abb4383af87c496d1cd83f4`. Package: 62 files, manifest SHA-256 `965bef70be21620dfe4ef78ac94e4aa03b823b4e4a7f22208874af8ee4b4e16d`, snapshot `392bb89cb83fe1bb29f2b74c94eeff0945ad0bef` (checkpoint §14–§16 included; the 17-file `475241e7…` package superseded, never pushed separately).
- **Verification (read path, JI-PROMPT-2026-12-09-01):** `verify_tree.py` 62/62 matched, 0 missing, 0 mismatch (tree 651 files, 113 read calls); tree delta vs base = exactly the push set (61 added + checkpoint supersession); checkpoint read-back blob `d0f52f33…`; main `58ba693e…` + final-backend-integration `e17b5633…` unchanged. First branch-creation card (`connector-attempt-13e9bb4a…`) timed out unanswered with nothing written; re-issued cards approved in-call. Full record: `c7-gate3-entry/C7_S11_PUSH_RECORD.md`.
- **Recovery:** GitHub-only recovery now covers C7 + S11 (DEP-C-32 disposition/H finalization, Gate 3a S1 stop-and-report measurement, S11 design/implementation/measurement, M24 S11 proofs, migration reservation package, checkpoint §14–§16). VA, §17–§22 evidence, seam verification, worker-contract alignment and Gate 3a authoring ride the next consolidated substantive milestone. Dictionary DO NOT ACTIVATE; v2 unapproved; no hosted mutation/publication/deployment.
## 24. Gate 3a authoring — R-a/R-b migrations + migrated-schema verification (2026-12-10)

- **Reservation:** central, granted 2026-12-10; Uzair authorized proceeding without another approval cycle. Authored `0033_c_skill_dictionary` (R-a) + `0034_c_skill_evidence` (R-b), provisional numbering chained after F mf1 (E 0025 -> B 0026..0032 -> F mf2/mf4/scheduler/mf1 -> C R-a/R-b -> D coverage); permanent numbers at landing. Evidence: `c7-gate3-entry/gate3a-authoring/` (`GATE3A_AUTHORING_REPORT.md`, `run_chain.py`, `run_reproof.py`, `run_storage.py`, results JSONs, `STORAGE_REMEASURE.md`, `REGISTER_DELTA.md`). Labels: disposable PG16.16 + PG17.12 measured; hosted not measured; integrated re-proof retained at 3c/Step 6/Gate 5. Commits `3222c50` (models/fold/docs), `778677a`, `6a9a9a8`, `e680553`, `945d1d7`, `5f2d4e5` (local; rides next consolidated batch with VA + §17–§23).
- **R-a/R-b content:** S11 schema absorbed (version registry + DO-NOT-ACTIVATE guard, slim `skill_id_registry`, epoch registry + two-epoch retention + publish guard + cursor-state function, `skill_approval_record` with `recorded_seq`); publication key reconciled to F mf1 `record_seq` (C adds only `uq_publication_approval_record_seq`; ordering divergence publication (decided_at, recorded_at, record_seq) vs skill `recorded_seq` total order flagged for Gate 3b confirmation). R-b: VA codec + evidence columns, job derived union + eligibility CHECKs, M23 basis, R1 stale-mark machinery (source-key escaping replicates `source_key_for`), R2 epoch guard, DEP-E-I7 seam trigger, dict-currency serving view, partial GIN/stale indexes, definer recompute path, `skill_worker` grants + RLS policies on mf2-enabled tables.
- **Chain verification PASS both engines:** assembled integrated tree (scratch copies; B 0026 + F mf2 relinked in copy only), explicit-revision upgrades 0001->0034 with applied-set assertions (0018 retired terminal never applied; heads {0018, 0034}), downgrade R-b/R-a clean, re-upgrade PASS. Integration findings registered: B 0027 unguarded role REVOKE needs roles pre-created or a B guard at landing; B 0033/0034 duplicate E 0025 S-1 tables (coordinator reconciles).
- **Gate 3b re-proof on migrated schema: 259/259 PASS PG16+PG17** (duties 72, seam 40, M24 subset 81, m24-3b 66). Defects found pre-fix and fixed in `e680553` (regression probes retained): dictionary/epoch INSERT-bypass guards (INSERT starts `building`); stale-mark machinery SECURITY DEFINER (worker extraction writes were denied on nested EXECUTE/job-UPDATE). P11 unfenced overwrite now measurable, bounded by in-tx stale-mark; generation CAS remains Gate 3c worker duty (F-3B-6).
- **Storage re-measure (migrated schema): every ceiling PASS both engines/densities** — fixed 0.719 MiB (two-dict 0.727) vs ≤8; marginal 161.7/161.4 @5.911, 170.7/170.6 @W1 8.494 vs ≤200; displacement PASS all regimes @p=1. Gate 5 realized density remains final authority (D-2).
- **M24 mapping:** PASS 24 / PASS-PRIOR 0 / PARTIAL 9 / NOT-RUN 8 (= 41; S1/S6 advance on chain parity, S3/S2 on migrated-schema + parity evidence, E2/E6 on the migrated cursor-state matrix; P4 stays PARTIAL — batch-scale row versioning is Gate 3c; spec-level PASSes re-proved on migrated schema). **Overall M24 not PASS**; full 41-ID matrix before 3c ingestion integration.
- **Gates now:** Gate 3b full matrix + Gate 3c ingestion integration (real persist path seam re-proof, B Gate 5 contract pinning, C recompute cost measurement) remain; landing renumber/rebase + lineage re-verification; `PENDING_LINEAGE_INDEXES` parity exemption removed when F chain lands in-tree. Dictionary DO NOT ACTIVATE; v2 unapproved; C2 human review still blocked on reviewer confirmation; no hosted mutation/publication/deployment.
## 25. Gate 3b full M24 matrix + coordinator dispositions + B V2 pin (2026-12-10)

- **Full matrix run:** `c7-gate3-entry/m24-3b-full/` (`run_full.py`, `M24_3B_FULL_MATRIX.md`, `REGISTER_DELTA.md`, results JSONs). **121/121 PASS on disposable PG16.16 + PG17.12, identical verdict sets**; hosted not measured; spec-API serving surface (frozen cursor/keyset/IDF over `match_eligible_job` + migrated epoch registry) labelled. **M24 mapping: PASS 39 · PARTIAL 2 (X3, X4) · NOT-RUN 0 (= 41). Overall M24 not declared PASS.** Movements: P4/P9/P11/E3/E4/E7/E8/C5/X1 PARTIAL→PASS (batch versioning, E tombstone semantics, generation fencing, spec-API differential oracle ≥50 queries + walks + error paths byte-identical per servable epoch, mid-walk eviction, 140-pair transition table); C1–C4/C7/C8 NOT-RUN→PASS (tamper matrix + F vectors, cross-session fingerprints, kid rotation, NULL keyset walk, deep-page buffers parity at 5K scale, PG admission cursor-retry); X3/X4 NOT-RUN→PARTIAL (bounded convergence + contract-exact limiter mapping run; M25 production-shaped case and integrated admission conformance remain Gate 5 by the test plan's execution order).
- **Findings:** F-3B-6 **closed** (generation fencing: claim CAS on `skill_attempts` + write-back fenced on generation/state/hash-pin/dict-pin, verified as `skill_worker`; Gate 3c worker adopts, no generation column needed). F-3B-7 **open** (cursor `job_id` int vs uuid `job.id`; harness carries `uuid.int`; production uuid↔cursor encoding pinned at Gate 3c). F-3B-8 **closed** (defect: `KeyRing` accepted an unbounded previous-kid window; fixed in `cursor.py` + regression test, 45 cursor tests pass). C4 schema fact: real `job.sort_at` is GENERATED NOT NULL — NULL region unreachable via the column; frozen NULLS LAST predicate proven over synthetic NULLs. C7 caveat recorded (sequential buffer measurement, first page cold; Gate 5 repeats at 125K).
- **Fold no-conflation (coordinator disposition):** both folds stand — publication (decided_at, recorded_at, record_seq) + ambiguity fail-closed; skill `recorded_seq` total order. Verified FOLD 9/9 both engines (divergent-stamp + same-stamp-conflict cases; static ordering-implementation assertions; no shared fold code path). **Status: coordinator-confirmed / F-countersignature pending at 3b review.**
- **B landing dispositions:** B 0027 REVOKE resolved at landing bootstrap (F operational roles pre-created before B chain; B revokes existence-guarded 0026/0027/0030, privilege matrix identical under both role orders — B58/B59). E 0025 canonical for S-1 tables; B duplicates removed; corrected B head **`0033_lone_reservation_token`** (down `0032_staging_bound`; full 0026→0033 cycle PASS PG16+PG17). C R-a/R-b re-derive against B head 0033 (+ F renumbered chain position) at landing; C provisional `0033` collides with B's `0033` and renumbers per reservation discipline; chain re-verification at landing uses B's corrected head.
- **B contract pin → V2:** `GATE5_CONTRACTS_V2.md` (B59 `88c38d7`, SHA-256 `30b7a817…`, local) supersedes V1 (`e2c78dae…`, B56); §2 byte-identical (verified diff empty), §22 alignment carries over. New pinned facts (V2 §8): merged lock order + per-path acquisition sequences; role-privilege matrix identity under both role orders. Pin updates to remotely verified SHA when B's batch lands; locally supported ≠ integrated ≠ hosted.
- **Kill-switch (schema level):** global publication revoke + suspect-mark in-tx → serving excluded at commit, page-1 503, cursor `EPOCH_UNSAFE`, fresh epoch serves clean, epoch-0 sentinel 200-empty (7/7 both engines). F integrated re-proof at activation (QF-11(b)) unchanged.
- **Gates now:** Gate 3c ingestion integration blocked on real persist-path re-proofs (seam X1–X14, worker-contract execution incl. generation fencing + batch versioning + V2 adaptive sizing), F-3B-7 encoding pin, B V2 remote pin. Gate 5: X3/X4 remainders, full matrix repeat integrated, C7 at 125K, realized-density storage authority. Preservation: next consolidated batch (VA + §17–§25 + Gate 3a + 3b-full) packaged on remote `a6b8dcc6…`, hash-bound approval required. Dictionary DO NOT ACTIVATE; v2 unapproved; C2 human review still blocked on reviewer confirmation; no hosted mutation/publication/deployment.
## 26. F Gate 3b fold no-conflation countersignature (2026-12-10)

- **Countersignature recorded:** F verified the Gate 3b full matrix at SHA-256 `04b904c2d5835626…` (`c7-gate3-entry/m24-3b-full/M24_3B_FULL_MATRIX.md`, SHA re-verified on disk at recording) and countersigned fold no-conflation: publication fold semantics match F WS-A M2; the skill fold is a distinct code path; the two-key AND blocks divergent-stamp eligibility.
- **Fold-ordering item fully closed** (coordinator-confirmed + F-countersigned), superseding §25's "F-countersignature pending" status. Register delta updated in `c7-gate3-entry/m24-3b-full/REGISTER_DELTA.md`.
- **Unchanged:** F's integrated kill-switch re-proof at activation (QF-11(b)) remains F's duty. All other §25 gate states stand (Gate 3c blockers, Gate 5 remainders, preservation hash-bound approval; dictionary DO NOT ACTIVATE; no hosted mutation/publication/deployment).

## 27. Gate 3c ingestion integration (2026-12-10)

Gate 3c complete on `track-c/overnight-3c` (`8cb3e62`; merged at §32): shared extraction hook after normalization on both real persist paths (generic + Greenhouse) per `gate3a-duties/GATE3C_WORKER_CONTRACT.md`; B sizing consumed faithfully (`choose_segment_size` normative, pairs 0.001, 12 s/15 s, T=S fallback, 64 MB admission, fail-closed deferral, oversized liveness retained); contract v1 declarations consumed; VA encode on persist; canonical recompute via the definer path with epoch CAS and cluster-expanded union; generation-fenced staged persistence per frozen F-3B-6; durable `fetch_run` checkpoints + interrupted-run recovery; M19 retryable/terminal states (≤5/scope) with content/dictionary/route/permission re-eligibility; shared 20/run detail-budget convergence; no skill change_events (audit-verified). **F-3B-7 pinned:** cursor `job_id` = `UUID.int`, range-validated, uuid-typed keyset binding (regression tests + PG order-equivalence proof) — this pin governs the Gate 4 API at the §32 merge reconciliation, superseding RM-C-G4-01's UUID-text encoding. F-3B-8 stands fixed by Gate 3b (§25). Seam X1–X14 re-proven on the real persist path (same-row-write clearing, triggers enabled, no `session_replication_role` suppression); harness + results shareable with E for the integration-candidate DEP-E-I7 re-proof. Evidence: `c7-gate3-entry/gate3c/` (`GATE3C_REPORT.md`, `run_gate3c.py`, results JSONs).

Measured (disposable PG16.16/PG17.12, hosted untouched): harness 40/40 PASS both engines; offline regression 149 passed. Recompute cost inside B reserve at every measured scale, both engines (N=44: 1.42/2.40 s vs 4.39 s; pool 1,044: 4.92/7.02 s vs 11.41 s; pool 6,044: 1.93/3.01 s vs 11.99 s); segment peak memory 1.09 MB; VA decode 10–100 ms/2,000 occurrences.

Problem register RM-C-3C-01…09 (report): closed 02/05/06/07/08 (06 = pre-existing dedup cluster-merge UniqueViolation fixed); open: 01 per-alias context curation (dictionary-activation scope), 03 identical-refresh epoch churn (Gate 5 schema decision), 04 dictionary v2 ngram emission.

Remaining: Gate 5 (X3/X4 PARTIALs, realized-density costs, integrated B fencing); E candidate re-proof; dictionary activation still prohibited (production extraction defers fail-closed); permanent migration numbers + landing renumber; B V3 remote pin verification rides B preservation (§25 V2 pin superseded by V3 at §32). Hosted production untouched (0021, extraction off) — carried, not re-measured.

## 28. Gate 4 matching API — implemented, activation DISABLED (2026-12-10)

- **Delivered:** `POST /api/match` + `GET /api/skills/search` (backend only; no frontend, no resume parsing). Core: `matching/service.py` (single-transaction snapshot, W4 cursor validation, quota-class admission ≤2/≤1, 2 s statement timeout, A_ARR / A-pruned-with-proof+labelled-fallback / B2g forms, 5,000 cap + `bounded`, NULL-aware keyset, QF-13a page-1 503, generic skill rejection, allowlisted logging), `matching/picker.py` (artefact-resident, no trigram), `api/match_routes.py`, `MatchSettings` (all activation off). C3 `quota.py`/B2g and C6 `boundary.py`/cursor-hardening imported verbatim from `track-c/c3-matching-perf` / `track-c/c6-security`. Branch `track-c/overnight-gate4` (`b5ff516`; merged at §32). Evidence: `gate4/` (`GATE4_REPORT.md`, bench JSONs).
- **Cursor encoding (merge disposition):** Gate 4 originally extended cursor `job_id` to UUID text (RM-C-G4-01). At the §32 reconciliation the F-3B-7 `UUID.int` pin (§27) governs: service mints via `CursorPosition.from_job_uuid`, keyset SQL binds the decoded uuid, UUID-text payloads are rejected. RM-C-G4-01 superseded, not silently forked.
- **Verified (disposable PG16 :55541 / PG17 :55542, contended cell load 12–22, hosted NOT measured):** DB suite 15/15 both engines (Shape A exact prefix all classes incl. mixed20/pair; B2g meets all frozen floors through API path; A-pruned exact or labelled fallback; cursor tamper/epoch/dict restarts; QF-13a 503; admission 2+1 saturation; timeout cleanliness; logging allowlist); offline 154 passed (135 contract/unit + 19 shapes); Ruff + Mypy strict clean. Exactness walks used a test-only 30 s timeout under contention (2 s bound verified separately). Merged-tree re-verification at §32.
- **Latency (contended, labelled):** rare meets targets both engines; mixed10 p95 meets on PG16 only; common/single/max200 do not meet median ≤500/p95 ≤1,000 ms on this cell; max200 (quota) 11/11 timeouts both engines. Rows/buffers criteria PASS (common A_ARR 2,312 buffers ≤4,000). **Activation stays disabled; quota numerics `not_frozen`; V6 hosted benchmark is the production gate.** Criteria not relaxed.
- **Picker:** real dictionary_v1 (6,309 visible skills): p95 7.41 ms (PG16 run) / 60.75 ms (PG17 run), no trigram (+98 MB avoided); re-measure at dictionary activation.
- **Register:** RM-C-G4-01…07 in `gate4/GATE4_REPORT.md` §8 (01 superseded at §32; 02 closed; 03 latency/activation open by design; 04 superseded-artefact loading fail-closed; 05 match rate-quota hosted wiring; 06 publication predicate F-coordinated; 07 A-pruned proof-likelihood routing refinement).
- **Frozen Shape B failures unchanged** (mixed10/max200/mixed20/pair) — recorded, not re-litigated.
- **Next gates:** Gate 5 (integrated re-proof, search-interference budgets, multi-artefact runtime, publication predicate QF-14(a)), V6 hosted benchmark for quota numerics + activation decision.

## 29. Gate 5 perf/storage — PENDING (branch not merged; partial PG16 evidence) (2026-12-10)

- **Status: pending, not merged.** Gate 5 perf work lives on `track-c/overnight-gate5perf` @ `2850957` (base `69585f4`), outside the §32 overnight merge set; no Gate 5 verdict is claimed in this checkpoint sequence. Evidence on that branch: `c7-gate3-entry/gate5perf/` (`run_gate5.py`, `make_report.py`, `gate5_results_pg16.json`, workloads). Labels: disposable PG16.16 measured (partial); PG17 not run; hosted not measured.
- **Partial PG16 results (c125_w1, 125K jobs, achieved density 8.497):** fixed one-dictionary 0.711 MiB ≤ 8 PASS, two-dictionary 0.719 MiB PASS; marginal s(1) 187.37 B/job ≤ 200 PASS; displacement all-pass at p∈{0, 0.5, 1} (one-dict). Perf: common-class Shape A buffers flat at 15,076 across runs with 414,902 rows processed — recorded finding: `security_barrier` view defeats GIN index usage on the serving path (candidate generation reads the full eligible set); remediation probes (parallel workers, 64 MB work_mem) did not move buffers (15,111). Timeout cycles cancel cleanly (57014, advisory reacquire, no in-transaction residue).
- **Report generator:** `make_report.py` emits candidate-generation variant section, packed full-eligibility table, data-driven RM-C-G5 register with stop-and-report, and conditional 189/200 B/job verdicts — conditional because the run is PG16-only and partial; no unconditional Gate 5 PASS/FAIL is recorded.
- **Open for Gate 5 completion:** PG17 run, remaining corpora/classes, security_barrier/GIN candidate-generation disposition (coordinator decision), X3/X4 remainders (§25), C7 at 125K, realized-density storage authority (D-2), integrated re-proof. Dictionary DO NOT ACTIVATE; activation remains disabled (§28).
- **B V3 alignment (2026-12-10, §32):** B's 42-row acceptance matrix (`ACCEPTANCE_MATRIX.md` `ae4dd597…`, candidate B68; 25 PASS-local / 11 PARTIAL / 3 BLOCKED / 3 NOT MEASURED-hosted) maps onto C's Gate 5 plan as: DEP-C-32 PARTIAL → segment-level re-proof here (X3/X4 remainders + realized-density recompute costs at 125K) and Step 6 integrated re-proof; DEP-C-33 PARTIAL → C re-measures enrichment change-rate f post-beta (0.20 planning retained until measured); Gate 3 reserve PASS-local → hosted coefficient re-measurement at activation (C consumes §2A unchanged; §2B `R_part` flag-OFF, adoption pending Uzair, C does not adopt — oversized-pool relief for PERF-2026-12-07-07 stays gated on that approval, and the security_barrier/GIN disposition above must not assume partitioned-reserve relief); B35 timing BLOCKED → C supplies conflict-freedom corpora for the controlled-load integrated G6/G7 run; Migration chain PASS-local → central renumber (B head now `0035_reconcile_sweep`; C provisional 0035 renumbers after it). No C Gate 5 row closes on B's local PASSes; integrated/hosted remainders stand.

## 30. Workstream E security/adversarial verification + 0035 remediation (2026-12-10 overnight)

Adversarial battery executed against the C6/M22/M23/F/S11 security surface on the migrated schema (0033+0034): offline 79 passed / 14 xfailed (Gate 3b cursor findings); PG16 19/19 (16.16) / PG17 19/19 (17.12) (`sec-e/run_sec_pg.py`, disposable :55561/:55562). Full detail: `c7-gate3-entry/sec-e/SECURITY_VERIFICATION_REPORT.md`. Branch `track-c/overnight-sec` (`c789d92`; merged at §32).

**Verified:** restricted-vs-absent differential oracle indistinguishable (presence, scores, counts, candidate sets, rarity weights under eligible-base df) offline and on both engines; revocation presence atomicity + CAS both orders; cursor tamper / kid-confusion / cross-session / fingerprint-forgery rejection with no epoch oracle; Python≡SQL epoch classification; reader/worker privilege matrix; admission bound under races/cancellation/connection loss; artefact fail-closed matrix; logging capture clean; F/C6 vectors re-run on the migrated schema.

**Fixed in-workstream (src/jobindex/skills/ only):** RM-C-SEC-02 bundle path traversal, -03 unbounded bundle reads, -04 duplicate-key/nesting JSON escapes, -05 pointer-less dictionary load, -06 malformed-type escapes, -07 weights verification error leakage + lax parsing, -08 retired-skill picker leakage, -09 codec decode caps. Each with regression tests; existing suites green (matching/fold/codec/weights 129 passed; artefacts 86 passed; S11 loader 8 passed).

**Remediation (same night, provisional migration 0035_c_epoch_suspect_atomicity, down 0034; central number allocation at landing):** RM-C-SEC-01 (HIGH) FIXED — definer suspect-marking triggers make current/superseded epochs unservable in the revoking transaction (skill/publication revoke, basis withdrawal, occurrence purge/delete/reassignment); extended differential oracle proves post-revoke weights unservable same-tx and next-tx, fresh-epoch scores equal the absent world. RM-C-SEC-17 FIXED (`source_id` in stale-mark trigger). RM-C-SEC-18 FIXED strong form — definer rejects duplicated/unsorted/over-cap unions and any union differing from its SQL re-derivation under both approval folds + M23 basis; residual boundary: worker owns extraction of permitted sources' own text. RM-C-SEC-16 FIXED definer-side — job-row lock + CAS + re-derivation closes the mixed-snapshot window (Gate 4 single-snapshot contract now defence-in-depth). RM-C-SEC-15 FIXED (future `superseded_at` fails closed, Python ≡ SQL). RM-C-SEC-23 FIXED (`Dictionary.lookup` filters non-visible skills). Battery post-0035: PG16 20/20, PG17 20/20; 0035 upgrade/downgrade/re-upgrade lifecycle PASS both engines; offline 96 passed / 14 xfailed; matching/fold/codec/artefacts/S11 regressions 211 passed / 4 skipped.

**Cursor findings disposition (merge, §32):** RM-C-SEC-11..14 were xfail-pinned for the coordinator merge; at §32 all four are FIXED and un-xfailed (canonical b64 re-encoding check; payload/mint ranges under the F-3B-7 pin; unbounded previous-kid window unconstructible per F-3B-8; canonicalisation failures mapped to `SKILL_SET_CHANGED`, int32 range-check before packing). RM-C-SEC-09 SQL half (codec decode cap/quadratic) still proposed. -19 admission fairness (Gate 4); -20 pagination budgets (Gate 4); -22 staging-manifest trust (Gate 4 duty). RM-C-SEC-21 owner-trust boundary documented, not counted as pass. 0035 landing needs central number allocation + renumber re-run; Gate 4 page-1 503 mapping for suspect epochs is implemented (§28 QF-13a) and re-verified merged at §32.

**BLOCKED_APPROVAL (activation phase):** kill-switch re-proof under live traffic (marking now atomic; 503 mapping + latency unproven live); C6/F vector re-runs with production secrets + env-separation verification (DEP-C-21); salt rotation drill; epoch-manager §4.2 resolution automation proof; Gate 4 worker proof; definer-hardening re-verification in the integrated tree after 0035 lands.

Integration accepted: no. Production ready: no. Hosted untouched; extraction off.

## 31. Workstream F regression baseline + DB-suite remediation (2026-12-10)

Baseline at `69585f4` on `track-c/overnight-final` (`4cdaf6c` after remediation; merged at §32). Evidence: `gate6-prep/FINAL_REGRESSION_BASELINE.md` (incl. §13 remediation addendum), `gate6-prep/GATE6_HANDOFF_PREP.md`, `gate6-prep/PROBLEM_REGISTER_CONSOLIDATED.md`, lifecycle + schema-parity JSONs. Local commits only; preservation rides the Gate 6 batch under fresh-consent approval.

**Offline baseline (measured):** collection 1,976; canonical `-m "not db"` run 1,709 passed / 1 failed / 1 skipped / 265 deselected. The single failure is the wall-clock bound in `test_company_fallback_shares_deadline` under host load 10–16 (semantics assertions passed) — labelled load-sensitive, re-verify on CI. Collection reconciliation Gate 2 `b022773` → `69585f4`: 0 removed, 148 added (144 skills + 4 publication_recording); recorded 1,578 reproduced exactly as Gate 2 non-db collection; 263/86 recorded figures reconciled ±1 with no disappearance (set-difference is the authority).

**DB baseline (measured, disposable PG16.16 + PG17.12, assembled integrated schema at 0034):** 246 passed / 19 failed / 0 skipped per engine, failure sets identical across engines. Triage: 8 cross-track ON CONFLICT drift (B 0027 narrowed the queue partial unique; C dispatcher predicate must follow — genuine Gate 6 fix), 3 index-parity expectations (0024 head hard-code + B index), 4 s11_m24 spec-schema fixtures vs migrated guards, 3 test-order pollution (pass isolated on fresh DB), 1 load timing.

**Remediation addendum (baseline §13, RM-C-F-01…06):** all 19 reproduced before fixing; DB PG16 **264 passed / 1 failed**, PG17 **264 / 1** (run 3; runs 1–2 263/2 with an additional load-timing failure in `test_strategy_worker::test_interrupted_claim_recovery_and_stale_owner`, RM-C-F-06, bound not loosened, CI re-verification retained); offline canonical unchanged 1,709/1/1/265. Fixes: dispatcher ON CONFLICT predicates aligned to B 0027 exactly (RM-C-F-01); lineage bridge to integrated head + ORM absorbs B 0031 dedup columns/index (RM-C-F-02); s11_m24 fixtures build valid migrated-guard state, assertions retained, 15/15 both engines (RM-C-F-03); `_due_source_commit` failure-atomic, pollution closed (RM-C-F-04); load-timing bound left as-is (RM-C-F-05). At the §32 merge the in-tree lineage head advances to provisional 0035 (§30); parity/lineage tests compute the head dynamically and are re-verified merged.

**Static checks:** ruff clean (`src/jobindex/skills`, `api`); mypy strict clean (`src/jobindex/skills` 25 files, `src/jobindex/api` 8 files). **Schema parity** ORM vs 0033/0034: PASS, 0 diffs (6 expected notes). **Migration lifecycle:** 15/15 checks both engines — explicit-revision upgrade 0001→0034 on the assembled E 0025 → B 0026…0033 → F chain → C R-a/R-b order, 0018 never applied, downgrade R-b/R-a, re-upgrade, probe-hash preservation (`f787ea3b…` both engines); 0035 lifecycle verified separately (§30) and merged at §32. B 0027 role-REVOKE finding closed B-side (`IF EXISTS` guards; fresh-cluster proof both engines). **Secret/restricted-data scan:** clean (CI-local disposable credentials triaged as expected). **README audit:** 38/38 folders compliant after fixes (1 created, 29 addenda, 8 already compliant). **Fresh checkout:** preserved SHAs verify; skills subset 294/1/18 identical to worktree; dictionary v2 rebuild byte-identical across PYTHONHASHSEED 0/1/42 (manifest differs only in `built_utc`); activation verdict remains DO NOT ACTIVATE (33,222 pending-review aliases).

**Register:** RM-01…19 + F-3B/F-S11/F-C7/F-SEAM consolidated with dispositions (`PROBLEM_REGISTER_CONSOLIDATED.md`); RM-19 verified closed in code. Open launch gates retained by decision: V1, V6, V8, dictionary activation, Gate 5 realized-density authority, hosted migration application. M24 overall stands at §25's mapping (PASS 39 / PARTIAL 2 / NOT-RUN 0); the baseline-era 24/9/8 figure in the draft is superseded by §25 — Gate 6 landing does not close the 41-ID matrix.

**Gate 6 handoff:** landing sequence, R-a/R-b renumber procedure (B head `0033_lone_reservation_token` collision), S1 dispatch instructions (Uzair manual; operator patch first — workflow still targets 0024), and operator patch notes in `GATE6_HANDOFF_PREP.md`. Coordinator re-runs the F harness set on the merged tree after sibling workstreams land, reconciling every count delta against this baseline (§32). Hosted: not measured, untouched. Extraction/publication: not activated.

## 32. Overnight merge — reconciliations + merged-tree verification (2026-12-10)

Four overnight branches merged onto `track-c/c7-gate3-entry` (base `e19c4f9`): sec remediation `49b1e74` (c789d92), Gate 3c `24d97b3` (8cb3e62), Gate 4 `a47e34d` (b5ff516, F-3B-7 `UUID.int` reconciliation; RM-C-G4-01 superseded), F DB-suite fixes `a1bd1e9` (4cdaf6c). Gate 5 perf branch not merged (§29). Full record: `c7-gate3-entry/overnight-merge/MERGE_REPORT.md`. Local commits only, no push; hosted untouched.

**Reconciliations:** (b) RM-C-SEC-11..14 all FIXED and un-xfailed (`856dccc`) — canonical b64 re-encoding; payload/mint ranges under the F-3B-7 pin; SEC-13 closed by F-3B-8 KeyRing (unbounded window unconstructible); canonicalisation failures → `SKILL_SET_CHANGED`. Zero xfails remain in `tests/`. (c) B pin V1→V2 (`c9779ee`) →V3 (`a2cabca`, B70 `dd1ce47`, SHA-256 `9688ee29…`): §2A byte-identical V2→V3 (verified), no sizing drift; §2B/§4B B53 `R_part` flag-OFF, adoption pending Uzair — C does not adopt; B head `0035_reconcile_sweep` (C 0035 renumbers after it); B 42-row matrix aligned (§29). (e) Checkpoint drafts folded §27–§31 above, no content loss (token-checked).

**Merge-induced defects fixed (never weakened):** RM-C-MERGE-01 s11 retention tests vs 0035 suspect triggers (M22 §4.2 resolution in test state; assertions unchanged); RM-C-MERGE-02 worker/definer derivation alignment — worker eligibility mirrors `skill_derive_eligible_union` (two-key fold + basis + apply_urls + hash pin, cluster-member sources), 0035 derivation hash pin corrected to the 16-byte prefix of the 32-byte job sha256 and extended over cluster members, Greenhouse `description_hash` aligned to normalized text; regression `test_derivation_hash_pin_is_16_byte_prefix`; RM-C-MERGE-03 M24 matrix harness suspect resolution; mypy-strict `worker.py` fixes (`e666283`).

**Merged-tree verification (disposable PG16.16/PG17.12, assembled chain incl. provisional 0035 with downgrade/re-upgrade lifecycle; hosted not measured):** offline canonical 1,894 passed / 0 failed / 1 skipped / 303 deselected (baseline 1,709/1/1/265; delta = merged branches' tests; baseline load-timing failure passed; proxy-env sanitization required on this cell — environmental, recorded in MERGE_REPORT); DB segment A 265/0 both engines (baseline 264/1 @0034; the earlier 1 = greenhouse-scale wall-clock under contention, passed isolated and in final runs, bound unchanged), segment B Gate 4 17/17 both, segment C sec battery 21/21 both (+1 regression); Gate 3c harness 40/40 both; Gate 3b M24 matrix 121/121 both (mapping unchanged PASS 39/PARTIAL 2/NOT-RUN 0); Ruff clean; Mypy strict clean (41 files); SEC cursor 83 passed 0 xfail.

**Remaining:** Gate 5 completion (§29); 0035 central renumber + B V3 remote pin on B's batch; activation-phase BLOCKED_APPROVAL items (§30) stand — harness M22 resolutions are manual clearing, not the epoch-manager automation proof. Dictionary DO NOT ACTIVATE; Gate 4 activation disabled. Integration accepted: no. Production ready: no.

## 33. Gate 5 integration verification — X3 + X4 + end-to-end (2026-12-10)

Gate 5 integration verification executed on branch
`track-c/overnight-gate5int` (base `55c6503`, merged overnight
tree). Full record: `c7-gate3-entry/gate5-int/GATE5_INTEGRATION_REPORT.md`.
Local commits only, no push; hosted untouched. Disposable
PG16 :55591 / PG17 :55592, synthetic data only (M23 0 classes);
cell contended throughout (load ≈3.9–4.8 on 1.5 CPUs) —
contended timing labelled, never upgraded.

**B pin V3→V3.1, remotely verified:** §2 byte-identical
V3→V3.1 (15,011 B; §2A 8,365 B incl. heading — PIN-01), so the
§22 alignment carries unchanged. B60–B74 preservation landed
(B75 `a5c406e`); C verified via read path: remote
`2fbe74374f4b26faf20f02a79f96c0ebac798dea`, contracts blob
`7b2a55df…` hashes to pinned SHA-256 `9747214c…`. B matrix
46 rows: 31 PASS local / 11 PARTIAL / 1 BLOCKED (B35 timing) /
3 NOT MEASURED. B53 `R_part` adoption still PENDING Uzair — C
does not adopt. **RM-C-G5I-01:** C's assembled chain lagged B
head (stopped at 0032; B limiter needs 0034 `last_poll_at`) —
Gate 5 assembly extended to B `0035_reconcile_sweep` (V3 §8
order); Step 6 assembly inherits it, C 0035 renumber duty
stands.

**X3 PASS (13/13 both engines):** production-shaped M25
convergence — shared 20/run budget never exceeded (38 runs),
restricted board fail-closed until grant (drain run 19),
transient failures re-eligible (poison stays
`unavailable_retryable`, attempts unconsumed), deadline-
exhaustion defers cleanly, repeated refresh skips current
(0 detail calls), fairness no starvation (max wait 35 runs).
Tiers: T1 drained exactly at W=6, T4/T5 inside frozen W, T7
unbounded-lag label confirmed (overload 28>19 → 8 unserved/run,
no partial writes); steady-state staleness 1 run at demand
12 ≤ claims 13.3. DEP-C-32 segment re-proof PASS (S=500
recomputed, elapsed ≤ reserve 5.82 ≤ 12; oversized 19,000
blocked with backoff); DEP-C-33 planning value retained
(sustainable c≈1.7%/cycle measured; post-beta re-measurement
open).

**X4 PASS (9/9 both engines):** integrated admission
conformance on one stack — B limiter rejection consumes
nothing, cooldown blocks then admits, concurrency cap holds
across instances; extraction deferral preserves attempts and
recovers; match admission races admit exactly 2 standard /
1 quota (advisory slots, no double-admission); quota-within-
total saturation correct; **C admission = 0 B/job** (100
admissions: limiter rows/sizes delta 0); HTTP saturation →
503 `MATCH_ADMISSION_FULL` + Retry-After, epoch unchanged.

**End-to-end PASS (15/15 both engines):** ingestion →
normalization → extraction hook → VA occurrence → canonical
union → epoch publish → POST /api/match → keyset walk exact
vs uncapped reference (274/817/467/239), R@20/100/500 =
overlap = 1.000 vs frozen floors (synthetic corpus);
mid-walk publish pinned to epoch 1 (877/877); revocation
closes presence + weights same-tx per 0035 (rollback
restores; committed → 503/400 restart semantics; republish
df_docker 239→149 = exactly E2's contribution); dictionary
bump: flip closes serving (sentinel 200), artefact-missing
defers fail-closed (E2E-10b), re-extract converges
(v2_success=1164, retired SQL fenced), v2 walk 403/403,
cursor retirement 503→400 `MATCH_CURSOR_DICT_RETIRED`.

**RM-C-G5I-02 FIXED (product defect):** dict-bump
re-extraction crashed when existing evidence contained a
skill retired in the new version — `_with_record` snapshot
diverged from the staged fenced write and autoflush persisted
`skill_dict_version=2` against stale evidence (registry fence
rejection, whole persist tx failed). Fix: snapshot mirrors
the staged write exactly (`worker.py`); regression unit test
+ E2E-11/12/13. **RM-C-G5I-03 OPEN:** greenhouse-scale ingest
ceiling 63.7 s vs 60 s under cell contention (identical on
pre-Gate-5 chain; §32/ERR-183 precedent; bound unchanged;
controlled-load re-verification at integration gate).

**V1:** fresh-partition protocol (seed 20261210) — simulated
P=R=1.0 on 532 held-out, leakage 0; watchlist tokens
not_measured (support 9–11 < 30); **production V1 NOT
MEASURED** (no permitted real data; never substituted).

**Regression repeat (integrated chain):** offline 1,895/0/1/
303 (baseline 1,894 + 1 regression test); DB A 264/265 both
engines (1 = RM-C-G5I-03 ceiling), B 17/17, C 21/21; Gate 3c
40/40 both; M24 matrix 121/121 both. Ruff clean (src/tests);
mypy strict clean on changed product file.

**M24 mapping: X3 PARTIAL→PASS, X4 PARTIAL→PASS; counts
PASS 41 / PARTIAL 0 / NOT-RUN 0 — overall M24 PASS at local
integrated-disposable scope.** Activation-phase items remain
BLOCKED_APPROVAL (§30): kill-switch live re-proof,
production-secret vectors, salt rotation drill, epoch-manager
automation proof (harness resolutions are manual M22 §4.2),
Gate 4 worker proof, integrated definer re-verification after
0035 lands, dictionary activation, hosted V1/V6, B53
adoption, B35 controlled-load run, C7 125K + D-2 (Step 6).
Dictionary DO NOT ACTIVATE; Gate 4 activation disabled.
Integration accepted: no. Production ready: no.

## 34. Final-completion reconciliation — B V3.2 pin, migration lineage, gate status, dependency register (2026-12-10)

Reconciliation executed on `track-c/c7-gate3-entry` (base `72d7947`,
successor of §33's `5d7f8fc`; Gate 3 preservation landed `257bd70b`,
86/86). Local commits only, no push; hosted untouched. Skills
invoked: ponytail, karpathy-guidelines, supabase,
supabase-postgres-best-practices (all read; no hosted access —
read-path GitHub verification only).

### 34.1 B pin V3.1 → V3.2 — VERDICT: §2 sizing unchanged, pin remotely verified

- B final @ `d659d051093134e42c624444ecfe272b2618c722` (B75–B78
  batch, remote HEAD on `track-b/gate2-limiter-2026-12-08`;
  `list_commits` read path, 2026-12-10). Contracts V3.2 (B78
  `64b16a7`) SHA-256
  `ad028552009c589d86cf2ab143808dd5e872b22fe5320f8310f8789e2121c882`,
  blob `c671da0251536abd37d60678f6ac0c94f0685568` — remote blob
  byte-identical to B78 local (read-path verified). **The V3.2 pin
  is the remotely verified SHA now** (the B75–B78 batch has landed;
  no "pending B batch" state remains).
- **§2 drift check V3.1→V3.2:** §2A byte-identical (8,365 B incl.
  heading, SHA-256 prefix `a048e55099061c98` both versions; reserve
  formula/coefficients, `choose_segment_size` order, 12 s/15 s/64 MB,
  oversized classification unchanged). §2 total 15,011 → 15,384 B
  from §2B status/prerequisite text only. Full diff
  (`42da6a6..64b16a7`) confined to amendment notes, base-state line,
  §1 Retry-After quarantine (B77), §2B/§4B B53 disposition, §8
  remote-tree state, §9. §22 alignment (AL-1…AL-9) carries unchanged.
- **B53 disposition (decided, not pending):** Uzair 2026-12-10
  (V3.2) approved formula + node-cap as preserved experimental
  research only; permanent adoption NOT approved; `partitioned_dedup`
  OFF for beta; §2A default reserve, structural blocking, bounded
  backoff, coverage-limited status, storage reclamation retained.
  C does not adopt `R_part`; oversized-pool relief
  (PERF-2026-12-07-07) stays gated on the seven V3.2 adoption
  prerequisites. No C decision remains on B53.
- **B77 impact on C:** none on sizing; C workers consume no limiter
  cooldown state. B77's provisional migration
  `0036_retry_after_quarantine` collides with E's candidate 0036
  slot — coordinator allocation item (§34.2), not a C renumber input
  beyond landing order.
- Updated: `gate3a-duties/GATE3C_WORKER_CONTRACT.md` §2.0 pin +
  drift check + B53/remote-status/C-3/§8 restatements;
  `src/jobindex/skills/sizing.py` pin comment (docstring only, no
  logic change; module parses clean).

### 34.2 Migration lineage reconciliation — C needs THREE slots (0042–0044)

E-candidate allocation: B 0027–0035 → E 0036 → D 0037 → F 0038–0041
→ C 0042–0043. C owns **three** provisional migrations (verified:
`migrations/versions/` contains exactly these C files beyond the
0024 base; no other C migration files exist in the tree):

| Provisional (authoring) | Role | down_revision (provisional) | Landing target | down_revision (landing) |
|---|---|---|---|---|
| `0033_c_skill_dictionary` | R-a: dictionary schema + uniqueness | `f06_mf1_publication_policy` | **`0042_c_skill_dictionary`** | F 0041 head revision id at landing |
| `0034_c_skill_evidence` | R-b: evidence/epoch schema | `0033_c_skill_dictionary` | **`0043_c_skill_evidence`** | `0042_c_skill_dictionary` |
| `0035_c_epoch_suspect_atomicity` | RM-C-SEC-01/15/16/17/18 definer remediation (§30) | `0034_c_skill_evidence` | **`0044_c_epoch_suspect_atomicity`** | `0043_c_skill_evidence` |

**Coordinator allocation request (exact):** allocate C a **third
slot, 0044**, for `c_epoch_suspect_atomicity`. The E-candidate
allocation (C 0042–0043) predates the §30 security remediation,
which is a distinct verified lifecycle (upgrade/downgrade/re-upgrade
PASS both engines) and must not be folded into R-b (folding rewrites
R-b's verified content and invalidates its 19/19 lifecycle evidence
and the §30 battery). Consequences of refusal: C landing blocks, or
R-b is re-authored + fully re-verified (strictly more work, same
schema). Recommendation: allocate 0044; no other track's allocation
changes (C is last in the chain). Also flagged for the coordinator:
B's provisional `0036_retry_after_quarantine` vs E's 0036 slot —
resolve (B-block extension or E shift) before C renumbering; C's map
is head-relative (keys off the actual F head id), so C targets hold
under either resolution as long as F's head is unchanged.

**Files are NOT renumbered now.** Renumbering happens at landing
against the actual integrated head. Prepared procedure:

1. Freeze: record actual F head revision id from the assembled
   candidate; confirm allocation (0042/0043/0044 or coordinator's
   revised numbers) in writing before touching files.
2. Rename files `0033_c_skill_dictionary.py` →
   `0042_c_skill_dictionary.py`, `0034_c_skill_evidence.py` →
   `0043_c_skill_evidence.py`, `0035_c_epoch_suspect_atomicity.py`
   → `0044_c_epoch_suspect_atomicity.py` (git mv; content otherwise
   untouched except step 3).
3. Edit each file: `revision =`, `down_revision =` per the map
   above (R-a's down becomes the actual F head id, replacing
   `f06_mf1_publication_policy`); update the PROVISIONAL NUMBERING
   docstring blocks to record the landing numbers and this §34 map.
   No DDL, trigger, function or data change.
4. Sweep the tree for stale ids: `grep -rn "0033_c_skill\|0034_c_skill\|0035_c_epoch\|f06_mf1"`
   across `src/`, `tests/`, harness chain lists, and docs; update
   every reference (test lineage/parity tests compute the head
   dynamically — re-verify, §31).
5. Rebuild the assembled chain explicitly: 0001→0024 → E 0025 →
   B 0027–0035 (+ B provisional per coordinator resolution) →
   E 0036 → D 0037 → F 0038–0041 → C 0042–0044. Explicit revisions
   only; never bare `alembic upgrade head` (0018 stays retired).

**Re-verification checklist (all on disposable PG16 + PG17, both
engines, before the landing commit is accepted):**

- [ ] Full-chain explicit upgrade 0001→0044 PASS; C segment
      downgrade 0044→0043→0042→F-head and re-upgrade PASS
      (mirrors §31 lifecycle 15/15 + §30 0035 lifecycle).
- [ ] Probe-hash preservation across the C segment (cf. `f787ea3b…`
      both engines, §31).
- [ ] M24 matrix 121/121 both engines (mapping 41/0/0 unchanged).
- [ ] Gate 3c harness 40/40 both engines; sec battery 21/21 both.
- [ ] DB segments A/B/C at §33 counts (A 264/265 with the sole
      failure = RM-C-G5I-03 ceiling, bound unchanged; B 17/17;
      C 21/21); offline canonical 1,895/0/1/303 (delta reconciled).
- [ ] Schema parity ORM vs 0042/0043: 0 diffs (6 expected notes).
- [ ] Definer re-verification on the integrated tree (closes the
      §30 activation item "definer-hardening re-verification after
      0035 lands" — now 0044).
- [ ] Checkpoint + register updated with landing numbers; preservation
      batch with verify_tree 100% manifest comparison before any push
      approval request.

### 34.3 Gate status table (from actual evidence; §27–§33)

| Gate | Implementation | Local verification | Integrated verification | Preservation | Blocker |
|---|---|---|---|---|---|
| 3c ingestion (§27) | Complete; merged §32 | PASS — harness 40/40 both engines real-path (generic + Greenhouse), offline 149; re-verified merged (§32) and at Gate 5 integration (§33) | Local-integrated PASS (X3/X4/E2E on assembled chain, §33); candidate-integrated pending | Local only — rides next batch (Gate 3 batch `257bd70b` predates §32 merge) | E candidate DEP-E-I7 re-proof; migration landing (§34.2) |
| 4 matching API (§28) | Complete; activation DISABLED (all `MatchSettings` off) | PASS — DB 15/15 both engines; offline 154; merged segment B 17/17 (§32/§33) | Local-integrated PASS (X4 admission conformance, §33); candidate pending | Local only — rides next batch | V6 hosted benchmark for quota numerics + Uzair activation decision; latency criteria unmet on contended cell (max200 11/11 timeouts, numerics `not_frozen`) |
| 5 perf/storage + integration (§29, §33) | Integration verification complete; perf/storage measurement RUNNING (`track-c-gate5perf` chain @ `aab77d3`, PG16 partial, PG17 pending) | X3 PASS 13/13, X4 PASS 9/9, E2E PASS 15/15, M24 41/0/0 overall PASS at local-integrated scope (§33); perf partial PG16: fixed 0.711 MiB ≤ 8 PASS, marginal 187.37 B/job ≤ 200 PASS, displacement all-pass; `security_barrier`/GIN candidate-generation finding open | Candidate-integrated pending — final Gate 5 acceptance (D-2 realized-density authority, C7 125K) requires the E candidate | Local only — rides next batch | E candidate; RM-C-G5I-03 controlled-load re-run; PG17 perf run; security_barrier/GIN disposition (coordinator) |
| 6 landing prep (§31) | Prep complete (baseline, handoff prep, consolidated register); landing sequence NOT executed | F baseline remediated: DB 264/1 both engines (1 = RM-C-G5I-03 ceiling), offline 1,709/1/1/265 at baseline → 1,895/0/1/303 merged; schema parity 0 diffs; lifecycle 15/15 | Not run — landing is the integration event | Rides Gate 6 batch under fresh-consent approval | Coordinator landing: 0044 allocation, E candidate, S1 dispatch (Uzair/operator) |

Hosted production untouched throughout (revision 0021, extraction
off, zero publication approvals) — carried, not re-measured.
Integration accepted: no. Production ready: no.

### 34.4 Shared dependency register (one section; prerequisite / owner / evidence / unblock)

| # | Blocked task | Prerequisite | Owner | Evidence held | Unblock procedure |
|---|---|---|---|---|---|
| DEP-C-FIN-01 | Final Gate 5 acceptance (D-2 realized-density authority, C7 125K) | E integration candidate assembled | E / coordinator | X3/X4/E2E PASS + M24 41/41 local-integrated (§33); perf PG16 partial (§29) | Run Gate 5 perf/storage completion + C7 125K on the candidate; D-2 verdict from measured capacity difference |
| DEP-C-FIN-02 | DEP-E-I7 same-row-write seam re-proof | E candidate (seam exists in candidate tree) | C + E | Seam X1–X14 re-proven on real persist path locally (§27); harness shareable (`c7-gate3-entry/seam-e-i7/`) | Re-run `run_seam.py` against candidate; E countersigns |
| DEP-C-FIN-03 | C migration landing (0042–0044) | 0044 third-slot allocation (§34.2) + actual F head | Coordinator (allocation); C (renumber + re-verify) | Three provisional migrations lifecycle-verified (§24/§30/§31) | Coordinator allocates 0044 → C executes §34.2 procedure + checklist |
| DEP-C-FIN-04 | B V3.2 remote pin | B75–B78 batch landing | B | **CLOSED 2026-12-10** — remote HEAD `d659d051`, blob `c671da0…` read-path verified (§34.1) | None — pin recorded; standing re-align duty on future B bumps |
| DEP-C-FIN-05 | Dictionary activation path (C2) | Confirmed reviewers for timed 50-alias pilot → conditional Option B1 (600 sample, 95% defect UCB ≤ 1%, κ ≥ 0.60) | Uzair (reviewer confirmation) | Dictionary v1 built (6,309 skills / 32,576 aliases); C2 reconciliation preserved @ `8faaab44`; 33,222 aliases pending review (§31); DO NOT ACTIVATE | Uzair confirms reviewers → pilot runs → B1 decision → bulk-accept needs separate residual-risk decision |
| DEP-C-FIN-06 | Production V1 measurement | Permitted real description classes (M23) + hosted activation phase | Uzair / F (permission basis) | Simulated P=R=1.0 on 532 held-out, leakage 0; watchlist not_measured (support < 30) (§33) | M23-permitted real data → held-out V1 vs frozen thresholds (never lowered) |
| DEP-C-FIN-07 | Quota-class numerics + Gate 4 activation | V6 hosted benchmark | Uzair (activation decision) | Contended-cell evidence: criteria unmet, max200 11/11 timeouts, numerics `not_frozen` (§28) | V6 run → freeze numerics → activation decision; criteria not relaxed meanwhile |
| DEP-C-FIN-08 | S1 CI dispatch on landed chain | Operator patch (workflow still targets 0024) + Uzair manual dispatch | Uzair / operator | S1 dispatch-ready record (§30–§34 of IMPLEMENTATION_CHECKPOINT); GATE6_HANDOFF_PREP instructions | Operator applies patch → Uzair dispatches S1 (PG16+PG17) → evidence recorded |
| DEP-C-FIN-09 | RM-C-G5I-03 closure (greenhouse-scale 63.7 s vs 60 s ceiling) | Controlled-load integrated run at integration gate, alongside B35 timing + ERR-183 disposition | Coordinator | Failure identical on pre-Gate-5 chain; §32/ERR-183 contention precedent; bound unchanged (§33) | Controlled-load re-run on candidate; close only on integrated evidence, never by weakening the 60 s bound |
| DEP-C-FIN-10 | B provisional `0036_retry_after_quarantine` vs E 0036 slot | Coordinator numbering resolution | Coordinator (B/E) | V3.2 §8 records 0036 provisional riding B75–B78 batch | Resolve before C renumber; C map is head-relative (§34.2) |

Activation-phase BLOCKED_APPROVAL items (§30) stand unchanged:
kill-switch live re-proof, production-secret vectors (DEP-C-21),
salt rotation drill, epoch-manager automation proof, Gate 4 worker
proof. Decisions packet: `c7-gate3-entry/DECISIONS_PACKET.md`.

## 35. Track C candidate-prep vs E candidate @78f52bdb (2026-12-11, JI-PROMPT-2026-12-10 parallel directive)

Evidence: `candidate-prep/CANDIDATE_PREP_REPORT.md` (+ chain/gate3c
result JSONs, catalog dumps, renumber patch, DEP-E-I7 note).
Labels: local disposable measured; hosted not measured; heavy
benchmarks not run (perf agent owns scale).

- Candidate verified: remote `78f52bdbdab316cf4689c7ebcb887c99a5bffb06`
  (branch `integration-candidate-2026-12-10`) == local tree
  @5f93b86. Chain: 44 explicit revisions, head
  `0045_c_epoch_suspect_atomicity`; allocation actual B 0027–0036 →
  E 0037 → D 0038 → F 0039–0042 → C 0043–0045 (supersedes proposed
  C 0042–0043; no 0044 blocker).
- Renumber dry-run PASS PG16+PG17: explicit upgrade/downgrade/
  re-upgrade; structural parity pure-renumber ≡ candidate 0-diff;
  cycle parity 0-diff; sole delta = candidate REVOKE/role-guard
  hardening in C migrations (C accepts; landing patch in
  `candidate-prep/renumber-patch/`).
- X1–X14 real-path re-proof on candidate: PASS both engines
  (light pass 36/38; SCALE pools skipped). DEP-E-I7 seam holds on
  candidate persistence path; coordination note patch-ready for E.
- **B-CAND-01 FIXED C-side route (b) (2026-12-11):**
  clusterless singletons are self-canonical for C recompute
  firing + eligibility (worker/segment/GH-firing/matching/
  definer/CHECK/view/indexes; migration C 0036 → candidate
  0046; B/E dedup + admission untouched; losers never
  eligible; promotion seam widened). Evidence: chain 45
  steps parity 0-diff PG16+PG17, singleton scenarios 14/14,
  probe g1b/g1c fresh, candidate harness unchanged 37/38
  (GH `job_of` shape only; canonical current/eligible),
  38/38 with planned `canonical_of` correction, assembled
  gate3c 40/40, sec PG 21/21, offline skills 476 passed.
  B-side remainder: search visibility of clusterless
  singletons only (D-CAND-03).
- Gate 5 candidate cells defined: M24 spot set, X3, X4,
  storage realized-density slot (E/perf inputs pending),
  RM-C-G5I-03 controlled-load slot (perf agent). Storage/03
  cells NOT MEASURED until inputs land.
- Decisions pending: D-CAND-01 allocation ratification,
  D-CAND-02 hardening ratification, D-CAND-03 search
  visibility for clusterless singletons (B/E; C side closed).
- Dictionary remains DO NOT ACTIVATE. No push (local commit only).

Final-assembly addendum (2026-12-11): the candidate landing map
extends to five C migrations — 0043/0044/0045/0046(singleton)/
0047(epoch manager, §36) — and the chain + X1–X14 candidate
harnesses were extended accordingly and re-verified on the merged
tree (counts in §38). D-CAND-01/02/03 stand as above.

## 36. M24 residual advancement — epoch-manager automation, drill/vectors, definer + snapshot proofs (2026-12-11, JI-PROMPT-2026-12-10 parallel directive)

M24 residual workstream on `track-c/final-m24res` (base `b69a7c1`).
Full record: `c7-gate3-entry/m24res/M24_RESIDUAL_REPORT.md`.
Local commits only, no push; hosted untouched. Disposable
PG16 :55611 / PG17 :55612 (assembled integrated chain to
provisional 0036), synthetic data and synthetic secrets only —
every verdict is local-scope preparatory; M24's 41/41 local
integrated-disposable PASS (§33) is unchanged and not upgraded.

**Item 1 — epoch-manager automation implemented + proven.** The
§4.2 resolution path was missing (manual harness clearing only;
`skill_worker` had no write path to `skill_weights_epoch`).
Provisional migration `0036_c_epoch_manager` (down 0035; next C
landing slot after 0044) adds the definer surface:
`skill_live_df` (SQL re-derivation of live serving-base df hash +
N), `skill_epoch_resolve_suspect` (clear iff stored `(df_hash, N)`
equals the live recomputation — weights are a pure function of
`(df, N)`, so equality proves no revoked evidence is encoded;
else condemn `unsafe`), `skill_epoch_publish_fresh` (one-transaction
stage+flip, definer refuses df drift, empty base raises for the
epoch-0 sentinel, advisory-lock serialized, idempotent on identical
df). Worker-side resolver `artifacts/epoch_manager.py` resolves all
suspects before publishing (STOP-2 met by resolved state), then
publishes over the post-revoke df iff no servable current remains.
Proof PG16+PG17: revoke→condemn→fresh publish with absent-world
scores, unchanged-df clear, definer bypass denials, STOP-2
satisfied by resolution, concurrent resolvers converge to one
current; 0036 lifecycle PASS both engines.

**Items 2–3 — drill + vectors prepared.** `salt_rotation_drill.py`:
9-step synthetic PASS (≤24 h window enforced at provisioning check;
old kid rejected after window; service-path salt derivation restarts
pre-rotation cursors via fingerprint — recorded honestly).
`activation_vectors.json` + runner: 23 cursor vectors PASS
synthetic; 6 kill-switch vectors PASS on PG through the real
revoke/resolver paths. F re-runs both with production secrets at
activation (DEP-C-21); synthetic passes are not activation proof.

**Item 4 — definer re-verification.** Sec battery 21/21 both
engines on the 0036 tree; MERGE-02 derivation extension (5 tests):
publication ambiguity, skill-fold ordering, occurrence gates,
hash-prefix wrong-half, cluster scoping — all definer-rejected
where the worker union disagrees.

**Item 5 — SEC-16 API-layer snapshot proof.** Real
`MatchService.execute` (RR, `search_reader`) paused after the
epoch-state read and after the candidate count while a revocation
commits: in-flight page byte-identical to the pre-revoke baseline
both times (single snapshot, no mixing); next execution 503
`MATCH_EPOCH_RECOMPUTING`; pre-revoke cursor restarts
`EPOCH_UNSAFE`.

**Defects fixed in-scope:** RM-C-M24RES-01 — the match service read
candidates from `job` directly, but `search_reader` is deliberately
denied `job.skill_ids` (owner-conn harnesses masked the failure);
0036 adds the `match_candidate_job` security_barrier view and the
service reads through it (denial on `job` unchanged, battery
21/21); F confirms the production match-pool role at activation. RM-C-M24RES-02 —
service `_epoch_state_of` ranked dropped above unsafe, mislabelling
condemned-epoch cursor restarts `EPOCH_RETIRED` vs the SQL
authority's `EPOCH_UNSAFE`; reordered to mirror the authority,
regression-pinned.

**Counts:** offline m24res 13 passed; regressions 256 passed /
1 skipped; PG sec 21/21 + m24res 15/15 both engines; Ruff + Mypy
strict clean on touched files. No timing claims (light tests only;
cell contended by parallel tracks).

**Remaining (activation phase, unchanged gating):** 0036 landing
slot + renumber re-run; resolver scheduling wiring; F
production-secret drill/vector re-runs + env separation;
candidate-integrated definer re-run; kill-switch live-traffic
re-proof; hosted worker proof. Dictionary DO NOT ACTIVATE; Gate 4
activation disabled. Integration accepted: no. Production ready:
no.

Final-assembly addendum (2026-12-11): the epoch-manager migration
was renumbered `0036_c_epoch_manager` → `0037_c_epoch_manager`
(down `0036_c_singleton_self_canonical`; candidate landing 0047
onto 0046) to resolve the 0036 collision with §35. Assembly
reconciliation: `skill_live_df` and the `match_candidate_job`
view now use the 0036 self-canonical predicate (the authored
bare `is_canonical` would have derived df over a narrower base
than the serving set and hidden eligible singletons from
candidate generation; the view also exposes
`cluster_id`/`merged_into_job_id` for the service eligibility
fragment). Python/test mirrors aligned; regression
`tests/skills/m24res/test_singleton_epoch_base_pg.py` pins
singleton-in-base + loser-excluded + SQL≡Python df. Lifecycle
(upgrade 0036+0037 → downgrade 0035 → re-upgrade) re-verified on
ports 55621/55622 (counts in §38). The "0036 landing slot"
remaining item above is superseded by the 0047 slot in the
five-migration landing map.

## 37. Gate 6 closure — prep-complete, acceptance pending (2026-12-11, JI-PROMPT-2026-12-10)

Gate 6 closure package from `track-c/final-gate6` @ `c1cd61e`
(`gate6-prep/`): acceptance matrix (Gates 0–6, D-1…D-8, M13–M26,
V1/V6/V8, M24 41 IDs), dependency register final form
(DEP-C-FIN-01…10 + Gate 5 integration delta + ACT-01…10),
GitHub-only recovery verified vs remote `257bd70b` (pre/post
`cbf5c510`), integration handoff (landing map now
0043–0047, S1/operator patch), final report structure; problem
register folded RM-C-3C/G4/G5I/SEC/MERGE. Presprep fold-readiness
record (from `CHECKPOINT_S37_DRAFT.md` §37.0, preserved):
`presprep/push_delta.py` dry-run reproduces the pending
`cbf5c510` payload exactly (147/147, zero divergence at snapshot
`ceb71ff` and HEAD `b69a7c1`); scan clean (0/147); D-PRES-01 —
the package doc's literal `verify_tree` command crashes on the
manifest schema, executable form verifies 149/149 simulated;
pending package `cbf5c510` (parent `257bd70b`) untouched by
presprep; push runbook in `PRESERVATION_READINESS.md` §5.

**Verdict: Gate 6 PREP-COMPLETE; Gate 6 acceptance PENDING.**
Nothing here claims integrated-candidate, hosted, or
activation-ready status. Acceptance matrix at assembly:
Gates 0–5-integration COMPLETE_LOCAL (G2-C1 FAILED retained,
G4-LAT FAILED retained, V1-SHAPEB FAILED retained); G5-PERF
PARTIALLY_VERIFIED with §4 slots filled (§38); G6-LAND
BLOCKED_DEPENDENCY; G6-PUSH BLOCKED_APPROVAL; D-2/M18
PARTIALLY_VERIFIED (real admitted-corpus density is final
authority); M24 41/41 COMPLETE_LOCAL at local
integrated-disposable scope. Matching API activation remains
DISABLED; dictionary DO NOT ACTIVATE.

Gate 6 acceptance still requires (matrix §8): (1) PERF re-run on
the E integration candidate + D-2 final verdict (DEP-C-FIN-01)
and the RM-C-G5-01 adoption decision; (2) DEP-E-I7 seam
re-proof on candidate, E countersigned (DEP-C-FIN-02);
(3) landing-map execution 0043–0047 + §34.2 re-verification
checklist on candidate (DEP-C-FIN-03, allocation now the
five-slot map); (4) RM-C-G5I-03 controlled-load re-run with
B35/ERR-183 (DEP-C-FIN-09); (5) operator patch + Uzair S1
dispatch green PG16+PG17 (DEP-C-FIN-08); (6) preservation push
landed (G6-PUSH — next batch prepared at assembly, §38).

Register delta at assembly: RM-C-G5-01…07, RM-C-M24RES-01/02
(both fixed), B-CAND-01 (fixed C-side), D-PRES-01 (runbook
fixed) folded into `PROBLEM_REGISTER_CONSOLIDATED.md`; RM-05
disposition updated to the filled Gate 5 evidence.
Dependency-register deltas vs §34.4: DEP-C-FIN-01 evidence
updated (perf measurement complete; candidate re-run remains);
DEP-C-FIN-03 map extended to five slots 0043–0047; ACT-04
(epoch-manager automation proof) advanced — automation
implemented + proven locally (§36), activation-phase proof
remains. Decisions for Uzair: RM-C-G5-01 adoption (V2 / V2+V4
move / buffers-criteria amendment), RM-C-G5-02 shape-B bound
amendment, D-CAND-03 singleton search visibility (B/E),
C2 reviewers (DEP-C-FIN-05), S1 dispatch (DEP-C-FIN-08),
next-batch push approval (G6-PUSH). Explicitly NOT decided
here: dictionary activation, hosted migrations,
publication/extraction activation, B53 adoption.
Hosted production untouched (revision 0021, extraction off,
zero publication approvals) — carried, not re-measured.
Integration accepted: no. Production ready: no.

## 38. Gate 5 perf/storage final + final-assembly verification + next-batch preservation record (2026-12-11, JI-PROMPT-2026-12-10)

Gate 5 perf/storage measurement (Workstream D, branch
`track-c/overnight-gate5perf` @ `f8acf8c`; full record
`gate5perf/GATE5_PERF_STORAGE_REPORT.md`, E handoff
`gate5perf/E_HANDOFF_GATE5.md`). Migrated schema 0033+0034,
disposable PG16+PG17 (ports 55551/55552), M18 integrated storage
at 125K/500K + EXPLAIN (ANALYZE, BUFFERS) query perf + app-side
re-measure. Hosted not measured; host contention labelled per
repetition (latency verdicts only from loadavg<1.5 repetitions;
rows/buffers contention-invariant).

Storage verdicts (measured): fixed one-dict 0.711 MiB / two-dict
0.719 MiB (≤8 PASS, both engines); marginal s(1) PASS at realized
densities — 163.84/161.48 B/job @5.916, 187.37/182.26 @W1 8.497
(125K), 148.28 @5.919 and 173.52/172.18 @8.492 (500K); packed
full-eligibility worst 193.92 (W1 125K, both engines) vs ceiling
200 and vs E's retained 189 B/job charge (+4.92; charge retained
until freeze calibration). Density-12.013 sensitivity corpus
FAILED: 215.22 PG16 / 216.01 PG17 (packed 232.46/233.24) —
RM-C-G5-03, fitted threshold ≈10.2 skills/job (slope 8.43);
binds only if real admitted-corpus density exceeds ≈10.2 (D-2
final authority, not yet measured on real corpus).
Displacement PASS every corpus × p∈{0,0.5,1} × regime × engine
(one- and two-dictionary fixed; packed full-eligibility also
all-pass). Churn/WAL/REINDEX/VACUUM workspace, epoch-publish WAL
(LSN-measured), dictionary-flip stale-mark + recompute-restore
measured at 125K+500K; E-R10 workload scripts delivered
(`gate5perf/e_workloads/`).

Perf verdicts: as-migrated `security_barrier` view path FAILS W1
rows/buffers (partial GIN unreachable — intarray `&&` not
leakproof; rare E=335: 126,698 rows/7,556 buffers vs ≤6,000/≤700)
— RM-C-G5-01 FAILED, criterion not relaxed. Measured V2
direct-table candidate generation passes all frozen rows criteria
both engines (rare 2,727/336), buffers still FAIL common classes
(7,517 vs ≤4,000); V4 narrow candidate table passes common
buffers (1,664), rare buffers 1,664 FAIL vs ≤700, storage
140.71 B/corpus-job copy price (move-net priced). Shape-B
bound-5,000 seq-overlap floor FAILs priced with bound sweep
(RM-C-G5-02). Latency verdicts partial (RM-C-G5-05); timeout
cancellation clean both engines (RM-C-G5-06, PERF-TIMEOUT PASS);
evidence limits labelled (RM-C-G5-07). Adoption decisions
(V2 / V2+V4 move / buffers-criteria amendment; shape-B bound;
F barrier question) escalated to Uzair/parent with measured
prices — Step 6 integration decisions, not taken here.
Acceptance matrix §4 PERF slots filled from this report at
final assembly (9 slots: 4 COMPLETE_LOCAL, 3 PARTIALLY_VERIFIED,
2 FAILED — PERF-MARGINAL per-corpus and PERF-CANDGEN).

Final-assembly verification (merged tree, disposable PG16 :55621
/ PG17 :55622, chain incl. 0036+0037; labels local-disposable
measured): offline canonical 1,913 passed / 1 skipped / 319
deselected / 0 failed; DB suites both engines — A canonical
265/265, B Gate 4 17/17, C sec 21/21, D m24res 16/16 (fresh DB
per segment; 0035+0036+0037 upgrade/downgrade-to-0034/re-upgrade
lifecycle asserted per migrated DB); Gate 3c harness 40/40;
M24 matrix 121/121; Gate 5 integration 41/41; candidate chain
46 steps to `0047_c_epoch_manager` PASS (structural + cycle
parity 0-diff) and candidate Gate 3c X1–X14 light 38/38, both
engines; Ruff clean (canonical scope skills+api; src+tests 43 =
pre-existing base count, zero new) and Mypy strict clean
(skills 33 files, api 9 files). Merge defects found and fixed
with regressions, no assertion weakened: (1) 0037 epoch-manager
SQL widened to the 0036 self-canonical predicate + candidate
view cluster columns (regression
`test_singleton_epoch_base_pg.py`); (2) Gate 4 harness mirror
view aligned to 0037 (`j.cluster_id` UndefinedColumnError);
(3) DB segment D isolates m24res PG proofs (shared-DB dict-11
epoch-state interference with s11_m24 retention proofs — each
suite passes alone; no test dropped); (4) Gate 5-int B head
extended with `0036_retry_after_quarantine` (B77 limiter code)
and PIN-01 updated to the V3.2 pin (§34.1). RM-C-G5I-03's
greenhouse-scale test passed in this run (quiet host); its
disposition stands — closure only on controlled-load integrated
evidence, bound unchanged.

Preservation record (presprep fold): next consolidated batch
prepared from the post-assembly HEAD with
`presprep/push_delta.py` (dry-run reproduction of the pending
`cbf5c510` payload was exact 147/147; D-PRES-01 runbook fix
applied — verify against the generated verify manifest, not the
cbf5c510 schema file). Remote read-back 2026-12-11 via
`call-read-tool list_commits`: `track-c/c7-gate3-entry` @
`257bd70b` — the `cbf5c510` push has NOT landed, so the batch
parent remains `257bd70b` and the batch is the regenerated
superset (cbf5c510 payload + §§35–38 assembly delta; the
superseded `dab53fe8`/`cbf5c510` packages must never be pushed).
Manifest SHA-256 and push counts are hash-bound in the package
doc (`C7_GATE3C_GATE5_PUSH_PACKAGE.md`, regenerated); push
requires Uzair's fresh-consent approval naming that manifest
hash — NOT pushed by this assembly. Hosted production untouched
(revision 0021, extraction off, zero publication approvals);
dictionary DO NOT ACTIVATE; Gate 4 activation DISABLED.
Integration accepted: no. Production ready: no. Next: Uzair
decisions (§37) → Step 6 candidate landing (0043–0047) with
DEP-C-FIN-01/02/03/08/09 re-proofs.
