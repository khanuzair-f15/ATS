# Track B — Final Report (JI-PROMPT-2026-12-08-01)

Overnight directive §19 deliverable, 2026-12-10; reconciled at
B78 closeout under Uzair's acceptance decisions of 2026-12-10
16:46 IST (§39.77). Candidate: B76 `aba40c6` + B77 `53acebf`
merged `fc74cc6` + B78 closeout on `ji-2026-12-08-01-gate5`
(B73 `3492041` was the V3.1 final candidate). Contract pin:
GATE5_CONTRACTS_V3.md **V3.2**. Acceptance matrix:
ACCEPTANCE_MATRIX.md (46 rows). Hosted production throughout:
revision 0021, 152 jobs, extraction off, zero publication
approvals. **Nothing hosted is measured in Track B.**

## 1. Executive completion verdict

Uzair accepted the overnight execution and the completed B1–B74
preservation on 2026-12-10 (independent GitHub verification:
`track-b/gate2-limiter-2026-12-08` @
`2fbe74374f4b26faf20f02a79f96c0ebac798dea`; final report, matrix,
contract and corrected migrations present; both stale migration
files absent; main and final-backend-integration unchanged). The
B60–B74 preservation push and the stale-migration deletions are
landed — neither is pending, and neither is repeated.

Final status (Decision 5): Track B core implementation —
**COMPLETE**. Local verification — **SUBSTANTIALLY COMPLETE**,
with explicitly retained timing failures and acceptance
conditions (§11). GitHub preservation — **COMPLETE through B74**
(B75–B78 ride the consolidated batch in §17). Integration
handoff — **ACCEPTED FOR PREPARATION**. Integrated acceptance —
**PENDING**. Hosted acceptance — **PENDING**. Activation
readiness — **NOT APPROVED**.

State distinctions: implementation complete — yes (authorized
scope); locally verified — substantially (disposable PG16+PG17;
§11 dispositions); remotely preserved — B1–B74 verified
@2fbe7437, B75–B78 in the consolidated batch; integration-ready
— yes; integrated — no; hosted verified — no;
activation-ready — no.

## 2. Initial vs final track state

Initial (2026-12-08): three unresolved items preserved from
JI-PROMPT-2026-12-07-06 (PERF-2026-12-07-06/07/08) — no
distributed limiter, mandatory persistence could exceed the task
deadline, enrichment starvation unproven; PERF-01…05 closed at
code/CI level, hosted unverified.

Final: hybrid limiter (per-source claim fencing + PG multi-domain
reservations) implemented and Gate 2B bounds passing locally;
durable staged persistence with adaptive segment sizing inside
the 12 s/15 s/64 MB envelope; enrichment six-state machine with
bounded waits; dedup exactness-preserving (V3fix) with
component-level conflict-freedom; storage-aware admission against
E's S-1 contract; full regression 1,854 tests on the final
candidate. PERF-06/07/08 have local closure support; integrated +
hosted closure outstanding (§18).

## 3. Milestones completed overnight (B51–B74)

B51–B52 records/decisions; B53 partitioned reserve (fitted
R_part, flag OFF); B54 conflict-free convergence + sweep plan;
B55 storage coordination (cadence refresh, reclamation); B56–B59
Gate 5 V1→V2; B57 route-aware caps (R1–R5); B58 chain correction
(head 0033); B60 poll-token semantics (0034); B61 reconciliation
sweep + pricing (0035); B62–B66 preservation + migration
verification; B64 storage lifecycle; B65 correctness sweep;
B67–B68 unified candidate; B69–B72 Workstream F repairs; B73
full regression; B74 final packaging (this report). B75 post-push
verification @2fbe7437; B76 restart-spacing investigation
(PERF-2026-12-10-14); B77 Retry-After fail-closed quarantine
(PERF-2026-12-10-15, migration 0036 provisional); B78 closeout —
merge, documentation reconciliation, coordinator handoff,
consolidated preservation batch. Earlier milestones B1–B50: see
TRACK_B_HANDOFF.md milestone register.

## 4. Newly discovered issues (overnight)

