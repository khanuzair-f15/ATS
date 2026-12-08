# Cursor integrity hardening — verification report (C6)

**Assignment:** Track C C6 (JI-PROMPT-2026-12-08-07 under -05), objective 1.
**Code:** `src/jobindex/skills/matching/cursor.py` (T3 codec + C6 hardening).
**Tests:** `tests/skills/matching/test_cursor.py` (T3) +
`test_cursor_hardening.py` (C6). All offline, measured.

## Requirement-by-requirement verdict

| # | Frozen requirement (Gate 1 §3/QF-12, M16, M22) | Mechanism in code | Test evidence | Verdict |
|---|---|---|---|---|
| 1 | Per-session salt, mandatory; unsalted fingerprint impossible | `session_salt` required kwarg, ≥16 bytes enforced in `compute_fingerprint` and `validate_cursor`; no default anywhere | `test_unsalted_fingerprint_is_impossible`, `test_cross_session_fingerprints_differ`, `test_salt_rotation_rejects_with_skill_set_changed` | PASS |
| 2 | Domain-separated fingerprint key | `derive_keys`: `HMAC(secret,"jobindex.match.cursor.v1")` vs `HMAC(secret,"jobindex.match.fingerprint.v1")`; MAC input additionally prefixed `label‖0x00` | `test_fingerprint_key_is_domain_separated_from_cursor_key`, `test_vector_derived_keys` | PASS |
| 3 | Fingerprint binds salt ‖ canonical skill IDs ‖ dict_version, 128-bit, constant-time | Length-prefixed HMAC input; sorted/dedup int32 big-endian IDs; `digest[:16]`; `hmac.compare_digest` | `test_fingerprint_binds_dict_version`, `test_skill_order_and_duplicates_do_not_change_fingerprint`, `test_vector_fingerprint_and_filter_hash` | PASS |
| 4 | Cursor binds every result-affecting parameter + dict version + weight epoch | `BOUND_FIELDS` (10) + `PARAMETER_BINDINGS` map every `MatchQuery` field; page size deliberately unbound (slices, never reorders) | `test_every_query_parameter_is_bound` (enumeration: a new unbound parameter fails the build), `test_payload_field_set_is_exactly_the_bound_set` | PASS |
| 5 | Tamper rejection per bound field | MAC over canonical payload bytes; exact field-set check; typed field parsing | Unsigned matrix: all 10 fields flipped → `MATCH_CURSOR_INVALID`; re-signed semantic matrix → W4 codes (`test_cursor.py`) | PASS |
| 6 | Historical-epoch fail-closed with pagination restart (M22) | `epoch_state(dv,we)` consulted only after MAC+fingerprint pass; suspect/unsafe → `MATCH_CURSOR_EPOCH_UNSAFE`, retired/unknown → `MATCH_CURSOR_EPOCH_RETIRED`; superseded-safe keeps serving (session pinning) | `test_suspect_and_unknown_epoch_codes`, `test_pinned_session_survives_newer_current_epoch`, `test_previous_kid_with_unsafe_epoch_yields_epoch_code`, `test_forgery_cannot_elicit_epoch_codes` | PASS |
| 7 | Validation order structure→kid→MAC→fingerprint→dict→epoch→query; no candidate query on failure | `validate_cursor` step order; raises before returning payload on every failure path | `test_forgery_cannot_elicit_epoch_codes` (bad MAC + unsafe epoch still answers INVALID) | PASS |
| 8 | kid rotation: previous kid ≤24 h dual-verify, then `MATCH_CURSOR_INVALID`; emergency revocation = drop bundle | `KeyRing.lookup` window check; new mints always current kid | `test_kid_rotation_previous_accepted_inside_window`, `..._rejected_after_window`, `test_retired_kid_rejected_and_new_mints_use_current` | PASS |
| 9 | Raw skill arrays never in cursors or retained | Payload carries only the 128-bit fingerprint; no API persists skill arrays | `test_payload_field_set_is_exactly_the_bound_set`; payload inspection in vectors | PASS |
| 10 | Size caps + constant-time comparisons | 2048 chars / 2048 bytes both directions; `compare_digest` for MAC, fingerprint, filter hash | `test_oversized_cursor_rejected`, `test_malformed_cursors_rejected` | PASS |

## Gaps found by C6 audit and fixed (this branch)

1. **Payload range validation was partial.** `score` was range-checked;
   `dv`, `we`, `job_id` were not (negative `job_id`, `dv=0`, `we=2^31`
   parsed cleanly and relied on later semantic steps). Now the
   structure step rejects `dv ∉ [1, 2^31−1]`, `we ∉ [0, 2^31−1]`,
   `job_id < 1`, and non-hex/wrong-length `fp`/`fh` — fail-closed
   before any key lookup. Minting enforces the same ranges so the
   server can never mint a cursor its own validator rejects.
2. **Unbounded previous-kid window was constructible.**
   `KeyRing(previous=..., previous_valid_until=None)` verified a
   retired kid forever. Construction now requires an explicit
   deadline, and previous kid must differ from current (QF-12).
3. **`compute_fingerprint` leaked `struct.error`** for out-of-range
   `dict_version`; now a clean `ValueError` (API-boundary hygiene).
4. **`canonical_skill_ids` leaked `TypeError`** on unhashable/mixed
   input; now `ValueError`, which the boundary layer maps to the
   generic rejection code.
5. **Filter-hash canonicalization accepted non-strict JSON.**
   `NaN`/`Infinity` filter values produced Python-specific literals;
   hashing now uses `allow_nan=False` and maps serialization failures
   to `ValueError`, so distinct filter sets cannot collide through a
   lenient encoding.

Evidence: `test_cursor_hardening.py` (range matrix, mint rejection,
strict-JSON, rotation discipline, frozen vectors) — all passing with
the T3 suite (90 tests across cursor/hardening/boundary/admission,
measured 2026-12-08).

## Residual limits (honest labels)

- **Epoch servability is only as fresh as the caller's snapshot.**
  `validate_cursor` takes `epoch_state` as a callback; the M22
  guarantee (revocation effective for in-flight pagination) holds
  only if Gate 4 reads epoch state inside the match query's snapshot
  (W4 §7.3 steps 6–7). The interface spec
  (`CURSOR_SECRET_OPS_INTERFACE.md` §5) makes this a wiring
  requirement; the codec alone cannot prove it. Label: **design
  requirement, Gate 4/5 test pending** (M24 matrix covers it).
- **Position fields are MAC-protected, not semantic.** A key-holder
  re-signing a different position mints a genuine cursor — correct
  trust boundary (server is sole key-holder), pinned by
  `test_resigned_position_change_is_a_valid_different_cursor`.
- **Naive `sort_at` datetimes are read as UTC** at mint time. Gate 4
  route code must pass timezone-aware values; recorded here so the
  coercion is a known contract, not a surprise.
- **Hosted behaviour not measured.** All evidence is offline/disposable;
  V6 remains the hosted gate.
