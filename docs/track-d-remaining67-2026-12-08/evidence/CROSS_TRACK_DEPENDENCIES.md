# Cross-Track Dependencies, Coverage Migrations and Preservation Sequencing — Track D Workstream D3

**Prompt under review:** JI-PROMPT-2026-12-08-03 (Remaining 67 Platform Connectors), review `jobindex-remaining67-review-2026-12-08.md`. **Record only** — no code, no pushes, no register edits; §7 proposes register entries for owning coordinators to apply.
**Baseline:** pin `e17b5633cc5d720f7e91a4737274c40c62271520`, S1 run 47900828363 both legs green, guard 247, migration head `0024_s7_coverage` — Gate 0 **pass** (cross-track register, Gate 0 PASS entries; remote HEAD re-read 2026-12-08 01:35 IST).
**Skills:** @ponytail, @karpathy-guidelines, @evidence_labelled_engineering_reports — all available, read before work. No skill unavailable.
**Status words:** pass / fail / partial / estimated / not measured / blocked, kept consistent per result.
**Sources read:** -03 review (M1–M7, R1–R3, O1–O2, draft prompt §6); Track E S-6 coordination record (migration reservation, ingestion order, push queue, capacity restatement); cross-track dependency register (DEP-C-01…29, DEP-B-01…05, DEP-E-01…08, DEP-D-01…04, DEP-F-01…04, migration table, update log through Track F completion); sibling reviews -01 (M22–M29, Gates 1A/1B–5), -02 §8, -04 (items 2/4/5), -05 (M21–M26, Gate 1 contract duties); `~/MEMORY.md` latest Track B/C/E/F entries; migration `0024_s7_coverage.py` read directly; live `git worktree list` / checkpoint headings in `repo-integration`.

## Verdicts

| Question | Verdict | Basis |
|---|---|---|
| Is -03 unblocked by Gate 0? | **pass** (Gate 0); -03 approval itself **blocked** on Uzair | Pin established; -03 final prompt approval is Uzair's decision (§6, U-D1) |
| Are B/C/E/F dependencies on -03 fully specified? | **partial** | Contracts and owners are decided (register); B Gate 1B mechanism, C contract v1 text, and F robots decisions are **not measured**/pending at their own gates |
| Is coverage-migration sequencing unambiguous? | **pass** (as protocol) | §3: one data migration per wave, numbered at creation against actual head; 0025 reserved to E |
| Is preservation sequencing defined per wave? | **pass** (as protocol) | §5: serialized queue onto S1-green heads, one cumulative guard patch per cycle |
| Can -03 start before B Gate 2 / C contract v1 / E 0025 land? | **partial** | Wave 1a can build against pinned template contract versions (§1–§2); coverage claims and later waves catch up per wave; live verification of Zoho/UltiPro/Paycom stays **blocked** on F/Uzair robots decisions |

**Single next action:** Uzair approves the final -03 prompt (wave order + per-wave-vs-single-prompt decisions, §6). Everything below is sequenced behind that approval; no connector code starts before it.

---

## 1. Dependencies on Track B (-01 Distributed Limiter)

**State:** -01 approved with M22–M29; Gate 1A prototypes/benchmarks running; **Gate 1B mechanism selection pending Uzair sign-off (D1)**; Gate 2 (hybrid limiter + claim exclusion/fencing), Gate 3 (persistence cost model + staged persistence M27), Gate 4 (enrichment convergence M10/M26) ahead. PERF-2026-12-07-06 (distributed limiter), -07 (large-board persistence vs deadline), -08 (enrichment convergence/starvation) all **open** — activation blockers, not resolved by any benchmark to date.

### What connector code integrates now vs after B Gate 2