PERF-2026-12-10-01…13 (B65 -01…-05, B64 -06…-09, Workstream F
-10…-13 after renumbering §39.73 — F had reused -01…-04; the
renumbering is recorded in checkpoint §39.73 and the handoff
register). Plus: 0030 unguarded revokes (B59), `_apply_partition`
canonical-collision abort (B54), poll-cap floor defect (B60),
schema-parity drift (B69). ERR-D-2026-183 (D-owned) tracked, not
B-owned.

Post-acceptance (B76/B77, §39.75–§39.76): PERF-2026-12-10-14 —
restart-spacing regression elapsed 0.10 s vs ≥0.8 s, investigated
as a potential pacing violation; verdict: harness
measurement-basis defect (§11). PERF-2026-12-10-15 — persisted
Retry-After silently truncated at the 86,400 s sanity cap.

## 5. Repaired issues

All PERF-2026-12-10-01…13 fixed locally with pre-fix reproduction
and regression tests PG16+PG17 (matrix rows PASS-local). B54
`_apply_partition` abort fixed; B59 0030 revokes guarded; B60
poll-token semantics; B69 schema parity 16/16. Original failure
evidence retained in the register, FULL_REGRESSION.md and
checkpoint §§39.66–39.72.

PERF-2026-12-10-14 fixed (B76, test-only): slot-anchored
assertions replace the elapsed proxy; no product code change, no
bound weakened (§11). PERF-2026-12-10-15 fixed (B77): valid
Retry-After values beyond 86,400 s persist in full as a
fail-closed quarantine (`quarantine_reason`, >30-day review
flag, migration 0036 provisional); malformed values bounded,
never quarantine; cross-worker + restart + expiry verified 9/9
PG16+PG17 (gate2b/RETRY_AFTER_POLICY.md). Merge verification at
B78: ratelimit+retry-after+gate5+pollcap 44/44 PG16 (chain to
0036).

## 6. Remaining blockers

1. **B35 controlled-load timing (coordinator)** — dedup-phase
   ratios 1.52–1.63 under VM contention; uncontended integrated
   run required (matrix BLOCKED — the one BLOCKED row).
2. **Four retained regression timing failures** — controlled-load
   integration verification required (§11); the suite is not
   declared unconditionally green.
3. Integrated Step 6 + hosted verification sets (§19–20).

Resolved since the V3.1 report: B53 disposition decided
(experimental research only, §7–8); stale-migration deletions
landed (`c981a814`, `2fbe7437` — remote tree is a runnable
chain); `note_rate_limited` Retry-After policy decided and
implemented (B77, §5).

## 7. B53 proposed reserve formula

```
R_part = 1.25 × (0.5 + 0.1651·S + 0.002378·F + 0.1834·T + 0.03387·P_est)
P_est  = min(T·F / max(1, seed_tokens), 20·F)
node_cap = int(1.5·F) + 100
```

F = frontier-closure fetched-row estimate (retrieval + expansion
+ fetched signatures — later expansion is priced at admission,
not ignored); S = segment postings (≤500); T = touched.
Admission picks the largest grid S whose R_part fits
min(12 s, remaining − subsequent) and whose memory estimate fits
64 MB; mid-segment revalidation raises
`PartitionedComponentTooLarge` past node_cap (segment rolls back,
blocked state recorded, closures protected). Fit: NNLS over 131
segments, CPU basis; coverage 130/131 (99.2%), in-envelope
123/123 worst ratio 0.465. Recommendation recorded (not
implemented): add a reached-node term (per_node 0.0053) to widen
the diverse envelope ~4×. Full derivation:
gate3-phased/ADDENDUM_PARTITION_RESERVE.md.

**Disposition (Uzair Decision 1, 2026-12-10):** the formula and
node-cap implementation are approved as preserved experimental
research only. Permanent adoption is NOT approved;
`partitioned_dedup` stays OFF for beta. The existing approved
default adaptive reserve, structural blocking, bounded backoff,
coverage-limited status and storage reclamation are retained. No
universal oversized-pool liveness is claimed. The reached-node
cost term, quadratic-memory finding, truncated-frontier
limitations and durable component-cursor design are preserved as
future development items. Before any future adoption, require:
wall-clock-based reserve validation; fail-closed handling of
unstable or truncated frontier estimates; deadline and memory
enforcement during expansion, not merely after fetching;
explicit bounds on component-signature memory; exactness and
interruption-safety verification; Track E storage accounting;
integrated and hosted verification. No new architecture phase is
commissioned.

