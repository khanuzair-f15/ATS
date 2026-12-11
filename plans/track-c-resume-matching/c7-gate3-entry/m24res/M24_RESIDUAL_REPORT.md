# Track C M24 Residual Report — activation-phase items advanced locally

**Directive:** JI-PROMPT-2026-12-10 parallel directive (Track C M24
residual cells, non-benchmark advancement). Worktree
`track-c-m24res`, branch `track-c/final-m24res` @ `b69a7c1` + this
work (local commits only, no push). Skills invoked: @ponytail,
@karpathy-guidelines, @supabase, @supabase_postgres_best_practices
(read in full before work).

**Scope discipline:** M24 stands 41/41 PASS at local
integrated-disposable scope (§33) and is **not upgraded** by this
work. Every proof below is local-scope preparatory evidence on
disposable PostgreSQL (PG16 :55611 / PG17 :55612, assembled
integrated chain to provisional 0036) with synthetic secrets where
secrets are involved. Synthetic-secret proofs are never activation
proof. Hosted production untouched (revision 0021, extraction off,
zero publication approvals — carried, not re-measured). No heavy
benchmarks run (perf agent owns scale).

## Verdicts

| # | Residual (§30) | Verdict | Activation step that remains |
|---|---|---|---|
| 1 | Epoch-manager §4.2 resolution automation proof | **LOCAL-PASS (preparatory)** — automation implemented + proven PG16/PG17 | Land 0036 (next C slot after 0044, coordinator allocation), wire resolver into the worker schedule, hosted re-proof under live revocation traffic |
| 2 | Salt rotation drill | **LOCAL-PASS (preparatory)** — drill script + synthetic run PASS | F runs `salt_rotation_drill.py` with production secrets at rotation; sets `previous_valid_until` = rotation + ≤24 h |
| 3 | Production-secret vector prep | **LOCAL-PASS (preparatory)** — 23 cursor + 6 kill-switch vectors PASS synthetic | F re-runs `run_activation_vectors.py` + `test_kill_switch_vectors_pg.py` with production secrets (DEP-C-21) + env-separation verification |
| 4 | Definer re-verification on merged tree (+0035/MERGE-02 extension) | **LOCAL-PASS (preparatory)** — sec battery 21/21 both engines on the 0036 tree + 5 derivation extension tests | Re-run on the candidate-integrated tree after 0036 lands (renumber re-run, §34.2 checklist) |
| 5 | Gate 4 worker snapshot-contract proof (SEC-16 API layer) | **LOCAL-PASS (preparatory)** — single-snapshot proven under concurrent revoke at both pause points | Hosted re-proof under live traffic with the production match pool role (see RM-C-M24RES-01) |
| — | Kill-switch re-proof under live traffic (§30) | **BLOCKED_APPROVAL** (unchanged) | Live-traffic latency + 503 mapping proof at activation; local kill-switch vectors (KS-01…06) are preparatory only |

## Item 1 — Epoch-manager automation (implemented)

The automation code was missing: suspect *marking* is trigger-driven
since 0035, but resolution existed only as manual operator UPDATEs in
harnesses (§32), and `skill_worker` held SELECT-only on
`skill_weights_epoch` — no automated write path existed at all.

Implemented, minimal and definer-verified (SEC-18 pattern: worker
proposes, definer decides):

- **Migration `0036_c_epoch_manager`** (provisional; down
  `0035_c_epoch_suspect_atomicity`): `skill_live_df` (SQL
  re-derivation of the live serving-base df hash + N over the
  dict-valid registry, canonical `"<sid>:<df>;"` form),
  `skill_epoch_resolve_suspect` (the §4.2 safety determination —
  clear to `pre_suspect_status` iff stored `(df_vector_hash, N)`
  exactly equals the live recomputation, else condemn `unsafe` with
  `unsafe_reason='m22_4_2_df_mismatch'`; idempotent `not_suspect`),
  `skill_epoch_publish_fresh` (stage+flip in one transaction,
  definer re-derives df and refuses drift, empty base raises for the
  epoch-0 sentinel, advisory-lock serialized, idempotent when a
  current epoch already carries the derived `(df, N)`). EXECUTE
  granted to `skill_worker` only; `skill_live_df` internal.
  Upgrade/downgrade/re-upgrade lifecycle PASS both engines.
- **`src/jobindex/skills/artifacts/epoch_manager.py`**: worker-side
  resolver (`resolve_suspects`) over an `EpochManagerStore` protocol
  — resolve all suspects first (STOP-2 satisfied by resolved state,
  never manual clearing), then publish a fresh epoch over the
  post-revoke df iff no servable current remains; bounded drift/
  epoch-race retries; empty base → sentinel, no publish.
  `safety_decision` mirrors the definer rule (Python≡SQL, pinned by
  test). Canonical `input_fingerprint` / `permission_fingerprint`
  derivations bind the published epoch to its inputs and permission
  snapshot.
