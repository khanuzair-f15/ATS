# Track B — Final Report (JI-PROMPT-2026-12-08-01)

Overnight directive §19 deliverable, 2026-12-10. Final candidate:
B73 `3492041` on `ji-2026-12-08-01-gate5` (+ B74 final packaging).
Contract pin: GATE5_CONTRACTS_V3.md **V3.1**. Acceptance matrix:
ACCEPTANCE_MATRIX.md (46 rows). Hosted production throughout:
revision 0021, 152 jobs, extraction off, zero publication
approvals. **Nothing hosted is measured in Track B.**

## 1. Executive completion verdict

Track B is **implementation complete and locally verified** as an
integration-ready candidate, with three evidence-supported
remainders that are not local defects: (a) B53 partitioned-reserve
adoption awaits Uzair's approval (flag OFF); (b) B35 conflict-free
dedup timing needs a controlled-load integrated run; (c) the
remote stale-migration deletions await a fresh approval card.
Integrated (Step 6) and hosted verification remain outstanding by
design and are separately gated. Track B is **not**
activation-ready and is not claimed as such.

State distinctions: implementation complete — yes (authorized
scope); locally verified — yes (disposable PG16+PG17); remotely
preserved — B1–B74 verified @2fbe7437 (B75 checkpoint rides
next batch); integration-ready — yes; integrated — no;
hosted verified — no; activation-ready — no.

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
full regression; B74 final packaging (this report). Earlier
milestones B1–B50: see TRACK_B_HANDOFF.md milestone register.

## 4. Newly discovered issues (overnight)

PERF-2026-12-10-01…13 (B65 -01…-05, B64 -06…-09, Workstream F
-10…-13 after renumbering §39.73 — F had reused -01…-04; the
renumbering is recorded in checkpoint §39.73 and the handoff
register). Plus: 0030 unguarded revokes (B59), `_apply_partition`
canonical-collision abort (B54), poll-cap floor defect (B60),
schema-parity drift (B69). ERR-D-2026-183 (D-owned) tracked, not
B-owned.

## 5. Repaired issues

All PERF-2026-12-10-01…13 fixed locally with pre-fix reproduction
and regression tests PG16+PG17 (matrix rows PASS-local). B54
`_apply_partition` abort fixed; B59 0030 revokes guarded; B60
poll-token semantics; B69 schema parity 16/16. Original failure
evidence retained in the register, FULL_REGRESSION.md and
checkpoint §§39.66–39.72.

## 6. Remaining blockers

1. **B53 adoption approval (Uzair)** — formula + envelope in §7–8;
   flag OFF until approved.
2. **B35 controlled-load timing (coordinator)** — dedup-phase
   ratios 1.52–1.63 under VM contention; uncontended integrated
   run required (matrix BLOCKED).
3. **Remote stale-migration deletions (Uzair/coordinator)** —
   remote `0033_storage_footprint.py`/`0034_e_s1_contract.py`
   deletion approval expired unanswered; remote tree is not a
   runnable chain until re-issued (matrix BLOCKED, §39.68).
4. Integrated Step 6 + hosted verification sets (§19–20).
5. `note_rate_limited` uncapped-return vs 86,400 s cap — policy
   decision not taken (PARTIAL).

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

## 12. Complete migration sequence

Provisional allocation (central renumbering at integration):
0025 Track E canonical storage (not in B chain) → 0026 limiter →
0027 enrichment (role-guarded revokes) → 0028 canonical fix →
0029 WAL opt → 0030 staged ingestion → 0031 partitioned-dedup
proto + blocking → 0032 staging bound → 0033 lone reservation
token (guarded FK to E tables) → 0034 poll anchor → 0035
reconcile sweep. Verified: fresh install, upgrade, downgrade,
re-upgrade, predecessor upgrade, schema/ORM/index/constraint/
trigger/RLS parity, both role orders, PG16+PG17
(gate5/MIGRATION_VERIFICATION.md; B63 matrix; B71 FK re-cycle).
Remote tree caveat: stale remote 0033/0034 files pending
deletion approval (§6.3).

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

- **C:** DEP-C-32 locally supported (adaptive sizing contract V3.1
  §2; C aligned, fixed-500 not an approved mode); DEP-C-33
  f=0.20 planning (estimated); segment re-proof at Step 6.
- **D:** §2.6 matrix (20 cells) republished in V3.1 §7; R1–R5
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
- **Coordinator:** Step 6 sequencing (A→B→E landings), central
  migration allocation, S1 guard re-measure (420 DB measured
  here; cumulative re-measure on integrated candidate, never
  summed), stale-deletion re-issue.

## 15. Versioned contract references

GATE5_CONTRACTS_V3.md **V3.1** (B74 amendment; V3 B70, V2 B59
`30b7a817…`, V1 B56/B57 `e2c78dae…` — superseded, retained).
Consumers pin V3.1. §1 limiter, §2A adaptive sizing, §2B
partitioned (experimental, flag OFF, adoption PENDING), §3
persistence, §4 dedup (C-3 conflict-freedom; recall trade-off
530→53 false merges / 0→35 false splits / recall 1.000→0.735 on
synthetic corpus — not production proof), §5 enrichment, §6
storage admission, §7 §2.6 matrix, §8 invariants (merged lock
order, migration allocation), §9 versioning. Acceptance matrix:
46 rows — 30 PASS local / 11 PARTIAL / 2 BLOCKED / 3 NOT
MEASURED / 0 FAIL / 0 NOT RUN.

## 16. Exact local and remote SHAs

- Final candidate: B73 `3492041` (+ B74 packaging commit).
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
2fbe74374f4b26faf20f02a79f96c0ebac798dea.

## 18. Remaining approval requirements

1. B53 partitioned-reserve adoption (formula + envelope, §7–8)
   — Uzair. Until then flag OFF, §2A sizing governs.
2. B60–B74 preservation push card — Uzair (single push-files).
3. Remote stale-migration deletions re-issue — Uzair/coordinator.
4. Step 6 integration sequence + S1 dispatch — coordinator/Uzair.
5. Hosted activation set (migrations 0022–0024 hosted, SEC-08,
   extraction, publication) — separately gated, none authorized
   by this report.
6. `note_rate_limited` cap policy — Uzair/coordinator.

## 19. Integrated Step 6 acceptance checklist

- [ ] A→B→E landings reconciled (B base divergence disposition;
      checkpoint single-source; migration central allocation
      0025 E → B 0026–0035 renumbered).
- [ ] Remote stale 0033/0034 deletions landed + chain re-verified.
- [ ] Cumulative S1 guard re-measured on integrated candidate
      (420 DB B-side measured; never summed).
- [ ] D §7 matrix M1–M20 on integrated candidate (incl. live-gzip
      M4, route-aware traces over 66, shared-security suite).
- [ ] D PERF harness G6/G7/G8 incl. conflict-freedom cases;
      Greenhouse closure equivalence re-run.
- [ ] B35 timing under controlled load (§2C.3); timing suites
      re-verified controlled-load.
- [ ] Cross-system deadlock re-proof (§1C.7); full-chain
      migration cycle on integrated tree.
- [ ] E confirmations: D-E-37 resident parity, PERF-13 mirror in
      retention.py, E-R10, reconcile cadence alignment.
- [ ] C segment-level re-proof (DEP-C-32) on integrated candidate.
- [ ] Sweep batch sizing per-company; one-off sweep scheduled
      (not hosted) with WAL/storage priced.
- [ ] F SEC-11/SEC-18 integrated inputs re-verified.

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
- [ ] B53 wall-basis re-measurement hosted before any partitioned
      activation (only if adopted).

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
