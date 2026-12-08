# M24 execution specs — schema / provenance / concurrency (C5 workstream B)

**Status:** execution-ready specifications for the inventory in
`gate3-prep/M24_TEST_PLAN.md`. IDs are **not renumbered**; every ID
below is the plan's ID with the plan's pass criterion restated as an
oracle. No test in this document has been run against a Gate 3
schema (none exists); all results language is prospective.
**Labels:** `measured` = exists today (Gate 2 code/tests);
`not measured` = requires Gate 3 disposable PG16+PG17 execution.
**Companion:** `MIGRATION_DEPENDENCY.md` (landing order, R-a/R-b,
lock order §3.2, backfill §4). Scaffolding that runs today:
`tests/skills/schema_prep/` (see its README for the Gate 3
replacement path).

## 0. Common harness contract (applies to every spec)

### 0.1 Environments and the both-majors rule

- Disposable clusters only: loopback PG16 (harness port 55436) and
  PG17 (port 55437) patterns already used by
  `tests/skills/matching/test_db_pg.py` (measured). DSN via
  `JOBINDEX_DATABASE_URL`; protected database names refused
  (`jobindex`, `postgres`, `template0/1`, `q26_deployment_125k`,
  `trackd2*` prefix — reuse the `test_db_pg.py` guard verbatim).
- **Both-majors rule:** every ID runs on PG16 **and** PG17. A pass
  on one major only is a failure of the ID. Evidence records both
  `SELECT version()` strings; a run that cannot name both versions
  is incomplete evidence.
- Each test creates its own database (or schema) fresh from the
  explicit revision under test and drops it after; no test depends
  on another test's leftovers. Explicit revision only — never bare
  `alembic upgrade head` (retired `0018` terminal retained).
- Runtime settings untouched: NullPool, pre-ping ON, read retries
  0. Tests set `lock_timeout`/`statement_timeout` per session only
  via `SET LOCAL`.

### 0.2 Concurrency harness pattern (P/E/C5 specs)

Two-session interleavings with **advisory-lock barriers, never
sleeps as synchronization**:

- Session A and B are separate connections (asyncpg). A barrier is
  `pg_advisory_lock(k)` held by the orchestrator connection;
  workers block on `pg_advisory_lock(k)` / signal via
  `pg_advisory_unlock`, or the orchestrator polls `pg_locks` for a
  named lock state (bounded poll with deadline is observation, not
  synchronization-by-sleep; the state change itself is the signal).
- Canonical interleaving shape: A begins, performs step 1, signals
  barrier; B begins, performs the racing step; A commits; B
  commits; oracle reads in a third fresh snapshot. Both commit
  orders are run where the spec says "both orders".
- Where row locks are the mechanism under test, the orchestrator
  confirms lock acquisition via `pg_locks` (`granted=true` row for
  the expected relation/tuple) before releasing the racer — this
  proves the interleaving actually occurred, instead of hoping
  timing produced it.
- Deadlock handling: specs that expect possible deadlock set
  `deadlock_timeout` low and treat a `40P01` on the *loser* as a
  defined outcome only where the spec says so; elsewhere any
  `40P01` is a failure (lock order §3.2 of the dependency doc is
  supposed to prevent it).
- No `asyncio.sleep` / `time.sleep` as a correctness mechanism
  anywhere. Timeouts exist only as failure bounds.

### 0.3 Evidence output format (every ID)

One JSON object per ID per major, plus a human summary line:

```json
{"id": "P1", "major": "16.15", "revision": "<explicit revision>",
 "verdict": "pass|fail|not_measured", "oracle": "<one-line oracle>",
 "assertions": [{"name": "...", "expected": "...", "actual": "...", "ok": true}],
 "interleaving": "<barrier trace or 'n/a'>", "duration_ms": 0}
```

Rules: `not_measured` is a verdict, never silently omitted; a
`pass` requires every assertion `ok=true` on **both** majors;
assertion `actual` values are copied from query results, never
paraphrased. Gate 5 repeat uses the identical format so 3b and
Gate 5 evidence diff mechanically.

### 0.4 Shared fixtures

- **F-DICT:** dictionary v1 loaded-but-inactive from the
  manifest-verified artefact (dependency doc §4.3), then activated
  in-test where a spec needs an active dictionary; alias set
  includes one `context_required` and one `exact_case_sensitive`
  alias; one retired skill with `merged_into_skill_id` set.
- **F-JOBS:** ≥30 jobs across ≥3 sources: dated and NULL `sort_at`
  rows, a closed occurrence, a replacement pair (same identity, two
  occurrences), a merge pair and a split pair (two clusters sharing
  occurrences), jobs with 0/1/4/5/20 skills (guard boundary at 5).
- **F-APPROVAL:** source rows in all four two-key combinations
  (metadata×skill), one source with no flags set (default-none
  probe).
