# Track E — Storage Retention Documentation

Authoritative record for JI-PROMPT-2026-12-08-02 (database storage management
and dynamic job retention), preserved so the complete Track E work is
recoverable from GitHub alone. Code lives in `src/jobindex/db/retention.py`
and related modules; migrations `0025_storage_retention` and
`0026_fetch_run_deferred_overflow` in `migrations/versions/`; the running
checkpoint is `IMPLEMENTATION_CHECKPOINT.md` (§§40–57) and the permanent
problem register is `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`.

Status words (pass / fail / partial / estimated / not measured / blocked)
in these documents are evidence labels, not marketing. G5 trigger
finalization remains **partial** (VA criteria 2+4 pass and E-R01
re-proof pass with correction #2, both disposable/Gate-5-conditioned;
pending: Uzair change_event policy decision at planning capacity
55,655, E-R08 integrated verification, E-R10, Gate 5 realized density);
no document here claims integration or production readiness.

## Index — document → gate / decision

| Document | Covers |
|---|---|
| `storage-retention-review-ji-prompt-2026-12-08-02.md` | Approved -02 prompt review: safeguards S-1…S-6, phases 0–4, U-10 defaults |
| `safeguards-design.md` | Binding design: 0025 schema, lock ordering, 41 named tests, constants |
| `cross-track-dependency-register.md` | DEP-E dependencies across Tracks B/C/D/F |
| `00-consolidation-map.md` | Track E consolidation map (single authoritative home) |
| `01-approval-transfer.md` | Uzair approval of -02 (Option A, -02 lands first) |
| `02-gate0-coordination.md` | Gate 0 coordination (pin `e17b5633…`) |
| `03-crosstrack-dependencies.md` | Cross-track dependency summary |
| `04-evidence-requirements-trace.md` | Evidence trace (D2 investigation, 22/22 files) |
| `05-superseded-chat-handoff.md` | Superseded-chat handoff record |
| `06-decision-register.md` | **Decision register D-E-01…D-E-35** (U-6, DEP-E-S5, G7, E-R02, S11/VA, E-R08, capacity correction, B55 refresh, Gate-3a consumption, safeguards + policy review) |
| `07-harness-restoration.md` | PG16 disposable harness (port 55436) |
| `08-pg17-harness.md` | PG17 disposable harness (port 55437) |
| `09-gate0-pin-record.md` | Gate 0 PASS pin record |
| `10-phase0-anatomy.md` | Phase 0: 125K anatomy (435.15 MiB as-generated — fail vs 400 MiB) |
| `11-phase1-p2.md` | Phase 1: S-3 controller + P2 pruning, U-09 rehearsal |
| `12-resume-handoff.md` | **Resume checkpoint** — continuation instructions without chat history |
| `13-phase2-0025.md` | Phase 2: migration 0025, P1 eviction, W1–W17 (+509 accepted) |
| `13a-w1-0025.md` … `13d-w5-w117.md` | Phase 2 workstream records |
| `14-phase3-gates-ab.md` | Phase 3 Gates A–B: S-1/S-4/S-2, measured constants |
| `15-gatec-joint-review.md` | Gate C joint review with Track B — PASS WITH CHANGES |
| `16-e5-baseline-failures.md` | 36 baseline failures proven pre-existing (NO_PROXY artifact) |
| `17-e23-pg1617-verification.md` | PG16/PG17 verification of frozen Phase 2 tree |
| `18-e4-pressure-audit.md` | S-2 pressure audit (F1–F3, closed in Phase 3) |
| `19-e6-deadlock-test-design.md` | Gate C deadlock/fencing test design (X1–X8, C1–C10) |
| `20-e7-phase4-gates.md` | Phase 4 gate sequencing G1–G10 |
| `21-phase4-gates.md` | Phase 4 results; E-R01…E-R06 |
| `22-g7-change-event-authorization-packet.md` | G7 packet; Option 1 authorized 2026-12-09 |
| `23-b14-deadlock-rerun.md` | B14 deadlock re-verification — pass |
| `24-decision4-verification.md` | Decision-4: 23/23 matrix, pollution fixes, G7 PASS, E-R02 |
| `25-phase5-preparation.md` | Phase 5 / integration preparation |
| `26-remaining-findings.md` | E-R07 fix, migration recommendation, G5 inputs |
| `27-g5-m18-consumption.md` | M18 measured set + B30 staging physicals; S11 recommendation |
| `28-decisions-2-5-execution.md` | S11+2-epoch approval record; E-R07 PG17 pass |
| `29-documentation-preservation.md` | This preservation package: inventory + recoverability test |
| `30-g5-s11-consumption.md` | G5 S11 measured consumption; criteria 1/3/5/6 pass, 2/4 partial pre-VA |
| `31-va-approval-record.md` | VA delta-varint approval record (D-E-27) |
| `32-g5-b37-consumption.md` | B37 bounded staging term 28.297 MiB consumed into G5 |
| `33-er08-er09-er10.md` | E-R08/09/10 registration; E-R09 capacity reconciliation (105,219) |
| `34-va-final-consumption-er01.md` | VA final consumption (G5 criteria 2+4 pass, Gate 5 condition); E-R01 re-proof pass with correction #2; capacity planning posture 55,655 (§54 m_event) |
| `35-er08-storage-aware-lone-cap.md` | E-R08 Option (a): storage-aware lone-board admission, E side verified (D-E-30) |
| `36-change-event-maintenance.md` | Retained change_event measured (m_event central 2,143 B/job) + maintenance feasibility (D-E-32); §3.3 prefix-index term (D-E-33); §3.4 Gate-3a marginals → 54,741 planning (D-E-34) |
| `37-push10-preparation.md` | Push #10 consolidated batch: inventory, classification, manifest, approval-ready summary (prepared, not pushed) |
| `38-refresh-lone-footprint.md` | refresh_lone_footprint (B55 cadence resolution, verified PG16+PG17) + prefix-index term recompute (D-E-33) |
| `39-gate3a-storage-consumption.md` | G5 Gate-3a storage consumption: C migrated-schema set, capacity 54,741, charge 189 retained as headroom (D-E-34) |
| `40-safeguards-policy-review.md` | §§55–56 acceptance; refresh/reconcile clock separation, epoch-reset conservation, combined-operations ledger (verified PG16+PG17); change-event policy review priced (analysis only) (D-E-35) |
| `41-push11-preparation.md` | Push #11 consolidated batch (§§55–57): inventory, manifest, approval-ready summary (§7 addendum includes §57) |
| `42-change-event-optimization.md` | E2 (§58): consumer audit, policy comparison measured both engines, lossless index diet 0027 implemented (−12.1%), E-R11 fixed |
| `43-push13-consolidated-preparation.md` | Push #13 consolidated preparation (push #12 + §58, 103 files, manifest `b05aa758…`) — superseded by file 47 |
| `44-resident-semantics.md` | §59: B64 defect -09 — resident excludes staging bytes (counted once via charges), legacy fail-closed, B64 measurements as E-R10 inputs |
| `45-suset-mirror.md` | §60: B73 SUSET mirror — `deadlock_timeout` SETs removed, 40P01 classified, verified non-superuser PG16+PG17 |
| `46-final-overnight-report.md` | Final overnight report (JI-TRACK-E-2026-12-10 §20 A–G): verdict IMPLEMENTATION COMPLETE / INTEGRATION PENDING |
| `47-push13-refresh.md` | Push #13 refresh (§§58–60, 116 files): supersedes `b05aa758…`; frozen-ready, no card issued |
| `MANIFEST.txt` | Package manifest (path → git blob SHA); verify with `verify_tree.py` |

## Preservation history

Pushes #1–#9 on branch `ji-2026-12-08-02-storage-retention-e1` preserved
code, migrations, tests, checkpoint and register (push #6 @ `d585f250…`,
19/19 blobs; push #8 @ `366dcee4…`, 39/39 docs; push #9 @ `c3da2222…`,
12/12 — all verified). This package adds the narrative/evidence documents
above, which previously existed only in the Muse workspace. Push #10
(§§51–54 milestones) is prepared in file 37, approval pending.
