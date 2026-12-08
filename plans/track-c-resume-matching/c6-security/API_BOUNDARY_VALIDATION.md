# API-boundary validation — skill IDs and dictionary compatibility (C6)

**Scope:** everything `POST /api/match` (Gate 4 route) must validate
before admission and candidate generation. Pure-logic core:
`src/jobindex/skills/matching/boundary.py`; tests:
`tests/skills/matching/test_boundary_validation.py`.

## Validation pipeline (order is contractual)

1. **Body shape.** Skill IDs arrive in the POST body only (never query
   string — URLs leak into logs/proxies). Body must be a JSON object;
   unknown top-level fields reject (deny-by-default schema).
2. **Skill-set validation** (`validate_skill_set_for_match`):
   - 1–200 IDs after deduplication (frozen cap, D-6);
   - every ID a positive int32 (bools, floats, strings, nulls reject);
   - every ID in the pinned dictionary version's **visible set**
     (`Dictionary.visible_skill_ids()`: `introduced_in ≤ dv` and not
     `retired_in ≤ dv`).
3. **Dictionary compatibility.** The request pins `dict_version`
   (explicit or server-current at session start). A pinned version
   that is no longer retained rejects via the cursor contract
   (`MATCH_CURSOR_DICT_RETIRED` for cursors; page-1 equivalent 400
   restart for fresh requests). Skill IDs are never silently remapped
   across versions: IDs are immutable (D-3), retirement is a
   visibility change, not a renumbering.
4. **Sort mode** (`validate_sort_mode`): Phase 0 serves exactly
   `match_score` (frozen order `final_score DESC, sort_at DESC NULLS
   LAST, id ASC`). Any other value rejects; new sort modes require a
   freeze amendment because the keyset/cursor contract is
   order-specific.
5. **Filters.** Validated against the search filter allowlist schema
   before hashing; the cursor binds the strict-JSON canonical hash
   (`allow_nan=False`). Filter values that cannot canonicalize reject
   at the boundary, never hash leniently.
6. **Formula version.** Client-supplied `formula_version`, if present,
   must equal the server's (`idf1000_ln_v1`); mismatch rejects
   (cursor path: `MATCH_CURSOR_SKILL_SET_CHANGED`).

## Error taxonomy — generic by design

| Failure | HTTP | Code | Client-visible detail |
|---|---|---|---|
| Empty/oversized/malformed skill set; unknown, retired, future or restricted ID | 400 | `MATCH_SKILL_SET_INVALID` | code only |
| Unsupported sort mode | 400 | `MATCH_SORT_MODE_INVALID` | code only |
| Cursor failures | 400 | W4 restart codes | `{"error":{"code":...,"restart":true}}`, byte-identical per code |
| Admission full | 503 | `MATCH_ADMISSION_FULL` (proposed) | + `Retry-After: 1` |
| Epoch recomputing (page 1) | 503 | `MATCH_EPOCH_RECOMPUTING` | + Retry-After |

**Non-probing rule:** unknown vs retired vs restricted skill IDs are
indistinguishable — one code, one body, no per-ID detail, no counts.
Per-cause errors would let a client enumerate dictionary state and
detect restricted skills, violating M17 (restricted skills must not
influence observable match metadata, including error shape). Timing
is not made constant (dictionary membership is a set lookup; the
response-size channel is closed by the single body; residual timing
differences are accepted at Phase 0 and noted for Gate 5 review).

## What validation must never do

- Never echo submitted skill IDs back in errors, logs, or metrics
  labels (skill arrays are request-scoped only).
- Never fall back to a different dictionary version, formula, or sort
  order on validation failure (fail closed, restart semantics only).
- Never partially accept a skill set (drop-and-continue would change
  ranking semantics silently and leak which IDs were dropped via
  result differences).
- Never run admission or candidate generation before validation
  passes (invalid requests consume no match slots).

## Dictionary-compatibility edge cases (pinned by tests)

- ID introduced in a later version than the pinned `dv`: absent from
  visible set → generic rejection.
- ID retired in the pinned version: same generic rejection.
- Duplicate IDs: deduplicated before the 200 cap and fingerprinting
  (canonical form), so `(1,1,2)` ≡ `(1,2)` everywhere.
- Dictionary not activated (current state: v1 built, alias review
  pending): matching serves epoch-0 sentinel behaviour (200, empty)
  rather than validating against an unactivated dictionary — the
  activation gate is separate (Gate 2 record: DO NOT ACTIVATE).