- **F-EPOCH:** weights epochs: current, one superseded-safe within
  retention, one superseded-safe past 24 h (clock injected, not
  wall-clock waited), one suspect, one unsafe, epoch 0 sentinel.
- **F-CLOCK:** all time-dependent specs inject `now` (the Gate 2
  pure modules already take `now` as a parameter — measured in
  `state.py`/`cursor.py`); no spec waits real time.

## 1. Schema parity (Gate 3a)

### S1 — upgrade → downgrade → re-upgrade, explicit revision
- **Setup:** fresh DB per major at revision `0024_s7_coverage`
  (pre-C base = actual head at Gate 3; record it). Apply E/B
  revisions first if the Gate 3 base includes them — the spec is
  base-relative: base = R-a's `down_revision`.
- **Steps:** `upgrade R-a`; assert applied set = {R-a}; `upgrade
  R-b`; assert {R-b}; `downgrade R-a`; assert {R-a} and R-b objects
  gone; `downgrade base`; assert {base}; `upgrade R-b` (via R-a);
  assert {R-b}. Repeat the full cycle once (idempotent machinery).
- **Oracle:** every step exits 0; applied-set assertion exact after
  each step; raw graph still contains `0018` terminal untouched.
- **Evidence:** revision strings + applied sets per step.

### S2 — model↔migration definition parity
- **Setup:** DB at R-b; SQLAlchemy metadata from the Gate 3 models.
- **Steps:** introspect `pg_catalog` (columns/types/nullability/
  defaults, PK/FK/CHECK/unique constraints via `pg_constraint`,
  indexes incl. the partial GIN predicate via `pg_get_expr`,
  triggers, RLS policies) and diff against model metadata
  rendered through the same introspection queries on a
  `create_all` scratch DB.
- **Oracle:** zero diffs. The partial-GIN predicate string is
  compared after normalization (`pg_get_expr` on both sides), and
  the expected predicate (provenance-current ∧ two-key-eligible)
  is asserted literally so a predicate that is equal-but-wrong on
  both sides still fails.
- **Evidence:** diff list (must be empty) + predicate text.

### S3 — `intarray` ordering and non-interference
- **Setup:** fresh DB at base; pre-existing `smallint[]` usage
  exercised by running the existing search test subset first
  (baseline green recorded).
- **Steps:** `upgrade R-a`; assert extension present
  (`pg_extension`); `upgrade R-b`; assert GIN index exists and its
  opclass resolves; re-run the same search subset; run one
  `smallint[]` operator query representative of existing code.
- **Oracle:** fresh cycle green; search subset results identical
  pre/post; no ambiguous-operator errors. Extension install
  precedes GIN creation in the revision chain (asserted by S1's
  stepwise application, not by reading the migration text).
- **Evidence:** subset pass counts pre/post + extension row.

### S4 — two-key defaults are default-none
- **Setup:** F-APPROVAL minus pre-flagged rows; DB at R-b.
- **Steps:** insert a source row naming no approval columns; insert
  a job under it with current provenance (fixture-forced); run the
  eligibility predicate; then set metadata-only, re-run; then
  skill-only (reset), re-run; then both, re-run.
- **Oracle:** eligible=false for (none), (metadata only),
  (skill only); true only for (both ∧ live ∧ apply URL ∧
  provenance-current ∧ M23-permitted). Insert-without-flags ⇒ not
  eligible is the headline assertion.

### S5 — dictionary immutability and FK integrity
- **Setup:** F-DICT loaded.
- **Steps:** attempt `UPDATE skill_dictionary SET skill_id = …`
  (expect trigger/constraint rejection); `DELETE` a dictionary row
  (expect rejection); update a non-identity label field (expect
  success + `skill_label_history` row); retire a skill twice
  (second retirement rejected or no-op per set-once rule — assert
  the frozen behaviour); insert alias/mapping rows with dangling
  FKs (expect FK violation); insert duplicate active alias
  (expect partial-unique violation).
- **Oracle:** every forbidden write raises; no silent rewrite
  (row content hash unchanged after rejected writes).

### S6 — downgrade restores pre-migration state
- **Setup:** schema snapshot (normalized `pg_dump --schema-only`
  or catalog query set) at base, before S1's cycle.
- **Steps:** after S1's downgrade-to-base step, snapshot again;
  diff. Snapshot set includes tables, columns, indexes,
  constraints, triggers, policies, extensions.
- **Oracle:** diff empty, with the single documented exception
  path: `intarray` may remain installed iff a non-C dependent
  exists (dependency doc §2.4) — the spec asserts the exception
  condition explicitly rather than waiving the diff.
- **Evidence:** both snapshots' hashes + diff.

## 2. Provenance correctness under concurrency (Gate 3b)

