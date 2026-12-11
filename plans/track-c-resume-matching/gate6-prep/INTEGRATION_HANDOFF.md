# Track C integration handoff — Gate 6 landing (closure package, 2026-12-11)

Coordinator landing packet for Track C's migrations and code on the
E integration candidate. Supersedes GATE6_HANDOFF_PREP.md where the
two differ (notably: five C slots 0043–0047 per checkpoint §§35–36, superseding the §34.2 three-slot map,
B head `0035_reconcile_sweep`, V3.2 pin). This document authorizes
nothing: preservation pushes keep fresh-consent cards, hosted
application keeps its separate approval, S1 dispatch remains
Uzair's manual step.

## 1. Landing sequence (candidate allocation)

```
0001 → 0024_s7_coverage (base; 0018 retired, never applied)
  → E 0025_storage_retention
  → B 0027–0035        (B block; see numbering note below)
  → E 0036             (change-event index)
  → D 0037             (coverage)
  → F 0038–0041        (mf2 privilege hardening → mf4 operational
                        roles → scheduler secret → mf1 publication policy)
  → C 0043_c_skill_dictionary          (R-a)
  → C 0044_c_skill_evidence            (R-b)
  → C 0045_c_epoch_suspect_atomicity   (0035 remediation)
  → C 0046_c_singleton_self_canonical  (B-CAND-01 route (b), §35)
  → C 0047_c_epoch_manager             (M24 residuals, §36)
```

Numbering notes (coordinator resolves before C renumber):

- B's block in the candidate allocation is 0027–0035 (E 0025 lands
  first; B `0026_limiter` relinks `down_revision`
  `0024_s7_coverage` → `0025_storage_retention` and takes its
  block number at assembly). B head at V3.2: `0035_reconcile_sweep`.
- B provisional `0036_retry_after_quarantine` (B77) collides with
  E's 0036 slot — DEP-C-FIN-10: coordinator resolves (B-block
  extension or E shift) before C renumber. C's map is
  head-relative (keys off the actual F head id), so the C targets hold under either resolution as long as F's head is unchanged (actual F head `0042_f06_mf1_publication_policy` gives C 0043–0047).
- C needs **five** slots (0043–0047; final assembly 2026-12-11,
  checkpoint §§35–36): the candidate's actual F head is
  `0042_f06_mf1_publication_policy` (candidate allocation B
  0027–0036 → E 0037 → D 0038 → F 0039–0042 → C 0043–0045,
  verified @ `78f52bdb`), so the §34.2 three-slot map
  (0042–0044) shifts by one; 0046 = singleton self-canonical
  (B-CAND-01), 0047 = epoch manager (renumbered from C-provisional
  0036 → 0037 at assembly). Each is a distinct verified lifecycle
  that must not fold into its predecessor. Renumber patches:
  `candidate-prep/renumber-patch/0043…0047*.patch`. No other
  track's allocation changes (C is last in the chain).

Preconditions (re-verify in the landing trees):

- **B role-REVOKE guards:** B `0026`/`0027` wrap every role REVOKE
  in `IF EXISTS (SELECT 1 FROM pg_roles …)` (closed B-side;
  fresh-cluster lifecycle passed both engines). No role
  pre-creation step while the guards land with B.
- **No E-0025 duplication:** verify no B revision duplicates E 0025
  S-1 objects (older B `0033_storage_footprint`/`0034_e_s1_contract`
  must not land alongside E 0025).
- **Chain extension:** the assembled chain runs to B head
  `0035_reconcile_sweep` (RM-C-G5I-01: B limiter requires
  `rate_domain.last_poll_at` from B60 `0034_poll_anchor`).
- **0018 stays retired:** explicit-revision upgrades only, never
  bare `alembic upgrade head`.

## 2. What lands from Track C

- Migrations (provisional → landing): `0033_c_skill_dictionary` →
  `0043_c_skill_dictionary`; `0034_c_skill_evidence` →
  `0044_c_skill_evidence`; `0035_c_epoch_suspect_atomicity` →
  `0045_c_epoch_suspect_atomicity`;
  `0036_c_singleton_self_canonical` →
  `0046_c_singleton_self_canonical`; `0037_c_epoch_manager` →
  `0047_c_epoch_manager`. Down-revisions: 0043 → actual F head id
  (`0042_f06_mf1_publication_policy`); 0044 → 0043; 0045 → 0044;
  0046 → 0045; 0047 → 0046.
- Code: `src/jobindex/skills/` (dictionary, extraction, worker,
  matching, picker, artefacts), `src/jobindex/api/match_routes.py`,
  dispatcher ON CONFLICT alignment (RM-C-F-01), ORM B-0031 columns
  (RM-C-F-02). Gate 4 activation DISABLED (`MatchSettings` all
  off); dictionary v1 NOT ACTIVATED.
- B pin consumed: contracts V3.2 @ `d659d051`, §2A byte-identical
  to V3.1 (8,365 B); `choose_segment_size` normative; B53
  `R_part` NOT adopted (flag-OFF, experimental only).

## 3. Renumber procedure (pointer + checklist)

Full procedure: checkpoint §34.2 (head-relative, five steps:
freeze actual F head → git mv five files → edit
`revision`/`down_revision` + PROVISIONAL NUMBERING docstrings, no
DDL change → sweep stale ids `0033_c_skill|0034_c_skill|0035_c_epoch|0036_c_singleton|0037_c_epoch|f06_mf1`
across src/tests/harnesses/docs → rebuild assembled chain
explicitly). Files are NOT renumbered before landing.

Re-verification checklist (all on disposable PG16 + PG17, both
engines, before the landing commit is accepted):

