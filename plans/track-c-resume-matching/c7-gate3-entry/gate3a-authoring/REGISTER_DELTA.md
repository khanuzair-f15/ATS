# Register delta — Gate 3a authoring (patch-ready, coordinator single-writer)

**Date:** 2026-12-10. **Source:** `GATE3A_AUTHORING_REPORT.md`
(branch `track-c/c7-gate3-entry`, commits `3222c50`, `778677a`,
`6a9a9a8`, `e680553`, `945d1d7`, `5f2d4e5`).

## DEP-C-14 (migration landing order) — update

Central reservation granted 2026-12-10 and consumed: C R-a/R-b
authored as provisional `0033_c_skill_dictionary` /
`0034_c_skill_evidence` chained after F mf1 on the integrated
order E 0025 -> B 0026..0032 -> F (mf2 -> mf4 -> scheduler -> mf1)
-> C R-a/R-b -> D coverage. Permanent numbers assigned at landing
(renumber + rebase + lineage re-verification). Full-chain
explicit-revision verification PASS on disposable PG16+PG17
(upgrade/downgrade/re-upgrade; 0018 retired terminal never
applied).

## New integration findings for coordinator/B

1. **B 0027 unguarded role REVOKE:** `0027_enrichment` revokes
   from `anon, authenticated, search_reader, search_limiter`
   unguarded; F mf2 creates `search_reader`/`search_limiter` but
   lands after B in the reserved order. Landing needs the roles
   pre-created or a B-side guard. (Disposable harness emulated
   the roles; measured failure without them.)
2. **B 0033/0034 vs E 0025 duplication:** B's
   `0033_storage_footprint`/`0034_e_s1_contract` create E's S-1
   tables (`storage_budget_state`, `storage_admission_reservation`)
   that E 0025 also creates. Excluded from the C chain per the
   reservation order (B 0026..0032); coordinator reconciles at
   landing.
3. **Publication fold ordering divergence (F-C7-1 vs F D3):**
   publication key folds (decided_at, recorded_at, record_seq)
   per F mf1; C skill key folds by `recorded_seq` total order.
   Both fail closed on ambiguity. Flagged for Gate 3b
   coordinator/F confirmation; two-key eligibility requires both
   folds approve + M23 basis `permitted`.

## DEP-E-I7 — update

Seam trigger absorbed into C R-b (`trg_a_job_canonical_seam`,
same-row-write eligibility clear + stale-mark + epoch bump) and
re-proved on the migrated schema (X1–X14, 40 checks, PG16+PG17).
Gate 3c re-proves on the real persist path (spec/migrated PASS
is not integrated proof).

## M24 — update

Mapping moves to PASS 24 · PASS-PRIOR 0 · PARTIAL 9 · NOT-RUN 8
(S1/S6 chain parity, S3/S2 migrated-schema + parity evidence,
E2/E6 migrated cursor-state matrix; P4 held PARTIAL). Overall M24 not PASS;
full 41-ID matrix remains a Gate 3b-before-3c duty.

## Storage (M18) — update for E G5

Migrated-schema measured set: fixed 0.719 MiB (two-dict 0.727),
marginal 161.7/161.4 @5.911 and 170.7/170.6 @W1 8.494 B/job,
displacement PASS all regimes @p=1 both densities/engines.
Supersedes spec-schema figures for planning; Gate 5 realized
density remains final authority.
