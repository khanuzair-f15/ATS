# Track C Workstream E — Security / Adversarial Verification Report

**Directive:** Uzair overnight directive 2026-12-10, Workstream E; remediation
follow-up same night (fix verified defects with regression tests).
**Worktree:** `track-c-sec` (branch `track-c/overnight-sec`), verification at
`58c8bfe`, remediation commit on top. Local commits only; no push.
**Scope:** C6 security surface (cursor hardening, API-boundary validation, admission
interface, logging allowlist), M22 epoch/cursor security, M23 permission model
(0 classes permitted — synthetic only), F cursor-secret ops (DEP-C-21) with C6 test
vectors, migrated schema 0033/0034 (RLS, `skill_worker`, definer paths), S11 artefact
loader fail-closed behaviour. Remediation adds provisional migration
`0035_c_epoch_suspect_atomicity` (down `0034_c_skill_evidence`; number provisional —
central allocation at landing) closing RM-C-SEC-01/15/16/17/18, plus the
RM-C-SEC-15 Python clamp and RM-C-SEC-23 lookup filter.
**Skills invoked:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices (read in full before work).
**Environments:** offline (pure Python) + disposable PG16 (:55561) / PG17 (:55562),
chain tree upgraded revision-by-revision to `0035_c_epoch_suspect_atomicity` with a
0035 downgrade-to-0034 / re-upgrade lifecycle check on both engines. Hosted Supabase
untouched; no production credentials. `cursor.py` not modified (Gate 3b owns it
concurrently); cursor findings RM-C-SEC-11..14 stay xfail-pinned for coordinator merge.
**Merge disposition (§32):** all four FIXED and un-xfailed on the merged tree — see
each finding below; the xfail-era counts in §1 are the historical battery record.

## 1. Test inventory and counts

| Suite | Location | PG16 | PG17 | Offline |
|---|---|---|---|---|
| Adversarial offline battery | `tests/skills/security/test_sec_cursor.py`, `test_sec_artifacts.py` | — | — | 79 passed, 14 xfailed (Gate 3b cursor findings), 0 failed |
| Adversarial PG battery (post-0035) | `tests/skills/security/test_sec_pg.py` via `sec-e/run_sec_pg.py` | 20 passed (16.16) | 20 passed (17.12) | — |
| Migration 0035 lifecycle | `sec-e/run_sec_pg.py` (upgrade → downgrade 0034 → re-upgrade, object assertions) | PASS | PASS | — |
| Regression: matching + fold + codec + artefacts + S11 loader | `tests/skills/matching/`, `test_approval_fold.py`, `test_occurrence_codec.py`, `tests/skills/artifacts/`, `tests/skills/s11_m24/test_artifact_loader.py` | — | — | 211 passed, 4 skipped (db/PG-smoke DSNs) |
| Regression: dictionary loader + extraction integration | `tests/skills/dictionary/test_loader_and_gates.py`, `test_dictionary_extraction_integration.py` | — | — | included in 96 passed with the offline battery run (79 + 17), 14 xfailed |

Pre-remediation baseline for comparison: PG battery 19/19 on both engines at 0034;
the 0035 battery is 20 tests (19 baseline tests with characterised findings
converted to regressions, plus `test_suspect_marking_event_matrix`).

Battery coverage per directive: restricted-evidence differential oracle (presence,
scores, rankings, counts, rarity weights); revocation races (read/recompute/
pagination); epoch invalidation + historical-epoch cursor attacks; cursor tampering
(bit flips, kid confusion, payload range abuse, cross-session replay, fingerprint
forgery); skill-ID enumeration (unknown/retired/restricted indistinguishability +
timing sanity); privilege bypass (reader/worker escalation, definer abuse, RLS/view
bypass); quota bypass (admission races, starvation, retry abuse); resource exhaustion
(oversized arrays, deep pagination, cancellation); artefact corruption/version
mismatch (truncated, hash, stale, mixed-version); sensitive-logging capture scan;
F/C6 vectors re-run against the migrated schema (SQL-backed epoch state).

