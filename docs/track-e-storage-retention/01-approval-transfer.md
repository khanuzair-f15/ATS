# Track E Consolidation S1 — Approval & Safeguards Transfer

**Date:** 2026-12-08 (IST)
**Authoritative home:** Track E chat `94ebb96b-f990-4e98-bccf-441724a32d21`, titled "Track E — Database Storage Management & Dynamic Job Retention" (per Uzair, 2026-12-08 01:11 IST; title verified by chat listing 2026-12-08)
**Source approval:** chat `ee70065d-5742-40e9-a9ba-eabf4b0ca516`, user message `aa02dddc-8725-4d96-a345-6851c10f22ad`, 2026-12-08 01:09 IST
**Source review:** `~/workspace/goals/jobindex-q22-q23-cloud-experiments/files/jobindex-storage-retention-review-2026-12-08.md` (amended text, including §8 approval record)
**Scope of this file:** transfer and verification only. No investigation restarted, no approval re-requested, no implementation performed. Consolidation is not additional implementation authorization.

**Status words:** pass, fail, partial, estimated, not measured, blocked.

---

## 1. Approval scope (verbatim in substance)

Uzair's approval message of 2026-12-08 01:09 IST states, in full substance:

> Approve JI-PROMPT-2026-12-08-02 as amended, Option A, with the -02 storage schema landing first.
>
> Accept the recommended U-10a–e defaults and bundle P2 with U-09 maintenance rehearsal.
>
> Incorporate these additional mandatory safeguards:
>
> 1. Concurrency-safe storage admission accounting for in-flight writes and storage growth.
> 2. A dedicated dynamic tombstone storage budget and pressure-based retention review.
> 3. Adaptive eviction batch sizing based on measured transaction duration and lock contention.
> 4. Verified deferred-posting reconsideration and eventual admission.
> 5. Explicit distinction between quota-deferred and closed/evicted tombstones.
> 6. Centralized coordination of migration numbering, shared ingestion changes and preservation pushes across all tracks.
>
> All existing mandatory corrections, documentation requirements, skill invocations and authorization boundaries remain binding.
>
> Use parallel subagents for independent workstreams. Do not block unrelated authorized tasks unnecessarily.
>
> Gate 0 remains mandatory. No implementation begins until the post-operator SHA is pinned and fresh S1 PostgreSQL 16/17 gates pass.
>
> Hosted adoption, hosted database mutations, extraction activation, frontend implementation and production deployment remain prohibited.
>
> Proceed autonomously within the approved scope after Gate 0 passes.

Transferred approval elements:

| Element | Approved value | Status |
|---|---|---|
| Prompt | JI-PROMPT-2026-12-08-02 **as amended** (amended review text, incl. mandatory correction 13) | pass (approval recorded) |
| Scope option | **Option A** — R3+R4 implemented and verified on disposable PG16 only, P2 gated first, hosted adoption excluded (review §5) | pass |
| Schema landing order | **-02 storage schema lands first** (takes the next revision after 0024; -05 renumbers; -01 takes a number only if its mechanism needs schema) | pass |
| U-10a–e | Recommended defaults accepted (values in §3 below) | pass |
| P2 sequencing | **P2 bundled with the U-09 maintenance rehearsal** | pass |
| Additional safeguards | Six mandatory safeguards S-1…S-6 (verified in §2 below) | partial (see §2) |
| Corrections 1–13, documentation, skill invocations, authorization boundaries | Remain binding | pass |
| Execution mode | Parallel subagents for independent workstreams; unrelated authorized tasks not blocked unnecessarily; autonomous execution inside scope after Gate 0 | pass |

The approval message accepted the U-10a–e defaults by reference; the accepted values themselves are those recorded in review §5 and restated in review §8.

---

## 2. The six additional mandatory safeguards — incorporation verification

Verification method: each safeguard was checked against the amended review file as read on 2026-12-08. Review §8 ("Additional mandatory safeguards (S-1…S-6, binding amendments)") records all six in expanded form. However, review §6 (the operative prompt phases) and §3 (mandatory corrections 1–13) still carry pre-safeguard wording: none of the six is yet folded into the §6 phase text. Incorporation is therefore **partial** for every safeguard — binding and recorded in §8, not yet incorporated into the operative prompt phases. No incorporation beyond what was read is claimed.

### S-1. Concurrency-safe admission accounting for in-flight writes/growth — **partial**

