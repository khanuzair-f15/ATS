# 25 — Track E Phase 5 Preparation: Integration Candidate Assembly & Verification

**Task:** Track E Decision-4 Task 6 (Phase 5 preparation, independent of M18).
**Prompt:** JI-PROMPT-2026-12-08-02 Phase 5 (preservation onto S1-green head,
fresh S1 PG16/17, cumulative guard operator patch).
**Mandatory skills read:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices.
**Status words:** pass / fail / partial / measured / estimated / not measured /
blocked. Every claim below carries its label; a result keeps its word every
time it appears. This document prepares Phase 5; it executes nothing, changes
no code, and authorizes no push, dispatch, or hosted step.
**Updated 2026-12-09 (remaining-findings execution, checkpoint §46):** §0
ground truth refreshed to Decision-4 closeout (`875b482`, collection 391;
393 after E-R07 tests), G7 PASS, E-R02 ratified complete; §2 recommends E's
deferred-overflow migration immediately after 0025 (B block shifts +1);
§3.3 records the complete Gate C matrix entering final S1 after rewiring;
§6.3 registers Track B physical staging inputs for G5. Push #6 approved
2026-12-09 15:08 IST and executing in parallel (Uzair directive).
**Updated 2026-12-09 18:07 IST (Uzair Decisions 1–5, checkpoint §48,
D-E-23/24/25, file 28):** push #6's first card expired unanswered;
re-issue approved (Decision 1) on the identical frozen `875b482`
package. **S11 + two-epoch weights retention approved** (Decision 2);
staging envelope ≤3 concurrent boards global + byte-aware (Decision 3,
B-owned); G5 completion criteria fixed as eight verifications incl. the
W1 251 B/job independent-ceiling warning + E-R01 re-proof (Decision 4).
E-R07 PG17 verified 57/57 (§48). §0/§2/§6 refreshed accordingly.
**Updated 2026-12-09 late (checkpoint §§49–54; push #10 preparation,
file 37):** §0 ground truth refreshed below. S11 measured + VA final
consumed (criteria 2+4 pass, Gate 5 condition; planning 189 B/job);
E-R01 re-proof pass with correction #2 (marginal 7,934); E-R09
reconciliation executed (105,219 pre-reserve scenario); E-R08 Option
(a) implemented both sides locally (E §53 pass; B49 reported complete
— integration + E-R10 close it); m_event measured (central 2,143
B/job) → **planning capacity 55,655** (60,631 central; D-E-32);
maintenance trigger 348 MiB (per-index REINDEX, W≈15 MiB). Pushes #8
(`366dcee4…`) and #9 (`c3da2222…`) landed; push #10 prepared onto
`c3da2222…`, approval pending. G5 partial; E-R06 armed.

## 0. Ground truth at preparation time (read back 2026-12-09)

| Fact | Value | Label |
|---|---|---|
| Gate 0 pin | `final-backend-integration` @ `e17b5633…`; `main` @ `58ba693e…` untouched | measured (file 09/12) |
| E worktree | `~/workspace/jobindex-q22/repo-ji02-storage`, branch `ji-2026-12-08-02-storage-retention`, HEAD `92d48ed` (§52) over `2b0d535` (§54) over `0a0a743`/`270729c` (§53) over `9b0150d`/`4fa63f9` over `b1fc261` (§51) over `0f30d51` (§50), plus push #10 preparation commits (file 37) | measured (`git log`) |
| E preservation | pushes #6 `d585f250…`, #7 `187e911e…`, #8 `366dcee4…`, #9 `c3da2222…` landed on `-e1` (all blob-verified); remote `-e1` HEAD re-verified `c3da2222…` via `call-read-tool list_commits` (file 37); **push #10 prepared, approval pending** (base `c3da2222…`) | measured — **re-verify remote HEAD before assembly** |
| E DB collection | **397** tests in `tests/db` at §52/§53 (393 + 4 lone-board DB tests; milestone reference — Phase 5 re-measures, never sums; scope `PYTHONPATH=$PWD:$PWD/src`) | measured |
| Decision-4 verdicts | PG16 full `tests/db` **368/368 twice consecutively**; PG17 affected **112/112**; Gate C **23/23 PG16 + 23/23 PG17** vs B14 `4bf5cd04`; E-R01 residual fixed (charge 1,451 B, capacity 28,906); pollution failures root-caused + fixed | measured (file 24, §45) |
| S1 guard today | `EXPECTED_DB_TEST_COUNT: "247"` in `.github/workflows/s1-postgresql-verification.yml` (line 18) | measured |
| E migration | `0025_storage_retention`, `down_revision="0024_s7_coverage"` — final, does not renumber | measured |
| Phase 4 verdicts | G1/G2/G3/G4/G6/G8/G9 pass; **G7 PASS** (Uzair Option 1, 2026-12-09); **E-R02 ratified complete** (8/8 safeguards); G5 partial (S11+VA consumed, criteria 2+4 pass Gate-5-conditioned; E-R01 re-proof pass w/ correction #2; E-R08 both sides local, integration+E-R10 pending; m_event central 2,143 → planning capacity **55,655**, D-E-32; Gate 5 realized density pending); G10 prepared; **E-R07 fixed + PG17 verified** (§46/§48) | measured (files 21/24/26/33–36) |
| Hosted | revision 0021, 152 jobs, extraction off; hosted quota + W1–W17 latency **not measured** | measured state / not measured metrics |
| Harnesses | PG16 `pg16-fresh` :55436, PG17 `pg17-fresh` :55437, disposable, left stopped | measured (files 07/08) |

Phase 5 exit (from file 20 G10): guard equals the measured integrated
collection, and a fresh S1 run is green on both legs at the integrated SHA.
Everything below is the procedure to reach that exit without improvising
numbering, wiring, or evidence at assembly time.

---

## 1. Integration candidate assembly sequence

### 1.1 Branch consumption order

Assemble on a fresh candidate branch cut from the pin
(`final-backend-integration` @ `e17b5633…`). Consume track work in this order;
each step lands only after the previous step's verification (§5) passes.
Preservation branches are consumed by blob-verified snapshot (push-files raw
bytes, per-file blob equality as hard stop, explicit staging, never
`git add -A`, never force-push, `main` never modified) — measured workflow,
unchanged from Phases 1–4. GitHub mechanics per JI-PROMPT-2026-12-09-01:
reads via `github call-read-tool` only; blob verification bulk via
`github-evidence-cache/verify_tree.py` (100% manifest comparison, cached
per immutable commit — no per-file `get_file_contents` loops); one
push-files call per milestone, check `permissions.list_pending` first,
record cards in `github-evidence-cache/PENDING_APPROVAL_REGISTER.md`.

1. **Base:** pin `e17b5633…` + Track A §37 attributed commit `4032085d…`
   (checkpoint `189ecd65…` = §37 base; Track A stopped permanently).
   Label: measured (file 12).
2. **Track E (-02):** consume `ji-2026-12-08-02-storage-retention-e1` at
   the push #6 landing (re-verify remote HEAD first; reconcile any sibling
   landing since push #6 before consuming; §46 commits ride the next
   verified milestone push). Brings 0025 + E 0026 deferred-overflow (§2),
   retention/admission code, checkpoint §40–§46. E lands first because
   0025 is the fixed head every later migration chains onto (D-E-09,
   measured decision).
3. **Track B (-01):** limiter chain + Gate C code (see §2 for numbers, §3 for
   test wiring). B lands second: Gate C claim SQL and the deadlock matrix
   were proven against B's C1 candidate, and C's sequencing is
   E0025→B→C (measured, C commit `67cb672`).
4. **Track D (-03):** connectors + coverage migrations (Wave 1a, then 1b).
   D code has zero edits to `db/ingestion.py` by rule (measured protocol,
   file 06 §4.2); its ingestion paths feed E admission gates, so D lands
   after E+B seams exist.
5. **Track F (-04/-06):** M-F1/M-F2 (+ internal F chain, §2.3). F consumes
   E's 0025 size signal (R-4); no parallel ops table.
6. **Track C (-05):** skill schema when Gate 3a lands (M18 pending, C7 gated
   on DEP-C-32 + E0025→B→C sequencing). C lands last among schema tracks;
   until Gate 3a, the candidate carries C's §38 checkpoint record only, and
   G5 stays partial (§6). Label: blocked on C Gate 3a, not on Phase 5.