All P specs use §0.2. "Materialized set" = job derived union +
provenance state/epoch/fingerprint read in a fresh snapshot after
both racers commit. Lock-order slots refer to dependency doc §3.2.

### P1 — grant skill-approval during extraction writes
- **Setup:** F-JOBS job with skill approval off; extraction batch
  staged for its occurrence.
- **Steps:** A (extraction) locks occurrence (slot 5), writes
  evidence, barrier; B (grant) sets skill approval, recomputes
  provenance, commits; A commits; read materialized set. Run both
  commit orders.
- **Oracle:** materialized set reflects exactly one consistent
  approval snapshot: either (grant visible ∧ evidence included ∧
  provenance current) or (grant not yet visible ∧ provenance
  stale-marked for recompute) — never evidence included under a
  half-applied grant, never provenance `current` with a fingerprint
  that predates the grant.

### P2 — revoke approval concurrently with match reads
- **Setup:** eligible job matching a probe query; epoch current.
- **Steps:** A (match read) opens snapshot, barrier before scoring;
  B revokes skill approval (suspect-marks epoch in the same
  transaction, slot 7), commits; A completes its read; then a
  fresh match read runs.
- **Oracle:** the fresh read contains zero influence of the revoked
  skill (score, rank position, presence, counts, metadata). A's
  in-flight read either completes entirely on the pre-revocation
  snapshot **and** is labelled by its pinned epoch (cursor
  contract), or restarts — the spec asserts no response mixes
  pre- and post-revocation state within one page sequence.

### P3 — single-key revocation (both directions)
- **Setup:** F-APPROVAL both-keys-on job.
- **Steps:** revoke metadata only → eligibility read; restore,
  revoke skill only → eligibility read; restore both → read.
- **Oracle:** false, false, true (two-key AND), each read also
  asserting provenance was stale-marked/recomputed in the
  revocation transaction (fingerprint changed), not merely filtered
  at read time.

### P4 — dictionary bump during extraction batch
- **Setup:** batch of ≥5 occurrences extracting under dict v1.
- **Steps:** A extracts 2, barrier; B activates dict v2 (bump);
  A extracts remaining 3 (must still stamp the version each
  extraction actually ran under — A either restarts the batch
  under v2 or stamps v1 and lets re-eligibility fire; spec asserts
  whichever the frozen batch rule says, recorded in evidence);
  commit; read states.
- **Oracle:** every row's `dict_version` equals the version its
  evidence was produced under (no row claims v2 with v1 evidence);
  v1 `success` rows → `outdated`; v1 `failed_transient` → `pending`
  with attempts reset (new `(hash, dict_version)` scope);
  `failed_permanent` unchanged; `permission_blocked` unchanged.

### P5 — description-hash change mid-batch
- **Steps:** A reads occurrence hash H1, barrier; B updates
  description (hash H2) via the ingestion path; A writes evidence
  stamped H1; commit both orders.
- **Oracle:** H1 evidence never materializes as current: occurrence
  ends `pending` under H2 (content-change re-eligibility) or
  stale-marked; job provenance not `current` on H1 evidence.

### P6 — closure + reopening race with extraction
- **Steps:** A begins extraction; B closes the occurrence; A
  attempts evidence write; then B reopens; A (or a fresh claim)
  extracts.
- **Oracle:** closed occurrence extracts nothing (A's write is
  rejected/fenced or lands inert with provenance excluding it);
  after reopening the occurrence is re-eligible exactly once
  (one durable evidence write; duplicate claim fenced per P11).

### P7 — replacement posting
- **Setup:** identity with occurrence O1 (live, extracted) → O2
  replaces O1 (O1 superseded).
- **Steps:** run replacement; race an in-flight extraction on O1
  against the replacement commit (both orders).
- **Oracle:** provenance points at O2 only; O1 evidence inert
  (excluded from union, from df, from detail views); no window
  where both occurrences contribute.

### P8 — merge/split of canonical jobs
- **Setup:** F-JOBS merge pair (J1,J2 → J) and split pair (J → J3,J4).
- **Steps:** merge with a concurrent extraction on a moving
  occurrence; read; split; read.
- **Oracle:** merged union = union over surviving eligible
  occurrences exactly (set equality vs independently computed
  reference); split unions partition the pre-split evidence with
  no duplication and no orphan (every evidence row reachable from
  exactly one job); provenance current on all survivors.

### P9 — Track E retention eviction of a job with skill evidence
- **Setup:** eligible job with evidence; E eviction invoked
  (E's contract entry point; if E's runtime path is not yet
  integrated at 3b, eviction is simulated by executing E's frozen
  eviction transaction shape — labelled `simulated` in evidence,
  upgraded to real at Gate 5).
- **Steps:** evict; race a match read and a provenance recompute
  against the eviction (both orders).
