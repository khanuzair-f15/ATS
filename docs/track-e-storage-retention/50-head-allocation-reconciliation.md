# 50 — Track-head + migration-allocation reconciliation (Track E integration candidate assembly)

**Date:** 2026-12-10 16:55 IST (heads re-read at assembly time; E head moved during the pass, see §1).
**Mode:** read-only. No worktree modified, no candidate code run, no alembic execution. GitHub reads via `call-read-tool` only.
**Skills invoked:** ponytail, karpathy_guidelines, supabase, supabase_postgres_best_practices, evidence_labelled_engineering_reports, integrated_state_verification (all read before work).
**Status words:** pass / fail / partial / estimated / not measured / blocked, per evidence-labelled reporting.

## 0. Verdicts first

| # | Question | Verdict |
|---|---|---|
| Q1 | Actual track heads identified at assembly time | **pass** (all six read back locally; B/D/C/E remote preservation commits verified via `list_commits`) |
| Q2 | Proposed allocation E 0025–0026 → B 0027–0035 → E-diet 0036 → D 0037 → F 0038–0041 → C 0042–0043 is arithmetically sound | **fail** — two slot gaps + one collision (see §3). Corrected allocation supplied |
| Q3 | B chain 0026→0035 runnable (file-level down_revision graph) | **pass** at file level (single chain; live alembic run **not measured** — read-only pass) |
| Q4 | GATE5_CONTRACTS V3.1 pin confirmed | **pass** (SHA-256 `9747214c…`, §7 + §2 byte-identical to V3, remote blob matches) |
| Q5 | C Gate 5 eight-field realized-corpus handoff available | **fail / not available** — measured PG16 fragments exist on an unmerged branch; no finished handoff deliverable (see §5) |

**Single next action for the coordinator:** pin the assembly heads in §1 (E: `7f316ed` vs frozen `54b0666`; B: `716540b` vs candidate `3492041`; B77 in/out), adopt the corrected allocation in §3.2, and keep the G5 marginal/displacement freeze blocked until C delivers the eight-field set (§5).

---

## 1. Actual heads at assembly time (measured)

All SHAs below were read back with `git rev-parse HEAD` / `git status --porcelain` / `git merge-base` in this pass. Candidate base: `4032085d77e4a8b869b514025eaa901650c515d0`.

| Track | Worktree (path under `~/workspace/jobindex-q22/`) | Branch | HEAD (full SHA) | Clean? | Merge-base vs `4032085` |
|---|---|---|---|---|---|
| A/base | `repo-integration-candidate` | `integration-candidate-2026-12-10` | `4032085d77e4a8b869b514025eaa901650c515d0` | clean | — (is the base) |
| E | `repo-ji02-storage` | `ji-2026-12-08-02-storage-retention` | `54b06663cff667ab7d1f27f0ccb4be56135e77fc` at pass start → `7f316eddd8b402ab638a956f3ec4d038f1ffae08` by pass end | clean (both) | `4032085…` |
| B | `worktrees/track-b-gate5` | `ji-2026-12-08-01-gate5` | `716540b8dc44f9a723913fc9242f857d6cb19762` (candidate `349204114ea96e90e60aca39b387f50efde357e7` is its ancestor, +3 docs commits B74/B75/B78-prep) | **dirty**: `M tests/db/test_ratelimit_db.py` (uncommitted PERF-2026-12-10-14 test fix, 35+/6−) | `4032085…` |
| C | `worktrees/track-c-resume-matching-05` | `track-c/c7-gate3-entry` | `72d79473d78e332ec34415fb0a0f5a199fbe0da5` | clean | `15754f5b1a2ca40897aa5bec5678a24dfb151f75` (see note) |
| D | `worktrees/track-d-rd` (detached) | — | `2ae247ead62648a033b9ee9832508090227e69b3` (= `93c8c2c` + 1 commit R-D1/R-D2/R-D3) | clean | `4032085…` |
| F | `wt-f06-wse` | `track-f/phase2-06` | `0c2ac23296dfda0a2242c281fb2b25ab37bc2751` | clean | `4032085…` |

Notes, all measured in this pass:

- **E moved during the pass.** Frozen `54b0666` (push #13 prep, §§58–61 in log) advanced to `7f316ed` ("section 62: push #13 landed `e5fb1490`"). Delta `54b0666..7f316ed` is 3 docs files, **zero migration changes**. Remote push #13 commit `e5fb1490b022abadb97ab08da28b1382606e3001` verified via `list_commits`. Either pin is migration-identical; `7f316ed` additionally records the landed push. Earlier remote E base `365b6e74…` (push #11) also remote-verified.
- **B candidate vs branch head.** `3492041` [B73] is the verified unified candidate; `716540b` adds only B74 final packaging (V3.1, manifest `ed614a05`), B75 preservation record, B78-prep acceptance record. Migration trees at `3492041` and `716540b` are identical (measured, §2). Remote preservation `2fbe74374f4b26faf20f02a79f96c0ebac798dea` confirmed as HEAD of remote branch `track-b/gate2-limiter-2026-12-08` via `list_commits` (preservation snapshot commits `ae287a7a`/`c981a814`/`2fbe7437`, not local ancestry). The dirty `test_ratelimit_db.py` in the gate5 worktree is uncommitted WIP and is **not** in either head.
- **B77 divergence (new since candidate freeze).** `worktrees/track-b-retryafter` @ `53acebf95ee4eb89a727cb82e4422cc9ff5226db` [B77, Retry-After quarantine] is a 1-commit sibling of `716540b` (parent `a5c406e`; measured 1 ahead / 1 behind). It is **not** contained in `716540b`/`3492041` and adds migration `0036_retry_after_quarantine` (down `0035_reconcile_sweep`). Include/exclude is a coordinator decision with allocation consequences (§3.3).
- **C integrated head.** `72d7947` merges overnight branches 1–5: security `c789d92`, Gate 3c `8cb3e62`, Gate 4 `b5ff516`, final/DB-suite `4cdaf6c`, Gate 5 integration `0e75e78` (all measured ancestors). **Not merged:** `track-c-gate5perf` @ `f0366a92dd2d55d9af8d432dec3d6669638087de` (diverges from `69585f4`; §5). C's merge-base vs candidate base is `15754f5`, not `4032085`: the missing delta `15754f5..4032085` is docs-only (2 files: `IMPLEMENTATION_CHECKPOINT.md`, `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`), so assembly onto `4032085` loses no C code/migrations (measured diff stat). Remote C preservations verified: `a6b8dcc6c23aad22fb0abf520a046c129ef5595d` (C7+S11) and `257bd70b000130a05b1eb99a0da8eed925840b66` (Gate 3, 86 files). Local `72d7947` itself is not remote-preserved as a commit (its Gate 3 push record rides the next batch, per its own log).
- **D.** Local head `2ae247e` (clean, detached worktree) sits one commit past the V3.1-pin commit `93c8c2c`. The named D repo `repo-ji03-connectors` @ `93c8c2ca840c88694adbcdef3c2fce335d437096` is dirty in two workflow files (`.github/workflows/s1-…`, `s4-…`) — assembly should take `2ae247e`, not that dirty tree. Remote D preservations verified via `list_commits`: `c8082bdc77e02008ff557cd905a48066c1775119` (overnight batch + V3.1 pin) and `83abde9748aca4845ad3075c0c21f2fb7274676e` (closure). `2ae247e` is local-only so far ("rides next verified batch" per commit messages).
- **F.** `0c2ac23` contains all WS-A…WS-F branch heads as ancestors (measured: `a75df47`, `bec3742`, `38723a1`, `2530fa0`, `0d6d6fc` all ancestors) and the V2 pin `68ba73184a3baaf30042f53b6a2c489809ae5234`. `f1d56e99` is **not** a local commit in any worktree searched (remote-preservation-era identifier; not independently re-verified in this pass — **not measured**).

## 2. Migration inventory per track (measured, file level)

Method: `git ls-tree` + `git show <head>:<file>` at each pinned head; `revision`/`down_revision` parsed from source text. No code executed. Directory is `migrations/versions/` (there is no `alembic/versions/` tree in these heads).

Base `4032085`: 24 revisions `0001_baseline`…`0024_s7_coverage`. Heads: `0024_s7_coverage` and retired terminal `0018_task_e_eligibility_flag` (fork at `0017`, retired by `0020_retire_0018`). Every track below adds files only — **zero base migration files deleted or blob-changed** in any track (measured).

| Track @ head | New migration files (revision → down_revision) |
|---|---|
| E @ `54b0666`/`7f316ed` (27 total) | `0025_storage_retention` → `0024_s7_coverage`; `0026_fetch_run_deferred_overflow` → `0025_storage_retention`; `0027_change_event_index_diet` → `0026_fetch_run_deferred_overflow` |
| B @ `3492041` = @ `716540b` (34 total) | `0026_limiter` → `0024_s7_coverage`; `0027_enrichment` → `0026_limiter`; `0028_cluster_canonical_fix` → `0027_enrichment`; `0029_limiter_wal_opt` → `0028_cluster_canonical_fix`; `0030_staged_ingestion` → `0029_limiter_wal_opt`; `0031_partitioned_dedup_proto` → `0030_staged_ingestion`; `0032_staging_bound` → `0031_partitioned_dedup_proto`; `0033_lone_reservation_token` → `0032_staging_bound`; `0034_poll_anchor` → `0033_lone_reservation_token`; `0035_reconcile_sweep` → `0034_poll_anchor` |
| B77 @ `53acebf` (not in candidate) | `0036_retry_after_quarantine` → `0035_reconcile_sweep` |
| C @ `72d7947` (27 total) | `0033_c_skill_dictionary` → `f06_mf1_publication_policy` (**dangling in C-only tree** — F must land first); `0034_c_skill_evidence` → `0033_c_skill_dictionary`; `0035_c_epoch_suspect_atomicity` → `0034_c_skill_evidence` |
| C gate5perf @ `f0366a9` (26 total) | `0033_c_skill_dictionary`, `0034_c_skill_evidence` only (no `0035_c_epoch…`; superseded by `72d7947` for assembly) |
| D @ `2ae247e` (25 total) | `0026_wave1a_coverage` → `0024_s7_coverage` |
| F @ `0c2ac23` (28 total) | `f06_mf2_privilege_hardening` → `0024_s7_coverage`; `f06_mf4_operational_roles` → `f06_mf2_privilege_hardening`; `0026_scheduler_secret` → `f06_mf4_operational_roles`; `f06_mf1_publication_policy` → `0026_scheduler_secret` |

Collisions in the raw union (measured): number `0026` claimed by E, B, D, F; `0027` by E and B; `0033`/`0034`/`0035` by B and C (different revision ids, same numeric prefix — alembic tolerates distinct ids, but the numeric-prefix convention and test pins do not). No duplicate revision ids anywhere; no dangling downs except C's intentional `f06_mf1_publication_policy` dependency on F.

### 2.1 B chain runnable claim — file-level verification

**pass (file level).** At both `3492041` and `716540b`: down_revision graph is a single chain `0024_s7_coverage → 0026_limiter → … → 0035_reconcile_sweep`; heads are exactly `{0018_task_e_eligibility_flag (known retired terminal), 0035_reconcile_sweep}`; the only branch point is the known base fork at `0017_search_performance_indexes`; zero dangling downs, zero duplicate revisions. The claim "runnable chain 0026→0035" is therefore supported at graph level. An actual `alembic upgrade` execution was **not measured** in this read-only pass and remains an assembly-gate item (PG16 + PG17, explicit revision, per file 25 procedure).

Ordering constraints the allocation must honour (measured from downs + B58 record): E before B (`0033_lone_reservation_token` is token-only because E `0025` is canonical for S-1); F before C (C `0033` down is F's `f06_mf1`); E-diet after E `0025`/`0026` objects exist (it reworks their indexes).

## 3. Allocation reconciliation

### 3.1 Proposed allocation — fail (two gaps, one collision)

Proposed: E 0025–0026 → B 0027–0035 (head `0035_reconcile_sweep`) → E-diet 0036 → D 0037 → F 0038–0041 → C 0042–0043.

1. **B gap (measured):** B contributes **10** migrations; slots 0027–0035 hold **9**. With E keeping 0025+0026 and a contiguous B chain, B's head cannot remain `0035_reconcile_sweep`. No B migration is identified as droppable at file level (`0031_partitioned_dedup_proto` is the only "proto"-named file; dropping it is a B-owner decision, not evidenced here).
2. **C gap (measured):** C at its integrated head `72d7947` contributes **3** migrations (incl. `0035_c_epoch_suspect_atomicity` from the merged security branch); slots 0042–0043 hold **2**.
3. **0036 collision (measured):** B77's `0036_retry_after_quarantine` (down `0035_reconcile_sweep`) claims the same slot the proposal gives E's index diet. B77 is post-candidate work (Uzair Decision 3, 2026-12-10, per its docstring); whether it joins the candidate is undecided in the evidence read here.

F (4 files → 4 slots) and D (1 file → 1 slot) fit the proposal count-wise.

### 3.2 Corrected allocation (recommended; B77 excluded)

Contiguous chain after base head `0024_s7_coverage`; retired `0018` terminal unchanged. "Rename" = filename prefix **and** `revision` id **and** every `down_revision` pointing at it.

| Slot | Track | Current file / revision | Current down | Target revision id | Down rewire |
|---|---|---|---|---|---|
| 0025 | E | `0025_storage_retention` | `0024_s7_coverage` | `0025_storage_retention` (unchanged) | — |
| 0026 | E | `0026_fetch_run_deferred_overflow` | `0025_storage_retention` | unchanged | — |
| 0027 | B | `0026_limiter` | `0024_s7_coverage` | `0027_limiter` | down → `0026_fetch_run_deferred_overflow` |
| 0028 | B | `0027_enrichment` | `0026_limiter` | `0028_enrichment` | down → `0027_limiter` |
| 0029 | B | `0028_cluster_canonical_fix` | `0027_enrichment` | `0029_cluster_canonical_fix` | down → `0028_enrichment` |
| 0030 | B | `0029_limiter_wal_opt` | `0028_cluster_canonical_fix` | `0030_limiter_wal_opt` | down → `0029_cluster_canonical_fix` |
| 0031 | B | `0030_staged_ingestion` | `0029_limiter_wal_opt` | `0031_staged_ingestion` | down → `0030_limiter_wal_opt` |
| 0032 | B | `0031_partitioned_dedup_proto` | `0030_staged_ingestion` | `0032_partitioned_dedup_proto` | down → `0031_staged_ingestion` |
| 0033 | B | `0032_staging_bound` | `0031_partitioned_dedup_proto` | `0033_staging_bound` | down → `0032_partitioned_dedup_proto` |
| 0034 | B | `0033_lone_reservation_token` | `0032_staging_bound` | `0034_lone_reservation_token` | down → `0033_staging_bound` |
| 0035 | B | `0034_poll_anchor` | `0033_lone_reservation_token` | `0035_poll_anchor` | down → `0034_lone_reservation_token` |
| 0036 | B | `0035_reconcile_sweep` | `0034_poll_anchor` | `0036_reconcile_sweep` | down → `0035_poll_anchor` |
| 0037 | E | `0027_change_event_index_diet` | `0026_fetch_run_deferred_overflow` | `0037_change_event_index_diet` | down → `0036_reconcile_sweep` |
| 0038 | D | `0026_wave1a_coverage` | `0024_s7_coverage` | `0038_wave1a_coverage` | down → `0037_change_event_index_diet` |
| 0039 | F | `f06_mf2_privilege_hardening` | `0024_s7_coverage` | `0039_f06_mf2_privilege_hardening` | down → `0038_wave1a_coverage` |
| 0040 | F | `f06_mf4_operational_roles` | `f06_mf2_privilege_hardening` | `0040_f06_mf4_operational_roles` | down → `0039_f06_mf2_privilege_hardening` |
| 0041 | F | `0026_scheduler_secret` | `f06_mf4_operational_roles` | `0041_scheduler_secret` | down → `0040_f06_mf4_operational_roles` |
| 0042 | F | `f06_mf1_publication_policy` | `0026_scheduler_secret` | `0042_f06_mf1_publication_policy` | down → `0041_scheduler_secret` |
| 0043 | C | `0033_c_skill_dictionary` | `f06_mf1_publication_policy` | `0043_c_skill_dictionary` | down → `0042_f06_mf1_publication_policy` |
| 0044 | C | `0034_c_skill_evidence` | `0033_c_skill_dictionary` | `0044_c_skill_evidence` | down → `0043_c_skill_dictionary` |
| 0045 | C | `0035_c_epoch_suspect_atomicity` | `0034_c_skill_evidence` | `0045_c_epoch_suspect_atomicity` | down → `0044_c_skill_evidence` |

Integrated head: `0045_c_epoch_suspect_atomicity` (+ retired `0018` terminal). 21 new revisions, no gaps, no collisions, F internal order (mf2→mf4→secret→mf1) preserved.

### 3.3 If B77 joins the candidate

Insert `0037_retry_after_quarantine` (down `0036_reconcile_sweep`) immediately after B's head and shift E-diet…C by one: E-diet `0038`, D `0039`, F `0040–0043`, C `0044–0046`, head `0046_c_epoch_suspect_atomicity`. Ancestry cost is minimal (B77 is 1 commit off `a5c406e`, sibling to the B78-prep docs commit). Decision needed from coordinator/Uzair; B77's own docstring states hosted application is not authorized — that gate is unaffected by slot choice.

### 3.4 Renumber blast radius (measured references; assembly must update code/test pins, not historical docs)

- **B:** revision-id strings appear in `tests/db/conftest.py`, `tests/db/test_migration_b63_db.py`, `tests/db/test_ratelimit_db.py`, `migrations/README.md`, `src/jobindex/cloud/README.md`, `tests/db/README.md`, plus evidence docs (`GATE5_CONTRACTS_V*`, `MIGRATION_VERIFICATION.md`, final report/handoff). Code/test pins must move with the +1 renumber (e.g. "head 0035" invariants become head 0036/0037); evidence docs should get a supersession note rather than silent edits.
- **E:** `0027_change_event_index_diet` is referenced across E docs (file 42 et al.) and checkpoint; renumber to 0037/0038 needs the same supersession treatment.
- **C:** harness code under `plans/track-c-resume-matching/c7-gate3-entry/` (`run_chain.py`, `run_reproof.py`, gate5-int reports, preservation manifests) pins `0033_c_skill_dictionary` / `f06_mf1_publication_policy` and even records an assembled chain "E 0025 → B 0026–0032 → F … → C 0033/0034" (gate5perf `make_report.py`) — that recorded chain predates B's final 0033–0035 and must not be reused as the assembly order.
- **F/D:** `f06_mf1_publication_policy` referenced in F checkpoint/evidence and C's down; D's `0026_wave1a_coverage` referenced in D register/handoff docs.

## 4. GATE5_CONTRACTS V3.1 pin — pass

Measured in B tree `docs/track-b-evidence-2026-12-08/GATE5_CONTRACTS_V3.md`:

| Version | Where | SHA-256 | Git blob | Bytes |
|---|---|---|---|---|
| V3 | @ `3492041` | `9688ee2920ef62353aed343fdaf33830279ab4b4cfb403501d18ea73b1a7f1ab` | `a24d55a86ebdfaba9f28199867192f601ce6b950` | 101,525 |
| V3.1 | @ `716540b` (same filename; updated in B74 `42da6a6`) | `9747214c309f498817e72c2d64baba13b0dff94f61f91b53cef85b711a6ddc03` | `7b2a55df1299e73f469aef87e78bbcd7724ff9b8` | 103,017 |

- The cited "V3 SHA `9688ee29…`" is the SHA-256 prefix of V3 — confirmed exact.
- Remote blob at preservation `2fbe7437` (evidence-cache tree walk) is `7b2a55df…` — **identical to local V3.1 blob**, so the remote pin and local V3.1 agree byte-for-byte.
- Section 7 (§2.6 conformance matrix) byte-identical V3→V3.1: 6,220 bytes, SHA-256 `45b7a779c6fbf79ed6b4ea28f6b5dae0b0bc1e32c1462cbe2c25404a78854e4f` in both. Section 2 also byte-identical: 15,011 bytes, SHA-256 `312c6c3f8ff90e9c031f2e824e542db0dcb7e16b9d81966ea857abb6d0028f1a` (matches C's PIN-01 record). D's pin commits (`1ee1796` V3, `93c8c2c` V3.1) and C's PIN-01 (`8b886ee`) reference the same hashes — cross-track pin is consistent.
- Caveat: there is no `GATE5_CONTRACTS_V3.1.md` filename; V3.1 lives in the V3 file. Assembly docs should cite it as "V3 file @ V3.1 content, SHA-256 `9747214c…`" to avoid a missing-file hunt.

## 5. C Gate 5 eight-field handoff — not available (partial raw evidence only)

**Verdict: fail / not available as a deliverable.** The eight-field realized-corpus set (fixed/coexistence, marginal at realized density, displacement, 200 B/job verdict, correctness/coverage/latency, artefact integrity/runtime, update amplification, density distribution) is the final authority for the G5 marginal/displacement freeze (E file 25 §6, file 39, file 46 item F2). What exists today, measured by search of C worktrees + goal files:

- E file 46 (final overnight report) lists the C Gate 5 eight-field handoff as an **open Track C deliverable** (F2: "C delivers Gate 5 set; E consumes per file 25 §6; 189 B/job retained until then"). The earlier S1 eight-field set was delivered and consumed 2026-12-09 (file 25 §6.1, file 27) — that is the Gate 3a set, **not** the Gate 5 realized-corpus set.
- Raw Gate 5 measurement fragments exist on the **unmerged** `track-c-gate5perf` branch @ `f0366a9`, path `plans/track-c-resume-matching/c7-gate3-entry/gate5perf/`: committed `gate5_results_pg16.json` (keys incl. `fixed_one_dict`, `fixed_two_dict`, `corpora`), `supplement_direct_pg16.json`, harness `run_gate5.py`/`make_report.py`, plus 2 **untracked** files (`app/results.json`, `supplement_direct_pg16_v4.json`). Commit messages record PG16 points (c125_w1 s1 187.37 PASS; c125_5911 163.84 PASS; c125_high12 density 12.013 s1 215.22 **FAIL** vs 200, RM-C-G5-03; c500_w1 173.52 PASS).
- The finished deliverables the harness generates — `GATE5_PERF_STORAGE_REPORT.md` and `E_HANDOFF_GATE5.md` — **do not exist** in any C worktree, scratch dir, or goal files searched; `gate5_results_pg17.json` is also absent (PG17 Gate 5 numbers **not measured** in the evidence present). The branch is not merged into C's assembly head `72d7947`, whose `gate5-int/GATE5_INTEGRATION_REPORT.md` covers integration verification (X3/X4/E2E), not the eight-field storage set.

Consequence: G5 trigger freeze and any 189→200 B/job re-basing remain **blocked** on C delivering the eight-field set (PG16+PG17, generated report + E handoff, merged to the C assembly head). Nothing in this pass manufactures those numbers.

## 6. Assembly pinning checklist (for the coordinator)

1. Pin E head: `7f316ed` recommended (contains frozen `54b0666`; push #13 landed `e5fb1490` remote-verified). Migrations identical either way.
2. Pin B head: `716540b` (candidate `3492041` + docs; V3.1 present). Decide B77 (`53acebf`) in/out **before** renumbering — it shifts every slot from E-diet onward (§3.3). Resolve the dirty `test_ratelimit_db.py` WIP in the gate5 worktree (commit or set aside; it is in no head).
3. Pin C head: `72d7947`; assemble onto `4032085` (docs-only delta, §1). Gate5perf branch stays out of the migration assembly (its migrations are a subset) but its eight-field deliverable remains a G5 gate (§5).
4. Pin D head: `2ae247e` (not the dirty `repo-ji03-connectors` tree @ `93c8c2c`).
5. Pin F head: `0c2ac23`.
6. Apply §3.2 (or §3.3) renumbering as one reviewed change: filename + `revision` + all `down_revision` pointers + code/test pins (§3.4); historical evidence docs get supersession notes, not rewrites.
7. Assembly gates still to run (not measured here): explicit-revision alembic chain verification on PG16 + PG17 over the integrated 0025→0045(/0046) chain, RLS/revoke parity (B `0027`→`0028_enrichment` role-guarded revokes, F mf2/mf4 grants), integrated collection re-measure, then S1 dispatch decision.

## 7. What was not done / not measured

- No candidate code executed; no alembic upgrade/downgrade run; B "runnable" verdict is graph-level only.
- Remote branch HEADs beyond the preservation commits named above (e.g. a remote E branch head, F `f1d56e99`) were not re-verified — **not measured**.
- File-content equivalence between local heads and remote preservation trees was spot-checked only for the GATE5 V3.1 blob (full `verify_tree.py` runs are the coordinator's preservation gate, not repeated here).
- Hosted Supabase state: untouched and **not measured** (per standing rule).

Skipped per ponytail: no new tooling written — existing `git` read-back + evidence-cache tree + `call-read-tool` covered every question. Risk to know: heads B (dirty WIP + B77) and E moved during this very pass; re-pin immediately before assembly merges.