- **Proof** (`test_epoch_manager_pg.py`, 6 tests × PG16/PG17):
  SQL≡Python live-df hash; revoke → suspect → automated condemn +
  fresh publish with scores exactly equal to the absent world (no
  manual UPDATE anywhere in the file); revoke with unchanged df →
  `cleared_current`, serving resumes without publish; worker cannot
  bypass (direct UPDATE denied, `skill_live_df` denied, forged df
  hash refused as drift); STOP-2: direct publish refused with two
  suspects, resolver resolves both then publishes; concurrent
  resolvers converge to exactly one current carrying the live df.
  Offline resolver logic: 10 tests (decision rule, ordering,
  sentinel, idempotency, bounded retries, fingerprint binding).

Safety argument, stated once: weights are a pure function of
`(df, N)`; the live base is exactly the servable set
(provenance-current, match-eligible, open, canonical — revoked jobs
leave it in the revoking transaction), so `(df, N)` equality with
the live recomputation proves the suspect epoch's weights encode no
revoked evidence. Freshness (recompute drain) is not load-bearing
for safety; run the resolver after recompute convergence for
freshest df, but a stale-but-safe clear is impossible by
construction.

## Item 2 — Salt rotation drill

`salt_rotation_drill.py` (9 steps, synthetic run PASS,
`drill_record_synthetic.json`): pre-rotation cursor validates;
provisioning check refuses a dual-verify window > 24 h (F-3B-8);
kid-A cursor validates inside the window at a fixed salt and at the
deadline, rejected `MATCH_CURSOR_INVALID` one second after;
**service-path semantics recorded honestly**: the per-session salt
derives from the current bundle (`session_salt_for`), so rotation
changes every salt and pre-rotation cursors restart immediately via
`MATCH_CURSOR_SKILL_SET_CHANGED` — the dual-verify window bounds
old-kid MAC acceptance, but the salt change is what restarts service
cursors (fail-closed by design, matching the service docstring);
post-rotation kid-B cursors validate; session-token rotation
restarts cursors the same way. Note: `KeyRing` enforces an explicit
deadline (unbounded windows unconstructible) but cannot enforce the
≤24 h duration without a rotation timestamp — the drill's
provisioning check is the enforcement point F must satisfy; no
frozen-contract change made.

## Item 3 — Activation vector set

`activation_vectors.json` (version 1, no secret material in file):
23 cursor vectors (valid, per-field tamper ×7, kid confusion,
unknown kid, cross-session, skill-set/filter change, epoch states
suspect/unsafe/retired/unknown/superseded-safe, dict retired,
previous-kid in/after window, non-canonical encoding, MAC bitflip)
+ 6 kill-switch vectors (page1/cursor × suspect/unsafe, resolver
restores serving, current serves). `run_activation_vectors.py`
injects secrets from `JOBINDEX_VECTOR_SECRET_CURRENT/PREVIOUS`;
synthetic run 23/23 PASS (`vector_record_synthetic.json`).
Kill-switch vectors execute against the real service on PG
(`test_kill_switch_vectors_pg.py`, KS-01…06 all match expected
status+code on both engines, driven through the real 0035 revoke
path and the 0036 resolver). F re-runs both with production secrets
at activation; env-separation verification remains F's DEP-C-21
runbook step.

## Item 4 — Definer re-verification + MERGE-02 extension

Sec battery re-run on the merged tree extended to 0036:
**21/21 PG16, 21/21 PG17** (same count as §32; the battery is
unchanged, the tree gained 0036 + the service mapping fix below).
Extension (`test_definer_derivation_pg.py`, 5 tests × both engines)
covers the MERGE-02 derivation alignments the battery did not pin:
publication-fold ambiguity (latest group with a non-approve decision
fails closed), skill-fold latest-`recorded_seq` ordering, the four
per-occurrence gates (empty `apply_urls`, `is_live=false`,
non-success extraction state, dictionary-pin mismatch), the
hash-prefix wrong-half exclusion (bytes 17–32 of the job sha256 do
not satisfy the 16-byte pin), and cluster scoping (restricted member
excluded, cross-cluster evidence rejected). Every case asserts the
definer's re-derivation rejects a disagreeing worker union.

## Item 5 — SEC-16 snapshot contract at the API layer

