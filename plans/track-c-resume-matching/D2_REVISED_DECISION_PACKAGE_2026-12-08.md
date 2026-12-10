# D-2 Revised Decision Package — Track C Resume Matching (JI-PROMPT-2026-12-08-05)

**Status:** **Option A ACCEPTED by Uzair 2026-12-08 02:15 IST** (ceilings are independent maxima, not targets; corpus-shrink = planning method; Gate 5 measured capacity difference final; M18 stop-and-report + E handoff + B stability re-check retained). D-2 blocker removed from Gate 3; other prerequisites binding (B contracts DEP-C-30/32/33, M24 PG16+17, migration reservation at Gate 3 entry after E 0025). V1 thresholds + matching criteria were accepted separately (freeze §9/§5).
**Supersedes:** the 240c40a D-2 proposal (7,700 / 9,300 / 7,800 / 12,300), which is superseded-proposed — not accepted, not frozen.
**Evidence labels:** every number below is labelled measured / estimated / not measured. Track E anatomy inputs are measured (disposable PG16.15 @0024); all displacement figures are estimated from those inputs; hosted displacement is not measured.

## 1. Decision requested

Accept displacement ceilings per regime (Option A recommended, §7), with retained ceilings 400 MiB binding, 340 MiB usable basis, realized skill storage ≤200 B/job marginal + ≤8 MiB fixed. All ceilings pass independently. Final displacement at Gate 5 = measured sustainable-capacity difference with vs without matching (M18 protocol, freeze §7); breach of any accepted ceiling ⇒ stop-and-report.

## 2. Inputs (Track E Phase 0 anatomy, measured)

Source: `track-e-consolidation-2026-12-08/10-phase0-anatomy.md`, SHA-256 `6fb94a93a55164831b577577cd2e174e58b66f217d424a2fb6ffef088d4afb9a` (disposable PG16.15 @0024; PG17 migration cycle pass; hosted quota/λ-L not measured).

| Input | Value | Label |
|---|---|---|
| 125K as-generated size | 456,293,399 B = 435.15 MiB (avg 3,650.3 B/job) | measured |
| 10K as-generated size | 65,297,431 B | measured |
| Marginal slope, as-generated | 3,400.0 B/job; fixed ≈31,297,431 B (≈31.30 MB, two-point intercept) | measured inputs |
| REINDEX-maintained @125K | 350,559,255 B = 334.32 MiB; slope 2,725.7 B/job; fixed 9.84 MB | measured |
| Capacity (no matching) | ≈114,200 @400 / ≈95,700 @340 as-generated; ≈150,300 / ≈127,200 REINDEX | measured inputs |
| Slope cross-check | 3,259.7 B/job (0020 cross-revision slope, slope-implied fixed 47.0 MiB) | measured slope, estimated interpretation |
| Skill storage, production shape | 174–182 B/job + 3–6 MiB fixed | estimated (until M18 realized measurement) |
| Schema-only overhead | 24–40 B/job (occurrence `dict_version`/state columns + job derived empty-array/provenance columns; component of the 174–182 estimate, not additive at full coverage) | estimated |
| Index inventory @125K | total indexes 232.9 MB; largest single index ≈29 MB | measured |
| Bloat ratio as-generated/REINDEX @125K | 1.30 | measured inputs |
| GIN churn precedent | 2,608 → 8,080 kB per dictionary bump (×3.10) at small scale | measured precedent; scale-up estimated |

## 3. Model (one consistent method, all regimes)

Displacement = sustainable capacity without matching − sustainable capacity with matching, identical measurement bases:

