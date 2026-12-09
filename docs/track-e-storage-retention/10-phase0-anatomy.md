# Phase 0 — Storage anatomy at revision 0024 (JI-PROMPT-2026-12-08-02)

**Coordinator:** Track E Gate 0 closeout + Phase 0. **Pin:** `e17b5633cc5d720f7e91a4737274c40c62271520` (file 09, final, C cross-checked).
**Environment:** disposable PG16.15 harness `harness/pg16-fresh` (127.0.0.1:55436) + PG17.12 harness `harness/pg17-fresh` (55437). No hosted access. All sizes are disposable-cluster measurements unless labelled estimated.
**Status words:** pass / fail / partial / estimated / not measured / blocked.

## 1. Worktree and baseline identity

| Item | Result | Label |
|---|---|---|
| Worktree | `~/workspace/jobindex-q22/repo-ji02-storage/`, branch `ji-2026-12-08-02-storage-retention`, from committed HEAD `42d1d16` | pass |
| Tree vs pin `e17b5633…` | Diff = `IMPLEMENTATION_CHECKPOINT.md` §36 (+57) + S1 workflow guard line only; guard aligned 239→247 in commit `34e911a`, resulting blob `3351624a7dd94eb98603381e59da7aa613d6896f` = pin S1 blob exactly | pass |
| Uncommitted Track A edits in shared `repo-integration` | Present (`IMPLEMENTATION_CHECKPOINT.md`, `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`); not committed/discarded/folded by E; worktree built from committed HEAD only. Edit hold honored: E made no edits in the shared checkout | pass |
| Checkpoint numbering | Numbering allocated at landing, not pre-assigned. Claims: §37 Track A closure (**committed** `4032085d…`, worktree rebased onto it — branch HEAD `cded920` after rebase), §38 Track C, §39 Track F draft. E Phase 0 entry takes the next free number at commit time (**§40**, titled by content) and notes the §37/§38/§39 claims in the entry | pass (flagged) |
| Protected-set hardening | Commit `cded920` (rebased from `6284a16`): `q26_deployment_125k` + `trackd2_*` prefix added to `_assert_safe_test_dsn` protected set; `tests/test_dsn_guard.py` 7 passed (offline; DB collection unchanged at 247) | pass |

## 2. Method

- Fresh databases on the PG16 harness, identity-checked before writes (`current_database`, `data_directory=…/harness/pg16-fresh`, `port=55436`, `server_version=16.15`): `jobindex_benchmark_disposable_smoke` (10K) and `jobindex_benchmark_disposable` (125K). Names are the benchmark generator's fail-closed allowlist (`DISPOSABLE_DATABASES`); the protected same-named databases live on the 55432 sibling cluster, which E never connected to. Identity is proven by port + data_directory, not name alone.
- Schema: `alembic upgrade 0024_s7_coverage` (explicit revision, never bare head) — `alembic_version=0024_s7_coverage` verified on both DBs.
- Data: `scripts/benchmark/generate_dataset.py`, seed 20261128 (default), `JOBINDEX_BENCHMARK_DIAGNOSTIC_JOBS=10000|125000`, `JOBINDEX_BENCHMARK_DATABASE=disposable`. Same generator/seed family as D2.
- Sizes: `pg_database_size`, `pg_total_relation_size`, `pg_relation_size` (heap), `pg_indexes_size`; toast = total − heap − indexes. Measured as-generated, then after `VACUUM (ANALYZE)` and after `REINDEX DATABASE` (maintained state).
- PG17 spot-check: fresh DB `jobindex_retention_phase0_pg17` on 55437; explicit-revision cycle upgrade 0024 → downgrade base → upgrade 0024.

## 3. PG17 migration-cycle spot-check

| Step | Result | Label |
|---|---|---|
| upgrade `0024_s7_coverage` | `alembic_version=0024_s7_coverage`, 12 user tables | pass |
| downgrade base | 1 user table remains (alembic_version) | pass |
| re-upgrade `0024_s7_coverage` | `alembic_version=0024_s7_coverage`, 12 tables, 54 public indexes | pass |

Evidence: `evidence/storage-retention-2026-12-08/phase0/pg17_cycle.log`. PG17 harness left stopped.

## 4. Anatomy at 0024 (measured, disposable PG16.15)

Dataset identity vs D2: counts identical (125,000 jobs / 199,991 occurrences / 14,977 clusters / 157 sources; status mix identical row-for-row) — same generator + seed reproduces the D2 dataset at 0024. Label: **pass**.