## 2. Findings register (RM-C-SEC)

Severity: HIGH = restricted-evidence leakage or integrity loss reachable in the
serving design; MEDIUM = reachable defect needing a bounded fix or a Gate 4 contract;
LOW = hardening / defence-in-depth.

### RM-C-SEC-01 — HIGH — Epoch suspect-marking is not atomic with revocation (weights-channel leak window) — FIXED (0035)
- **Repro (pre-fix):** PG `test_revocation_weights_window_characterised`. Publish epoch with df
  including job J1 (source P). Revoke P's skill approval: J1 is stale-marked and
  leaves `match_eligible_job` in the same transaction (presence closed), but epoch 1
  remains `current` and `skill_epoch_cursor_state(11,1)='current'`. Scores of
  surviving eligible jobs under epoch 1 still use rarity weights whose df counts
  revoked evidence; a multi-skill differential (restricted-present vs absent world)
  distinguishes the worlds until an epoch transition marks the epoch suspect.
- **Root cause:** M22 §2.3/§4 requires revoke-direction permission commits to move
  current/superseded-safe epochs to `suspect`. Migrations 0033/0034 stale-mark jobs
  on approval/permission events but never touch `skill_weights_epoch.status`;
  suspect-marking is left to a future epoch manager with unbounded latency.
- **Fix (migration 0035, provisional number — central allocation at landing):**
  SECURITY DEFINER `skill_epoch_suspect_mark()` + trigger set marking every undropped
  `current`/`superseded` epoch `suspect` (`pre_suspect_status` preserved,
  `suspect_at` stamped) in the SAME transaction as: skill/publication `revoke`
  insert, M23 basis withdrawal from `permitted`, occurrence purge flag set,
  transition to `permission_blocked`, occurrence DELETE, and `source_id`/`job_id`
  reassignment. `skill_epoch_cursor_state` already maps `suspect` to unservable
  (cursor `EPOCH_UNSAFE`, loader refusal), so revoked-evidence weights stop serving
  at the revoking commit. Corpus additions and non-permission churn (occurrence
  INSERT, extraction re-runs, listing expiry, job closure) deliberately do not
  suspect-mark: M22 §2.3 ties suspect to revoke-direction permission commits, and
  additions can only make df stale in the undercount direction (refreshed at the
  next epoch publish), never leak restricted evidence. Grant-direction events never
  auto-clear a suspect epoch; §4.2 resolution (clear vs condemn) remains the epoch
  manager's job. Page-1 503 mapping at the API layer remains Gate 4's duty; the
  schema/servability layer now makes suspect epochs unservable atomically.
- **Regression:** `test_revocation_suspect_atomic_differential` (servability flips
  inside the revoking transaction and in the next; cursor refused `EPOCH_UNSAFE`;
  fresh epoch published over post-revoke df scores exactly as the absent world),
  `test_suspect_marking_event_matrix` (all trigger events + grant/addition
  non-events + superseded-safe marking with `pre_suspect_status` preserved),
  pagination kill-switch now fires with no manual marking.
- **Disposition:** FIXED at the schema/servability layer (0035, local commit;
  central number allocation + landing still coordinator-owned). Residual:
  suspect-marking updates epoch rows inside the revoking transaction; a concurrent
  epoch publish can deadlock with a revocation, in which case PG aborts one
  transaction (fail-closed — the revoke simply has not committed).

### RM-C-SEC-02 — MEDIUM — Bundle path traversal via manifest file names — FIXED
- `read_bundle_file` joined `bundle_dir / name` unchecked: a crafted manifest with
  `artifact_file="../outside.json"` (or an absolute path) read outside the bundle.
  SHA-vs-pointer checks bounded impact, but confinement is the loader's job.