| Connector obligation | Now (template v0, pin content) | After B Gate 2/3 lands |
|---|---|---|
| Deadline discipline | Shared monotonic deadline + persistence reserve + total-attempt retry counters already in the shared engine (-06 repairs) — every connector calls the engine, never re-implements pacing | Reserve re-derived from Gate 3 scale benchmarks (DEP-C-07); connectors inherit the new reserve by engine upgrade, no per-connector change |
| Rate limiting | Debt-model limiter as-is; **no source-wide rate claims** in code, specs or evidence (PERF-06: process-local limiter can exceed aggregate rate across workers) | B's versioned limiter contract (DEP-B-03, published at B Gate 5b): domain-keyed reservations or bounded concurrency per Gate 1B selection; connectors declare quota domains, engine enforces |
| Claim/dispatch safety | Existing claim fencing + `retry_task` deferral (`queue.py:475`) | Per-source claim exclusion + stale-reclaim + pre-dispatch fencing (B M5/M14/M19, DEP-C-06); stale/superseded workers cannot initiate upstream requests — connectors must not cache dispatch authority across the fencing check |
| Persistence | Current persist path (O(board) `load_existing` FOR UPDATE; reserve formula invalid for large boards — **not measured** at scale) | Staged persistence with generation fencing (M27): connector listing/detail stages become resumable stage boundaries; tombstone lookup and skill writes execute inside generation-fenced persist |
| Enrichment/detail budget | Existing ≤20 detail calls/run combined budget shared with pay enrichment (D-5) | B M26 freshness/invalidation + Gate 4 convergence contract (DEP-E-07, DEP-C-08): failed/deferred detail work stays retry-eligible; connectors surface deferral, never drop detail silently |

**Rule:** Wave 1a builds against template contract v0 (pin content) and records the pinned contract versions in its wave evidence. A B contract landing mid-wave applies from the **next** wave unless it fixes a safety defect (E coordination §2 row 4) — **pass** as protocol. Connectors built pre-Gate-2 are re-verified against the B contract at the next wave boundary (same M10 pattern as C, §2).

### PERF-06/07/08 constraints on every connector (binding, from -03 M2)

1. **PERF-06:** integrate the shared deadline + persistence reserve + debt limiter + total-attempt counters; never claim source-wide rate enforcement; quota-domain mapping uses discovery evidence only (specs/terms/robots/documented limits), never assumed aggregates — publication review (U-03) certifies against configured domains.
2. **PERF-07:** large boards must prove bounded behaviour: pagination past caps with completeness arithmetic (M4), deadline-deferral counters on the verification tenant, no unbounded in-memory board materialization; single-task completeness on very large boards is **not measured** until B Gate 3 — connectors label it so.
3. **PERF-08:** detail/enrichment eligibility consults stored state; deferred detail remains retry-eligible with fairness across sources; a connector must not starve its own tail (detail-required postings converge gradually under the 20/run cap, §2).

### Gate C sequencing

Admission Gate C (claim-time deferral above 360 MiB) is specified jointly by E and B and implemented **after B Gate 2** lands the claim exclusion/fencing it defers through (DEP-E-01, E coordination R-3): the claim SQL changes **once**, sequenced by the B lead, design frozen at Gate 1B. -03 impact: connectors must not add claim-path logic of their own; wave acceptance tests run against whichever claim semantics are current at wave start, and the wave that first integrates Gate C re-runs deferral tests (deferred posting reconsidered, never lost — E S-4).

---

## 2. Dependencies on Track C (-05 Resume Matching)

**State:** Gate 0 **pass**; branch `track-c/resume-matching-05` created (Gate 1 draft commit `7660340`); Gate 1 architecture freeze in progress; V1 thresholds + D-2 bands await Uzair acceptance at Gate 1 (Gate 3 waits for bands); Gate 6a push needs separate approval. M23 acknowledgement recorded with **0 classes permitted** (fail-closed).

### Contract v1 contents (published at C Gate 1 freeze; DEP-C-15/DEP-D-02)