- **Oracle:** matching never serves the evicted job after eviction
  commits; evidence removed/closed per E contract; tombstone kind
  matches E S-5 semantics for the eviction reason; recompute that
  loses the race does not resurrect the job (slot-4 job lock +
  re-read rule).

### P10 — corrupted/missing provenance (fault injection)
Fault-injection matrix (each fault applied by direct SQL as the
test owner role, bypassing application invariants, then a match
read + a recompute attempt):

| # | Fault | Required behaviour |
|---|---|---|
| F1 | provenance row deleted, evidence present | job excluded; error surfaced; recompute rebuilds or leaves excluded — never serves |
| F2 | provenance state `current`, fingerprint NULL | excluded (fingerprint mismatch ⇒ not current) |
| F3 | fingerprint = hash of a *different* occurrence set | excluded; recompute detects mismatch |
| F4 | epoch column = nonexistent epoch | excluded; no crash; restart/503 semantics per epoch rules, not 500-with-partial-page |
| F5 | derived union contains skill id absent from dictionary | excluded or recompute-repaired; never scored with invented weight |
| F6 | union present, all occurrence evidence deleted | excluded (union without evidence is not current) |
| F7 | provenance `current` but one contributing occurrence now `permission_blocked` | excluded until recompute/purge (P12 path) |
| F8 | duplicate provenance rows for one job (unique violated by dropping constraint in-test) | read path fails closed (error), never picks one silently |

- **Oracle (all rows):** fail closed — job absent from results,
  error surfaced in logs/response per contract, no partial
  materialization written by the read path.

### P11 — concurrent duplicate extraction attempts
- **Steps:** A and B claim the same posting (SKIP LOCKED claiming
  + generation fencing); both extract; both attempt durable write;
  the stale generation writes last.
- **Oracle:** exactly one durable evidence write (the newer
  generation); stale write rejected/no-op; attempts counter
  reflects ≤1 attempt per posting per run.

### P12 — M23 permission withdrawal mid-flight
- **Steps:** extraction in flight (A barrier-held); B withdraws
  permission for the class; A attempts write; commit; read.
- **Oracle:** state `permission_blocked` with `purge_required=
  true`; retained evidence purged (evidence rows gone or
  tombstoned per purge rule — assert by direct table read, not via
  API); matching influence zero in the next epoch and immediately
  via provenance exclusion; epoch suspect-marked in B's transaction
  if the withdrawal changes df/N in the revocation direction.

## 3. Epoch invalidation + leakage differentials (Gate 3b)

### 3.1 Leakage-oracle corpus construction (E3/E4/E7/E8 share this)

- **Base corpus B:** F-JOBS extended to ≥200 jobs, ≥3 sources,
  skill df spread (common ≥20%, mid ~5%, rare ≤0.5%, zero-df
  dictionary skills present), NULL `sort_at` block ≥15%, scores
  engineered for ties at page boundaries.
- **Restricted corpus R** added to form B+R, four probe families:
  1. **unique-skill probe:** jobs whose only skills are skills
     occurring nowhere in B (any influence ⇒ unique skills leaked
     into df/weights or presence).
  2. **df-inflation probe:** many restricted jobs carrying B's most
     common skill (inflates its df ⇒ changes its weight ⇒ changes
     scores/order in B if leaked).
  3. **top-rank probe:** restricted jobs that would rank #1 for
     several frozen queries if eligible (presence/order leak).
  4. **boilerplate probe:** restricted jobs whose text is
     boilerplate templates carrying B skills (extraction-path leak:
     restricted evidence must not be retained at all under
     `restricted_no_retain`).
- R jobs are restricted via each mechanism in turn across runs:
  skill-approval off, metadata-approval off, M23
  `restricted_no_retain`, provenance stale — the oracle must hold
  under every restriction mechanism, not just one.
- **Frozen query set:** ≥50 queries fixed in a versioned fixture
  file (skill sets of size 1, 5, 10, 25, 200; filters on/off; both
  sort modes if more than one exists), each executed as: page 1,
  full cursor walk to exhaustion, one invalid-cursor request, one
  invalid-skill request (error paths).
- **Byte-identity oracle:** response bodies byte-identical between
  B and B+R runs (status, headers that are part of the contract,
  body bytes), **and** weights tables identical: full ordered dump
  of `skill_weights` for the epoch under test hash-equal, **and**
  result ordering identical (E7 is subsumed by byte-identity but
  asserted separately so an ordering-only leak is named as such).
  Volatile fields (request ids, timing) are excluded by an explicit
  allowlist recorded in evidence; anything not allowlisted must
  match byte-for-byte.
- Corpus construction is seeded/deterministic; the seed and corpus
  hash are recorded so Gate 5 and F re-runs use the identical
  corpora.

### E1 — revocation bumps epoch
- **Steps:** current epoch E; revoke a skill approval affecting
  df; read epoch registry + weights.
