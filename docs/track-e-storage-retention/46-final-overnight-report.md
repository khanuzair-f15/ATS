# 46 — Final overnight report (JI-TRACK-E-2026-12-10 §20)

Session: overnight execution 2026-12-10 (directive JI-TRACK-E-2026-12-10).
Scope executed: E1 preservation/recovery, E2 change-event optimization,
plus two cross-track defect mirrors (§59, §60). E3/E4/E5/E8 integrated
workstreams did not run: the integration candidate is paused on an
execution-risk flag from worktree creation and needs Uzair's explicit
go-ahead (blocker F1). Every number below carries one evidence label —
pass / fail / partial / estimated / not measured / blocked — and its
environment. Hosted (Supabase/Vercel) was not touched and is **not
measured** throughout: hosted remains revision 0021, 152 jobs,
extraction off, zero publication approvals; `main` `58ba693e…` and
`final-backend-integration` `e17b5633…` unchanged.

## A. Implementation

| Item | Commits (local, branch `ji-2026-12-08-02-storage-retention`) | Status |
|---|---|---|
| E1 preservation: push #11 (§§55–57) landed; push #12 evidence package prepared (card expired); push #13 consolidated + refreshed (file 47) | `ba03adb`; `b3d4621`, `13f9360`; refresh §61 | pass (push #11 landed/verified); push #13 prepared, not pushed |
| E2 change-event optimization (§58, D-E-36): consumer audit; policy comparison measured; lossless migration `0027_change_event_index_diet` (partial idempotency unique indexes, drop `change_event_run`) | `380f74f`, `757e507`, `3d4e8d9` | pass (disposable PG16+PG17) |
| E-R11 fix: generic ingestion emits normalized-field change_events at Greenhouse parity | `109fbf8` | pass (disposable PG16+PG17) |
| §59 resident semantics (D-E-37): staging bytes excluded from resident at measurement source; legacy fail-closed | `eac8a8a`, `ae995a1`, `87c6a9c` | pass (disposable PG16+PG17) |
| §60 SUSET mirror (D-E-38): four `SET LOCAL deadlock_timeout` sites removed; `40P01` classified with timeouts | `b1c25d3`, `e174df8`, `88976cc` | pass (disposable PG16+PG17, non-superuser role) |
| Records: files 42, 44, 45, 46, 47; checkpoint §§58–61; decision register D-E-36/37/38; E-R10 inputs in file 25 §6.5 | as above + §61 | pass |

Not implemented (out of overnight authorization or blocked): any
destructive/hybrid change-event history policy (decision packets only,
file 42); integration candidate assembly; G5 constant freeze.

## B. Verification

All verification is **disposable-database** evidence (PG16.16 / PG17.12,
fresh databases, explicit-revision migrations). Integrated and hosted
verification: **not measured**.

- **Test collection (E-only scope, `PYTHONPATH=$PWD:$PWD/src`):**
  407 at §58 → 409 at §59 → **412 at §60** (measured). Final integrated
  collection: not measured (Phase 5 re-measures; counts never summed).
- **§58 (E2):** identical 104,242-event corpora both engines;
  275.1 vs 313.1 B/event maintained (−12.1%, measured); reconstruction
  100%/100% both engines (pass); 0027 upgrade/downgrade/re-upgrade pass
  both engines; idempotency + status-double-transition tests pass;
  generic suite 14/14 PG16; affected suites PG16 47/48, PG17 P2 10/11
  + solo re-pass. The one failure
  (`test_evicts_past_horizon_and_writes_tombstone`) is a pre-existing
  timing flake, root-caused (1-row first batch seeds EWMA = batch
  duration under load 19–24; predicted next batch exceeds 20 s budget),
  reproduced identically at baseline `ba03adb` under the same load and
  passing at low load — recorded, assertion untouched; S1 remains
  timing authority (partial for timing acceptance).
- **§59:** units 27/27; PG16 lone 10/10 (incl. 60k→100k no-wedge growth
  revalidation, real-staging refresh/reconcile absorb); PG17
  lone+safeguards+admission+reconciliation 29/29; PG16 affected 64/64;
  Ruff/Mypy clean (pass, disposable).
- **§60:** new non-superuser suite 3/3 PG16 + 3/3 PG17 (SUSET 42501
  block proven; all E paths execute clean; forced 40P01 classified;
  contention defers with zero reservation rows); affected PG16 68/68,
  PG17 spot 24/24; Ruff/Mypy clean (pass, disposable).
- **E-R01 reservation coverage (pre-overnight basis, unchanged):**
  PG17 raw 1.533× / PG16 raw 1.343× with correction #2 (pass,
  disposable); **PG16 contention run 0.920× preserved as recorded**
  (fail under contention; S-1 fail-closed deferred 100 charged
  tombstones, ledger exact, no uncharged rows). Production-paced
  integrated re-proof: not measured (E4, blocker F1).
