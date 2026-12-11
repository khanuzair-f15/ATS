# Gate 5 performance + storage report — Track C Workstream D

**Date:** 2026-12-10 (overnight directive). **Schema:** migrated 0033+0034 on the assembled integrated chain (E 0025 → B 0026–0032 → F mf2/mf4/0026_scheduler_secret/mf1 → C 0033/0034), disposable PG16/PG17 clusters ports 55551/55552, loopback only; hosted not measured. DB-A at `f06_mf1_publication_policy`, DB-B at `0034_c_skill_evidence`. Cluster settings: shared_buffers=256MB, work_mem=16MB, max_parallel_workers_per_gather=2, autovacuum=off (controlled; maintenance measured explicitly), checkpoint_timeout=30min, max_wal_size=4GB, PG17 jit=off (disposable pg17root llvmjit precedent). Evidence: `run_gate5.py`, `gate5_results_pg16.json`, `gate5_results_pg17.json`, `app/app_measure.py` + `app/results.json`, `e_workloads/` (E-R10 scripts).

**Method.** Corpora: W1-shaped generator adapted to the 6,309-skill registry (shapes.py distributions — nested top-20 commons + Zipf tail over skill ranks; rank r → sorted skill_ids[r−1]; 1.1 occ/job; occ1 = union, occ2 (10%) = subset). Densities are realized-measured mean union skills/job. Storage basis: S11-comparable eligibility (canonical ∧ rng<0.6 ∧ non-empty union), p stages measured directly (p=0 no evidence; p=0.5 even-index jobs populated; p=1), packed VACUUM FULL + ANALYZE per stage, as-generated sizes also recorded. Occurrence evidence via `skill_ids_enc_encode`; job unions via `skill_recompute_write` on a 200-job sample per stage + bulk direct UPDATE as owner (labelled, Gate 3a basis). Harness load optimization (labelled): user triggers on job_occurrence are disabled during bulk COPY load chunks only (per-row counter/stale-mark/deferred-liveness work made COPY ~75 rows/s under host contention; FK RI stays enforced). Trigger-maintained state is restored exactly during load (live_occurrence_count recomputed per load chunk inside the load transaction; validation: open jobs without live occurrence = 0 and counter mismatches = 0 in both DBs, recorded per corpus in JSON `load_validation`; skill epoch stays at base on already-stale rows — 4-byte int, populate sets epoch+1 from base either way). Packed sizes and every measured state are identical to a trigger-on load; as-generated bloat differs (no per-row HOT counter updates) and as-generated figures are labelled accordingly. Populate registry checks and all measurement workloads (churn, flip, recompute) run with triggers on. Perf basis: high-eligibility variant (canonical ∧ non-empty) so candidate counts track W1; both GIN sizes recorded. Scoring: single-pass intersection (`skill_ids & user_ids` unnested, joined to IDF weights `idf1000_ln_v1`, integer score with single floor), frozen order `final_score DESC, sort_at DESC NULLS LAST, id ASC` (note: migrated `job.sort_at` is NOT NULL generated, so the NULL region is vacuous on this schema; the frozen predicate is retained verbatim). Shape B: overlap-count pre-rank to 5,000, exact rescore.

**Host contention.** Loadavg[0] at run boundaries ranged 3.6–5.3; per-repetition loadavg inside runs spanned ~1.1–11 (sibling workstreams shared the host; supplement variant runs executed at loadavg ~1.3–1.5). Every timing repetition records loadavg; repetitions with loadavg<1.5 are labelled uncontended and alone carry latency verdicts. Rows/buffers are contention-invariant and carry the W1-criteria verdicts. Sizes are contention-invariant.

## 1. Storage verdicts (measured, migrated schema, M18)

Ceilings (D-2 Option A, independent): fixed ≤8 MiB (normal + two-dictionary coexistence), marginal s(1) ≤200 B/job, displacement ≤7,900 / 8,400 / 7,300 / 11,200 (D1/marginal@400/marginal@340/REINDEX@340) at full coverage; 400 MiB total / 340 MiB usable.

| Corpus | Density (achieved) | Engine | s(0) | s(0.5) | s(1) | s(1)≤200 |
|---|---|---|---|---|---|---|
| c125_5911 (125,000) | 5.916 | PG16 | 53.81 | 116.33 | 163.84 | **PASS** |
| c125_5911 (125,000) | 5.916 | PG17 | 52.36 | 110.43 | 161.48 | **PASS** |
| c125_w1 (125,000) | 8.497 | PG16 | 54.79 | 127.4 | 187.37 | **PASS** |
| c125_w1 (125,000) | 8.497 | PG17 | 55.12 | 120.52 | 182.26 | **PASS** |
| c125_high12 (125,000) | 12.013 | PG16 | 52.63 | 138.02 | 215.22 | **FAIL** |
| c125_high12 (125,000) | 12.013 | PG17 | 53.15 | 138.35 | 216.01 | **FAIL** |
| c500_5911 (500,000) | 5.919 | PG16 | 49.07 | 100.66 | 148.28 | **PASS** |
| c500_5911 (500,000) | 5.919 | PG17 | 49.07 | 100.66 | 148.28 | **PASS** |
| c500_w1 (500,000) | 8.492 | PG16 | 48.76 | 115.72 | 173.52 | **PASS** |
| c500_w1 (500,000) | 8.492 | PG17 | 48.96 | 112.44 | 172.18 | **PASS** |

Fixed: one dictionary PG16 0.711 MiB / PG17 0.711 MiB; two-dictionary coexistence PG16 0.719 MiB / PG17 0.719 MiB (delta +8192 B) — ceiling 8 MiB: **PASS** (11.3× margin). Components (one dict, bytes):

| Component | PG16 | PG17 |
|---|---|---|
| `skill_approval_record` | 106,496 | 106,496 |
| `skill_dictionary_version` | 81,920 | 81,920 |
| `skill_id_registry` | 425,984 | 425,984 |
| `skill_weights_epoch` | 98,304 | 98,304 |
| Δ `job` (shared) | 24,576 | 24,576 |
| Δ `job_occurrence` (shared) | 0 | 0 |
| Δ `source` (shared) | 0 | 0 |
| Δ `publication_approval_record` (shared) | 8,192 | 8,192 |

### Displacement (M18 corpus-shrink, E anatomy inputs, measured s(p) + fixed)

| Corpus | p | D1 (≤7,900) | marg@400 (≤8,400) | marg@340 (≤7,300) | REINDEX@340 (≤11,200) | Verdict |
|---|---|---|---|---|---|---|
| c125_5911 | p0 | 1870/1826 | 1987/1940 | 1699/1660 | 2727/2662 | PASS |
| c125_5911 | p05 | 3747/3572 | 3974/3789 | 3362/3207 | 5461/5208 | PASS |
| c125_5911 | p1 | 5131/5063 | 5437/5365 | 4586/4526 | 7460/7362 | PASS |
| c125_w1 | p0 | 1900/1910 | 2019/2030 | 1726/1735 | 2771/2786 | PASS |
| c125_w1 | p05 | 4072/3870 | 4318/4104 | 3650/3471 | 5933/5640 | PASS |
| c125_w1 | p1 | 5804/5659 | 6147/5993 | 5180/5052 | 8425/8217 | PASS |
| c125_high12 | p0 | 1834/1850 | 1949/1966 | 1667/1681 | 2674/2698 | PASS |
| c125_high12 | p05 | 4383/4393 | 4647/4657 | 3925/3933 | 6382/6396 | PASS |
| c125_high12 | p1 | 6590/6612 | 6975/6999 | 5874/5893 | 9548/9580 | PASS |
| c500_5911 | p0 | 1726/1726 | 1834/1834 | 1571/1571 | 2515/2515 | PASS |
| c500_5911 | p05 | 3282/3282 | 3483/3483 | 2951/2951 | 4787/4787 | PASS |
| c500_5911 | p1 | 4682/4682 | 4962/4962 | 4189/4189 | 6812/6812 | PASS |
| c500_w1 | p0 | 1716/1722 | 1824/1830 | 1562/1568 | 2501/2510 | PASS |
| c500_w1 | p05 | 3729/3632 | 3955/3852 | 3346/3260 | 5435/5295 | PASS |
| c500_w1 | p1 | 5409/5371 | 5730/5689 | 4831/4798 | 7859/7804 | PASS |

Two-dictionary fixed gives the same verdicts at every point (full matrix in JSON). Ceilings bind at p=1 (D-2 §7); p=0/p=0.5 rows are reported for the re-acknowledgement-wave duty.

### Marginal decomposition at p=1 (packed basis, B/job)