- **Fix:** names must be relative and resolve inside the bundle directory
  (`manifest.py: read_bundle_file`). Regression: `test_bundle_path_traversal_refused`,
  `test_manifest_traversal_name_refused`.

### RM-C-SEC-03 — MEDIUM — Unbounded bundle file read (load-time OOM) — FIXED
- Artefact/registry/manifest files were read whole with no size cap before hashing.
- **Fix:** 256 MiB cap (real dictionary v1 ≈ 22 MiB) checked via `stat` before read.
  Regression: `test_oversized_bundle_file_refused`.

### RM-C-SEC-04 — MEDIUM — Duplicate JSON keys accepted; nesting bombs escaped as RecursionError — FIXED
- `json.loads` last-wins semantics let two parsers disagree on a manifest/weights
  artefact (mixed-version worker risk); deeply nested JSON raised `RecursionError`,
  escaping the `ArtifactError` fail-closed contract.
- **Fix:** duplicate-key rejection + `RecursionError` → `CorruptArtifactError` in
  manifest and weights parsing. Regression: `test_duplicate_json_keys_refused`,
  `test_deeply_nested_json_refused_cleanly`, `test_weights_duplicate_keys_and_nesting_refused`.

### RM-C-SEC-05 — MEDIUM — Pointer-less `load_dictionary` accepted self-consistent forged bundles — FIXED
- `pointer=None` skipped PG SHA/pin verification; any caller serving that snapshot
  would serve unverified data. `ArtifactGate` always passed a pointer, but the API
  allowed the unsafe path.
- **Fix:** `pointer` is now a required keyword; all in-repo call sites updated
  (tests use an honest manifest-derived pointer). Regression:
  `test_pointer_is_required`, `test_forged_self_consistent_bundle_refused_by_pointer`.

### RM-C-SEC-06 — LOW — Malformed payload types escaped as TypeError/AttributeError — FIXED
- Non-int `retired_in`, non-dict section entries, bool skill IDs, and non-int
  `normalization_version` could escape `verify_manifest` as bare `TypeError`/
  `AttributeError` instead of `ArtifactError`.
- **Fix:** strict type guards in `check_id_stability`, `compute_counts_and_gates`,
  `verify_manifest`, and manifest `from_json_dict`. Regression:
  `test_malformed_payload_types_refused_cleanly`.

### RM-C-SEC-07 — MEDIUM — Weights verification leaked formula ValueErrors; lax integer parsing — FIXED
- `verify_weights_artifact` propagated `idf_weight` `ValueError` for df > N / N = 0
  (callers treating `ArtifactError` as fail-closed would 500 instead); parsing
  accepted bool/str/float df values and non-canonical skill keys (`" 101"`).
- **Fix:** formula errors wrapped as `CorruptArtifactError`; strict-int parsing
  (bool/float/str rejected), canonical skill keys, `[df, weight]` pair shape.
  Builder-side `derive_weights_artifact` keeps loud `ValueError` (trusted code).
  Regression: `test_weights_bad_scalars_refused_cleanly`,
  `test_weights_df_above_n_refused_cleanly`, `test_weights_negative_and_bool_df_refused`,
  `test_weights_noncanonical_skill_key_refused`.

### RM-C-SEC-08 — LOW — Retired skills surfaced through aliases in picker/extraction indexes — FIXED
- `load_dictionary` excluded retired skills' labels from the picker but still indexed
  their (non-retired) aliases, so `search_labels("perl")` returned retired skill 104
  in dict v12 — retired/unknown were distinguishable.
- **Fix:** aliases whose owning skill is retired are skipped in both indexes.
  Regression: `test_picker_excludes_retired_skills`,
  `test_picker_unknown_and_retired_indistinguishable`.

### RM-C-SEC-09 — LOW — Codec decode unbounded; SQL twin quadratic — FIXED (Python) / proposed (SQL)
- Python `occurrence_codec.decode` accepted arbitrarily large stored `bytea`
  (untrusted at recompute). SQL `skill_ids_enc_decode` appends with `||` (quadratic)
  and has no length cap; the write trigger decodes worker-supplied bytes.