- [ ] Full-chain explicit upgrade 0001→0047 PASS; C segment
      downgrade 0047→0046→0045→0044→0043→F-head and re-upgrade PASS
- [ ] Probe-hash preservation across the C segment (cf. `f787ea3b…`)
- [ ] M24 matrix 121/121 both engines (41/0/0 unchanged)
- [ ] Gate 3c harness 40/40 both engines; sec battery 21/21 both
- [ ] DB segments A/B/C at §33 counts (A 264/265, sole failure
      RM-C-G5I-03 ceiling, bound unchanged; B 17/17; C 21/21);
      offline canonical 1,895/0/1/303 (delta reconciled)
- [ ] Schema parity ORM vs 0043/0044 (+0046/0047 objects): 0 diffs (6 expected notes)
- [ ] Definer re-verification on the integrated tree (ACT-06)
- [ ] DEP-E-I7 seam re-proof on candidate, E countersigned
      (DEP-C-FIN-02)
- [x] PERF slots filled (final assembly 2026-12-11, §38); Gate 5 re-run on candidate remains (DEP-C-FIN-01)
- [ ] RM-C-G5I-03 controlled-load re-run with B35/ERR-183
      (DEP-C-FIN-09)
- [ ] Checkpoint + registers updated with landing numbers;
      preservation batch with verify_tree 100% manifest comparison
      before any push approval request

## 4. S1 dispatch instructions (Uzair's step)

S1 (`.github/workflows/s1-postgresql-verification.yml`) dispatch is
Uzair's manual action; Muse does not dispatch it. The workflow in
the tree still migrates to `0024_s7_coverage` (lines 105/110,
607/612) — the operator patch (§5) must land first.

1. Operator pushes the §5 patch to the integration branch (not
   main). The GitHub App cannot write under `.github/workflows/`;
   this is the established operator route.
2. GitHub → Actions → "S1 PostgreSQL verification" → Run workflow →
   branch: the integration branch. If `workflow_dispatch` is not
   available on that branch's workflow file, stop and report — do
   not change main or repository defaults to force it (the tag
   route would run unauthorized S4 modes and is prohibited).
3. Expected jobs: PG16 + PG17 matrix, offline suite, db-marked
   suite, migration downgrade/re-upgrade verification. Record run
   ID + per-job results in the checkpoint; a green S1 is the
   Gate 6 CI acceptance evidence. Local comparison point:
   FINAL_REGRESSION_BASELINE.md — any count delta reconciled
   test-by-test, not waved through.
4. S4 remains diagnostic-10000 only, separately approved; never S4
   full or diagnostic-50000 without separate approval.

## 5. Operator patch contents

- **Workflow migration target:** `alembic upgrade 0024_s7_coverage`
  → integrated head `0047_c_epoch_manager`, in both
  upgrade and re-upgrade steps; applied-set assertion
  `test "$applied" = ...` updated to the same ID. Explicit-revision
  form only; never `upgrade head`.
- **Role guards:** no pre-creation step while B's `IF EXISTS`
  guards land (§1).
- **Grant script:** after F mf2/mf4 the roles exist as NOLOGIN; CI
  must `ALTER ROLE ... LOGIN PASSWORD ...` (test-only passwords)
  and re-apply the column-grant shape. Reference:
  FINAL_REGRESSION_BASELINE.md §7. Retain 0022/0021 privilege
  assertions; extend with: `search_reader` has no SELECT on
  `skill_*` tables or skill columns; `skill_worker` UPDATE only on
  occurrence extraction columns.
- **Test guard count:** recompute from `pytest --collect-only -m db`
  on the integrated tree (F baseline: 265 db-marked deselected
  offline; 247 under `tests/db` + 18 in `tests/skills`) and pin the
  new guard value. The 0024-era guard (239) does not carry.
- **Environment:** neutralize proxy variables for test steps
  (`http_proxy` etc.; both `NO_PROXY`/`no_proxy` without bracketed
  IPv6 entries — a `[::1]` entry caused 33 spurious connector
  failures via httpx `InvalidURL`). GitHub-hosted runners do not
  set these today; the note guards self-hosted/local reproduction.
- **Deadline timing tests:** `tests/test_search_routes.py` asserts
  wall-clock bounds and fails under heavy host load (2.41 s vs
  0.85 s at load 10–16, semantics passing). CI is the reference
  environment; a local elapsed-only failure under load is not a
  regression signal — re-run isolated before escalating.

## 6. Landing order of operations (coordinator)

1. Resolve DEP-C-FIN-10 numbering; ratify five-slot map 0043–0047 (Packet D-1 superseded by §§35–36).
2. Assemble candidate in §1 order; renumber C (§3); run §3
   checklist on disposable PG16+PG17.
3. Fill PERF slots; Gate 5 candidate re-run; D-2 verdict
   (DEP-C-FIN-01). Seam re-proof + E countersign (DEP-C-FIN-02).
4. Controlled-load run: RM-C-G5I-03 + B35 + ERR-183
   (DEP-C-FIN-09).
5. Preservation batch (verify_tree 100%) → Uzair push approval →
   land → post-push blob verification.
6. Operator patch (§5) → Uzair S1 dispatch (§4) → record evidence.
7. Gate 6 acceptance declared only when ACCEPTANCE_MATRIX.md §8
   items 1–6 all hold. Hosted application, dictionary activation,
   Gate 4 activation, V1/V6/V8 remain separately gated.

Skipped/not checked: sibling tracks' candidate trees were not
re-inspected for this handoff; §1 preconditions are the
coordinator's landing-time re-verification list, cited from
GATE6_HANDOFF_PREP.md §1 and checkpoint §34.