Code-seam ingestion order inside the assembled tree stays
**-02 lookup → -01 staged persistence → -05 hook → -03** (measured contract,
file 15 Q3). Assembly order above respects it: no step may land a seam
consumer before its seam provider.

### 1.2 Checkpoint merge procedure (§37 → §50)

`IMPLEMENTATION_CHECKPOINT.md` is append-only by section. Measured claims in
the worktrees today:

| Section | Owner / content | State |
|---|---|---|
| §37 | Track A final acceptance (S1 run 47900828363) | landed in base `4032085d…` — measured |
| §38 | Track C Gate 0 PASS | in C worktree (`## §38`) — measured |
| 39 / 39.1–39.15 | Track B (-01) Gate 0→Phase D | in B worktree (`## 39.`, subsections 39.1…39.15; F commits already cross-reference "B section 39.15") — measured |
| §39 | Track C Gate 1 partial acceptance | in C worktree (`## §39`) — **numbering collision with B 39** — measured |
| §40 | E Phase 0 anatomy | E worktree — measured |
| §41 | E Phase 1 (S-3 + P2 + U-09) | E worktree — measured |
| §42 | E Phase 2 (0025 + P1 + W1–W17) | E worktree — measured |
| §43 | E Phase 3 Gates A–B | E worktree — measured |
| §44 | E Phase 4 (G1–G10, E-R01…E-R06) | E worktree — measured |
| §45 | E Decision-4 closeout (G7 PASS, E-R02 ratified) | E worktree — measured (supersedes the Phase 5 reservation below) |
| §46 | E remaining findings (E-R07 fix, §2/§3/§6 records) | E worktree — measured |
| §47 | E G5 M18 consumption (measured re-base, storage-decision table) | E worktree — measured (2026-12-09; occupies the slot §46 recommended for C Gate 1 — spine shifts +1, coordinator confirms) |
| §50 (recommended) | **E Phase 5** — integration candidate + S1 result | to be written at Phase 5 close; coordinator allocates |
| §DRAFT-03 | D Wave 1a | D worktree, number unallocated — measured |

Merge procedure:

1. **Resolve the 39 collision first, before any merge.** Recommended
   resolution (coordinator confirms): B keeps **39** (its 39.1–39.15
   subsection cross-references from F make renumbering B the expensive
   option); C's `§39` renumbers to **§48** at assembly (E §45/§46/§47
   now occupy the originally recommended §46/§47 slots — Decision-4
   closeout, remaining findings, G5 M18 consumption, measured), C's
   `§38` stands. D's `§DRAFT-03` allocates the next free number after
   §48 (**§49** recommended); F sections allocate after that; E Phase
   5 writes **§50** (recommended).
   Final spine: §37 → §38 → 39 (B) → §40 → §41 → §42 → §43 → §44 →
   §45 → §46 → §47 (E G5) → §48 (C Gate 1) → §49 (D) → §50 (Phase 5)
   → F. Label: collision measured; resolution recommended,
   coordinator-owned.
2. Three-way merge per track with the `4032085d…` checkpoint blob as base.
   Expected conflicts are EOF appends only. Resolution rule: **union in
   numeric section order; no existing section text is edited, reflowed, or
   re-wrapped** (surgical-change rule).
3. After each track's checkpoint merge, verify: (a) section-header list is
   strictly increasing and duplicate-free (`grep -n '^## '`), (b) per-section
   diff against the source worktree section is empty (byte-identical
   section bodies; only the C §39→§48 header line and any coordinator
   allocation header may differ, each recorded in the Phase 5 section), (c) no section from
   the base tree changed.
4. The Phase 5 section (§50 recommended) is written last, by E, recording:
   candidate SHA, per-track consumed SHAs + blob-verification result,
   checkpoint allocation table as merged, migration final chain (§2),
   measured collection (§4), S1 run ID/legs, and the limits register (§7)
   verbatim. It claims nothing §5 did not measure.

### 1.3 Problem-register merge (base `db3c325f…`)

- Base = B's register blob `db3c325f…` (B1 landing `0ccba171…`); PERF-06/07/08
  status updates in that base **must survive** (measured requirement,
  file 12). At assembly, first resolve and record the register file path +
  blob SHA from the B1 commit (the Task 6 brief names the blob; the path is
  verified, not assumed).
- Merge rule: start from `db3c325f…`; each track appends **only its own**
  register entries (E adds E-R01…E-R06 dispositions + Phase 5 entries; B/C/D/F
  likewise). No track edits another track's entries; status changes to
  shared IDs (PERF-06/07/08) are B-owned, E/C/D/F reference them.
- Verify: register diff vs `db3c325f…` shows only additions + B-owned status
  lines; every permanent problem ID present in any source register is
  present exactly once in the merged register (complete-set check, counted,
  not eyeballed).

### 1.4 Shared-file ownership table

Measured overlaps (diff vs `4032085d…` per worktree, this session). Owner =
the track whose version wins on conflict; other tracks re-apply their hunks
on top and re-verify. Coordinator arbitrates anything not listed.

| File | Touched by | Owner / rule |
|---|---|---|
| `IMPLEMENTATION_CHECKPOINT.md` | A, B, C, D, E, F | §1.2 procedure; nobody owns the whole file |
| Problem register (blob `db3c325f…`) | B base; all append | §1.3 procedure |
| `migrations/versions/*.py` (new) | E 0025; B 0026–0030; D coverage; F M-F1/F2; C schema | §2 central allocation; each file single-owner |
| `migrations/README.md` | E (+ all at allocation) | E base; coordinator appends final chain table at allocation |
| `src/jobindex/db/ingestion.py` | E (tombstone lookup, ~5 lines/path); B staged persistence; C promotion hook; D **zero edits by rule** | E owns lookup seam (`ingestion.py:642-654` region per file 15); B/C land their hunks in ingestion order -02→-01→-05; D never edits |
| `src/jobindex/db/greenhouse_ingestion.py` | E (lookup seam) | E |
| `src/jobindex/db/retention.py` | E only | E |
| `src/jobindex/db/models.py` | E (0025 models); B/C schema models at their landings | E base; B/C add only their tables' models |
| `src/jobindex/cloud/ratelimit.py`, `worker.py`, `queue.py` | B (limiter/worker); E touched `worker.py`/`queue.py` (Gate C finalize obligation) | B owns limiter; E's finalize-obligation hunk re-applied on B's worker and re-verified by Gate C matrix (§3) |
| `src/jobindex/cloud/strategy_worker.py`, `scheduler/*` | E | E (F scheduler-secret migration is schema-only; no code conflict expected — verify at F landing) |
| `tests/db/conftest.py` | E (protected set incl. `q26_deployment_125k`) | E base; B/C/D/F test additions must not weaken DSN guards (hard rule) |
| `tests/db/gatec_schema_fixture.py`, `test_gatec_cross_system_db.py` | E (B code loaded cross-worktree today) | §3 rewiring; E owns, B reviews |
| `.github/workflows/s1-postgresql-verification.yml` | E + D diffs touch it; guard value is operator-patch territory | **Operator patch only** (§4.2); no track lands workflow changes via GitHub App |
| `docs/schema.md` | E, B, F | Coordinator merge: E 0025 section, B limiter section, F hardening section, in migration order |
| `docs/coverage.md`, `docs/platforms.md` | D | D |
| `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md` | E, D | Coordinator: take union; plan is reference, not gate evidence |
| `tests/test_schema_parity.py` | E (+ B/C/F parity additions) | E base; each schema track extends parity for its tables (§2.4) |

---

## 2. Migration central allocation procedure (after 0025)

### 2.1 Provisional inventory (measured in worktrees today)