- **Fix (Python):** 1 MiB input cap + 100k decoded-skill cap, fail-closed.
  Regression: `test_codec_oversized_input_refused`, `test_codec_adversarial_inputs`.
- **Proposed (SQL, coordinator):** cap `octet_length` in the registry-check path
  (e.g. reject enc > 256 KiB) and/or build the array via `array_agg` over a
  generated series to remove quadratic behaviour.

### RM-C-SEC-11 — LOW — Cursor base64 malleability — FIXED (§32)
- **Fix:** `_parse_structure` re-encodes both segments and rejects any cursor whose
  segments differ from the canonical encoding (non-alphabet chars, padding bits).
  Regression: the two evidence tests, un-xfailed and passing.
- `_b64url_decode` uses non-validating decode: inserting non-alphabet characters in
  multiples of 4, or flipping unused padding bits in the final character, yields a
  different cursor string that decodes to identical bytes and validates (MAC is over
  decoded bytes). No forgery results, but signed tokens should have one canonical
  form (cache/audit identity, duplicate-cursor confusion).
- **Evidence:** `test_b64_non_alphabet_chars_rejected`,
  `test_b64_padding_bit_variant_rejected` (xfail strict).
- **Recommended fix (Gate 3b):** validate alphabet + canonical re-encoding equality
  in `_parse_structure`.

### RM-C-SEC-12 — LOW — Cursor payload ranges unbounded; mint accepts unvalidatable positions — FIXED (§32)
- **Fix:** Gate 4 range hardening (dv/we int32, fv ≤64 chars, fh 64-hex, mint-time
  `CursorPosition` validation) plus the F-3B-7 pin: `job_id` is a `UUID.int`
  (0 ≤ job_id < 2¹²⁸), so the abuse cases are −1, 2¹²⁸ and UUID text — 0 and 2⁶³
  are valid values, not abuse. Regression: evidence tests un-xfailed and passing.
- `_parse_payload` bounds only `score` and fingerprint length; `dv`/`we`/`job_id`
  accept negatives and >int32 values, `fv`/`fh` accept arbitrary strings. MAC gating
  makes this server-mint abuse only, but `mint_cursor` also accepts `score > 10000`
  or `job_id <= 0`, minting cursors its own validator rejects.
- **Evidence:** `test_resigned_payload_range_abuse_rejected`,
  `test_mint_rejects_out_of_range_position` (xfail strict).
- **Recommended fix (Gate 3b):** range-check dv/we/job_id (positive int32), fv
  (known formula versions), fh (64-hex); validate `CursorPosition` at mint.

### RM-C-SEC-13 — LOW — Previous kid valid indefinitely when rotation window is None — FIXED (§32)
- **Fix:** F-3B-8 (`45a4dca`) — `KeyRing` refuses construction with a previous kid and
  no finite window, stronger than expiry. Regression:
  `test_previous_kid_without_window_expires` un-xfailed (asserts `ValueError`).
- `KeyRing.lookup` treats `previous_valid_until=None` as unbounded: a forgotten
  window leaves the retired kid servable forever.
- **Evidence:** `test_previous_kid_without_window_expires` (xfail strict).
- **Recommended fix:** require a finite window when `previous` is set (code), and
  F runbook sets it at rotation (ops).

### RM-C-SEC-14 — LOW — Bare ValueError / struct.error escape cursor validation — FIXED (§32)
- **Fix:** `validate_cursor` maps fingerprint/filter canonicalisation failures to
  `CODE_SKILL_SET_CHANGED`; int32 range-check before packing (no `struct.error`
  escape). Regression: evidence tests un-xfailed + new
  `test_validate_maps_noncanonicalizable_filters_to_skill_set_changed`.
