# Gate 3a schema duties — design + verification (F-3B-1/2/3/5)

**Authorization:** Uzair directive 2026-12-09 (VA background-perf +
B adaptive-sizing acceptance; F-3B-1/F-3B-5 mandatory Gate 3a
requirements). **Scope:** disposable spec-schema only
(`s11/design/s11_schema.sql` + `va/schema/va_schema_delta.sql` +
`duties_schema.sql` in this directory). **No migration authored** —
central reservation still pending; this delta is the reserved
migration's schema-duty content, verified ahead of authoring.
Labels: disposable PG16.16 + PG17.12 **measured**; hosted **not
measured**; integrated (Step 6 / Gate 5) re-proof retained.
Dictionary **DO NOT ACTIVATE**; v2 candidate unapproved.

**Result: 56/56 checks PASS on both engines, identical verdict
sets** (`run_duties.py`; `results_pg16.json` / `results_pg17.json`).

## 1. Requirements and design

### R1 (F-3B-1, high) — revoked skills stop serving at revoke commit

**Requirement:** stale-mark handling prevents revoked skills
remaining eligible for serving while recomputation is pending; the
serving predicate excludes stale-marked/revoked influence
immediately at the mutation's commit, before any recompute.

**Design (schema-enforced, not worker-dependent):** triggers
stale-mark every affected job **in the mutation transaction**:

| Mutation | Trigger | Effect |
|---|---|---|
| `skill_approval_record` INSERT (approve or revoke) | `trg_skill_approval_stale_mark` | stale-mark all jobs with occurrences from `source_key` |
| `publication_approval_record` INSERT | `trg_publication_approval_stale_mark` | same (two-key AND) |
| `source.skill_permission_basis` UPDATE | `trg_source_permission_stale_mark` | same (M23, either direction) |
| `job_occurrence` INSERT / eligibility-affecting UPDATE / DELETE | `trg_occurrence_stale_mark_*` | stale-mark owning job (both jobs on repoint) |
| `job.description_hash` UPDATE | `trg_job_hash_stale_mark` | self stale-mark |
| dictionary flip to `active` | `trg_dict_flip_stale_mark` | stale-mark jobs materialized under another version |

Stale-mark = `skill_provenance_state='stale'`,
`skill_match_eligible=false`, `skill_provenance_epoch+1`, jobs
locked in id order (frozen M17 lock order). `match_eligible_job`
already excludes non-`current` jobs, so exclusion is effective at
the mutation's commit with no recompute in between. Grant also
stale-marks: a `current` materialization computed under the old
fold is no longer authoritative either way.

### R2 (F-3B-5, high) — stale-mark advances the provenance epoch

**Requirement:** stale-mark transitions advance
`skill_provenance_epoch` so outdated recomputation cannot
reintroduce revoked or purged skills (epoch CAS on recompute
write-back; stale-epoch results discarded).

**Design:** three schema mechanisms, so the property holds even
for writers that ignore the contract:

1. Every stale-mark path above increments the epoch.
2. `trg_job_epoch_guard` (BEFORE UPDATE on `job`): epoch never
   decreases; a `current`→`stale` transition without a bump is
   auto-bumped (naive stale-mark cannot leave the CAS token
   unchanged — F-3B-5's measured reintroduction path is closed at
   schema level); a transition into `current` must set
   epoch = OLD+1 exactly.
3. Recompute write-back goes through
   `skill_recompute_write(job, expected_epoch, …)` (SECURITY
   DEFINER): CAS `WHERE skill_provenance_epoch = expected_epoch`;
   0 rows = fenced out, fail closed. Any intervening stale-mark
   (revoke, purge, flip, lifecycle) moves the epoch and fences
   every in-flight writer holding the old token.

### F-3B-2 (medium) — dict-currency serving predicate

`match_eligible_job` now requires
`skill_dict_version = (active dictionary version)`. Serving fails
closed across a bump even before recompute, and even against a
forced-`current` row under the old version (D6). The flip trigger
additionally stale-marks, fencing pinned recomputes; the definer
write rejects a stale pin (0 rows). The partial GIN predicate
remains a subset of the view predicate, preserving index
usability.

### F-3B-3 (medium) — worker/reader role separation