| Provisional | File (worktree) | Declared `down_revision` | Internal chain |
|---|---|---|---|
| 0025 (final) | `0025_storage_retention.py` (E) | `0024_s7_coverage` | fixed head |
| E 0026 (provisional) | `0026_fetch_run_deferred_overflow.py` (E, §45) | `0025_storage_retention` | adds `fetch_run.deferred_overflow` (E-R02 safeguard 1/6); **recommended final 0026, immediately after 0025** (§2.2) |
| B 0026 | `0026_limiter.py` (B phase-d) | `0024_s7_coverage` | → 0027 |
| B 0027 | `0027_enrichment.py` (B) | `0026_limiter` | → 0028 |
| B 0028 | `0028_cluster_canonical_fix.py` (B) | `0027_enrichment` | → 0029 |
| B 0029 | `0029_limiter_wal_opt.py` (B) | `0028_cluster_canonical_fix` | → 0030 |
| B 0030 | `0030_staged_ingestion.py` (B Phase D) | `0029_limiter_wal_opt` | B tail |
| D 0026 | `0026_wave1a_coverage.py` (D) | `0024_s7_coverage` | **collides with B 0026** |
| D Wave 1b | coverage rows landed locally (D commit `46908a4`); no second coverage file in D tree today | — | verify at assembly: rows inside 0026 file or a second migration owed |
| F M-F1 | `f06_mf1_publication_policy.py` (F wse) | `0026_scheduler_secret` | F-internal |
| F M-F2 | `f06_mf2_privilege_hardening.py` (F wse) | `0024_s7_coverage` | → mf4 |
| F mf4 | `f06_mf4_operational_roles.py` (F wse) | `f06_mf2_privilege_hardening` | F-internal |
| F WS-A/B | `0026_publication_policy.py` (wsa), `0026_scheduler_secret.py` (wsb) | `0024_s7_coverage` | provisional duplicates of M-F1 line — F linearizes internally before allocation |
| C schema | no migration file yet (C tree head = 0024) | — | Gate 3a measured (stop-and-report); **S11+2-epoch approved 2026-12-09 (D-E-23)** — C schema now sequences behind S11 artefact-residency implementation + 2-epoch compatibility verification; allocates at landing (see §2.2 C row) |

### 2.2 Allocation rule and renumbering table

Rule: **final number = position in landing order after 0025.**
**Recommendation (Uzair directive 2026-12-09, finding 3; E §45/§46): E's
deferred-overflow migration takes the slot immediately after 0025** —
final `0026_fetch_run_deferred_overflow`, `down_revision` already
`0025_storage_retention` (measured in E tree; Decision-4 proof ran the
explicit 0024→0025→0026 chain on both engines). Rationale: it is a
single-counter E-R02 safeguard migration in E's own landing block, already
chained and verified; placing it first keeps E's schema contiguous and
leaves the B block contiguous behind it. The B block therefore shifts +1
(provisional 0026–0032 after the B36/B37 merge renumber → final
0027–0033) keeping internal order; B edits
are the renumbering mechanics below plus `down_revision` of the block head
→ `0026_fetch_run_deferred_overflow` (supersedes file 15 required change
1's target, which named 0025 before E 0026 existed). Every later block
renumbers to the next free numbers in the order D → F → C (coordinator may
swap D/F/C by readiness; the renumbering mechanics are identical).
Renumbering a migration means: rename file, set `revision` to the new id,
set `down_revision` to the predecessor's final id, update every in-repo
reference (tests, fixture, docs), and re-run §2.4 verification. Content
(upgrade/downgrade bodies) is never edited during renumbering except the
RLS parity additions in §2.4, which are recorded as separate, reviewed
hunks. **No track renumbers unilaterally before central allocation** —
provisional files keep their names until the coordinator allocates.

Default allocation (coordinator confirms at assembly):

| Final | Source provisional | `down_revision` (final) | Notes |
|---|---|---|---|
| 0025 | E 0025 | `0024_s7_coverage` | unchanged |
| **0026** | **E 0026_fetch_run_deferred_overflow** | `0025_storage_retention` | **recommended slot (finding 3)**; already chained + verified in E tree (Decision-4) |
| 0027 | B 0026_limiter | `0026_fetch_run_deferred_overflow` | B block head; renumber + lineage edit |
| 0028 | B 0027_enrichment | `0027_limiter` | renumber only |
| 0029 | B 0028_cluster_canonical_fix | `0028_enrichment` | renumber only |
| 0030 | B 0029_limiter_wal_opt | `0029_cluster_canonical_fix` | renumber only (remote B14 blob carries provisional lineage — measured, file 23; content unchanged) |
| 0031 | B 0030_staged_ingestion | `0030_limiter_wal_opt` | Phase D; lands only with its Phase D approval scope |
| 0032 | B 0031_partitioned_dedup_proto (B36) | `0031_staged_ingestion` | provisional 0031 in B limiter tree (read back 2026-12-09); renumber only |
| 0033 | B 0031_staging_bound (B37) | `0032_partitioned_dedup_proto` | **collision at provisional 0031** (B36 vs B37, both read back); B37 renumbers to **0032 at B merge** (down B36 0031), central final **0033** after the E-0026 shift; up/down/re-up verified PG16 by B, PG17 rides V1 |
| 0034 | D 0026_wave1a_coverage | `0033_staging_bound` (or B tail if later B migrations deferred) | data migration; content unchanged |
| 0035 | D Wave 1b coverage | `0034…` | **only if** Wave 1b rows are not already inside the 0034 file — verify by reading the D file at assembly; if rows are inside, 0035 is skipped and later numbers shift down |
| 0036 | F M-F1 publication policy | predecessor final | F first linearizes mf1/mf2/mf4 + scheduler-secret into one internal order and presents it; coordinator numbers the linearized sequence |
| 0037 | F M-F2 privilege hardening | `0036…` | + mf4 as 0038 if F presents it as a separate migration |
| 0038/0039 | C skill schema (S11) | predecessor final | **S11 sequencing (D-E-23):** dictionary/alias/mapping/weights residency moves to versioned artefacts (approved infrastructure only; manifest hashes; fail-closed load); the DB-resident C schema shrinks to per-job skill evidence + indexes + epoch/provenance state — exact table set is C's Gate 3b design output, **not measured yet**. Migration count (1 vs 2) finalizes at C landing after: (a) S11 implementation, (b) 2-epoch compatibility verification (cursor validity, historical-epoch guarantees, rollback, reproducibility, security — stop-and-report on incompatibility), (c) Gate 5 realized measurement (D-E-25). C migration(s) must not be authored against the as-built 16.727 MiB schema. Until C lands, the chain tail is F's |

Dependent references to reconcile at allocation (complete-set grep, not
eyeballed): Gate C fixture chain (Decision-4 chained B 0026 on E 0026 in
the test fixture — becomes final 0027 on 0026, §3.2), schema-parity tests,
`migrations/README.md` chain table, `docs/schema.md` section order, S1
workflow migration step (operator patch, §4.2), F scheduler-secret
provisional `0026_scheduler_secret` (renumbers inside F linearization),
D coverage file name/revision. If B's staged-ingestion migration
(provisional 0030) is not in the Phase 5 candidate scope, the B block ends
at final 0030 (B36/B37 ride the staged scope) and D/F/C numbers shift
down by three. The table is
regenerated from the actual landing set at assembly — the rule, not these
exact numbers, is the binding part. Label: recommendation recorded
(finding 3); final numbers **not measured** until allocation executes.

### 2.3 Explicit-revision chain verification (PG16 + PG17)

Bare `alembic upgrade head` is **forbidden** (retired 0018 terminal:
the revision graph has two terminals, `0024_s7_coverage` lineage and retired
`0018_task_e_eligibility_flag`; measured, file 06 §8.1). All steps use
explicit revisions, on fresh disposable databases on **both** engines
(PG16 :55436, PG17 :55437), heavy runs serialized (shared VM; contended
results labelled contended, never acceptance).

1. Fresh DB per engine; pre-create roles `anon`, `authenticated`,
   `search_reader`, `search_limiter` (the enrichment migration's REVOKE
   is unconditional — measured, Gate C fixture; final 0028 under §2.2).
2. Upgrade stepwise, one explicit revision at a time:
   `… → 0024_s7_coverage → 0025 → 0026 (E deferred-overflow) → 0027 (B
   limiter) → … → final`. Record exit code and `alembic_version`
   read-back after **each** step.
3. Retired-0018 handling: verify `alembic heads` output matches the
   expected terminal set for the final tree (the 0018 branch stays retired
   via `0020_retire_0018`; its guard cases — populated set exactly
   `{0019_combined_filter_index}`, empty-set legitimacy rules — are covered
   by the existing migration test matrix; re-run those tests, do not
   re-derive them). Any unexpected head = hard stop.
4. Downgrade stepwise from final back to `0024_s7_coverage`; verify each
   step's read-back and that downgraded tables are gone (per-relation
   inventory diff vs the 0024 inventory).