- **Drift:** positive-drift ≤1 MiB interpretation accepted by Uzair
  (D-E-35); absolute-drift reliability checks and fail-closed
  safeguards unchanged (pass as recorded).
- **Migrations:** 0025/0026 explicit-revision cycles pass both engines
  (pre-overnight); 0027 cycle pass both engines (§58). Integrated
  chain 0025→0043: not measured (E8, blocker F1). E's 0027 collides by
  number with B58's 0027 — candidate renumber to 0036 recorded
  (file 43/47), not yet executed.
- **Gate C:** 23/23 both engines vs B14 (pre-overnight, pass at that
  scope). Rewiring to integrated B code + complete matrix: not
  measured (E8). §§59–60 added no lock positions; matrix re-run rides
  E-R10/Phase 5 (partial).
- **Security:** §60 non-superuser verification pass (disposable);
  RLS/revokes unchanged from 0025 verification (pass at that scope);
  hosted security: not measured.
- **Performance/storage peaks:** change-event sizes measured above;
  B64 inputs recorded (index high-water bounded 1.23→2.42 MiB stable;
  lone-100k physical peak 111.0 MiB vs charges 162.42 MiB, ratio 1.46;
  prefix backfill transient +445.6 B/job vs 435 B/job charge) —
  measured (B, disposable), consumed as E-R10 inputs, not E-measured.
  Combined-peak integrated run: not measured (E5).

## C. Capacity

One authoritative equation (file 33 §2.4):

```
DB_size(N, state) = F_base + ΔF_schema + N·m + N·m_event
  + N·s(p, encoding, density) + F_skill + L_limiter
  + T_tomb + S_staging + F_ops + Bloat
N* = largest N with DB_size(N, peak) ≤ 340 MiB (usable)
     and DB_size(N, peak + W) ≤ 400 MiB (hard)
```

Measured components: F_base REINDEX 9,846,755 B; m REINDEX
2,725.7 B/job (generator ratios); m_event post-diet central
**1,884 B/job** (275.1 B/event measured × file-36 emission basis);
s VA 170.72 B/job @W1 (Gate 3a migrated schema, measured disposable);
F_skill 0.727 MiB coexistence (measured); L_limiter 9.28 MiB @10k
tenants (provisional reservation); S_staging peak 28.297 MiB
(measured disposable, not a universal bound); W ≈15 MiB (measured
per-index REINDEX workspace basis). Not measured: ΔF_schema, F_ops,
hosted churn (U/c parameters), hosted emission mix.

Estimated capacities (arithmetic on measured components; scenario
parameters assumed — none is guaranteed production capacity):

| Scenario | m_event (B/job) | Capacity @340 MiB usable | Label |
|---|---|---|---|
| Low churn | ≈700 (post-diet scaled) | 76,061 | estimated |
| Central (file-36 emission basis) | 1,884 | **57,649** | estimated |
| Central, E-R11 parity sensitivity (e_upd 1.9) | ≈2,110 | 53,464 | estimated |
| High churn | ≈5,620 (post-diet scaled) | 32,654 | estimated |

- **Normal staging:** S_staging peak term 28.297 MiB inside the peak
  state (measured disposable); capacities above are peak-state figures.
- **Oversized staging:** storage-aware lone admission caps at usable
  headroom; supported-size boundary measured E-side (91,712 postings
  @250 MiB resident; 20,386 @320 MiB — pass disposable, integrated
  not measured). §59 removed the resident double-count blocker.
- **Maintenance overlap:** per-index REINDEX CONCURRENTLY workspace
  W ≈15 MiB fits inside the 400 MiB hard budget above the 340 MiB
  usable peak (measured basis); safe trigger 348 MiB unconditional /
  360 MiB off-peak (estimated); VACUUM FULL `job` fails near budget
  (+108.87 MiB workspace, measured) and is excluded. Combined
  operations ledger prevents jointly-over-budget operations (§57,
  pass disposable).
- **Tombstone pressure:** T_tomb reserved at 24 MiB soft cap in the
  planning figures (40 MiB hard cap enforced by admission pause);
  equilibrium occupancy not measured (λ-dependent).

Supersessions: 105,219 (m_event=0) → 54,741 (pre-diet central) →
57,649 (post-diet central); 53,464 is the E-R11-parity sensitivity,
not a replacement headline. Skill planning charge stays 189 B/job
(conservative) until Gate 5 calibration.

## D. Error register (E-R01…E-R11)

