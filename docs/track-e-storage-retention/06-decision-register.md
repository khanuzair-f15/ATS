# Track E — Consolidated Decision Register & Remaining Blockers

**Track:** E — Database Storage Management & Dynamic Job Retention
**Authoritative home:** this chat (`94ebb96b-f990-4e98-bccf-441724a32d21`), per Uzair's consolidation decision 2026-12-08 01:11 IST
**Prompt:** JI-PROMPT-2026-12-08-02 as amended (approved 2026-12-08 01:09 IST)
**Synthesis date:** 2026-12-08 (IST)
**Status words:** pass / fail / partial / estimated / not measured / blocked. A result keeps its word every time it appears.

This register synthesizes consolidation files 00–05 (hashes in §7), each read back before synthesis. Consolidation transferred the existing approval, corrections, decisions and evidence into this single home; it is **not** additional implementation authorization. No completed investigation was restarted and no approval was re-requested.

---

## 1. Verdict per question

| # | Question | Verdict | Evidence |
|---|---|---|---|
| Q1 | Is Track E the single authoritative storage home, with the duplicate superseded and history preserved? | **pass** | Chat `94ebb96b…` titled "Track E — Database Storage Management & Dynamic Job Retention" (read back); chat `ee70065d…` renamed "Superseded — Storage history (Track E authoritative)", its approval/S1-dispatch options superseded, nothing deleted (files 00, 05) |
| Q2 | Is the amended -02 approval transferred exactly, with no duplicate approval request? | **pass** | Approval of 2026-12-08 01:09 IST transferred verbatim in substance: Option A, -02 schema first, U-10a–e defaults, P2+U-09 bundle, safeguards 1–6 (file 01) |
| Q3 | Are safeguards S-1…S-6 incorporated into the operative prompt text? | **pass** | S7 incorporation complete and independently verified: review `3da0dd30…` (153 lines) carries S-1…S-6 in operative §6/§3 with B-final constants as calibration-gated design defaults (sizing **estimated**); §8 approval substance preserved; stale-wording grep clean. §5 items 1–7, 9 done; item 8 (pin record) waits on Gate 0 |
| Q4 | Is Gate 0 passed? | **pass** | Preservation `e715be2…` **pass**; operator `e17b5633…` **pass**; fresh S1 run **47900828363 pass** both legs (PG16 job 146914029370, PG17 job 146914029174; 247/247 twice per leg, 988 executions, 1,412 offline/leg, migration cycle PASS, log-level read-back); 2 Node-20 warnings dispositioned non-blocking; RM-19 **pass** by collection coverage with explicit at-pin confirmatory run coordinated E+C (individual log-line not measured in CI quiet mode); **shared baseline pin established: `e17b5633…`** (storage execution checkpoint `a20db532…`; E pin record file 09 completing in closeout) |
| Q5 | Is the storage evidence complete and traced to phases/gates? | **partial** | D2 evidence **pass** (22/22 files hashed); Phase 0 anatomy at 0024 **pass** (file 10, PG17 cycle pass); remaining gate evidence (W1–W17 Phase 2, batched timing Phase 1, real-`fetch_run` lifecycle Phase 2, λ/L, hosted quota accounting) **not measured** (file 04) |
| Q6 | Are cross-track dependencies with B (-01) and C (-05) registered with owners? | **pass** (registration); underlying items **partial/not measured** | DEP-E-M/I/S/P register complete (file 03); reservation record refreshed by S7 — cross-track register `fa2d9597…` records 0025 reserved-by-decision + explicit-revision lineage protocol, DEP-C-14 decided, DEP-E-04…08 added (R-1 executed); B Gate 1B, C D-2 bands, M18 realized handoff outstanding |
| Q7 | Has any implementation started? | **pass** (authorized, gated) | Phase 0 complete on branch `ji-2026-12-08-02-storage-retention` @ `547c495…` (local commits only, no push); Phase 1 (P2 + U-09) dispatched; no hosted change, no 0025 yet |
| Q8 | Are the superseded chat's preparation workstreams A–D accounted for? | **pass** (amended §8) | A, B, C, D all complete, verified by read-back, appended to file 05 (final SHA `bd71443d…`); nothing from `ee70065d…` remains in flight. A–D consumed, not re-dispatched (files 04, 05, §8) |

**Single next action:** Uzair dispatches fresh S1 (`s1-postgresql-verification.yml`, `workflow_dispatch`, `final-backend-integration` @ `e17b5633…`, collection 247) and sends the run ID/URL. Everything else in §4 sequences behind that.

---

## 2. Decision register