5. Re-upgrade to final; repeat the full cycle **twice** per engine
   (Phase 4 G6 precedent: 2 cycles, parity per cycle — measured pattern).
6. With data present: seed representative rows at 0025 (tombstones,
   reservations) and at each later head that adds tables, then run one
   downgrade/re-upgrade cycle; data in surviving tables must be intact;
   data in dropped tables is lost **by design** and recorded as such
   (G6 precedent for 0025 tables).
7. Per-relation before/after inventories (`pg_total_relation_size` per
   table/index) recorded at final head on both engines; totals reconciled
   inside the 400 MiB model inputs (§6) — inventories are inputs to G5,
   not a capacity claim by themselves.
8. Schema-parity tests (`tests/test_schema_parity.py` + per-track parity
   additions) green at final head on both engines.

Pass = all steps exit 0, read-backs exact, inventories reconcile, both
engines. Anything less is partial with the failing step named.

### 2.4 RLS / revoke parity checklist (per migration, both engines)

Pattern = 0021/0022/0025 shape (measured; Supabase skill: RLS on every
exposed-schema table, grants ≠ RLS, views need `security_invoker`):

- [ ] Every new table: `ENABLE ROW LEVEL SECURITY`, **no policies**
      (deny-by-default; app access is via the service role path only).
- [ ] `REVOKE ALL … FROM PUBLIC` on every new table/sequence.
- [ ] Role-guarded revokes for `anon`, `authenticated`, `search_reader`,
      `search_limiter` (guard = revoke only if role exists, matching
      0025's shape; B's 0026 gains these at integration — file 15 required
      change 2, B5 implemented locally, re-verify on the final file).
- [ ] No new view without `WITH (security_invoker = true)`; no new
      `SECURITY DEFINER` function without recorded justification + auth
      check in body (none expected in 0026–0036; verify by grep).
- [ ] Enum types: none created by 0025/E-0026/B chain (text + CHECK —
      measured, file 15 Q4; E 0026 adds one integer counter only); C
      schema must declare any new type explicitly at allocation
      (collision check vs existing types).
- [ ] Parity probe per engine: for every new table × every role
      (anon/authenticated/search_reader/search_limiter): SELECT/INSERT/
      UPDATE/DELETE denied; RLS enabled flag true; policy count 0.
      Phase 4 recorded this as `f|f|f|f` per role on both engines —
      reproduce the same probe shape at final head.
- [ ] Downgrade drops objects in reverse dependency order and leaves no
      orphan grants (verified by the §2.3 step-4 inventory diff).

---

## 3. Gate C test wiring to integrated B code

### 3.1 Current state (measured, `cd69059` → `875b482`)

- `tests/db/gatec_schema_fixture.py` builds `/tmp/gatec-migrations` by
  copying E's `migrations/` and copying B's `0026_limiter.py`,
  `0027_enrichment.py`, `0028_limiter_wal_opt.py` out of the
  `track-b-wal-opt` worktree, patching `down_revision`/`revision` in the
  copies only. Builds DBs `e_gatec_pg16`/`e_gatec_pg17` on the provisional
  chain 0024→0025→0026→0027→0029 (0028 cluster fix skipped in the test
  chain; remote 0029 lineage recorded).
- `tests/db/test_gatec_cross_system_db.py` loads B's C1 candidate by file
  path (`GATEC_B_RATELIMIT` env, default
  `…/track-b-wal-opt/src/jobindex/cloud/ratelimit.py`) via `importlib`,
  and records the candidate SHA from that worktree's HEAD.
- Evidence on this wiring: G2 matrix 23/23 PG16 + 23/23 PG17 vs C1
  `0ec4497ed234` (file 21); B14 re-run rows X1,X2,X5,X7,C1,C2,C4,C8 green
  both engines vs preserved `4bf5cd04` (file 23); Decision-4 full matrix
  **23/23 PG16 + 23/23 PG17 vs B14 `4bf5cd04`**, deadlock delta 0, after
  chaining B 0026 on E 0026 in the fixture (file 24, §45). Label: measured
  — but measured against a **cross-worktree candidate**, which is the
  E-R03-class caveat: the integrated tree has never run this matrix
  against its own B code. That is exactly what Phase 5 must close.

### 3.2 Rewiring procedure (at B landing, §1.1 step 3)

1. Delete the copy/patch logic from `gatec_schema_fixture.py`: the fixture
   builds from the candidate tree's own `migrations/` directory at the
   **final allocated chain** (§2.2), explicit revisions only. The
   renumbering record in the fixture header is replaced by a pointer to
   §2.2 of this file + the Phase 5 checkpoint section.
2. Replace file-path import with a normal package import
   (`from jobindex.cloud.ratelimit import …`); remove the
   `GATEC_B_RATELIMIT` env override. Candidate identity = candidate HEAD
   SHA (recorded in the test output header, replacing `_b_candidate_sha()`'s
   worktree probe).
3. Keep H1–H9 hooks test-side (they are test code, not B code — measured,
   test header); keep the 0027-arbiter fix (`ON CONFLICT DO NOTHING`,
   both-schema safe — measured, file 21).
4. Re-run the **full** 23-row matrix (X1–X8 + C1–C10) on PG16+PG17 against
   integrated B code — not only the 8 re-run rows — because the integrated
   B tree includes 0028/0030 and the Phase D composition changes, i.e. the
   candidate changed beyond B14. Rows X1,X2,X5,X7,C1,C2,C4,C8 remain the
   minimum if the coordinator accepts the B14 evidence as covering the
   unchanged subset; full-matrix is the recommended default (ponytail:
   the matrix already exists; running all 23 costs minutes, arguing about
   subsets costs more). Deadlock delta 0 + I1–I6 + invariant sweep clean,
   per file 19.
5. If integrated B code differs from `4bf5cd04` in `ratelimit.py` blobs,
   record the blob diff in the Phase 5 section; any advisory-lock positioning change
   re-opens G2 in full (no partial credit).

### 3.3 S1 collection inclusion decision