`test_snapshot_concurrency_pg.py` (3 tests × both engines) drives
the real `MatchService.execute` (REPEATABLE READ, `search_reader`
connection) with a pausing connection wrapper. A revocation commits
mid-execution at two pause points — after the epoch-state read and
after the candidate-count read. In both, the in-flight page is
byte-identical to the pre-revoke baseline (same epoch, same rows,
same scores; the revoked job still present under the snapshot's
weights), proving epoch state and candidates come from one snapshot
— no mixed state in either direction. The next execution fails
closed 503 `MATCH_EPOCH_RECOMPUTING` (revocation applies exactly at
the snapshot boundary), and a pre-revoke cursor restarts 400
`MATCH_CURSOR_EPOCH_UNSAFE`. The definer-side SEC-16 closure
(0035) remains load-bearing for recompute; this proves the
API-layer defence-in-depth half.

## Defects found and fixed in-scope

- **RM-C-M24RES-01 (activation blocker, fixed in 0036):** the match
  service read candidate rows from `job` directly, but
  `search_reader` holds no SELECT on `job.skill_ids` — a deliberate
  reader-surface denial (eligible skills reach the reader only
  through views; the sec battery asserts the denial). A match pool
  running as `search_reader` (own `JOBINDEX_MATCH_DATABASE_URL`)
  failed candidate generation with permission denied; Gate 4/Gate 5
  harnesses used owner connections, so the gap never surfaced. A
  first fix attempt (column grant) was correctly rejected by the
  sec battery's denial test. 0036 instead adds the
  `match_candidate_job` security_barrier view (eligibility
  predicates enforced DB-side, no active-dict pin so pinned
  dictionaries stay servable) granted to `search_reader`, and the
  service reads candidates through it; the denial on `job` itself
  is unchanged and the battery passes 21/21. Item-5/KS proofs run
  as `search_reader`. F to confirm the production match-pool role
  at activation.
- **RM-C-M24RES-02 (fixed in `service.py`):** `_epoch_state_of`
  ranked dropped/retired above suspect/unsafe, so a condemned
  (dropped-because-unsafe) epoch's cursors restarted as benign
  `EPOCH_RETIRED` instead of `EPOCH_UNSAFE`, diverging from the SQL
  authority `skill_epoch_cursor_state` and `loader.classify_epoch_state`
  (both rank suspect/unsafe first). Mapping reordered to mirror the
  authority; regression test pins Python≡SQL ordering. Both codes
  are fail-closed restarts — no serving impact — but the safety
  signal was being mislabelled.

## Evidence

- Harness: `run_m24res.py` (own clusters :55611/:55612, assembled
  integrated chain E 0025 → B 0026–0035 → F → C 0033/0034/0035/0036,
  explicit-revision upgrades, 0036 lifecycle asserted).
  Results: `m24res_results_pg16.json`, `m24res_results_pg17.json`
  (per-case statuses recorded).
- Offline: `tests/skills/m24res/` 13 passed (resolver logic, drill,
  vectors, mapping regression). Regressions: matching cursor/API +
  artefacts + sec offline 256 passed / 1 skipped; Ruff clean
  (`src/jobindex/skills`, `tests/skills/m24res`, 0036); Mypy strict
  clean on touched src files.
- PG: sec battery 21/21 both engines; m24res PG proofs 15/15 both
  engines (6 epoch-manager + 5 derivation + 3 snapshot + 1
  kill-switch vector suite).
- Contention: cell load shared with parallel tracks throughout;
  no timing claims made or needed (light tests only, per directive).

## Register deltas (proposed)

- §30 BLOCKED_APPROVAL list: "epoch-manager §4.2 resolution
  automation proof" → automation implemented + locally proven;
  residual is landing + hosted re-proof (not a proof gap).
  "Salt rotation drill" → drill scripted + synthetic PASS; residual
  is the production-secret run. "C6/F vector re-runs with
  production secrets" → vector set generated + synthetic PASS;
  residual is F's production re-run. "Definer-hardening
  re-verification after 0035 lands" → re-verified on the 0036 tree
  locally; residual is the candidate-integrated re-run after
  landing. "Gate 4 worker proof" → API-layer snapshot half proven
  locally; hosted worker proof remains. "Kill-switch re-proof under
  live traffic" → unchanged BLOCKED_APPROVAL.
- New: RM-C-M24RES-01 (candidate view, fixed in 0036 — closes at
  landing + F pool-role confirmation), RM-C-M24RES-02 (epoch-state
  mapping order, fixed + regression-pinned).
- Migration landing map (§34.2): 0036 takes the next C slot after
  0044 (0045 if the map is unchanged) — coordinator allocation;
  renumber + lineage re-run + schema-parity check at landing. ORM
  parity: 0036 adds functions + one view only (no tables/columns),
  so ORM diff remains 0 by construction; verify at landing.

## Decisions needed from Uzair

None for this work unit. Downstream decisions already tracked:
0036 landing slot allocation (coordinator, with the C landing
batch), F production-secret drill/vector re-runs at activation,
match-pool role confirmation (F, activation phase).

Integration accepted: no. Production ready: no. Dictionary DO NOT
ACTIVATE; Gate 4 activation disabled; hosted untouched.