- **Oracle:** new epoch E+1 exists, `current`; E+1 weights exclude
  the revoked skill's contribution (df recomputed over eligible
  set only — assert exact integer weights vs reference computation);
  E marked suspect/unsafe or superseded per the revocation-
  direction rule (freeze §3: unsafe iff df/N changed ∧ permission
  delta contains revocation-direction change); E unservable if
  unsafe.

### E2 — historical cursor after epoch bump
- **Steps:** mint cursor under E; bump to E+1 via revocation;
  present cursor. Also: bump via safe freshness refresh
  (superseded-safe) and present cursor.
- **Oracle:** revocation case ⇒ restart contract error
  (`MATCH_CURSOR_EPOCH_UNSAFE` or `…_RETIRED` per E's final state),
  body byte-identical to the canonical body for that code, no page
  served; safe case ⇒ cursor serves under pinned E while E is
  within retention (§3.2 matrix).

### 3.2 Historical-epoch servability matrix (E2/E4 oracle)

Retention (freeze §3): current always servable; superseded-safe
servable while **all** of: age ≤24 h, within current+4 epochs of
its dictionary version, dictionary version within current+1;
suspect/unsafe: zero window; expiry evaluated at validation time.
Epoch 0 sentinel: servable, yields 200 empty.

| Epoch state | Age | Epoch distance | Dict distance | Cursor (page 2+) | Page 1 |
|---|---|---|---|---|---|
| current | any | 0 | 0 | serve | serve |
| superseded_safe | ≤24 h | ≤4 | ≤1 | serve (pinned) | serve (current epoch used) |
| superseded_safe | >24 h | any | any | restart `EPOCH_RETIRED` | serve (current) |
| superseded_safe | ≤24 h | >4 | any | restart `EPOCH_RETIRED` | serve (current) |
| superseded_safe | ≤24 h | ≤4 | >1 | restart `DICT_RETIRED` | serve (current) |
| suspect | any | any | any | restart `EPOCH_UNSAFE` | 503 `MATCH_EPOCH_RECOMPUTING` + Retry-After |
| unsafe | any | any | any | restart `EPOCH_UNSAFE` | 503 until safe epoch current |
| retired/unknown | — | — | — | restart `EPOCH_RETIRED` | serve (current) |
| epoch 0 (zero approvals) | — | — | — | n/a (no cursor minted) | 200 empty |

Boundary rows are mandatory: age exactly 24 h (servable),
24 h + 1 s (retired); distance exactly 4 (servable), 5 (retired);
dict distance exactly 1 (servable), 2 (retired). The pure-Python
scaffolding in `tests/skills/schema_prep/` encodes this matrix
today as a spec oracle (measured: runs offline); Gate 3 replaces
the oracle with production epoch-state code and keeps the matrix.

### E3 — leakage oracle, current epoch
Per §3.1. **Oracle:** byte-identical responses + identical weights
tables for the current epoch, under each restriction mechanism.

### E4 — leakage oracle, every servable historical epoch
Per §3.1, executed with cursors pinned to each servable historical
epoch (matrix §3.2) and page-1 under each epoch made current in
turn. **Oracle:** byte-identical per epoch; a restricted skill
influences no epoch's weights (asserted by weights-table hash per
epoch, not inferred from responses).

### E5 — recomputation under concurrent revocation
- **Steps:** A begins epoch recompute (snapshot read), barrier;
  B revokes (suspect-marks, commits); A finishes recompute and
  attempts epoch CAS install.
- **Oracle:** A's install either fails CAS (B's suspect-marking
  wins) or installs then is immediately superseded by B's epoch —
  in both cases no `current` weights table mixes pre- and
  post-revocation df. Assert by recomputing reference weights for
  both snapshots and showing the installed table equals exactly
  one of them, and if it equals the pre-revocation one, a newer
  epoch is already current or the pre-revocation epoch is
  suspect-marked.

### E6 — suspect/unsafe epoch page-1 semantics
- **Steps:** force recompute failure (fault: kill recompute
  transaction mid-build via barrier + rollback; or inject F4-style
  corruption into the building epoch); request page 1; request
  page 2 with a pre-existing cursor.
- **Oracle:** page 1 ⇒ 503 `MATCH_EPOCH_RECOMPUTING` +
  Retry-After, body contains no results/counts; page 2 ⇒ restart
  `EPOCH_UNSAFE`; zero partial/leaky pages (QF-13(a)). Recovery:
  successful recompute ⇒ page 1 serves again (assert transition).

### E7 — ordering-only leakage
Subsumed by E3 byte-identity; run standalone with a corpus pair
engineered so scores are unchanged but order would flip if weights
leaked (df-inflation probe with tied scores). **Oracle:** ordered
id sequences identical.