**Recorded directive (Uzair, 2026-12-09, remaining finding 4): the
complete Gate C matrix enters final S1 verification after rewiring to the
integrated repository's own code and migration chain.** Decision:
**include** the Gate C file
in the S1 `tests/db` collection once rewired, because S1's contract is
"full `tests/db` at the candidate head, twice per leg" — an excluded
cross-system matrix would leave the highest-risk integration surface
outside CI. Inclusion requires one adaptation: S1 provisions its own
database and migrates to head; the Gate C tests must therefore run against
the S1-provisioned DB at final head (schema built by S1's migration step),
not against prebuilt `e_gatec_*` databases. Concretely: the fixture script
remains a local-build tool; the test file takes its DSN from the standard
conftest path like every other `tests/db` file, and a session-scoped guard
asserts the connected DB is at the final revision (fail loudly, never
skip silently, if not).

Fallback if the coordinator excludes Gate C from S1: the exclusion must be
explicit (named deselect in the workflow or a `pytest.mark` exclusion with
reason), the guard count (§4) is measured **with** the exclusion applied,
and the Phase 5 section records Gate C as locally-verified-only with the
re-run evidence from §3.2 step 4. Silent exclusion (file present but
collecting 0) is a hard failure of the §4 complete-set check. The
directive above makes inclusion the default; exclusion needs a recorded
coordinator decision against it.

---

## 4. Collection re-measure + cumulative operator patch

### 4.1 Re-measure procedure (G10)

On the frozen integration candidate (after §1 assembly, §2 allocation,
§3 rewiring — in that order; measuring earlier measures a tree that will
not ship):

1. Pin identity: `PYTHONPATH=<candidate>/src`, venv python, `NO_PROXY`/
   `no_proxy` sanitized to `127.0.0.1,localhost` (E5 lesson: bracketed
   `[::1]` entries break httpx — measured, file 15 Q6).
2. `pytest tests/db --collect-only -q` → record the count **and** the full
   node-ID list to an evidence file. Never sum per-track counts
   (E 393 / D 277 / F 302 are inputs, not the answer — file 20 G10).
   Current E-only reference: **393** measured at `85f588f` (391 at
   `875b482` + 2 E-R07 tests; includes Gate C 23). The integrated count
   is **not measured** until this step runs.
3. Complete-set checks: no duplicate node IDs; every `tests/db/test_*.py`
   file in the candidate contributes ≥1 node (catches silent exclusion,
   §3.3); Gate C file contributes exactly 23 (or the §3.3 exclusion is
   recorded and the count reflects it).
4. Repeat collection after any candidate change; the guard number is only
   as good as the last freeze. Freeze = no test-file changes after the
   measured collection; any later test change re-runs this section.

### 4.2 Cumulative operator patch (contents + route)

One patch, pushed manually by Uzair (workflow files cannot go via the
GitHub App — measured constraint, Phases 1–4). Contents:

| Component | Owner | Content |
|---|---|---|
| S1 guard | E supplies the number | `EXPECTED_DB_TEST_COUNT: "247"` → measured integrated count from §4.1 (single-line change, workflow line 18) |
| SEC-14 | F | F-owned workflow component (F security register item); F supplies the exact diff |
| WS-A role step | F | F-owned workflow role-provisioning step; F supplies the exact diff |

Route: coordinator assembles the three components into one patch file +
apply instructions; Uzair applies and pushes it himself; coordinator
read-backs the pushed workflow blob (guard value + SEC-14 + WS-A present,
no other workflow drift) before S1 dispatch (§5). E's responsibility ends
at supplying the measured guard number and verifying the read-back; E does
not author SEC-14/WS-A content. Label: route measured (operator patches
§30/§33 precedent); patch contents **not measured** until assembled.

---

## 5. Integration verification gates

Run in order; heavy DB gates serialized in a quiet window (shared VM,
~1.5 cores; contended runs are labelled and re-run, never accepted —
measured discipline from Phase 4: the 359/361 in-suite result with 2
pollution failures passing fresh-solo is the cautionary precedent, and S1
is the timing authority).

| # | Gate | Pass criteria | Label today |
|---|---|---|---|
| V1 | Migration chain (§2.3+§2.4) | 2 cycles × PG16/PG17, explicit revisions, parity probe clean, inventories reconcile | not measured (final chain does not exist yet) |
| V2 | Gate C matrix on integrated B (§3.2) | 23/23 both engines, deadlock delta 0, I1–I6, sweep clean | not measured on integrated code (measured vs candidates `0ec4497`/`4bf5cd04`) |
| V3 | Full `tests/db` regression, PG16 + PG17, quiet window | all green in-suite; any failure reproduced fresh-solo and dispositioned with cause evidence (pollution class named, not hand-waved); zero unexplained | not measured on candidate (E-tree precedent: 368/368 twice, pollution root-caused — file 24) |
| V4 | Offline suite + units | green with sanitized `NO_PROXY`; E5 36-failure disposition stands (env artifact — measured, file 21 G8) | partially measured (E tree); candidate run not measured |
| V5 | W1–W17 correctness on candidate | benchmark-offline validators + `test_search.py` relevance suite green on the frozen candidate (Phase 2 gate shape, file 13d); +509 promotion result-set acceptance (U-10b) re-confirmed | correctness measured on E tree; candidate run not measured. **Latency: not measured** (G9 boundary; S4 needs its own approval, not dispatched here) |
| V6 | Invariant + lifecycle sweeps (G4 set) | all sweeps 0; promotion/rediscovery green on candidate | not measured on candidate |
| V7 | Reconciliation + crash injection (G6 set) | zero phantom bytes on every crash path at final head | not measured at final head |
| V8 | Operator patch read-back (§4.2) | pushed blob verified: guard = §4.1 count, SEC-14 + WS-A present | not measured |
| V9 | **S1 dispatch by Uzair** | `s1-postgresql-verification.yml` `workflow_dispatch` at candidate SHA; both legs green (PG16 + PG17, collection ×2 per leg incl. complete Gate C matrix per §3.3, migration cycle PASS); run ID/URL recorded in Phase 5 section | not measured — **Phase 5 exit** |
| V10 | Preservation of candidate | milestone push via queue (raw bytes, blob equality, remote HEAD re-verified, sibling landings reconciled); Phase 5 section + register + handoff updated | not measured |

**Hosted adoption is not a Phase 5 gate.** It remains a separate prompt
requiring: fresh 0021 backup, clone rehearsal at hosted scale, hosted
quota accounting (incl. WAL/backups), maintenance window, and Uzair's
explicit approval (D-E-15). Phase 5 evidence must not be cited as hosted
evidence; hosted stays 0021/152 jobs/extraction off throughout.

---

## 6. G5 / M18 consumption path (trigger finalization)

G5 is the only Phase 4 gate still partial. Phase 5 does not fake it: the
candidate ships with `trigger_constants_frozen=False` unless the storage
decision lands and this section executes.

**Update 2026-12-09 (M18 consumed, checkpoint §47, file 27):** C Gate 3a
S1 delivered the eight-field measured set. Fixed **16.727 MiB**
one-dictionary / **26.422 MiB** coexistence (simulated re-issue) —
**breaches the D-2 8 MiB ceiling; stop-and-report triggered**. Marginal
s(1)=196.12–196.77 B/job measured at 6.03 skills/job (pass ≤200,
corpus-conditional); W1-density projection ≈251 B/job (**projection**).
Displacement @p=1 fails all D-2 ceilings as-built. E re-based planning
inputs on the measured set (251 B/job projection charge; fixed
16.727/26.422 MiB; admission marginal 5,626; supersedes 182 B/job +
10.91/13.06 MiB estimates) and the E-R06 guard **stays armed** — a
breaching set is consumed for planning, never for freezing. Decision
table (file 27 §3/§5): **S11 artefact-residency (≈2.8 MiB; +2-epoch
≈1.25) is the only option passing all ceilings at p=1**; S8-stack
(≈7.87 MiB) fails displacement at p=1, feasible only with p≤0.5
coverage; S4 amends the ceilings. **Storage decision made
2026-12-09 18:07 IST (D-E-23): S11 + two-epoch weights retention
approved**; full coverage p=1 remains the target (no automatic 50%
cap); the ≈1.25 MiB S11+2-epoch fixed figure is estimated, not
acceptance. **G5 completion criteria (D-E-25)** — all eight must
verify on C's Gate 5 realized set: (1) fixed overhead normal +
coexistence; (2) marginal B/job at realized density; (3) all four
D-2 ceilings; (4) independent 200 B/job limit (**W1 ≈251 B/job
projection exceeds it even where displacement passes — binding
warning**); (5) matching correctness/coverage/latency; (6) artefact
loading/integrity/runtime costs; (7) integrated limiter+staging+
retention storage; (8) global concurrency + aggregate
dormant-generation bounds (envelope: ≤3 boards global, byte-aware,
D-E-24). Any binding-ceiling failure → stop-and-report, no silent
relaxation. **E re-proves E-R01 reservation coverage on the final
schema + realized inputs before §6.2 freezing.** Final displacement
re-derivation follows the Gate 5 set (final authority, D-2).

### 6.1 The eight-field M18 set — delivered values (C S1 §8)

1. **Dataset / revision basis** — C5 spec-build schema, dictionary v1
   artefact `3b9f3598…` (6,309 skills / 32,576 aliases / 6,828
   mappings); synthetic corpus seed 20261209, 50,000 jobs, 52.8%
   eligible. Label: measured (disposable PG16+PG17; hosted not
   measured).
2. **Marginal B/job** — s(0)=62.1, s(0.5)=129.1 (linear), s(1)=196.12
   PG16 / 196.77 PG17 at 6.03 skills/job; W1-density ≈251
   (**projection**).
3. **Fixed bytes by component** — alias 6.203, dictionary 4.906
   (trigram index 3.305), mapping 2.867, weights 2.609 @5 epochs,
   misc 0.140; total **16.727 MiB**; coexistence 26.422 (simulated).
4. **Index bytes** — trigram 3.305 MiB (main C5 underestimate);
   job GIN 942,080 B @26,390 eligible (≈35.7 B/eligible job, inside
   the marginal slope — never double-counted).
5. **Churn / workspace** — GIN +88.7% per 6,000-union update wave;
   REINDEX workspace ≈ index size; epoch publish 0.522
   MiB/epoch/dictionary retained.
6. **Coverage scenario** — p = populated-evidence share; displacement
   table per option in file 27 §3.2.
7. **Measurement method** — Gate 3a disposable PG16+PG17 (done);
   Gate 5 measured sustainable-capacity difference still final
   authority (corpus-shrink model governs, D-2 Option A).
8. **Ceiling verdicts** — fixed **fail** (>8 MiB); marginal pass
   (thin, corpus-conditional); displacement **fail all** @p=1 and
   p=0.5 as-built; stop-and-report **triggered**.

### 6.2 Trigger finalization steps (E, on storage decision + Gate 5 set)

Step 1 executed 2026-12-09 (file 27): eight fields verified complete;
as-built fixed breaches D-2, so consumption stopped at planning
re-base (E-R06 guard armed). Remaining steps execute only on the
**post-decision** measured set (selected option implemented by C,
Gate 5 realized values):

1. Verify the post-decision eight fields are complete and
   single-basis; reject partial sets (a missing field keeps G5
   partial — no estimated substitution).
2. Load measured values into `AdmissionConfig`
   (`skill_measured=True`, `skill_bytes_per_job`, `skill_fixed_bytes`
   from fields 2–3, scenario p from field 6 recorded alongside).
3. Run `assert_trigger_constants_freezable()` (E-R06 guard, measured code
   in `retention.py`): it raises while skill bytes are unmeasured, while
   per-job > **200 B** (D-2 ceiling), or while fixed > **8 MiB** (D-2
   ceiling). D-2 displacement ceilings (7,900 / 8,400 / 7,300 / 11,200,
   independent maxima) and the 400 MiB budget remain binding; a guard
   raise = stop-and-decide to Uzair, never a constant tweak.
4. Reconcile the limiter reservation (DEP-E-S5: 9.28 MiB conservative
   provisional @10k, range 5.2 estimated–9.28 measured, disposition
   accepted 2026-12-08 15:43 IST) against the integrated
   `pg_database_size` decomposition at final head (rate tables named in
   reconciliation per G3 — measured); **no double-counting** (reservation
   vs measured rate-table bytes are the same bytes accounted once);
   account growth/index/expiration/cleanup/churn. Thresholds unchanged:
   400 MiB budget, T-S1 320, T-S2 360, tombstone 24/40 MiB, U-6 Option A.
5. Replace the M18 re-based planning allowance (251 B/job projection +
   measured as-built fixed 16.727/26.422 MiB — file 27 §2) with the
   post-decision measured values in capacity paths; re-derive Gate A
   ceilings and T-S1/T-S2 job-count equivalents (file 27 §3.3: size
   thresholds unchanged, job equivalents move); fold D wave
   inflow/width reports into λ̂ calibration notes.
6. Re-run: admission/quota/pressure suites + E-R01 coverage proof at the
   new constants (coverage must stay >1.0× with the measured skill term;
   E-R01 residual — lock-timeout deferred tombstones without reservation
   charge — re-checked under the new marginal).
7. Only then set `trigger_constants_frozen=True`, record the freeze in
   the Phase 5 section (or an addendum if M18 lands after Phase 5 close), and update
   register D-E-13/D-E-14 status. Until step 7, every capacity statement
   carries the interim allowance and its estimated label (E-R06).

### 6.3 Track B physical staging inputs (registered 2026-12-09, finding 5)

B Phase D staged persistence adds staging relations whose storage must
enter the G5 reconciliation distinctly from the limiter reservation.
**Delivered and consumed 2026-12-09 (B30, file 27 §7):**
physical peak 6.898 MiB @10k (heap 5.586 + indexes 1.219 +
generation 64 KiB; logical 4.871 MiB, 1.40×); full-run
transient 10.19 MiB pre-vacuum; 3-board concurrent 20.77 MiB;
retained floor 1.297 MiB post-VACUUM (heap fully reusable);
index high-water +0.851 MiB/cycle (5.51 MiB after 4 abandonment
cycles); orphan defect fixed by B (transactional supersession
delete); admission deferral bounded pass. PG16 only; hosted
not measured. The 6.84 MiB logical placeholder is superseded.
Original pending list (all five now measured):

1. **Physical allocation** — `pg_total_relation_size` of staging
   tables/indexes at peak (logical payload ≠ allocated pages).
2. **Reusable space** — free space inside staging relations after
   finalization deletes (DELETE creates reusable space, not physical
   reclaim; measured via relation size before/after + vacuum state).
3. **Abandoned-generation growth** — bytes held by generations abandoned
   by crash/fence loss between cleanup passes; bound = generation size ×
   generations per cleanup interval (cleanup cadence is B's contract;
   E consumes the measured bound).
4. **Concurrent peaks** — staging bytes under concurrent admissions at
   the admission concurrency the budget model assumes, incl. budget
   admission behaviour when staging + retained + reservations approach
   T-S1/T-S2 (fail-closed defers new postings; staging must not bypass
   S-1 accounting).
5. **Jobs displaced** — retained-job capacity consumed by staging at
   steady state + peak, in the D-2 corpus-shrink terms.

Consumption procedure (no double-counting): (a) staging relations are
distinct relations from `rate_domain`/`rate_reservation`, so staging
physical bytes are additive to the limiter reservation **only** as
measured relation bytes — the 9.28 MiB DEP-E-S5 reservation covers rate
tables only and must not absorb staging; (b) at final head, replace both
provisional reservations (limiter 9.28 MiB; staging now B30-measured physicals, file 27 §7)
with the §2.3 step-7 per-relation decomposition — each relation counted
exactly once; (c) transient peak enters trigger arithmetic as a peak
term, steady-state reusable space as a floor term, never both for the
same bytes; (d) abandoned-generation bound enters as a bounded additive
term with its cleanup-cadence basis stated. **Consumption
complete (file 27 §7):** capacity rows recomputed (S11
110,496 transient / 106,700 3-board @340 REINDEX p=1);
D-2 verdicts unchanged; T-S1/T-S2 job equivalents re-derived;
double-count check explicit (limiter = rate relations only,
staging distinct, tombstone sub-budget separate, peak/floor
never both charged). **Concurrency:** no proven scheduler
bound — planning uses measured 3-board peak; 5-board
sensitivity (34.62 MiB estimated) leaves 5.38 MiB headroom
(partial); freeze requires ≤3-board proof or accepted
deferral posture. **E ops items:** (1) periodic REINDEX
CONCURRENTLY / VACUUM FULL for staging indexes under approved
maintenance only (+0.851 MiB/cycle @10k, ≈+1.07 under
abandonment churn; suggested trigger >2× single-cycle floor
≈2.4 MiB @10k scale, calibrated at integration); (2)
generation-row retention (64 KiB floor) into E retention
scope; (3) dormant-source payloads ≤1 board/source via B
supersession/E pass. Reserve coefficient 0.001 (B, approved
2026-12-09, 12 s ceiling) is B's pairs-reserve input to the same
reconciliation.

**B37 addendum (2026-12-09 19:29 IST, file 32, D-E-28):**
the concurrency-bound proof is delivered at disposable PG16
scope — DB-enforced global envelope ≤3 boards AND ≤30 MiB
effective charges; bench peak charge 29.44 MiB (0/612 over
budget), peak staged physical **28.297 MiB**; FIFO held;
crash reclaim pass (drain 9.813 MiB). **Staging freeze term
= 28.297 MiB** (supersedes the 20.77 MiB unbounded row above
for freeze math; B30 observations stay visible as
measurements). Capacity REINDEX p=1 @340: 108,303 / 106,959
/ 108,601 (196.28 / 232.98 / VA-188.25 scenario, estimated
arithmetic); T-S2 headroom pass by construction; the
5-board sensitivity above is superseded (excess concurrency
defers FIFO). G5 #7 partial (integrated decomposition not
measured), #8 partial (PG17/hosted not measured). Ops:
drain 300 s / dormant TTL 3600 s provisional → hosted
re-measurement registered (adoption-gated); index
high-water trigger retained, recalibration **not measured**
(B37 reports no index split — record it at integrated
re-measurement). Residual (estimated): lone oversized board
peaks at its own transient; integrated re-measurement must
bench the largest in-scope board class or record the B36
boundary. Freeze input status: staging term closed at
disposable scope; freeze still waits C VA set + E-R01
re-proof + integrated re-measurement.