| ID | Status | Evidence |
|---|---|---|
| E-R01 under-reservation | pass (disposable, correction #2); integrated re-proof **not measured** | coverage 1.533×/1.343×; 0.920× contention run preserved (fail under contention, fail-closed intact) |
| E-R02 deferred bound | pass | record cap + exactly-once overflow; U-6 refinement ratified; 8/8 safeguards |
| E-R03 collection proof | pass | 339 frozen correct; Phase 5 re-measures |
| E-R04 op-record growth | pass | 12 records + hash-chained summary; 1.82 MB→22.8 KB |
| E-R05 claim-steal hole | pass | `validate_persist_claim` share-lock; stale worker persisted 0 |
| E-R06 skill guard | **armed by design** (open) | `SKILL_MEASURED=False`; disarms only at G5 freeze |
| E-R07 eviction retry loop | pass (closed) | bounded retries; PG16 2/2, PG17 57/57 |
| E-R08 oversized staging | partial | E+B sides pass disposable; §59 resident blocker removed; integrated closure pending E-R10 |
| E-R09 capacity equation | pass | F_base correction executed; one equation (file 33 §2.4) |
| E-R10 physical verification | **blocked** | spec frozen (file 25 §6.5 + S1–S3 + §59/§60 inputs); needs integrated candidate (F1) |
| E-R11 emission asymmetry | pass (fixed §58) | generic↔Greenhouse parity; salary-only regression test both engines |

New overnight defects: B64 -09 (resident double-count, §59) and B73
SUSET (§60) — both confirmed in canonical E code, fixed, regression-
tested; recorded as D-E-37/D-E-38. No other new problem IDs.

## E. GitHub preservation (overnight pushes)

Branch `ji-2026-12-08-02-storage-retention-e1`; all pushes are
preservation snapshots (no merge/CI/deployment). Blob verification via
`verify_tree.py` 100% manifest comparison in each landed case.

| Push | Remote SHA | Parent | Files | Manifest SHA-256 | Blob result |
|---|---|---|---|---|---|
| #10 | `468a2ecb10a78db7031e1fb6ffe2bd26bc602f6c` | `c3da2222…` | 19 | `631f16aa…` | 19/19 pass |
| #11 | `365b6e74eab81bd1af241a70705261697b577963` | `468a2ecb…` | 16 | `4b087bd4…` | 16/16 pass |
| #12 | — (not pushed) | `365b6e74…` | 90 | `1a6c4b95…` | card `connector-attempt-66762574…` EXPIRED unanswered; remote unchanged (pass: nothing pushed) |
| #13 (refreshed, file 47) | — (prepared, not pushed) | `365b6e74…` (re-verified 2026-12-10) | see file 47 | see file 47 (supersedes `b05aa758…`) | not pushed; secret scan clean; awaits Uzair's pending approval |

`main` `58ba693e…` and `final-backend-integration` `e17b5633…`
unchanged by every push (pass, read back each time).

## F. Remaining blockers

| # | Blocker | Owner | Exact unblock |
|---|---|---|---|
| F1 | Integration candidate paused (execution-risk flag at worktree creation); gates E3 (E-R08 integrated), E4 (E-R01 production-paced re-proof incl. 0.920× closure), E5 (E-R10), E8 (chain, Gate C rewiring, S1 package) | Uzair | Explicit go-ahead to work inside `repo-integration-candidate`, or direction to assemble by another route. Assembly inputs ready: B candidate `3492041` = remote `2fbe7437…`; allocation B 0027–0035 → E diet 0036 → D 0037 → F 0038–0041 → C 0042–0043 |
| F2 | C Gate 5 realized-corpus eight-field handoff (final authority for G5 marginal/displacement freeze) | Track C | C delivers Gate 5 set; E consumes per file 25 §6 (procedure ready; 189 B/job retained until then) |
| F3 | Destructive/hybrid change-event policy decision (compaction ≈62,411 / hybrid ≈55,284 central estimated; lossless already implemented) | Uzair | Policy decision: adopt a destructive/hybrid policy, accept lossless status quo, or defer to hosted telemetry. No destructive implementation authorized meanwhile |
| F4 | DEP-E-I7 real-persist-path re-proof (Gate 3c) | Track C + E at Phase 5 | Gate 3c run on integrated candidate (same-row-write clearing, CHECK boundaries, triggers enabled) |
| F5 | G5 freeze (E7) | E, after F1+F2 | E-R01/E-R08/E-R10/Gate 5 all pass → derive constants → freeze → disarm E-R06 via intended mechanism. Until then G5 partial, E-R06 armed |

## G. Final verdict

**IMPLEMENTATION COMPLETE / INTEGRATION PENDING**

All independently executable Track E implementation under the
overnight directive is complete and verified at disposable scope
(E1, E2, §59, §60; collection 412). Integrated verification
(E3/E4/E5/E8), the G5 freeze (E7), and hosted verification remain
pending on blockers F1–F4. G5 is **partial**; E-R06 remains **armed**;
no constants are frozen; hosted production is untouched. The
GitHub-recoverable resume checkpoint is checkpoint §61 + file 12
addendum + file 47 (push #13 refreshed package, one approval from
preserving everything verified tonight).
