# Q05 Disposition — Conditional structural eligibility experiment: NOT JUSTIFIED by measurement

**Date:** 2026-12-03
**Status:** NOT_APPLICABLE (conditional trigger not met in the direction that would help)

## Why no new state is needed (or sufficient)

Q05's trigger: "if Q04 reaches target, document why no new state is needed. Otherwise compare (a) dynamic, (b) maintained structural state, (c) policy-aware relation."

Q04 did NOT reach the relevance target (~2,370 ms vs <300 ms). But the measured cost breakdown shows the trigger's premise is inverted for the remaining gap:

| Relevance cost component (500K jobs, zero workers) | Measured |
|---|---|
| Visibility predicate (hashed subplan build + probes) | ~330–400 ms |
| Keyword filter scan (280K candidates, @@ + 2 trigram branches) | ~1,000 ms |
| ts_rank_cd evaluation over 109,500 matching rows | ~1,000 ms |
| Top-N heapsort | ~65 ms |

A perfect structural eligibility state (zero visibility cost) would save at most ~400 ms of ~2,370 ms — relevance would still be ~1,970 ms, far above 300 ms. The dominant cost is exact ranking over 109K matching rows, which no eligibility state addresses (rank must be computed for every matching row to produce the exact ordering; RULES.md forbids approximate ranking, arbitrary candidate caps, and static query-dependent rank).

Meanwhile the workloads eligibility DOES dominate (newest, deep keyset) were fixed exactly in Q04 without any new state: newest 415→0.1 ms, deep keyset 990→0.1 ms. The dynamic predicate with the FK-exact probe shape is no longer the bottleneck anywhere.

## Additional Q01 findings that weigh against a trigger-maintained flag

Q01 reproduced on an isolated fixture (q01_evidence.md):
- E03: the deployed 0018 trigger corrupts unrelated canonical jobs (`is_eligible False→True` on a job in a different cluster) on any occurrence write — the trigger family demonstrably cannot maintain a correct flag without redesign (set-based maintenance, lock ordering, all-writer coverage per Q05 spec).
- E04: stored verdicts go stale across job-state transitions.

Any compliant structural state requires the full writer matrix, concurrency proofs, and migration work enumerated in Q05's spec. Its maximum measured benefit (~400 ms on the one workload that remains failing, which still would not meet the target) does not justify that risk surface.

## Disposition

- (a) dynamic eligibility: **retained as accepted implementation** — now sub-millisecond on eligibility-dominated workloads after Q04.
- (b) structural candidate state: **rejected for this batch** — measured ceiling below target even at zero cost; correctness risk demonstrated by Q01 reproduction.
- (c) policy-aware per-canonical relation: **not evaluated further** — same ceiling argument.

The relevance gap goes to the Q12 decision menu (precomputed ranks / bounded ranking / newest fallback — all requiring human product decision; none adopted).
