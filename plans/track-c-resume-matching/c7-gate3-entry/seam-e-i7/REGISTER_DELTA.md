# Register delta — DEP-E-I7 / C seam requirement (patch-ready)

Shared register is coordinator single-writer; this delta is patch-ready text for the master coordinator. Source evidence: `seam-e-i7/SEAM_E_I7_VERIFICATION.md` (disposable PG16.16+PG17.12 measured, 37/37 both engines; integrated re-proof retained).

## DEP-E-I7 — update row text

**Status:** spec-schema seam **verified** (2026-12-09, Track C checkpoint §21); integrated verification retained at Gate 3c/Step 6.

**Requirement (binding, replaces prior wording):** every eligibility-affecting E canonical mutation (close, promotion, eviction, tombstone rejoin, cluster merge/split) must clear `skill_match_eligible` **in the same row write as the canonical transition, or in an earlier statement of the same persist transaction** — `ck_job_skill_eligible_implies_canonical_open` is an immediate CHECK, so "same transaction" alone is insufficient (measured: close-then-clear in one tx aborts at the close statement). C satisfies this with the C-owned BEFORE trigger `trg_a_job_canonical_seam` (clears eligibility + stale-marks + epoch+1 in the same write, absorbed into the reserved Gate 3a migration); E persist code is unchanged but must run with triggers enabled (`session_replication_role` suppression prohibited on job/occurrence persist paths) and in M17 lock order. A deferred/async hook is **not viable** (measured negative control: the close cannot commit, persist blocks, pre-close state keeps serving).

**Ownership:** C — seam trigger, epoch guard, stale-mark chain, recompute CAS (incl. eligibility clamp for non-servable shapes). E — canonical transition writes, persist-tx composition, trigger surface.

**Gate:** Gate 3c ingestion integration re-proves X1–X14 shapes on the real persist path (B staging + E promotion/eviction + C schema), incl. joint M17 cases 9–10. Spec-schema PASS does not upgrade integrated status.

## DEP-C-16 / contract note

No contract-v1 field changes. The seam requirement is a Gate 3c integration condition, recorded here so E Phase 5 wiring and the Step 6 packet inherit it verbatim.
