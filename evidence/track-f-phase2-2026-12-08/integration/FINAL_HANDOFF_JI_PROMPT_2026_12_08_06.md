# Final handoff — JI-PROMPT-2026-12-08-06 (Track F Phase 2)

Finalized 2026-12-08 after preservation push #4 verification.
Standalone resume record: another coding agent can resume from
this file plus `TRACK_CHECKPOINT.md` on branch
`track-f/phase2-06` without conversation history. Nothing in
this handoff claims hosted PASS.

## 1. Approved prompts and identities

- JI-PROMPT-2026-12-08-04 (deployment readiness, preparation
  only): approved 2026-12-08 01:13 IST with 10 amendments;
  completed; accepted as completed within preparation scope
  01:51 IST. Evidence preserved under
  `evidence/deployment-readiness-2026-12-08/`.
- JI-PROMPT-2026-12-08-06 (Phase 2 consolidated repairs):
  approved 2026-12-08 02:03 IST, decisions D1–D10,
  amendments M1–M9. Incremental Work Preservation Protocol
  adopted 02:11 IST. Pushes #4+#5 approved 2026-12-08
  (final implementation + final handoff preservation).
- Starting local baseline `4032085d77e4a8b869b514025eaa901650c515d0`;
  remote CI baseline / Gate 0 pin
  `e17b5633cc5d720f7e91a4737274c40c62271520` (S1 run
  47900828363, PG16+PG17 green); hosted revision 0021,
  extraction off, zero publication approvals (unchanged).
- Preservation on remote branch `track-f/phase2-06`
  (snapshot mechanism preserves file contents, NOT original
  local commit ancestry; local-to-remote mapping in
  `.muse-github-snapshot-sync.json`):
  push #1 `b9df916f…` 26/26 blobs (on consolidation snapshot
  `d91c8194…`); push #2 `9dc9e755…` 11/11; push #3
  `03d602ca…` 108/108 (manifest SHA-256 `99eb81d3…`);
  push #4 `f8eb4ddfe6b729171e60a3474cc8759b3866279d` 26/26
  (local HEAD `495599b0c1722cd006eb1790bfea9d1d96018e69`,
  paths manifest SHA-256 `5b3d652b…`, content-hash manifest
  SHA-256 `56777aeb…`); push #5 = this handoff batch
  (remote SHA recorded in sync record after verification).

## 2. Completed implementation and verification (local/disposable only)

- WS-A publication wiring (SEC-26…33, M1/M2): pass locally.
  Per-request effective-policy load in `_op` (1 statement, 0
  extra connections; p50 5.15 ms / p95 36.3 ms loopback);
  F-KS-01…07 all pass; revocation bound = one attempt's
  lifetime (deadline budget + ~0.7 s cancel propagation; no
  instantaneous-global claim); hosted not measured.
- WS-B credential/scheduler (SEC-03/04/05/08/19/22/23/25 +
  SEC-36, M3): pass locally. HMAC scheduler auth, restricted
  secret storage (42501 for reader roles), concurrency-safe
  nonce replay store, dual activation flags; sentinel suite
  7/7 PG16.15 + PG17.12. **Local scheduler verification is
  not hosted SEC-08/36 acceptance**: hosted verdicts remain
  not measured; SEC-08 remains the mandatory hosted
  activation blocker; operator rotation/GUC-removal
  procedure prepared, execution needs its own approval.
  Nonce cost: 324 B/nonce measured at 10K rows; retention
  420 s (300 s window + 60 s skew + margin) with expiry
  cleanup on write; steady state ≈7 rows at 1 req/min,
  ≈2.3 MiB transient at 1,000/min burst — negligible vs
  400 MiB only under those arrival-rate/expiry assumptions.
- WS-C DB security (SEC-06/07/21, D6): pass locally.
  Privilege matrix 33 tests PG16+PG17, downgrade/re-upgrade
  parity, dump→restore identical; operational roles
  `jobindex_worker`/`jobindex_readiness` implemented locally
  (operator-run DDL sole owner exception). SEC-07 hosted
  EXECUTE inventory not measured (operator read pack ready).
- WS-D supply chain (SEC-13/14/15): SEC-13 pass locally
  (uv.lock 76 hash-pinned packages, `uv sync --locked`
  pass, stale-lock rejection pass, pip-audit clean).
  SEC-14 operator patch prepared (expected blobs S1
  `3351624a…`→`cd38c82c…`, S4 `aa8fc9c7…`→`3ca6b277…`);
  workflow changes stay on the coordinator/operator route.
  Vercel hosted build not measured.
- WS-E QF-01 P2 review: complete. figma + boulevard
  collect/derive/retain **permission-blocked** (employer
  layers adverse/ambiguous), both remain
  `restricted_no_retain`, **no M23 cell flips**; clarification
  briefs + P4 dry-run request prepared, not sent.