- Oversized skill sets raise `ValueError` from `canonical_skill_ids` mid-validation
  (not `MatchCursorError`); `dict_version` outside int32 raises `struct.error` in
  `compute_fingerprint`. The API boundary must map these; today the contract is
  implicit.
- **Evidence:** `test_oversized_skill_set_yields_cursor_error`,
  `test_dict_version_outside_int32_yields_value_error` (xfail strict).
- **Recommended fix (Gate 3b):** map canonicalisation failures to
  `CODE_SKILL_SET_CHANGED` inside `validate_cursor` after MAC verification, and
  range-check `dict_version` before packing.

### RM-C-SEC-15 — LOW — Future `superseded_at` classifies superseded-safe (Python ≡ SQL) — FIXED
- Both `classify_epoch_state` and `skill_epoch_cursor_state` treated
  `now - superseded_at <= 24h` as servable, including negative deltas.
  `superseded_at` is PG-written, so exploitation needs an owner write or clock skew.
- **Fix:** fail-closed clamp in both (`superseded_at > now` → `retired`): Python
  `classify_epoch_state` and SQL `skill_epoch_cursor_state` (0035).
- **Regression:** `test_epoch_future_superseded_at_fails_closed` (offline, incl.
  exactly-at-now boundary); PG epoch-4 future-superseded parity in
  `test_f_vectors_against_sql_epoch_state`.

### RM-C-SEC-16 — MEDIUM — Mixed-snapshot recompute race can write revoked evidence — FIXED (0035, definer-side)
- **Repro (pre-fix):** PG `test_mixed_snapshot_recompute_race_characterised`. Worker reads the
  fold (pre-revoke), revoke commits (epoch +1), worker reads the fresh epoch and
  CAS-writes the stale union with `eligible=true` → revoked evidence serves. The
  CAS protects only same-epoch races; it cannot detect a stale fold paired with a
  fresh epoch.
- **Fix (0035):** single-snapshot discipline is enforced definer-side.
  `skill_recompute_write` locks the job row (`FOR UPDATE`), CAS-checks the epoch
  under that lock, and only then re-derives the eligible union from occurrence
  evidence + approval folds. Every stale-mark path (revoke, basis change,
  occurrence mutation, dict flip, canonical seam) funnels through an UPDATE of
  that same job row, so a concurrent revocation either commits before the lock
  (epoch moved and/or re-derivation sees it) or waits for the recompute to commit
  and stale-marks immediately after. A pre-revoke fold paired with a post-revoke
  epoch is rejected as a union mismatch.
- **Regression:** `test_mixed_snapshot_recompute_race_closed` (stale fold + fresh
  epoch rejected; honest post-revoke recompute derives the empty union;
  recompute-then-revoke order stale-marks).
- **Disposition:** FIXED at the schema layer. The Gate 4 worker single-snapshot
  contract remains recommended (it avoids wasted recomputes) but is no longer
  load-bearing for correctness.

### RM-C-SEC-17 — MEDIUM — Occurrence `source_id` reassignment does not stale-mark — FIXED (0035)
- **Repro (pre-fix):** PG `test_basis_flip_and_occurrence_reassignment`. Owner-path
  `UPDATE job_occurrence SET source_id=<restricted>` leaves the job eligible with
  the old source's union serving. `trg_occurrence_stale_mark_update` listed
  `is_live, skill_ids_enc, skill_dict_version, skill_extraction_state,
  skill_description_hash, skill_purge_required, apply_urls, job_id` — not `source_id`.
  `skill_worker` cannot exploit this (column grant excludes `source_id`, verified);
  ingestion/owner writes can.
- **Fix (0035):** `source_id` added to the stale-mark trigger's UPDATE OF list;
  reassignment also suspect-marks weights epochs (evidence reattribution is
  revoke-direction for df).
- **Regression:** `test_basis_flip_and_occurrence_reassignment` (reassignment to a
  restricted source stale-marks same-transaction, recompute derives the empty
  union; reassignment back stale-marks again and recompute restores serving).
