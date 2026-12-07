# Preservation Checkpoint — Track C Resume Matching (JI-PROMPT-2026-12-08-05), 2026-12-08

Milestone 1 preservation record. Branch `track-c/resume-matching-05`, worktree `~/workspace/jobindex-q22/worktrees/track-c-resume-matching-05`. Push route (on Uzair approval): push-files CLI raw bytes → remote branch `track-c/resume-matching-05` only (never final-backend-integration/main); per-file blob equality hard stop; fresh-checkout verification after push; sync recorded in `.muse-github-snapshot-sync.json`. Coordinate via integration coordinator (main chat); re-verify remote HEAD at push time. **Sibling landings:** Track A -07 LANDED — remote branch `track-a/perf-closure-docs-2026-12-08` @ `e736244cd1c46cf570d9f66b848a501a354838b3`, 7/7 blobs verified (checkpoint blob 189ecd65…); §37 remotely preserved; final-backend-integration unchanged at e17b5633… (A used an isolated branch; integration remote HEAD did not advance) — C milestone 1 remote-HEAD verification base remains e17b5633…; §38's reference to committed §37 `4032085d…` is now backed by remote preservation. Track B1: remote branch `track-b/gate1b-b1-2026-12-08` @ `0ccba171…`, blobs verified. Integration `IMPLEMENTATION_CHECKPOINT.md`/master plan are A-owned — C's branch checkpoint copy is branch-local and must not overwrite integration copies.

## 1. Completed + verified (milestone 1 scope)

