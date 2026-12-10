# Track E consolidation map — 2026-12-08

**Authoritative home:** Track E chat `94ebb96b-f990-4e98-bccf-441724a32d21`
("Track E — Database Storage Management & Dynamic Job Retention"), per
Uzair's consolidation decision 2026-12-08 01:11 IST.

**Superseded home:** chat `ee70065d-5742-40e9-a9ba-eabf4b0ca516`, renamed
"Superseded — Storage history (Track E authoritative)". Its history and
evidence are preserved; its approval options are superseded and must not
be used. Consolidation is not additional implementation authorization.

**Transferred approval (preserved exactly):** JI-PROMPT-2026-12-08-02 as
amended, Option A, -02 storage schema landing first; U-10a–e recommended
defaults accepted; P2 bundled with U-09 maintenance rehearsal; safeguards
1–6 incorporated as binding amendments (concurrency-safe admission
accounting; dynamic tombstone budget; adaptive eviction batch sizing;
verified deferred-posting reconsideration; quota-deferred vs
closed/evicted tombstone distinction; centralized migration/ingestion/
preservation-push coordination). Approved by Uzair 2026-12-08 01:09 IST
in the superseded chat; amended -02 supersedes the earlier Track E draft.
No duplicate approval will be requested.

## File ownership (parallel workstreams)

| File | Owner | Depends on |
|---|---|---|
| `00-consolidation-map.md` (this file) | Track E lead | — |
| `01-approval-transfer.md` | Subagent S1 | superseded-chat approval record + amended review |
| `02-gate0-coordination.md` | Subagent S2 | Track A / Track C Gate 0 records |
| `03-crosstrack-dependencies.md` | Subagent S3 | Track B -01 / Track C -05 records, correction 13 |
| `04-evidence-requirements-trace.md` | Subagent S4 | Track D2 evidence inventory, -02 review |
| `05-superseded-chat-handoff.md` | Superseded chat's agent | its post-01:09 activity |
| `06-decision-register.md` | Track E lead (synthesis) | 01–05 all returned and read back |

No two owners write the same file. The decision register is synthesized
only after 01–05 return; it does not pre-claim their verdicts.

## Dependency order

1. Gate 0 (shared, Track A-coordinated): preservation pass at `e715be2…`
   and operator commit `e17b5633…` landed; fresh S1 PG16/17 green at the
   post-operator SHA pins the baseline. **Implementation is blocked
   until Gate 0 passes.** Authorized preparation (incorporation,
   inventories, design) proceeds in parallel and does not block on Gate 0.
2. Correction 13 landing order: -02 tombstone schema first (takes the
   next revision after 0024); -05 renumbers onto the actual head and
   owns promotion→skill-recompute integration; -01 conditional schema
   decided at its Gate 1; P2 needs no migration.
3. Shared ingestion sequencing: -01 persist/limiter work, -02 tombstone
   lookup, -05 extraction hook land as sequenced change sets, each
   re-verified against the contract before it. Admission Gate C is
   designed jointly with Track B.
4. Storage reconciliation with Track C: interim skill reserve is
   174–182 B/job + 3–6 MiB fixed (estimated), replacing 161 B/job,
   until the M18 realized measurement; 400 MiB remains binding.

## Boundaries (unchanged by consolidation)

- 400 MiB database budget binding; P2, R3 retention, R4 admission
  control as specified in amended -02.
- Hosted adoption, hosted database mutations, extraction activation,
  frontend implementation and production deployment remain prohibited.
- No completed investigation is restarted; no approval is re-requested.
- Preservation pushes remain one consolidated push per approved prompt
  with per-file blob equality as a hard stop; no subagent pushes.