| ID | Decision | State | Owner / source | Evidence label |
|---|---|---|---|---|
| D-E-01 | Track E (`94ebb96b…`) is the single authoritative home; `ee70065d…` superseded history | Decided 01:11 IST | Uzair | pass |
| D-E-02 | JI-PROMPT-2026-12-08-02 as amended, **Option A** (R3+R4 disposable, P2 first, hosted adoption excluded) | Approved 01:09 IST | Uzair | pass (implementation gated) |
| D-E-03 | U-10a horizons: approved sources 90d / unapproved 30d | Accepted | Uzair (01:09) | pass |
| D-E-04 | U-10b: promotion +509 result-set change accepted **gated on W1–W17 rerun** | Accepted, gated | Uzair | partial — rerun not measured |
| D-E-05 | U-10c: tombstones 3 years, then field-shed (`description_hash`, dead `cluster_id`) | Accepted | Uzair | pass (decision); sizing estimated |
| D-E-06 | U-10d: quota-deferred postings are tombstone-only admissions (visible, auto-admitted later); multipliers hot 2× / warm 1× / cool 0.5× / dormant 0.25× | Accepted | Uzair | pass (decision) |
| D-E-07 | U-10e: queue/log retention 30d; `fetch_run` per stale-dependency rule (never flat age) | Accepted | Uzair | pass (decision) |
| D-E-08 | P2 bundled with U-09 maintenance rehearsal (one VACUUM FULL window) | Accepted | Uzair | pass (decision) |
| D-E-09 | Schema landing order: **-02 first** — 0025 = storage schema (tombstone kinds + S-1 accounting tables, one migration); -05 renumbers onto actual head and owns promotion→skill-recompute integration; -01 conditional schema takes next number only if Gate 1B requires it | Decided (correction 13) | Uzair | pass (decision); record refresh pending (DEP-E-M5) |
| D-E-10 | Safeguards S-1…S-6 binding: S-1 concurrency-safe admission accounting with in-flight reservations; S-2 dedicated tombstone sub-budget + pressure review; S-3 adaptive batch sizing by duration/lock telemetry; S-4 deferred reconsideration, admission only on re-presentation in a complete listing; S-5 `closed_evicted` vs `quota_deferred` kinds from day one; S-6 centralized migration/ingestion/push coordination | Approved as amendments | Uzair | pass — recorded in §8 and incorporated into operative §6/§3 by S7 (review `3da0dd30…`) |
| D-E-11 | 400 MiB database budget binding; triggers T-S1 320 MiB / T-S2 360 MiB; horizons/quota trigger-adjusted, re-measured on real inflow | Preserved | -04 investigation + -02 | pass (125K as-generated 435.56 MiB = **fail** against budget, measured) |
| D-E-12 | Admission Gate C: specified in -02, claim SQL changed once jointly with Track B, implemented only after B's limiter disposition | Decided | -02 correction 8 + B M11 | partial — B Gate 1B pending |
| D-E-13 | Interim skill reserve for E capacity statements: **174–182 B/job + 3–6 MiB fixed**, replacing 161 B/job until the realized M18 handoff — **superseded 2026-12-09 by D-E-22** (M18 measured set consumed; planning re-based) | Decided (Track C final approval) | Uzair / Track C | estimated (superseded) |
| D-E-14 | D-2 bands **Option A accepted by Uzair 2026-12-08 02:15 IST**: ceilings 7,900 / 8,400 / 7,300 / 11,200 (independent maxima), ≤200 B/job + ≤8 MiB fixed, 400 MiB binding; M18 final displacement = measured capacity difference (identical datasets/revisions/maintenance), stop-and-report on breach; corpus-shrink model governs over E's reserve/marginal estimator (bias disclosed) | C notice 02:28 IST; freeze §8; DEP-C-23 resolved | pass — U-2 closed; E trigger finalization still waits M18 + B Gate 2B |
| D-E-15 | Hosted adoption (hosted migrations, deletion, VACUUM FULL, extraction/publication activation) | Excluded from -02; separate future decision | Uzair + Track F | not measured (out of scope) |
| D-E-16 | S1 dispatch at `e17b5633…` | Dispatched by Uzair; run 47900828363 success both legs | Uzair | pass |
| D-E-17 | Safeguards design constants (workstream B): 0025 = 5 tables + 3 `fetch_run` counters, global 8-position lock ordering, NullPool-safe; S-1 serializer + reservation ledger with epochs (~3,624 B/new posting **estimated**; fail-closed on stale accounting >900s or drift >1 MiB — defers new postings, never blocks closures; cache-only Gate A rejected, ~173 MiB **estimated** overshoot); S-2 sub-budget 24 MiB soft / 40 MiB hard, five pressure bands, automatic responses = field-shedding + admission tightening only, hard cap pauses eviction, unexpired `closed_evicted` never deleted; S-3 controller init 50, bounds [25, 1000], 2s target, halve on contention, keyset cursor atomic per batch; S-4 deferred→admitted\|expired, re-presentation only, exactly-once via `job_origin_identity`; S-5 PK (source, external_id, kind) + kind CHECKs + 9 never-conflate queries; 41 named tests mapped to Phases 1–4 | Design complete; constants are calibration gates (re-derived at Phase 0/2 measurements) | Workstream B under approved S-1…S-6 | pass (design); constants estimated |
| D-E-18 | U-6 **resolved — Option A approved 2026-12-08 14:58 IST**: soft 24 MiB / hard 40 MiB frozen; early review at measured λ̂ ≥100/day; 3-year horizon stands; D field-shedding complementary; B/C rejected. Measured-cost hard-breach scenario λ≈115/day (not hosted traffic); growth monitoring + time-to-threshold projection binding; hard-cap pause preserved; unexpired `closed_evicted` never auto-deleted | Uzair decision 14:58 IST | pass |
| D-E-19 | **G7 resolved — Option 1 authorized by Uzair 2026-12-09**: P1 `change_event` capture-and-delete adopted as permanent policy (not hosted execution). Scope strictly eligible closed jobs past source-tiered horizon (90 d approved / 30 d unapproved, rechecked under lock); capture into `closed_evicted` tombstone + delete atomically with batch log/cursor; P2 unlink-and-retain unchanged. Accepted audit limits: per-field history, per-event `fetch_run` attribution, event sequence permanently lost for evicted jobs; aggregates survive until tombstone expiry/shed. Verbatim scope in `src/jobindex/db/README.md` | Uzair 2026-12-09; verification file 24 §4 | **pass** (measured: scope + atomicity tests; eviction/P2/rejoin 37 green) |
| D-E-20 | **E-R02 ratified (Uzair, 2026-12-09)**: denied new postings produce a durable deferred identity record where capacity permits; otherwise explicit exactly-once overflow accounting (durable per-run `fetch_run.deferred_overflow` — migration `0026_fetch_run_deferred_overflow` provisional; cumulative reservation-path counter; artifact coverage/physical limitation fields). Overflow never indexed/closure evidence; vanish-during-overflow counted but individually unrecoverable; coverage incomplete while overflow > 0 (visible); O(1) accounting; no double-count on retry/reclamation. Physical limitation: logical cap ≠ physical reclaim (DELETE/VACUUM = reusable space only; approved VACUUM FULL/REINDEX-class maintenance may be required; none authorized hosted) | Uzair 2026-12-09; file 24 §5 | **pass** — 8/8 safeguards measured (3 fixed) |
| D-E-21 | **Decision-4 closed (2026-12-09)**: Task 1 Gate C 23/23 PG16+PG17 vs preserved B14 `4bf5cd04` (deadlock delta 0, identity 4/4); Task 2 pollution 3 root causes fixed test-side, victims in-suite green incl. second consecutive run; Task 3 E-R01 residual closed (0 new rows per timeout wave; charge 1,451 B, capacity 28,906 — supersedes 930 B / 45,100); Task 4 G7 pass (D-E-19); Task 5 E-R02 ratified (D-E-20); Task 6 Phase 5 preparation (file 25). Post-integration proof at rebased HEAD: collection 391; PG17 affected 112/0; Gate C 23/23 both engines; PG16 full-suite result in file 24 §7. E overflow migration provisional — recommend slot immediately after 0025, B block +1, central allocation confirms. Push #6 manifest prepared, not pushed | Coordinator closeout; file 24 | **pass** (measured); G5/M18 partial, hosted quota + W1–W17 latency not measured, final chain + S1 pending Phase 5 |

