# Optimization Saturation Report — S4 batch (2026-12-03)

## Feasible remaining opportunities (measured or estimated)

| Opportunity | Expected gain | Cost/risk | Status |
|---|---|---|---|
| **Relevance: precomputed rank materialization** (structural, Q05-class) | eliminates ~2,000 ms rank+filter cost; relevance → <300 ms | new maintained state; every-writer matrix; Q01 proved trigger-family corrupts without redesign; **human approval required** | menu |
| **Relevance: bounded ranking** (cap candidates before rank) | large (sub-linear) | violates exactness (forbidden default); decision menu only | menu |
| **Relevance: newest-fallback for broad queries** | passes gate but changes ordering semantics | product decision | menu |
| **Relevance: larger work_mem/parallel workers** | 2,270 ms @2 workers measured; still >300 ms | forbidden acceptance config; marginal | rejected for gate |
| Storage: consolidate job_sort vs job_status_sort overlap | ~30 MiB | workload-evidence needed; low priority | deferred |
| Storage: representation redesign for 400 MiB @500K (~4.6x) | capacity | major architecture change; approval | menu |
| Subplan-build index tuning (covered partial index) | ~100–150 ms on relevance only | still leaves ~1,900 ms; not worth surface | rejected (measured ceiling) |

## Stopping evidence (honest)

- Two non-improving comparable attempts on the same relevance hypothesis (planner-shape variants beyond the adopted one: CTE restructure historically 8.2s; UNION visibility 960ms historically; blanket join-removal +600 ms measured this batch) → bounded stop per pack rule.
- The remaining gap is exact-ranking compute over 109K matching rows; every exact lever is either forbidden as default (approximation, caps, static rank) or architectural (precomputed state). No further no-regret exact optimization was identified within RULES.md.
- This is a **saturation-with-respect-to-authorized-levers** statement, not a global minimum claim.

## Pareto summary

- newest/keyset workloads: at noise floor (sub-ms SQL) — done.
- eligibility/visibility: sub-ms where it dominates — done.
- relevance: Pareto frontier between exactness and latency is a **product decision**, not an engineering residual.
- storage: measured baseline recorded; compression/representation moves are cost/architecture decisions.
