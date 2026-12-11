# Track C → Track E handoff (Gate 5, M18 eight-field) — FINAL, patch-ready

Source: `GATE5_PERF_STORAGE_REPORT.md` + `gate5_results_pg16.json` / `gate5_results_pg17.json` (2026-12-10, disposable PG16+PG17, migrated schema 0033+0034 on the assembled integrated chain; hosted not measured). Supersedes Gate 3a `STORAGE_REMEASURE.md` figures for 125K/500K planning and the S11/VA spec-schema handoffs. All D-2 ceilings retained and independently verdicted: fixed ≤8 MiB, marginal ≤200 B/job, displacement 7,900/8,400/7,300/11,200; 400 MiB total / 340 MiB usable.

## 1. Fixed bytes (normal + coexistence)
One dictionary, 2-epoch retention: **0.711 MiB** (PG16; PG17 0.711) — PASS vs 8 MiB (11.3× margin). Two-dictionary coexistence: **0.719 MiB** (+8192 B; dict 12 building + 117 registry rows). Components: `skill_id_registry` 425,984 B (6,309 rows), `skill_approval_record` 106,496 B (100 records), `skill_weights_epoch` 98,304 B, `skill_dictionary_version` 81,920 B, plus shared-table deltas (empty GIN/stale indexes, publication seq index). E planning: budget 0.72 MiB normal / 0.73 MiB coexistence at v1 scale; registry grows ≈80 B/ID (linear, measured at S11; full 11,952-ID allocation projects ≈1.1 MiB fixed, labelled projection).

## 2. Marginal s(p) at realized density (measured, packed basis)
- Density 5.916 skills/job: s(0)=53.81, s(0.5)=116.33, **s(1)=163.84 (125K PG16) / 161.48 (PG17) / 148.28 (500K PG16)** — PASS vs 200 (worst 163.84).
- W1 density 8.497 skills/job: s(0)=54.79, s(0.5)=127.4, **s(1)=187.37 (125K PG16) / 182.26 (PG17) / 173.52 (500K PG16) / 172.18 (500K PG17)** — PASS vs 200 (worst 187.37).
- Sensitivity density 12.013: s(1)=215.22 (PG16) — see §8.
- **vs E's retained 189 B/job planning charge (Decision 5): measured s(1) at W1 density is 187.37 B/job worst-engine/scale — 1.63 B/job (0.9%) BELOW the 189 charge.** At 5.911 density measured s(1) is 163.84 B/job (25.16 B/job below charge). Packed full-eligibility W1 s(1) worst = 193.92 B/job (+4.92 vs charge; report §1). C recommends E retain 189 until freeze-time calibration on the admitted corpus (D-2: realized density is final authority); the measured headroom is stated here for E-R10/E-R06 calibration, not spent by C.
- s(p) is near-linear in p (p=0.5 measured directly, both densities, both scales). Eligible-fraction sensitivity: high-eligibility (canonical∧non-empty) s(1) as-generated in report §1; GIN is the eligibility-sensitive term.

## 3. Displacement (all four regimes × p∈{0,0.5,1}, M18 corpus-shrink)
Ceilings D1 7,900 / marg@400 8,400 / marg@340 7,300 / REINDEX@340 11,200. PG16 one-dict figures (PG17 within a few jobs; full matrix in report §1):
- c125_5911 p0 (s=53.81): 1870/1987/1699/2727 — PASS all
- c125_5911 p05 (s=116.33): 3747/3974/3362/5461 — PASS all
- c125_5911 p1 (s=163.84): 5131/5437/4586/7460 — PASS all
- c125_w1 p0 (s=54.79): 1900/2019/1726/2771 — PASS all
- c125_w1 p05 (s=127.4): 4072/4318/3650/5933 — PASS all
- c125_w1 p1 (s=187.37): 5804/6147/5180/8425 — PASS all
- c500_w1 p0 (s=48.76): 1716/1824/1562/2501 — PASS all
- c500_w1 p05 (s=115.72): 3729/3955/3346/5435 — PASS all
- c500_w1 p1 (s=173.52): 5409/5730/4831/7859 — PASS all
Gate 5 sustainable-capacity re-measurement on the admitted corpus remains final authority (D-2); the synthetic-basis direct capacity cross-check is in report §1.

## 4. Correctness / coverage / latency summary
- Correctness (measured): SQL shape A top-20 identical to pure-Python `idf1000_ln_v1` reference (common + mixed10, both engines); determinism (identical SHA-256 across repeat common-A runs); VA round-trip encode∘decode identity on sampled occurrence evidence (0 mismatches); recompute-restore returns stale→current with 0 residual stale after churn/flip restores.
- Recall (shape B vs uncapped reference, thresholds R@20≥0.95 / R@100≥0.90 / R@500≥0.85 / overlap≥0.75): per-class table in report §2. Shape A remains the exact default; shape B conditional per the frozen shape rule (E≤5,000 → A; 5,000<E<25,000 → A subject to time-headroom; E≥25,000 → B subject to thresholds).
- Latency: rows/buffers verdicts vs W1 criteria in report §2 (contention-invariant). Wall-clock percentiles are contention-labelled; uncontended verdicts stated only where loadavg<1.5 repetitions exist. 2 s statement timeout + median≤500ms/p95≤1,000ms targets retained; max200 status in §8.
- Coverage basis: p = populated-evidence fraction; storage eligibility 52–54% (S11-comparable), perf eligibility canonical∧non-empty. M23 posture unchanged (0 classes permitted; p grows only via F re-acknowledgement).