### E8 — error-path leakage
- **Steps:** under B and B+R: invalid cursor (each tamper class,
  §4.1), retired-epoch cursor, unknown skill id, retired skill id,
  empty skill set, >200 skills, malformed body.
- **Oracle:** error bodies byte-identical across corpora per case;
  no counts, epoch numbers, or skill-existence signals in any error
  body (asserted by literal body comparison + a denylist scan for
  digits that vary between corpora).

## 4. Cursor / keyset / IDF (extends Gate 2 T3)

Gate 2 T3 already proves pure-Python cursor/keyset/IDF behaviour
offline and keyset-SQL equivalence on disposable PG (measured:
`tests/skills/matching/`). Gate 3 specs below run the same
assertions **through the real schema + API path**; T3 tests are
reused, not rewritten.

### 4.1 Cursor tamper matrix (C1 oracle)

Bound fields (measured: `cursor.py` `BOUND_FIELDS` = `v, kid, fp,
dv, we, fv, fh, score, sort_at, job_id`; `PARAMETER_BINDINGS` maps
`skill_ids→fp`, `dict_version→(dv,fp)`, `weight_epoch→we`,
`formula_version→fv`, `filters→fh`, `sort_mode→fh`). For each row:
mint a valid cursor, mutate exactly one thing, present it.

| # | Mutation | Expected |
|---|---|---|
| T1 | `v` → 2 (MAC recomputed with wrong key / not recomputed — both variants) | `MATCH_CURSOR_INVALID` |
| T2 | `kid` → unknown kid | `INVALID` |
| T3 | `kid` → retired kid (past rotation window) | `INVALID` |
| T4 | `fp` → fingerprint of a different skill set (same session) | `SKILL_SET_CHANGED` (only reachable with valid MAC: re-mint under test keyring) |
| T5 | `fp` bit-flip, MAC stale | `INVALID` (MAC fails first — asserts validation order) |
| T6 | `dv` → retired dict version (valid MAC) | `DICT_RETIRED` |
| T7 | `we` → unsafe epoch (valid MAC) | `EPOCH_UNSAFE` |
| T8 | `we` → retired epoch (valid MAC) | `EPOCH_RETIRED` |
| T9 | `fv` → other formula version (valid MAC) | `SKILL_SET_CHANGED` |
| T10 | `fh` → hash of different filters (valid MAC) | `SKILL_SET_CHANGED` |
| T11 | request filters changed, cursor untouched | `SKILL_SET_CHANGED` |
| T12 | request sort mode changed, cursor untouched | `SKILL_SET_CHANGED` |
| T13 | `score` ±1 (MAC stale) | `INVALID` |
| T14 | `sort_at` null→timestamp and timestamp→null (MAC stale) | `INVALID` |
| T15 | `job_id` → another id (MAC stale) | `INVALID` |
| T16 | payload field added / removed | `INVALID` (field-set check) |
| T17 | MAC truncated / payload re-encoded with different key order | `INVALID` |
| T18 | cursor minted in session S1 presented in S2 (different salt) | `SKILL_SET_CHANGED` (fingerprint) — never `INVALID`-with-different-body |
| T19 | page size changed only | **serves** (page size is not result-affecting; asserting this prevents over-binding) |
| T20 | any result-affecting request parameter not in `PARAMETER_BINDINGS` | enumeration test fails the build (defect by definition) |

Validation-order assertions are part of the oracle: a forged
cursor (bad MAC) must never elicit a semantic code
(`EPOCH_UNSAFE` etc.) — T5/T13–T15 assert `INVALID` even when the
mutated payload also names an unsafe epoch.

### C1 — tamper each bound field
Execute §4.1 T1–T20 through the API path on both majors (DB state
matters for T6–T8). Plus the parameter-enumeration test: enumerate
the match request schema's fields programmatically; every field
must appear in `PARAMETER_BINDINGS` or in the recorded
non-result-affecting allowlist (page size only, T19). The
scaffolding version of this enumeration runs today against
`cursor.py` (measured, offline).

### C2 — cross-session fingerprint inequality
Same skill set + dict version, two sessions (different salts):
fingerprints differ; same session re-mint: identical. Unsalted
construction absent: assert `compute_fingerprint` requires salt
(measured in Gate 2 code) and no code path in the Gate 3 API layer
constructs a fingerprint without the session salt (grep-level
assertion recorded in evidence + behavioural T18).

### C3 — kid rotation and salt rotation
- Kid: mint under kid1; rotate (kid2 current, kid1 in dual-verify
  window); cursor serves; advance injected clock past 24 h window;
  cursor ⇒ `INVALID`; compromise-revoke kid2 ⇒ its cursors restart
  immediately (no window).
- Salt: rotate session salt ⇒ prior cursors ⇒ `SKILL_SET_CHANGED`
  restart; new mints work.