- `skill_worker` (new): SELECT on evidence/folds/basis/registries
  (+ RLS SELECT policies — grants alone return zero rows under
  RLS, measured in D10's first run and fixed); column-level UPDATE
  on occurrence extraction columns only; **no direct UPDATE on
  `job`** — materialization only via `skill_recompute_write` /
  `skill_recompute_fail` (definer, EXECUTE-only, PUBLIC revoked).
- `search_reader` surface re-asserted **after** VA objects exist:
  decode view, occurrences, approval records, stale-mark and
  write functions all denied (D10); serving view readable.
- Residual trust boundary (unchanged, documented): the schema
  owner can still force flags; owner is the migration/admin
  identity, outside the worker/reader threat model. Worker and
  reader cannot.

## 2. Verification matrix (all measured, both engines)

| Case | Requirement | Result |
|---|---|---|
| D1 bare revoke (approval INSERT only) | R1+R2 | Job stale + excluded + epoch+1 at commit; recompute → `{}` (5/5) |
| D2 publication revoke / grant / basis change | R1 | Each stale-marks in-tx; grant restores only via recompute (6/6) |
| D3 outdated recompute CAS | R2 | Pre-revoke worker fenced (0 rows), no reintroduction; retry converges (3/3) |
| D4 naive stale-mark (no bump in statement) | R2 | Trigger auto-bumps; F-3B-5 path closed (1/1) |
| D5 epoch guard probes | R2 | Decrease and non-+1 current-write rejected; state untouched (3/3) |
| D6 dictionary flip mid-flight | F-3B-2, R2 | Flip stale-marks + view excludes; forced-current v11 excluded; stale pin fenced; v12 recompute serves `{1,3}` (5/5) |
| D7 interrupted transactions | R1+R2 | Rolled-back revoke: fold/state/epoch unchanged; rolled-back recompute: prior materialization intact; aborted tx: no partial stale-mark (4/4) |
| D8 stale-worker retry storm (×5) | R2 | Always fenced; revoked skills never served; fresh recompute converges (2/2) |
| D9 revoke racing locked recompute + readers | R1+R2 | Trigger blocks on job lock; reader pre-commit sees prior state (snapshot semantics); after revoke commit no serving window; post-race recompute clean (5/5) |
| D10 role separation | F-3B-3 | Worker definer path works; 5 direct-write probes denied; wrong-epoch fenced; reader 4 probes denied, view readable (12/12) |
| D11 occurrence/hash lifecycle | R1 | Close/insert/hash-change stale-mark in-tx; recompute unions correct (7/7) |
| D12 M23 purge vs lock-free pre-purge worker | R1+R2 | Excluded at withdrawal commit; pre-purge CAS fenced by trigger bump; post-purge `{}` + enc NULL (3/3) |

Concurrency coverage as directed: concurrent reads (D9),
revocation racing recompute (D3, D9, D12), dictionary change
mid-flight (D6), interrupted transactions (D7), stale-worker
retries (D3, D8). Interleavings are deterministic two-connection
barriers; lock waits measured by task non-completion.

**Snapshot-semantics note (honest boundary):** a reader whose
transaction snapshot predates the revoke commit can still see the
pre-revoke serving state until its snapshot refreshes (D9,
measured). R1's guarantee is at the serving predicate: every
read at or after the revoke commit excludes revoked influence.
In-flight snapshot reads are bounded by transaction lifetime;
Gate 3c serving must use short read transactions (worker
contract, `GATE3C_WORKER_CONTRACT.md`).

## 3. M24 41-ID mapping — changes from §18

Overall M24 is **not** declared PASS. Entries move only where
this evidence genuinely changes the basis; all PARTIAL/NOT-RUN
reasons from §18 are preserved unless stated.

| ID | §18 | Now | Reason |
|---|---|---|---|
| P2 Revoke vs match reads | PARTIAL | **PASS** (spec-schema level) | F-3B-1 closed by schema: bare revoke excludes at commit (D1, D9, D12) without worker cooperation. Integrated worker re-proof retained at Gate 3c/5 |
| P4 Dictionary bump during batch | PARTIAL | PARTIAL (reason narrowed) | Dict-currency half now schema-enforced (F-3B-2 closed: predicate + flip stale-mark + pin fence, D6). Batch-scale row versioning remains worker duty (Gate 3c) |
| P12 M23 withdrawal mid-flight | PASS | PASS (strengthened) | F-3B-5 closed at schema level: trigger bump fences lock-free pre-purge CAS (D12); §18 PASS rested on the worker contract |
| R1 Reader non-bypass | PASS | PASS (strengthened) | F-3B-3 closed at spec level: worker/reader roles + definer-only write path (D10); owner-forced flag remains owner-trust boundary |
| P1, P3, P5–P11, E1–E8, C5, C6, X1, X2, R2, R3 | as §18 | unchanged | No new evidence in this run; §18 reasons stand |
| S1, S6, C1–C4, C7, C8, X3, X4 | NOT-RUN | NOT-RUN (unchanged) | Migration / serving stack / Gate 5 prerequisites unchanged |

**Counts:** PASS 18 · PASS-PRIOR 2 · PARTIAL 11 · NOT-RUN 10 ·
total 41. (P2 PARTIAL→PASS is the only count change.)

**Findings disposition:** F-3B-1 **closed** (schema triggers,
D1/D9/D12) · F-3B-5 **closed** (epoch guard + CAS, D3/D4/D8/D12)
· F-3B-2 **closed** (currency predicate, D6) · F-3B-3 **closed
at spec level** (roles + definer path, D10; migration must create
the same roles/grants and re-assert reader surface post-VA) ·
F-3B-4 open as Gate 3c worker contract (lock order + CAS now
also schema-supported; contract in `GATE3C_WORKER_CONTRACT.md`) ·
F-3B-6 open (fencing predicate frozen in worker contract;
generation column remains a reserved-migration option).

## 4. Reserved-migration duties carried forward

1. Create the triggers/functions/roles/grants of
   `duties_schema.sql` in the reserved migration (R-a/R-b split
   per reservation package); re-run this harness against the
   migrated schema (Gate 3b integrated re-proof).
2. Stale-mark trigger cost: approval/basis mutations lock affected
   job rows in id order — at corpus scale this is a bounded
   fan-out per source; measure at Gate 5 with realized source
   sizes (not measured here; spec-scale only).
3. `skill_stale_mark_source` matches on
   `platform_key || '-' || tenant_key = source_key` (harness
   convention from §18, Gate 3c confirmation retained).
4. Serving read transactions must be short (snapshot-semantics
   note §2); cursor/epoch interplay re-proven integrated (E2/C5
   remainders unchanged).

## Reproduction

```
~/workspace/jobindex-q22/venv/bin/python run_duties.py            # both engines
~/workspace/jobindex-q22/venv/bin/python run_duties.py --engine 16
```

Scratch: `~/workspace/jobindex-q22/gate3a-duties-scratch/`
(clusters stopped after run). Gate 5 repeats the full matrix
integrated; F re-runs M22 behaviours at activation (QF-11(b)).
