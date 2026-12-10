# Cursor, keyset and IDF design notes (T3 work items 1-3)

**Workstream:** Track C Gate 2 T3 (JI-PROMPT-2026-12-08-05).
**Code:** `src/jobindex/skills/matching/{cursor,keyset,idf}.py`.
**Tests:** `tests/skills/matching/{test_cursor,test_keyset,test_idf,
test_db_pg}.py`. All schema-free; no persistent state.

## 1. Cursor codec

Format `m1:<base64url(payload)>:<base64url(mac)>`, aligned with the
existing `jobindex.api.search_cursor` conventions (versioned prefix,
2048-char / 2048-byte caps, constant-time comparison) so Gate 4 route
code handles both cursor families uniformly.

### Bound fields (every result-affecting parameter)

| Payload field | Binds | Why it is result-affecting |
|---|---|---|
| `fp` | skill set + dict_version + session salt | different skills, different ranking |
| `dv` | pinned dict_version | skill identity/retirement is dict-scoped |
| `we` | pinned weights_epoch | scores are epoch-scoped |
| `fv` | formula_version | scoring arithmetic version |
| `fh` | all filters + sort mode | filters change the candidate set; sort mode changes order |
| `score`, `sort_at`, `job_id` | last keyset position | page continuation point (`sort_at` nullable) |
| `kid` | key bundle | rotation/revocation boundary |
| `v` | cursor format version | parser contract |

Page size is deliberately **not** bound: it slices the sequence without
changing content or order, so a client may change page size mid-walk.
The enumeration test (`test_every_query_parameter_is_bound`) fails if a
`MatchQuery` field exists that `PARAMETER_BINDINGS` does not bind — an
unbound result-affecting parameter is a build failure, not a review
comment. `score` is bound explicitly: the task's field list named
`sort_at`/`job_id`, but the frozen order is `final_score DESC, sort_at
DESC NULLS LAST, id ASC`, so omitting `score` would itself be the
unbound-parameter defect.

### Domain separation and the fingerprint

Each kid bundle secret derives two independent keys:
`HMAC(secret, "jobindex.match.cursor.v1")` (MAC) and
`HMAC(secret, "jobindex.match.fingerprint.v1")` (fingerprint). The
fingerprint input is length-prefixed
`label || session_salt || canonical sorted skill IDs || dict_version`,
truncated to 128 bits, compared constant-time. The salt is a mandatory
argument (≥16 bytes) with no default, so an unsalted fingerprint cannot
be constructed through the API; raw skill arrays never appear in
cursors. Salt rotation (new session) therefore rejects old cursors with
`MATCH_CURSOR_SKILL_SET_CHANGED` — the W4 restart class for "the query
context changed; restart from page 1".

### Validation order and restart mapping (W4 section 7.3)

structure → kid → MAC → fingerprint → dict servability → epoch
servability → query binding (formula + filter hash). First failure
wins; no candidate query runs on any failure path. Mapping: structure /
kid / MAC → `MATCH_CURSOR_INVALID`; fingerprint / formula / filter-hash
→ `MATCH_CURSOR_SKILL_SET_CHANGED`; dict not retained →
`MATCH_CURSOR_DICT_RETIRED`; epoch suspect/unsafe →
`MATCH_CURSOR_EPOCH_UNSAFE`; epoch retired/unknown →
`MATCH_CURSOR_EPOCH_RETIRED`. Only MAC-valid cursors can elicit semantic
codes, so forgery cannot probe epoch safety (tested). Session pinning is
preserved: a cursor on a superseded-safe epoch keeps serving after a
newer epoch becomes current (tested).

### kid rotation

`KeyRing` holds the current bundle plus an optional previous bundle
with a validity deadline. Previous-kid cursors verify inside the window
and reject as `MATCH_CURSOR_INVALID` after it; unknown/retired kids
reject at the kid step before MAC work. New mints always use the
current kid. Emergency rotation is "drop the previous bundle" — zero
window, all its cursors restart, epochs unaffected (Track F owns the
runbook, DEP-C-21).

