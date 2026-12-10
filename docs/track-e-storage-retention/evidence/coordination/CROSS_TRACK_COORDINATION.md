# Cross-Track Coordination Record — Safeguard S-6 (Workstream C)

**Prompt:** JI-PROMPT-2026-12-08-02 as amended (Track E, storage retention), approved 2026-12-08 01:09 IST — Option A, -02 storage schema landing first, U-10a–e defaults accepted, P2 bundled with U-09, safeguards S-1…S-6 binding. Approval record: §8 of `jobindex-storage-retention-review-2026-12-08.md`.
**Workstream:** C (cross-track coordination). **Record only** — no code, no pushes, no DB changes, no other files modified.
**Status words:** pass / fail / partial / estimated / not measured / blocked, kept consistent per result.
**Skills:** @ponytail, @karpathy-guidelines, @evidence_labelled_engineering_reports — all available, read before work. @supabase / @supabase_postgres_best_practices were not invoked in this workstream: it makes no database-design decision beyond recording the table-level scope already fixed in §8 (S-1/S-5/S-6); the safeguards-design workstream (B) owns column-level design under those skills.

**Sources read:** -02 review incl. §8; sibling reviews -01 (746-line approved revision, M22–M29), -03, -04, -05 (final-approval revision, M21–M26); cross-track dependency register `jobindex-cross-track-dependency-register-2026-12-08.md`; track registry `TRACK_REGISTRY_2026-12-08.md`; Track E consolidation `03-crosstrack-dependencies.md` (DEP-E-M/I/P/S rows — this record aligns with it; §4's 459.3–463.3 MiB cross-checks its illustrative 459–463 MiB, **pass**); `~/MEMORY.md` approval entries (-01 M22–M29 summary, -05 M21–M26 detail, -02 approval); migration files 0022–0024 in `repo-integration/migrations/versions/`; Track D2 storage report §2 (capacity inputs).

## Verdicts

| Question | Verdict | Basis |
|---|---|---|
| Is migration numbering now unambiguous across tracks? | **pass** (as a record; reservations take effect at authoring) | §1 below: 0025 reserved to -02 by Uzair's landing-order decision; all other needs numbered at creation against the actual head |
| Is shared-ingestion landing order decided? | **partial** | Order and re-verification duties are fixed (§2); chronological first-landing between -02 Phase 2 and -01 Gate 3 depends on gate timing, and the rule covers either order |
| Is the preservation-push queue defined? | **pass** (as a protocol) | §3: serialized queue, one snapshot per track/wave onto the actual head, one S1-guard operator patch per push cycle |
| Are -02 capacities restated on the corrected reserve? | **estimated** | §4: arithmetic on measured Track D2 inputs with 174–182 B/job + 3–6 MiB fixed; realized figures await -05 M18 and -02 Phase 0 re-anatomy |
| Is Gate 0 passed? | **partial** | Preservation `e715be2…` pass, operator commit `e17b5633…` pass; fresh S1 PG16/17 at `e17b5633…` **not measured** — Uzair's dispatch is the single unblocking action. No implementation code in any track until S1 reads back green and the pin is recorded |

**Single next action:** Uzair dispatches fresh S1 at `e17b5633…` (both legs green pins the shared baseline for Tracks B/C/E; -03/-04 Gate 0 consumes the same pin). Everything in §§1–3 is sequenced behind that pin; §4's restatement is usable for planning now.

---

## 1. Migration reservation record

**Protocol (binding, from -02 correction 13 + S-6 + dependency-register protocol):** numbers are allocated in landing order, never pre-claimed beyond the one reservation Uzair decided. Before authoring, the owning track records here (via the register): revision, prompt, purpose, `down_revision`, lineage-check result. At creation the migration is numbered against the **actual head**; if reservation order changed, it renumbers and re-runs upgrade/downgrade/re-upgrade + definition-level parity. Single-head lineage is verified on a disposable DB (`alembic heads` = exactly the intended head) before authoring and after landing; accidental multiple heads = hard stop. Lineage facts (read from migration files): `0020_retire_0018` retires the experimental 0018 head; current local head is `0024_s7_coverage` (`down_revision 0023_greenhouse_coverage` ← `0022_publication_approval_record` ← `0021_search_rate_limit_bucket`). Single-head state at the pin is **partial**: S1 was green at 0024 on `c9fe125` and migration logs exist, but the `alembic heads` check at `e17b5633…` is part of Gate 0 and is **not measured** in this workstream. All post-0024 migrations are verified on disposable **PG16 and PG17** before their push (S1 runs both legs at every push head; -01 M20/M25 and -05 M24 require the matrix explicitly — this record applies it uniformly so no track's migration first meets PG17 inside S1).

| Revision | Prompt / Track | Purpose | down_revision | Status |
|---|---|---|---|---|
| **0025** | JI-PROMPT-2026-12-08-02 / E | Storage schema, single migration (contents below) | `0024_s7_coverage` | **Reserved** by Uzair's landing-order decision (2026-12-08 01:09 IST); authoring waits for Gate 0 |
| next (0026 if nothing intervenes) | JI-PROMPT-2026-12-08-05 / C | Skill schema (Gate 3) | actual head at creation | Reserved-in-order; **authoring additionally waits for Uzair's D-2 band acceptance** (Gate 1 proposes bands; §4) |
| next after C, or earlier only if C's Gate 3 is still band-blocked and B is ready | JI-PROMPT-2026-12-08-01 / B | Conditional schema (M12/M20): domain-keyed reservation table and/or per-posting enrichment attempt markers | actual head at creation | **Conditional** — exists only if Gate 1B selects a schema-bearing mechanism; pre-claims no number |
| per wave, at wave start | JI-PROMPT-2026-12-08-03 / D | Coverage data migration per wave (0023/0024 pattern, below) | actual head at creation | Reserved-in-order per wave; -03 approval itself is still pending (registry) |
| none | JI-PROMPT-2026-12-08-04 / F | No local migration; hosted application packs only | — | Post-0024 hosted pack extension is a dependency (DEP-F-03), not a reservation |

**0025 contents (table-level scope fixed by §8; columns finalized by workstream B):**
1. Tombstone table with explicit kind discriminator (S-5): `closed_evicted` (origin source/external ID, content hash, description hash, cluster ID, `was_canonical`, closure evidence kind + timestamp, `first_seen_at`; closure evidence required) vs `quota_deferred` (identity + hash, deferred reason/quota snapshot, reconsideration state; closure evidence forbidden; source-refresh-tied horizon fields). Identity-lookup unique index, cluster index, reconsideration-queue index.
2. Storage-owned admission accounting tables (S-1): reservation ledger / atomic admission counter with expiry for dead workers, charged against in-flight writes; reconciliation state vs measured relation sizes.
3. Size-cache / storage-accounting state (Phase 3 Gate A signal: `pg_database_size` + per-relation sizes written by the monitoring job, read by the scheduler) and tombstone sub-budget counters (S-2). Recording these inside 0025 is deliberate: one -02 migration, no second storage-schema claim later. Track F's monitoring minimum (U-14) consumes these signals; it does not create a parallel ops table (see §5, R-4).

**-05 next revision (Gate 3 contents, from the dependency register):** occurrence `skill_ids int[]` + `dict_version` + extraction state/attempt metadata; job derived arrays + provenance state/epoch/fingerprint; dictionary + upstream mapping tables; partial GIN; two-key approval metadata; `intarray` extension ordering decided in Gate 1 (may split into >1 revision — each split renumbers by the same protocol). Renumbering onto 0025's head is expected; upgrade/downgrade/parity re-run is mandatory, and M24 requires the schema/provenance/concurrency matrix green on PG16+PG17 **before** persistent ingestion integration.

**-03 schema needs (checked against the 0023/0024 pattern):** 0023/0024 are data-only migrations updating `platform.coverage_state` rows for implemented connectors (idempotent, reversible, hosted application explicitly unauthorized by their existence). New-connector waves need the same: fresh DBs seed coverage from `docs/platforms.md`, pre-seeded DBs need a data migration per wave. The dependency register understated this as "none stated"; corrected here: **each -03 wave reserves one coverage data migration** at wave start. No connector needs DDL beyond that on current evidence (shared engine + registry entries); if a wave's spec requires DDL (e.g. a new source-config shape), it reserves through this record like any other schema. -03 also consumes B's quota-domain config schema if B's conditional schema lands (register note) — consumption, not a -03 claim.

**-04 schema needs:** none locally. F's hosted-schema pack currently covers 0022–0024; 0025/0026+ hosted application (backup, clone rehearsal, privilege-matrix re-proof per DEP-C-20, timed RTO) is pack extension work gated on Uzair's hosted-adoption decisions — recorded as dependency, no number reserved.

---

## 2. Shared ingestion sequencing

**Landing order (change sets, each re-verified against the contracts landed before it):**

| # | Change set | Owner / gate | Contracts it must preserve or re-verify | Tests that must pass at landing |
|---|---|---|---|---|
| 1 | Tombstone lookup on the unknown-identity path + promotion procedure + batched eviction (ships together, correction 4) | E, Phase 2 (after P2 Phase 1 gate) | Completeness/closure invariant (incomplete listing closes nothing); dedup occurrence preservation; deny-by-default publication; the three measured promotion ordering constraints | Repost-rejoin (Track D2 Stage 3 case); kind-constraint tests (`closed_evicted` vs `quota_deferred`, S-5); closure lifecycle stale→closed→evict→repost with real `fetch_run` fixtures; W1–W17 rerun (gated +509 change, U-10b); S-4 reconsideration (admit exactly once on re-presentation in a complete listing; vanish → expire cleanly); S-1 accounting race/expiry/fail-closed; S-3 batch adaptation + resume |
| 2 | Persist-deadline rework: staged persistence with generation fencing (M27), re-derived reserve (M8), limiter claim/deferral semantics (M5/M19/M28) | B, Gates 2–3 (mechanism selected at Gate 1B) | Everything in row 1 if E landed first (lookup must execute inside generation-fenced persist; reconsideration triggers only on **committed** complete listings); claim fencing; M28 guarantee classes kept separate | Kill-and-resume at each stage boundary (M27); stale/superseded worker cannot write or close; lookup-under-staged-commit (deferred identity admitted once, never duplicated across generations); S-1 ledger vs staged bytes (in-flight charge survives interruption); two-worker race + stale-reclaim on PG16+PG17 (M20) |
| 3 | Skill extraction hook after `normalize_posting`, both ingestion paths (greenhouse + generic), charged to B's reserve via `rate_snapshot`/`derive_detail_budget` | C, Gate 2b (schema Gate 3 after D-2 acceptance; M24 matrix before persistent integration) | Rows 1–2 contracts; per-run budget (≤20 detail calls/run combined with pay enrichment, D-5); two-key eligibility fail-closed (M17) | M24 concurrency matrix PG16+PG17 (repeated Gate 5); promotion→recompute (below); eviction interaction (delete/reinsert with skills — no stale-skill resurrection); P2 interaction (DEP-C-12: pruning closed-job occurrences must not break provenance recompute — derived union reads eligible live occurrences, closed jobs have none, but the test is mandatory, not assumed); deadline-exhaustion exact deferral + convergence (M19/M25); M22 epoch fail-closed incl. historical cursors |
| 4 | Connector ingestion paths (per wave) | D, waves (template version pinned at wave start) | Template inherits the contract versions current at wave start: B limiter/deadline contract, E tombstone/quota states, C hook/budget/states (DEP-C-15/DEP-D-02). A contract landing mid-wave applies from the **next** wave unless it fixes a safety defect | Per-connector M6 integrated acceptance; contract-version re-verification for connectors built pre-freeze (DEP-C-15); coverage migration upgrade/downgrade (downgrade restores `outstanding`); wave-end full disposable regression + collection re-measurement |

**Chronology rule:** rows 1 and 2 may swap if B's Gate 3 is ready before E's Phase 2 (E must still pass its P2 gate first). Whichever lands second re-verifies the first's contracts with the tests in its row; neither may weaken the other's invariants to land. Row 3 lands after both (its budget and provenance duties depend on both); row 4 waves pin versions and catch up per wave.

**Promotion→skill-recompute ownership: Track C (-05).** Because -02 lands first, E's promotion procedure ships without skill awareness; C's Gate 3 adds the recompute trigger for every canonical-change path E created (promotion on eviction, demotion, cluster merge/split, eviction of a canonical with surviving members) plus the M17/M22 leakage and epoch tests proving restricted skills never influence score, rank, presence or rarity weights across those transitions. E's duty at that landing: re-run its promotion regression suite against C's integrated candidate (contract re-verification, row 3 tests) — ownership of the integration code and its tests is C's; E owns proving its procedure still holds.

---

## 3. Preservation-push queue

**Protocol (all tracks):** pushes are serialized — one consolidated snapshot in flight at a time, onto the **actual remote head** at push preparation. Each push: push-files CLI raw bytes only, explicit staging (never `git add -A`), content-level secret scan, deployment-guard / extraction-disabled / `main`-untouched checks, per-file blob equality as a hard stop, fresh-checkout verification before pinning. A track's push counts as CI-accepted only after fresh S1 PG16+PG17 reads back green at its head; the next push in the queue builds on a CI-accepted head, never on an unverified one. Queue order is by verification-gate readiness, with these standing slots:

| Slot | Track | Push | Special conditions |
|---|---|---|---|
| 1 (expected first) | E (-02) | Phase 5 preservation push (0025 + Phases 1–3 code) | Standing one-consolidated-push workflow; checkpoint section allocated at preparation |
| 2 | C (-05) | Gate 6 preservation push | **Gate 6a: separate explicit push approval from Uzair required** — implementation approval is not push permission (M20). Slot is reserved, not pre-approved |
| 3 | B (-01) | Gate 5 push | D8 push decision gate inside -01; Gate 1B mechanism selection precedes |
| per wave | D (-03) | One push + one S1 cycle per wave (M3) | Waves may take queue slots ahead of B/C if wave-ready first; template contract versions pin at wave start (§2 row 4) |
| — | F (-04) | No repo push slot | Packs live under goal files; if F ever produces repo changes it joins the queue by the same protocol |
| route | A | Operator S1-guard patches + S1 dispatch support | See guard rule below |

**S1 guard coordination:** every push that changes DB-test collection re-measures the collection on a fresh checkout of its head. Guard updates go through the operator-patch route (the GitHub App cannot write workflow files; Uzair applies one manual patch per push cycle). **One operator patch per push cycle, cumulative:** if two tracks' pushes land before an operator patch, the coordinator batches their collection deltas into a single patch to the measured cumulative value — tracks never request competing guard patches for the same cycle, and no guard value is ever set from an unmeasured count. S1 dispatch follows the operator patch (or the push directly, if collection is unchanged); both legs green = that push's CI acceptance and the next queue slot's base.

**Checkpoint sections:** `IMPLEMENTATION_CHECKPOINT.md` sections are allocated sequentially in queue order at push preparation (next free number after §36, which is committed locally at `42d1d16`); the coordinator assigns the number, each track writes only its own section, and the section records the push's pin, blob evidence and gate verdicts. Problem-register IDs stay per-track (PERF-…, RM-…, WS…); cross-track items reference the dependency register IDs (DEP-…), never duplicated under a second ID.

---

## 4. Capacity restatement (corrected interim reserve)

**Measured inputs (Track D2, disposable PG 16.15, synthetic seed family 20261128; synthetic widths understate production rows, so capacities are upper bounds):** as-generated 435.56 MiB @125K jobs (avg 3,654 B/job; marginal 3,259.7 B/job, two-point slope); REINDEX-maintained clone 345.63 MiB (avg 2,899; marginal 2,586); Q27-drops clone 326.40 MiB (avg 2,738; marginal 2,444); churned-maintained clone 291.22 MiB (avg 2,443; marginal 2,180). Marginal = avg × 3,259.7/3,654 (ratio 0.8921, consistent across regimes). Skill cost: **161 B/job measured** as a planning figure with audit caveats (-05 §2.3: baseline-mismatched job leg, derived occurrence leg, dictionary fixed excluded); production-shape reconstruction **174–182 B/job estimated** + dictionary/mapping fixed **3–6 MiB estimated, not measured**. The 161 B/job reserve is superseded for planning by 174–182 + 3–6 MiB until -05's M18 realized measurement (S-6 / DEP-C-10); both bases are reported below and never double-counted. -02 Phase 0's "with and without 161 B/job" wording is superseded by this restatement.

**Formula (report §2 model):** capacity = (budget − 15 MiB fixed − F) × 1,048,576 / (B + s), computed on average-B and marginal-B bases; displacement = no-skill capacity − with-skill capacity on the same basis; jobs/MiB = 1,048,576 / (marginal B + s). All capacities below are **estimated** from the measured inputs. (Track D2's published table rounds the same model; its as-generated average-basis @400 figure ~108K differs ~2% from the direct formula value 110.5K — immaterial rounding in the source table; Phase 0 re-anatomy at 0024 supersedes both.)

### Capacities without skills (baseline, estimated from measured clones)

| Regime | B/job avg / marg | @400 MiB avg / marg | @340 usable avg / marg | jobs/MiB (marg) |
|---|---|---|---|---|
| As-generated | 3,654 / 3,259.7 | 110,500 / 123,800 | 93,300 / 104,500 | 322 |
| REINDEX-maintained | 2,899 / 2,586 | 139,300 / 156,100 | 117,600 / 131,800 | 405 |
| Q27 drops + partial B-tree | 2,738 / 2,444 | 147,400 / 165,200 | 124,500 / 139,400 | 429 |
| Churned-maintained | 2,443 / 2,180 | 165,200 / 185,200 | 139,500 / 156,300 | 481 |

125K as-generated remains **fail** against 400 MiB (435.56 MiB measured). 500K remains out of reach in every regime (1,601 MiB measured as-generated).

### Capacities with skills — corrected interim reserve (estimated)

Low end s=174 B/job, F=3 MiB; high end s=182 B/job, F=6 MiB. Marginal basis shown (the correct basis for incremental decisions); displacement vs the no-skill marginal capacity at the same budget.

| Regime | @400 marg, low → high | Displacement @400 | @340 marg, low → high | Displacement @340 | jobs/MiB with skills |
|---|---|---|---|---|---|
| As-generated | 116,700 → 115,500 | 7,200 → 8,400 | 98,300 → 97,200 | 6,200 → 7,400 | 305 |
| REINDEX-maintained | 145,100 → 143,600 | 11,000 → 12,500 | 122,300 → 120,800 | 9,400 → 10,900 | 380 → 379 |
| Q27 drops | 153,000 → 151,300 | 12,200 → 13,800 | 129,000 → 127,400 | 10,500 → 12,100 | 401 → 399 |
| Churned-maintained | 170,200 → 168,300 | 15,000 → 16,900 | 143,400 → 141,600 | 12,900 → 14,700 | 445 → 444 |

Average-basis capacities with skills (for D1 comparability): @400 — as-generated 104,600 → 103,600; REINDEX 130,300 → 129,000; Q27 137,600 → 136,100; churned 153,100 → 151,400. @340 — as-generated 88,200 → 87,200; REINDEX 109,900 → 108,600; Q27 115,900 → 114,600; churned 129,000 → 127,400.

**Superseded 161 B/job basis (measured planning figure, reported for comparison, not used for planning):** marginal capacities @400 — 118,000 / 147,000 / 155,000 / 172,400; @340 — 99,600 / 124,100 / 130,800 / 145,600; displacement @340 — 4,900 / 7,700 / 8,600 / 10,800. The corrected reserve displaces roughly **1,300–3,900 more jobs** than the 161 basis depending on regime/budget (estimated) — the stale reserve under-priced skills, it did not over-price them.

### Fixed-125K totals (estimated from measured baseline)

| Basis | Skill bytes @125K | Fixed | Total |
|---|---|---|---|
| No skills (measured) | — | — | **435.56 MiB** |
| 161 B/job (superseded planning) | 19.19 MiB | excluded | **454.75 MiB** |
| 174 B/job + 3 MiB | 20.74 MiB | 3 MiB | **459.30 MiB** |
| 182 B/job + 6 MiB | 21.70 MiB | 6 MiB | **463.26 MiB** |

Corrected range **459.3–463.3 MiB**; under-reserve of the 161 basis at 125K = **4.5–8.5 MiB estimated** (1.55–2.50 MiB per-job delta + 3–6 MiB fixed). D1-basis check (gross-400, average B, no fixed subtraction — D1's own basis): no-skill 114,800; 161 basis 109,900, displacement **4,844 ≈ the ~4,850 D1 figure (pass, reproduced)**; corrected reserve displacement on D1 basis = **6,000 → 7,100 estimated**. The ~442 MiB figure remains retired (irreconcilable, -05 §2.3).

**D-2 band status:** bands are **not yet proposed** — Track C proposes numerical storage/displacement tolerance bands per regime in its Gate 1 (after Gate 0); **Gate 3 schema implementation waits for Uzair's explicit band acceptance** alongside V1 thresholds (DEP-C-23). ~4,850 remains an estimate, not unrestricted authorization for larger displacement; note the corrected-reserve displacement on maintained bases (9,400–16,900) exceeds 4,850 — that is exactly what the bands exist to bound, per regime and basis. **-02's schema does not depend on band acceptance** (0025 proceeds on Gate 0 alone), but every -02 capacity claim must state the band status: interim reserve in use, bands pending, realized M18 handoff outstanding (DEP-C-10/DEP-E-02). Trigger calibration (T-S1 320 / T-S2 360 MiB) consumes the accepted bands when they land.

**Not in these numbers (not measured):** tombstone equilibrium population (287 B/row measured per tombstone; retained count depends on λ, horizons and the S-2 sub-budget — Phase 0/Phase 2 measurement), 0025 accounting-table bytes, production row widths, hosted quota accounting (WAL/backups counted against 400 MiB — still not measured, hosted-adoption prerequisite), λ/L inflow parameters. Phase 0 re-anatomy at 0024 replaces the synthetic-width inputs before any trigger is armed.

---

## 5. Conflicts

### Coordinator-resolvable (no Uzair decision needed; owners named)

| # | Conflict | Resolution |
|---|---|---|
| R-1 | Dependency register still shows 0025 "Unreserved" and DEP-C-11/DEP-C-14 "owner undecided"; track registry still shows -01/-05 "approval pending" | Superseded by the 01:09/01:07 approvals and §1–§2 of this record. **Register refresh is a hard prerequisite before 0025 is authored** (consolidation DEP-E-M5): the E coordinator records 0025 = -02 (`down_revision` 0024, lineage check at authoring) and refreshes DEP-C-14 / DEP-E-01…03 to the decided order; Track C coordinator updates its rows (DEP-C-11 owner C; DEP-C-09/DEP-B-01 order per §2); registry owner refreshes B/C decision states. This record is the input; the register remains the living file |
| R-2 | -02 Phase 0 text says "restate capacities with and without 161 B/job" | Superseded by S-6 interim reserve; §4 performs the restatement. Phase 0 re-anatomy uses 174–182 + 3–6 MiB and cites §4 |
| R-3 | Gate C (admission claim-time deferral) vs -01 limiter disposition (correction 8 / DEP-E-01 / DEP-E-I4) | The claim SQL is changed **once**, jointly specified by -01 and -02 and sequenced by the B lead. Gate C design freezes at B Gate 1B (mechanism + domains known; B's quota-domain table is already **pass**, 78/78 platforms labelled; Gate 1B selection pending Uzair sign-off D1); implementation after B Gate 2 lands the claim exclusion/fencing it defers through. E Phase 3 Gates A–B + S-1 accounting proceed without waiting. One deferral mechanism, two triggers (rate, storage), storage trigger fails closed per S-1 |
| R-4 | -02 size-cache/accounting tables (0025) vs -04 monitoring minimum (U-14) | E owns storage accounting state in 0025; F's monitoring pack consumes the size signal and batch artifacts. No second ops table; if F's U-14 decision later needs hosted-side monitoring state, it reserves through §1 |
| R-5 | P2 occurrence pruning vs skill provenance evidence (DEP-C-12) | Test duty assigned both ways (§2 rows 1/3): E proves visible-core/closure invariants unchanged; C proves derived-skill recompute correct after P2 + promotion. Expected safe (derived union reads eligible live occurrences; closed jobs have none) — **partial** until the tests run |
| R-6 | S1 guard patches requested independently by tracks in the same cycle | One cumulative operator patch per push cycle (§3); coordinator batches |
| R-7 | Checkpoint section / register-ID collisions across parallel tracks | Coordinator allocates section numbers in queue order; DEP-IDs single-sourced in the dependency register (§3) |
| R-8 | -03 template contract drift (DEP-C-15/DEP-D-02: D draft omits skill contract) | Template version pinned per wave (§2 row 4); C publishes the versioned skill contract at Gate 1; D mirrors it before Wave 1a acceptance. Pre-freeze connectors re-verified at contract landing |
| R-9 | -04 packs scoped to 0022–0024 (DEP-F-03, DEP-C-19/20 gaps: matching workloads, post-0024 privilege re-proof) | F extends packs when its prompt is approved; E/C supply schema inventories at their landings. No -02/-05 gate blocks on F's pack extension — only hosted adoption does |

### Needs Uzair's decision (options and consequences)

| # | Decision | When | Options / consequences |
|---|---|---|---|
| U-1 | Dispatch fresh S1 at `e17b5633…` | Now — single unblocking action for Gate 0 | Dispatch (run ID returned) → both legs green pins `e17b5633…` for all tracks. Delay → all implementation stays blocked; schema-free work continues |
| U-2 | D-2 tolerance bands (per regime, D1+D2 bases) + V1 thresholds | C Gate 1 proposal, after Gate 0 | Accept bands → C Gate 3 schema proceeds (0026 slot builds). Reject/narrow → Gate 3 waits; 0025 and -02 capacities unaffected, but skill displacement authorization stays at the ~4,850 estimate and trigger calibration keeps interim reserves. Exceeding an accepted band later stops C for re-decision |
| U-3 | -01 Gate 1B mechanism selection (+ D6 few-second trade-off if ceilings bind) | B Gate 1B, after Gate 1A benchmarks | Shared reservation bucket (schema-bearing → takes next revision; strongest aggregate guarantee, DB-write cost measured at 1A) vs bounded concurrency (no schema; throughput ceiling must be measured against M22 latency quantities) vs per-source acceptance (narrowest; publication-review recorded). E consequence: Gate C implementation start and admission-latency claims (M22 vocabulary) |
| U-4 | -03 and -04 prompt approvals | Registry: both pending | Approve → D wave slots and F pack work become firm in §3/§1. Hold → -02/-05/-01 proceed; D coverage reservations stay provisional; hosted-adoption prerequisites (DEP-F-03) stay unbuilt, which blocks nothing until hosted adoption is proposed |
| U-5 | -05 Gate 6a push approval | C Gate 6 | Separate approval by design (M20). Until granted, C's push slot is reserved but cannot execute; E/B/D pushes are unaffected |
| U-6 | Tombstone sub-budget pressure responses beyond pre-approved field-shedding/admission tightening (S-2) | Only if pressure thresholds fire | Shortening 90d/30d horizons under pressure is reported with measured evidence for Uzair's adoption decision — never applied silently (already binding in S-2; listed so the boundary is visible in one place) |

---

## 6. What this record did not do

- Did not modify the dependency register, track registry, any review file, code, branch, database or hosted state (task scope: this record + its README only). R-1's register updates are for the owning coordinators.
- Did not re-run `alembic heads`, S1, or any storage experiment; lineage and capacity inputs are read from migration files and the Track D2 report with labels preserved. Gate 0 remains **partial**.
- Did not verify -01's M22–M29 text beyond the approved 746-line revision's structure and the MEMORY summary, nor -05's Gate 1 band numbers (not yet proposed — **not measured**).
- Did not decide Gate 1B's mechanism, D-2 bands, or -03/-04 approvals; §5 lists them with owners.

**Evidence:** -02 review §8 (approval + S-1…S-6); -01 review (M12/M20/M22–M29, Gates 1A/1B–5); -05 review §2.3 + M18/M24 + Gate 3/6a; -03 review M1/M3/M6; -04 review items 2/5/8; dependency register (DEP-C-09…25, DEP-E-01…03, DEP-F-03); migrations `0022_publication_approval_record.py`, `0023_greenhouse_coverage.py`, `0024_s7_coverage.py` (read directly); Track D2 `STORAGE_RETENTION_REPORT.md` §2 (capacity inputs); `~/MEMORY.md` 2026-12-08 approval entries.

Skipped: column-level 0025 design (workstream B), live `alembic heads`/S1 read-backs (Gate 0 workstream A), and register-file edits (owning coordinators, R-1). Risk: every capacity in §4 inherits synthetic row widths and the estimated 174–182 B/job reconstruction — treat them as planning bounds until Phase 0 re-anatomy and M18 realized measurement replace them; the D-2 bands, once accepted, are the binding displacement limits, not these tables.
