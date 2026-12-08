# Gate 3 entry checklist (Track C, JI-PROMPT-2026-12-08-05)

Status at 2026-12-08 (DEP-C-30 released 14:50 IST). Gate 3 entry =
migration reservation + schema authoring (3a), provenance/concurrency
proof (3b), ingestion integration (3c) — in that order, M24-gated.
**No migration authoring before every "entry" prerequisite below is
green.** Hosted steps are out of scope here (separate approvals).

## 1. Prerequisite tracker

| # | Prerequisite | Owner | State |
|---|---|---|---|
| 1 | D-2 bands accepted (Option A) | Uzair | ✓ 2026-12-08 02:15 IST |
| 2 | DEP-C-30: B Gate 1B approval notice | B → C | ✓ **RELEASED 2026-12-08 14:50 IST** (Option 1A + safeguards; selection frozen; B Gate 2 publishes admission interface) |
| 3 | DEP-C-32: B derived persistence reserve | B | ☐ OPEN — Gate 3 Step 2 OP-1/2/3 + candidate reserve unapproved pending bounded dedup profiling (disposable PG); C per-run budget finalization waits |
| 4 | DEP-C-33: B Gate 4 freshness freeze + measured f | B → C | ☐ OPEN — on delivery C re-runs λ < S_skill(1−f) vs assumed f ≤0.10/≤0.20 before Gate 3 dependencies finalize |
| 5 | M24 test matrix green PG16+PG17 (3a/3b) | C | ☐ plan ready (`M24_TEST_PLAN.md`); execution at Gate 3 against authored schema |
| 6 | Migration reservation (central) | coordinator | ☐ draft §2 below; taken at Gate 3 entry onto actual head |
| 7 | E 0025 landed (storage schema) | E | ☐ precedes B limiter + C (order §2) |
| 8 | B limiter migration landed | B | ☐ after 0025, before C reservation |
| 9 | F M23 re-acknowledgements (DEP-C-34) | F | ☐ 0 classes permitted; retained-evidence scope stays empty until per-class re-ack (§4) |
| 10 | Milestone 2 preservation push | Uzair approval | ☐ package awaiting approval (separate from Gate 3 entry; Gate 3 work preserves per milestone) |

Entry rule: items 3–4 gate **budget/freshness finalization**; items
5–8 gate **schema authoring + ingestion integration**. Schema design
+ disposable tests may proceed meanwhile; persistent ingestion
integration (3c) requires 3a+3b green (M24) regardless.

## 2. Migration reservation request (draft)

- **Requester:** Track C (JI-PROMPT-2026-12-08-05), at Gate 3 entry.
- **Order (central registry):** `0025` E storage → B limiter migration
  → **C skill schema onto actual head** → D wave coverage migrations +
  F migrations per registry. No number pre-claimed; C renumbers onto
  the head that exists at authoring time.
- **Content (may split into >1 revision):** (R-a) dictionary + mapping
  + alias tables (int32 immutable IDs); (R-b) occurrence evidence
  columns + job derived/provenance columns + partial GIN (`intarray`
  install ordered before GIN creation) + two-key approval metadata +
  epoch/weights state. Models + migration together; definition-level
  parity tests (M24 S2).
- **Lineage protocol:** explicit-revision upgrade/downgrade/re-upgrade
  + applied-set assertion on PG16+PG17; raw graph retains retired
  `0018_task_e_eligibility_flag` terminal — never bare
  `alembic upgrade head`.
- **Lock inventory:** register admission namespace `20261208` + M17
  lock-order table with B reservation lock order (match admission
  before B-domain row locks; invariant tested, M24/ADMISSION_DESIGN).
- **S1 guard:** collection re-measured after schema tests land;
  operator patch route at Gate 6c (no workflow edits by C).

## 3. B contract dependencies (owners / states)

| Dep | Deliverable | Owner | State / next |
|---|---|---|---|
| DEP-C-30 | Gate 1B selection | B | ✓ released; B Gate 2 publishes admission interface — C adapter stub until then ([B-G2] points in ADMISSION_DESIGN) |
| DEP-C-31 | `enrichment_followup` versioned contract | B | draft frozen for design; versioned restatement + conformance at B Gate 5 (C conformance plan in ADMISSION_DESIGN) |
| DEP-C-32 | Derived persistence reserve | B | OPEN; Step 2 unapproved pending dedup profiling; C budget formula frozen, inputs provisional until delivery |
| DEP-C-33 | Freshness freeze + measured f | B | OPEN; C stability re-run λ<S_skill(1−f) on delivery, pre-finalization |
| — | Ingestion order | all | -02 → -01 → -05 → -03; C extraction hook after B persist-deadline work |

## 4. F re-acknowledgement needs (M23, DEP-C-34)

- Current state: **0 classes permitted**; figma + boulevard
  `restricted_no_retain` (P2 complete, no flips); clarification-brief
  sending + P4 execution await Uzair approvals (F items).
- Gate 3 consequence: retained-evidence scope is **empty** until F
  re-acknowledges a class on cited evidence. Schema supports the
  `permission_basis` states from day one; enablement is per-class on
  F notice, each notice triggers M18 re-measurement scope review.
- Purge-on-withdrawal implemented in provenance design (M24 P12);
  V1 real-description support remains **not measured** for classes
  without permitted captures — synthetic results never substitute.
- F re-proves M22 kill-switch behaviours integrated at activation
  (QF-11(b)); M24 test IDs are the stable handles. Cursor-secret ops
  F-owned (DEP-C-21; joint freeze in freeze §3).

## 5. D-2 ceilings + M18 protocol (recap, accepted)

- Ceilings (independent maxima, not targets): D1 **7,900** /
  marginal@400 **8,400** / marginal@340-usable **7,300** /
  REINDEX@340 **11,200** jobs displaced; realized skill storage
  ≤200 B/job marginal + ≤8 MiB fixed; 400 MiB binding, 340 MiB
  usable planning basis.
- Planning method: corpus-shrink on E 0024 measured anatomy. Final
  authority: Gate 5 measured sustainable-capacity difference (with vs
  without matching, identical bases) under the M18 protocol —
  dictionary/mapping, occurrence evidence, derived arrays, indexes,
  approval metadata, operational records, GIN churn, maintenance
  workspace; marginal vs total B/job reported separately.
- Breach of any accepted ceiling ⇒ stop-and-report. Eight-field
  handoff to Track E at realized measurement; E interim reserve
  174–182 B/job + 3–6 MiB stands until then.
- Coverage scenarios measured separately (partial permitted-source
  coverage ≠ full); zero permitted classes ≠ zero overhead.

## 6. Gate 3 execution order (once entry prerequisites green)

3a schema + parity (M24 S1–S6) → 3b provenance/concurrency/epoch/
cursor proof (M24 P/E/C/R) on PG16+PG17 → 3c ingestion integration
(extractor hook after `normalize_posting`, B fencing context, shared
20/run + B admission) → Gate 4 API + M21 re-measurement → Gate 5
integrated matrix repeat + M18 realized measurement vs ceilings →
Gate 6 preservation/CI/hosted-pack gates (each separately approved).