| Corpus | Engine | s(1) | Job Δ | Occ Δ | GIN | Stale idx | job.skill_ids avg B | occ enc avg B | Eligible |
|---|---|---|---|---|---|---|---|---|---|
| c125_5911 | PG16 | 163.84 | 114.95 | 48.89 | 18.42 | 0.07 | 44.5 | 9.4 | 66,514 |
| c125_5911 | PG17 | 161.48 | 112.59 | 48.89 | 18.28 | 0.07 | 44.5 | 9.4 | 66,514 |
| c125_w1 | PG16 | 187.37 | 136.71 | 50.66 | 24.51 | 0.07 | 55.0 | 12.9 | 67,235 |
| c125_w1 | PG17 | 182.26 | 131.6 | 50.66 | 24.51 | 0.07 | 55.0 | 12.9 | 67,235 |
| c125_high12 | PG16 | 215.22 | 158.07 | 57.15 | 32.24 | 0.07 | 69.0 | 17.6 | 67,496 |
| c125_high12 | PG17 | 216.01 | 158.86 | 57.15 | 32.37 | 0.07 | 69.0 | 17.6 | 67,496 |
| c500_5911 | PG16 | 148.28 | 100.14 | 48.14 | 15.45 | 0.02 | 44.6 | 9.4 | 265,612 |
| c500_5911 | PG17 | 148.28 | 100.14 | 48.14 | 15.45 | 0.02 | 44.6 | 9.4 | 265,612 |
| c500_w1 | PG16 | 173.52 | 123.09 | 50.43 | 21.35 | 0.02 | 54.9 | 12.9 | 268,650 |
| c500_w1 | PG17 | 172.18 | 121.75 | 50.43 | 21.38 | 0.02 | 54.9 | 12.9 | 268,650 |

### Packed marginal at full canonical eligibility (realized-coverage basis)

Eligibility flipped to canonical ∧ non-empty union (full extraction coverage), VACUUM FULL + ANALYZE, then measured. This is the realized-coverage counterpart of the S11-comparable basis above; GIN is the eligibility-sensitive term.

| Corpus | Engine | Eligible | s(1) packed | ≤200 | vs E 189 charge | GIN B | Displacement (4 regimes) |
|---|---|---|---|---|---|---|---|
| c125_5911 | PG16 | 110,818 | 172.03 | **PASS** | -16.97 B/job | 3,350,528 | 5366/5685/4794/7798 PASS all |
| c125_5911 | PG17 | 110,818 | 170.13 | **PASS** | -18.87 B/job | 3,358,720 | 5312/5627/4746/7719 PASS all |
| c125_w1 | PG16 | 112,027 | 193.92 | **PASS** | +4.92 B/job | 4,538,368 | 5990/6343/5344/8691 PASS all |
| c125_w1 | PG17 | 112,027 | 193.92 | **PASS** | +4.92 B/job | 4,538,368 | 5990/6343/5344/8691 PASS all |
| c125_high12 | PG16 | 112,442 | 232.46 | **FAIL** | +43.46 B/job | 6,201,344 | 7071/7482/6298/10233 PASS all |
| c125_high12 | PG17 | 112,442 | 233.24 | **FAIL** | +44.24 B/job | 6,217,728 | 7093/7505/6317/10264 PASS all |
| c500_5911 | PG16 | 443,094 | 156.58 | **PASS** | -32.42 B/job | 11,870,208 | 4922/5216/4401/7159 PASS all |
| c500_5911 | PG17 | 443,094 | 156.58 | **PASS** | -32.42 B/job | 11,870,208 | 4922/5216/4401/7159 PASS all |
| c500_w1 | PG16 | 448,213 | 183.91 | **PASS** | -5.09 B/job | 16,392,192 | 5706/6043/5093/8284 PASS all |
| c500_w1 | PG17 | 448,213 | 183.63 | **PASS** | -5.37 B/job | 16,408,576 | 5698/6035/5086/8273 PASS all |

As-generated (pre-VACUUM FULL) s(1) and full table/index sizes per stage are in the JSON (`p1_as_generated`, `rel_sizes`). High-eligibility GIN delta (perf basis) per perf corpus:

- c125_w1 PG16: GIN 3,063,808 → 11,108,352 B at 112,027 eligible; s(1) high-eligibility (as-generated) 1339.49 B/job.
- c125_w1 PG17: GIN 3,063,808 → 11,116,544 B at 112,027 eligible; s(1) high-eligibility (as-generated) 1336.74 B/job.
- c500_w1 PG16: GIN 10,674,176 → 32,759,808 B at 448,213 eligible; s(1) high-eligibility (as-generated) 1136.03 B/job.
- c500_w1 PG17: GIN 10,690,560 → 32,423,936 B at 448,213 eligible; s(1) high-eligibility (as-generated) 1133.48 B/job.

### Direct capacity cross-check (synthetic basis, labelled)

- PG16: two-point slopes m_A=1278.54 B/job, m_B=1448.15 B/job → direct marginal 169.61 B/job, direct fixed 3,596,288 B; capacity displacement @400MiB 39,914 jobs, @340MiB 34,151 jobs. Synthetic corpus rows are narrower than E's anatomy corpus (no description bodies retained post-0016); this cross-check validates the marginal/fixed split, the ceiling verdict above uses the D-2 E-anatomy method.
- PG17: two-point slopes m_A=1278.52 B/job, m_B=1448.0 B/job → direct marginal 169.48 B/job, direct fixed 2,908,160 B; capacity displacement @400MiB 39,410 jobs, @340MiB 33,650 jobs. Synthetic corpus rows are narrower than E's anatomy corpus (no description bodies retained post-0016); this cross-check validates the marginal/fixed split, the ceiling verdict above uses the D-2 E-anatomy method.

### VA physical (occurrence delta-varint)

| Corpus | Engine | enc avg B | SQL decode rows/s | Python decode rows/s | Python encode rows/s | Round-trip mismatches |
|---|---|---|---|---|---|---|
| c125_w1 | PG16 | 12.91 | 275,139.8 | 23,735 | 22,595 | 0 / 50,000 |
| c125_w1 | PG17 | 12.91 | 3,311,778.1 | 230,968 | 301,208 | 0 / 50,000 |
| c500_w1 | PG16 | 12.91 | 2,460,279.2 | 154,020 | 181,239 | 0 / 50,000 |
| c500_w1 | PG17 | 12.91 | 3,072,297.4 | 160,442 | 177,933 | 0 / 50,000 |

### Churn, WAL, maintenance workspace (measured)

**c125_w1 PG16** (5% occ refresh waves + recompute-restore):

| Wave | Occs | Jobs touched | Refresh WAL B | Restore WAL B | GIN before→after refresh→after restore | Stale after refresh→restore |
|---|---|---|---|---|---|---|
| 0 | 6,877 | 6,877 | 38,875,938 | 26,659,962 | 4,939,776→4,939,776→6,029,312 | 6,877→0 |
| 1 | 6,878 | 6,878 | 29,221,583 | 24,575,412 | 6,029,312→6,029,312→7,127,040 | 6,878→0 |
| 2 | 6,878 | 6,878 | 36,368,718 | 27,815,029 | 7,127,040→7,127,040→8,224,768 | 6,878→0 |

- VACUUM (plain): 1.65s, WAL 34,851,153 B; job 174,596,096→175,718,400 B, occ 75,579,392→75,587,584 B (reclaim to FSM, relation size unchanged until VACUUM FULL/REINDEX).
- REINDEX CONCURRENTLY job_skill_ids_gin: 0.71s, WAL 3,504,105 B; GIN 8,749,056→4,571,136 B; sampled DB peak delta 4,571,136 B (workspace ≈ new index 4,571,136 B).
- VACUUM FULL job: 6.01s, WAL 101,692,871 B; sampled DB peak delta 107,921,408 B (table-copy workspace; job total after 112,410,624 B).

**c125_w1 PG17** (5% occ refresh waves + recompute-restore):

| Wave | Occs | Jobs touched | Refresh WAL B | Restore WAL B | GIN before→after refresh→after restore | Stale after refresh→restore |
|---|---|---|---|---|---|---|
| 0 | 6,877 | 6,877 | 38,864,212 | 26,651,193 | 4,939,776→4,939,776→6,029,312 | 6,877→0 |
| 1 | 6,878 | 6,878 | 29,221,144 | 24,569,102 | 6,029,312→6,029,312→7,127,040 | 6,878→0 |
| 2 | 6,878 | 6,878 | 36,365,526 | 27,807,827 | 7,127,040→7,127,040→8,224,768 | 6,878→0 |

- VACUUM (plain): 1.07s, WAL 34,596,089 B; job 174,596,096→175,718,400 B, occ 75,579,392→75,587,584 B (reclaim to FSM, relation size unchanged until VACUUM FULL/REINDEX).
- REINDEX CONCURRENTLY job_skill_ids_gin: 0.84s, WAL 3,512,247 B; GIN 8,749,056→4,571,136 B; sampled DB peak delta 4,571,136 B (workspace ≈ new index 4,571,136 B).
- VACUUM FULL job: 5.33s, WAL 101,296,820 B; sampled DB peak delta 109,355,008 B (table-copy workspace; job total after 112,410,624 B).