---

### 6.4 S11 measured consumption (2026-12-09, file 30)

C S11 measurement supersedes §6.1's as-built figures for
planning: fixed 0.625/0.633 MiB (pass), s(1) 196.28 @5.911
(pass thin) / 232.98 @W1 (fail), displacement pass all
measured points. Planning re-based (233 B/job, S11 fixed,
admission marginal 5,598). Freeze sequence §6.2 gains a
pre-step: **VA encoding decision** (delta-varint 188.25 @W1
measured, not adopted; E recommends adopt) before step 2's
constant derivation, then Gate 5 realized density, B37
envelope verification, and the E-R01 re-proof (procedure
frozen in file 30 §5). G5 criteria statuses: file 30 §1.
Register: D-E-26.

**VA approved (2026-12-09 19:20 IST, D-E-27, file 31):**
the pre-step decision is made — VA delta-varint under
S11 + two-epoch, full coverage, lossless/correctness/
security/historical guarantees binding, ceilings unchanged.
C owes VA implementation + physical-cost verification at
both densities (index overhead, update amplification,
runtime) + M24 re-verification. G5 marginal criterion
stays partial until the final VA measured set is accepted.
Freeze sequence: C VA set → capacity recompute → E-R01
re-proof → B37 consumption → freeze only if every binding
criterion passes. Register: D-E-27. **B37 consumption
complete 2026-12-09 (file 32, D-E-28)** — staging freeze
term 28.297 MiB; sequence now: C VA set → E-R01 re-proof →
integrated re-measurement → freeze.

