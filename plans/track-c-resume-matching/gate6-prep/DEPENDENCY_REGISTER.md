# Track C dependency register — final form (Gate 6 closure package, 2026-12-11)

Final form of checkpoint §34.4 (DEP-C-FIN-01…10) folded with the
Gate 5 integration register delta
(`c7-gate3-entry/gate5-int/REGISTER_DELTA.md`) and the activation-
phase `BLOCKED_APPROVAL` items (§30/§32/§33). One row per blocked
task: prerequisite / owner / evidence held / unblock procedure.
Statuses use the ACCEPTANCE_MATRIX.md taxonomy. This register
authorizes nothing; hosted operations, pushes, and activation keep
their own approvals.

## 1. DEP-C-FIN register (§34.4, final form)

| ID | Blocked task | Status | Prerequisite | Owner | Evidence held | Unblock procedure |
|---|---|---|---|---|---|---|
| DEP-C-FIN-01 | Final Gate 5 acceptance (D-2 realized-density authority, C7 125K) | BLOCKED_DEPENDENCY | E integration candidate assembled | E / coordinator | X3/X4/E2E PASS + M24 41/41 local-integrated (§33); perf/storage measurement COMPLETE both engines (gate5perf @ `f8acf8c`; §4 slots filled at final assembly — fixed/marginal-at-realized-density/displacement PASS, density-12 FAILED RM-C-G5-03, view-path candidate generation FAILED RM-C-G5-01 with V2/V4 priced) | Re-run Gate 5 perf/storage + C7 125K on the candidate → D-2 final verdict from real admitted-corpus density; RM-C-G5-01 adoption decision (Uzair/parent) |
| DEP-C-FIN-02 | DEP-E-I7 same-row-write seam re-proof | BLOCKED_DEPENDENCY | E candidate (seam exists in candidate tree) | C + E | Seam X1–X14 re-proven on real persist path locally (checkpoint §27; gate3c/GATE3C_REPORT.md §3); harness shareable (`c7-gate3-entry/seam-e-i7/run_seam.py`) | Re-run `run_seam.py` against candidate with triggers enabled, M17 lock order; E countersigns |
| DEP-C-FIN-03 | C migration landing (0043–0047) | BLOCKED_DEPENDENCY | Five-slot map ratification + actual F head `0042_f06_mf1_publication_policy` | Coordinator (allocation); C (renumber + re-verify) | Five provisional migrations lifecycle-verified (0033–0037; §§24/30/31/35/36 + assembly lifecycle re-verify §38); candidate renumber dry-run PASS incl. 0046/0047 (candidate-prep) | Coordinator ratifies 0043–0047 → C executes §34.2 procedure + re-verification checklist (INTEGRATION_HANDOFF.md §3) |
| DEP-C-FIN-04 | B V3.2 remote pin | COMPLETE_VERIFIED | B75–B78 batch landing | B | **CLOSED 2026-12-10** — remote HEAD `d659d051`, contracts blob `c671da0…` byte-identical, §2A unchanged (checkpoint §34.1) | None — pin recorded; standing re-align duty on future B bumps |
| DEP-C-FIN-05 | Dictionary activation path (C2) | BLOCKED_APPROVAL | Confirmed reviewers for timed 50-alias pilot → conditional Option B1 (600 sample, 95% defect UCB ≤1%, κ ≥0.60) | Uzair (reviewer confirmation) | Dictionary v1 built (6,309 skills / 32,576 aliases, canonical `3b9f3598…`); C2 reconciliation preserved @ `8faaab44`; 33,222 aliases pending review; DO NOT ACTIVATE | Uzair confirms reviewers → pilot runs → B1 decision → bulk-accept needs separate residual-risk decision; v2 candidate `f491ecea…` decision separate |
| DEP-C-FIN-06 | Production V1 measurement | NOT_MEASURED | Permitted real description classes (M23) + hosted activation phase | Uzair / F (permission basis) | Simulated P=R=1.0 on 532 held-out, leakage 0; watchlist not_measured (support <30) (gate5-int §5) | M23-permitted real data → held-out V1 vs frozen thresholds (never lowered); insufficient support never passes |
| DEP-C-FIN-07 | Quota-class numerics + Gate 4 activation | NOT_MEASURED | V6 hosted benchmark (Track F U-06) | Uzair (activation decision) | Contended-cell evidence: latency criteria unmet, max200 11/11 timeouts, numerics `not_frozen` (checkpoint §28) | V6 run → freeze numerics → activation decision; criteria not relaxed meanwhile; `MatchSettings` stays off |
| DEP-C-FIN-08 | S1 CI dispatch on landed chain | BLOCKED_APPROVAL | Operator patch (workflow still targets 0024) + Uzair manual dispatch | Uzair / operator | S1 dispatch-ready record (IMPLEMENTATION_CHECKPOINT §§30–34); GATE6_HANDOFF_PREP.md §3; INTEGRATION_HANDOFF.md §4 | Operator applies patch → Uzair dispatches S1 (PG16+PG17) → run ID + per-job results recorded; count deltas reconciled test-by-test vs FINAL_REGRESSION_BASELINE.md |
| DEP-C-FIN-09 | RM-C-G5I-03 closure (greenhouse-scale 63.7 s vs 60 s ceiling) | PARTIALLY_VERIFIED | Controlled-load integrated run at integration gate, alongside B35 timing + ERR-183 disposition | Coordinator | Failure identical on pre-Gate-5 chain (63.7 s); §32/ERR-183 contention precedent; bound unchanged (gate5-int §8) | Controlled-load re-run on candidate; close only on integrated evidence, never by weakening the 60 s bound |
| DEP-C-FIN-10 | B provisional `0036_retry_after_quarantine` vs E 0036 slot | BLOCKED_DEPENDENCY | Coordinator numbering resolution | Coordinator (B/E) | V3.2 §8 records 0036 provisional riding B75–B78 batch (checkpoint §34.1) | Resolve (B-block extension or E shift) before C renumber; C map is head-relative (§34.2), C targets hold under either resolution if F head unchanged |