**c500_w1 PG16** (5% occ refresh waves + recompute-restore):

| Wave | Occs | Jobs touched | Refresh WAL B | Restore WAL B | GIN before→after refresh→after restore | Stale after refresh→restore |
|---|---|---|---|---|---|---|
| 0 | 27,511 | 27,511 | 120,823,359 | 107,430,322 | 16,392,192→16,392,192→21,405,696 | 27,511→0 |
| 1 | 27,512 | 27,512 | 118,541,420 | 138,265,415 | 21,405,696→21,405,696→23,216,128 | 27,512→0 |
| 2 | 27,512 | 27,512 | 109,623,726 | 120,112,008 | 23,216,128→23,216,128→24,117,248 | 27,512→0 |

- VACUUM (plain): 55.84s, WAL 113,786,765 B; job 605,650,944→605,667,328 B, occ 302,678,016→302,686,208 B (reclaim to FSM, relation size unchanged until VACUUM FULL/REINDEX).
- REINDEX CONCURRENTLY job_skill_ids_gin: 5.61s, WAL 9,841,888 B; GIN 24,117,248→16,703,488 B; sampled DB peak delta 16,703,488 B (workspace ≈ new index 16,703,488 B).
- VACUUM FULL job: 38.88s, WAL 406,754,601 B; sampled DB peak delta 441,491,456 B (table-copy workspace; job total after 441,475,072 B).

**c500_w1 PG17** (5% occ refresh waves + recompute-restore):

| Wave | Occs | Jobs touched | Refresh WAL B | Restore WAL B | GIN before→after refresh→after restore | Stale after refresh→restore |
|---|---|---|---|---|---|---|
| 0 | 27,511 | 27,511 | 120,570,371 | 107,266,575 | 16,408,576→16,408,576→21,430,272 | 27,511→0 |
| 1 | 27,512 | 27,512 | 236,231,843 | 309,311,944 | 21,430,272→21,430,272→23,273,472 | 27,512→0 |
| 2 | 27,512 | 27,512 | 331,337,682 | 119,589,514 | 23,273,472→23,273,472→24,068,096 | 27,512→0 |

- VACUUM (plain): 35.07s, WAL 164,344,665 B; job 602,521,600→602,537,984 B, occ 302,678,016→302,686,208 B (reclaim to FSM, relation size unchanged until VACUUM FULL/REINDEX).
- REINDEX CONCURRENTLY job_skill_ids_gin: 11.06s, WAL 9,846,289 B; GIN 24,068,096→16,719,872 B; sampled DB peak delta 16,719,872 B (workspace ≈ new index 16,719,872 B).
- VACUUM FULL job: 63.05s, WAL 405,142,498 B; sampled DB peak delta 441,253,888 B (table-copy workspace; job total after 441,368,576 B).

### Epoch publish, two-epoch retention, dictionary flip (measured)

- PG16 publish (20 cycles): WAL mean 1974.8 B/publish by LSN difference (min 1888, max 2800; pg_stat_wal delta 0 per cycle — counters flush lazily); latency p50 15.96ms p95 28.56ms (contention-labelled); epoch table 98,304→98,304 B (0.0 B/row at page granularity); servable undropped = 2 (two-epoch retention enforced: True), dropped rows 20, total epoch rows 22 (rows persist as audit evidence).
- PG17 publish (20 cycles): WAL mean 2387.6 B/publish by LSN difference (min 1888, max 11024; pg_stat_wal delta 0 per cycle — counters flush lazily); latency p50 24.7ms p95 42.9ms (contention-labelled); epoch table 98,304→98,304 B (0.0 B/row at page granularity); servable undropped = 2 (two-epoch retention enforced: True), dropped rows 20, total epoch rows 22 (rows persist as audit evidence).
- c125_w1 PG16 dict flip 11→12: 38.23s, WAL 560,055,362 B, stale-marked 125,000 jobs, eligible view → 0; flip back 0.1s WAL 0 B (re-activation does not auto-restore currency — stale stays 125,000); recompute-restore 125,000 jobs in 48.01s, WAL 490,107,791 B.
- c125_w1 PG17 dict flip 11→12: 35.76s, WAL 560,096,018 B, stale-marked 125,000 jobs, eligible view → 0; flip back 0.08s WAL 0 B (re-activation does not auto-restore currency — stale stays 125,000); recompute-restore 125,000 jobs in 36.18s, WAL 490,653,529 B.
- c500_w1 PG16 dict flip 11→12: 528.91s, WAL 1,999,424,035 B, stale-marked 500,000 jobs, eligible view → 0; flip back 2.67s WAL 0 B (re-activation does not auto-restore currency — stale stays 500,000); recompute-restore 500,000 jobs in 458.52s, WAL 2,730,730,776 B.
- c500_w1 PG17 dict flip 11→12: 709.06s, WAL 2,221,560,415 B, stale-marked 500,000 jobs, eligible view → 0; flip back 13.59s WAL 3,004 B (re-activation does not auto-restore currency — stale stays 500,000); recompute-restore 500,000 jobs in 908.44s, WAL 2,553,568,563 B.

## 2. Query performance (EXPLAIN ANALYZE BUFFERS, measured)

W1 criteria (Gate 1 freeze, ≈1.5× headroom over W1 measured): common ≤200K rows proc (B) / ≤500K (A), ≤4,000 buffers; mixed10 ≤130K / ≤4,000; rare ≤6K / ≤700; single ≤200K (B) / ≤350K (A) / ≤4,000; max200 ≤750K / ≤6,000 with shape B mandatory. mixed20 and max100 have no frozen W1 criterion — measured values are reported against the nearest frozen class as a labelled reference, not a verdict. Latency targets (binding): median ≤500 ms, p95 ≤1,000 ms per class, 2 s statement timeout; verdicts only from uncontended repetitions (loadavg<1.5). Per-page budget = first-page budget.

### c125_w1 PG16 (eligible 112,027; quiet window: waited 480s, achieved=True)

| Class | E | Shape | Rows proc (med) | Buffers (med) | Rows scored | Exec ms p50/p95 (all reps) | W1 rows/buffers | Latency verdict |
|---|---|---|---|---|---|---|---|---|
| common | 31,832 | A | 414,902 | 15,076 | 31,832 | 1687.74/3025.65 | **FAIL** (≤500,000/4,000) | median **FAIL**, p95 **FAIL** (uncontended) |
| common | 31,832 | B | 221,518 | 15,076 | 5,000 | 1927.57/2386.09 | **FAIL** (≤200,000/4,000) | median **FAIL**, p95 **FAIL** (uncontended) |
| mixed10 | 10,193 | A | 186,608 | 15,076 | 10,193 | 2032.54/3451.57 | **FAIL** (≤130,000/4,000) | median **FAIL**, p95 **FAIL** (uncontended) |
| mixed10 | 10,193 | B | 170,643 | 15,076 | 5,000 | 1097.42/2088.45 | **FAIL** (≤130,000/4,000) | not verdicted (contended; indicative only) |
| mixed20 | 17,482 | A | 232,366 | 15,076 | 17,482 | 1688.42/2367.74 | — | not verdicted (contended; indicative only) |
| mixed20 | 17,482 | B | 179,956 | 15,076 | 5,000 | 1908.75/2076.97 | — | not verdicted (contended; indicative only) |
| rare | 335 | A | 126,698 | 15,076 | 335 | 869.81/1508.87 | **FAIL** (≤6,000/700) | not verdicted (contended; indicative only) |
| rare | 335 | B | 127,368 | 15,076 | 335 | 1168.08/1514.07 | **FAIL** (≤6,000/700) | not verdicted (contended; indicative only) |
| single | 28,015 | A | 308,174 | 15,076 | 28,015 | 2308.58/3720.0 | **FAIL** (≤350,000/4,000) | not verdicted (contended; indicative only) |
| single | 28,015 | B | 187,701 | 15,076 | 5,000 | 2336.16/3386.82 | **FAIL** (≤200,000/4,000) | not verdicted (contended; indicative only) |
| max100 | 101,541 | A | 1,369,476 | 15,076 | 101,541 | 8980.8/9422.54 | — | not verdicted (contended; indicative only) |
| max100 | 101,541 | B | 393,553 | 15,076 | 5,000 | 3411.57/6019.74 | — | not verdicted (contended; indicative only) |
| max200 | 107,875 | A | 1,705,357 | 15,076 | 107,875 | 8824.7/9893.22 | buffers **FAIL** (≤6,000; rows unbounded for A) | not verdicted (contended; indicative only) |
| max200 | 107,875 | B | 402,311 | 15,076 | 5,000 | 3816.62/4908.01 | **FAIL** (≤750,000/6,000) | not verdicted (contended; indicative only) |