## 5. Artefact load / integrity / runtime costs (app-side, local)
Bundle 24,435,756 B raw / 1,618,975 B gz9 (1.544 MiB). Cold load+verify→first lookup median 638.25ms raw / 776.65ms gz (contention-labelled; loader verifies SHA pins + counts/gates fail-closed before serving). RSS + picker latencies (linear; trigram measured comparison only) in report §3. E should budget cold-start per instance per version flip and treat picker indexing as an open optimization decision (bisect over the already-sorted picker index; trigram adds build time + RSS, measured in report §3). Vercel serverless cold start not measured.

## 6. Limiter / staging / retention storage + E-R10 workload figures
- **Epoch publish:** WAL mean 1974.8 B/publish by LSN difference (PG16, 20 cycles, min 1888 max 2800; PG17 2387.6 B, min 1888 max 11024; pg_stat_wal delta reads 0 per cycle — counters flush lazily, use LSN). Publish is one small transaction; rate is not storage-bound. Workload script: `e_workloads/epoch_publish_workload.py` (--cycles N [--flip]).
- **GIN churn c125_w1 PG16:** 5% refresh wave (6,877 occs, 6,877 jobs) WAL refresh 38,875,938 B + restore 26,659,962 B; GIN 4,939,776→4,939,776→6,029,312 B; REINDEX CONCURRENTLY workspace ≈ 4,571,136 B (sampled peak delta 4,571,136 B), WAL 3,504,105 B. Workload script: `e_workloads/gin_churn_workload.py` (--waves N [--restore]).
- **GIN churn c500_w1 PG16:** 5% refresh wave (27,511 occs, 27,511 jobs) WAL refresh 120,823,359 B + restore 107,430,322 B; GIN 16,392,192→16,392,192→21,405,696 B; REINDEX CONCURRENTLY workspace ≈ 16,703,488 B (sampled peak delta 16,703,488 B), WAL 9,841,888 B. Workload script: `e_workloads/gin_churn_workload.py` (--waves N [--restore]).
- **E-R10 combined-peak expectation:** epoch publish (~2 KB WAL) is negligible next to a churn wave; the combined peak is dominated by churn refresh+restore WAL + REINDEX workspace (≈ GIN size) held inside the 400 MiB envelope alongside the corpus. Dictionary flip stale-mark WAL at 125K: 560,055,362 B (PG16); at 500K: 1,999,424,035 B — scale flip cost ≈ stale-marked jobs × job-row rewrite; recompute-restore WAL in report §1. E-R10 should run both scripts concurrently with B staging load for the combined peak; C's figures are the C-side terms.
- **Staging:** a `building` dictionary costs 1 version row + new registry IDs (≈80 B/ID) in PG; artefact bytes live in the deployment bundle, not PG. **Retention:** PG epoch rows persist (audit; ≈0 B/row at page granularity over 20 publishes — table 98,304→98,304 B); artefact retention exactly {current, predecessor} per dictionary chain (retention trigger drops in the publish transaction; verified servable=2 after 20 cycles).
- **Admission limiter:** two transaction-scoped advisory locks (namespace 20261208, slots 0/1) — zero storage, no rows to prune; saturation rejects non-blockingly (measured rejection latency in report §2); slots auto-release on commit/rollback/cancel/connection loss (verified). Coordination with B reservations remains DEP-C-30 (disjoint mechanisms).

## 7. Concurrency + dormant-generation bounds
- At most 2 concurrent match executions across all instances (advisory-lock admission, §6). Measured: 2× concurrent both admitted; 3rd rejected immediately; search p95 deltas and match-during-extraction ratios in report §2 (contention-labelled). Pointer flips are single-transaction (partial unique indexes: exactly one active dictionary / one current epoch at every instant); in-flight work pins (dict_version, weights_epoch) at start; cursor pages under a dropped epoch fail closed to a page-1 restart (M22), never a silent re-score.
- Dormant generations in PG: each superseded dictionary retains 1 version row + its registry IDs (append-only, ≈80 B/ID cumulative) + epoch rows (≈200 B/epoch, permanent audit rows). Bundle-side dormant cost bounded by retention (current+1 dictionary, 2 epochs/chain); older artefacts are dropped, not accumulated. Two-epoch retention cost measured in §6.

## 8. Stop-and-report status
Storage: PASS at realized densities 5.911 + W1 (both engines, 125K+500K, S11 basis and packed full-eligibility basis in report §1; worst packed W1 s(1)=193.92 B/job vs 200). Sensitivity density 12.013: s(1)=215.22 B/job exceeds 200 — fitted ceiling density ≈10.21 skills/job (RM-C-G5-03, priced options in report §4; binds only if admitted-corpus realized density exceeds it — D-2 freeze calibration is final authority). Perf: as-migrated `security_barrier` view path FAILS W1 rows/buffers on all classes (GIN unreachable, RM-C-G5-01); measured remediation V2 direct-table candidate generation (identity-preserving, rare 2,727 rows/336 buffers PG16 vs view 126,698/7,556) passes all rows criteria but buffers still fail on common classes (wide-heap bitmap fetches); V4 narrow candidate table measured as buffers remediation (common A buffers 1664 PG16; rare stays on V2 — V4 rare buffers 1664 exceed the ≤700 criterion, V2 rare 336 passes), storage 140.71 B/job as copy — move-net in report §2). V3 barrier removal priced, F-owned. Shape-B bound amendment priced (RM-C-G5-02). E impact: none of the perf items change the eight-field storage figures above; E-R10 should use V2-path query costs for combined-peak CPU terms. No unresolved unpriced ceiling failure. Dictionary activation remains blocked (DO NOT ACTIVATE); hosted untouched.