- Marginal regimes: `N0 = (B − F_job) / m`; `N = (B − F_job − F_skill) / (m + s)`; `displacement = N0 − N`.
- D1 regime (average/gross-400, D1's own basis — the average embeds fixed overhead, no fixed-job subtraction): `N0 = B / avg`; `N = (B − F_skill) / (avg + s)`; `displacement = N0 − N`.
- `B` = 419,430,400 B (400 MiB) or 356,515,840 B (340 MiB usable); `m` = marginal B/job; `F_job` = fixed job-schema overhead; `s` = incremental matching B/job; `F_skill` = fixed matching overhead (3–6 MiB).
- Coverage scenarios: `s(p) = schema + p × increment`, paired endpoints — low (schema 24, increment 150) / high (schema 40, increment 142) — so `s(0) = 24–40` and `s(1) = 174–182` exactly. `p` = permitted-source share of the retained corpus. Zero permitted classes ⇒ retained-evidence volume 0, but schema/index/fixed overhead still displaces jobs (zero permitted ≠ zero overhead).
- Accounting separation: existing fixed database overhead (`F_job`, inside D1's average), marginal per retained job (`m`), incremental matching per retained job (`s`), fixed dictionary/schema/index/operational overhead (`F_skill`), churn + maintenance workspace (§6, transient — accounted via the 340 usable basis + M18 measurement, not steady-state displacement).

**Why not the reserve/marginal estimator:** Track E's Phase 0 displacement (reserve at 125K ÷ marginal slope: D1 7,322–8,542; REINDEX 9,134–10,655) charges skill bytes at the full 125K corpus. Displaced jobs also shed their skill bytes, so reserve/marginal systematically overstates capacity displacement (by ≈1,270–1,440 jobs on D1). The corpus-shrink model is the Gate 5 measurement definition (capacity difference), so ceilings are derived from it; reserve/marginal figures are disclosed for comparison (§8).

## 4. Estimated displacement by regime × coverage (estimated)

| Regime | N0 (no matching) | p=0 (0% permitted) | p=0.25 | p=0.5 | p=1 (full) |
|---|---|---|---|---|---|
| D1 average/gross-400 | 114,901.5 | 1,607–2,950 | 2,751–4,017 | 3,873–5,063 | **6,050–7,098** |
| Marginal @400 (m=3,400) | 114,156.8 | 1,719–3,156 | 2,937–4,290 | 4,129–5,401 | **6,438–7,557** |
| Marginal @340-usable (m=3,400) | 95,652.5 | 1,589–2,941 | 2,608–3,888 | 3,605–4,816 | **5,537–6,616** |
| REINDEX-maintained @340 (m=2,725.7) | 127,187.8 | 2,254–4,114 | 3,935–5,674 | 5,571–7,195 | **8,717–10,125** |

Slope sensitivity at full coverage (estimated): D2 paired model (slope 3,259.7, intercept 47.0 MiB): @400 6,670–7,833; @340 5,692–6,812. Conservative pairing (E intercept + D2 slope; intercept-inconsistent, upper-bound sensitivity only): @400 6,950–8,125; @340 5,972–7,104.

## 5. Realized-storage ceiling check

Reserve upper end 182 B/job vs ceiling 200 B/job: headroom 18 B/job (≈9.9%). Fixed upper end 6 MiB vs ceiling 8 MiB: headroom 2 MiB. The retained realized ceilings bound the reserve upper end; no adjustment required by evidence. Note the interaction: at the realized extreme (s=200, F_skill=8 MiB), corpus-shrink displacement would be D1 8,147 / @400 8,672 / @340 7,644 / REINDEX 11,549 (estimated) — above the Option A ceilings, so under Option A displacement binds before the realized extreme and stops execution for decision. Option B (§7) covers that extreme.

## 6. Churn and maintenance workspace (estimated; M18 measures)

- REINDEX CONCURRENTLY transient workspace: per-index sequential peak ≈ largest index (≈29 MB at 125K) plus growth during rebuild; full-index-set concurrent rebuild ≈232.9 MB. The 340 MiB usable basis reserves 60 MiB headroom — sufficient for per-index sequential REINDEX at 125K scale, not for a full-set concurrent rebuild, which must be scheduled against measured headroom. Transient workspace is not steady-state displacement; it constrains maintenance scheduling, accounted in M18.
- GIN churn: precedent ×3.10 growth per dictionary bump at small scale (measured precedent); production-scale growth estimated, measured at M18 under the churned-maintenance regime.
- Bloat: as-generated/REINDEX ratio 1.30 at 125K (measured inputs) — the as-generated regimes already price generation bloat into the 3,400.0 slope; production update-load churn multiplier is not measured.

## 7. Proposed ceilings

Tolerance: upper estimated displacement +10%, rounded up to the nearest 100 (same tolerance policy as the superseded proposal; +10% covers the paired-slope sensitivity uppers and most of the conservative pairing — see headroom column).

**Option A (recommended) — estimate-based ceilings; displacement binds before the realized extreme:**

| Regime | Upper estimate | +10% | **Proposed ceiling** | Headroom over conservative sensitivity upper |
|---|---|---|---|---|
| D1 average/gross-400 | 7,098 | 7,808 | **7,900 jobs** | +802 (over primary upper) |
| Marginal @400 | 7,557 | 8,312 | **8,400 jobs** | +275 (over 8,125) |
| Marginal @340-usable | 6,616 | 7,278 | **7,300 jobs** | +196 (over 7,104) |
| REINDEX-maintained @340 | 10,125 | 11,137 | **11,200 jobs** | +1,075 (over primary upper) |
| Realized skill storage | 182 B/job + 6 MiB | — | **≤200 B/job + ≤8 MiB** | 18 B/job + 2 MiB |

**Option B — extreme-covering ceilings** (sized to the realized-ceiling extreme +10%): D1 **9,000** / @400 **9,600** / @340 **8,500** / REINDEX **12,800**. Consequence: the displacement ceiling never binds before the realized-storage ceiling — one less independent control, wider jobs-displaced tolerance (≈+1,100–1,600 jobs per regime vs Option A).

Ceilings bind at full coverage; partial-coverage displacement (§4) is lower by construction, so no separate partial-coverage ceilings are proposed — M18 re-measurement follows each re-acknowledgement wave against the same ceilings.

## 8. Differences vs the superseded 240c40a proposal (with reasons)

| Regime | 240c40a proposal | Revised (Option A) | Delta | Reason |
|---|---|---|---|---|
| D1 | 7,700 | 7,900 | +200 | 0024 avg 3,650.3 (vs 0020 3,653.8) + fixed-skill accounting; corpus-shrink upper 7,098 |
| Marginal @400 | 9,300 | 8,400 | −900 | E measured slope 3,400 (vs 0020 cross-revision basis ×1.44 scaling); corpus-shrink sheds displaced jobs' skill bytes |
| Marginal @340 | 7,800 | 7,300 | −500 | Same basis change |
| REINDEX @340 | 12,300 | 11,200 | −1,100 | E measured REINDEX slope 2,725.7 + corpus-shrink |
| Realized | ≤200 + ≤8 MiB | unchanged | 0 | Reserve upper end unchanged |

The 240c40a derivation scaled 0020 published displacements by ×1.44 +10%; the revision replaces scaling with a direct capacity model on 0024 measured anatomy, adds coverage scenarios and churn/workspace accounting, and discloses the reserve/marginal estimator bias. Straddle risk: no Option A ceiling sits mid-range under the corpus-shrink model; the reserve/marginal estimator (not the Gate 5 measurement definition) straddles the D1 ceiling (7,322–8,542 vs 7,900) and the @400 ceiling upper end (8,542 vs 8,400) — disclosed explicitly so Gate 5 holds no surprise; the measured capacity difference decides.

## 9. Assumptions carried (unchanged) and dependencies

- M23 coverage: 0 permitted classes today (figma/boulevard `restricted_no_retain`); growth only via per-platform F re-acknowledgement (DEP-C-34; Greenhouse via F Phase 2 WS-E P2/P4, P4 execution needs separate approval; timeline not C-controlled).
- f ≤0.10 (moderate) / ≤0.20 (stressed); stability λ < S_skill(1−f) re-run with Track B Gate 4 measured inputs before Gate 3 dependencies finalize (DEP-C-33). Freshness/budget finalize on B measured contracts (DEP-C-30/32).
- M18 eight-field handoff + stop-and-report retained; E trigger finalization waits M18 + B Gate 2B; E Phase 1 P2 does not block on U-2.
- Material assumption changes disclosed; renewed approval where beyond accepted scope.

## 10. What acceptance authorizes (and what it does not)

Acceptance unblocks Gate 3 entry: C migration reservation onto the actual head (0025 = Track E first), persistent schema implementation, and — after M24 PG16+17 provenance/concurrency proofs — ingestion integration. Acceptance does not authorize hosted migrations/mutations, extraction/publication activation, deployment, frontend, resume parsing, or pushes (Gate 6a separate). V1/V6 remain mandatory public-launch gates.
