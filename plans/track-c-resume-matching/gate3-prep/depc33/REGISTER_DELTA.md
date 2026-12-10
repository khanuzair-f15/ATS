# Register / checkpoint delta — DEP-C-33 delivery (patch-ready for parent single-writer)

Apply to `docs/jobindex-cross-track-dependency-register-2026-12-08.md` and
`PRESERVATION_CHECKPOINT_2026-12-08.md`. Source evidence:
`gate3-prep/depc33/STABILITY_RECHECK.md` + `stability_results.json`
(branch `track-c/depc33-recheck`).

## DEP-C-33 row — replace status text with:

> **DELIVERED (B Gate 4, 2026-12-08) + C stability re-check complete.**
> B contract v1 (`gate4/CONTRACT_V1.md` 83cd2486, preserved
> `track-b/gate2-limiter-2026-12-08`): freshness mechanics **measured**
> (disposable PG16): steady f≈0.183 (0.16–0.20) at assumed 5% change +
> W=6 expiry; cohort spike 0.30; change-only 0.05; expiry-only ≈1/W
> (0.167 @ W=6). Change rates are assumptions (no real data; re-measure
> post-beta). Planning f=0.20 adopted for the re-check. **Re-check
> verdict** (`gate3-prep/depc33/STABILITY_RECHECK.md`): unified condition
> λ_new + f_fresh·N < S_skill(1−p_t); at joint-20/p_t=0.05/λ=5,
> N_max = 70 (f=0.20), 280 (change-only), 84 (W=6 expiry); N=500
> unsustainable under assumed c=5% (needs c≤2.8%); B's >~110-posting W=6
> unsustainability confirmed and tightened by arrivals. Tiered-H proposal:
> W=6 (N≤70), 13 (≤110), 20 (≤140), formula (≤250), expiry disabled for
> skills (N>250, change-driven + honest lag label); 0.7-margin variant
> recommended for pass/fail claims. Freeze §8 moderate f≤0.10 assumption
> superseded for convergence claims (disclosed); **D-2 ceilings unchanged**
> (bytes/job unaffected; freshness enters M18 churn line only). H tiering
> is a product-visible decision for Uzair. Gate 3 budget/freshness
> finalization still gated on DEP-C-32 (S_skill inputs).

## DEP-C-32 row — append:

> Still OPEN: B Gate 3 Step 2 unapproved pending dedup profiling.
> DEP-C-33 re-check quantifies the exposure: every H tier and N_max bound
> scales with S_skill; deadline-derived S_skill<20 lengthens H by formula
> (joint-12: N_max=32 at f=0.20/λ=5). Enrichment-sharing costs for M18:
> joint fetch keeps S_skill=gross (freshness tax f_fresh·N slots/cycle in
> steady state); disjoint pay30 cuts S_skill to 14/11/8 (N_max 42/27/13
> at f=0.20). Reserve derivation inputs (B REPORT): fetches budget-capped
> 20/run/source, retry overhead 1/(1−p_t).

## Gate 3 prerequisite tracker — update:

> DEP-C-30 ✓ released; **DEP-C-33 ✓ delivered + re-checked** (H tiering
> decision pending Uzair; numeric H finalizes with S_skill); DEP-C-32
> OPEN; M24 matrix pending; migration reservation pending (after E 0025
> → B limiter). C7 unblocked on the DEP-C-33 axis.

## Checkpoint addendum line:

> 2026-12-08 DEP-C-33: B Gate 4 contract v1 delivered (f mechanics
> measured, planning f=0.20); C stability re-check complete
> (`gate3-prep/depc33/`): freshness sustainable only within tiered N
> ranges at 20/run; tiered-H proposal tabled for Uzair; D-2 ceilings
> unchanged; M18 churn input = change-component rewrite rate.
> Outstanding: DEP-C-32, M24, reservation, H decision.