## 8. Supported candidate-pool operating envelope

Diverse pools 25k–100k measured; binding constraint is
single-seed bucket size: F ≤ 3,680 at S=1/T=1/P=0 (vocabulary-
dependent, not a fixed N — a 40k diverse pool already contains a
seed bucket ≥3,628 that blocks its generation explicitly).
50%-multiplicity families (12,540–30,000 component nodes) block.
~2,000-node chain components block (partition CPU ~50 s, RSS
785–809 MB — memory scales with signatures², ~64 MB at ~550
signatures; recorded memory-estimate gap). **Single-posting
test: yes** — one touched posting joining a 5,001-node chain
component blocks at admission in 1.08 s under fitted coefficients
(reserve 12.51 > 12); universal liveness is NOT claimed.
Continuation design for oversized components is documented
(design only, ADDENDUM_PARTITION_RESERVE §6); no partial invalid
partition is ever committed; no serialized snapshots.

Default (non-partitioned) envelope: pools ≤18,298 process under
the approved reserve; above that, explicit oversized blocking
with backoff + coverage limitation.

## 9. Performance measurements

- Approved reserve (default path): worst measured/reserve 0.65;
  full-invocation wall max 4.11 s @10k (honest 15 s deadline);
  S≈230–250 @N=10,000 normal, 18–26 duplicate-dense.
- Dedup V3fix: 13–40× vs legacy; marginal 5.78/7.28/10.04 ms/job
  @140/1,500/10,000; index build 0.00047·N s.
- Convergence: duplicates-10,000 = 580 invocations / 1,487 s
  (overhead fraction 0.51); initial-10,000 = 56 / 133 s.
- WAL: lifecycle 2,635–3,199 B (≤3,200); aggregate 0.94–1.11
  GB/day modelled @9,000 tenants.
- Spacing: 0 transport violations PG16+PG17 post-fix.
- B53 validation: diverse-25k converged 83 invocations, max wall
  5.60 s, max CPU ratio 0.22; no segment >15 s wall or >64 MB
  RSS; 8 wall-basis exceedances under contention (CPU ratios
  0.06–0.39) — wall re-measurement required before activation.
- Sweep pricing: WAL 24.4–38.2 KB/cluster (B61; B54 batched
  sweep 44.9/258.2/659.9 MB @10k/50k/100k).

## 10. Memory and storage measurements

- Finalize incremental memory 33.2 MB (initial-10k) / 28.5 MB
  (duplicates-10k) vs 64 MB target (matched baseline 67 MB).
- Dedup peak 21.26 MB @10,000 (≈2.1 KB/job).
- Limiter storage: `rate_domain` 4.57 MiB @10k tenants; DEP-E-S5
  reservation 9.28 MiB provisional @10k (beta 0.547 MiB).
- Staging: physical peak 6.898 MiB @10k (2,951 jobs displaced);
  B37 global bound peak staged physical 28.297 MiB (≈12,100 jobs
  displaced); lone 100k physical 73.328 MiB (E-R08) — storage-
  aware admission caps lone boards at 340 MiB usable headroom.
- Prefix index: steady 39.3 B/job measured @100k (synthetic;
  ~100 B/job planning bound retained); backfill 80.3 s/100k
  contended, ~435 B/job transient until VACUUM FULL.
- Budgets retained: 400 MiB absolute / 340 MiB usable; 12 s
  reserve ceiling; 15 s budget; 64 MB; S≤500; 0.85 threshold.

## 11. PG16 and PG17 test results

Final candidate B73 `3492041` (FULL_REGRESSION.md): collection
1,854 (1,434 offline + 420 DB, measured directly). Offline
1,434/1,434. DB PG16 418/420, PG17 418/420 — 4 timing failures
solo-passed with mechanisms recorded (loadavg 4.7–7.5 on 1.5
CPUs): PG17 deadline-rejection wall-clock 4.73 s vs 2.5 s; PG17
oversized-pool commit TimeoutError; PG16 restart-burst spacing
0.10 s vs ≥0.8 s; PG16 partitioned-25k bulk-commit TimeoutError
(solo run 2 PASS 26.7 s). Ruff clean; strict mypy clean (65
files); secret scan clean (629 files). Timing suites require
controlled-load re-verification at the integration gate — the
PASS-local verdict carries that caveat explicitly.

