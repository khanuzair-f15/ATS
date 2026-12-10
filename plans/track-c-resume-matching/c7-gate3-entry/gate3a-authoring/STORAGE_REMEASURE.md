# Gate 3a storage re-measure — migrated schema (0033+0034)

**Method:** M18 measured-capacity-difference on disposable PG16+PG17 (ports 55541/55542, loopback only; hosted not measured). DB-A at `f06_mf1_publication_policy`, DB-B at `0034_c_skill_evidence`, assembled integrated chain (`run_chain.assemble`). Identical 50,000-job corpora (S11 generator verbatim, seed 20261209, 1.1 occ/job); DB-B carries dictionary v11 active (pending=0; v1 skill set, introduced_in=11), 6,309 registry rows, 2 epochs (current+superseded), 100 approval records. Occurrence enc via `skill_ids_enc_encode`; job unions via `skill_recompute_write` on a 200-job sample + bulk direct UPDATE as owner (labelled). Corpus basis packed (VACUUM FULL + ANALYZE), matching S11/VA. `run_storage.py` + `storage_results_pg16.json` / `storage_results_pg17.json` are the evidence. Migration-defect fix commit `e680553` (INSERT-bypass guards + SECURITY DEFINER stale-mark functions) landed after both engines' schema copies were assembled; the fix changes trigger timing and function bodies only — no table/column/index shapes (verified by diff of the assembled copies against `e680553`) — so the PG16 figures need no re-run for size purposes and the PG17 run completed on the shape-identical pre-fix copies.

## Verdicts (measured, migrated schema)

| Criterion | Ceiling | PG16 | PG17 | S11/VA spec-schema | Verdict |
|---|---|---|---|---|---|
| Fixed, one dictionary | ≤ 8 MiB | 0.719 MiB | 0.719 MiB | 0.625 MiB | **PASS** |
| Fixed, two-dict coexistence | ≤ 8 MiB | 0.727 MiB | 0.727 MiB | 0.633 MiB | **PASS** |
| Marginal s(1), 5.911 skills/job | ≤ 200 B/job | 161.71 | 161.38 | 159.42 / 159.25 (VA) | **PASS** |
| Marginal s(1), W1 8.494 skills/job | ≤ 200 B/job | 170.72 | 170.56 | 188.3 (VA) | **PASS** |
| Displacement @p=1, 5.911 (D1/marg400/marg340/reindex340) | 7,900/8,400/7,300/11,200 | 5072/5374/4534/7374 | 5063/5364/4526/7361 | PASS (S11 §4) | **PASS** |
| Displacement @p=1, W1 8.494 (D1/marg400/marg340/reindex340) | 7,900/8,400/7,300/11,200 | 5331/5648/4763/7747 | 5326/5643/4759/7740 | PASS (S11 §4) | **PASS** |

## Fixed components (one dictionary, MiB)

| Component | PG16 | PG17 |
|---|---|---|
| `skill_approval_record` | 0.109 | 0.109 |
| `skill_dictionary_version` | 0.078 | 0.078 |
| `skill_id_registry` | 0.406 | 0.406 |
| `skill_weights_epoch` | 0.094 | 0.094 |
| Δ `job` (shared-table delta) | 0.023 | 0.023 |
| Δ `job_occurrence` (shared-table delta) | 0.000 | 0.000 |
| Δ `source` (shared-table delta) | 0.000 | 0.000 |
| Δ `publication_approval_record` (shared-table delta) | 0.008 | 0.008 |
| **Total fixed** | **0.719** | **0.719** |

Two-dictionary coexistence delta: PG16 +8192 B, PG17 +8192 B (dict 12 building + 117 registry rows). Whole-DB size delta cross-check (one-dict): PG16 1171456 B, PG17 1146880 B.

## Marginal decomposition (B/job, p=1, packed basis)

