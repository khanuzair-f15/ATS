# Register / checkpoint delta — DEP-C-32 disposition + H finalization

Apply to `docs/jobindex-cross-track-dependency-register-2026-12-08.md`,
`PRESERVATION_CHECKPOINT_2026-12-08.md`, and
`plans/track-c-resume-matching/gate3-prep/GATE3_ENTRY_CHECKLIST.md`.
Evidence: `c7-gate3-entry/depc32-final/` (branch `track-c/c7-gate3-entry`).

## DEP-C-32 row — replace status text with:

> **LOCALLY SUPPORTED (B Phase D + B25, accepted Uzair 2026-12-09) +
> C H-finalization complete.** Approved reserve
> `R = 1.25 × (1.0 + 0.0045·S + 0.00047·N + T·(0.005 + 0.0000006·N +
> 0.001·pairs))`, pairs coefficient 0.001 (estimated), 12 s ceiling,
> 15 s budget, 3.0 s subsequent reserve; worst measured/reserve 0.65
> (disposable PG16/17, synthetic). **Integrated Step 6 + hosted
> verification retained**; pairs skew-verified at integration.
> C derivation (`c7-gate3-entry/depc32-final/`): contract-v1 follow-up
> shape gives **S_skill = 20 (D-5 cap-bound)** for cycles ≥300 s (any
> rate ≥0.5, N_pool ≤10,000, pairs ≤200); 60 s cycles at 0.5 rps
> degrade to 8–16. Legacy single-invocation shape (0–6) cannot
> sustain λ=5 — follow-up architecture load-bearing. Finalized
> tiered H (0.7-margin claims): W=6 (N≤38), 15 (≤71), 40 (≤110),
> 108 (≤140), formula (141–165 margin-exhausted; 166–280 boundary
> only), expiry disabled >280 with unbounded-lag label at assumed
> c=5%. Boundary N_max=70 @f=0.20 (margin 41.5). D-2 ceilings
> unchanged. Gate 5 re-proves integrated (M25 production-shaped +
> real-c + skew).

## DEP-C-33 row — append:

> H numeric finalization done 2026-12-09 on the DEP-C-32 basis
> (above); DEP-C-33 mechanics + planning f=0.20 unchanged. Tiered-H
> provisional acceptance (Uzair 2026-12-08 D4) now carries finalized
> numerics; per-platform cadence/rate wiring inputs recorded at
> Gate 4. Real change-rate re-measurement post-beta can re-tier.

## Gate 3 prerequisite tracker — update:

> DEP-C-30 ✓; DEP-C-33 ✓ delivered + re-checked + H finalized;
> **DEP-C-32 ✓ locally supported** (integrated/hosted retained);
> Gate 3a S1 measurement executing (disposable PG16/17, strict
> 8 MiB stop-and-report); migration reservation package prepared
> (central allocation; E 0025 → B → C order); M24 pre-reservation
> subset executing, full matrix at 3a/3b. C7 entered.

## Checkpoint addendum line:

> 2026-12-09 C7 entry: DEP-C-32 locally supported (reserve params
> fixed 0.001/12 s/15 s); S_skill=20 cap-bound derived on contract-v1
> follow-up shape; tiered-H numerics finalized (claims W 6/15/40/108
> tiers); stability re-run: freshness guaranteed T1–T4 (margin),
> N=500 unsustainable at assumed c=5%; Gate 3a S1 measurement +
> migration-reservation package executing. Dictionary DO NOT
> ACTIVATE; v2 unapproved; no migration authored.