**Disposition (Uzair Decision 2, 2026-12-10):** the offline
1,434/1,434 and PG16/PG17 418/420 results are accepted as
evidence of substantial local verification. The full regression
suite is NOT declared unconditionally green. All four failed
executions and the B35 timing requirement are retained for
controlled-load integration verification. No transport-spacing or
quota compliance assertion is weakened.

The restart-spacing failure (0.10 s vs ≥0.8 s) was investigated
as a potential actual pacing violation (B76,
PERF-2026-12-10-14). Instrumented reproduction on disposable
PG16 (transport-level send timestamps + persisted row state)
proved a harness measurement-basis defect: slot gap was exactly
1.000 s and the bucket persisted consumed in every run, failing
or passing, and the second send never preceded its slot; the old
elapsed metric subtracted first-dispatch latency (slot→send lag
+ finish transaction) from the measured spacing. The test now
asserts the invariants directly (persisted `tokens == 0.0`;
`slot2 − slot1 ≥ 0.999`; `send2 ≥ slot2 − 0.05`;
`send2 − slot1 ≥ 0.999`) — strictly stronger than the 0.8 s
elapsed proxy. Verification: fixed test PASS solo and 4/4 under
contention; ratelimit file 20/20 PG16 + 20/20 PG17;
gate5+pollcap 11/11. The remaining three timing failures retain
their recorded mechanisms and require controlled-load
re-verification; hosted spacing re-measurement remains required.

**Matrix classifications vs test failures.** The acceptance
matrix (§15) classifies 46 requirement rows: 31 PASS local /
11 PARTIAL / 1 BLOCKED / 3 NOT MEASURED / 0 FAIL. These are
requirement-row verdicts, not test counts: the 0 FAIL
classification coexists with the four actual regression test
failures above because those failures are recorded inside the
affected rows' evidence and dispositions (timing-class, retained
for controlled-load re-verification), not as requirement
failures. Neither number may be read as the other.

## 12. Complete migration sequence

Provisional allocation (central renumbering at integration):
0025 Track E canonical storage (not in B chain) → 0026 limiter →
0027 enrichment (role-guarded revokes) → 0028 canonical fix →
0029 WAL opt → 0030 staged ingestion → 0031 partitioned-dedup
proto + blocking → 0032 staging bound → 0033 lone reservation
token (guarded FK to E tables) → 0034 poll anchor → 0035
reconcile sweep → 0036 Retry-After quarantine (B77,
provisional). Verified: fresh install, upgrade, downgrade,
re-upgrade, predecessor upgrade, schema/ORM/index/constraint/
trigger/RLS parity, both role orders, PG16+PG17
(gate5/MIGRATION_VERIFICATION.md; B63 matrix; B71 FK re-cycle;
0036 down/up cycle PASS at B77). Remote tree: stale 0033/0034
files deleted (`c981a814`, `2fbe7437`); remote @2fbe7437 is a
runnable chain through 0035; 0036 rides the B75–B78 batch.

## 13. Effective privilege verification

`has_table_privilege` matrix identical under roles-first and
roles-after orders on PG16+PG17: no privileges for
search_reader/search_limiter/anon/authenticated on enrichment,
staged, rate, S-1, job and cluster tables; RLS on B-owned
tables. Guarded REVOKEs (0026-pattern) in 0027/0030 prevent
later-created roles inheriting access. Positive grants come from
the F bootstrap/operator patch, verified functional locally;
integrated verification at Step 6.

## 14. Cross-track dependency status

- **C:** DEP-C-32 locally supported (adaptive sizing contract V3.2
  §2; C aligned, fixed-500 not an approved mode); DEP-C-33
  f=0.20 planning (estimated); segment re-proof at Step 6.
- **D:** §2.6 matrix (20 cells) republished in V3.2 §7; R1–R5
  encodings landed B57; D cross-checks at §7 execution; G6/G7/G8
  close on integrated harness runs; ERR-D-2026-183 open until
  integrated CI.
