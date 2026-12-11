# Track C candidate-prep report — vs E candidate @78f52bdb

**Date:** 2026-12-11. **Prompt:** JI-PROMPT-2026-12-10 parallel directive.
**C worktree:** `track-c/final-candprep` @b69a7c1. **Labels:** local
disposable measured unless stated; hosted not measured; no heavy
benchmarks run (perf agent owns scale tests).

## 1. Candidate inventory

**Identity (verified):** remote `78f52bdbdab316cf4689c7ebcb887c99a5bffb06`
is the head of branch `integration-candidate-2026-12-10`
(`list_commits` read-back, 2026-12-11); message "S1 package pinned to
preserved head cb674a54" matches local candidate tree
`~/workspace/jobindex-q22/repo-integration-candidate` @5f93b86
(clean tree). Snapshot ancestry differs by design; contents are the
preserved candidate (1616/1616 blobs at e26c5206 + checkpoint §65
batches). The SHA does not exist in any local clone — expected for
snapshot preservation.

**Content present:** B (limiter/scheduler, staged ingestion, dedup),
E (storage retention, admission, change-event diet), D (80 connector
modules incl. Wave 1a coverage), F (publication policy/recording,
privilege hardening, scheduler secret), C (32 skill modules:
dictionary, extraction, matching, approval fold). 223 test files.

**Migration chain (44 explicit revisions, 0018 retained as retired
terminal, never applied):**

```
0001..0024 (base, head 0024_s7_coverage)
0025_storage_retention            E
0026_fetch_run_deferred_overflow  E
0027_limiter .. 0036_reconcile_sweep   B (10: limiter, enrichment,
  cluster_canonical_fix, limiter_wal_opt, staged_ingestion,
  partitioned_dedup_proto, staging_bound, lone_reservation_token,
  poll_anchor, reconcile_sweep)
0037_change_event_index_diet      E
0038_wave1a_coverage              D
0039_f06_mf2_privilege_hardening, 0040_f06_mf4_operational_roles,
0041_scheduler_secret, 0042_f06_mf1_publication_policy   F (head)
0043_c_skill_dictionary, 0044_c_skill_evidence,
0045_c_epoch_suspect_atomicity    C (chain head)
```

**Allocation deviation (decision record):** the directive's assumed
allocation (B 0027–0035 → E 0036 → D 0037 → F 0038–0041 → C
0042–0043) is **superseded by the candidate's actual allocation**:
E took two slots (0025+0026), B ten (0027–0036), E diet 0037, D 0038,
F 0039–0042, **C 0043–0045**. C's third migration (epoch/suspect
atomicity, authored after the two-slot reservation) is allocated
0045 in the candidate. **No 0044 blocker exists**: 0044 is C's
evidence migration; all three C slots are allocated and populated.
Coordinator action: ratify the actual allocation in the registry
(the candidate already embodies it; nothing to renumber at landing
beyond what §2 records).

## 2. Renumber dry-run

The candidate already carries C renumbered (0033→0043, 0034→0044,
0035→0045, `down_revision` rewired onto `0042_f06_mf1_publication_policy`).
Dry-run therefore verifies equivalence rather than proposing a new
renumber: scratch B regenerates the three C files from the C
worktree by pure renumbering; scratch A is the candidate chain
as-is; both run the full explicit-revision chain on disposable
PG16 (:55601) + PG17 (:55602) — `run_candidate_chain.py`.

**Candidate-side delta beyond renumbering (found, must be kept):**
candidate C files add `REVOKE ALL ON FUNCTION … FROM PUBLIC` for
all C functions (6 in 0043, 9 in 0044, 1 in 0045) and a
shared-cluster-safe `skill_worker` role-drop guard in 0043's
downgrade. These are hardening the C worktree files lack; the
landing patch (§2.1) includes them, flagged candidate-originated
for coordinator ratification (C accepts: they close the
SECURITY-DEFINER/PUBLIC-EXECUTE exposure the supabase skill's
checklist prohibits; no behaviour change).

**Results (measured, `chain_results_pg16.json` / `chain_results_pg17.json`):**

| Engine | A upgrade (44 explicit steps, applied-set asserted each step) | B upgrade to 0045 | Structural parity A/B | ACL parity A/B | A downgrade→0042→re-upgrade parity |
|---|---|---|---|---|---|
| PG16 | PASS | PASS | **0-diff** | DIFF = candidate REVOKE hardening only | **0-diff** |
| PG17 | PASS | PASS | **0-diff** | DIFF = candidate REVOKE hardening only | **0-diff** |

Structural parity covers tables, columns+defaults, constraints,
indexes, functions (identity args + security-definer flag + body
hash), triggers (incl. `tgenabled`), views, sequences. The pure
renumber (B) is therefore schema-equivalent to the candidate (A);
the only delta is the candidate's REVOKE hardening, which the
landing patch retains.

### 2.1 Landing patch