| D-E-22 | **M18 measured set consumed (2026-12-09, C Gate 3a S1)**: fixed 16.727 MiB one-dictionary / 26.422 coexistence (simulated re-issue) — **breaches D-2 8 MiB, stop-and-report triggered**; s(1)=196.12–196.77 B/job measured at 6.03 skills/job (pass ≤200, corpus-conditional), W1-density projection ≈251 (**projection**, would fail); displacement @p=1 fail all ceilings. E re-base: planning 251 B/job (projection) + fixed 16.727/26.422 MiB measured (supersedes D-E-13 + C5 10.91/13.06); admission marginal 5,626; **E-R06 guard stays armed**, G5 partial. Decision table (file 27): **S11 artefact-residency (≈2.8 MiB; +2-epoch ≈1.25) is the only option passing all ceilings at p=1** (and barely under W1 projection with 2-epoch); S8-stack (≈7.87) passes fixed by 0.13 MiB but fails displacement p=1, feasible only with p≤0.5 coverage cap; S4 = amend ceilings (fixed ≥16.727/26.422, displacement ≥14,528). **Final displacement re-derivation pending Uzair's storage decision** + Gate 5 realized measurement + B staging physicals | C S1 report §8; file 27; checkpoint §47 | partial — measured inputs; **storage decision made 2026-12-09 (D-E-23)** |

