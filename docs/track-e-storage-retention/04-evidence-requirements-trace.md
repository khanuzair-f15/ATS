# Track E Consolidation S4 — Evidence Inventory & Requirements Trace

**Prompt traced:** JI-PROMPT-2026-12-08-02 as amended (Option A, -02 schema first), approved 2026-12-08 01:09 IST.
**Authoritative home:** Track E chat `94ebb96b` (single authoritative home for Database Storage Management & Dynamic Job Retention). Chat `ee70065d` is superseded history ("Superseded — Storage history (Track E authoritative)"); its evidence and approval record are preserved, not deleted. The storage-home lines in review §8 and in `EXECUTION_CHECKPOINT.md` stating the reverse are **superseded** by the 2026-12-08 01:11 IST consolidation directive.
**Method:** read-only inventory and trace only. No investigation or experiment was re-run. Every claim carries an evidence label: pass / fail / partial / estimated / not measured / blocked.
**Consolidation is not implementation authorization.** Implementation phases remain blocked until Gate 0 passes and the recorded approval is verified against the pinned baseline.

---

## 1. Evidence inventory (verified 2026-12-08)

### 1.1 Track D2 investigation evidence — pass (all present)

Directory: `~/workspace/jobindex-q22/integration/evidence/phase-h-preservation-2026-12-07/track-d/storage-retention/` — 22 files, all present.

| File | Bytes | SHA-256 |
|---|---:|---|
| STORAGE_RETENTION_REPORT.md | 30,550 | 276d8b199ca284b181130a41178e46428b9a9fe9e2be39ab57efcb2fca134e96 |
| anatomy.sql | 2,101 | 2a4619039ef20f2b06252148560dd68f4e4afc5244ec4055ebdd2cfcdafefbe1 |
| anatomy_jobindex_benchmark_disposable.txt | 5,459 | ac60edba4acd75536409cf208a341b85625ac6981e3ccf21c0ae87b9b2f11ca0 |
| anatomy_q26_deployment_125k.txt | 5,346 | da4c07d57c497fa69482e2c8d25faf3bc875a60f3a6518a83e2b46de77d85a4a |
| closure_view_def.txt | 384 | 4825b3cbefccd66aed7587d149c672026fb6375f8165d4d9bdd53582d8d9fdfe |
| exp_final_state.txt | 30 | 39dcd6b3a96d544d0adbf4ea71f19890fcca0768281bd64862194598a0f3a951 |
| exp_search_spotcheck.txt | 1,056 | 594c22bac8a8bfba56855367d3610fbcfa61dc48058ec2088bddcc43f641c29d |
| exp_stage0_baseline.sql | 2,334 | 903e595d112b0369315916125aa2d2c6bb82e981b9c8f75a04e2e18bd3ab0844 |
| exp_stage0_out.txt | 929 | 4deaac4b06b0daca3f03cffe8d8293c392d1dba16b0720bcb70a7ce39572200e |
| exp_stage0_out2.txt | 929 | 4deaac4b06b0daca3f03cffe8d8293c392d1dba16b0720bcb70a7ce39572200e |
| exp_stage1_out.txt | 1,120 | dfc67260035807c3c25d39fb8bc247027c9a10b50af774f078b32c128017f790 |
| exp_stage1_out2.txt | 1,120 | a490b7f5074635ac0e7d1d7d3b9957c4b89c5e4ee3d32e5ca649a0a4e2b6273f |
| exp_stage1_out3.txt | 1,133 | 16f0542696e98d2936f083b267d7c53936c461d33073e994a54f7595039ce915 |
| exp_stage1_p2_occ_prune.sql | 1,748 | 06cc5d7a97700164e0413893f51b47b171a477ce4331e45540219c0a3f3ba628 |
| exp_stage2_out.txt | 3,175 | c52df4e70ca430432429c58add07dfb59853f9b118ce0405c971cdac7090d970 |
| exp_stage2_out2.txt | 3,532 | 01bcb26d847db64b1fb799a44405e3f8dec951e67750f639340b32e3c38992c1 |
| exp_stage2_out3.txt | 2,036 | c36f90fbda3568a89202a69a5e2cc7f2129d650869dd9e941c989c3977eca3f1 |
| exp_stage2_p1_evict.sql | 6,169 | 4921c73beb86c837201bc12c5c987c4378f85cfae7d33443b5c43c19ccdfd7b3 |
| exp_stage3_out.txt | 2,009 | 43466709a88e3fbff487478c3571dfc52d95dd9a774deaa224f619da6072574b |
| exp_stage3_out2.txt | 1,382 | 9498ef416fb88a1507f8a73ee624fb7930c88a6bed97eeb6c9c4e9624a4eb233 |
| exp_stage3_reextract.sql | 3,662 | 48a59774aa05fd235cabde919082160addd608f247c3d7b45ce7c9034713160f |
| trigger_funcs.txt | 6,856 | d39607c14e2707eeae649824a70c454dac76490bc9c77cf9fa3a1aa0785300af |

