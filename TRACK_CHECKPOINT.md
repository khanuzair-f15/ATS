# Track F checkpoint — JI-PROMPT-2026-12-08-06 (Phase 2)

Continuously updated resumable handoff. Last update: 2026-12-08
05:15 IST (all six workstreams complete; combined regression
green; push #4 prepared and independently re-verified,
pending Uzair approval; checkpoint corrections in this
revision: push #2/#3 records, migration filenames, §41
allocation, cumulative guard sequencing).

## Authorization

- JI-PROMPT-2026-12-08-04: complete (preparation only).
- JI-PROMPT-2026-12-08-06: approved 2026-12-08 02:03 IST,
  decisions D1–D10 + amendments M1–M9. Local isolated
  implementation + disposable testing + local commits on
  `track-f/phase2-06` authorized. Pushes only to the isolated
  track branch after explicit preservation approval. No hosted
  mutation/backup/migration/SSL/credential rotation/benchmark,
  no live extraction, publication approval, deployment, merge,
  frontend, token acquisition.
- Review of record:
  `~/workspace/goals/jobindex-q22-q23-cloud-experiments/files/jobindex-track-f-phase2-review-2026-12-08.md`
  (workspace, not in repo). Evidence tree (workspace):
  `~/workspace/jobindex-q22/integration/evidence/track-f-phase2-2026-12-08/`.

## Baselines

- Starting local baseline: `4032085d77e4a8b869b514025eaa901650c515d0`
  (docs-only over `42d1d16…`; remote CI baseline `e17b5633…`,
  S1 run 47900828363 green; hosted 0021, extraction off).
- Preservation push #1 EXECUTED 2026-12-08 (approved by Uzair
  02:59 IST): frozen local HEAD `7ac0a76d…`, 26-file manifest
  SHA-256 `b0543db052b3f48b3cca1758bc49a164df85f4ed14060f30595ba91f4bbc1cbb`.
  Remote branch `track-f/phase2-06`: consolidation snapshot
  `d91c8194…` (23 files @`9670841`) + push #1 commit
  `b9df916f886c4cba5a46ed2c253805356d181704` (WS-D 3 files +
  checkpoint). Post-push verification: **26/26 blobs equal**
  frozen manifest; main `58ba693e…` and
  final-backend-integration `e17b5633…` unchanged; workflow
  blobs S1 `3351624a…` / S4 `aa8fc9c7…` unchanged; latest
  Vercel deployment still Phase G Preview `becb9657…` (no new
  deployment). The snapshot mechanism preserves file contents
  only; original local commit ancestry (`cd45fc9`, `84eabd0`,
  `e81088b`, `cf70ac1`, `18d44a1`, `57bb0a3`, `7ac0a76d`) is
  NOT preserved remotely. Sync record:
  `.muse-github-snapshot-sync.json`.
- Push #2 EXECUTED 2026-12-08 (approved with #3 by Uzair
  03:10 IST): WS-F 11-file package (9 Stage 0 + checkpoint +
  sync record), manifest SHA-256 `04992170…`, remote commit
  `9dc9e755…` on `track-f/phase2-06` (parent `b9df916f…`),
  **11/11 blobs equal**; F-R03/04/05/06/08 partial verdicts
  retained, not upgraded.
- Push #3 EXECUTED 2026-12-08 (same approval): -04
  preparation evidence + Phase 2 review/approval record +
  SEC register + deployment packs, 108 evidence files under
  `evidence/deployment-readiness-2026-12-08/` (109th file
  was a `__pycache__` artifact, excluded as non-evidence),
  manifest SHA-256 `99eb81d3…`, remote commit `03d602ca…`,
  **108/108 blobs equal**; main / final-backend-integration /
  workflow blobs / Vercel unchanged. Remote HEAD of
  `track-f/phase2-06` re-verified `03d602ca…` 2026-12-08
  05:15 IST (GitHub read-back; main `58ba693e…`,
  final-backend-integration `e17b5633…` — no drift).
- Push #4 EXECUTED 2026-12-08 (approved with #5): WS-A +
  integration fixes + final checkpoint, 26 files, local
  `495599b0…`, paths manifest SHA-256 `5b3d652b…`,
  content-hash manifest SHA-256 `56777aeb…`, remote commit
  `f8eb4ddfe6b729171e60a3474cc8759b3866279d` (parent
  `03d602ca…`), **26/26 blobs equal**.
