# VA measurement report (workstream 2, harness)

Disposable clusters 55491 (PG16.16) / 55492 (PG17.12), loopback only.
Hosted not measured. Timings contention-labelled (host loadavg ~1.7–6.6
during runs; sibling workstreams shared the host). Storage figures are
packed VACUUM FULL basis unless stated.

Schema under test: `s11/design/s11_schema.sql` +
`sibling delta va/schema/va_schema_delta.sql`
(sha256 c0f6891e8520b454faaa93b261661cb72e5d6623af37c19d669ce9b9345d818a),
applied by `run_va.sh`. Python codec: sibling twin
`src/jobindex/skills/occurrence_codec.py`. A/B: `va_old` = s11 schema
only (pre-VA int[] occurrence evidence), `va_base` = base_schema.sql.
Corpora: S11 generator (seed 20261209), 50,000 jobs; mu 6/2.5 →
5.911 skills/job (54,972 occs), mu 8.5/3.0 → 8.494 (55,102 occs).
Cross-check: OLD s(1) reproduces the S11 harness exactly
(196.28/196.12 B/job @5.911; 232.98 @W1 PG16, 233.14 PG17 = one page),
and VA W1 s(1) = 188.25 B/job PG16 matches the S11 priced VA variant.

## Fixed (skill_* relations)

| | PG16 | PG17 |
|---|---|---|
| 1 dict, 2-epoch HEADLINE | 0.625 MiB | 0.625 MiB |
| 2-dict coexistence (+117 sim. IDs) | 0.6328 MiB | 0.6328 MiB |
| VA − OLD delta | 0 B | 0 B |

Ceiling 8 MiB: PASS. VA adds functions/view only; fixed cost unchanged.
v1 activation guard blocked as designed on both schemas.

## Marginal s(p), B/job (packed, vs base)

| density | enc | p0 | p0.5 | p1 | s1 ≤200 |
|---|---|---|---|---|---|
| 5.911 | VA | 62.75 | 113.70 | 159.42 / 159.25 | PASS |
| 5.911 | OLD | 62.75 | 132.06 | 196.28 / 196.12 | PASS (thin) |
| 8.494 W1 | VA | 62.75 | 127.47 | 188.25 / 188.42 | PASS |
| 8.494 W1 | OLD | 62.75 | 149.75 | 232.98 / 233.14 | FAIL |

VA saving at p1: −36.9 B/job @5.911, −44.7 B/job @W1 (both engines).
Decomposition @W1 p1: job delta identical VA/OLD (129.27/129.43);
occ delta 58.98 (VA) vs 103.71 (OLD). GIN byte-identical
(950,272 @5.911 PG16; 1,253,376 @W1); stale index 8,192 B both.
Avg occ evidence column: 9.66 B (enc) vs 42.39 B (int[]) @5.911;
12.94 vs 51.93 @W1.

## Displacement (M18, S11 displacement())

All 4 regimes × p∈{0,0.5,1} × both densities × fixed
normal/coexistence: all_pass for VA and OLD on both engines.
Headline (1-dict ret2, W1, p1): VA D1 5,806 / marginal400 6,148 /
marginal340 5,177 / reindex340 8,430 vs OLD 7,062 / 7,472 / 6,286 /
10,223 (ceilings 7,900 / 8,400 / 7,300 / 11,200). Full matrix in
va_results_pg16.json / va_results_pg17.json.

## Update amplification (churn wave: 6,000 occ rewrites + 5,4xx–5,5xx job-union rewrites)

| density | WAL VA | WAL OLD | ΔWAL | occ growth VA/OLD | job growth VA/OLD |
|---|---|---|---|---|---|
| 5.911 PG16 | 10,155,424 | 7,953,400 | +2,202,024 | 1,179,648 / 1,400,832 | 2,990,080 / 2,990,080 |
| 5.911 PG17 | 10,156,616 | 7,841,088 | +2,315,528 | 1,179,648 / 1,400,832 | 2,998,272 / 2,998,272 |
| W1 PG16 | 7,816,448 | 8,056,448 | −240,000 | 1,204,224 / 1,449,984 | 3,227,648 / 3,227,648 |
| W1 PG17 | 7,807,232 | 8,046,768 | −239,536 | 1,204,224 / 1,449,984 | 3,227,648 / 3,227,648 |

Job-side growth identical (job path untouched). Occ heap growth
consistently lower under VA (−221 KB @5.911, −246 KB @W1). WAL delta
is density-dependent (+2.2 MB @5.911 both engines, −0.24 MB @W1);
mechanism not isolated (full-page-write / page-layout effects after
VACUUM FULL are candidates) — reported as measured, not explained.
GIN after wave 1,392,640 → 1,015,808 after REINDEX CONCURRENTLY
(@5.911 PG16; workspace ≈ new index size). Wave wall time similar
(VA 1.83–3.05 s vs OLD 1.54–2.44 s, contention-labelled).

## Runtime

Matching (Shape A overlap scoring over match_eligible_job, 30
interleaved runs, top-50): result sets identical VA vs OLD in every
run (both densities, both engines). Medians: PG16 98.9 vs 97.7 ms
@5.911, 114.2 vs 111.3 ms @W1; PG17 96.6 vs 99.4 ms, 128.6 vs
130.9 ms — parity within contention noise, as expected (job path
untouched; GIN sizes byte-identical). Note: EXPLAIN for this broad
12-skill query did not reference job_skill_ids_gin on either schema
(planner chose another plan at this scale/selectivity); parity +
identical results are the no-regression evidence, not plan shape.

Occurrence decode (the real VA runtime cost, recompute path only):
SQL `skill_ids_enc_decode` over all occ rows: 52,547 rows/s @5.911 /
38,290 @W1 (PG16) vs int[] array scan 2.68M / 3.26M rows/s — the
PL/pgSQL decoder is ~50–85× slower per row than reading int[].
Python sibling codec: 174,953 rows/s @5.911, 140,264 @W1 (PG16).
Union recompute from decoded occ arrays (sibling view
job_occurrence_decoded_skill_ids): VA 1,913 ms vs OLD 840 ms @5.911;
2,650 vs 744 ms @W1 (PG16) — ~2.3–3.6× slower, 0 mismatches vs
stored unions on 50,000 jobs, before and after churn, both engines.

## Correctness

- Lossless round-trip: decode(enc) = original for all 54,972 /
  55,102 occ rows (Python codec and SQL decode), and
  encode(decode(enc)) = enc (SQL + Python identity), both engines.
- Registry trigger rejects (9/9 reject-probes, both densities/engines):
  unregistered skill_id 999999, truncated varint, overlong varint,
  zero delta, trailing truncation; job-side invalid ID rejected
  identically under VA and OLD. Valid rewrite accepted.
- Purge shape: permission_blocked without purge rejected (CHECK);
  purge flow (purge_required → enc/hash NULL) accepted.
- Epoch servability unchanged: skill_epoch_cursor_state VA = OLD
  for current / superseded_safe / unknown / dropped→retired
  (real publish flip; A2 retention drops epoch 1).

## Files

- load_and_measure_va.py, run_va.sh (prefers sibling delta; falls
  back to labelled va_schema_delta_DEBUG_LOCAL.sql only if absent —
  not used for these results)
- va_results_pg16.json, va_results_pg17.json (full matrices)