- **Disposition:** FIXED.

### RM-C-SEC-18 — MEDIUM — Definer recompute trusts worker fold/union; no union cardinality cap (trust boundary) — FIXED (0035, strong form)
- **Repro (pre-fix):** PG `test_definer_recompute_abuse_characterised`. `skill_worker` called
  `skill_recompute_write` with union `[103]` (restricted-only evidence) and
  `eligible=true` → job served. A 5001-element duplicated union was accepted
  (`job_skill_count=5001`): the registry trigger checks membership, not cardinality
  or duplication. The definer did clamp canonical/open, CAS epoch, active dict,
  and registry validity (unknown/future ids rejected — verified).
- **Assessment:** the reader surface is unaffected (reader cannot call the definer —
  verified). This was the worker trust boundary: worker compromise or a fold bug
  becomes match-integrity loss, and oversized unions are a storage/GIN DoS vector.
- **Fix (0035, strong form (3) plus (1)):** `skill_recompute_write` now
  (a) rejects NULL unions, non-16-byte fingerprints, non-strictly-increasing
  (duplicated/unsorted) unions, and unions larger than the dict-valid registry;
  (b) re-derives the eligible union in SQL (`skill_derive_eligible_union`: live
  occurrences with apply URLs, success extraction at the pinned dict version and
  current description hash, decoded skills, source passing both approval folds —
  skill key by `recorded_seq`, publication key by latest
  `(decided_at, recorded_at)` group with ambiguity fail-closed — and M23 basis
  `permitted`); (c) rejects any worker union differing from the derivation, so
  restricted-only and otherwise non-derivable unions cannot be written;
  (d) clamps eligibility to canonical-open AND non-empty derived union. The
  stored union is the definer's derivation, not the worker's bytes.
  `p_fingerprint` remains a worker-supplied provenance hint (shape enforced);
  integrity no longer depends on it, so hardening step (2) is subsumed rather
  than implemented as a fingerprint-format check.
- **Residual trust boundary (honest):** the worker still owns extraction — it
  writes `skill_ids_enc` under registry checks, so a compromised worker can
  mis-extract a permitted source's own description (bounded by the description
  hash pin and registry validity) — and chooses when to recompute. It cannot
  invent skills, sources, approvals, or eligibility. Derivation decodes the
  job's own success-state occurrences only; the SQL codec's quadratic decode
  (RM-C-SEC-09 SQL half) remains a bounded per-job cost, still proposed.
- **Regression:** `test_definer_recompute_hardening` (restricted-only, underivable,
  duplicated, unsorted, over-cap, unknown-id, and null-fingerprint writes all
  rejected; honest derivations write; CAS-miss still returns 0; closed-job clamp).
- **Disposition:** FIXED at the schema layer.

### RM-C-SEC-19 — LOW — Admission bound has no per-principal fairness; fixed Retry-After
- The 2-slot global bound held under thread/PG races, cancellation, and connection
  loss (verified). One principal can still monopolise both slots with a retry loop,
  and `Retry-After: 1` without jitter synchronises retries. Fairness belongs to the
  upstream per-principal limiter (Track B composition, Gate 4); add jitter at the
  API mapping. Not a bound bypass.

### RM-C-SEC-20 — LOW — Deep-pagination cost is O(E) per page by design
- Keyset correctness verified (SQL ≡ Python incl. NULL region, 1500-row page-size-1
  walk, adversarial cursor positions). Page cost is O(E) because scores are
  computed; page-size caps and per-session page budgets are Gate 4 API duties.
  Admission (≤2 concurrent) bounds global impact meanwhile.

### RM-C-SEC-21 — INFO — Owner-trust boundary (documented, not counted as pass)
- RLS is enabled without FORCE: the table owner bypasses policies.
  `match_eligible_job` is an owner-privilege `security_barrier` view — verified to
  expose exactly its predicate rows to `search_reader`, including under a
  reader-defined function probe. `job_occurrence_decoded_skill_ids` is worker-only
  (reader denied — verified). Owner compromise is out of scope for these proofs.