### Tamper evidence

Two matrices in `test_cursor.py`: (a) unsigned tamper — flip each of
the 10 bound fields without re-signing; all reject `INVALID`. (b)
re-signed semantic tamper — mutate with the real key; fingerprint/dict/
filter/formula mutations reject `SKILL_SET_CHANGED`, epoch mutations
reject with the epoch codes. Position fields (`score`/`sort_at`/
`job_id`) are MAC-protected only: a key-holder re-signing a new
position mints a genuine cursor, which is the correct trust boundary
(the server is the only key-holder).

## 2. NULLS LAST keyset

Order: `final_score DESC, sort_at DESC NULLS LAST, id ASC`. The SQL
predicate is expanded explicitly (row-comparison `<` is wrong under
three-valued logic — it would silently drop the NULL region):

- dated cursor: `score < s OR (score = s AND (sort_at < t OR sort_at IS
  NULL OR (sort_at = t AND id > i)))` — the `sort_at IS NULL` arm is
  what admits the whole NULL region after the last dated row;
- NULL-region cursor: `score < s OR (score = s AND sort_at IS NULL AND
  id > i)` — dated rows of equal score precede the cursor and must not
  reappear.

The Python reference (`is_after`, `page_after`) implements identical
semantics. Evidence: offline walks at page sizes 1/2/7/20/64/500 equal
the brute-force order over 300 synthetic rows (30% NULL); `is_after`
agrees with sorted position for every pair; db-marked tests on
disposable PG16.15 **and** PG17.12 walk 400 synthetic rows through the
generated SQL at page sizes 1/7/20/64 and match the Python reference
exactly, including an explicit dated→NULL transition probe. Per W1, a
match page still costs O(E) (score is computed, not indexed); keyset
buys correctness, not cheap pages — measured again in
`M21_REMEASUREMENT.md`.

## 3. IDF weights and scoring arithmetic

Frozen: `w = floor(1000 * ln((N+1)/(df+1))) + 1`,
`formula_version = "idf1000_ln_v1"`. Score:
`floor(10000 * matched_w * min(job_skill_count, 5) / (user_w * 5))` —
a **single** final floor in exact integer arithmetic. W1's SQL floored
twice (`(10000*mw/uw)*count/5`); the two differ by 1 in separating
cases (e.g. matched=1, user=6, count=4: single-floor 1333 vs two-step
1332 — pinned in tests). The single-floor form is the accepted freeze;
Gate 4 SQL must implement it as one division, and W1's hand-checks
(8000 / 10000 / 1596) still hold under it because they sit on exact
boundaries.

Bounds (proven in `test_idf.py::test_overflow_bounds_proven`):

| Quantity | Value | Label |
|---|---|---|
| w_max at N=500,000 (df=0) | 13,123 | computed |
| w_max at N=2^31−1 (df=0) | 21,488 | computed |
| matched_w ≤ 200 × w_max | 4,297,600 | proven |
| widest intermediate 10000×matched_w×5 | 214,880,000,000 < 2^63 | proven int64-safe |
| final score | ≤ 10,000 | proven int32-safe |

Rounding: floor, never round-half (separating case pinned). The only
float step is `ln` at epoch-build time; weights freeze per epoch, so
query-time scoring is float-free. Determinism note for Gate 3: pin the
reference `ln` implementation (CPython `math.log`, IEEE-754 double) in
the epoch-build spec; a platform whose `ln` differs by 1 ulp could flip
a weight whose `1000*ln` lands within 1 ulp of an integer — measure at
Gate 3b if the build host changes. Versioning: any formula change is a
new `formula_version`; cursors bind it (`fv`) and mismatches restart.
`N=0` (epoch-0 sentinel) raises rather than inventing weights.