Recall of shape B vs uncapped reference (thresholds R@20≥0.95, R@100≥0.90, R@500≥0.85, overlap≥0.75):

| Class | R@20 | R@100 | R@500 | Seq overlap | B passes | Bounded |
|---|---|---|---|---|---|---|
| common | 1.0 | 1.0 | 1.0 | 0.92 | PASS | True |
| mixed10 | 1.0 | 1.0 | 0.872 | 0.562 | **FAIL** | True |
| mixed20 | 1.0 | 1.0 | 0.972 | 0.4756 | **FAIL** | True |
| rare | 1.0 | 1.0 | 1.0 | 1.0 | PASS | False |
| single | 1.0 | 1.0 | 1.0 | 0.9094 | PASS | True |
| max100 | 1.0 | 1.0 | 1.0 | 0.6678 | **FAIL** | True |
| max200 | 1.0 | 1.0 | 1.0 | 0.4944 | **FAIL** | True |

- Deep page common A (keyset after rank 4,000): rows proc 406,902, buffers 15,076, exec p50 2936.45ms vs first page rows 414,902 — per-page cost O(E) confirmed on the migrated schema.
- Deep page max200 A (keyset after rank 4,000): rows proc 1,697,357, buffers 15,076, exec p50 8397.57ms vs first page rows 1,705,357 — per-page cost O(E) confirmed on the migrated schema.
- Determinism common A: identical=True (SHA-256 0c0aa311ba2a42ad…).

### c125_w1 PG17 (eligible 112,027; quiet window: waited 90s, achieved=True)

| Class | E | Shape | Rows proc (med) | Buffers (med) | Rows scored | Exec ms p50/p95 (all reps) | W1 rows/buffers | Latency verdict |
|---|---|---|---|---|---|---|---|---|
| common | 31,832 | A | 446,736 | 7,558 | 31,832 | 253.28/308.0 | **FAIL** (≤500,000/4,000) | median PASS, p95 PASS (uncontended) |
| common | 31,832 | B | 227,445 | 7,660 | 5,000 | 194.95/245.11 | **FAIL** (≤200,000/4,000) | median PASS, p95 PASS (uncontended) |
| mixed10 | 10,193 | A | 196,803 | 7,558 | 10,193 | 186.4/207.92 | **FAIL** (≤130,000/4,000) | median PASS, p95 PASS (uncontended) |
| mixed10 | 10,193 | B | 176,567 | 7,660 | 5,000 | 198.01/218.22 | **FAIL** (≤130,000/4,000) | median PASS, p95 PASS (uncontended) |
| mixed20 | 17,482 | A | 232,366 | 7,556 | 17,482 | 224.68/235.67 | — | median PASS, p95 PASS (uncontended) |
| mixed20 | 17,482 | B | 185,875 | 7,660 | 5,000 | 188.46/221.36 | — | median PASS, p95 PASS (uncontended) |
| rare | 335 | A | 127,035 | 7,558 | 335 | 127.06/189.89 | **FAIL** (≤6,000/700) | median PASS, p95 PASS (uncontended) |
| rare | 335 | B | 127,706 | 7,660 | 335 | 123.68/177.87 | **FAIL** (≤6,000/700) | median PASS, p95 PASS (uncontended) |
| single | 28,015 | A | 364,203 | 7,660 | 28,015 | 203.15/238.34 | **FAIL** (≤350,000/4,000) | median PASS, p95 PASS (uncontended) |
| single | 28,015 | B | 186,120 | 7,660 | 5,000 | 185.08/193.43 | **FAIL** (≤200,000/4,000) | median PASS, p95 PASS (uncontended) |
| max100 | 101,541 | A | 1,369,476 | 7,556 | 101,541 | 802.13/859.58 | — | median **FAIL**, p95 PASS (uncontended) |
| max100 | 101,541 | B | 399,548 | 7,660 | 5,000 | 365.4/448.53 | — | median PASS, p95 PASS (uncontended) |
| max200 | 107,875 | A | 1,705,357 | 7,556 | 107,875 | 1037.44/1071.74 | buffers **FAIL** (≤6,000; rows unbounded for A) | median **FAIL**, p95 **FAIL** (uncontended) |
| max200 | 107,875 | B | 408,230 | 7,660 | 5,000 | 462.79/520.34 | **FAIL** (≤750,000/6,000) | median PASS, p95 PASS (uncontended) |

Recall of shape B vs uncapped reference (thresholds R@20≥0.95, R@100≥0.90, R@500≥0.85, overlap≥0.75):

| Class | R@20 | R@100 | R@500 | Seq overlap | B passes | Bounded |
|---|---|---|---|---|---|---|
| common | 1.0 | 1.0 | 1.0 | 0.92 | PASS | True |
| mixed10 | 1.0 | 1.0 | 0.872 | 0.562 | **FAIL** | True |
| mixed20 | 1.0 | 1.0 | 0.972 | 0.4756 | **FAIL** | True |
| rare | 1.0 | 1.0 | 1.0 | 1.0 | PASS | False |
| single | 1.0 | 1.0 | 1.0 | 0.9094 | PASS | True |
| max100 | 1.0 | 1.0 | 1.0 | 0.6678 | **FAIL** | True |
| max200 | 1.0 | 1.0 | 1.0 | 0.4944 | **FAIL** | True |

- Deep page common A (keyset after rank 4,000): rows proc 438,736, buffers 7,558, exec p50 227.17ms vs first page rows 446,736 — per-page cost O(E) confirmed on the migrated schema.
- Deep page max200 A (keyset after rank 4,000): rows proc 1,697,357, buffers 7,556, exec p50 1040.92ms vs first page rows 1,705,357 — per-page cost O(E) confirmed on the migrated schema.
- Determinism common A: identical=True (SHA-256 0c0aa311ba2a42ad…).

### c500_w1 PG16 (eligible 448,213; quiet window: waited 120s, achieved=False)

| Class | E | Shape | Rows proc (med) | Buffers (med) | Rows scored | Exec ms p50/p95 (all reps) | W1 rows/buffers | Latency verdict |
|---|---|---|---|---|---|---|---|---|
| common | 127,831 | A | 1,626,221 | 30,393 | 127,831 | 1799.0/2002.97 | **FAIL** (≤500,000/4,000) | not verdicted (contended; indicative only) |
| common | 127,831 | B | 653,703 | 30,393 | 5,000 | 1157.94/1249.98 | **FAIL** (≤200,000/4,000) | not verdicted (contended; indicative only) |
| mixed10 | 41,640 | A | 713,906 | 30,393 | 41,640 | 1588.76/1958.35 | **FAIL** (≤130,000/4,000) | not verdicted (contended; indicative only) |
| mixed10 | 41,640 | B | 540,706 | 30,393 | 5,000 | 1392.51/1548.6 | **FAIL** (≤130,000/4,000) | not verdicted (contended; indicative only) |
| max200 | 431,471 | A | 6,780,221 | 30,393 | 431,471 | 8496.05/8498.07 | buffers **FAIL** (≤6,000; rows unbounded for A) | not verdicted (contended; indicative only) |
| max200 | 431,471 | B | 1,096,013 | 30,393 | 5,000 | 3924.32/3958.8 | **FAIL** (≤750,000/6,000) | not verdicted (contended; indicative only) |

Recall of shape B vs uncapped reference (thresholds R@20≥0.95, R@100≥0.90, R@500≥0.85, overlap≥0.75):

| Class | R@20 | R@100 | R@500 | Seq overlap | B passes | Bounded |
|---|---|---|---|---|---|---|
| common | 1.0 | 1.0 | 1.0 | 0.9264 | PASS | True |
| mixed10 | 1.0 | 1.0 | 1.0 | 0.3922 | **FAIL** | True |
| max200 | 1.0 | 1.0 | 0.898 | 0.4884 | **FAIL** | True |

- Deep page common A (keyset after rank 4,000): rows proc 1,618,221, buffers 30,393, exec p50 2092.93ms vs first page rows 1,626,221 — per-page cost O(E) confirmed on the migrated schema.
- Deep page max200 A (keyset after rank 4,000): rows proc 6,772,221, buffers 30,393, exec p50 7746.42ms vs first page rows 6,780,221 — per-page cost O(E) confirmed on the migrated schema.
- Determinism common A: identical=True (SHA-256 0f3810d849e8ff6c…).

### c500_w1 PG17 (eligible 448,213; quiet window: waited 120s, achieved=False)