Report basis (read, header + §1): disposable PostgreSQL 16.15, synthetic seed family 20261128, clone `trackd2_retention_exp` (TEMPLATE `q26_deployment_125k`, dropped after measurement); protected DBs byte-identical before/after; hosted untouched. 125K anatomy: 456,719,383 B = 435.56 MiB, 3,654 B/job avg, marginal 3,259.7 B/job measured.

### 1.2 Prompt, registry, checkpoint and Gate 0 evidence — pass (present, with two notes)

| Artifact | Bytes / lines | SHA-256 | Label |
|---|---:|---|---|
| `-02` review (amended, §8 approval record) `…/files/jobindex-storage-retention-review-2026-12-08.md` | 29,228 / 149 | b71b040832acb521a36753306cff7d59e6fe6d895c467396701526ef1b49026a | pass |
| Track registry `~/workspace/proactivity/track-e-2026-12-08/TRACK_REGISTRY_2026-12-08.md` | 4,328 | 2cc063952f9892b46cf4109ec1450f6dc5619d68afcc06b01a910170084eed9f | pass |
| Implementation checkpoint `~/workspace/jobindex-q22/repo-integration/IMPLEMENTATION_CHECKPOINT.md` (§35 line 1090, §36 line 1135) | 79,228 / 1,189 | fc564f16f12db0d3f3afa20103e899733d6d0bb7df296b1776246718c9ace00f | pass |
| I11 checkpoint `~/workspace/jobindex-q22/repo-integration/I11_CHECKPOINT.md` | 25,938 | 92816e12caf60887952fffec8dafb941c00de9c0fdba9353876e4e8e090e9d74 | pass |
| -06 handoff `…/evidence/perf-repair-2026-12-07/FINAL_HANDOFF_JI_PROMPT_2026_12_07_06.md` | 7,526 | e4b26b2ad26c50048bfb97b9b3164e5258f912ff2fbe1bd7e19393b84e0db3a8 | pass |
| Preservation result `…/evidence/perf-repair-2026-12-07/track-g/preservation_result.json` | 3,025 | fcc6e52b372cbe6bc758adf0ab3961146d4b7fdc382cf9b8fda71fea0e20f4e2 | pass |

Notes: (a) `preservation_result.json` lives under `track-g/`, not at the `perf-repair-2026-12-07/` root — **blocked** at the root path, **pass** at the actual path; its SHA-256 prefix `fcc6e52b…` matches the review §1 citation. (b) Review §1 cites "checkpoint §35 recheck" for hosted 152 jobs / rev 0021; §35 and §36 both exist in the implementation checkpoint (verified by heading search) — pass.

### 1.3 Post-approval schema-free workstream evidence — partial

Directory: `~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/` — exists, 2 files present; workstream deliverable subdirectories (`gate0/`, `safeguards/`, `coordination/`, `codebase-map/`, `phase*/`) named in the README are **not yet present** — not measured / blocked (workstreams A–D running, deliverables not landed at inventory time).