`renumber-patch/0043_c_skill_dictionary.py.patch`,
`0044_c_skill_evidence.py.patch`,
`0045_c_epoch_suspect_atomicity.py.patch` — unified diffs from the
C worktree files to the candidate files (renumber + hardening).
Coordinator application at landing: replace C's three migration
files with the candidate versions (byte-identical to what the
candidate already runs); delete the 0033/0034/0035 filenames. No
other C file references the old revision ids except docstrings
inside the three files themselves (covered by the patch) and
harness constants in `gate3a-authoring/run_chain.py` +
`gate5-int/run_gate5int.py`, which are superseded by the
candidate-wired harnesses in this directory.

## 3. X1–X14 real-path re-proof readiness

Wiring: `run_gate3c_candidate.py` (copy of `gate3c/run_gate3c.py`
with three documented changes: candidate assemble/chain/ports via
`run_candidate_chain.build_trees()`, `JOBINDEX_GATE3C_SRC` →
candidate `src`, SCALE pools 1000/5000 skipped — perf agent owns
scale tests). Triggers-enabled + `session_replication_role=origin`
assertions (X0) unchanged; real `ingest_listing` /
`persist_greenhouse_posts` paths unchanged.

**Light pass executed** (`gate3c_candidate_results_pg16.json`,
`gate3c_candidate_results_pg17.json`): **36/38 PASS on both
engines.** The full X1–X14 real-path set passes on the candidate:
X0 (triggers enabled, no suppression), X5/X8 bulk close, X6
merge-loser, X7 reopen, X10 race, X11 clamp, X12 rollback, X13
epoch exactly +1, X14 mixed-order — DEP-E-I7 seam re-proof holds
on the candidate persistence path. All G-duties, SEG convergence
and VA checks pass. SCALE pools (1000/5000) not run — perf agent.

**Two FAILs, root-caused (probe: `probe_recompute.py`):**

1. `G1-result-counters` (extracted=3, recomputed=1; assembled
   chain: 40/40 with recomputed≥2).
2. `GH-extract-recompute` (extraction success, ids
   [1326, 1967, 5534] present, job not current/eligible).

Root cause (measured): candidate dedup partition leaves
**singleton jobs clusterless** (`cluster_id=None`,
`is_canonical=False`). Probe state after G1 ingest: g1a merged
into canonical `ebd6451a` (the G6 job — correct dedup), but g1b
(Platform Engineer) and g1c (Office Manager), both singletons,
remain `skill_provenance_state=stale`, `skill_match_eligible=False`
— and stay so after a refresh ingest (extracted=0, recomputed=0).
Inline persist-path recompute fires only for canonical-assigned
jobs, so singletons are never recomputed inline; only the segment
worker eventually drains them (SEG checks pass). The GH job is
likewise merged into `ebd6451a` (correct X6 semantics; the
harness reads `job_of`, not `canonical_of` — that half is
harness-shape), but the singleton half is a **real candidate
defect against the Gate 3c contract**: a singleton job is its own
canonical and must be recomputed on persist, else match
eligibility lags until a segment run, against the few-second
freshness objective. On the pre-candidate assembled chain
singletons received clusters and recomputed inline (40/40).

**Owner:** candidate dedup partition (B lineage,
`_partition_and_apply`/`_apply_partition` in
`src/jobindex/db/ingestion.py`; the skip-unchanged write
reduction @2f9bbbd is adjacent but the singleton-cluster
omission is the defect). **C does not adapt the harness to mask
it.** Fix options for the coordinator: (a) partition assigns
singleton clusters (canonical=self) as pre-candidate; or (b)
inline recompute treats clusterless open jobs as self-canonical.
Either restores G1/GH; C re-runs this harness unchanged to
confirm.

**Disposition (2026-12-11, B-CAND-01 fix, route (b) C-side):**
implemented in C-owned code only; B/E dedup partition and
storage-admission untouched. A clusterless job with no merge
evidence is its own singleton cluster for recompute firing and
eligibility (`is_singleton_self_canonical`: `cluster_id IS NULL
AND merged_into_job_id IS NULL`; a known duplicate loser always
carries `merged_into_job_id` + a cluster per
`ck_job_merged_requires_cluster`, so it never qualifies;
two-key + M23 + live-occurrence derivation unchanged in
`skill_derive_eligible_union`, whose `o.job_id = p_job_id`
branch already covers clusterless jobs and widens to cluster
members on promotion with set semantics — no double-count).
Seams changed: worker servable mirror + segment pool
(`skills/worker.py`), generic + Greenhouse Gate 3c firing
(GH now maps touched losers to their cluster canonical),
matching `_ELIGIBLE`, ORM constraint/index parity, and
migration `0036_c_singleton_self_canonical` (candidate 0046:
eligible CHECK, same-row seam trigger widened to
`cluster_id`/`merged_into_job_id` so promotion-to-loser
clears eligibility in-tx even when the write omits
`is_canonical`, definer servable clamp, `match_eligible_job`
view, C skill indexes). Verification (local disposable,
candidate overlay via `apply_singleton_overlay.py`, reverted
after): chain 45 steps PG16+PG17 PASS, structural parity
0-diff, downgrade→0042→re-upgrade cycle parity 0-diff;
singleton scenarios `test_singleton_recompute.py` 14/14
(singleton eligible + refresh-fresh, loser never eligible
incl. CHECK rejection, promotion union/no-double-count,
loser-transition seam epoch+1); probe: g1b/g1c `current` +
eligible after ingest and refresh, G1 counters
extracted=3 recomputed=3; candidate harness **unchanged**:
37/38 both engines — `G1-result-counters` PASS, sole FAIL
`GH-extract-recompute` on its `job_of` reading (the GH job is
a correct X6 merge loser and must stay ineligible; its
canonical is `current`/eligible with GH ids [1326, 1967,
5534] in union, probe-measured). With the §6-planned
harness-shape correction (`canonical_of`, applied only after
the fix landed): **38/38 both engines**. Assembled-chain
gate3c regression 40/40 both engines; sec PG battery 21/21
on candidate+0046 PG16; offline skills suite 476 passed.
**B-side remainder for D-CAND-03:** none for recompute/
eligibility. Two non-C remainders stand: (1) search serving
still requires `is_canonical` (B/E search indexes/predicates
unchanged by design) — clusterless singletons are
match-eligible but not search-visible until B assigns
singleton clusters (route (a)) or search adopts the
self-canonical predicate; (2) the partition still clears
`is_canonical` on singleton-group members — harmless under
route (b), recorded for B awareness.