## 2. Gate 5 integration delta (folded)

From `gate5-int/REGISTER_DELTA.md`:

| Item | Disposition | Evidence |
|---|---|---|
| DEP-C-32 (B contract pin + segment re-proof) | Segment re-proof PASS (local): X3-09 S=500 = `choose_segment_size` recomputed, elapsed 5.14 s ≤ reserve 5.82 s ≤ 12 s. B matrix alignment 46 rows (31 PASS local / 11 PARTIAL / 1 BLOCKED / 3 NOT MEASURED). Step 6 integrated + hosted re-proof retained; pairs coefficient 0.001 (estimated) skew-verified at integration | gate5-int §§1–2; REGISTER_DELTA §1 |
| DEP-C-33 (change-rate f / churn c) | Freshness mechanics measured; tiered H finalized (T1–T7 drains inside frozen W; T7 unbounded-lag label confirmed). Enrichment change-rate f re-measurement post-beta; 0.20 planning retained until measured | gate5-int §2.1–2.2; REGISTER_DELTA §2 |
| M24 mapping | X3 PARTIAL→PASS, X4 PARTIAL→PASS, other 39 PASS re-proven (121/121 both engines). Overall M24 PASS at local integrated-disposable scope | gate5-int §7; REGISTER_DELTA §3 |
| RM-C-G5I-01 | CLOSED (local): assembled chain extended to B head `0035_reconcile_sweep`; Step 6 assembly inherits the extension | gate5-int §1.3, §8 |
| RM-C-G5I-02 | FIXED + VERIFIED both engines: dict-bump re-extraction snapshot mirrors staged write | gate5-int §4.3, §8 |
| RM-C-G5I-03 | OPEN (integration-gate re-verification) = DEP-C-FIN-09 | gate5-int §8 |

