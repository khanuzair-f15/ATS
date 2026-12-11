## 36. M24 residual advancement — epoch-manager automation, drill/vectors, definer + snapshot proofs (2026-12-11, JI-PROMPT-2026-12-10 parallel directive)

M24 residual workstream on `track-c/final-m24res` (base `b69a7c1`).
Full record: `c7-gate3-entry/m24res/M24_RESIDUAL_REPORT.md`.
Local commits only, no push; hosted untouched. Disposable
PG16 :55611 / PG17 :55612 (assembled integrated chain to
provisional 0036), synthetic data and synthetic secrets only —
every verdict is local-scope preparatory; M24's 41/41 local
integrated-disposable PASS (§33) is unchanged and not upgraded.

**Item 1 — epoch-manager automation implemented + proven.** The
§4.2 resolution path was missing (manual harness clearing only;
`skill_worker` had no write path to `skill_weights_epoch`).
Provisional migration `0036_c_epoch_manager` (down 0035; next C
landing slot after 0044) adds the definer surface:
`skill_live_df` (SQL re-derivation of live serving-base df hash +
N), `skill_epoch_resolve_suspect` (clear iff stored `(df_hash, N)`
equals the live recomputation — weights are a pure function of
`(df, N)`, so equality proves no revoked evidence is encoded;
else condemn `unsafe`), `skill_epoch_publish_fresh` (one-transaction
stage+flip, definer refuses df drift, empty base raises for the
epoch-0 sentinel, advisory-lock serialized, idempotent on identical
df). Worker-side resolver `artifacts/epoch_manager.py` resolves all
suspects before publishing (STOP-2 met by resolved state), then
publishes over the post-revoke df iff no servable current remains.
Proof PG16+PG17: revoke→condemn→fresh publish with absent-world
scores, unchanged-df clear, definer bypass denials, STOP-2
satisfied by resolution, concurrent resolvers converge to one
current; 0036 lifecycle PASS both engines.

**Items 2–3 — drill + vectors prepared.** `salt_rotation_drill.py`:
9-step synthetic PASS (≤24 h window enforced at provisioning check;
old kid rejected after window; service-path salt derivation restarts
pre-rotation cursors via fingerprint — recorded honestly).
`activation_vectors.json` + runner: 23 cursor vectors PASS
synthetic; 6 kill-switch vectors PASS on PG through the real
revoke/resolver paths. F re-runs both with production secrets at
activation (DEP-C-21); synthetic passes are not activation proof.

**Item 4 — definer re-verification.** Sec battery 21/21 both
engines on the 0036 tree; MERGE-02 derivation extension (5 tests):
publication ambiguity, skill-fold ordering, occurrence gates,
hash-prefix wrong-half, cluster scoping — all definer-rejected
where the worker union disagrees.

**Item 5 — SEC-16 API-layer snapshot proof.** Real
`MatchService.execute` (RR, `search_reader`) paused after the
epoch-state read and after the candidate count while a revocation
commits: in-flight page byte-identical to the pre-revoke baseline
both times (single snapshot, no mixing); next execution 503
`MATCH_EPOCH_RECOMPUTING`; pre-revoke cursor restarts
`EPOCH_UNSAFE`.

**Defects fixed in-scope:** RM-C-M24RES-01 — the match service read
candidates from `job` directly, but `search_reader` is deliberately
denied `job.skill_ids` (owner-conn harnesses masked the failure);
0036 adds the `match_candidate_job` security_barrier view and the
service reads through it (denial on `job` unchanged, battery
21/21); F confirms the production match-pool role at activation. RM-C-M24RES-02 —
service `_epoch_state_of` ranked dropped above unsafe, mislabelling
condemned-epoch cursor restarts `EPOCH_RETIRED` vs the SQL
authority's `EPOCH_UNSAFE`; reordered to mirror the authority,
regression-pinned.

**Counts:** offline m24res 13 passed; regressions 256 passed /
1 skipped; PG sec 21/21 + m24res 15/15 both engines; Ruff + Mypy
strict clean on touched files. No timing claims (light tests only;
cell contended by parallel tracks).

**Remaining (activation phase, unchanged gating):** 0036 landing
slot + renumber re-run; resolver scheduling wiring; F
production-secret drill/vector re-runs + env separation;
candidate-integrated definer re-run; kill-switch live-traffic
re-proof; hosted worker proof. Dictionary DO NOT ACTIVATE; Gate 4
activation disabled. Integration accepted: no. Production ready:
no.