- Present in review §8 (S-1): charge in-flight writes (admitted-but-not-yet-persisted and persisted-but-not-yet-reflected bytes); serialize admission decisions atomically in PostgreSQL (reservation ledger / atomic counter with expiry for dead workers); fail closed (defer, never admit) when accounting state is unavailable or stale beyond its bound; reconcile the ledger against measured relation sizes with drift reported; storage-owned accounting tables land inside the -02 schema (see S-6). Tests named: concurrent-admission race, reservation expiry, stale-accounting fail-closed, reconciliation drift.
- Pre-existing partial coverage: §3 correction 8 (Gate C designed jointly with the limiter track) and §6 Phase 3 (size-cache job, scheduler budget gate, per-source quota). Neither contains a reservation ledger, in-flight charging, or fail-closed-on-stale-accounting rule.
- Remaining incorporation: fold S-1 accounting design + its four tests into §6 Phase 3 (and the accounting tables into the Phase 2 schema scope per S-6).

### S-2. Dedicated dynamic tombstone budget + pressure-based retention review — **partial**

- Present in review §8 (S-2): measured tombstone sub-budget inside the 400 MiB (sized in the safeguards design from the 287 B/row measured cost); pressure thresholds trigger a retention review artifact; pre-approved automatic responses limited to field-shedding (`description_hash`, dead `cluster_id`) and admission-side tightening; shortening approved horizons (90d/30d) under pressure is reported with measured evidence before adoption, never applied silently; unexpired `closed_evicted` tombstones are never deleted to meet the sub-budget without that review.
- Pre-existing partial coverage: §3 correction 11 (tombstone horizon, field-shedding before expiry) and §3 correction 10 (trigger-adjusted horizons at T-S1 320 MiB / T-S2 360 MiB). Neither defines a dedicated tombstone sub-budget or a pressure-based retention review.
- Remaining incorporation: size the sub-budget in the safeguards design, define pressure thresholds and the review artifact, and fold both into §6 Phase 2/3 text.

### S-3. Adaptive eviction batch sizing by measured txn duration/lock contention — **partial**

- Present in review §8 (S-3): batch size adapts from measured per-batch transaction duration and lock contention (wait events / lock queues), within hard bounds, halving under contention and recovering slowly on clean batches, with a resumable cursor and per-batch telemetry recorded; the unbatched 33.5-minute delete remains the measured failure mode replaced. Tests named: adaptation under simulated concurrent search load, bound enforcement, resume-after-interruption.
- Pre-existing partial coverage: §3 correction 6 (fixed batches of 500–1,000 rows/txn, per-batch timing measured) and §6 Phase 1 (per-batch timing) / Phase 2 (batched eviction). Adaptive sizing is not in §3 or §6.
- Remaining incorporation: replace the fixed-batch wording in §3 correction 6 / §6 Phases 1–2 with the adaptive rule, its hard bounds, and its three tests.

### S-4. Verified deferred-posting reconsideration & eventual admission — **partial**

- Present in review §8 (S-4): `quota_deferred` identities are reconsidered on every later complete listing for their source and on quota-freeing events, oldest-first within per-source fairness; admission requires re-presentation in a complete listing (a tombstone alone never fabricates a job row — descriptions are transient); a deferred posting that vanishes upstream expires by its own horizon with no phantom job and no closure fabrication. Tests named: deferred → quota frees → admitted exactly once on re-presentation; deferred → vanishes → expires cleanly; cross-source fairness.
- Pre-existing partial coverage: §5 U-10d (tombstone-only admissions, visible, auto-admitted later), §4 recommendation (emit deferred-source and quota-deferred lists in every batch artifact), §6 Phase 3 ("auto-admission test"). Reconsideration triggers, fairness ordering, the re-presentation rule, and clean expiry are not in §6.
- Remaining incorporation: fold the reconsideration triggers, re-presentation rule, expiry rule, and three tests into §6 Phase 3.

### S-5. Explicit quota-deferred vs closed/evicted tombstone distinction — **partial**

- Present in review §8 (S-5): the schema distinguishes `closed_evicted` (was a job; closure evidence kind/timestamp and `was_canonical` required; repost rejoins its cluster; 3-year horizon) from `quota_deferred` (never a job; closure evidence forbidden; deferred reason/quota snapshot required; reconsideration queue; source-refresh-tied horizon); counts, horizons, pressure handling and tests treat the kinds separately from day one, even though quota deferral ships in Phase 3.
- Pre-existing partial coverage: §3 correction 4 (ingestion tombstone lookup on repost) and §5 U-10d (quota-deferred postings become tombstone-only admissions). The two-kind schema distinction is not in §3 or §6; §6 Phase 2 speaks of a single tombstone migration without kinds.
- Remaining incorporation: add the two-kind distinction (fields, invariants, horizons, separate counts/tests) to §6 Phase 2 schema scope, so the kinds exist from day one as S-5 requires.