| Item | Evidence |
|---|---|
| Gate 0 PASS; shared pin `e17b5633cc5d720f7e91a4737274c40c62271520` | S1 run 47900828363 (#65) PG16+PG17 green, guard 247; RM-19 named test green at pin (C 1 passed 3.52s; E read-back 1 passed 5.83s, no discrepancy); checkpoint §38; goal hidden_files `track-c-gate0-gate1inputs-2026-12-08/t1-gate0/GATE0_PASS_RECORD.md` |
| Gate 1 freeze (W1–W5 integrated) | `GATE1_ARCHITECTURE_FREEZE.md` (this folder); W1–W5 evidence in goal hidden_files `track-c-gate0-gate1inputs-2026-12-08/` |
| V1 + matching ACCEPTED (2026-12-08 01:55–01:56 IST) | freeze §9/§5 verbatim + metric enforcement; commit 6098707 |
| D-2 revised package + Option A ACCEPTED (2026-12-08 02:15 IST) | `D2_REVISED_DECISION_PACKAGE_2026-12-08.md`; freeze §8; E inputs `track-e-consolidation-2026-12-08/10-phase0-anatomy.md` SHA-256 6fb94a93… |
| QF-01 P2 outcome recorded | freeze §12; M23 matrix §1.1a (goal hidden_files, SHA-256 8e89b015…); F evidence `integration/evidence/track-f-phase2-2026-12-08/ws-e-source-permission/`; commit 89f862b |
| Contract v1 frozen + supersession mapping | freeze §11; register DEP-C-15/16; D notified; commit a2333f6 |
| Cross-track register current | goal files `jobindex-cross-track-dependency-register-2026-12-08.md` |
| Skills package skeleton | `src/jobindex/skills/{__init__.py,README.md}` (committed 6098707) |

## 2. Workstream state

- **T0 (coordinator): complete** — acceptance recording, D-2 package, P2 record, contract reconciliation, this checkpoint.
- **T1 dictionary: in progress (unverified WIP)** — `data/skill_dictionary/`, `src/jobindex/skills/dictionary/`, `scripts/skills/`, `THIRD-PARTY-NOTICES.md` (untracked at milestone 1; preserved as labelled WIP commit after milestone 1; verified parts join a later milestone).
- **T2 extraction + harness: in progress (unverified WIP)** — `src/jobindex/skills/extraction/`, `tests/skills/` (lint fixes pending at last coordinator check).
- **T3 tests/prototypes: COMPLETE + VERIFIED — joins milestone 1** — `src/jobindex/skills/matching/` (cursor codec, NULLS LAST keyset, IDF idf1000_ln_v1, Shapes A/B, admission prototype), `tests/skills/matching/`, `plans/track-c-resume-matching/gate2-t3/`. Coordinator re-verified: 87 passed (offline), Ruff + Mypy strict clean; db suite 3 passed PG16.15 + 3 passed PG17.12 (T3 run). Shape A exact vs uncapped reference (all classes pass); Shape B: common/single/rare pass, **mixed10 FAIL (R@500 0.818, overlap 0.605), max200 FAIL (overlap 0.609)** — thresholds untouched, B conditional, A default. M21 re-measurement partial (contended cell; rows FAIL on LATERAL-unnest SQL form — Gate 4 adopts W1 plan form; times not measured; 200-skill unresolved; cancellation/cleanup PASS).
- Gate 3 schema design: not started (prerequisites §5).

## 3. Remaining tasks (priority order)

1. Milestone 1 push (awaiting Uzair approval of the package) → blob verification → sync record.
2. Complete T1–T3; integrate (dictionary artefact ↔ extractor seam, manifest-hash verification); verify (offline suite + Ruff/Mypy); milestone 2 package.
3. Gate 3 entry: migration reservation after E 0025 (explicit-revision lineage); schema implementation (freeze §1/§6 DDL); M24 PG16+17 provenance/concurrency proofs (3b) before ingestion integration (3c).
4. Gate 4: match API, M21 numerics on integrated corpus, Shape B re-proof, 200-skill resolution.
5. Gate 5: M18 measured displacement vs accepted ceilings; V1 on permitted real captures (as classes re-acknowledge); leakage oracle integrated.
6. Gate 6: handoff; V6 hosted (F U-06) + V1 launch gates.

## 4. Approved decisions (binding)

- Gate 1 partial acceptance Option 2 (01:55–01:56 IST): V1 thresholds (P≥0.85/R≥0.75; boilerplate P≥0.90 + per-source FP ≤0.10; negation ≥0.90; ambiguity P≥0.90/R≥0.70 per-token; multilingual P≥0.80/R≥0.60, EN-parity ≤15pp; support ≥30/class ≥20/language; κ<0.60 ⇒ not measured) + enforcement (denominators, Wilson CIs, zero-denominator ⇒ not measured, insufficient support never passes, fresh-eval-set rule); matching R@20≥0.95/R@100≥0.90/R@500≥0.85/overlap≥0.75 (single 0.802 passes; mixed10/max200 fail); sort_at DESC NULLS LAST; IDF idf1000_ln_v1; credits + coined skills; cursor per-session salt + domain-separated fingerprint; ≤2 global admission; median ≤500 ms / p95 ≤1,000 ms, 2 s timeout; extraction retryable/terminal states; V6 adaptive corpus; M18 measured-capacity-diff protocol.
- D-2 Option A (02:15 IST): ceilings 7,900 / 8,400 / 7,300 / 11,200 (independent maxima); 400 MiB binding, 340 usable, ≤200 B/job, ≤8 MiB fixed; corpus-shrink planning; Gate 5 measured difference final; stop-and-report on breach.
- Decisions D-1…D-8, M1–M26 (review doc `jobindex-resume-matching-implementation-review-2026-12-08.md`); landing order -02→-01→-05→-03; 0025 = E first.

## 5. Pending approvals / prerequisites

- Milestone 1 preservation push (this package) — Uzair.
- WIP push (Gate 2 partial) — explicit Uzair approval in package decision only.
- Track B Gate 1B notice (DEP-C-30); B Gate 3 derived reserve (DEP-C-32); B Gate 4 freshness + stability re-check (DEP-C-33).
- F clarification-brief sending (Uzair, F item); P4 dry-run execution (separate approval); QF-04/05/06 robots/Comeet policy (Uzair).
- Gate 6a-style approvals per future milestone; hosted steps (0022–0024, U-06 benchmark, activation) each separate.

## 6. Problem register state

RM-01…RM-19 dispositions maintained in review doc §/problem register (`RESUME_MATCHING_PROBLEM_REGISTER.csv`); RM-19 closed by verification at pin (fix f5531e5). Track B: PERF-06 (distributed limiter), PERF-07 (large-board persistence deadline), PERF-08 (deferred-enrichment convergence) OPEN — activation blockers, not C-code blockers. Known failures/unresolved: mixed10 overlap 0.604 + max200 0.659 FAIL vs 0.75 floor (W1 synthetic); mixed10 R@500 0.870 thin margin; 200-skill performance unresolved (W1 contended breach A 14.6 s / B 5.6 s); V1 real-description support insufficient ⇒ not measured (0 permitted classes; figma/boulevard `restricted_no_retain`); hosted performance not measured.

## 7. Cross-track dependencies (register is authoritative)

DEP-C-16…34 (contract v1 frozen; F re-acknowledgement 34 — P2 complete no flips). **Track B acknowledgement (2026-12-08):** D-2 Option A noted; DEP-C-33 confirmed (B Gate 4 publishes measured f with freshness freeze for C λ<S_skill(1−f) re-run); DEP-C-30 notice sends immediately on Uzair Gate 1B approval (selection presented); DEP-C-32 derived reserve at B Gate 3 Step 2 (measurement track running); **T3 admission prototype concurred** — DB-internal concurrency control (two advisory locks, zero storage), distinct from upstream limiter domains, no limiter state-budget consumption; B Gate 5 contract restatement carries the interface (skill-derivation detail fetches admit via B limiter domains + enrichment follow-up contract; ≤2 match-execution bound C-owned); T3 design proceeds on that basis (`gate2-t3/ADMISSION_DESIGN.md`). **Sibling landing: B1 preservation on remote branch `track-b/gate1b-b1-2026-12-08` @ `0ccba171…`, blobs verified.** DEP-D-06/10 (D consumes v1 declarations; -03 approved 01:59 IST, U-D6 C owns bands — now accepted); DEP-F-02/04 (V6 slots M-W1…M-W5; M23 acknowledgement + privilege re-proof); ingestion order -02→-01→-05→-03. Migration reservations: 0025 = E (`down_revision="0024_s7_coverage"`, reserved-by-decision); C next at Gate 3 entry onto actual head; explicit-revision lineage only (raw graph retains retired 0018 terminal; never bare `alembic upgrade head`); B conditional on Gate 1B; D one coverage migration per wave.

## 8. Exact SHAs

- Pin: `e17b5633cc5d720f7e91a4737274c40c62271520`; main: `58ba693eab9ca00247d7d00be57c3cf749f409ac` (untouched).
- Branch base (pin-tree-equal): `15754f5` + alignment `dc7ae80` (386 files tree-equal to pin; S1 guard blob 3351624a…).
- Branch commits: 7660340 (freeze draft + §38) → 240c40a (proposal-ready) → 0ef32fe (§38 pointer) → 6098707 (acceptance + D-2 package) → 89f862b (P2 record) → a2333f6 (v1 supersession) → milestone-1 commit (this checkpoint + acceptance record; SHA in package).
- Sibling landings: Track A -07 LANDED remote `track-a/perf-closure-docs-2026-12-08` @ `e736244cd1c46cf570d9f66b848a501a354838b3` (7/7 blobs; §37 `4032085d77e4a8b869b514025eaa901650c515d0` remotely preserved; final-backend-integration unchanged e17b5633…). Track B1 remote `track-b/gate1b-b1-2026-12-08` @ `0ccba171…` (blobs verified).

## 9. Tests + reproduction

- S1 run 47900828363: PG16+PG17, 247 DB tests ×2 passes/leg, head 0024 (CI evidence, Track A record f18d1e2a…).
- RM-19: `tests/db/test_ingestion_generic.py::test_full_run_persists_normalized_jobs_and_evidence` green at pin (disposable PG16.15 @0024).
- W1 M21 criteria: goal hidden_files `w1-m21-resource-bounds/` (rows/buffers criteria; times contention-inflated).
- Local: `~/workspace/jobindex-q22/venv/bin/python -m pytest -m "not db" -q` (offline); DB tests need `JOBINDEX_DATABASE_URL` (disposable only). Milestone 1 verification results in the package.
- Gate 2 commands: `pytest tests/skills/{dictionary,extraction,matching} -m "not db"` + Ruff/Mypy on `src/jobindex/skills` (run at integration).

## 10. Resume instructions (new session)

Read order: (1) this checkpoint; (2) freeze doc (status + §8/§9/§14); (3) D-2 package; (4) cross-track register (DEP-C rows + migration table); (5) checkpoint §38–§39 in `IMPLEMENTATION_CHECKPOINT.md`; (6) W1–W5 evidence (goal hidden_files). Branch/worktree above; venv `~/workspace/jobindex-q22/venv`. Do not redo: Gate 0, Gate 1 freeze/acceptance recording, D-2 recomputation, P2 recording, contract reconciliation. Next actions: §3 priority order. Boundaries: no push without per-milestone approval; no hosted mutation/activation/deployment/frontend/resume parsing; no real description retention without M23 permission (synthetic only until re-acknowledgement); mandatory skills @ponytail/@karpathy-guidelines/@supabase/@supabase_postgres_best_practices (all available); README in every new folder; explicit staging only.