- **Oracle:** window boundaries exact at 24 h (servable) / 24 h+1 s
  (rejected) under injected clock.

### 4.2 NULLS LAST keyset walk spec (C4 oracle)

- **Corpus:** scores with heavy ties; within the top score, dated
  rows and a NULL block; page sizes 1, 7, 20, 64 (T3 pattern,
  measured) plus page size equal to the NULL-block size.
- **Walk:** full cursor walk via API; compare concatenated ids to
  the reference order computed by the pure-Python `page_after`
  (Gate 2, measured) over the same fixture.
- **Boundary probes (mandatory):** cursor on the last dated row of
  a score (next page must enter the NULL block, not skip it);
  cursor on the first NULL row (dated rows must not reappear);
  cursor on the last NULL row of a score (next page = next score's
  dated rows); cursor at the final row (empty page, clean end).
- **Oracle:** walk = reference order exactly; no duplicates, no
  skips, at every boundary, both majors.

### C4 — keyset pagination with NULL `sort_at`
Execute §4.2 through the API + real schema (T3 proved SQL
equivalence on a scratch table; C4 proves it on the R-b schema
with the partial GIN in the plan path).

### C5 — cursor stability under concurrent updates/evictions
- **Steps:** begin walk under epoch E (pages 1–2 served); B
  revokes approval (safe refresh variant and revocation variant),
  evicts a not-yet-served job (P9 path), and updates a served
  job's `sort_at`; continue walk.