### 4.1 As-generated sizes

| Point | DB bytes | MiB | B/job avg | Label |
|---|---|---|---|---|
| 10K | 65,297,431 | 62.27 | 6,529.7 | pass (measured) |
| 125K | 456,293,399 | 435.15 | 3,650.3 | pass (measured) |
| D2 125K @0020 | 456,719,383 | 435.56 | 3,654 | pass (D2 measured) |

0024 vs 0020 delta at 125K: **−425,984 B (−0.41 MiB)** — migrations 0021–0024 add two small tables (`search_rate_limit_bucket`, `publication_approval_record`, 24,576 B each) and coverage rows; index/heap page variance dominates the residual. The D2 storage conclusions carry to 0024 unchanged. Label: **pass**.

Per-relation @125K as-generated (total / heap / indexes / toast-residual):

| Relation | Total B | Heap B | Index B | Toast B |
|---|---|---|---|---|
| job | 290,078,720 | 137,969,664 | 152,043,520 | 65,536 |
| job_occurrence | 154,279,936 | 74,563,584 | 79,667,200 | 49,152 |
| job_cluster | 2,998,272 | 1,769,472 | 1,196,032 | 32,768 |
| all other (9 tables) | ~0.64 MB | — | — | — |

Index share @125K: 232.9 MB of 456.3 MB ≈ **51.0%** (D2: 51.2%). TOAST ≈ 0 (empty allocated pages). Label: **pass**.

### 4.2 Marginal cost (two-point slope, 10K→125K)

| Basis | Slope B/job | Fixed (intercept) | Label |
|---|---|---|---|
| As-generated | **3,400.0** | 31.30 MB | pass (measured) |
| REINDEX-maintained | **2,725.7** | 9.84 MB | pass (measured) |
| D2 as-generated @0020 | 3,259.7 | 8.42 MiB (component method) | pass (D2 measured) |