### 6.5 E-R08 / E-R09 / E-R10 — final-verification concerns (2026-12-09, file 33, checkpoint §51)

Registered per Uzair Decision 3 (19:36 IST). B37
disposable-scope evidence is accepted (≤3 boards,
30 MiB charge envelope on the tested non-oversized
path, 28.297 MiB measured peak — **not** a universal
physical upper bound; criteria 7/8 partial until
integrated verification).

**E-R09 (executed, file 33 §2–§3):** files 30/32
capacity arithmetic omitted the Phase 0 fixed
job-related overhead F_base (byte-exact: REINDEX
9,846,755 B; as-generated 31,297,431 B). The 340 MiB
usable budget is a total-DB-size planning budget —
F is subtracted, not inside the definition. Corrected
capacities (REINDEX p=1, bounded staging peak,
T_tomb=0/m_event=0 headline): **105,219 VA scenario**
(supersedes 108,601), 104,930 @196.28, 103,628
@232.98; as-generated VA 79,468. The §6.3/§6.4
capacity figures above are superseded by file 33
§3.1; trigger equivalents: VA REINDEX 98,022 @320 /
112,416 @360 (size thresholds unchanged). The
complete equation (file 33 §2.4) names the unmeasured
terms the freeze must close: ΔF_schema, **m_event**
(retained change_event B/job — largest open term),
F_ops, T_tomb equilibrium, maintenance workspace W
(VACUUM FULL `job` estimated infeasible near budget;
per-index REINDEX workspace not measured). D-2
displacement verdicts unchanged.

**E-R08 (open, B-owned verification):** lone
oversized-board admission path. Acceptance: largest
supported board class benchmarked incl. overlapping
drain (both engines); unknown-size underestimate
path verified; global storage-aware admission proven
on empty staging near T-S2; bounded reservations
under retries/crashes/reclamation; safe deferral +
eventual progress; unprocessable class →
stop-and-report with supported-size boundary (no
silent ceiling increase). Executes inside the E-R10
combined run (step 4 below) + B bench of the largest
class.

**E-R10 named safeguard checks (section 57, file 40 —
folded in, no standalone re-audits):** S1 refresh/
reconcile clock separation under production-paced
cadence (refreshes at lone frequency for >=2 reconcile
bounds with reconciliation suppressed -> admission
fails closed at the 3600 s bound; decomposition age
reported separately from measurement age). S2
epoch-reset conservation under concurrent staging
drain + crash reclaim (outstanding == ledger +
operations at every reset; no double-count, no lost
charge). S3 combined peak: staging drain + prefix
backfill transient + REINDEX workspace concurrently
at near-T-S2 resident size -> combined accounted
never exceeds the 400 MiB hard budget; deferrals
distinct, progress eventual.

**B64 measured inputs (section 59, file 44 —
recorded, re-measured at E-R10):** staging index
high-water bounded 1.23 → 2.42 MiB stable (B30
growth observation superseded for freeze math by
this later bounded measurement; B30 numbers stay
on record); lone-100k peak physical 111.0 MiB vs
charges 162.42 MiB (ratio 1.46 — charge formula
conservative on B64 corpus; combined-peak run
re-justifies the staging reserve from the
integrated peak, single peak ≠ bound); prefix
backfill transient +445.6 B/job vs 435 planning
charge (+2.4%, inside maintenance batching;
recalibrate only on integrated re-measurement).
Resident semantics fixed §59 (staging bytes
excluded from resident, counted once via charges;
legacy rows fail lone closed until marker stamped)
— E-R10 combined-peak acceptance includes a
partially-staged lone board at measurement time
(no wedge, accounted identity exact).

**B final candidate + SUSET mirror (section 60,
file 45):** B candidate frozen at `3492041` (B73;
chain head `0035_reconcile_sweep`; B53 flag-OFF, B60
poll anchor, B61 sweep, B63–B65, B64 -07/-08/-09,
B73 SUSET fix; offline 1,434/1,434, DB 418/420 both
engines, 4 timing-class → controlled-load
re-verification at integration gate). B cumulative
DB collection **420** is a B-side reference only —
the integrated guard is re-measured once on the
assembled candidate, never summed across tracks.
Canonical E SUSET defect mirrored+fixed §60
(`deadlock_timeout` SETs removed; 40P01 classified
with timeouts; non-superuser regression 3/3 both
engines; E collection **412**). **E-R10 role
requirement:** the integrated run executes under
the candidate's final role grants (F positive
grants via operator patch), never superuser —
superuser execution masks SUSET/privilege defects
(B73/§60 evidence).

**E-R10 integrated physical-headroom measurement
(spec — executes at Phase 5 integrated
re-measurement, both engines, disposable; B37 bench
not duplicated):**

1. **Final-head slope re-measurement.** Fresh DBs at
   final explicit-revision head; two corpus sizes via
   production-path ingestion (change_event populated,
   churn wave: updates + closures + evictions).
   Measure: empty-DB size at final head (F_final,
   absorbs ΔF_schema), slope m_final, retained
   change_event B/job (m_event), per-relation
   decomposition (heap/index/toast per table+index,
   incl. staging index split for ops-trigger
   recalibration). Acceptance: file 33 §2.4 equation
   re-derived from final-head terms; modelled vs
   measured DB size residual ≤1 MiB at both points.
2. **Combined-peak run.** Concurrent: multi-source
   extraction incl. largest board class (E-R08),
   staging + drain overlap, tombstone pressure seeded
   toward the 24 MiB soft cap, skill epoch publish +
   GIN churn wave, reservation expiry + worker-crash
   reclamation, delayed maintenance (bloat window ≥
   one full churn cycle without REINDEX/VACUUM FULL).
   Sample `pg_database_size` + per-relation sizes at
   ≤5 s cadence. Acceptance: peak total ≤400 MiB with
   S-1 fail-closed deferral behaviour (no breach, no
   uncharged growth beyond bounded residuals);
   staging reserve re-justified from the measured
   combined peak + stated margin (replaces 28.297
   MiB if the combined peak differs); bloat growth
   rate measured (MiB/churn-cycle).
3. **Maintenance feasibility.** At freeze-candidate
   occupancy: REINDEX CONCURRENTLY the largest
   job/occurrence/skill-GIN/staging indexes; measure
   workspace transient (relation-size delta), duration,
   lock waits. VACUUM FULL measured only to confirm
   the infeasibility boundary. Acceptance: maintenance
   completes inside the 400 MiB hard budget with
   staging at floor; cadence derived from step-2 bloat
   rate such that pre-maintenance size stays ≤340 MiB
   usable planning bound at freeze capacity.