- **Hook point:** skill extraction runs after `normalize_posting` on both ingestion paths (greenhouse + generic); connectors supply normalized postings only — no connector calls extraction directly.
- **20/run counter semantics:** one shared per-run detail budget (≤20 detail calls/run combined across pay enrichment and skill detail, D-5, no raise); counter ownership and charging order frozen in v1; connectors declare detail need, the engine budgets it.
- **M19 extraction states:** failed/deferred extraction remains retry-eligible; states are part of the connector-visible contract (a connector's detail stage reports into these states, never invents parallel ones).
- **M23 permission-basis states:** collect/derive/retain vs publish/use permission per source class; absent/uncertain = fail-closed, coverage labelled honestly. With 0 classes currently permitted, connectors must not assume description-derived evidence may be retained for any platform until F re-acknowledges that class with cited evidence (DEP-C-22/27).
- **CPU charging:** extraction CPU charged to B's reserve via `rate_snapshot`/`derive_detail_budget` (DEP-C-05); connector detail fetches and extraction share the run budget envelope.

### DEP-C-16 declaration — required fields in every -03 connector spec

Drafted here for the -03 prompt to adopt verbatim (each field evidence-labelled per platform):

| Field | Content |
|---|---|
| `description_source` | `listing` (full description in listing payload) / `detail` (requires per-posting detail fetch) / `listing_partial` (truncated listing, detail completes) / `none` (no description available) |
| `listing_description_completeness` | Evidence: sample hashes + field-length distribution from spec samples; whether listing text is full, truncated (state truncation rule), or absent |
| `detail_endpoint` | URL pattern + method, or `none`; auth requirement; documented/undocumented (undocumented ⇒ contract test mandatory, M6) |
| `detail_cost_class` | Expected detail calls per posting (0 / 1 / >1 with reason); counts against the shared 20/run budget |
| `description_stability` | Whether description text is stable across fetches (hash-change behaviour); changed-description handling note (RM-19 class) |
| `permission_basis` | M23 class for the platform + F acknowledgement state at spec time (permitted / not permitted / uncertain-fail-closed) with citation |
| `convergence_note` | For `detail`/`listing_partial`: expected runs-to-converge at 20/run for the verification tenant's board size (estimated, basis stated) |
| `contract_version` | Skill-contract version the declaration was written against (v0 pre-freeze / v1 at freeze) |

Wave 1a's 15 platforms are currently undesignated (DEP-C-16 status) — designations are a Wave 1a spec deliverable, **blocked** only on -03 approval, not on C.

### M10 re-verification and convergence

Connectors built before the Gate 1 freeze are re-verified against contract v1 before their coverage claims stand (M10): declaration re-checked, hook/budget/state integration tested, coverage label held at DOCUMENTED until re-verification passes. Detail-required platforms converge gradually: at 20 detail calls/run, a board of N detail-required postings needs ⌈N/20⌉ successful runs minimum (estimated; shared with pay enrichment and subject to B Gate 4 fairness) — wave evidence states the measured convergence on the verification tenant, never an unconditional bound (M25).

### Boundary with E Phase 4

Promotion→derived-skill recompute integration is owned by **Track C** (DEP-C-11; -02 lands first, E exposes trigger points at Phase 2, C adds the recompute trigger at Gate 3, E re-runs its promotion suite against C's candidate). -03 must not duplicate it: connectors only produce normalized postings + declarations; any connector-visible promotion behaviour is E's procedure, any skill consequence is C's. -03 wave tests assert posting/occurrence correctness only.

---

## 3. Dependencies on Track E (-02 Storage Retention)

**State:** Gate 0 **pass**; 0025 reserved-by-decision (`down_revision = "0024_s7_coverage"`); Phase 0 anatomy running; P2 (Phase 1) precedes 0025 authoring (Phase 2); R-1 register refresh executed (register now records 0025 + explicit-revision protocol).

### Coverage migration protocol per wave

1. **0025 lands first** (E Phase 2, after its P2 gate). -03 waves never author a migration numbered below or interleaved ahead of 0025; if a wave is ready before 0025 lands, its coverage migration waits or takes the next number **after** 0025's reservation is honoured in landing order — numbers are allocated at creation against the actual integrated head, never pre-claimed (register protocol).
2. **One coverage data migration per wave**, reserved in the register at wave start (revision, prompt, purpose, `down_revision`, lineage-check result) before authoring.
3. **Pattern (0023/0024, read directly):** data-only, idempotent, reversible — `UPDATE public.platform SET coverage_state='implemented', coverage_reason=… WHERE key IN (…wave keys…)`; downgrade restores `coverage_state='outstanding'` with the not-started reason. Fresh DBs seed coverage from `docs/platforms.md` (0002 seed parses it), so the wave also updates `docs/platforms.md` + `docs/coverage.md` in the same changeset; pre-seeded DBs are brought to the same state by the migration. TESTED/VERIFIED machine states are not claimed by coverage migrations — they require CI/hosted evidence.
4. **Lineage verification:** explicit-revision upgrade/downgrade/re-upgrade asserting the applied set is exactly the intended head, on disposable **PG16 and PG17**; never bare `alembic upgrade head` (raw graph retains retired 0018 terminal — Gate 0 Q5). Accidental multiple applied heads = hard stop.
5. **Numbering expectation:** first -03 wave migration is 0026 only if nothing intervenes; C Gate 3 (band-gated) and B's conditional schema take numbers in landing order — the register table is the single source, updated at each reservation.
6. **Hosted application is never authorized by a migration's existence** (0024 header rule, carried forward): wave migrations are disposable-tested locally; hosted application rides F's pack extension under separate hosted decisions (§4).

### Coverage registry mechanics per wave

Wave acceptance updates, in one changeset: connector module(s) + registry entry (disabled-by-default), `docs/platforms.md` inventory row state, `docs/coverage.md`, the wave coverage migration, sanitized fixtures + contract tests, and the wave evidence folder (R3 tenant evidence pack: tenant slug, bounded request count, robots check, sample hashes, completeness arithmetic). Implemented count moves X/78 only on M6 integrated acceptance; BLOCKED platforms get fail-closed registry entries with documented unblock paths and count as blocked, never implemented.

### Storage interplay

New connectors increase λ (posting inflow) — the variable E's equilibrium model (retained corpus → λ·(L+R)) is most sensitive to, and λ/L are **not measured** for production. -03 duties: (a) never bypass E's admission gates — connectors feed the shared engine; quota-deferred postings become `quota_deferred` tombstones under E S-4, reconsidered on re-presentation, never silently dropped; (b) wave evidence reports measured inflow per verification tenant (postings/run, occurrences/posting, bytes/posting on disposable clones) so E Phase 0/trigger calibration consumes real per-platform widths instead of synthetic ones; (c) tombstone pressure (S-2 sub-budget 24 MiB soft / 40 MiB hard) is E-owned — -03 does not tune horizons or quotas; (d) capacity claims in -03 documents state the interim skill reserve (174–182 B/job + 3–6 MiB, estimated) and D-2 band status (bands pending C Gate 1) whenever they cite corpus capacities.

---

## 4. Dependencies on Track F (-04 Deployment Readiness)

**State:** -04 **complete** (preparation only; final handoff delivered). Gates: G-A pass, G-F partial, G-B/C/D/E/G blocked. M23 acknowledgement recorded (0 classes permitted). Kill-switch base measured partial (publication wiring blocked, SEC-26/27). Hosted pack covers 0022–0024; post-0024 extension in preparation.

### Robots/ToS policy gates on live verification

- **Zoho, UltiPro, Paycom** (public-API/HTML routes verified at spec level) and the **SmartRecruiters API host** (implemented connector, decision already pending): live verification beyond spec samples waits for Uzair's robots/ToS policy decision (F item 4 decision brief; U-03 family). Until then these platforms are DOCUMENTED at best — connector code may be built and fixture-tested offline, but no production crawling and no live-verified label. **Blocked** on Uzair decision (U-D3, §6).
- **Restricted/auth-gated** (BrassRing, Paycor, Rival, Job Board Fire, Wiley Madgex, Kula, Paradox, JobBoard.io): fail-closed BLOCKED registry entries, documented unblock paths, no robots/CAPTCHA bypass (M5). Token creation is never authorized by -03.
- Per-connector robots check is part of the R3 tenant evidence pack for every live verification, regardless of platform class.

### M23 coordination

F decides per-class collect/derive/retain vs publish/use permission (QF-01…14); C drafts, F acknowledges, Uzair owns policy/token items (QF-04/05/06). -03 consumes the matrix: each spec's `permission_basis` field (§2) cites the class state; derivation/retention for a class flips only on F evidence. Publication approval (U-03) is publish/use only and never implies derivation/retention rights (DEP-C-17/22).

### Hosted pack and publication boundaries

- Wave coverage migrations enter hosted application only through F's pack extension (0025/0026+) under separate hosted-adoption decisions: fresh 0021 backup, clone rehearsal, privilege-matrix re-proof extended to new tables (QF-14), hosted quota accounting incl. WAL/backups (**not measured**). -03 waves do not block on the pack; hosted adoption does.
- **Publication approval per source remains a separate activation decision** (U-03): connectors ship disabled-by-default, deny-by-default intact; F's publication-readiness pack (kill-switch P8 + per-source ToS/robots checklists) gates any approval. F's kill-switch skill-scope re-proof (DEP-C-29, QF-11(b)) consumes C's behaviours at activation prep.
- **F gates consuming -03 evidence:** G-D (publication) consumes per-source ToS/robots packs + kill-switch proof; G-B (limiter/persistence/enrichment) consumes B dispositions that -03 wave evidence feeds (per-platform quota domains, deadline behaviour); benchmark pack (WS-E M-W1…M-W5 interface) consumes wave tenant evidence for hosted-scale rehearsal design. F monitoring consumes E's 0025 size signal (R-4) — -03 adds no monitoring tables.

---

## 5. Preservation sequencing per wave

**Queue protocol (E coordination §3, binding):** pushes serialized, one consolidated snapshot in flight, onto the actual remote head; push-files CLI raw bytes, explicit staging, content-level secret scan, deployment-guard/extraction-disabled/`main`-untouched checks, per-file blob equality hard stop, fresh-checkout verification before pinning. A push is CI-accepted only after fresh S1 PG16+PG17 green at its head; the next push builds on a CI-accepted head. -03 takes **one push + one S1 cycle per wave** (M3); waves may take queue slots ahead of B/C if wave-ready first.

**S1 guard:** collection re-measured on a fresh checkout of each wave head; guard updates via the operator-patch route, **one cumulative patch per push cycle** (coordinator batches deltas if two pushes land in one cycle; never competing patches, never an unmeasured guard value). S1 dispatch follows the patch (or the push directly if collection unchanged). S4 is not dispatched without separate approval.

**Checkpoint sections:** `IMPLEMENTATION_CHECKPOINT.md` in `repo-integration` currently ends at **§37** (Track A final acceptance, verified by read). Track C's branch carries §38; Track F's §38 draft exists under its preservation approval. Proposed allocation (coordinator confirms at push preparation): §38 = Track C (already in its branch), §39 = Track F draft renumbered on application, then E Phase 5, B Gate 5, and -03 waves take subsequent numbers **in queue order at push preparation** — first -03 wave section is the next free number at its push, not pre-claimed here. Each track writes only its own section.

**Worktree/branch plan (collision check pass, read live):** existing worktrees — `repo-integration` [final-backend-integration @ `42d1d16`], `repo-ji02-storage` [ji-2026-12-08-02-storage-retention @ `6284a16`, E Phase 0 running], `worktrees/track-c-resume-matching-05` [track-c/resume-matching-05 @ `7660340`]. Proposed -03: branch `ji-2026-12-08-03-remaining67` at `~/workspace/jobindex-q22/repo-ji03-connectors/`, created **only after -03 approval**, based on the pin tree (tree-equal to `e17b5633…`, following C's base method: pin content 386 files). No name/path collision with E or C worktrees — **pass**.

**Shared-file ownership:**

| File / area | Owner | -03 rule |
|---|---|---|
| `db/ingestion.py` (both unknown-identity inserts) | E (tombstone helper ~5 lines/path via new `db/retention.py`), B (fencing/staged persist), C (hook after `normalize_posting`) | -03 adds **no** ingestion.py edits; connectors register through the existing connector interface. Any template change is a sequenced change set (§1–§2), not a wave-local edit |
| Connector modules `src/jobindex/connectors/` | D (new modules per wave) | One module per platform (shared cores parameterised: ApplicantPro+iSolvedHire; sitemap/JSON-LD engine); existing 11 modules untouched except contract re-verification fixes |
| Connector registry / coverage docs (`docs/platforms.md`, `docs/coverage.md`) | D per wave | Updated in the wave changeset with the coverage migration (§3) |
| `migrations/versions/` | Register protocol | D authors only its reserved wave coverage migration; never edits E/C/B revisions |
| `models.py` | E/C schema owners | No -03 edits expected; a wave needing DDL reserves through the register first |
| S1 workflow guard | A route (operator patch) | D supplies measured collection counts; never edits workflow files |

---

## 6. Conflicts

### Coordinator-resolvable (owners named; no Uzair decision needed)

| # | Conflict | Resolution |
|---|---|---|
| R-D1 | Checkpoint §38 claimed by both C's branch and F's draft | §38 stands as C's (landed in branch first); F draft renumbers to §39 on application; coordinator allocates at push preparation (§5) |
| R-D2 | -03 template contract drift (DEP-C-15/DEP-D-02 gap: -03 draft omits skill contract) | Template version pinned per wave; C publishes contract v1 at Gate 1; D mirrors before Wave 1a acceptance; pre-freeze connectors re-verified (M10) |
| R-D3 | Wave migration number vs C Gate 3 / B conditional schema timing | Register protocol: number at creation against actual head; whoever reserves first in landing order builds first; renumber + parity re-run on change (§3) |
| R-D4 | Gate C claim change touching connector acceptance tests | Claim SQL changed once, B-sequenced (R-3 in E record); -03 waves test against current claim semantics, Gate C wave re-runs deferral tests |
| R-D5 | P2 pruning vs connector occurrence evidence | E/C test duties already assigned (DEP-C-12); -03 asserts occurrence preservation per connector (M6) — no new conflict |
| R-D6 | S1 guard patches from multiple waves/tracks in one cycle | One cumulative operator patch per cycle (§5) |
| R-D7 | `db/ingestion.py` four-track collision | Ownership table (§5): -03 zero-edit rule; sequenced change sets for B/C/E |
| R-D8 | F benchmark pack needs -03 tenant evidence before waves run | Interface already defined (M-W1…M-W5); wave evidence packs (R3) feed it as waves land; hosted benchmark itself is a later Uzair decision (U-06) |

### Needs Uzair's decision (options and consequences)

| # | Decision | When | Options / consequences |
|---|---|---|---|
| U-D1 | Approve final -03 prompt + wave order: R1 method waves (1a simple APIs → 1b enterprise → 2 feeds → 3 HTML → 4 blocked) vs discovery-wave order S8→S10→S11→S12→S13 vs O1 S8 pilot (6 platforms) first | Now — gates all -03 work | R1: fastest template reuse, enterprise complexity isolated. S-order: mixes methods per wave, slower reuse. O1 pilot: one extra push/CI cycle, template defects surface on 6 connectors not 22. Reject all: -03 stays unapproved; B/C/E/F proceed unaffected |
| U-D2 | Prompt structure (R2): separate prompt per wave (dated IDs assigned at proposal) vs single prompt with per-wave pushes pre-authorized | With U-D1 | Per-wave: each push reviewable, failed wave strands nothing, more approvals. Single: fewer approvals, scope fixed before Wave 1 evidence exists |
| U-D3 | Robots/ToS policy for Zoho, UltiPro, Paycom + SmartRecruiters API host (F item 4 brief) | Before Wave 1b live verification (Zoho/UltiPro) and Wave 3 (Paycom); SmartRecruiters affects an implemented connector's label | Approve compliant access route → live verification proceeds per platform. Hold → platforms stay DOCUMENTED, waves proceed around them; coverage count caps below 78 until decided. Timing option: decide at Wave 1a approval (unblocks 1b fully) or defer to 1b gate (1a unaffected either way) |
| U-D4 | Auth-gated/restricted unblock paths (Kula, Paradox, JobBoard.io tokens; Comeet publisher token outstanding) | Wave 4 | Token/permission creation is never authorized by -03; each needs its own decision. Without them, 12 platforms stay BLOCKED-labelled — honest ceiling 66/78 implemented |
| U-D5 | S4 dispatch for wave-scale verification (diagnostic modes) | Per wave, if scale evidence wanted | Separate approval each time (standing rule); without it, scale claims stay disposable-PG16 labelled, hosted **not measured** |
| U-D6 | D-2 bands + V1 thresholds (C Gate 1) — indirect -03 effect | C Gate 1 | Bands bound skill displacement; -03 capacity citations use interim reserve until bands land. No -03 wave blocks on bands, but Wave 3+ capacity claims should cite accepted bands once set |

---

## 7. Proposed register entries (for owning coordinators to apply)

| Proposed ID | Dependency | Owner | Consuming gate | Status |
|---|---|---|---|---|
| DEP-D-05 | B versioned limiter/deadline contract (DEP-B-03) mirrored into -03 template at next wave boundary; pre-Gate-2 connectors re-verified | B publishes; D mirrors | D waves | Contract pending B Gates 1B–2 |
| DEP-D-06 | DEP-C-16 declaration fields (§2 table) adopted in -03 prompt; Wave 1a 15 platforms designated | D specs; C consumes | C Gate 2 coverage model; D Wave 1a | Fields drafted here; designations pending -03 approval |
| DEP-D-07 | Wave migration reservation + checkpoint section allocated at wave start/push preparation (§3/§5) | D coordinator + register | D wave acceptance | Protocol pass; first reservation at Wave 1a start |
| DEP-D-08 | Per-wave inflow evidence (postings/run, occurrences/posting, B/posting on disposable clones) delivered to E trigger calibration | D waves; E consumes | E Phase 0/triggers | Not measured until Wave 1a |
| DEP-D-09 | Robots/ToS policy decisions Zoho/UltiPro/Paycom/SmartRecruiters host (U-D3) gating live verification labels | F brief; Uzair decides | D Waves 1b/3; SR label | Blocked on Uzair |
| DEP-D-10 | M23 permission-basis citation per connector spec (§2 field); derivation flips only on F re-acknowledgement | F decides; D cites; C consumes | C Gates 2b–3; D specs | 0 classes permitted at record time |

Existing rows this record confirms without change: DEP-D-01 (B contract, pending), DEP-D-02 (C contract, gap → R-D2), DEP-D-03 (guard route, mechanism established), DEP-D-04 (per-wave migrations, protocol §3), DEP-C-15/16 (producer/consumer pair, §2), DEP-E-01 (Gate C after B Gate 2), DEP-F-03 (hosted pack extension, separate decisions).

---

## 8. What this record did not do

- Did not edit the dependency register, any review, code, branch, database or hosted state (scope: this record + README only).
- Did not re-verify platform feasibility or route classifications (D1/D2 workstreams own inventory/feasibility; route counts cited from the -03 review).
- Did not measure B Gate 1A benchmarks, C Gate 1 contract text, E Phase 0 anatomy, or F robots briefs — all **not measured** here, consumed as gate outputs when they land.
- Did not decide wave order, prompt structure, or robots policy (§6 U-D1…U-D3 are Uzair's).

**Evidence:** -03 review §2–§6; E S-6 coordination record §1–§5; dependency register (Gate 0 PASS log, DEP rows, migration table); -01 review Gates 1A/1B–5 + M11/M19/M27; -05 review Gate 1 duties + M10/M19/M23/M25; -04 review items 2/4/5 + F completion log; `0024_s7_coverage.py` (read directly); live worktree/checkpoint reads 2026-12-08.

Skipped: per-platform feasibility re-checks (D1/D2 own them), live `alembic heads` (Gate 0 already pass), and register-file edits (owning coordinators, §7). Risk: every -03 capacity/inflow figure cited before Wave 1a evidence is synthetic-width based — wave tenant evidence (DEP-D-08) replaces it; and if B Gate 1B selects the schema-bearing limiter, one more revision enters the landing-order queue ahead of later -03 waves, renumbering by protocol rather than by exception.