| Class | E | Shape | Rows proc (med) | Buffers (med) | Rows scored | Exec ms p50/p95 (all reps) | W1 rows/buffers | Latency verdict |
|---|---|---|---|---|---|---|---|---|
| common | 127,831 | A | 1,754,052 | 30,376 | 127,831 | 1970.42/2380.32 | **FAIL** (≤500,000/4,000) | not verdicted (contended; indicative only) |
| common | 127,831 | B | 659,643 | 30,478 | 5,000 | 1085.39/1343.65 | **FAIL** (≤200,000/4,000) | not verdicted (contended; indicative only) |
| mixed10 | 41,640 | A | 755,547 | 30,376 | 41,640 | 1185.96/1299.54 | **FAIL** (≤130,000/4,000) | not verdicted (contended; indicative only) |
| mixed10 | 41,640 | B | 546,629 | 30,478 | 5,000 | 1203.38/1300.17 | **FAIL** (≤130,000/4,000) | not verdicted (contended; indicative only) |
| max200 | 431,471 | A | 6,780,221 | 30,374 | 431,471 | 11362.26/13004.7 | buffers **FAIL** (≤6,000; rows unbounded for A) | not verdicted (contended; indicative only) |
| max200 | 431,471 | B | 1,101,952 | 30,478 | 5,000 | 2902.32/3126.32 | **FAIL** (≤750,000/6,000) | not verdicted (contended; indicative only) |

Recall of shape B vs uncapped reference (thresholds R@20≥0.95, R@100≥0.90, R@500≥0.85, overlap≥0.75):

| Class | R@20 | R@100 | R@500 | Seq overlap | B passes | Bounded |
|---|---|---|---|---|---|---|
| common | 1.0 | 1.0 | 1.0 | 0.9264 | PASS | True |
| mixed10 | 1.0 | 1.0 | 1.0 | 0.3922 | **FAIL** | True |
| max200 | 1.0 | 1.0 | 0.898 | 0.4884 | **FAIL** | True |

- Deep page common A (keyset after rank 4,000): rows proc 1,746,052, buffers 30,376, exec p50 1743.5ms vs first page rows 1,754,052 — per-page cost O(E) confirmed on the migrated schema.
- Deep page max200 A (keyset after rank 4,000): rows proc 6,772,221, buffers 30,374, exec p50 8899.67ms vs first page rows 6,780,221 — per-page cost O(E) confirmed on the migrated schema.
- Determinism common A: identical=True (SHA-256 0f3810d849e8ff6c…).

### Candidate-generation diagnosis + remediation (measured, 125K W1)

Main-run signature: buffers flat at the full eligible-scan cost for every class (rare E=335 processed ~127K rows) — the partial GIN index is not reached through the `security_barrier` `match_eligible_job` view because the intarray `&&` qual is not leakproof and cannot be pushed inside the barrier subquery. Supplement (`supplement_direct.py`, identical rebuilt corpus, density + load-validation asserted equal; V1 rows reproduce the main run exactly) measured four candidate-generation variants: V1 view (as-migrated), V2 direct-table (view predicates inlined), V3 barrier-off view (disposable only), V4 narrow eligible-only candidate table + GIN (disposable only). Result-set identity (top-5,000 SHA-256, shape A) is asserted pairwise vs V2 on the pristine corpus (V3 captured before the extraction-interference suites modify the corpus). Note on buffers: main-run V1 buffers are flat at 15,076 (PG16) while supplement V1 buffers are flat at 7,559 — same rows, different physical packing history (supplement packs after the eligibility flip); both are the full-scan signature and both fail the buffers criteria.

**PG16** (eligible 112,027; identity V1/V3/V4 vs V2 per class: common=Y/Y/Y; mixed10=Y/Y/Y; mixed20=Y/Y/Y; rare=Y/Y/Y; single=Y/Y/Y; max100=Y/Y/Y; max200=Y/Y/Y). Rare-class plan nodes — V1_view_barrier: Limit → Sort → Subquery Scan → Aggregate → Hash Join → Nested Loop → Subquery Scan → Seq Scan on job; V2_direct: Limit → Sort → Subquery Scan → Aggregate → Seq Scan on skill_dictionary_version → Nested Loop → Nested Loop → Bitmap Heap Scan on job; V3_view_no_barrier: Limit → Sort → Subquery Scan → Aggregate → Seq Scan on skill_dictionary_version → Nested Loop → Nested Loop → Bitmap Heap Scan on job.

| Class | E | Variant | A rows/buffers | A exec p50/p95 ms | B rows/buffers | B exec p50/p95 ms | W1 A | W1 B |
|---|---|---|---|---|---|---|---|---|
| common | 31,832 | V1_view | 414,902/7,556 | 268.38/278.75 | 221,518/7,556 | 207.13/211.8 | **FAIL** | **FAIL** |
| common | 31,832 | V2_direct | 334,707/7,517 | 162.83/163.86 | 147,216/7,561 | 132.66/165.18 | **FAIL** | **FAIL** |
| common | 31,832 | V3_view_no_barrier | 334,707/7,517 | 172.53/189.99 | 147,306/7,561 | 120.59/181.15 | **FAIL** | **FAIL** |
| common | 31,832 | V4_narrow | 302,874/1,664 | 159.83/208.22 | 114,958/1,735 | 81.11/89.92 | PASS | PASS |
| mixed10 | 10,193 | V1_view | 186,608/7,556 | 191.61/196.56 | 170,643/7,556 | 187.49/190.51 | **FAIL** | **FAIL** |
| mixed10 | 10,193 | V2_direct | 84,774/5,701 | 53.51/65.66 | 68,809/5,701 | 53.7/53.88 | **FAIL** | **FAIL** |
| mixed10 | 10,193 | V3_view_no_barrier | 84,774/5,701 | 51.43/56.29 | 68,809/5,701 | 54.43/56.48 | **FAIL** | **FAIL** |
| mixed10 | 10,193 | V4_narrow | 74,580/1,664 | 82.09/90.14 | 58,615/1,664 | 85.47/88.2 | PASS | PASS |
| mixed20 | 17,482 | V1_view | 232,366/7,556 | 241.38/281.96 | 179,956/7,556 | 218.9/254.62 | — | — |
| mixed20 | 17,482 | V2_direct | 137,821/6,987 | 89.36/112.45 | 85,411/6,987 | 74.75/76.27 | — | — |
| mixed20 | 17,482 | V3_view_no_barrier | 137,821/6,987 | 92.53/108.42 | 85,411/6,987 | 79.59/80.48 | — | — |
| mixed20 | 17,482 | V4_narrow | 120,338/1,664 | 119.8/123.59 | 67,928/1,664 | 119.72/140.98 | — | — |
| rare | 335 | V1_view | 126,698/7,556 | 142.16/185.06 | 127,368/7,556 | 128.47/132.73 | **FAIL** | **FAIL** |
| rare | 335 | V2_direct | 2,727/336 | 2.36/2.5 | 3,397/336 | 2.84/3.36 | PASS | PASS |
| rare | 335 | V3_view_no_barrier | 2,727/336 | 2.03/2.17 | 3,397/336 | 2.48/2.76 | PASS | PASS |
| rare | 335 | V4_narrow | 2,391/1,664 | 33.53/34.19 | 3,061/1,664 | 33.94/34.68 | **FAIL** | **FAIL** |
| single | 28,015 | V1_view | 308,174/7,556 | 227.8/238.98 | 180,084/7,556 | 196.26/197.46 | **FAIL** | **FAIL** |
| single | 28,015 | V2_direct | 208,764/7,434 | 146.69/160.84 | 103,689/7,434 | 85.95/100.46 | **FAIL** | **FAIL** |
| single | 28,015 | V3_view_no_barrier | 208,764/7,434 | 121.41/122.27 | 103,689/7,434 | 109.76/203.6 | **FAIL** | **FAIL** |
| single | 28,015 | V4_narrow | 180,748/1,664 | 114.33/116.11 | 75,673/1,664 | 82.08/87.86 | PASS | PASS |
| max100 | 101,541 | V1_view | 1,369,476/7,556 | 818.21/860.42 | 393,553/7,556 | 425.72/436.1 | — | — |
| max100 | 101,541 | V2_direct | 1,257,449/7,556 | 735.47/757.23 | 287,451/7,658 | 329.49/435.83 | — | — |
| max100 | 101,541 | V3_view_no_barrier | 1,257,449/7,556 | 756.76/817.34 | 287,460/7,658 | 384.33/415.67 | — | — |
| max100 | 101,541 | V4_narrow | 1,257,448/1,664 | 722.09/728.0 | 287,036/1,735 | 237.67/260.56 | — | — |
| max200 | 107,875 | V1_view | 1,705,357/7,556 | 1083.94/1099.03 | 402,311/7,556 | 552.92/631.59 | **FAIL** | **FAIL** |
| max200 | 107,875 | V2_direct | 1,593,330/7,556 | 1015.65/1039.09 | 296,133/7,658 | 414.01/420.74 | **FAIL** | **FAIL** |
| max200 | 107,875 | V3_view_no_barrier | 1,593,330/7,556 | 994.68/1017.6 | 296,169/7,658 | 406.19/462.26 | **FAIL** | **FAIL** |
| max200 | 107,875 | V4_narrow | 1,593,329/1,664 | 939.38/1005.91 | 295,748/1,735 | 342.73/440.36 | PASS | PASS |