### RM-C-SEC-22 — LOW — Staging trusts `staged.manifest` counts
- `stage_and_activate` checks gates/pins against the staged manifest; a hand-built
  manifest with lying counts could stage, but flip verification and the loader
  recompute counts from bytes and refuse (verified: dishonest/partial pins refused
  at load and at gate). Gate 4 duty: stage only manifests produced by
  `build_manifest`/`verify_manifest` over the staged bytes.

### RM-C-SEC-23 — LOW — `dictionary.lookup` returns retired-skill aliases — FIXED
- The build-dir dictionary loader's `lookup` did not filter retired skills;
  extraction had to filter to `visible_skill_ids()` itself (DB registry check is
  the backstop — writes of retired ids are rejected).
- **Fix:** `Dictionary.lookup` now returns only aliases whose owning skill is
  visible at the dictionary version (retired and not-yet-introduced skills are
  indistinguishable from unknown through lookup); the full alias tuple remains
  available as build data.
- **Regression:** `test_lookup_excludes_retired_skill_aliases`
  (`tests/skills/dictionary/test_loader_and_gates.py`); extraction integration
  suite green.

## 3. Verified properties (no finding)

- **Differential oracle:** restricted-present vs restricted-absent worlds are
  indistinguishable in view presence, `skill_ids`, `job_skill_count`, candidate
  sets, and scores under eligible-base df — offline and on PG16/PG17. The oracle
  has teeth: counting restricted evidence in df (all-base) is detected.
- **Enumeration:** unknown vs retired vs restricted-only skill IDs produce identical
  scores/candidates (df=0 max-weight equivalence); picker returns `()` for all
  three after RM-C-SEC-08; timing sanity ratio within bound (labelled sanity, not
  a side-channel proof).
- **Revocation presence + weights atomicity (0035):** skill revoke, publication
  revoke, basis withdrawal, occurrence purge/delete/reassignment stale-mark jobs
  AND suspect-mark current/superseded weights epochs in the same transaction;
  CAS defeats stale recompute in both orders; basis restoration never
  auto-eligibles; definer re-derivation rejects pre-revoke folds paired with
  post-revoke epochs (mixed-snapshot window closed).
- **Cursor:** per-byte payload/MAC bit flips rejected; kid confusion rejected;
  cross-session replay → `SKILL_SET_CHANGED`; fingerprint forgery rejected;
  fingerprint cannot serve as MAC (domain separation); forgery cannot elicit
  epoch/dict codes (MAC before semantics); historical epochs map to W4 codes;
  superseded-safe pinned sessions serve.
- **Epoch parity:** Python `classify_epoch_state` ≡ SQL `skill_epoch_cursor_state`
  across seeded states incl. 24h boundary (PG16/PG17).
- **Privilege matrix:** reader denied direct table reads, decode, definer writes,
  stale-mark, epoch updates, role escalation; worker denied direct `job` writes,
  `source_id`/basis writes, approval inserts, role escalation; unprivileged role
  denied epoch-state execute (fail-closed by denial).
- **Admission:** exactly 2 slots under races; slot freed by rollback, cancellation,
  and connection loss; outside-transaction acquire refuses loudly.
- **Artefacts:** truncation, byte flip, missing file, counts tamper, stale pointer,
  forged self-consistent bundle, dishonest/partial pins, mixed-version weights,
  suspect/dropped epoch bytes — all refused fail-closed.
- **Logging:** skills modules emit no log records on success/failure paths tested;
  captured logs and error strings contain no salts, secrets, raw skill arrays,
  cursor strings, fingerprints, or artefact payload content; PG error messages
  carry no evidence bytes.
- **Fold:** revoke/grant ordering, same-seq ambiguity, unknown decisions, basis
  withdrawal, publication ambiguity — all fail closed.