- **E:** E-R08 B-side complete (S-1 consumption, lock order 1→4,
  cadence refresh, reclamation); E-R10 + canonical-semantics
  confirmations (D-E-37 resident parity, PERF-13 mirror) at
  integration; DEP-E-S5 reservation accepted.
- **F:** SEC-11 local inputs supported; SEC-18 locally verified
  (14.5 s basis; hosted rollback unmeasured); privilege matrix
  delivered; SEC-08 remains a hosted activation blocker (F).
- **Coordinator:** integration preparation handoff accepted
  (Decision 5, §19); Step 6 sequencing (A→B→E landings), central
  migration allocation, S1 guard re-measure (420 DB measured
  here; cumulative re-measure on integrated candidate, never
  summed).

## 15. Versioned contract references

GATE5_CONTRACTS_V3.md **V3.2** (B78 amendment; V3.1 B74
superseded, retained; V3 B70, V2 B59 `30b7a817…`, V1 B56/B57
`e2c78dae…` — superseded, retained). Consumers pin V3.2. §1
limiter (incl. B77 Retry-After quarantine), §2A adaptive sizing,
§2B partitioned (experimental research only, flag OFF, adoption
NOT approved), §3 persistence, §4 dedup (C-3 conflict-freedom;
recall trade-off 530→53 false merges / 0→35 false splits /
recall 1.000→0.735 on synthetic corpus — not production proof),
§5 enrichment, §6 storage admission, §7 §2.6 matrix, §8
invariants (merged lock order, migration allocation), §9
versioning. Acceptance matrix: 46 rows — 31 PASS local /
11 PARTIAL / 1 BLOCKED / 3 NOT MEASURED / 0 FAIL / 0 NOT RUN
classifications (distinct from the four regression test
failures, §11).

## 16. Exact local and remote SHAs

- Candidate: B76 `aba40c6` + B77 `53acebf` merged `fc74cc6` +
  B78 closeout (this reconciliation; SHA in git log). V3.1 final
  candidate: B73 `3492041` (+ B74 packaging).
- Unified candidate: B68 `d7960d77`. Gate 0 pin:
  `e17b5633cc5d720f7e91a4737274c40c62271520`; main
  `58ba693eab9ca00247d7d00be57c3cf749f409ac` (untouched).
- Remote `track-b/gate2-limiter-2026-12-08`: B1–B50 @
  `3bb9c3a7dc182c969b608080d7200c1dfe8cac64`; B51–B62 @
  `734b22b9579f78e09cb8398e5598e19a2e968fb2` (32/32 verified).
  B60–B74 @ `ae287a7a15a7d31e6dc8531d2189e5b7f8f2bfa6` (53/53
  verified); stale-migration deletions c981a814 + 2fbe7437;
  final remote HEAD `2fbe74374f4b26faf20f02a79f96c0ebac798dea`.
- Base divergence: 291 pre-B18 pin-lineage files + remote-only
  LICENSE — milestone preservation, not base replacement;
  coordinator disposition at integration (no blind merge).

## 17. GitHub preservation and blob-verification results

All pushes raw-byte push-files, one card per consolidated batch,
100% verify_tree against frozen manifests: B4-G2 16/16 …
B46–B50 9/9 @3bb9c3a7; B51–B62 32/32 @734b22b9; B60–B74 53/53
@ae287a7a (manifest blob a6bc46d1…). Stale-migration deletions
landed: c981a814 (0033_storage_footprint) + 2fbe7437
(0034_e_s1_contract); verify_tree @2fbe7437: manifest 53/53, both
stale files ABSENT, 0033_lone_reservation_token +
0034_poll_anchor + 0035_reconcile_sweep present — remote tree is
a runnable chain. Final remote HEAD
2fbe74374f4b26faf20f02a79f96c0ebac798dea. B75–B78 (post-push
verification, B76 test fix, B77 quarantine, B78 reconciliation)
are packaged as one consolidated preservation batch
(`PRESERVATION_MANIFEST_B75_B78.txt`, checkpoint §39.78) awaiting
the single push approval in §18 — no micro-push.

## 18. Remaining approval requirements

