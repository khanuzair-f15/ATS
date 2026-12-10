# Marginal-reduction decision package (W1 density) — decision only, nothing adopted

**Trigger (measured):** s(1) at W1 density (8.494 achieved
skills/job) = **232.98 B/job** on PG16+PG17 vs the 200 B/job
ceiling (+32.98). At the S1 corpus density s(1) passes thinly
(196.12/196.28). The 200 B/job crossing sits at ≈6.18
skills/job (linear fit between the two measured densities,
labelled). All options below were measured on the disposable
W1 p=1 state unless labelled estimate. Baseline for variant
deltas: re-packed post-churn s(1) = 232.98 B/job (identical to
the pre-churn packed figure; churn's appended skill is included).

## Measured decomposition at W1 p=1 (where the 232.98 sits)

| Component | B/job |
|---|---|
| s(0) schema overhead (job 46.69 + occ 16.06; stale idx 28.7 at p=0 → 0.16 at p=1) | 62.75 at p=0 |
| Job populated delta (array avg 55.4 B + fingerprint 17 B + GIN 25.07 + columns) | 129.27 |
| Occurrence populated delta (array avg 51.9 B ×1.1 + hash 17 B ×1.1 + columns) | 103.71 |

## Options (priced)

### VA — occurrence delta-varint encoding (MEASURED −44.7 → 188.25 B/job, PASS)
Replace `job_occurrence.skill_ids int[]` with a delta-varint
`bytea` (sorted IDs, LEB128 deltas; avg encoded ≈19 B vs 51.9 B
array). Job `int[]` + GIN retained (matching path untouched).
Measured on both engines: −44.56/−44.73 B/job → **188.3 B/job**
at W1 density, 11.7 B/job headroom. Costs: extraction/recompute
must decode (trivial); A's array-validation trigger needs a
bytea-aware replacement (decode + registry-window check);
occurrence arrays lose SQL-side array operators (no current
consumer queries occurrence arrays in SQL — matching reads
`job.skill_ids` via the view). Displacement with VA at W1 p=1:
5,806/6,148/5,177/8,430 — PASS with wider margin.
Density headroom with VA (linear fit, labelled): crossing moves
to ≈9.3 skills/job.

### VD — hash truncation 16 B → 8 B (MEASURED −25.7 incremental → 162.53)
Truncate `skill_description_hash` (occ) and
`skill_input_fingerprint` (job) to 64-bit. Measured incremental
−25.72/−25.89 B/job on top of VA. Costs: collision bound moves
from ~2^64 to ~2^32 rows (birthday); change-detection and
provenance-fingerprint semantics are owner decisions (C5 chose
128-bit deliberately). Stacks with VA; not needed if VA alone
is adopted at W1 density, but buys density headroom to ≈11
skills/job (labelled fit).

### VB — drop occurrence arrays after materialization (MEASURED −13.9 incremental → 148.60)
Do not retain occurrence skill arrays (encoded or not) once the
job union is materialized. Measured incremental −13.93 B/job
beyond VA+VD (the encoded residue). Costs: loses per-occurrence
recompute/audit evidence and M23 purge granularity (purge would
act at job level); re-extraction after a dictionary flip must
re-read source text. Highest semantic cost of the three;
priced for completeness.

### VC — side table instead of job array + GIN (MEASURED, REJECTED)
`job_skill(skill_id, job_id)` PK table for eligible jobs
measures 487.42 B/job vs job array+GIN 80.48 B/job — 6× worse
(uuid keys + PK index dominate). GIN over `int[]` is already
the compact structure; GIN tuning (fastupdate, fillfactor)
cannot beat the array+GIN total materially at packed basis.
No GIN-side saving is available; do not pursue.

### VE — stale-index removal (MEASURED sizes; p-dependent)
`job_skill_stale` is 28.7 B/job at p=0, 14.6 at p=0.5, 0.16 at
p=1 (partial index self-shrinks). Dropping it saves nothing at
steady-state p=1; it prices the *transient* (initial load /
dictionary-flip recompute waves), where s(0.5) would fall
149.75 → ≈135 at W1. Cost: recompute-queue scans become
sequential. Relevant only if E budgets transient states against
the ceiling; not a p=1 lever.

### VF — coverage posture (labelled linear estimate)
s(p) at W1 crosses 200 B/job at p ≈ 0.81 (linear between
measured s(0)/s(1); direct s(0.5)=149.75 sits slightly above
the line, so p_max ≈ 0.79–0.81). Capping skill coverage at
~80% passes without schema change but caps matching recall —
product-visible trade, listed for completeness.

### Small items (labelled estimates, not measured)
Dropping the generated `job_skill_count` column: ≈4–8 B/job
(derivable via cardinality at read; view already exposes it —
would need view change). Dropping mostly-NULL occurrence
bookkeeping columns (`skill_attempts`, `skill_next_retry_at`,
`skill_last_error_code`): ≈0–2 B/job (NULL varlenas cost ~0;
fixed-width smallint/bool bits only). Neither closes the gap
alone; both stack with VA if pursued.

## Recommendation (for Uzair's decision, not adopted)

**VA alone** restores the marginal PASS at W1 density with
measured margin and the smallest semantic cost (occurrence
evidence retained, matching untouched). VA+VD stacks to
162.5 B/job if density growth beyond W1 is expected. VB and VC
are not recommended. Whatever is decided, Gate 5 must re-measure
s(1) at realized density on the admitted corpus (D-2) — this
package prices the options, it does not close the sensitivity.