- WS-F F-R01…F-R10: F-R01/02/07/09/10 pass; **F-R03/04/05/
  06/08 partial, remainders retained**: F-R03 production
  cache proof (WS-A wired re-run now possible, not yet run
  as production proof); F-R04 multi-worker revocation
  measurement; F-R05 kill-switch 48-check PG17 run; F-R06
  PowerShell 5.1 semantics (S0.0a operator gate); F-R08
  W2–W17 latency + overhead magnitude (U-06 hosted
  benchmark). Stage 0 harness rehearsed PG16+PG17; 2×2
  rollback matrix pass.

SEC register SEC-2026-12-08-01…36 remains the disposition
authority (preserved in push #3 evidence; SEC-36 record in
WS-B evidence). SEC-01 (pooler→DB plaintext) remains a
recorded limitation pending U-08, not a pass. Unresolved:
SEC-01 hosted, SEC-07 hosted inventory, SEC-08/36 hosted,
SEC-11 (Track B Gate 2B evidence), SEC-18 value (Track B
Gate 3), SEC-14 operator patch execution.

## 3. Combined regression (measured)

- **DB suite: PASS on PG16 and PG17** — 302 passed / 0
  failed on each (disposable, migration-built to
  `f06_mf1_publication_policy`).
- **Offline suite: 1439 passed, 1 reproduced baseline
  failure** — not a completely green suite. The failure,
  `tests/test_search_routes.py::test_deployment_entrypoint_rejects_local_opt_in`,
  reproduces identically (500 vs 503) on unmodified baseline
  `4032085…` and the integrated tree; pre-existing,
  VM-environment-dependent; S1 CI at the pin passed it.
  Reproduction (either tree):
  `env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy -u NO_PROXY -u no_proxy PYTHONPATH=src python -m pytest tests/test_search_routes.py::test_deployment_entrypoint_rejects_local_opt_in -q`
  Resumption trap: shared venv editable install points at
  another tree's `src`; always run with `PYTHONPATH=<tree>/src`.
- Integration defects fixed en route: mf2 PUBLIC EXECUTE
  revoke breaking pg_trgm (explicit grants); scheduler role
  missing schema USAGE + pgcrypto EXECUTE; SEC-03 assertion
  on local test DSNs (db conftest sets development env);
  lineage-chain glob; SEC-03/19 test adaptations.

Migrations (provisional identifiers retained; central
renumbering at landing, then re-verify lineage + definition
parity; **never apply the provisional F chain directly to
hosted infrastructure**):
`0024_s7_coverage` → `f06_mf2_privilege_hardening` →
`f06_mf4_operational_roles` → `0026_scheduler_secret` →
`f06_mf1_publication_policy` (head). Heads: retired
`0018_task_e_eligibility_flag` + `f06_mf1_publication_policy`
(accepted lineage; bare `alembic upgrade head` forbidden).
Landing order: Track E 0025 (approved, preserved on E's
branch) first, then centrally reserved revisions in
integration order (B limiter after E 0025 per Gate 1B
sequencing; F chain renumbered onto actual head).

## 4. Next gates in order (each its own approval)

1. Push #5 verification (this batch) → Track F stops.
2. Integration merge into final-backend-integration
   (separate approval): E 0025 first; renumber F migrations;
   **re-measure the S1 DB-test guard on the integrated
   candidate** (F alone 302, E also 302, D provisional 277 —
   never patch standalone to 302).
3. One cumulative operator patch (coordinator route, Uzair
   executes): SEC-14 pins/permissions/uv + WS-A S1 role
   step + integrated guard; verify remote commit + workflow
   blobs; S1 CI PG16/PG17.
4. Checkpoint §41 (Track F Phase 2; §38 = F -04 draft on
   `e736244…`, §39 = Track B, §40 = Track E) + SEC final
   dispositions land with integration.
5. Hosted approval sequence: hosted backup → hosted
   migrations 0022–0024, then E 0025 and subsequent
   centrally reserved revisions in landing order → SEC-07
   hosted inventory → SEC-08 rotation/GUC removal → SSL
   U-08 → per-source approvals (figma/boulevard blocked
   pending clarification replies; G-16 UA + P4 dry-run) →
   benchmark U-06 → promotion U-07 → extraction U-04
   (gated on Track B Gate 2B limiter evidence, Track E
   storage gates, publication approvals).

## 5. Cross-track dependencies

Track B: Gate 1B approved 2026-12-08 (Option 1A +
safeguards); SEC-11 closes only on Gate 2B evidence; SEC-18
value pending Gate 3. Track C: QF-01 no cell flips; V6
matching-workload spec at Gate 1 freeze fills benchmark
M-W1…M-W5. Track D: A21–A24 adopted; Wave 1a complete
locally (26/78 implemented); A22 post-parse bounds flagged
for F review at integration. Track E: 0025 first in landing
order; R-4 size signal consumed by F monitoring (no second
ops table). Coordinator: operator patch route + integration
sequencing.

## 6. Authorization boundaries (unchanged)

No hosted mutation/backup/migration, SSL change, credential
rotation, hosted benchmark, live extraction, publication
approval, deployment, merge, or frontend work was performed
or is authorized by this handoff. Local regression PASS is
not hosted acceptance. Track F implementation stops after
push #5 verification and coordinator notification.