1. B75–B78 consolidated preservation push — Uzair (single
   push-files card; manifest in checkpoint §39.78). No other
   preservation push or deletion is pending.
2. Step 6 integration sequence + S1 dispatch — coordinator/Uzair.
3. Hosted activation set (migrations 0022–0024 hosted, SEC-08,
   extraction, publication) — separately gated, none authorized
   by this report.
4. Any future B53 adoption — Uzair, only after the §7
   prerequisites are met. Until then flag OFF, §2A sizing
   governs.

## 19. Integrated Step 6 acceptance checklist

Coordinator handoff accepted for integration preparation
(Decision 5). The 291-file base-lineage divergence is retained;
the preservation branch must not be blindly merged. All
permanent problem IDs and original failure evidence remain
preserved. The integration acceptance checklist retains:

- [ ] Full controlled-load regression on PG16 and PG17
      (incl. the four retained timing failures, §11).
- [ ] B35 timing verification under controlled load (§2C.3).
- [ ] Route-aware limiter conformance.
- [ ] Actual transport spacing (incl. restart-spacing
      re-verification, PERF-2026-12-10-14).
- [ ] Cross-system deadlock verification (§1C.7).
- [ ] Full integrated migration chain (central allocation;
      0025 E → B 0026–0036 renumbered; cumulative S1 guard
      re-measured on the integrated candidate — 420 DB B-side
      measured, never summed).
- [ ] Track E canonical retention replacements (D-E-37 resident
      parity, PERF-13 mirror in retention.py, E-R10, reconcile
      cadence alignment; vendored `storage_admission.py`
      replaced).
- [ ] Track C adaptive sizing verification (DEP-C-32 segment
      re-proof on the integrated candidate).
- [ ] Track D PERF and connector conformance harnesses (§7
      matrix M1–M20 incl. live-gzip M4 and route-aware traces
      over 66; PERF G6/G7/G8 incl. conflict-freedom cases;
      Greenhouse closure equivalence re-run).
- [ ] B61 reconciliation sweep sizing within the actual task
      deadline (per-company batch sizing; one-off sweep scheduled
      with WAL/storage priced; not hosted).
- [ ] Final role privileges and SEC-18 timeout verification.
- [ ] Hosted measurement requirements (§20).

## 20. Hosted activation verification checklist

- [ ] Hosted spacing/WAL/storage/pooler re-measurement.
- [ ] Hosted reserve coefficients, p95, memory (incl. native),
      rollback timing (SEC-18 final).
- [ ] Hosted migration application (0022–0024 + B chain at final
      allocation) under separate approval.
- [ ] SEC-08 closure (F) before any hosted activation.
- [ ] Extraction activation + publication approvals (separate).
- [ ] Hosted TTL vs staging duration (PERF-08 remainder);
      drain window/TTL re-measurement.
- [ ] B53 adoption prerequisites (§7) incl. wall-clock reserve
      validation and hosted re-measurement — only if a future
      adoption is pursued and separately approved.

## 21. Continuation and reproduction instructions

Worktree `~/workspace/jobindex-q22/worktrees/track-b-gate5`,
branch `ji-2026-12-08-01-gate5`. Environment: venv
`~/workspace/jobindex-q22/venv/bin/python`, `PYTHONPATH=src`;
unset proxy vars incl. `no_proxy`/`NO_PROXY`; PG binaries
`~/workspace/pg16root/usr/lib/postgresql/16/bin` and
`~/workspace/pg17root/usr/lib/postgresql/17/bin`; run clusters as
`postgres` user; disposable DB name must contain `disposable`;
explicit alembic revisions only (never bare `upgrade head`);
stop clusters and verify 0 DBs remain. Full regression:
`pytest tests --collect-only` (expect 1,854), offline
`pytest tests -m "not db"`, DB suites per FULL_REGRESSION.md
ports 55504/55505 with S1-mirrored grants. Evidence map:
docs/track-b-evidence-2026-12-08/README.md; checkpoint
IMPLEMENTATION_CHECKPOINT.md §39; handoff TRACK_B_HANDOFF.md.
Preservation: github-evidence-cache/verify_tree.py per
PERMISSION_MANAGEMENT.md (reads via call-read-tool only).