Standing boundaries from the delta, unchanged: dictionary v1 DO NOT
ACTIVATE; Gate 4 activation disabled; quota numerics `not_frozen`;
hosted not measured; integration accepted: no; production ready: no.

## 3. Activation-phase BLOCKED_APPROVAL items (§30/§32/§33)

None of these is an M24 ID; none blocks Gate 6 prep. Each needs its
own activation-phase approval/prompt.

| ID | Item | Prerequisite | Owner | Evidence held | Unblock |
|---|---|---|---|---|---|
| ACT-01 | Kill-switch live re-proof (QF-11(b)) | F activation prompt + production-secret environment | F / Uzair | Suspect-marking atomic at schema layer (RM-C-SEC-01 fixed, 0035); Gate 4 page-1 503 mapping implemented + re-verified merged (§28/§32) | Live-traffic re-proof: end-to-end latency + 503 mapping under activation prompt |
| ACT-02 | Production-secret vector re-runs + env-separation verification (DEP-C-21) | Production cursor secrets exist | F | C6/DEP-C-21 vectors pass on migrated schema with test secrets (sec-e §4) | Re-run with production secrets; verify secret env separation per F runbook |
| ACT-03 | Salt generation/storage/rotation drill; previous-kid window at rotation | Production secret environment | F / C | Unbounded previous-kid window unconstructible (F-3B-8, RM-C-SEC-13 fixed) | Drill with production secrets; set bounded previous-kid window |
| ACT-04 | Epoch-manager §4.2 resolution automation proof | Activation phase (production wiring) | C | Automation IMPLEMENTED + proven locally PG16+PG17 (§36: definer resolve/publish, kill-switch vectors, snapshot proof; migration 0037) | Re-prove on integrated candidate + production worker wiring at activation |
| ACT-05 | Gate 4 worker proof under production wiring | Gate 4 activation decision (DEP-C-FIN-07) | C | Runtime enabled in-process only in Gate 5 harness; single-snapshot contract defence-in-depth, definer re-derivation load-bearing | Prove in real worker after activation decision |
| ACT-06 | Definer-hardening re-verification on integrated tree after 0035 lands as 0045 (chain head 0047) | DEP-C-FIN-03 renumber | C | 0035 battery 21/21 both engines locally (§32) | Re-run sec battery on renumbered candidate (§34.2 checklist) |
| ACT-07 | B53 `R_part` partitioned-reserve adoption | Uzair adoption decision | Uzair | DECIDED 2026-12-10: formula + node-cap approved as preserved experimental research only; permanent adoption NOT approved; `partitioned_dedup` OFF for beta (checkpoint §34.1) | No C action; C sizes with §2A only. Oversized-pool relief stays gated on the seven V3.2 adoption prerequisites |
| ACT-08 | Hosted migration application (0025…0047) | Separate explicit Uzair approval per hosted step | Uzair | Hosted at revision 0021, extraction off, zero publication approvals — carried, not re-measured | Hosted sequence per Track F readiness order; 0033–0037 existence does not authorize it |
| ACT-09 | M23 clarification/permission briefs (Greenhouse/Figma/Boulevard) | Uzair approval to send | Uzair / F | Briefs prepared; P2 documentary review complete, no cell flips; figma/boulevard `restricted_no_retain` | Send briefs → F re-acknowledges cells only on cited evidence |
| ACT-10 | QF-04/05/06 robots/Comeet policy | Uzair policy decisions | Uzair | Affected classes fail-closed meanwhile | Policy decision → affected classes re-evaluated fail-closed until then |

## 4. Cross-track items carried into Gate 6