- Push #5 (this state): final handoff + §41 draft +
  regression evidence + checkpoint + sync record; remote
  SHA in sync record after verification. Track F
  implementation stops after push #5.
- Merges in this package: WS-E `cd45fc9`, WS-C `84eabd0`,
  WS-B `e81088b`, chaining `cf70ac1`, WS-D `18d44a1`.
  Excluded: WS-A (in progress), WS-F (completed locally after
  the freeze point; preserved in push #2), all workflow
  files, credentials (test sentinels only, explicitly
  labelled), sensitive artifacts.
- SEC-14 operator patch routes via main-chat coordinator
  (Track A stopped after -07 @ `e736244…`).

## Workstream state (2026-12-08 05:15 IST)

| WS | Scope | State |
|---|---|---|
| A | Publication wiring SEC-26…33, M1/M2 | **complete, verified, merged** (F-KS-01…07 pass; policy load 1 statement, 0 extra connections, p50 5.15ms/p95 36.3ms loopback; revocation bound = one attempt's lifetime; hosted not measured) |
| B | Credential/scheduler SEC-03/04/05/08/19/22/23/25 + SEC-36, M3 | **complete, verified, merged** (`e81088b`; unit 22/22, DB sentinel 7/7 PG16+PG17; SEC-08/36 hosted not measured) |
| C | DB security SEC-06/07/21 + D6 roles | **complete, verified, merged** (`84eabd0`; privilege matrix 33 pass PG16+PG17, parity + restore pass; SEC-07 hosted not measured) |
| D | Supply chain SEC-13/14/15 | **complete, verified, merged** (`18d44a1`; uv sync --locked pass, stale-lock rejection pass, pip-audit clean; SEC-14 operator patch prepared, expected blobs recorded; Vercel hosted build not measured) |
| E | QF-01 P2 review | **complete, verified** — both sources blocked, no M23 cell flips; briefs + P4 request prepared (evidence in repo under `evidence/track-f-phase2-2026-12-08/ws-e-source-permission/`) |
| F | F-R01…F-R10 corrections | complete locally after push #1 freeze (`0d6d6fc`, merged `29e13d1`); excluded from push #1, preserved in push #2 |

## Decisions (approved)

D1 effective-policy view (M1 security model); D2
record-authoritative, pending mechanism removed; D3 decided_at
+ record_seq; D4 restricted secret storage + HMAC scheduler
auth (M3, SEC-36 pg_net exposure); D5 docs disabled in prod;
D6 operational-role separation implemented locally; D7 uv.lock;
D8 fast-forward promotion preferred, no protection bypass; D9
separate migrations via central registry; D10 per-launch-scope
verdicts.

## Migrations (central registry; 0025 = Track E)

Provisional chain (all renumber at landing after Track E 0025,
then re-verify lineage + definition parity; down_revisions
re-verified from file contents 2026-12-08 05:15 IST):
`0024_s7_coverage` → `f06_mf2_privilege_hardening`
(file `migrations/versions/f06_mf2_privilege_hardening.py`) →
`f06_mf4_operational_roles`
(file `f06_mf4_operational_roles.py`) →
`0026_scheduler_secret` (file `0026_scheduler_secret.py`) →
`f06_mf1_publication_policy`
(file `f06_mf1_publication_policy.py`, head). Provisional
`f06_*` filenames are kept deliberately (commit `3bfdf70`:
the snapshot push cannot delete paths, so 0027/0028/0029
renames were reverted; permanent numbers allocate at
landing). Heads: retired `0018_task_e_eligibility_flag`
+ `f06_mf1_publication_policy` (accepted lineage; bare
`alembic upgrade head` forbidden). Replay nonce store is
schema-bearing inside M-F3 (324 B/nonce measured). No
historical migration altered.

## Verification state

- -04 evidence stands (SEC register 01…35, kill-switch 48
  checks PG16, hosted-pack simulation 422 checks).
- **Combined Track F regression (2026-12-08, integrated tree
  @ `2965508e…`): DB suite 302 passed / 0 failed on PG16 AND
  PG17 (disposable, migration-built to `f06_mf1_publication_policy`);
  offline suite 1439 passed, 1 failed —
  `test_deployment_entrypoint_rejects_local_opt_in`, reproduced
  identically on unmodified baseline `4032085…` (pre-existing
  VM-environment dependence, not a Phase 2 defect).**
  Integration defects found and fixed during regression:
  mf2 PUBLIC EXECUTE revoke broke pg_trgm for search_reader
  (explicit grants added); scheduler role lacked schema USAGE
  + pgcrypto EXECUTE (grants added in 0026); SEC-03 DSN
  assertion fired for local test DSNs (db conftest sets
  development env); lineage-chain test glob missed `f06_*`
  filenames (glob now covers `f06_*`, commit `3bfdf70`);
  strategy-dispatch + benchmark-readiness tests adapted to
  SEC-03/19 contracts. Nothing here claims hosted PASS.
- Independent re-verification 2026-12-08 05:15 IST (single
  test, proxies unset, tree-local `src` via PYTHONPATH):
  `test_deployment_entrypoint_rejects_local_opt_in` fails
  identically on baseline `4032085…` and integrated
  `3bfdf70…` (500 vs expected 503) — pre-existing confirmed
  by direct measurement, not Phase 2. S1 CI at pin
  `e17b5633…` passed this suite, so the failure is
  VM-environment-dependent; CI at integration is the
  arbiter. **Resumption trap:** the shared venv's editable
  install points at `~/workspace/jobindex-q22/repo/src` —
  run tests with `PYTHONPATH=<tree>/src` or imports silently
  resolve to the wrong tree.
- S1 DB-test guard: Track F integrated collection is **302**
  (was 247). **Do not apply a standalone 247→302 operator
  patch before integration merges:** Track E Phase 2 also
  measures 302 and Track D carries a provisional 277, so
  the guard value must be re-measured once on the fully
  integrated candidate and land as one cumulative operator
  patch (SEC-14 pins + WS-A S1 role step from commit
  `8958966` on `track-f/phase2-06-wsa` + re-measured guard)
  via the coordinator route.

## Cross-track dependencies

A: operator workflow patch + S1 guard (SEC-14). B: SEC-11/18,
F-R02 concurred. C: QF-01 no cell flips; V6 spec at Gate 1
freeze. D: A21–A24 adopted. E: 0025 + size signal (R-4).
Register: workspace goal files cross-track register.

## Next steps (resume instructions)

1. **Push #4 EXECUTED** (`f8eb4ddf…`, 26/26). Push #5 =
   final handoff batch (this state).
   (WS-A + integration fixes + sync record + this checkpoint;
   delta vs push #3 local milestone `54b84fca…`), paths
   manifest SHA-256 `5b3d652b…` (paths-only hash; blob list
   in workspace preservation evidence
   `push4-manifest-blobs.json`), to remote branch
   `track-f/phase2-06` (remote HEAD re-verified
   `03d602ca…`, no drift). After push: verify every blob,
   main/integration/workflow/Vercel unchanged, append sync
   record, finalize the -06 handoff, preserve both as
   push #5.
2. **Integration** (separate approval): merge track branch
   into final-backend-integration in landing order (Track E
   0025 first), renumber F migrations, re-measure DB
   collection on the integrated candidate, re-run regression.
3. **Operator patch** (coordinator route, Uzair executes,
   after integration merges): one cumulative patch —
   SEC-14 workflow SHA pins + permissions + uv install,
   WS-A S1 role step, S1 guard set to the integrated
   re-measured count (not a standalone 302). Verify exact
   remote commit + workflow blobs after, then S1 CI
   PG16/PG17.
4. **Hosted gates** (each its own approval, in order):
   hosted backup → hosted migrations 0022–0024 + F chain →
   SEC-07 hosted inventory → SEC-08 rotation/GUC removal →
   SSL U-08 → per-source approvals (figma/boulevard blocked
   pending clarification replies) → benchmark U-06 →
   promotion U-07 → extraction U-04.
5. Checkpoint section allocation at integration: §38 =
   Track F -04 draft (rebases onto Track A -07 `e736244…`),
   §39 = Track B, §40 = Track E (both already landed
   locally on the integration branch), so the Track F
   Phase 2 section allocates **§41** — do not reuse §39.
   SEC register final dispositions land with §41.
Do not repeat: -04 audit, V1–V4 verification, WS-E P2 review,
workstream implementations (all verified above).