Direct-path deep pages (keyset after rank 4,000): common rows 326,707, buffers 7,517, exec p50 166.88ms; max200 rows 1,585,330, buffers 7,556, exec p50 1025.79ms.

Shape-B pre-rank bound sweep on the direct path (priced options for bound-5,000 seq-overlap floor failures; recall vs uncapped shape-A reference):

| Class | Bound | Rows proc | Buffers | Exec p50/p95 ms | R@20 | R@100 | R@500 | Overlap | B passes |
|---|---|---|---|---|---|---|---|---|---|
| mixed10 (E=10,193) | 5000 | 68,809 | 5,701 | 53.84/54.05 | 1.0 | 1.0 | 0.872 | 0.562 | **FAIL** |
| mixed10 (E=10,193) | 10000 | 103,809 | 5,701 | 73.14/73.71 | 1.0 | 1.0 | 0.994 | 0.987 | PASS |
| mixed20 (E=17,482) | 5000 | 85,411 | 6,987 | 79.13/80.37 | 1.0 | 1.0 | 0.972 | 0.4756 | **FAIL** |
| mixed20 (E=17,482) | 10000 | 120,411 | 6,987 | 97.44/98.72 | 1.0 | 1.0 | 0.986 | 0.687 | **FAIL** |
| max100 (E=101,541) | 5000 | 287,460 | 7,658 | 354.48/365.77 | 1.0 | 1.0 | 1.0 | 0.6678 | **FAIL** |
| max100 (E=101,541) | 10000 | 407,286 | 7,658 | 406.99/411.66 | 1.0 | 1.0 | 1.0 | 0.9206 | PASS |
| max100 (E=101,541) | 20000 | 618,208 | 7,658 | 558.94/634.07 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| max100 (E=101,541) | 40000 | 922,824 | 7,658 | 664.7/667.54 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| max200 (E=107,875) | 5000 | 296,193 | 7,658 | 428.86/450.39 | 1.0 | 1.0 | 1.0 | 0.4944 | **FAIL** |
| max200 (E=107,875) | 10000 | 434,676 | 7,658 | 534.17/572.06 | 1.0 | 1.0 | 1.0 | 0.8516 | PASS |
| max200 (E=107,875) | 20000 | 657,668 | 7,658 | 644.83/704.52 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| max200 (E=107,875) | 40000 | 1,044,795 | 7,658 | 854.63/1131.17 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| common (E=31,832) | 5000 | 147,288 | 7,561 | 150.49/203.04 | 1.0 | 1.0 | 1.0 | 0.92 | PASS |
| common (E=31,832) | 10000 | 217,382 | 7,561 | 194.84/216.56 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| common (E=31,832) | 20000 | 323,715 | 7,517 | 189.54/207.18 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| single (E=28,015) | 5000 | 103,689 | 7,434 | 86.6/130.16 | 1.0 | 1.0 | 1.0 | 0.9094 | PASS |
| single (E=28,015) | 10000 | 138,689 | 7,434 | 112.75/153.78 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| single (E=28,015) | 20000 | 208,689 | 7,434 | 141.91/149.07 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |

**PG17** (eligible 112,027; identity V1/V3/V4 vs V2 per class: common=Y/Y/Y; mixed10=Y/Y/Y; mixed20=Y/Y/Y; rare=Y/Y/Y; single=Y/Y/Y; max100=Y/Y/Y; max200=Y/Y/Y). Rare-class plan nodes — V1_view_barrier: Limit → Sort → Subquery Scan → Aggregate → Hash Join → Nested Loop → Gather → Subquery Scan; V2_direct: Limit → Sort → Subquery Scan → Aggregate → Seq Scan on skill_dictionary_version → Nested Loop → Nested Loop → Bitmap Heap Scan on job; V3_view_no_barrier: Limit → Sort → Subquery Scan → Aggregate → Seq Scan on skill_dictionary_version → Nested Loop → Nested Loop → Bitmap Heap Scan on job.

| Class | E | Variant | A rows/buffers | A exec p50/p95 ms | B rows/buffers | B exec p50/p95 ms | W1 A | W1 B |
|---|---|---|---|---|---|---|---|---|
| common | 31,832 | V1_view | 446,736/7,558 | 240.16/270.84 | 227,508/7,660 | 186.95/201.41 | **FAIL** | **FAIL** |
| common | 31,832 | V2_direct | 334,707/7,517 | 158.28/161.09 | 147,270/7,561 | 117.02/131.59 | **FAIL** | **FAIL** |
| common | 31,832 | V3_view_no_barrier | 334,707/7,517 | 165.09/199.46 | 147,267/7,561 | 117.87/148.59 | **FAIL** | **FAIL** |
| common | 31,832 | V4_narrow | 302,874/1,664 | 173.45/193.0 | 114,982/1,735 | 105.21/110.53 | PASS | PASS |
| mixed10 | 10,193 | V1_view | 196,803/7,558 | 184.26/200.11 | 176,549/7,660 | 181.77/205.08 | **FAIL** | **FAIL** |
| mixed10 | 10,193 | V2_direct | 84,774/5,701 | 49.34/65.97 | 68,809/5,701 | 51.82/53.29 | **FAIL** | **FAIL** |
| mixed10 | 10,193 | V3_view_no_barrier | 84,774/5,701 | 50.67/52.02 | 68,809/5,701 | 52.4/75.84 | **FAIL** | **FAIL** |
| mixed10 | 10,193 | V4_narrow | 74,580/1,664 | 77.48/78.48 | 58,615/1,664 | 81.15/83.16 | PASS | PASS |
| mixed20 | 17,482 | V1_view | 232,366/7,556 | 225.57/225.91 | 185,830/7,660 | 190.7/202.69 | — | — |
| mixed20 | 17,482 | V2_direct | 137,821/6,987 | 83.61/86.1 | 85,411/6,987 | 76.18/78.58 | — | — |
| mixed20 | 17,482 | V3_view_no_barrier | 137,821/6,987 | 85.24/87.45 | 85,411/6,987 | 76.85/91.99 | — | — |
| mixed20 | 17,482 | V4_narrow | 120,338/1,664 | 111.33/111.77 | 67,928/1,664 | 106.3/115.77 | — | — |
| rare | 335 | V1_view | 127,035/7,558 | 115.01/173.86 | 127,706/7,660 | 134.65/161.58 | **FAIL** | **FAIL** |
| rare | 335 | V2_direct | 2,727/336 | 1.77/2.72 | 3,397/336 | 2.07/2.31 | PASS | PASS |
| rare | 335 | V3_view_no_barrier | 2,727/336 | 1.55/1.97 | 3,397/336 | 1.97/2.18 | PASS | PASS |
| rare | 335 | V4_narrow | 2,391/1,664 | 31.86/32.18 | 3,061/1,664 | 31.98/32.14 | **FAIL** | **FAIL** |
| single | 28,015 | V1_view | 364,203/7,660 | 211.4/245.48 | 186,057/7,660 | 185.93/196.98 | **FAIL** | **FAIL** |
| single | 28,015 | V2_direct | 208,764/7,434 | 115.97/117.8 | 103,689/7,434 | 82.67/104.78 | **FAIL** | **FAIL** |
| single | 28,015 | V3_view_no_barrier | 208,764/7,434 | 125.75/165.88 | 103,689/7,434 | 95.33/229.02 | **FAIL** | **FAIL** |
| single | 28,015 | V4_narrow | 180,748/1,664 | 105.97/109.3 | 75,673/1,664 | 79.31/81.08 | PASS | PASS |
| max100 | 101,541 | V1_view | 1,369,476/7,556 | 821.16/825.53 | 399,509/7,660 | 360.9/400.37 | — | — |
| max100 | 101,541 | V2_direct | 1,257,449/7,556 | 721.82/828.26 | 287,526/7,658 | 345.7/374.22 | — | — |
| max100 | 101,541 | V3_view_no_barrier | 1,257,449/7,556 | 727.92/736.85 | 287,514/7,658 | 320.87/358.49 | — | — |
| max100 | 101,541 | V4_narrow | 1,257,448/1,664 | 707.23/715.14 | 286,966/1,735 | 243.94/261.87 | — | — |
| max200 | 107,875 | V1_view | 1,705,357/7,556 | 1070.21/1083.93 | 408,221/7,660 | 474.73/499.0 | **FAIL** | **FAIL** |
| max200 | 107,875 | V2_direct | 1,593,330/7,556 | 986.99/1207.41 | 296,190/7,658 | 513.99/544.27 | **FAIL** | **FAIL** |
| max200 | 107,875 | V3_view_no_barrier | 1,593,330/7,556 | 994.42/1021.6 | 296,223/7,658 | 443.7/490.34 | **FAIL** | **FAIL** |
| max200 | 107,875 | V4_narrow | 1,593,329/1,664 | 996.6/1027.44 | 295,712/1,735 | 343.64/397.57 | PASS | PASS |

