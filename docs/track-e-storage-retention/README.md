# Track E — Storage Retention Documentation

Authoritative record for JI-PROMPT-2026-12-08-02 (database storage management
and dynamic job retention), preserved so the complete Track E work is
recoverable from GitHub alone. Code lives in `src/jobindex/db/retention.py`
and related modules; migrations `0025_storage_retention` and
`0026_fetch_run_deferred_overflow` in `migrations/versions/`; the running
checkpoint is `IMPLEMENTATION_CHECKPOINT.md` (§§40–48) and the permanent
problem register is `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`.

Status words (pass / fail / partial / estimated / not measured / blocked)
in these documents are evidence labels, not marketing. G5 trigger
finalization remains **partial** (pending Track C Gate 5 realized
measurements, Track B B37 staging verification, and the E-R01 re-proof);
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
| `06-decision-register.md` | **Decision register D-E-01…D-E-25** (U-6, DEP-E-S5, G7, E-R02, S11) |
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
| `30-g5-s11-consumption.md` | S11 measured set consumed; G5 criteria; E-R01 re-proof procedure |
| `31-va-approval-record.md` | VA delta-varint approved (D-E-27); freeze sequence |
| `32-g5-b37-consumption.md` | B37 staging bound consumed; freeze term 28.297 MiB (D-E-28) |
| `MANIFEST.txt` | Package manifest (path → git blob SHA); verify with `verify_tree.py` |

## Preservation history

Pushes #1–#7 on branch `ji-2026-12-08-02-storage-retention-e1` preserved
code, migrations, tests, checkpoint and register (push #6 @ `d585f250…`,
19/19 blobs verified). Push #8 (@ `366dcee4…`, 39/39 blobs verified)
added the narrative/evidence documents above, which previously existed
only in the Muse workspace. Push #9 syncs reports 30–32, the updated
decision register (D-E-26/27/28) and Phase 5 preparation, checkpoint
§§49–50, and the S11 admission re-base (233 B/job, marginal 5,598).
