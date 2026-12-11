# Track D — Step 6 Central Integration Handoff

Handoff for the Step 6 gated central integration, prepared
2026-12-09 under the Track D closure directive §11–12. This file
is the D-side landing package; the master coordinator owns the
landing sequence. Nothing here executes integration by itself.
Status words: pass / fail / partial / estimated / not measured /
blocked. Source packet:
`integration/evidence/step6-integration-packet-2026-12-09/STEP6_PACKET.md`
(SHA `011fb9cf…`) — gate definitions and stop conditions there
remain binding; this handoff records gate states after the
comprehensive milestone and closure reconciliation.

## Candidate identity

- Track D branch: `ji-2026-12-08-03-remaining67`.
- Preserved remote HEADs: milestone `34389aad` (349/349
  blob-verified), stale-path cleanup `a070b3f6`, documentation
  batch (SHA in the final-docs-preservation evidence).
- Local candidate: `db035828` + documentation commit.
- Coverage: 66 implemented / 12 BLOCKED / 78 addressed /
  0 activated (`PLATFORM_COVERAGE_MATRIX.md`).
- `main` `58ba693e`, `final-backend-integration` `e17b5633` —
  untouched by Track D preservation (pass, read back).
- Hosted: revision 0021, 152 jobs, extraction off — unchanged.

## Landing sequence (master coordinator executes; D slice at step 6)

1. Track A closure docs land.
2. Track B §39 + Track E §40–42 land; **migration 0025 (Track E
   storage schema) lands first among D-adjacent migrations**.
3. Track B limiter lands; **B Gate 5 versioned contract
   published**.
4. Track F landings + SEC register (A22 disposition already
   F-accepted locally; SEC-08 remains the hosted blocker).
5. Track C §45 lands (contract v1 frozen; dictionary v1 built,
   explicitly not to activate pending confirmed reviewers).
6. **D slice lands**: Waves 1a+1b+2+3 connectors, registration
   (66 keys, disabled-by-default), DEP-D-01 fix, Trakstar suffix
   fix, A22 bounded streaming, ERR-187 skip correction, coverage
   data migration under **central numbering** (renumber/reparent
   provisional `0026_wave1a_coverage` in landing order; one
   coverage migration per wave, centrally allocated).
7. Integrated-candidate verification (below).
8. Guard re-measure → cumulative D-5 operator patch finalized →
   **Uzair applies the patch and dispatches S1 once**.
9. Unfreeze; tracks rebase onto the integrated candidate.

Rollback posture: integration lands on `final-backend-integration`
only (never `main`); each landing is a content snapshot with
pre-push remote-HEAD re-verification and post-push blob equality;
rollback = revert the landing commit on the integration branch.
Hosted state untouched throughout.

## Gate states (G1–G18 + G14b/G14c)

| Gate | State | Evidence / remaining work |
|---|---|---|
| G1 central integration approval | **pass** | Uzair D-1 approval 2026-12-09 (combined approval); landing execution under master coordinator |
| G2 A→B→E queue landings | **partial** | A/B/E/F/C preserved locally; landings not executed |
| G3 B Gate 5 contract | **partial** | B Phase D approved/executing (B-reported); D re-verifies at landing |
| G4 §2.6 merged-context matrix | **blocked** | Needs merged candidate; incl. live-gzip case |
| G5 enrichment conformance (11 tests) | **partial** | 11/11 B-side local pass; integrated run not measured |
| G6 PERF-02 reproduction | **partial** | B24 union fix passes D harness on B candidate (PG16+PG17); integrated run required |
| G7 PERF-03 reproduction | **partial** | PERF-03b pass on B candidate; organic sub-0.85 pairs correctly unclustered (threshold 0.85 unchanged); adversarial bridge/hard-negative cases at 0.85 feed the integrated run |
| G8 PERF-04 reproduction | **partial** | Pass on B Phase D candidate; integrated run required |
| G9 DEP-D-01 fix | **pass (local)** | Fixed + verified locally (PG16 ingestion 34/34, search 37/37, routes 11/11, resolver 48/48); integrated re-verification at landing; `tenant_status` GRANT rides D-5 |
| G10 Trakstar suffix | **pass (local)** | Fixed with G9 |
| G11 A22 disposition | **pass (local)** | F-accepted final (SEC-16 pass locally verified); integrated candidate must preserve protections; hosted not measured |
| G12 DEP-C-16 refresh | **partial** | 66-platform declarations in matrix; C consumes at landing; Taleo description-stability ruling C/D at landing |
| G13 Gate 2B WAL + hosted spacing | **partial** | WAL framework + OP-A approved; hosted spacing not measured (B + Uzair) |
| G14 PG16+PG17 | **partial** | D candidate: PG16+PG17 both run (383 collected post-correction, 0 skipped; one contention wall-clock failure each — ERR-D-2026-183); integrated PG16+PG17 + coverage-migration PG17 cycle at landing |
| G14b coverage regeneration | **pass** | `docs/coverage.md` regenerated; both coverage tests pass |
| G14c test-count record | **pass** | Reconciliation complete; D-candidate guard 383 measured |
| G15 cumulative operator patch | **blocked** | Draft ready; finalize on integrated candidate (below) |
| G16 S1 dispatch | **blocked** | Uzair only, after G15; no duplicate dispatch; S4 not dispatched |
| G17 blob read-back + sync record | **pass** | 349/349 @ `34389aad`; cleanup tree proof @ `a070b3f6`; sync record advanced with this batch |
| G18 checkpoint/register appends | **partial** | Register refreshed to 207 entries @a597c5c (INT-05, 2026-12-11; supersedes the 187-entry acceptance record below, which is retained as history); checkpoints updated; integrated-slice preservation at landing |