| File | Bytes | SHA-256 | Label |
|---|---:|---|---|
| EXECUTION_CHECKPOINT.md | 3,776 / 45 | 636f2105463fa408da7d4c89bf8dea4b9f1714ac5cf83e6d05ac82a4d026a493 | pass (read) |
| README.md | 1,399 | 3799b78e42d50480efd3b93ca1b62eb8de37881fff55668552df1c7dfaf2fccc | pass (read) |

Contents read and traced: Gate 0 table (preservation pass, operator commit `e17b5633…` pass, fresh S1 not measured, pin not measured), workstreams A–D running, P0–P5 blocked, decisions locked (schema order -02 first → 0025; U-10a–e; interim reserve 174–182 B/job + 3–6 MiB estimated). The checkpoint's "Storage execution home" line is superseded by the consolidation directive (see header).

### 1.4 Missing / blocked paths

- `gate0/GATE0_VERIFICATION.md`, `safeguards/SAFEGUARDS_DESIGN.md`, `coordination/CROSS_TRACK_COORDINATION.md`, `codebase-map/CODEBASE_MAP.md` under §1.3 — **blocked** (not present at inventory; workstreams running).
- No other cited evidence path was missing. Nothing was invented to fill a gap.

---

## 2. Requirements trace

Phases are review §6: **0** Baseline pin (gate) · **1** P2 + gate · **2** Tombstone + P1 · **3** Admission Gates A–B · **4** Verification gate · **5** Preservation gate. Pre-Gate-0 schema-free workstreams A–D (review §8 execution structure) are preparation only.

### 2.1 Core requirements