- **Oracle:** safe variant: walk completes on pinned E's snapshot
  semantics (live-keyset contract: rows are read live under pinned
  epoch weights; assert no epoch mixing — every page's scores
  recompute correctly under E's weights); revocation variant: walk
  restarts cleanly with the §3.2 code; evicted job never appears
  in a page served after eviction commits. Never a mixed-epoch
  sequence.

### C6 — IDF integer arithmetic
- **Cases:** (N,df) ∈ {(1,0),(1,1),(500000,0),(500000,500000),
  (2³¹−1,0),(2³¹−1,2³¹−1)} + random sweep vs a Python reference
  using `math.log` with single final floor.
- **Oracle:** `w = floor(1000×ln((N+1)/(df+1)))+1` exact;
  `w(0, 500000) = 13123` (freeze §5); intermediates
  `10000×matched_w×5 < 2⁶³` asserted at max bounds; score ≤10000;
  formula version mismatch rejected (`idf1000_ln_v1` pinned);
  N=0 raises (epoch-0 sentinel has no weights). Runs in 3a
  (schema-independent) and re-asserted against DB-stored weights
  in 3b.

### C7 — deep-page cost parity
- **Steps:** corpus with E > 5,000 eligible; fetch page 1 and the
  page after rank 4,000; record rows processed/scored + buffers
  (`EXPLAIN (ANALYZE, BUFFERS)` on the underlying query, disposable
  majors) and wall time (labelled contention-affected on the
  shared cell).
- **Oracle:** deep page within the first-page M21 per-class
  rows/buffers criteria (freeze §5); no OFFSET in the executed
  plan (plan text assertion).

### C8 — admission interplay
- **Steps:** hold both admission slots (two barrier-held match
  transactions); present a valid cursor request ⇒ 503 +
  Retry-After; release a slot; retry with the **same** cursor.
- **Oracle:** retry succeeds with the same cursor; epoch/cursor
  state unchanged by the rejection (no restart code, no epoch
  bump attributable to the rejected request).

## 5. Extraction-state + convergence hooks (schema-side)

### X1 — transition table exactness
- **Pure part (runs today, measured):** scaffolding tests assert
  against `state.py`: every (state,event) pair is either in
  `TRANSITIONS` or raises `InvalidTransition`; terminal states
  (`failed_permanent`, `unavailable_terminal`,
  `permission_blocked`) have no attempt-outcome edge (no retry);
  re-eligibility: dict bump (`success`/`success_none_recognized`→
  `outdated`, `failed_transient`→`pending` attempts reset,
  `failed_permanent` stays, `permission_blocked` stays); permission
  grant (`permission_blocked`→`pending`); withdrawal (any→
  `permission_blocked` + `purge_required`); content change (any
  except `permission_blocked`→`pending`, attempts reset);
  attempts bounded by `MAX_TRANSIENT_ATTEMPTS` per
  `(content_hash, dict_version)`; backoff monotone and capped.
- **Schema part (3b):** the same table enforced at the DB layer:
  state column CHECK admits exactly the `state.py` value set;
  illegal transitions attempted via the ingestion write path are
  rejected (application guard + constraint), not merely untested.
  Vocabulary decision per dependency doc C-1 is a prerequisite
  assertion (column stores `state.py` values).

### X2 — skip rule
- **Steps:** extract occurrence (success, H, v1); refresh with
  same (H, v1) ⇒ skip (assert no extraction attempt recorded,
  attempts unchanged); change H ⇒ re-eligible; restore H, bump
  dict ⇒ `outdated` ⇒ re-extract; `success_none_recognized` behaves
  identically for skip purposes.
- **Oracle:** skip/extract decisions exact across ≥3 repeated
  refreshes per variation, schema-side (state read from DB).

### X3 — budget deferral + oldest-first (Gate 5 production shape)
- **3b part:** defer postings via budget exhaustion; assert state
  `budget_deferred`, eligible next run, claim order oldest-first
  (assert claim sequence vs `created_at` order under contention,
  SKIP LOCKED).
- **Gate 5 part:** M25 production-shaped convergence case
  (moderate/stressed regimes, freeze §2 numbers) — labelled
  `simulated` unless run on production-shaped disposable data;
  stability inequality re-checked with DEP-C-33 measured f.

### X4 — limiter rejection mapping
- **Steps:** drive B limiter to reject a detail fetch (B Gate 5
  contract; at 3b, B's published interface or its stub, labelled);
  read extraction state.
- **Oracle:** state `budget_deferred` only — never terminal, never
  `failed_transient` with attempt increment (limiter rejection is
  not an extraction attempt). Conformance handles per
  ADMISSION_DESIGN.

## 6. Privilege / exposure (QF-14(a))

### R1 — reader roles cannot bypass provenance predicates
- **Steps:** as each reader role (API reader, search reader):
  direct `SELECT` on evidence/derived tables; read via API views;
  attempt to read a restricted job's evidence and a stale-provenance
  job's union.
- **Oracle:** restricted evidence invisible (RLS/grant assertions:
  row counts 0, not errors-that-confirm-existence where the
  contract requires indistinguishability); API results identical
  to the provenance-filtered reference.

### R2 — no provenance-critical state in reader-readable GUCs
- **Steps:** inventory GUCs set by the application
  (`pg_settings` + code grep recorded in evidence); assert epoch,
  approval, and permission state are read from tables in the query
  snapshot; set a forged GUC value mimicking an epoch and assert
  results unchanged.
- **Oracle:** forged GUC has zero effect (SEC-08 lesson).

### R3 — skills never enter `search_tsv_approved`
- **Steps:** approve a job with skills (both keys); read
  `search_tsv_approved`; search for a skill-only term via ordinary
  search.
- **Oracle:** tsvector contains no skill-derived lexemes (assert
  against the job's non-skill text reference); ordinary search
  results unchanged by skill approval.

## 7. Execution order and F re-proof handles

1. **3a:** S1–S6 + C6 (pure arithmetic part). Gate: all pass both
   majors; S2 predicate literal asserted; S6 diff empty.
2. **3b:** P1–P12, E1–E8, C1–C5, C7–C8, X1 (schema part), X2,
   R1–R3. Gate: all pass both majors **before 3c ingestion
   integration**. P9/X4 may run against E/B contract shapes at 3b
   only if labelled `simulated`; their real-path versions are
   Gate 5 mandatory.
3. **3c:** ingestion integration (extractor hook after
   `normalize_posting`, B fencing context) — no M24 ID is waived
   by 3c starting; a 3b failure found during 3c returns work to 3b.
4. **Gate 5:** full matrix repeated integrated + X3 production-
   shaped + admission conformance + M18 realized measurement.
   Evidence diffed against 3b evidence mechanically (§0.3).
5. **F re-proof (QF-11(b)):** F re-runs M22 behaviours integrated
   at activation using these IDs as stable handles — specifically
   E1, E2, E6, C1, C3, C5, R1–R3 (kill-switch/epoch/cursor/
   privilege surface) plus the §3.1 oracle corpora (seed + corpus
   hash recorded at 3b). F's re-proof evidence uses §0.3 format
   with `"major": "hosted"` only under U-06 authorization;
   disposable re-runs keep their PG version labels. Any ID whose
   spec changes after 3b gets a spec-version note here; IDs are
   never reused for different assertions.

## 8. What runs today vs Gate 3 (honest inventory)

- **Measured today (offline, no schema):** X1 pure transition
  table, §3.2 servability matrix as spec oracle, C1 parameter
  enumeration against `cursor.py`, C6 arithmetic bounds — via
  `tests/skills/schema_prep/` scaffolding and Gate 2 T3 tests.
- **Not measured:** every S/P/E/R assertion against a real Gate 3
  schema; C4/C5/C7/C8 through the API path; all hosted behaviour.
  Nothing in this document upgrades a scaffolding pass into an
  M24 pass.

*Skipped/not checked: production code for epoch servability and
the Gate 3 schema itself (both Gate 3 deliverables); B/E contract
entry points for P9/X4 are referenced by shape, not read from
landed code. Risk: if B/E contract shapes differ at landing, P9/X4
specs need a spec-version note before 3b.*