| Item | Status | Evidence / unblock |
|---|---|---|
| B 0027 unguarded role REVOKE | CLOSED B-side | B `0026`/`0027` wrap role REVOKEs in `IF EXISTS` guards; fresh-cluster lifecycle passed both engines (GATE6_HANDOFF_PREP.md §1). Coordinator re-verifies guards in the landing B tree |
| B `0033_storage_footprint`/`0034_e_s1_contract` vs E 0025 duplication | BLOCKED_DEPENDENCY (coordinator check) | Excluded from C chain per reservation order; B head at F run time `0033_lone_reservation_token`. Coordinator verifies at landing that no B revision duplicates E 0025 objects |
| Publication-fold ordering divergence (skill key `recorded_seq` vs publication key `(decided_at, recorded_at, record_seq)`, F-C7-1 vs F D3) | PARTIALLY_VERIFIED | Both folds fail closed on ambiguity; two-key eligibility requires both approvals + M23 `permitted`. Coordinator/F confirmation retained (GATE6_HANDOFF_PREP.md §5.3) |
| RM-C-G4-06 publication-policy condition 1 (C6 §1) end-to-end predicate proof | BLOCKED_DEPENDENCY | F-owned wiring consumed via `skill_match_eligible`; Gate 5 candidate must re-prove predicate end-to-end (QF-14(a) extends to skill/epoch tables) |
| RM-C-G4-04 superseded-dictionary pinned sessions | PARTIALLY_VERIFIED | Service fails closed (503) when pinned retained artefact not loaded; multi-artefact runtime loading is candidate/activation work. Fail-closed is the safe bound meanwhile |
| RM-C-G4-05 `match:{client}` rate quota hosted wiring | NOT_MEASURED | Key-prefixed reuse of search limiter implemented; per-client match quota (30/min default) needs hosted wiring review at V6 |
| RM-C-SEC-19 admission fairness (per-principal) | PARTIALLY_VERIFIED | 2-slot bound verified under races/cancellation/connection loss; fairness belongs to upstream per-principal limiter (B composition) + Retry-After jitter at API mapping |
| RM-C-SEC-20 deep-pagination O(E) page cost | PARTIALLY_VERIFIED | Keyset correctness verified; page-size caps + per-session page budgets are Gate 4 API duties; ≤2 admission bounds global impact |
| RM-C-SEC-22 staging trusts `staged.manifest` counts | PARTIALLY_VERIFIED | Flip verification + loader recompute counts from bytes and refuse dishonest manifests (verified); Gate 4 duty: stage only `build_manifest`/`verify_manifest` output |
| RM-C-SEC-09 SQL half (codec decode cap/quadratic) | PARTIALLY_VERIFIED | Python half FIXED (decode caps); SQL twin remains bounded per-job cost, still proposed |

## 5. Decisions packet cross-reference (DECISIONS_PACKET.md)

| Packet ID | Decision | Owner | State |
|---|---|---|---|
| D-1 | Ratify C five-slot landing map 0043–0047 (supersedes 0044 third-slot request) | Coordinator | Open — gates DEP-C-FIN-03 |
| D-2 | 0033–0037→0043–0047 renumber re-verification ownership | Coordinator | Open — C executes, coordinator owns acceptance (§34.2 checklist) |
| D-3 | Dictionary activation path — C2 reviewers | Uzair | Open — gates DEP-C-FIN-05 |
| D-4 | Quota-class activation | Uzair | Deferred to V6 — DEP-C-FIN-07 |
| D-5 | Picker trigram | — | CLOSED BY EVIDENCE (no decision needed) |
| D-6 | B53 `R_part` adoption | — | DECIDED 2026-12-10 (experimental only; ACT-07) |

Not decisions (recorded to prevent re-asking, per packet): B V3.2
pin (closed, DEP-C-FIN-04); S1 dispatch route (DEP-C-FIN-08);
hosted set (ACT-08).

Skipped/not checked: sibling tracks' internal registers (B/E/D/F)
were not re-audited here; cross-track rows cite the C-side evidence
only and the coordinator reconciles sibling state at landing.