Direct-path deep pages (keyset after rank 4,000): common rows 326,707, buffers 7,517, exec p50 159.41ms; max200 rows 1,585,330, buffers 7,556, exec p50 1013.49ms.

Shape-B pre-rank bound sweep on the direct path (priced options for bound-5,000 seq-overlap floor failures; recall vs uncapped shape-A reference):

| Class | Bound | Rows proc | Buffers | Exec p50/p95 ms | R@20 | R@100 | R@500 | Overlap | B passes |
|---|---|---|---|---|---|---|---|---|---|
| mixed10 (E=10,193) | 5000 | 68,809 | 5,701 | 54.36/57.03 | 1.0 | 1.0 | 0.872 | 0.562 | **FAIL** |
| mixed10 (E=10,193) | 10000 | 103,809 | 5,701 | 68.15/87.53 | 1.0 | 1.0 | 0.994 | 0.987 | PASS |
| mixed20 (E=17,482) | 5000 | 85,411 | 6,987 | 75.28/75.8 | 1.0 | 1.0 | 0.972 | 0.4756 | **FAIL** |
| mixed20 (E=17,482) | 10000 | 120,411 | 6,987 | 96.75/99.23 | 1.0 | 1.0 | 0.986 | 0.687 | **FAIL** |
| max100 (E=101,541) | 5000 | 287,478 | 7,658 | 360.96/420.71 | 1.0 | 1.0 | 1.0 | 0.6678 | **FAIL** |
| max100 (E=101,541) | 10000 | 407,370 | 7,658 | 458.01/481.43 | 1.0 | 1.0 | 1.0 | 0.9206 | PASS |
| max100 (E=101,541) | 20000 | 618,160 | 7,658 | 554.78/574.68 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| max100 (E=101,541) | 40000 | 922,875 | 7,658 | 657.42/792.55 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| max200 (E=107,875) | 5000 | 296,217 | 7,658 | 448.85/452.59 | 1.0 | 1.0 | 1.0 | 0.4944 | **FAIL** |
| max200 (E=107,875) | 10000 | 434,727 | 7,658 | 561.43/563.13 | 1.0 | 1.0 | 1.0 | 0.8516 | PASS |
| max200 (E=107,875) | 20000 | 657,653 | 7,658 | 638.58/728.25 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| max200 (E=107,875) | 40000 | 1,044,753 | 7,658 | 959.58/1007.32 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| common (E=31,832) | 5000 | 147,246 | 7,561 | 158.75/164.42 | 1.0 | 1.0 | 1.0 | 0.92 | PASS |
| common (E=31,832) | 10000 | 217,250 | 7,561 | 186.37/278.43 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| common (E=31,832) | 20000 | 323,715 | 7,517 | 171.72/175.46 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| single (E=28,015) | 5000 | 103,689 | 7,434 | 81.56/81.73 | 1.0 | 1.0 | 1.0 | 0.9094 | PASS |
| single (E=28,015) | 10000 | 138,689 | 7,434 | 156.7/170.11 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |
| single (E=28,015) | 20000 | 208,689 | 7,434 | 137.97/142.1 | 1.0 | 1.0 | 1.0 | 1.0 | PASS |

- PG16 V4 narrow-table storage: total 17,588,224 B (heap 13,631,488 + GIN 3,915,776) for 112,027 eligible rows = 157.0 B/eligible row, 140.71 B/corpus job. As a copy it would add that to s(1); as a move (skill_ids + GIN leave the wide job heap) the net is V4 bytes/job minus the current job.skill_ids heap share + job GIN (§1 decomposition). Job GIN alone is 4,538,368 B.
- PG17 V4 narrow-table storage: total 17,588,224 B (heap 13,631,488 + GIN 3,915,776) for 112,027 eligible rows = 157.0 B/eligible row, 140.71 B/corpus job. As a copy it would add that to s(1); as a move (skill_ids + GIN leave the wide job heap) the net is V4 bytes/job minus the current job.skill_ids heap share + job GIN (§1 decomposition). Job GIN alone is 4,538,368 B.

Remediation reading: V2 restores GIN candidate generation and passes every frozen rows criterion, but buffers still exceed the W1 buffers criteria on the common classes (bitmap heap fetches scatter across the wide job heap — buffers ≈ heap pages touched). V3 (barrier removed) prices the same as V2 and is an F leakproof/security decision. V4 (narrow eligible-only candidate table) is the buffers remediation probe: its rows/buffers/storage price is in the table above. All variants measured on disposable clusters only; adoption (V2 serving SQL — C-owned, no schema change; V4 schema change; or a buffers-criteria amendment with latency evidence) is a Step-6/integration decision for parent/Uzair. Latency figures in this subsection are contention-labelled in the JSON runs; rows/buffers carry the verdicts.

### Correctness cross-checks (measured)

- PG16 common: pure-Python reference (regenerated unions, `idf1000_ln_v1` integer scoring) E=31,832, top-20 identical to SQL shape A: True.
- PG16 mixed10: pure-Python reference (regenerated unions, `idf1000_ln_v1` integer scoring) E=10,193, top-20 identical to SQL shape A: True.
- PG17 common: pure-Python reference (regenerated unions, `idf1000_ln_v1` integer scoring) E=31,832, top-20 identical to SQL shape A: True.
- PG17 mixed10: pure-Python reference (regenerated unions, `idf1000_ln_v1` integer scoring) E=10,193, top-20 identical to SQL shape A: True.

### Concurrency, admission, interference, timeout (measured, 125K W1)

**PG16:**
- Solo match (admission-held): p50 234.19ms p95 467.98ms (loadavg 1.116). 2× concurrent: both admitted=True, p50 323.21ms p95 353.35ms.
- Admission saturation: third execution rejected=True in 2.2ms (non-blocking try-lock); acquire after release=True; holder cancelled via pg_cancel_backend → outcome QueryCanceledError, slot reacquired=True (transaction-scoped locks auto-clean on cancel/rollback/connection loss).
- Ordinary-search interference (budgets: light p95 Δ≤+5ms, heavy ≤+40ms): light baseline p95 0.34ms → during 2 matches 0.65ms (Δ 0.31ms); heavy 0.56ms → 5.55ms (Δ 4.99ms); matches completed during window: [3, 3] (loadavg 1.106; contention-labelled).
- Matching during extraction writes: match p95 solo 278.79ms → during 310.33ms (ratio 1.11×); extraction wrote 200 occ rows in the window.
- Timeout/cancellation: 3/3 cycles cancelled at 50ms (57014), no partial result; SET LOCAL leak: ['0', '0', '0']; connection reusable (SELECT 1 + advisory reacquire + candidate count 107,701) every cycle. max200 B under 2s timeout: completed in 506.9ms (loadavg 1.237).
- Remediation probes (max200 B): parallel_workers=2 → rows 401,910, buffers 7,568, exec p50 546.72ms; work_mem=64MB → temp blocks 0, exec p50 545.49ms; GIN fastupdate off/on 2,000-update growth: 4,538,368→4,579,328→4,931,584 B.

**PG17:**
- Solo match (admission-held): p50 206.74ms p95 264.1ms (loadavg 1.173). 2× concurrent: both admitted=True, p50 400.65ms p95 473.28ms.
- Admission saturation: third execution rejected=True in 1.96ms (non-blocking try-lock); acquire after release=True; holder cancelled via pg_cancel_backend → outcome QueryCanceledError, slot reacquired=True (transaction-scoped locks auto-clean on cancel/rollback/connection loss).
- Ordinary-search interference (budgets: light p95 Δ≤+5ms, heavy ≤+40ms): light baseline p95 0.49ms → during 2 matches 3.15ms (Δ 2.66ms); heavy 0.79ms → 3.29ms (Δ 2.5ms); matches completed during window: [3, 3] (loadavg 1.287; contention-labelled).
- Matching during extraction writes: match p95 solo 271.91ms → during 284.72ms (ratio 1.05×); extraction wrote 200 occ rows in the window.
- Timeout/cancellation: 3/3 cycles cancelled at 50ms (57014), no partial result; SET LOCAL leak: ['0', '0', '0']; connection reusable (SELECT 1 + advisory reacquire + candidate count 107,701) every cycle. max200 B under 2s timeout: completed in 543.5ms (loadavg 1.264).
- Remediation probes (max200 B): parallel_workers=2 → rows 407,759, buffers 7,672, exec p50 447.63ms; work_mem=64MB → temp blocks 0, exec p50 586.72ms; GIN fastupdate off/on 2,000-update growth: 4,538,368→4,579,328→4,931,584 B.

## 3. App-side re-measure (local/disposable; hosted/Vercel cold start not measured)

