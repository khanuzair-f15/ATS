# Track F checkpoint — JI-PROMPT-2026-12-08-06 (Phase 2)

Continuously updated resumable handoff. Last update: 2026-12-08
02:11 IST (incremental preservation protocol adopted).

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
- Latest track commit: `cf70ac1` (migration chaining
  0024→mf2→mf4→0026; heads = retired 0018 + 0026, accepted
  lineage). Merges: WS-E `cd45fc9`, WS-C `84eabd0`, WS-B
  `e81088b`. Preservation push #1 (combined WS-E+C+B) requested
  2026-12-08, pending Uzair approval; target remote branch
  `track-f/phase2-06` from `e17b5633…`, 23 files, no workflow
  files, secret scan clean (test sentinels only).

## Workstream state (2026-12-08 02:11 IST)

| WS | Scope | State |
|---|---|---|
| A | Publication wiring SEC-26…33, M1/M2 | in progress (worktree wt-f06-wsa; no commits yet) |
| B | Credential/scheduler SEC-03/04/05/08/19/22/23/25 + SEC-36, M3 | **complete, verified, merged** (`e81088b`; unit 22/22, DB sentinel 7/7 PG16+PG17; SEC-08/36 hosted not measured) |
| C | DB security SEC-06/07/21 + D6 roles | **complete, verified, merged** (`84eabd0`; privilege matrix 33 pass PG16+PG17, parity + restore pass; SEC-07 hosted not measured) |
| D | Supply chain SEC-13/14/15 | in progress, uncommitted (pyproject, uv.lock, .python-version) |
| E | QF-01 P2 review | **complete, verified** — both sources blocked, no M23 cell flips; briefs + P4 request prepared (evidence in repo under `evidence/track-f-phase2-2026-12-08/ws-e-source-permission/`) |
| F | F-R01…F-R10 corrections | in progress (stage0 harness, rollback matrix, PS evidence) |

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

- M-F1 publication (record_seq, view, CHECK) — WS-A, provisional.
- M-F2 privilege hardening — WS-C `f06_mf2_*` provisional.
- M-F3 scheduler secret — WS-B `0026_scheduler_secret` provisional.
- M-F4 operational roles — WS-C `f06_mf4_*` provisional.
- Replay state: schema-bearing if WS-B nonce store needs it.
Numbers allocate in landing order; renumbering re-verification
mandatory. No historical migration altered.

## Verification state

- -04 evidence stands (SEC register 01…35, kill-switch 48
  checks PG16, hosted-pack simulation 422 checks).
- Phase 2 acceptance (per workstream): PG16+PG17 disposable,
  no-overrides publication suite, 42501 matrices, sentinel
  suite, Stage 0 rehearsal, app×schema 2×2. Results recorded
  per workstream as they land; nothing here claims hosted PASS.

## Cross-track dependencies

A: operator workflow patch + S1 guard (SEC-14). B: SEC-11/18,
F-R02 concurred. C: QF-01 no cell flips; V6 spec at Gate 1
freeze. D: A21–A24 adopted. E: 0025 + size signal (R-4).
Register: workspace goal files cross-track register.

## Next steps (resume instructions)

1. Each WS: finish implementation → run its acceptance suite
   (PG16+PG17 disposable) → commit narrowly on
   `track-f/phase2-06-wsX` → update this checkpoint → request
   preservation push for the integrated branch.
2. Coordinator: merge WS branches into `track-f/phase2-06`
   sequentially (A, C, B, D, F order by dependency), re-run
   affected suites after each merge, re-measure S1 DB-test
   collection count, update checkpoint §39 + SEC register
   dispositions + F-R verdicts.
3. Final: full regression PG16+PG17, Ruff/Mypy, migration
   parity, consolidated handoff + preservation approval.
Do not repeat: -04 audit, V1–V4 verification, WS-E P2 review.