### S-6. Centralized migration/ingestion/preservation-push coordination — **partial**

- Present in review §8 (S-6): one migration reservation record governs numbering (0025 = -02 storage schema, including tombstone kinds and storage-owned accounting tables in a single migration; -05 renumbers to the next revision and owns promotion→skill-recompute integration; -01 takes a number only if its Gate 1 mechanism needs schema; -03/-04 schema needs reserve through the same record); shared ingestion changes land as sequenced change sets (-02 tombstone lookup, -01 persist-deadline work, -05 extraction hook, -03 connector paths), each re-verified against the contracts landed before it; preservation pushes form a single queue (one consolidated snapshot per track onto the actual remote head, blob verification, own checkpoint section; DB-test collection changes re-measure the S1 guard through the operator-patch route once per push cycle); capacity restatement uses the Track C corrected interim reserve (174–182 B/job + 3–6 MiB fixed, **estimated**) in place of the superseded 161 B/job planning figure until the M18 realized measurement lands, with 161 B/job remaining the measured -03 basis reported alongside, never double-counted.
- Pre-existing partial coverage: §3 correction 13 (landing-order allocation, ingestion sequencing) and §6 Phase 0 (record landing order) / Phase 5 (one consolidated push). The central reservation record, the single push queue, and the corrected capacity reserve are not in §3/§6. Two §6 wordings are stale relative to the approval: Phase 2's conditional "0025 only if this schema lands first" (the -02-first decision resolves it: 0025 = -02 schema) and Phase 0's "with and without 161 B/job" restatement basis (superseded as the interim reserve by S-6's 174–182 B/job + 3–6 MiB, estimated; 161 B/job stays as the measured basis reported alongside).
- Remaining incorporation: create the migration reservation record, record the push-queue rule, and reconcile the two stale §6 wordings above.

---

### 2A. MEMORY elaborations — provenance verification

MEMORY.md's -02 registry entry elaborates the safeguards as S-1…S-6 with specifics. Each elaboration was verified against (i) the approval message text, (ii) the amended review file, and (iii) post-approval incorporation in chat `ee70065d…` and the evidence directory `~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/`. Provenance tiers matter: the approval message states each safeguard in one line; the expanded specifics are binding amendments recorded in review §8 after approval. An elaboration present in review §8 is therefore **verified as a binding approval-time amendment**, but it is not verbatim approval-message text and is not labelled as such.

| MEMORY elaboration | In approval message? | In amended review? | In evidence dir / ee chat? | Verdict |
|---|---|---|---|---|
| S-1 concurrency-safe admission accounting with in-flight reservations | One line: "Concurrency-safe storage admission accounting for in-flight writes and storage growth" | **Yes** — §8 S-1: charge in-flight writes; reservation ledger / atomic counter with expiry; fail closed on stale accounting; reconciliation drift; four tests | Evidence checkpoint: P3 includes "S-1 accounting"; decisions record storage-owned accounting tables (S-1/S-6); workstream B (safeguards design) marked running, deliverable `safeguards/SAFEGUARDS_DESIGN.md` **not present** in the evidence dir as read (only `README.md` + `EXECUTION_CHECKPOINT.md` present) | pass (recorded in review §8); design incorporation **not measured** |
| S-2 dedicated tombstone sub-budget + pressure review | One line: "A dedicated dynamic tombstone storage budget and pressure-based retention review" | **Yes** — §8 S-2: measured sub-budget inside 400 MiB from 287 B/row; pressure thresholds trigger a retention review artifact; automatic responses limited to field-shedding + admission tightening; horizon shortening reported before adoption; unexpired `closed_evicted` never deleted for the sub-budget without review | Evidence checkpoint: covered by workstream B (running); no S-2 design file present as read | pass (recorded in review §8); sub-budget sizing **not measured** |
| S-3 adaptive batch sizing by duration/lock telemetry | One line: "Adaptive eviction batch sizing based on measured transaction duration and lock contention" | **Yes** — §8 S-3: adapts from per-batch duration + lock contention (wait events / lock queues), hard bounds, halving under contention, slow recovery, resumable cursor, per-batch telemetry; three tests | Evidence checkpoint: workstream B running; no S-3 design file present as read | pass (recorded in review §8); design incorporation **not measured** |
| S-4 deferred reconsideration with admission only on re-presentation in a complete listing | One line: "Verified deferred-posting reconsideration and eventual admission" | **Yes** — §8 S-4: reconsidered on every later complete listing + quota-freeing events, oldest-first per-source fairness; admission requires re-presentation in a complete listing (tombstone alone never fabricates a job row); vanishes upstream → expires cleanly; three tests | Evidence checkpoint: workstream B running; no S-4 design file present as read | pass (recorded in review §8); design incorporation **not measured** |
| S-5 `closed_evicted` vs `quota_deferred` kinds distinct from day one | One line: "Explicit distinction between quota-deferred and closed/evicted tombstones" | **Yes** — §8 S-5: kinds distinguished with fields/invariants/horizons, treated separately "from day one" even though quota deferral ships in Phase 3 | Evidence checkpoint decisions: "tombstone kinds S-5" inside migration 0025; P2 row "Tombstone migration 0025" | pass (recorded in review §8 + evidence checkpoint); schema incorporation **not measured** (blocked on Gate 0) |
| S-6 centralized migration/ingestion/push coordination | One line: "Centralized coordination of migration numbering, shared ingestion changes and preservation pushes across all tracks" | **Yes** — §8 S-6: one migration reservation record; sequenced ingestion change sets; single preservation-push queue; S1 guard re-measurement once per push cycle | Evidence checkpoint: workstream C (coordination + reservation + capacity restatement) running; deliverable `coordination/CROSS_TRACK_COORDINATION.md` **not present** as read | pass (recorded in review §8); reservation record **not measured** |
| Tombstone migration 0025 incl. tombstone kinds + storage accounting tables | Not stated (approval says "-02 storage schema landing first" + safeguards 5–6) | **Yes** — §8 S-6: "0025 = -02 storage schema, including tombstone kinds and storage-owned accounting tables in a single migration"; §8 S-5: "The 0025 schema distinguishes…"; §8 S-1: accounting tables land inside the -02 schema. Derived from correction 13 + the approved -02-first order | Evidence checkpoint decisions + P2 row state 0025 explicitly | pass as a binding §8 elaboration derived from the approval; **not verbatim approval text** |
| Capacity interim reserve 174–182 B/job + 3–6 MiB fixed (estimated) | Not stated | **Yes** — §8 S-6: Track C corrected interim reserve (174–182 B/job + 3–6 MiB fixed, estimated) replaces the 161 B/job planning figure until the M18 realized measurement; 161 B/job remains the measured -03 basis reported alongside, never double-counted | Evidence checkpoint decisions repeat the reserve verbatim (estimated, Track C M18) | pass as a binding §8 elaboration; figure itself **estimated** |

**Recorded-in-memory check:** no MEMORY elaboration was found that is absent from review §8 — every S-1…S-6 specific, the 0025 composition, and the capacity reserve in MEMORY.md maps to review §8 text read directly. Accordingly, none is labelled "recorded-in-memory only." What remains unverified is downstream incorporation: the evidence directory as read contains only `README.md` and `EXECUTION_CHECKPOINT.md`; the workstream A–D deliverables it lists (`gate0/`, `safeguards/`, `coordination/`, `codebase-map/`) are **not present**, so safeguards design, coordination register, and Gate 0 verification deliverables are **not measured** from the evidence dir. Chat `ee70065d…` as read contains no post-approval assistant incorporation beyond the approval turn itself; the §8 record in the review file is the post-approval incorporation.

---

## 3. U-10a–e accepted values (exactly as in review §5)

| ID | Decision | Accepted value (recommended default, approved 2026-12-08 01:09 IST) |
|---|---|---|
| U-10a | Closed-job horizon | **90d / 30d** (approved sources 90d; unapproved 30d) |
| U-10b | Accept promotion changing result sets (+509 @125K synthetic, measured), subject to W1–W17 rerun | **Accept, gated on rerun** |
| U-10c | Tombstone retention | **3 years, then field-shed** |
| U-10d | Per-source quota base + tier multipliers; quota-deferred postings become tombstone-only admissions (visible, auto-admitted later) | **Confirm tombstone-only; multipliers hot 2× / warm 1× / cool 0.5× / dormant 0.25×** |
| U-10e | Ops retention: queue/log 30d; `fetch_run` per stale-dependency rule | **Confirm** |
| Sequencing | P2 bundled with U-09 maintenance window, or standalone | **Bundle** (P2 bundled with U-09 maintenance rehearsal) |
| Schema landing order (correction 13) | Which track's schema lands first after 0024 | **-02 first** (-05 renumbers and owns the promotion→skill-recompute integration; -01 takes a number only if its mechanism needs one; P2 needs no migration) |

---

## 4. Binding boundaries transferred

- **Gate 0 is mandatory — partial, not passed.** No implementation begins until the post-operator SHA is pinned and fresh S1 PostgreSQL 16/17 gates pass. Review §8 records the Gate 0 status at approval: post-operator SHA `e17b5633cc5d720f7e91a4737274c40c62271520` verified **pass** (direct child of `e715be2…`, exactly one workflow file, S1 blob `3351624a…`, guard 247, `main` untouched, zero Vercel deployments proven from Vercel records; remote HEAD re-read at approval); fresh S1 PG16/17 at `e17b5633…` **not measured** (S1 triggers on `main` pushes/PRs and `workflow_dispatch` only, so the operator push did not auto-run it; dispatch is Uzair's UI action per the operator instructions, tracked by the operator-S1 watch). No implementation code begins until S1 reads back green on both legs and the pin is recorded. Schema-free preparation (Gate 0 verification, safeguards design, cross-track coordination, codebase mapping) proceeds in parallel. (Gate 0 status is transferred as recorded in review §8; independent Gate 0 verification is a separate Track E workstream, not re-measured here.)
- **Prohibited** (approval message + review §6): hosted adoption; hosted database mutations; hosted migrations or deletions; VACUUM FULL on hosted; extraction or publication activation; frontend implementation; production deployment; main-branch changes or PRs; paid infrastructure; stale-job eviction or stale-occurrence pruning; canonical-only retention; flat-age `fetch_run` pruning; treating quota-deferred postings as silently dropped. Hosted adoption remains a separate prompt.
- **Preserved invariants** (review §6): disposable PostgreSQL 16 only for implementation; deny-by-default publication; exact search semantics except the gated U-10b change; NullPool / pre-ping ON / retries 0; Vercel + Supabase exclusivity; "incomplete extraction closes nothing"; fail-closed destructive steps with explicit disposable-DB identity checks; 400 MiB database budget binding; P2 first as its own gated phase; R3 retention + R4 admission control as the approved target.
- **Mandatory skills:** @ponytail, @karpathy-guidelines, @supabase, @supabase_postgres_best_practices invoked before implementation; any unavailable skill reported explicitly; skills never expand scope.
- **Autonomy:** execution proceeds autonomously inside the approved scope after Gate 0 passes; interrupt only for out-of-scope blockers. Parallel subagents run independent workstreams; unrelated authorized work is not blocked unnecessarily.
- **Consolidation boundary:** making Track E (`94ebb96b…`) the single authoritative home (2026-12-08 01:11 IST) transfers the approval record and decision register; it is **not** additional implementation authorization, and it does not change the Gate 0 requirement, the prohibitions above, or any approved value.

---

## 5. Superseded items (preserved as history only)

- **Pre-amendment approval options** (first option set in chat `ee70065d…`): superseded by the amended options before any approval; no approval was taken under the pre-amendment text (review header, §8).
- **Option B** (P2-only narrowing) and **Option C** (decisions only, no code): superseded by the 01:09 approval of Option A; retained in review §5 as history.
- **Hold** option: superseded by the 01:09 approval.
- **-05-first schema landing alternative**: superseded by the approved -02-first landing order; retained in review §5 (correction 13 row) as the recorded alternative.
- **Review §8 storage-home sentence** ("execution lives in this chat… the separate Track E chat is label-only"): superseded 2026-12-08 01:11 IST by Uzair's consolidation instruction making Track E (`94ebb96b…`) the single authoritative home. The approval substance in §8 is preserved exactly; only the home assignment changed. Verified 2026-12-08: chat `ee70065d…` is renamed **"Superseded — Storage history (Track E authoritative)"**, its approval options superseded, history/evidence preserved; chat `94ebb96b…` is titled "Track E — Database Storage Management & Dynamic Job Retention". The evidence checkpoint's "Storage execution home: this chat (ee70065d); the 94ebb96b Track E chat is label-only" line carries the same superseded settlement and is stale in the same way (see incorporation item 7).
- **Review §6 Phase 2 conditional numbering** ("0025 only if this schema lands first"): superseded by the -02-first decision (0025 = -02 storage schema, per S-6).
- **161 B/job as the sole capacity-reserve basis** (§6 Phase 0 wording): superseded as the interim reserve by S-6 (174–182 B/job + 3–6 MiB fixed, estimated, until the M18 realized measurement); 161 B/job remains the measured -03 basis, reported alongside, never double-counted.
- **Earlier Track E draft**: superseded by the amended JI-PROMPT-2026-12-08-02 (per the 01:11 consolidation instruction).

---

## 6. Approval status verdict

- **Approval: pass** — JI-PROMPT-2026-12-08-02 is **approved as amended** (Option A, -02 schema landing first, U-10a–e defaults accepted, P2 bundled with U-09, safeguards S-1…S-6 binding), recorded 2026-12-08 01:09 IST and transferred to Track E (`94ebb96b…`) as the single authoritative home on 2026-12-08 01:11 IST. No duplicate approval is to be requested.
- **Implementation: blocked** — Gate 0 is **partial, not passed**: post-operator SHA `e17b5633…` is recorded verified pass in review §8, but fresh S1 PG16/17 at that SHA is **not measured** and the pin is not yet recorded. Implementation phases 1–5 do not begin until S1 reads back green on both legs and the pin is recorded. Authorized preparation (schema-free: Gate 0 verification, safeguards design, cross-track coordination, codebase mapping) continues.
- **Safeguard incorporation into the operative prompt text: partial** — S-1…S-6 are recorded as binding amendments in review §8 but are not yet folded into review §6 phases or §3 corrections.

### Exact incorporation items remaining (authorized preparation, before implementation)

1. Fold S-1 (reservation-ledger admission accounting, in-flight charging, fail-closed on stale accounting, reconciliation drift, four named tests) into §6 Phase 3; add the storage-owned accounting tables to the Phase 2 schema scope.
2. Size the S-2 tombstone sub-budget (from 287 B/row measured), define pressure thresholds and the retention review artifact, and fold into §6 Phase 2/3.
3. Replace fixed-batch wording (§3 correction 6; §6 Phases 1–2) with S-3 adaptive batch sizing, hard bounds, resumable cursor, per-batch telemetry, and its three tests.
4. Fold S-4 reconsideration triggers, oldest-first per-source fairness, the re-presentation admission rule, clean expiry, and its three tests into §6 Phase 3.
5. Add the S-5 two-kind tombstone distinction (`closed_evicted` vs `quota_deferred`: fields, invariants, horizons, separate counts/tests) to §6 Phase 2 schema scope.
6. Create the S-6 migration reservation record (0025 = -02 schema incl. tombstone kinds + accounting tables in one migration; -05 renumbers; -01 conditional; -03/-04 reserve through the same record), record the single preservation-push queue rule, and reconcile the two stale §6 wordings (Phase 2 conditional 0025; Phase 0 161 B/job restatement basis → S-6 interim reserve 174–182 B/job + 3–6 MiB, estimated, with 161 B/job reported alongside).
7. Reconcile review §1 Gate 0 row, §6 Phase 0, and §7 with §8's recorded status (operator patch landed at `e17b5633…`, pass; remaining blocker is S1 dispatch + green readback + pin recording — the patch itself is no longer outstanding), and update the §8 storage-home sentence to name Track E (`94ebb96b…`) as the authoritative home per the 01:11 consolidation. Apply the same home correction to the evidence checkpoint's stale "Storage execution home" line (`EXECUTION_CHECKPOINT.md`, decisions section).
8. Record the Gate 0 pin in Track E once fresh S1 PG16/17 read back green at `e17b5633…` (or its verified successor); until then implementation remains blocked and only schema-free preparation proceeds.
9. Land and verify the schema-free workstream deliverables the evidence checkpoint lists as running — `gate0/GATE0_VERIFICATION.md`, `safeguards/SAFEGUARDS_DESIGN.md` (S-1…S-5 design + test obligations, incl. the S-2 sub-budget sizing), `coordination/CROSS_TRACK_COORDINATION.md` (S-6 reservation record + capacity restatement), `codebase-map/CODEBASE_MAP.md` — none present in the evidence dir as read on 2026-12-08 (**not measured**); items 1–6 above are discharged through these deliverables plus the §6 fold-in, not by the §8 record alone.
