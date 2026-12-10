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

A: operator workflow patch + S1 guard (SEC-14). B: Gate 1B
approved 2026-12-08 (Option 1A + safeguards); Gate 2
implementation candidate preserved @ `02bec4d0` on
`track-b/gate2-limiter-2026-12-08` (16/16 blobs, locally
verified PG16/17; zero violations, admission p95 97–104 ms
@4w, fencing/cooldown/fairness 15/15); **Gate 2B acceptance
incomplete** — WAL bound unmet (4 KB/admission revision not
approved), target-scale storage unmet (beta 0.547 MiB pass;
8–10k tenants 5.2–9.28 MiB with Track E), strict
transport-spacing: initial verification FAILED (10/132
receive gaps <1.0 s, worst 0.9336 s; admission correctness
pass throughout); fix preserved (B6 `94e43bce`, dispatch-only
send margin + post-send anchoring) — re-run 0 violations
(min gaps 1.153–10.4084 s, load to 16.5), locally verified
PG16; PG17 post-fix + hosted re-measurement outstanding
(M28). **SEC-11 Gate 2B local acceptance supported end-to-end**
(B17 `789d5581`): WAL bounds pass (B14), strict spacing
pass PG16+PG17, storage disposition integrated (DEP-E-S5),
Decision 5 verifications pass, Track E cross-system
deadlock re-verification vs B14 pass 10/10 (Gate C G2
satisfied). PERF-2026-12-07-06 closure awaits integrated
Step 6 verification + hosted re-measurement (activation
phase); G-B1 re-evaluates at integration. Hosted
spacing/WAL/storage/pooler/runtime not measured.
B4 quota research preserved (`2629aca3`): 0.5 RPS default
has no official evidence on 32 not-found platforms; safety
flags issued to D.
SEC-18: reserve coefficient 0.001 approved (12 s ceiling,
15 s budget). Timeout basis measured locally (B28,
§39.30): full invocation wall max 4.11 s (1,500/10,000
normal+duplicates, honest 15 s deadline from process
start); subsequent-operations total 1.0–1.5 s vs 3.0 s
provisional allowance; rollback write-txn 0.6–1.7 ms,
finalize-failure path 0.337 s. Derived local basis:
abort/rollback by ≈14.65 s (0.5 s headroom → 14.5 s
timeout). **F disposition: local derivation accepted as
locally verified; SEC-18 final requires hosted rollback
re-measurement** (hosted network/cold-start unpriced) —
SEC-18 stays open hosted-side until then. Evidence:
`docs/track-b-evidence-2026-12-08/gate3-phased/ADDENDUM_MEMORY_TIMING.md`. WAL derived bounds approved
(4-domain ≤3,600 B; 10-rps ≤5,200 B @p95≤250 ms);
integrated + hosted re-measurement before final acceptance.
S1 guard changes remain separately operator-authorized. B DB
collection 262; S1 guard stays 247 until coordinated
operator patch. F-R02 concurred. C: QF-01 no cell flips;
V6 spec at Gate 1 freeze. **Gate 3b fold no-conflation
countersigned by F 2026-12-10** (matrix SHA-256
`04b904c2…`, 9/9 PG16+PG17): publication fold
(decided_at-primary, ambiguity fails closed — matches F
WS-A M2 semantics) and skill fold (recorded_seq total
order) run on distinct code paths, composed by two-key
AND; kill-switch schema-level interaction 7/7; F cursor
vectors re-run green at 3b. F integrated kill-switch
re-proof at activation unchanged (QF-11(b)). C6 cursor-secret ops interface
received 2026-12-08 (DEP-C-21/QF-12; spec on
`track-c/c6-security` @ `a6112b8`, local/unpushed): F owns
secret provisioning/rotation ops (≤24 h dual-verify,
compromise contract), frozen derivation + published test
vectors pinned in C's tests; cursor hardening 10/10 frozen
requirements pass locally, 5 audit gaps fixed. F duties at
activation phase (future approved prompt): confirm
provisioning/rotation feasibility, re-run vector tests at
Gate 4/5 per QF-11(b) split, re-prove kill-switch at
activation; epoch state must be read inside the match
snapshot (M24/Gate 5 proof). Hosted behaviour not measured. D: A21–A24 adopted; Wave 1a
complete locally (26/78), preservation re-verified
(178-path manifest set-equal, 13 blob spot-checks vs
`200bd4c6`). A22 review pack received 2026-12-08 (D7 §1,
`SECURITY_INTEGRATION_PREP.md` SHA-256 `95c39616…`): A22
partial localized — JSON depth pre-parse pass; JSON node
count, XML caps, HTML bounds post-parse only; text-node /
dict-key counting caveats. D7 pre-parse design (streaming/
target parser + shared bounded helpers) + D3 streaming
`parse_xml_bounded` (DTD/entity rejection, bounds during
parse) await F review disposition; A22 F decision is a
Step 6 entry criterion. Interim F position: pre-parse
streaming-bounds direction is consistent with SEC-16
intent; formal disposition at Step 6 review under a future
approved prompt (Track F implementation stopped). D-2
(2026-12-09): D commissioned bounded pre-parse/streaming
parser protection; **F disposition ACCEPTED 2026-12-09**
(`TRACK_F_DISPOSITION.md` SHA-256 `85347efc…`): A22 →
pass (locally verified), caps confirmed (500k/200/32 MiB/
JSON 500k+100); residuals accepted (libxml2 depth ordering,
HTML adversarial CPU 6–11 s — charge in SEC-18 reserve,
fragment stray-row not measured); F finding: one direct
`json.loads` at `html_engine.py:478` to route/justify
before Step 6 acceptance (does not reopen A22). Step 6
entry criterion satisfied; hosted not measured. Overnight
corrections (D `c8082bdc`) F-dispositioned ACCEPT
2026-12-10 (`79b8f188…`): ERR-195 raw_decode fix (caps
bind during extent scan; 16.3 MiB→0.00 MiB peak), ERR-202
prescan optimization (562-case differential, 0
divergences), ERR-196 redaction leaks closed locally
(traceback pre-render + retry-logger filter, canary-tested),
bounded deflate/stacked-gzip, 12 IP-matrix additions,
302-site bypass audit clean. A22 acceptance extends to
modified code; integrated/hosted closure evidence pending
§7 run. E: 0025 first in landing order +
size signal (R-4). Register: workspace goal files
cross-track register. Gate 5 contracts: pin
**GATE5_CONTRACTS_V3.1** (candidate `3492041`; amends V3
B70 `dd1ce47` SHA-256 `9688ee29…`, supersedes V2
`30b7a817…`, V1 `e2c78dae…`) —
§1 limiter contract (claim fencing, cooldowns), §8
invariants (merged lock order, migration allocation
0026–0035 with E 0025 canonical, role-guarded revokes;
privilege matrix identical under roles-first/roles-after
on PG16+PG17; positive grants remain F bootstrap/operator
patch at integration), B65 -02 clock-skew dispatch fix.
SEC-11/18 classification unchanged (local pass, hosted not
measured).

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