## 4. F re-proof duties (BLOCKED_APPROVAL — activation phase, not failures)

Re-run here against the migrated schema: C6/DEP-C-21 vectors (cross-session
fingerprint inequality, per-field tamper rejection, kid + salt rotation) with
SQL-backed epoch state and DB-retained dict versions — all pass (PG16/PG17).

Remaining activation-phase duties, recorded as BLOCKED_APPROVAL:
1. Kill-switch re-proof under live traffic: suspect-marking is now atomic at the
   schema layer (RM-C-SEC-01 fixed); end-to-end latency under live traffic and
   the Gate 4 page-1 503 mapping still need activation-phase proof.
2. C6/F vector re-runs with production cursor secrets; secret env-separation
   verification (DEP-C-21 runbook, F-owned).
3. Salt generation/storage/rotation drill; previous-kid window setting at rotation
   (RM-C-SEC-13).
4. Epoch-manager §4.2 resolution automation proof (clear vs condemn of suspect
   epochs; marking itself is now trigger-driven).
5. Gate 4 worker proof in the real worker (single-snapshot contract now
   defence-in-depth; definer re-derivation is load-bearing).
6. Definer hardening re-verification in the integrated tree after 0035 lands
   (central number allocation + renumber re-run).

## 5. Files changed

Verification commit (`58c8bfe`):
- `src/jobindex/skills/artifacts/manifest.py` — bundle confinement + size cap,
  duplicate-key/nesting-safe JSON, strict type guards (RM-C-SEC-02/03/04/06).
- `src/jobindex/skills/artifacts/weights.py` — strict parsing, wrapped formula
  errors (RM-C-SEC-04/07).
- `src/jobindex/skills/artifacts/loader.py` — mandatory PG pointer, retired-alias
  exclusion (RM-C-SEC-05/08).
- `src/jobindex/skills/occurrence_codec.py` — decode caps (RM-C-SEC-09).
- `tests/skills/security/` — adversarial battery (offline + PG).
- `tests/skills/artifacts/test_loader.py`, `test_retention.py`,
  `tests/skills/s11_m24/test_artifact_loader.py`, `test_m24_pg.py` — pointer
  argument at updated call sites (RM-C-SEC-05 companion).
- `plans/track-c-resume-matching/c7-gate3-entry/sec-e/` — PG harness, results,
  this report, checkpoint §30 (draft §29, folded at the overnight merge).

Remediation commit (0035):
- `migrations/versions/0035_c_epoch_suspect_atomicity.py` — provisional migration
  (down `0034_c_skill_evidence`): atomic suspect-marking triggers (RM-C-SEC-01),
  `source_id` stale-mark coverage (RM-C-SEC-17), future-`superseded_at` clamp
  (RM-C-SEC-15 SQL half), definer union re-derivation + validation under the job
  row lock (RM-C-SEC-16/18). Downgrade restores 0034 bodies/triggers.
- `src/jobindex/skills/artifacts/loader.py` — future-`superseded_at` clamp
  (RM-C-SEC-15 Python half).
- `src/jobindex/skills/dictionary/loader.py` — `lookup` filters non-visible
  skills' aliases (RM-C-SEC-23).
- `tests/skills/security/test_sec_pg.py` — characterised findings converted to
  regressions; extended differential oracle; suspect-event matrix.
- `tests/skills/security/test_sec_cursor.py` — RM-C-SEC-15 regression.
- `tests/skills/dictionary/test_loader_and_gates.py` — RM-C-SEC-23 regression.
- `sec-e/run_sec_pg.py` — 0035 in chain tree + upgrade/downgrade/re-upgrade
  lifecycle assertions; `sec_results_pg{16,17}.json` regenerated.

Skipped/not checked: hosted Supabase behaviour (not measured, by rule); live-traffic
timing side channels beyond coarse sanity; Gate 4 API wiring (not built — duties
recorded); `cursor.py` internals beyond black-box/adversarial probing (Gate 3b).