## Integrated-candidate verification procedure

Run on the actual landed tree, in order; any failure is a stop
condition (halt, keep fail-closed states, record a permanent ID,
return to Uzair with options — no silent continuation, no guard
weakening):

1. **Migration graph:** re-read the actual graph; renumber/reparent
   provisional migrations; explicit-revision upgrade → downgrade →
   re-upgrade on PG16 and PG17. Never bare `upgrade head` with
   multiple terminal revisions. 0025 stays Track E's; central
   coordinator allocates all later numbers.
2. **§2.6 merged-context matrix** (G4) incl. the live-gzip case;
   B reviews.
3. **Enrichment conformance** 11 tests (G5) on the integrated
   candidate.
4. **PERF harness** (G6–G8): run D's `perf_repro.py` against the
   integrated candidate (evidence:
   `integration/evidence/step6-2026-12-09/coverage-perf-operator/`).
   Do not close G6–G8 from B's independent candidate results.
   Deduplication threshold stays **0.85**; harness expectation is
   ≥0.85 pairs (sub-threshold pairs correctly unclustered).
5. **Full regression** PG16 + PG17 (tests/db + connectors +
   broad offline); A22 protections re-verified present (bounded
   helpers only, zero direct parse sites).
6. **Guard re-measure:** run the exact S1 guard collection command
   on the integrated tree (`pytest tests/db --collect-only`,
   PYTHONPATH pinned). D-candidate basis: **383** (measured
   post-correction; never 247/277/395). B/C/E test additions are
   counted only as measured on the integrated tree — sums of
   per-track counts are invalid.
7. **Preservation:** integrated D slice blob-verified
   (`verify_tree.py`, 100%) before S1.

Stop conditions: any §2.6 matrix failure; any PERF reproduction
failing against the fix; migration cycle failure on either
engine; blob mismatch on the integrated slice; guard collection
mismatch; S1 leg failure.

## D-5 cumulative operator patch — finalization (Uzair applies)

Draft: `integration/evidence/step6-2026-12-09/coverage-perf-operator/OPERATOR_GUARD_PATCH_DRAFT.md`.
Finalize only after integrated migration-head and collection
verification:

1. `EXPECTED_DB_TEST_COUNT` := integrated re-measured collection
   (step 6 above), with provenance comment. Confirm junit total
   == guard and skipped == 0. (D-O6 F1: the draft's 277@25aed6d
   basis is stale; D-candidate basis is 383 — D basis only, the
   integrated guard is still the re-measured landed-tree count,
   never 247/277/395.)
2. Replace **all nine** `0024` workflow literals with the
   integrated head (D-O6 F2 census, point-in-time — re-census at
   finalization: S1 lines 105, 110, 190, 607, 612, 626, 629; S4
   lines 207, 211; the earlier draft listed four and omitted S4);
   verify no `0024` literals remain
   (`grep -n 0024 .github/workflows/`).
3. Replace the S4 bare `alembic upgrade head` (S4 line 185,
   D-O6 F5) with the explicit integrated revision — bare
   `upgrade head` is forbidden while multiple terminals exist.
4. Parameterize `perf_repro.py` hardcodes (port 55471, baseline
   `25aed6d`; D-O6 F6) before any integrated PERF run.
5. Add the narrowly scoped grant (no broader privileges):
   `GRANT SELECT (tenant_status) ON source TO search_reader;`
   (D-O6 F3 verified: present uncommitted at S1:144/S4:258,
   SELECT-only, single column/table/role, required by
   `search.py:238`; rides D-5 via Uzair.)
6. Confirm workflow files were **not** pushed by Muse (the D-5
   grant lines stay out of every preservation push; Uzair applies
   the patch).
7. **Uzair dispatches S1 once** (PG16 + PG17 legs). Muse never
   dispatches S1 and never pushes workflow files.