| D-E-23 | **S11 + two-epoch weights retention APPROVED (Uzair 2026-12-09 18:07 IST, Decision 2)**: S11 artefact residency + weights retention reduced to two epochs selected; full matching coverage (p=1) remains the product target, **no automatic 50% coverage cap approved**. Limits unchanged: 400 MiB; fixed ≤8 MiB; marginal ≤200 B/job; D-2 ceilings 7,900/8,400/7,300/11,200; thresholds 320/360 MiB; tombstone 24/40 MiB. S11+2-epoch fixed ≈1.25 MiB is **estimated, not measured acceptance** (Gate 5 realized measurement decides, D-E-25). Artefact requirements: approved project infrastructure only (no new/paid hosting); immutable versioning; manifest hashes; integrity verification; reproducible builds; bounded runtime memory; fail-closed on missing/invalid artefacts. **Owed by C before permanent adoption:** verify 2-epoch retention breaks neither cursor validity, historical-epoch guarantees, rollback, reproducibility nor security; stop-and-report any incompatibility. E planning stays at §47 re-base until Gate 5; E-R06 guard armed | Uzair 2026-12-09; checkpoint §48; file 28 | pass (decision); implementation + realized measurement pending C |
| D-E-24 | **Staging concurrency envelope (Uzair 2026-12-09, Decision 3)**: max **3 concurrent staged boards** preferred envelope, subject to measured verification; limit **global** across overlapping dispatches/workers. B implements + verifies: byte-aware admission (not board-count only); boards >10,000 postings included; overlapping staging + drain-phase physical peaks verified; dormant/abandoned generations bounded across all sources; reservations bounded under retries/crashes/claim reclamation; fairness + eventual progress; no staging deletion outside B lifecycle contract. B30 20.77 MiB 3-board peak is **not a universal upper bound**. E ops items stand: index high-water growth + generation retention registered; bounded maintenance prepared (approved maintenance only); **no hosted REINDEX/VACUUM FULL authorized** | Uzair 2026-12-09; checkpoint §48; file 27 §7 | partial — envelope decided; B implementation/verification pending |
| D-E-25 | **G5 completion criteria (Uzair 2026-12-09, Decision 4)**: G5 remains **partial** until C's S11 implementation + Gate 5 realized measurements verify all eight: (1) fixed overhead normal + coexistence; (2) marginal B/job at realized density; (3) all four D-2 ceilings; (4) independent 200 B/job limit; (5) matching correctness/coverage/latency; (6) artefact loading/integrity/runtime costs; (7) integrated limiter+staging+retention storage; (8) global concurrency + aggregate dormant-generation bounds. **W1-density ≈251 B/job projection exceeds the independent 200 ceiling even where displacement passes — binding warning; realized >200 fails (4) regardless.** Any binding-ceiling failure → stop-and-report, no silent relaxation/coverage reduction. E re-proves **E-R01 reservation coverage** on final schema + realized inputs before any trigger freeze (file 25 §6.2) | Uzair 2026-12-09; checkpoint §48; file 25 §6 | partial — criteria fixed; Gate 5 set pending C |

Superseded (preserved as history, must not be used): pre-amendment -02 options; Option B (P2-only) and Option C (decisions-only); -05-first landing alternative; §6 conditional-0025 wording; 161 B/job as sole reserve basis; the earlier Track E draft; the 01:09 storage-home settlement in `ee70065d…`; S1 run 47836387341 as fresh-gate evidence (pass at `c9fe125…`, superseded for pin purposes).

---

## 3. Requirements preserved (trace summary, file 04)

- **P2** closed-job non-live occurrence pruning, batched, invariants measured pre-skills (**pass** measured; implementation **not measured**); P2 alone **fail** (401.58 MiB after reclaim).
- **R3** source-tiered eviction: closed-only eligibility, promotion ordering constraints as regression tests, batched 500–1,000/txn (to be replaced by S-3 adaptive rule at incorporation), tombstone lookup in the same change set as eviction.
- **R4** admission Gates A–B + size-cache + per-source quota with tombstone-only deferral; Gate C joint with Track B (D-E-12).
- **Corrections 1–13** each traced to a phase/gate, incl. correction 12 (real-`fetch_run` closure lifecycle, **not measured**) and correction 13 (landing-order allocation, D-E-09).
- **Rejected variants stay rejected:** canonical-only retention, stale-job eviction, stale-occurrence pruning, flat-age `fetch_run` pruning, closed-job age on `first_seen_at`/`posted_at`.

---

## 4. Exact remaining blockers (in dependency order)

### 4.1 Implementation-start blockers