| # | Requirement | Source | Evidence label | Phase | Gate |
|---|---|---|---|---|---|
| R-1 | Binding 400 MiB database budget; triggers T-S1 320 MiB / T-S2 360 MiB (scheduler gate at 320/340/360) | -04 directive via review §1–§2, §6 Phase 3 | 125K 435.56 MiB **fail**; triggers **estimated** from measured clones | 0 (restate), 3 | Phase 3 admission gate; re-measurement at T-S1/T-S2 (correction 10) |
| R-2 | P2: closed-job non-live occurrence pruning, batched; invariants (visible-core unchanged, closure candidates unchanged, complete-set counts); reclaim decomposed DELETE vs VACUUM FULL | Review §2, §6 Phase 1; `exp_stage1_p2_occ_prune.sql` | −33.98 MiB **measured** → 401.58 MiB still **fail**; DELETE+plain VACUUM 0 B **measured**; batched per-batch timing **not measured** | 1 | Phase 1 P2 gate (own gate, correction 3); bundled with U-09 rehearsal per approval |
| R-3 | R3 source-tiered eviction: approved 90d / unapproved 30d; only closed jobs eligible (10.0% at 125K); stale (20.2%) never evicted/pruned | Review §2, §5 U-10a, §8 approval | eligibility shares **measured**; horizons approved defaults (policy, not a measurement) | 2 | Phase 2 gate (U-10a/b/c recorded — approved 2026-12-08) |
| R-4 | Promotion ordering constraints: materialize promotions before demoting; demote before promoting (immediate unique index); clear `merged_into_job_id` before deleting fully-evicted clusters; FK RESTRICT delete order | Review §2; `exp_stage2_p1_evict.sql` | **measured** procedure constraints | 2 | Encoded as regression tests, Phase 2 gate |
| R-5 | Batched eviction 500–1,000 rows/txn, bounded, resumable, quiet windows | Review §3 correction 6, §6 Phase 2 | unbatched 11,803-row DELETE 33.5 min **measured** (failure mode); batched timing **not measured** | 2 (+ S-3 adaptation) | Phase 2 gate; per-batch timing required |
| R-6 | R4 admission Gates A–B + ops size-cache (`pg_database_size` + per-relation, cached); tier deferral with batch-artifact reporting | Review §6 Phase 3 | **partial** (designed; hosted quota accounting **not measured**) | 3 | Phase 3 gate |
| R-7 | Per-source quota with tombstone-only deferral (never silently dropped); multipliers hot 2× / warm 1× / cool 0.5× / dormant 0.25× | Review §5 U-10d, §6 Phase 3, §8 approval | policy approved; behaviour **not measured** until Phase 3 tests | 3 | Auto-admission test (Phase 3), strengthened by S-4 |
| R-8 | Admission Gate C (claim-time deferral >360 MiB): specified here, implemented only after -01 limiter disposition | Review §3 correction 8, §6 Phase 3 | **blocked** on -01 disposition | 3 (spec) / post-3 (impl.) | Joint gate with Track B (-01); must not be implemented independently |
| R-9 | Tombstone: 287 B/row; 3-year horizon then field-shedding (`description_hash`, dead `cluster_id`) before full expiry; 500K ≈ 137 MiB | Review §2, §5 U-10c, correction 11 | 287 B/row **measured**; 137 MiB **estimated** | 2 (schema), 3 (pressure, S-2) | Phase 2 gate; S-2 sub-budget review |
| R-10 | Ingestion tombstone lookup in same change set as eviction; repost rejoins surviving cluster | Review correction 4; `exp_stage3_reextract.sql` | naive re-insert duplicate **measured**; tombstone-guided rejoin **measured** | 2 | Repost-rejoin tests, Phase 2 gate |
| R-11 | `fetch_run` retention: stale-dependency rule (latest complete success per source + every complete success newer than oldest retained `stale_since_at`); never flat age | Review correction 7, U-10e | rule **measured**-basis (code-proven stranding risk); lifecycle **not measured** end-to-end | 2 | Closure-lifecycle test with real `fetch_run` fixtures (correction 12) |
| R-12 | +509 visible result-set change from promotion: explicit acceptance + W1–W17 rerun; never "invisible cleanup" | Review §2, correction 5, U-10b | +509 (69,822 → 70,331 @125K) **measured**; W1–W17 equivalence **not measured** | 2 | U-10b accepted at approval, gated on W1–W17 rerun on frozen candidate |
| R-13 | Capacity stated with/without skill storage; interim reserve 174–182 B/job + 3–6 MiB fixed supersedes 161 B/job planning figure; both bases reported, never double-counted | Review correction 9; S-6; §8 approval | 161 B/job **measured** (-03 basis); 174–182 B/job + 3–6 MiB **estimated** (Track C M18) | 0 (restate), 4 | Phase 0 restatement; M18 realized measurement replaces estimate |
| R-14 | Hosted adoption excluded: no hosted migration/deletion/VACUUM FULL; separate prompt with backup + clone rehearsal + quota accounting | Review correction 2, §6 prohibitions | hosted 152 jobs rev 0021 **pass** (no urgency); quota accounting **not measured** | — (excluded) | Separate hosted-adoption prompt gate |

### 2.2 Mandatory corrections 1–13