D-O6 findings F1–F6 are recorded as ERR-D-2026-205; F4 (node-ID
decomposition 2,917 = 2,883 + 34 gate5 nodes) is resolved.
D-5 finalize remains blocked on the integrated head + guard
re-measure (coordinator landing).

## Cross-track dependencies (D-side view)

- **Track B:** Gate 5 contract (G3), limiter domains/caps per
  platform (declared in the matrix; Trakstar ≤100/5min/IP, iCIMS
  10k/day, Taleo 25k/day, SAP 25/min, Teamtailor ≤3 polls/day,
  CSOD crawl-delay 10), WS-F flips (Gem/JOIN recorded; Taleo +
  Dayforce candidates pending B review), PERF-02/-03/-04 fixes
  (G6–G8), reserve coefficient 0.001 approved.
- **Track C:** contract v1 (10-field DEP-C-16); dictionary v1 not
  to activate pending reviewers; G12 refresh consumed at landing.
- **Track E:** 0025 lands before D coverage migration; storage
  admission (U-6 Option A tombstone triggers) respected by D
  ingestion order -02→-01→-05→-03.
- **Track F:** A22 accepted; SEC-08 hosted blocker; M23 0
  publication classes; hosted verification not measured.
- **Track A:** closed; Gate 0 pin `e17b5633`, S1 run 47900828363
  green PG16+PG17.

## Decisions reserved to Uzair

S1 dispatch (after D-5); Wave 4 unblocks (O2 probes, U-D4
credential policy, vendor agreements, crawl permission, tenant
discovery, TG Jobs API credentials, Paradox feed/coverage);
WeRecruit production-fit approach; Eightfold vanity-host policy;
hosted set (SEC-08, migrations 0022–0024, extraction activation);
SmartJobBoard detail re-sample at integration; Taleo/Dayforce
WS-F flips (with B review).

## Change history

- 2026-12-09: created under the Track D closure directive §11–12;
  gate states updated from STEP6_PACKET.md to post-milestone
  evidence (G9/G10/G11/G14b/G17 pass locally; G6–G8 partial on B
  candidate; guard basis 383).

## Addendum 2026-12-09 — C-3 conflict-freedom (via Track B)

Uzair approved component-level conflict-freedom as matching-policy
direction: unknown-attribute bridges must not merge components with
known hard-attribute conflicts; ambiguous bridges are treated
conservatively; the 0.85 direct-match threshold and existing valid
remote-location exceptions are retained. Track B (B35) is implementing
+ verifying (order independence, recall / false-merge / false-split
counts, enrichment-driven splits). Step 6 G6/G7 integrated verification
must include the conflict-freedom cases in addition to the PERF harness;
B supplies the test corpora. Oversized-pool liveness bound corrected
to N≈18,298; signature-partitioned design is prototype-only, adoption
gated. This addendum rides the next verified documentation batch.

## Acceptance record 2026-12-09 — integration-support status

Uzair accepted Track D's implementation and preservation closure at
remote HEAD `83abde9748aca4845ad3075c0c21f2fb7274676e` (78/78
addressed; 66 implemented; 12 BLOCKED; 187 register entries; 349/349
verified; 8 stale paths removed; A22 F-accepted; DEP-D-01 locally
verified). Integration and production readiness are NOT complete and
must not be described as such.

Binding carry-overs to the main coordinator:
- ERR-D-2026-183 stays OPEN until the wall-clock scale failure receives
  a valid integrated CI disposition; the assertion is not weakened.
- C-3 conflict-freedom amendment binding (see addendum above): B
  corpora join G6/G7 alongside the PERF harness; N≈18,298 recorded as
  the corrected estimated oversized-pool bound; signature-partitioned
  design prototype-only until separately authorized.
- The integrated DB guard is set ONLY by re-measuring the landed tree;
  Track D's independent 383 is never reused as the integrated value.
- S1 dispatch and workflow modifications remain Uzair's actions.
- The permanent error register stays active during central
  integration: every new error documented; existing IDs reopened on
  recurrence.
- Track D is in integration-support status: no implementation restart,
  no repeated investigations, no independent integration operations;
  remaining decisions route through the main coordinator.

## INT-05 refresh 2026-12-11 (JI-PROMPT-2026-12-11-02)

Register: 207 entries (ERR-D-2026-153/202 VERIFIED; ERR-D-2026-144/044/207 FIXED; ERR-D-2026-183 OPEN, 60 s assertion unweakened). D-resume code deltas integrated narrowly (EnumerationCache/SharedDocumentCache, pre-group robots in 10 evaluators, iCIMS carried-id revalidation) with regression tests; baselines connectors-3269 / broad-3940 / shared-security-306. Contract pin: GATE5_CONTRACTS V3.2 (ad028552). The 383 D-candidate guard basis above is historical D-basis only; the integrated guard is re-measured on the landed tree (see int-05-conformance-2026-12-11.md). B77-dependent cells await INT-02 (0046).