1. ~~**Fresh S1 not dispatched/confirmed**~~ **pass** — run 47900828363 (#65), `workflow_dispatch` by Uzair at `e17b5633…`, conclusion success.
2. ~~**S1 PG16 leg verdict**~~ **pass** — job 146914029370: 247/247 twice (0 skipped/failures/errors), migration 0024_s7_coverage, log-level read-back.
3. ~~**S1 PG17 leg verdict**~~ **pass** — job 146914029174: 247/247 twice, migration 0024. Only annotations: 2 Node.js 20 deprecation warnings.
4. **RM-19 regression green at the pin** (G0-8, **pass**) — pass by collection coverage (regression `test_full_run_persists_normalized_jobs_and_evidence` inside the 247 green twice per leg; 988 executions, 1,412 offline/leg, migration cycle PASS); explicit at-pin run **pass** (Track C: node `tests/db/test_ingestion_generic.py::test_full_run_persists_normalized_jobs_and_evidence`, 1 passed in 3.52s, collection 247, disposable PG 16.15 @0024, pin-content byte-identity proven; evidence `3c193fce…` + raw log `389240c8…`, hashes verified); E harness read-back cross-check **running** (any discrepancy = hard stop). C pinned on this evidence; branch `track-c/resume-matching-05` created.
5. **Pin record** (G0-9, **pass**) — shared pin established `e17b5633…` (storage execution checkpoint `a20db532…` records Gate 0 PASS; Tracks A/B/C/D/F notified/recording in their registers); E pin record (file 09) completing in closeout with the RM-19 explicit result appended.
6. ~~**E Phase 0 gate**~~ **pass** (file 10, SHA `6fb94a93…`): worktree `repo-ji02-storage` branch HEAD `547c495…` (guard alignment blob = pin S1 blob; protected-set hardening `cded920`, DSN-guard tests 7/7; checkpoint §40). Anatomy at 0024: 125K as-generated **435.15 MiB** (D2 @0020 435.56 — conclusions carry; still **fail** vs 400 as-generated); marginal 3,400.0 B/job as-generated, 2,725.7 REINDEX-maintained (334.32 MiB @125K, **pass** vs 340 usable); capacity ~114,200 as-generated / ~150,300 REINDEX @400 MiB. Restatement: fixed-125K **458.9–462.9 MiB estimated** (supersedes C's 459.3–463.3 estimate; Phase 0 measured basis governs); displacement **7,322–8,542 D1-basis estimated** (reserve/marginal estimator; C's corpus-shrink model governs per D-2 Option A acceptance 02:15 IST — D1 ceiling 7,900; M18 measured capacity difference decides, stop-and-report on breach). PG17 explicit-revision cycle **pass**. Phase 1 unblocked.
7. **Phase 2 only — migration reservation record refresh** (DEP-E-M5, **pass**): cross-track register `fa2d9597…` records 0025 = -02 reserved-by-decision (`down_revision="0024_s7_coverage"`, explicit-revision lineage check at authoring). Record satisfied; 0025 authoring itself remains blocked on the Gate 0 pin. Does not block Phase 1 (P2 is schema-free).

Explicit non-blockers for E start: B Gate 1B selection, B Gate 3 operating point, C D-2 band acceptance, C V1/V6 launch gates, Tracks D/F items. P2 starts after Gate 0 + Phase 0 without waiting for any B or C gate.

### 4.2 Later-phase blockers

| Phase | Blocker | Owner | Status |
|---|---|---|---|
| Phase 2 | Tombstone lookup in same change set as eviction (DEP-E-I1) | E | not measured |
| Phase 2 | Closure lifecycle stale→closed→evict→repost with real `fetch_run` fixtures (correction 12) | E | not measured |
| Phase 2 claim | W1–W17 rerun for the +509 promotion change (D-E-04) | E | not measured |
| Phase 3 Gate C | B Gate 1B **approved** (Option 1A + safeguards; U-3 closed; limiter migration after 0025); Gate C blocked-on-B-Gate-2-code (claim-fencing + admission SQL joint review, DEP-E-I4/I5); B Gate 2B reports state MiB + jobs displaced at 8,000–10,000-tenant cardinalities (DEP-E-S5) | B + E | blocked |
| Phase 3 S-4 test | B enrichment follow-up contract (DEP-E-I6) | B | partial — B publishes draft contract at Gate 1B (task kind, eligibility/freshness incl. M26 triggers, per-source caps, claim-order fairness), finalized Gate 4 with conformance tests |
| Phase 4 | **Executed** (file 21, checkpoint §44): G1/G2/G3/G4/G6/G8/G9 pass, G5 partial (M18-blocked, E-R06 guard), G7 blocked (Uzair decision, packet 22), G10 prepared (collection 384 integrated; re-measure at Phase 5). E-R01 corrected+proven (marginal 5,519, coverage >1.2×); E-R02 bounded via record cap + overflow accounting (U-6 refinement ratification pending); E-R03 proven (339 frozen); E-R04 bounded (12+summary, O(1)); E-R05 hole fixed (persist-time claim validation; G2 23/23 PG16+PG17 vs C1 `0ec4497ed234`); E-R06 guard enforced. Skill-integrated cases still need C schema/M18 — not measured. B staged persistence (OP-A) sequences after E tombstone lookup per Gate C contract. **Decision-4 update (2026-12-09, D-E-21, file 24): G7 pass (D-E-19), E-R02 ratified (D-E-20), E-R01 residual closed (charge 1,451 B / capacity 28,906 supersede 930 / 45,100), pollution fixed, Gate C 23/23 vs preserved B14 `4bf5cd04`; Decision-4 closed. G5 remains the only partial gate** | B / C | partial — G5 blocked on M18 only |
| Trigger finalization | **M18 delivered + consumed 2026-12-09 (D-E-22, file 27)**: fixed 16.727/26.422 MiB measured breaches D-2 8 MiB → stop-and-report; planning re-based (251 B/job projection + measured fixed); E-R06 guard armed. **Storage decision made 2026-12-09: S11 + two-epoch (D-E-23)**; B staging physicals consumed (B30, file 27 §7). Freeze now waits: C S11 implementation + 2-epoch compatibility verification (D-E-23) → Gate 5 realized measurement vs D-E-25's eight criteria → B global ≤3-board byte-aware envelope verification (D-E-24) → E-R01 re-proof on final schema → file 25 §6.2 steps 2–7. DEP-E-S5 disposition accepted stands (limiter 9.28 MiB provisional, counted once vs decomposition); thresholds unchanged (400 / T-S1 320 / T-S2 360 / 24-40 / U-6 A / D-2 ceilings); -03 wave inflow/widths (D M9/M11) | C / B / D | partial — M18 consumed, S11+2-epoch approved (D-E-23); Gate 5 + B envelope pending |
| -03 connector waves | Each wave: one coverage data migration reserved at wave start against actual head (0025 first), explicit-revision PG16+PG17 verification; ingestion paths land after -02 lookup → -01 staged persistence → -05 hook; zero -03 edits to `db/ingestion.py`; new connectors feed E admission gates (quota-deferred → S-4 tombstones, never dropped) | D (U-4 approval pending) | partial — protocol recorded, implementation blocked on Uzair's -03 approval |
| Track F migrations M-F1/M-F2 | F Phase 2 (`JI-PROMPT-2026-12-08-06` proposed, pending Uzair approval) needs M-F1 publication + M-F2 hardening; numbers allocate in landing order after 0025 (provisional locally, renumbering re-verification mandatory); F consumes E's 0025 size signal (R-4), no parallel ops table | F | partial — registered for landing-order planning; no E action until F approval |
| Incremental preservation (Uzair directive 02:11 IST) | Push per verified milestone via Track A serialized queue; resume handoff file 12 maintained. E push #1 submitted (Phase 0, 4 files from `547c495`); E push #2 on Phase 1 verification (collection rise → cumulative guard operator patch); final Phase 5 gate = fresh S1 on integrated head | A queue | partial — #1 queued, landed SHA pending |
| Hosted adoption | Separate prompt: fresh 0021 backup, clone rehearsal at hosted scale, hosted quota accounting (WAL/backup counting), maintenance window | Uzair + F | not measured (excluded) |

### 4.3 Preparation blockers (authorized now, no Gate 0 needed)

- Superseded-chat workstreams: **A, B, C, D all landed and consumed** (§8); nothing from `ee70065d…` remains in flight. S7 incorporation consumed B's final design (D-E-17) and is complete (§5). Do not re-dispatch duplicates.
- Sibling-register pin recording: Track A **pass** (checkpoint §37 records Gate 0 PASS + pin; PERF-01…05 CLOSED at code/CI level, hosted not verified; PERF-06/07/08 OPEN under Track B — 07 = large-board persistence vs deadline, 08 = deferred-enrichment convergence, now registered IDs; closure report `fe53e5bb…`). §37 attributed commit landed locally as `4032085d…` (parent `42d1d16`, two doc files only, tree clean, no push; lead-verified via git log/show); E worktree bases on `4032085d`; checkpoint numbering §37 A / §38 C / §39 F draft, E entry takes next free at commit time. Track B **pass** (pin in `GATE0_PIN_2026-12-08.md`; ingestion order refined: -02 lookup → -01 staged persistence → -05 hook → -03; Gate C joint sequencing accepted; I6 draft at Gate 1B; S5 at Gate 2B; B Gate 1B inputs ready, selection pending Gate 1A benchmarks — numeric quota not measured 61/78, 17 NOT ACTIVATABLE, throughput estimated). Track F **pass** (pin recorded; DEP-A-01 closed, DEP-F-02/03 updated; supersession note `f3968a94…`; -04 no local migration, hosted pack extension gated on hosted-adoption decisions with quota measurement named; R-4 size-signal consumption recorded; F kill-switch F-KS-01…07 relevant to DEP-C-29). Track C **pass** (RM-19 explicit pass forwarded + hash-verified; pin recorded; branch `track-c/resume-matching-05` created, Gate 1 freeze starting; D-2 draft ceilings proposed for Uzair acceptance U-2: D1 7,700; marginal@400 9,300; @340-usable 7,800; REINDEX-maintained@340 12,300; ≤200 B/job + ≤8 MiB fixed — **estimated/proposed**, E capacity claims state this status until accepted; interim reserve stands until M18 Gate 5 handoff). All six track registers now record Gate 0 PASS + pin `e17b5633…`.
- **Disposable PG16 harness: pass** (workstream S8, file 07): D's binaries-absent finding superseded — PG 16.15 binaries were already restored by sibling tracks; fresh isolated cluster at `harness/pg16-fresh/` on **55436** (55433 occupied by Track F), loopback-only, protected-name count 0, probe create/drop clean, collection **pass** 247/0, left stopped with start/stop commands recorded. Existing data dirs and sibling clusters untouched. PG17 harness **pass** (S9, file 08, SHA `336d087c…`): fresh PG 17.12 cluster `harness/pg17-fresh/` on 55437, loopback-only, protected-name count 0, probe clean, collection 247/0 (version-independent label), left stopped; PG16 55436 + PG17 55437 side-by-side layout documented for Phase 2/4 parity.

---

## 5. Incorporation items (authorized preparation — completed by S7 except item 8)

From file 01 §6, in order. S7 completed items 1–7 and 9 (verified: review `3da0dd30…`, cross-track register `fa2d9597…`, checkpoint `cd220fb7…`; stale-wording grep clean; §8 approval substance preserved):

1. ~~Fold S-1 accounting design + tests into §6 Phase 3; accounting tables into Phase 2 schema scope.~~ **Done** (serializer + ledger + epochs, T-S1-01…10).
2. ~~Size the S-2 tombstone sub-budget; define pressure thresholds + review artifact; fold into §6 Phase 2/3.~~ **Done** (24/40 MiB design defaults, five bands, calibration-gated; U-6 flag).
3. ~~Replace fixed-batch wording (§3-6 / §6 Phases 1–2) with the S-3 adaptive rule, hard bounds and tests.~~ **Done** (controller [25,1000], commit-time cost).
4. ~~Fold S-4 triggers, re-presentation rule, expiry rule and tests into §6 Phase 3.~~ **Done** (re-presentation-only, exactly-once, T-S4-01…09).
5. ~~Add S-5 two-kind distinction (fields, invariants, horizons, separate counts/tests) to §6 Phase 2 schema scope.~~ **Done** (two-row model, kind PK/CHECKs, 9 never-conflate queries).
6. ~~Create/refresh the S-6 migration reservation record (0025 = -02), record the push-queue rule, reconcile the two stale §6 wordings (conditional 0025; 161 B/job basis).~~ **Done** (0025 reserved-by-decision; 161 retained as measured-delta basis).
7. ~~Reconcile review §1/§6 Phase 0/§7 with §8 Gate 0 status; correct the two stale storage-home lines (review §8; evidence checkpoint).~~ **Done**.
8. Record the pin once S1 reads back green (blockers 4.1.2–4.1.5). **Remaining — Gate 0 dependent.**
9. ~~Land/verify workstream A–D deliverables; append their status to file 05.~~ **Done** (§8): A–D verified and consumed; file 05 final at SHA `bd71443d…` (103 lines).

Incorporation changed no approved scope; it folded binding §8 amendments into the operative text. No re-approval was required or requested.

---

## 6. What this consolidation did not do

- Did not dispatch S1, push, create branches/worktrees/migrations, mutate any database, or touch hosted Supabase/Vercel.
- Did not re-run any storage experiment; all numbers keep the Track D2 labels (disposable PG 16.15, synthetic seed 20261128).
- Did not measure: direct new-vs-local full traversal, literal Vercel guard field value, S1 legs, RM-19 at pin, W1–W17, batched timing, real-`fetch_run` lifecycle, λ/L inflow, hosted quota accounting, B state-storage cost, realized skill B/job.
- Did not delete or alter the superseded chat's history; its transcript and evidence remain as historical record.

---

## 7. Artifacts (read back at synthesis)

| File | SHA-256 | Lines |
|---|---|---|
| `00-consolidation-map.md` | `91f42d52…` | 65 |
| `01-approval-transfer.md` | `b960c499…` | 172 |
| `02-gate0-coordination.md` | `e4ae4678…` | 229 |
| `03-crosstrack-dependencies.md` | `3e2fbad8…` | 133 |
| `04-evidence-requirements-trace.md` | `690b4745…` | 158 |
| `05-superseded-chat-handoff.md` | `01548cab…` | 65 |
| Amended -02 review (approval record §8; S7-incorporated, supersedes `b71b0408…`) | `3da0dd30…` | 153 |
| Cross-track dependency register (S7 R-1 refresh; supersedes `cab26071…`) | `fa2d9597…` | 109 |
| S8 harness restoration (file 07) | `f8fe903c…` | 126 |
| Track registry A–F | updated 2026-12-08 | — |

All under `workspace/goals/jobindex-q22-q23-cloud-experiments/files/track-e-consolidation-2026-12-08/` unless noted. This register (06) is updated when blockers 4.1.1–4.1.5 resolve or A–D deliverables land; status changes require cited evidence.

---

## 8. Amendment — workstreams A, C, D consumed (2026-12-08, after initial synthesis)

Supersession note: §1 Q8 and §4.3 originally recorded A–D as not landed (**blocked**). That reading is superseded for A, C and D by the verified deliverables below; B remains pending completion. Nothing else in §§1–7 changes except where this section adds blockers/constraints.

### 8.1 A — Gate 0 verification (`gate0/GATE0_VERIFICATION.md`, SHA `3d02f10f…`, 134 lines)

- Verdict **partial**, not passed — consistent with file 02; blocker unchanged (Uzair's S1 dispatch at `e17b5633…`).
- New **pass** evidence beyond file 02: DB collection re-measured **247/0 errors** at pin content (first run failed on venv identity resolving to old `repo/src` — failure recorded, pinned-PYTHONPATH run passes; identity continuity to pin content proven by empty diff over tests/db+migrations+src); migrations at pin **pass** (24 files, local 24/24 blobs = remote).
- Lineage **pass as accepted lineage**, with raw-graph fact: two terminal revisions (`0024_s7_coverage` + retired `0018_task_e_eligibility_flag`). Binding consequence: **0025 must use `down_revision="0024_s7_coverage"`** with explicit-revision upgrade/downgrade verification; bare `alembic upgrade head` is unsafe. Recorded into blocker 4.1.7's authoring prerequisites.
- Draft pin record **NOT ESTABLISHED**; prior `c9fe125…` green does not transfer (-06 code + 8 net new DB tests are CI-unmeasured; a red leg moves the pin candidate, Q1–Q6 re-verify).

### 8.2 C — Cross-track coordination (`coordination/CROSS_TRACK_COORDINATION.md`, SHA `da0ac865…`, 172 lines)

- 0025 contents fixed at table level: tombstone kinds + S-1 ledger + **size-cache/sub-budget state in the same single migration** (no second storage-schema claim; Track F monitoring consumes the signal, R-4).
- Ingestion order recorded: **-02 → -01 → -05 → -03**; promotion→skill-recompute owned by Track C. Correction to the register: **each -03 wave needs a coverage data migration** (previously understated as none); -04 needs no local migration.
- Capacity (**estimated**, 0020 basis; Phase 0 re-anatomy at 0024 governs): fixed-125K **459.3–463.3 MiB** on the corrected reserve; D1 displacement 4,844 reproduced (**pass**); corrected-reserve displacement 6,000–7,100 on D1 basis, 9,400–16,900 on maintained bases — all **estimated**, basis-labelled, never merged. D-2 bands remain the binding limits once accepted.
- Push queue serialized onto S1-green heads; one cumulative guard operator patch per cycle; checkpoint sections allocated from §37.
- Nine coordinator-resolvable conflicts R-1…R-9 (R-1 register refresh = blocker 4.1.7, owned by S7 incorporation) and six Uzair decisions U-1…U-6: U-1 S1 dispatch (blocker 4.1.1); U-2 D-2 bands (D-E-14); U-3 -01 Gate 1B mechanism; U-4 -03/-04 approvals (non-blockers for E); U-5 -05 Gate 6a push approval; U-6 horizon-shortening under tombstone pressure (report-only until adopted).

### 8.3 D — Codebase map (`codebase-map/CODEBASE_MAP.md`, SHA `eaa8e089…`, 271 lines)

- Touchpoints **pass** with file:line refs; D2 §3 claims all **pass** vs `15754f5…`. Gate C reuses the existing `retry_task`/`next_claim_at` deferral mechanism — no new task states. Tombstone lookup: one shared helper (`db/retention.py`) at both unknown-identity inserts; -02 footprint ~5 lines/path in the four-track `ingestion.py` collision.
- New Phase 0 prerequisites recorded: (i) harness restoration — **done for PG16** (S8 pass, file 07; fresh cluster 55436 left stopped; PG17 fresh cluster dispatched as S9); (ii) add `q26_deployment_125k` (+ `trackd2_*`) to the conftest protected-DSN set in the -02 change set, with explicit target-identity checks before any DELETE; (iii) S-3 measures **commit-time** deferred-trigger cost, tests use `db_session_commit` fixtures.
- W1–W17 **partial**: no single runnable suite exists. The Phase 2 gate must name benchmark-offline validators + `test_search.py` relevance suite on the frozen candidate; an S4 diagnostic dispatch needs its own approval (not authorized by -02). This sharpens D-E-04's rerun gate without changing it.
- Worktree plan recorded: `ji-2026-12-08-02-storage-retention` off `e17b5633…` after Gate 0. Repo re-verified clean at `42d1d16`.

### 8.4 B — Safeguards design (complete)

`safeguards/SAFEGUARDS_DESIGN.md` final: 1,184 lines, SHA `0eb9ea0f…` (supersedes the 737-line draft `ce101780…` recorded at first check). Design only; repo re-verified clean at `42d1d16`. Verdict **pass** as a design deliverable; its constants are **estimated** calibration gates, recorded as D-E-17/D-E-18 in §2. Highlights: single 0025 (5 tables + 3 `fetch_run` counters) with global 8-position lock ordering, NullPool-safe; S-1 singleton budget-state serializer + reservation ledger with epochs, fail-closed >900s stale / >1 MiB drift; S-2 24 MiB soft / 40 MiB hard with five pressure bands (soft ≈87,700 tombstones at measured 287 B/row, displacing ≈9,720 jobs at the measured REINDEX rate); S-3 batch controller [25, 1000], 2s target; S-4 exactly-once admission via `job_origin_identity`; S-5 kind PK + CHECKs + 9 never-conflate queries; 41 named tests mapped to Phases 1–4; §9 is the 0025 authoring checklist. Flags carried into Phase 2: `job_first_seen_guard` re-test; 3-year horizon unaffordable at λ ≥ 500/day (**estimated**) — the U-6 decision surfaces early via S-2 pressure bands, never silently. S7 incorporation consumes this final design (not the draft).

### 8.5 Updated artifact hashes

| File | SHA-256 | Lines |
|---|---|---|
| `05-superseded-chat-handoff.md` (appended A/C/D status) | `ab06fa99…` | 65+ |
| A `gate0/GATE0_VERIFICATION.md` | `3d02f10f…` | 134 |
| C `coordination/CROSS_TRACK_COORDINATION.md` | `da0ac865…` | 172 |
| D `codebase-map/CODEBASE_MAP.md` | `eaa8e089…` | 271 |
| B `safeguards/SAFEGUARDS_DESIGN.md` (final; draft `ce101780…` superseded) | `0eb9ea0f…` | 1,184 |
| `05-superseded-chat-handoff.md` (final, A–D closed out; Gate 0 PASS append) | `38f908a2…` | 103+ |
| Storage `EXECUTION_CHECKPOINT.md` (Gate 0 PASS + pin record) | `a20db532…` | — |

Evidence dir: `workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/`.