Bundle: raw 24,435,756 B / gz9 1,618,975 B (1.544 MiB) — dictionary + ID registry + manifest + weights epochs 1–2 (byte-identical construction to S11/bgperf). Compact-format sizing estimates (no adoption): minified gz9 1,258,722 B; columnar lower bound 357,057 B.

| Format | Load→first lookup median | p95 | Spawn→first lookup median | p95 | RSS Δ dict (KB) | RSS steady (KB) |
|---|---|---|---|---|---|---|
| raw | 638.25ms | 691.8ms | 1,168.77ms | 1,249.41ms | 109,388 | 228,444 |
| gz | 776.65ms | 809.39ms | 1,268.82ms | 1,314.94ms | 108,368 | 228,432 |

Stage medians (raw): read_sha256_dict_registry_ms 26.93ms, json_parse_dictionary_ms 262.53ms, load_dictionary_verify_parse_index_ms 624.04ms, picker_index_rebuild_ms 33.26ms, load_weights_verify_ms 14.03ms. Trigram index build median 767.27ms, RSS Δ 97,904 KB (host loadavg [2.74462890625, 1.91845703125, 2.24853515625]→[1.48876953125, 1.70947265625, 2.10791015625]; contention-labelled). Picker (linear `search_labels` vs trigram prototype, measured comparison only — no adoption; median run):

| Class | Linear p50/p95/p99 ms | Trigram p50/p95/p99 ms |
|---|---|---|
| prefix | 13.925/19.663/20.788 | 4.36/9.448/11.757 |
| substring | 19.066/25.016/36.995 | 3.747/12.282/14.027 |
| typo | 17.863/20.938/24.67 | 20.994/33.357/40.192 |

Typo recall: trigram top-1 1.0, top-20 1.0; linear top-20 0.0 (prefix/substring cannot answer typos). VA codec app-side: encode 290,720 rows/s, decode 156,825 rows/s at density 8.494 (14.68 B/row).

## 4. Problem register (RM-C-G5-*) and stop-and-report

- **RM-C-G5-01 (perf, candidate generation + buffers):** through the `security_barrier` view the partial GIN index is unreachable (`&&` not leakproof): rare class (E=335) processes 126,698 rows / 7,556 buffers on PG16 vs W1 criteria ≤6,000/≤700 — FAIL on every class's buffers in the main run (flat full-scan signature; plan nodes §2). **Remediation measured:** V2 direct-table candidate generation: rare 2,727 rows / 336 buffers (PG16), 2,727/336 (PG17); all frozen rows criteria PASS on V2 both engines; result identity V1≡V2 (and V3/V4 vs V2 where captured pre-suite) asserted per class (top-5,000 hash: PG16 True, PG17 True). **Residual buffers failure:** V2 buffers still exceed W1 buffers criteria on common classes (PG16 common A 7,517 vs ≤4,000; bitmap heap fetches scatter over the wide job heap). **V4 narrow candidate table (measured price):** common A buffers 1664 (PASS ≤4,000), rare A buffers 1664 (FAIL vs ≤700 — V4 rare scans the narrow heap; V2 rare at 336 buffers PASSes, so (b) keeps V2 direct candidate generation for rare-class profiles or prices a narrow-table GIN bitmap path at integration) (PG16; §2 table both engines), storage 140.71 B/corpus job as a copy (move-net in §2). Priced options: (a) V2 only — rows PASS, buffers FAIL, latency p50s in §2; (b) V2+V4 move — schema change, buffers priced in §2, storage net vs 200 ceiling must re-verify at integration; (c) V2 + buffers-criteria amendment with V2 latency evidence (criteria decision, Uzair/parent); (d) V3 barrier removal — same price as V2, F-owned. **Stop-and-report: as-migrated view path FAILS W1 rows/buffers; V2 path passes rows, fails buffers on common classes; full PASS requires (b) or (c). C recommends (b) measured at Step 6 integration (narrow table also removes skill_ids heap width from job), fallback (c).**
- **RM-C-G5-02 (perf, shape-B recall):** at pre-rank bound 5,000 shape B fails the seq-overlap ≥0.75 floor on bounded classes (§2 recall tables) while R@20/R@100 pass. Bound sweep priced in §2 (5K/10K/20K/40K rows/buffers/latency/recall on V2). Options: (a) raise bound per class (cost = rows/buffers in sweep; exact rescore cost grows linearly in bound); (b) shape A exact for E<25,000 (frozen rule already) + B only where sweep passes; (c) weight-aware pre-rank (unmeasured, new design). C recommends (b) with per-class bound from the sweep; adoption is a frozen-rule amendment decision for Uzair/parent, not C unilateral.
- **RM-C-G5-03 (storage, density sensitivity):** at achieved density 12.013 skills/job s(1)=215.22 B/job (PG16) / 216.01 (PG17) — exceeds the 200 ceiling. Linear fit over the three measured densities (slope 8.43 B/job per skill/job): s(1)=200 at density ≈10.21, s(1)=189 (E charge) at ≈8.90 (labelled linear projection from measured points). W1 density 8.497 passes with margin; the ceiling binds only if realized admitted-corpus density exceeds ≈10.2. Priced options if realized density lands above: (a) accept displacement re-derivation at measured s (displacement at high12 in §1); (b) drop occ evidence for low-value occurrences (occ Δ is the second term, §1 decomposition — saving priced there, correctness cost: union recompute loses those occs); (c) narrower job union encoding (unmeasured design change). D-2 already makes Gate-5 admitted-corpus density the final authority; no action unless realized density >≈10.2.
- **RM-C-G5-04 (storage, eligibility coverage):** packed s(1) at full canonical eligibility, W1 density, worst engine/scale = 193.92 B/job vs ceiling 200 (PASS) and vs E's 189 charge (+4.92 B/job). Full matrix §1. If FAIL: priced options are RM-C-G5-03 (b)/(c) plus GIN partial-index predicate narrowing (GIN term in §1 decomposition); E charge re-calibration at freeze remains the D-2 path.
- **RM-C-G5-05 (latency evidence):** uncontended latency verdicts exist only where loadavg<1.5 repetitions were captured; FAILs on the as-migrated view path: PG16 commonA, PG16 commonB, PG16 mixed10A, PG17 max100A, PG17 max200A. All other class latencies are contention-labelled indicative (host shared with sibling workstreams; loadavg recorded per repetition). V2-path exec percentiles in §2 are the remediation price. A clean uncontended latency verdict for every class requires a quiet-host rerun (Step 6 integrated re-measurement already retained for this); rows/buffers verdicts are contention-invariant and stand.
- **RM-C-G5-06 (timeout bound):** max200 shape B under the 2 s statement timeout: PG16 completed in 506.9ms (loadavg 1.237), PG17 completed in 543.5ms (loadavg 1.264) — view path, contention-labelled. Cancellation itself is clean (57014, no partial result, no SET LOCAL leak, connection reusable, admission slot released — §2). Timeout compliance at max200 depends on RM-C-G5-01/02 adoption; fail-closed timeout behaviour is verified regardless.
- **RM-C-G5-07 (evidence limits):** hosted/Supabase, Vercel cold start, Supavisor-under-cancellation, and real admitted-corpus density not measured (disposable local clusters only, per scope). 500K perf is rows/buffers-verdicted; 500K latency is contention-labelled. Dictionary v11 pending=0 is simulated review-complete (Gate 3a proved the guard with true counts).

**Stop-and-report status:** storage ceilings PASS at both realized densities (5.911 + W1) on both engines/scales (§1); density-sensitivity breach priced in RM-C-G5-03 (binds only above the fitted density threshold). Perf: as-migrated view path FAILS W1 rows/buffers (RM-C-G5-01); V2 direct path passes all rows criteria but fails buffers on common classes; V4 narrow candidate table measured as the buffers remediation (storage price in §2). Shape-B bound amendment priced (RM-C-G5-02). No ceiling failure is unresolved-without-price; adoption decisions (V2 serving SQL, V4 schema change vs buffers-criteria amendment, B bound, F barrier question) are escalated to parent/Uzair with measured prices. Workstream D measurement scope is complete; integration adoption is Step 6, outside this workstream.

## 5. Honesty labels

- Measured: all sizes, rows/buffers, WAL bytes, recall, correctness cross-checks above (disposable PG16+PG17, migrated schema).
- Contention-labelled: every wall-clock figure; latency verdicts only where uncontended repetitions exist (stated per class).
- Estimated: displacement (E anatomy inputs + measured s(p)/fixed, D-2 method); direct capacity cross-check is synthetic-basis.
- Not measured: hosted/Supabase behaviour, Vercel cold start, real-corpus realized density (Gate 5 admitted-corpus measurement remains final authority per D-2), production title distribution for the picker, pooler (Supavisor) behaviour under cancellation (local NullPool-pattern simulation only).
- Dictionary v11 = v1 skill set registered as version 11 (pending=0 simulated review-complete counts; activation guard with true pending counts proven at Gate 3a). Approval rows: 100 (decision-table scale assumption).