| # | Correction (short) | Phase | Gate / trace status |
|---|---|---|---|
| 1 | Sequence after -06 baseline; pin post-operator SHA only after fresh S1 green; re-run anatomy at 0024 | 0 | Gate 0 — **partial**: preservation `e715be2…` pass, operator `e17b5633…` pass, S1 **not measured** |
| 2 | Disposable-only; hosted adoption separate | 0–5 (boundary) | Enforced by §6 prohibitions; hosted gate separate — pass (trace) |
| 3 | P2 first, own phase/gate | 1 | Phase 1 gate — pass (trace) |
| 4 | Tombstone lookup same change set as eviction | 2 | Repost-rejoin tests — pass (trace) |
| 5 | +509 gated on U-10b + W1–W17 | 2 | U-10b approved; W1–W17 **not measured** — partial |
| 6 | Batched bounded resumable eviction 500–1,000/txn | 2 | Per-batch timing **not measured** — partial; S-3 adds adaptation |
| 7 | `fetch_run` stale-dependency rule | 2 | Lifecycle test **not measured** — partial |
| 8 | Gate C joint with -01 | 3 spec | **blocked** on -01 disposition — partial by design |
| 9 | Reserve resume-matching storage explicitly | 0, 4 | Restatement with both bases (S-6) — pass (trace), values estimated |
| 10 | Trigger-adjusted horizons/quotas; λ/L replace examples | 0, 3 | λ/L **not measured** (hosted extraction never run) — partial |
| 11 | Tombstone own horizon + field-shedding | 2, 3 | S-2 sub-budget — pass (trace) |
| 12 | Closure-lifecycle test with real `fetch_run` fixtures is a P1 gate | 2 | **not measured** — partial (gate exists, evidence pending) |
| 13 | Migration numbers in landing order; shared ingestion sequenced | 0 (record), 2 (0025) | Landing order decided at approval: **-02 first → tombstone migration 0025** (single migration incl. S-5 kinds + S-1 accounting tables per S-6); -05 renumbers next and owns promotion→skill-recompute; -01 conditional on its Gate 1. Trace: pass. Ingestion sequence: -02 tombstone lookup → -01 persist-deadline → -05 extraction hook, each re-verified against landed contracts (Tracks B/C coordination) |

### 2.3 Approval safeguards S-1…S-6 (review §8, binding amendments)

| # | Safeguard | Phase | Gate / tests | Source of trace |
|---|---|---|---|---|
| S-1 | Concurrency-safe admission accounting: charge in-flight writes, atomic PostgreSQL reservation ledger/counter with expiry, fail closed on stale/unavailable accounting, reconcile vs measured sizes | 3 (accounting tables in 0025, Phase 2 schema) | Race, expiry, stale-fail-closed, drift tests | Review §8 text — pass |
| S-2 | Dedicated tombstone sub-budget inside 400 MiB (from 287 B/row); pressure triggers retention-review artifact; auto-responses limited to field-shedding + admission tightening; horizon shortening reported, never silent; unexpired `closed_evicted` never deleted to meet sub-budget without review | 2 (schema), 3 (pressure) | Sub-budget sizing in safeguards design (workstream B, **blocked** — deliverable not landed) | Review §8 text — pass (trace); sizing **not measured** |
| S-3 | Adaptive eviction batch sizing from measured duration + lock contention, hard bounds, halving/recovery, resumable cursor, per-batch telemetry | 2 | Adaptation under simulated search load, bound enforcement, resume tests | Review §8 text — pass |
| S-4 | Deferred-posting reconsideration: `quota_deferred` reconsidered on every later complete listing + quota-freeing events, oldest-first per-source fairness; **admission only on re-presentation in a complete listing** (tombstone alone never fabricates a job — descriptions transient); vanished deferred postings expire with no phantom job / no closure fabrication | 3 (kinds exist from Phase 2 schema per S-5) | Admitted-exactly-once on re-presentation; vanishes→expires cleanly; cross-source fairness | Review §8 text — pass. The re-presentation elaboration is in the review text itself, not MEMORY-only |
| S-5 | Tombstone kinds explicit from day one: `closed_evicted` (closure evidence kind/timestamp + `was_canonical` required; repost rejoins; 3-year horizon) vs `quota_deferred` (closure evidence forbidden; deferred reason/quota snapshot required; reconsideration queue; source-refresh-tied horizon); counts/horizons/pressure/tests separated even though quota deferral ships Phase 3 | 2 (0025 schema incl. kinds), 3 (deferral behaviour) | Kind-separation tests from Phase 2 | Review §8 text — pass. 0025 = -02 schema incl. kinds + accounting tables is stated in S-6 and the execution checkpoint; correction 13's "0025 only if first" is resolved by the approved -02-first landing order |
| S-6 | Centralized coordination: one migration reservation record; sequenced shared-ingestion change sets; single preservation-push queue with blob verification; S1 guard re-measured per push cycle; capacity interim reserve (174–182 B/job + 3–6 MiB, estimated) | 0–5 (all) | Reservation record (workstream C, **blocked** — deliverable not landed); Phase 5 preservation gate | Review §8 text — pass (trace); register artifact pending |