4. **E-R08 path.** Lone largest-class board admitted
   against retained corpus at T-S2-equivalent size;
   unknown-size board (pagination-underestimate)
   case. Acceptance per E-R08 criteria above.
5. **Freeze inputs out.** F_final, m_final, m_event,
   T_tomb planning basis, combined staging peak,
   maintenance cadence + workspace → §6.2 freeze
   steps 2–7 only if every binding criterion passes
   (incl. E-R01 re-proof on both engines, file 30 §5).
   Any failure = stop-and-report; no threshold edits.

Freeze sequence (updated): C VA set → capacity
reconcile (**done**, E-R09) → VA limits verify →
E-R01 re-proof (PG16+PG17) → E-R08 + E-R10 integrated
verification → §6.2 freeze only if every binding
criterion passes. E-R06 armed throughout.

## 7. Outstanding verification limits register

Nothing below may be upgraded by Phase 5 prose; each item closes only by
its named measurement.

| # | Limit | Current label | Closes by | Blocks |
|---|---|---|---|---|
| L1 | Hosted quota accounting (incl. WAL/backups counting) | not measured | hosted-adoption prompt (F + Uzair) | hosted adoption only |
| L2 | W1–W17 latency acceptance | not measured (correctness pass measured) | S4 diagnostic/full under own approval | any latency claim |
| L3 | Final migration chain (post-0025 allocation) | not measured (provisional chains measured per track) | §2.3 V1 | S1 dispatch |
| L4 | Gate C on integrated B code | not measured (measured vs `0ec4497` + B14 `4bf5cd04`) | §3.2 V2 | S1 dispatch |
| L5 | Integrated collection count | not measured (E-only 393 measured at `85f588f`) | §4.1 | operator patch |
| L6 | S1 at candidate SHA | not measured (pin run 47900828363 pass at `e17b5633…`) | V9 dispatch by Uzair | Phase 5 exit |
| L7 | M18 eight-field measured set | **delivered + consumed 2026-12-09** (file 27): fixed 16.727/26.422 MiB **fail** vs 8 MiB, stop-and-report; planning re-based; post-decision Gate 5 set not measured | Uzair storage decision → C implementation → Gate 5 | G5 trigger freeze (§6) |
| L8 | G7 `change_event` permanent adoption | **pass — closed** (Uzair Option 1, 2026-12-09; scope verified, §45) | — | hosted execution still needs hosted-adoption prompt |
| L9 | E-R02 U-6 refinement ratification (overflow accounting semantics) | **pass — closed** (ratified 2026-12-09; 8/8 safeguards, §45) | — | — |
| L10 | B C1 candidate finalization | measured vs `4bf5cd04`; integrated blob may differ | §3.2 step 5 blob check | V2 scope (full vs 8-row) |
| L11 | D Wave 1b coverage migration shape (rows in 0031 vs separate 0032) | not verified | read D file at assembly (§2.2) | allocation table final numbers |
| L12 | F internal migration linearization (mf1/mf2/mf4/scheduler-secret) | provisional files measured; order not presented | F presents linearized sequence | allocation |
| L13 | Checkpoint §39 collision (B 39 vs C §39) | measured collision; resolution recommended (§1.2) | coordinator confirmation | checkpoint merge |
| L14 | Push #5 remote landing `0d278116` | coordinator-asserted | re-verify remote HEAD at assembly | E consumption step |
| L15 | λ/L real inflow, hosted traffic shape | not measured (λ≈115/day is a measured-cost scenario) | hosted measurement (adoption prompt) | horizon recalibration beyond U-6 A monitoring |
| L16 | Cross-suite pollution class | **resolved on E tree** (3 root causes fixed test-side; 368/368 twice consecutively, file 24); candidate re-verification at V3 | V3 on candidate; S1 as timing authority | V3 pass wording |
| L17 | B staging physical storage (allocation/reusable/abandoned/concurrent/displaced) | **measured + consumed (B30 file 27 §7; B37 bound file 32)**: bounded peak **28.297 MiB** physical (charge peak 29.44/30 MiB, 0 over budget, FIFO + crash reclaim pass); PG16 only, hosted + PG17 not measured; drain 300 s / TTL 3600 s provisional | integrated re-measurement (§6.3 addendum): per-relation decomposition, lone-oversized-board peak, index split, PG17 chain; hosted drain/TTL re-measurement at adoption | G5 trigger freeze (with C VA set + E-R01 re-proof) |
| L18 | E-R07 persistent-lock retry loop | **pass — fixed** (`85f588f`; repro + 2 regression tests PG16; affected suites 44+32 green) | candidate V3 re-run | — |

---

## 8. Resume commands (Phase 5 execution session)

```bash
# 0. Orient
cd ~/workspace/jobindex-q22/repo-ji02-storage
git log --oneline -5            # expect 875b482 + §46 commits (85f588f+)
git status --short              # expect clean
# Read: 06-decision-register.md, 12-resume-handoff.md, 21-phase4-gates.md,
#       23-b14-deadlock-rerun.md, this file (25). Skills: ponytail,
#       karpathy_guidelines, supabase, supabase_postgres_best_practices.

# 1. Harnesses (disposable; start commands in files 07/08; socket dirs
#    under /tmp must be recreated after VM replacement)
# PG16 :55436  harness/pg16-fresh   socket /tmp/tracke-pg16-run
# PG17 :55437  harness/pg17-fresh
# Never write to sibling clusters (55432/55433/55434/55440/55441)
# or pg16-data/pg17-data. Protected DBs untouched.

# 2. Collection re-measure (§4.1) — on the frozen candidate tree
PYTHONPATH=$PWD/src NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost \
  ~/workspace/jobindex-q22/venv/bin/python -m pytest tests/db --collect-only -q

# 3. Gate C schema rebuild (local tool; after §3 rewiring it builds from
#    the candidate's own migrations at the final chain)
~/workspace/jobindex-q22/venv/bin/python tests/db/gatec_schema_fixture.py

# 4. Gate C matrix (§3.2) — per engine, serial, NO_PROXY sanitized
JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex@127.0.0.1:55436/e_gatec_pg16 \
  PYTHONPATH=$PWD/src NO_PROXY=127.0.0.1,localhost \
  ~/workspace/jobindex-q22/venv/bin/python -m pytest \
  tests/db/test_gatec_cross_system_db.py -q
# PG17: port 55437, db e_gatec_pg17

# 5. Migration chain verification (§2.3) — explicit revisions ONLY,
#    never bare `alembic upgrade head` (retired 0018 terminal)
#    stepwise: upgrade 0024_s7_coverage -> 0025_storage_retention ->
#    0026_fetch_run_deferred_overflow -> 0027_limiter -> ...
#    -> final; downgrade to 0024_s7_coverage; re-upgrade; x2 cycles,
#    PG16 + PG17, alembic_version read-back after every step.

# 6. Full regression (V3) — quiet window, serialized heavy runs
#    tests/db on fresh PG16 @final, then PG17 @final; failures reproduced
#    fresh-solo before any disposition.

# 7. S1 (V9) — Uzair dispatches s1-postgresql-verification.yml
#    (workflow_dispatch) at the candidate SHA after the §4.2 operator
#    patch read-back. E records run ID/URL + both legs in the Phase 5 section.
```

**Phase 5 close checklist:** V1–V10 pass or explicitly partial with named
input → Phase 5 checkpoint section written → register (06) + handoff (12)
updated → preservation push via queue with blob verification → hosted
adoption remains a separate prompt. G5 stays partial until §6 executes on
the post-decision Gate 5 measured set (B staging physicals consumed, file 27 §7)
(§6.3) — M18 as-built set consumed 2026-12-09 (file 27), storage
decision pending Uzair; G7 is PASS (closed 2026-12-09).

Skipped (ponytail): no new test design (file 19 matrix consumed as-is);
no S4 dispatch; no hosted steps; no renumbering of 0025 or the B block.
Risk to know: the two failure modes this document cannot remove are
coordinator-latency items — the §39 collision (L13) and F's migration
linearization (L12) — both are five-minute decisions at assembly, but
assembly must not start merging around them silently.