| Density | Engine | Marginal | Job Δ | Occ Δ | GIN | Stale idx | job.skill_ids avg B | occ enc avg B | Eligible |
|---|---|---|---|---|---|---|---|---|---|
| 5.911 | PG16 | 161.71 | 112.56 | 49.15 | 19.01 | 0.16 | 44.5 | 9.7 | 26390 |
| 5.911 | PG17 | 161.38 | 112.23 | 49.15 | 19.01 | 0.16 | 44.5 | 9.7 | 26390 |
| 8.494 | PG16 | 170.72 | 119.93 | 50.79 | 25.07 | 0.16 | 54.9 | 12.9 | 26838 |
| 8.494 | PG17 | 170.56 | 119.77 | 50.79 | 25.07 | 0.16 | 54.9 | 12.9 | 26838 |

## Churn (5% occurrence refresh) + REINDEX workspace

| Density | Engine | Refreshed | Job total before→after churn | GIN before→after→reindexed | REINDEX workspace ≈ |
|---|---|---|---|---|---|
| 5.911 | PG16 | 2749 | 43442176→48652288 | 950272→950272→917504 | 917504 B |
| 5.911 | PG17 | 2749 | 43425792→48635904 | 950272→950272→917504 | 917504 B |
| 8.494 | PG16 | 2756 | 43843584→49086464 | 1253376→1253376→1196032 | 1196032 B |
| 8.494 | PG17 | 2756 | 43835392→49078272 | 1253376→1253376→1187840 | 1187840 B |

## Vs S11/VA spec-schema figures (labelled explanation)

- Fixed 0.719 MiB vs spec 0.625 MiB: the migrated fixed adds the empty `job_skill_ids_gin`/`job_skill_stale` indexes and `uq_publication_approval_record_seq` (shared-table deltas) plus 100 approval records (spec fixed had an empty approval table); the 6,309-row registry measures the same 0.406 MiB heap+PK class.
- Marginal W1 170.72 B/job vs VA spec 188.3: the migrated occurrence table never carried the int[] stage (VA final shape directly), and C columns land in the real wide job/job_occurrence tuple layout; GIN size at W1 is byte-identical to S11 (1,253,376 B) and job-array average matches (54.9 vs 55.4 B), so the delta is tuple-layout, not corpus drift (achieved densities 5.911/8.494 replicate S11 exactly).

## Probes & honesty labels

- Activation guard (pending>0): PG16 `blocked: activation blocked: 5 pending-review aliases (DO NOT ACTIVATE)`; PG17 `blocked: activation blocked: 5 pending-review aliases (DO NOT ACTIVATE)` (rolled-back probe).
- Registry negative probe (corpus_5911): PG16 `blocked: skill_id 999999 not valid for dict_version 11`; PG17 `blocked: skill_id 999999 not valid for dict_version 11`.
- Recompute sample (corpus_5911): 200/200 via `skill_recompute_write` on both engines; bulk remainder direct UPDATE as owner (epoch CAS shape honoured). Codec sample 50 occurrences: SQL encode == Python delta-varint, decode round-trips.
- Registry negative probe (corpus_w1): PG16 `blocked: skill_id 999999 not valid for dict_version 11`; PG17 `blocked: skill_id 999999 not valid for dict_version 11`.
- Recompute sample (corpus_w1): 200/200 via `skill_recompute_write` on both engines; bulk remainder direct UPDATE as owner (epoch CAS shape honoured). Codec sample 50 occurrences: SQL encode == Python delta-varint, decode round-trips.
- Dictionary v11 is the v1 skill set registered as version 11 (introduced_in=11); artifact/registry SHAs are the real build file hashes, manifest/weights SHAs are labelled synthetic pins (row bytes identical). Approval rows: 100 (decision-table scale assumption). Eligible definition follows S11 (canonical ∧ rng<0.6 ∧ non-empty union) for comparability; source basis set `permitted` in DB-B.
- Host load: PG16 [5.24658203125, 5.58837890625, 4.19970703125]→[4.19873046875, 4.95849609375, 4.72216796875]; PG17 [0.98974609375, 3.55126953125, 4.23486328125]→[3.1162109375, 5.37109375, 4.9716796875] (sizes unaffected; no timing verdicts). Hosted not measured; integrated/hosted verification retained.
- Skipped (not in task scope): p=0/p=0.5 marginal stages, epoch-publish cost, app-side bundle measures (S11/VA figures stand).