No safeguard trace rests solely on a MEMORY elaboration: S-4's re-presentation rule and S-5's kind distinction (including 0025 composition via S-6) are all present in review §8 text read for this trace.

---

## 3. Not-measured items implementation must measure

Each item is labelled **not measured** until the named phase produces read-back evidence. None may be reported as pass from investigation evidence alone.

| Item | Why it is open | Must be measured in |
|---|---|---|
| Batched eviction per-batch timing (500–1,000/txn) + S-3 adaptation under concurrent search load | Investigation measured only the unbatched 33.5-min failure mode | Phase 2 |
| Closure lifecycle stale→closed→evict→repost with real `fetch_run` fixtures | Synthetic dataset had empty fetch runs | Phase 2 (correction 12 gate) |
| W1–W17 equivalence rerun on frozen candidate (incl. +509 effect) | Promotion effect measured; validator equivalence not run | Phase 2 |
| Hosted quota accounting (WAL/backups counted against 400 MiB?) | Hosted Supabase accounting never checked | Hosted-adoption prompt (prerequisite); Phase 0/4 must not claim it |
| Inflow λ and lifetime L (equilibrium λ·(L+R)) | Hosted extraction has never run; worked examples are estimates | Phase 0 restatement + first real extraction batches (correction 10) |
| Storage anatomy at revision 0024 on pinned baseline (B/job restatement) | Investigation measured rev 0019/0020 datasets | Phase 0 |
| Fresh S1 PG16/17 at post-operator SHA `e17b5633…` (Gate 0 pin) | S1 dispatch outstanding (Uzair UI action) | Gate 0 — blocks all implementation phases |
| Direct new-vs-local full traversal for `e715be2…` preservation | GitHub MCP 429; equality derived from changed-set + blob + base evidence | Recorded as not measured; derived equality stands, traversal remains open |
| S-1 accounting behaviour under concurrency; S-2 sub-budget sizing; S-4 reconsideration behaviour | Safeguards approved as design obligations; no implementation evidence yet | Phases 2–3 tests |
| Workstream A–D deliverables (Gate 0 verification, safeguards design, coordination register, codebase map) | Subdirectories not present at inventory | Pre-Gate-0 preparation; required before phase plans finalize |

---

## 4. Trace completeness verdict

**Partial.**

- Every core requirement (R-1…R-14), every mandatory correction (1–13) and every safeguard (S-1…S-6) traces to a named §6 phase and a gate — no requirement lacks a phase/gate assignment.
- The trace is partial, not pass, because gate evidence is outstanding by design: Gate 0 is partial (S1 not measured, pin not established), W1–W17 / batched timing / closure lifecycle / λ/L / hosted quota accounting are not measured, Gate C is blocked on the -01 disposition, and the A–D preparation deliverables have not landed.
- Evidence inventory: pass for the Track D2 set (22/22 files, hashes above), the -02 review, registry, checkpoints and preservation result; partial for the post-approval workstream directory (2 files present, deliverable subdirectories blocked).
- Approval status preserved exactly: -02 Option A approved 2026-12-08 01:09 IST with U-10a–e defaults, -02 schema first (0025), P2 bundled with U-09, S-1…S-6 binding; hosted adoption and all §6 prohibitions remain in force. This consolidation transfers authority to Track E (`94ebb96b`) and supersedes duplicate approval options in `ee70065d` without deleting its history; it adds no implementation authorization.

**Exact remaining blockers (from this trace):** (1) Gate 0 — fresh S1 PG16/17 green at `e17b5633…` and recorded pin; (2) workstream A–D deliverables landing; (3) -01 limiter disposition for Gate C; (4) Phase 0 anatomy re-run at 0024 before any sizing is treated as current.