Per-component as-generated slopes: job 2,145.2 B/job; job_occurrence 1,231.7 B/job (= 770 B/occurrence at 1.600 occ/job, matching D2's 771); job_cluster 23.2 B/job. The slope difference vs D2 (+4.3%) comes from the small point: index minimum-page allocation inflates the 10K point differently across the two runs; the 125K totals agree within 0.1%. Capacity work below uses the measured 3,400 slope and carries 3,260–3,400 as the cross-checked range. Label: **pass** with method note.

### 4.3 Maintained sizes @125K

| State | DB bytes | MiB | B/job avg | Label |
|---|---|---|---|---|
| As-generated | 456,293,399 | 435.15 | 3,650.3 | pass |
| After VACUUM (ANALYZE) | 457,120,791 | 435.94 | 3,657.0 | pass (no shrink; stats only) |
| After REINDEX DATABASE | 350,559,255 | 334.32 | 2,804.5 | pass |
| After VACUUM FULL job + job_occurrence | 265,583,639 | 253.28 | 2,124.7 | pass |

REINDEX reclaims 105.7 MB of index bloat (job indexes 152.0→70.6 MB). VACUUM FULL additionally compacts job heap 138.0→61.2 MB (generator deferred-trigger update bloat — a synthetic-load artifact; production churn profile differs, label **partial** for production inference). D2's maintained-clone range 322–346 MiB brackets the REINDEX point (334.32 MiB): consistent.

### 4.4 Capacity at the binding 400 MiB budget (340 MiB usable planning)

| Basis | Capacity @400 MiB | Capacity @340 MiB | Label |
|---|---|---|---|
| As-generated (slope 3,400, fixed 31.30 MB) | ~114,200 jobs | ~95,700 jobs | pass (measured inputs) |
| REINDEX-maintained (slope 2,725.7, fixed 9.84 MB) | ~150,300 jobs | ~127,200 jobs | pass (measured inputs) |
| VACUUM-FULL-maintained (avg 2,124.7, 125K point only) | ~197,000 jobs (avg-basis) | ~168,000 (avg-basis) | partial (no second point) |

125K as-generated = 435.15 MiB > 400 MiB: **fail** stands at 0024 (unchanged from D2). 125K REINDEX-maintained = 334.32 MiB ≤ 340 usable: **pass** on the maintained basis only.

### 4.5 Trigger re-derivation inputs (T-S1 320 MiB / T-S2 360 MiB)

| Basis | Jobs at 320 MiB | Jobs at 360 MiB | Label |
|---|---|---|---|
| As-generated | ~89,500 | ~101,800 | pass (measured inputs) |
| REINDEX-maintained | ~119,500 | ~134,900 | pass (measured inputs) |

Trigger values themselves are unchanged in Phase 0; finalization waits for C's M18 realized handoff and B's Gate 2B state cost (register 06 §4.2). Label: **not measured** (finalization), inputs **pass**.

## 5. Capacity restatement with interim skill reserve

Interim reserve (D-E-13): **174–182 B/job + 3–6 MiB fixed (estimated)** until C's M18 realized measurement. D-2 band status: **proposed by C Gate 1, pending Uzair acceptance (U-2)** — draft ceilings: D1 7,700; marginal@400 9,300; @340-usable 7,800; REINDEX-maintained@340 12,300; ≤200 B/job + ≤8 MiB fixed. E Phase 0 does not block on U-2.

| Claim | Value | Label |
|---|---|---|
| Fixed-125K total (435.15 + reserve 23.74–27.70 MiB) | **458.9–462.9 MiB** (C restatement on 0020 basis: 459.3–463.3 — consistent) | estimated |
| Displacement, D1/as-generated marginal basis (3,400 B/job) | **7,322–8,542 jobs** (D2-slope 3,259.7: 7,637–8,911) | estimated |
| Displacement, REINDEX-maintained marginal basis (2,725.7 B/job) | **9,134–10,655 jobs** | estimated |
| Displacement, VACUUM-FULL avg basis (2,124.7 B/job) | ~11,700–13,700 jobs | estimated (avg basis, partial) |

**Flag for U-2:** the D1-basis displacement range (7,322–8,542; 7,637–8,911 on the D2 slope) straddles C's draft D1 ceiling of 7,700 — the high-reserve end exceeds it. Band acceptance (U-2, alongside V1 thresholds) decides whether the ceiling, the reserve, or the retained corpus adjusts. No E action blocked: Phase 1 (P2) is schema-free and displacement-independent; Phase 3 trigger finalization consumes the accepted bands + M18.

## 6. Phase 0 verdicts

| Gate item | Verdict |
|---|---|
| Anatomy re-run at 0024 (10K + 125K, seed 20261128) | **pass** |
| D2 conclusions carry to 0024 (435.15 vs 435.56 MiB; counts identical) | **pass** |
| Protected-set hardening (`q26_deployment_125k`, `trackd2_*`) + refusal test | **pass** (7/7) |
| PG17 explicit-revision migration cycle | **pass** |
| Capacity restatement on interim reserve, D-2 status stated | **pass** (values estimated as labelled) |
| Trigger finalization | **not measured** (M18 + B Gate 2B pending, by design) |
| Hosted quota accounting (WAL/backups) | **not measured** (hosted-adoption prompt) |
| λ/L production inflow | **not measured** (extraction never run hosted) |

Phase 0 gate: **pass**. Phase 1 (P2 + U-09 rehearsal) may start on parent extension of the brief.

## 7. Evidence and commits

- Evidence dir: `~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/phase0/` — `gen_10k.log`, `gen_125k.log`, `dist_10k.json`, `dist_125k.json`, `anatomy_10k_raw.txt`, `anatomy_10k_maintained.txt`, `anatomy_125k_raw.txt`, `anatomy_125k_maintained.txt`, `pg17_cycle.log`.
- Branch `ji-2026-12-08-02-storage-retention` (worktree `repo-ji02-storage`), base `4032085d…` (Track A §37 committed): `91b4285` guard alignment, `cded920` protected-set hardening, `547c495` checkpoint §40. Branch HEAD `547c4953c6825ad1b128c8fb29ed65767cd12b9f`. No push (Phase 5 queue). DB collection remains 247 (new guard tests are offline; re-verified 7/7 + Ruff clean post-rebase).
- Harnesses left stopped (PG16 55436, PG17 55437). Phase databases retained on the stopped PG16 cluster for Phase 1 clone work: `jobindex_benchmark_disposable` (125K, VACUUM-FULL-maintained state), `jobindex_benchmark_disposable_smoke` (10K, REINDEX-maintained), `jobindex_retention_gate0_rm19`.

Skipped/not checked: hosted anything (prohibited); production churn bloat profile (synthetic generator only); 500K point (not needed for Phase 0 sizing; slope from 10K/125K). Risk: VACUUM-FULL maintained numbers flatter production (generator heap bloat is synthetic) — sizing uses as-generated and REINDEX bases as primary.