## 4. DEP-E-I7 coordination

`DEP_E_I7_COORDINATION_NOTE.md` — patch-ready for the parent to
send to E: C runs the real-path X-set + schema seam cases; E runs
candidate-path seam re-proof (retention/eviction writes vs
`ck_job_skill_eligible_implies_canonical_open`) and supplies G5
realized-density inputs; shared harness path and JSON
result-exchange format specified; closure = both sides PASS
PG16+PG17 at the same candidate SHA.

## 5. Gate 5 final-acceptance cells to re-run on the candidate

| Cell | What | Command (candidate-wired) | Notes |
|---|---|---|---|
| M24 spot set | Gate 3b duties spot re-proof at candidate head (stale-mark excludes revoked skills at commit; epoch CAS fences) | `venv/bin/python candidate-prep/run_gate3c_candidate.py --engine both` (G-section checks) + `m24-3b-full/run_full.py` re-pointed at candidate chain | Full M24 matrix already 41/41 at assembled-chain scope; candidate re-run is the spot set only |
| X3 | Production-shaped convergence (shared 20/run budget, fairness, restricted fail-closed→grant, deadline deferral) | `gate5-int/run_gate5int.py` with `assemble35` replaced by `run_candidate_chain.build_trees()` (same monkeypatch pattern) | X3-09 segment sizing consumes B V3.1 `choose_segment_size` from candidate src |
| X4 | Integrated admission conformance | same harness, X4 section | Requires B limiter at candidate head (0036) — present |
| Storage realized-density slot | C storage cell consumes E's realized B/job + diet numbers | E supplies (see §4); C records into Gate 5 storage cell, no C measurement | Slot held open until E's candidate G5 numbers land; perf agent's scale results feed the same cell |
| RM-C-G5I-03 controlled-load slot | Controlled-load re-verification (B35-adjacent timing discipline) | perf agent's controlled-load harness; C consumes verdict | Not run here (heavy-benchmark exclusion); C cell stays `NOT MEASURED` until perf results arrive |

## 6. Outcomes / blockers / decisions

**Outcomes**
- Candidate identity verified: remote @78f52bdb == local
  candidate tree @5f93b86; chain head `0045_c_epoch_suspect_atomicity`;
  B/E/D/F/C content all present.
- Renumber dry-run PASS PG16+PG17: 44-step explicit chain,
  structural parity 0-diff (pure renumber ≡ candidate), cycle
  parity 0-diff. Landing patch ready in `renumber-patch/`.
- X1–X14 DEP-E-I7 real-path re-proof PASS on candidate (both
  engines); light pass 36/38.

**Blockers**
- **B-CAND-01: FIXED C-side (route (b)), 2026-12-11** — see
  §3 disposition. Unchanged harness 37/38 (GH `job_of`
  harness-shape only; canonical current/eligible);
  38/38 with the planned `canonical_of` correction. No
  B-side remainder for recompute/eligibility; search
  visibility of clusterless singletons remains a B/E
  remainder (route (a) or search predicate adoption).
- Storage realized-density + RM-C-G5I-03 cells: inputs pending
  from E/perf agent (slots defined in §5; C cells NOT MEASURED
  until then — not blockers on C).

**Decisions for coordinator/Uzair**
- D-CAND-01: ratify actual allocation C 0043–0045 (supersedes
  proposed 0042–0043; no 0044 blocker — candidate embodies it).
- D-CAND-02: ratify candidate REVOKE/role-guard hardening in
  C's three migrations (C accepts; included in landing patch).
- D-CAND-03: B-CAND-01 fix route — **(b) implemented and
  verified C-side** (see §3 disposition). Remaining
  coordinator/B decision: search visibility for clusterless
  singletons (route (a) singleton clusters, or search
  adopts the self-canonical predicate); C recompute/
  eligibility needs nothing further from B.
