# M22 — Revocation-safe weight-epoch design (Track C W4, Gate-1 input)

**Prompt:** JI-PROMPT-2026-12-08-05 (final approval 2026-12-08 01:07 IST), M22.
**Status:** design proposal for Gate 1 freeze. Documentation only — no code,
no schema, no live requests. Every numeric window below is a **proposed**
Gate-1 freeze value (label: estimated/proposed, not measured) unless cited
as measured from prior evidence.
**Sources read:** -05 review M2, M16, M17, M19, M22, M23, §7 Gates 1/3b/4/5;
Track F review (JI-PROMPT-2026-12-08-04) §3 item 4, §3 item 7, §6 items 4–5;
investigation reports §1 (platform facts); cross-track register
DEP-C-17/21/22; PostgreSQL references `lock-short-transactions`,
`lock-deadlock-prevention`, `security-rls-basics` (text only).
**Skills applied:** @ponytail (smallest design that satisfies M22; skips named
in §11), @karpathy-guidelines (assumptions stated, verifiable oracles),
@supabase / @supabase_postgres_best_practices (short transactions, consistent
lock order, RLS deny-by-default; disposable-only, NullPool unchanged).

---

## 0. The one distinction this design turns on: superseded ≠ unsafe

M16 freezes rarity weights per `(dict_version, weights_epoch)` and pins both
per pagination session, so scores are reproducible inside a session while the
corpus moves underneath (live-keyset semantics: unchanged jobs never
duplicate; closed jobs simply absent). M22 then requires that a revocation be
effective *immediately and completely, including through weights and in-flight
pagination*.

Those two requirements force three epoch states, not two:

| State | Meaning | Servable? |
|---|---|---|
| **current** | Latest snapshot for its `dict_version`; new sessions pin it | Yes |
| **superseded-safe** | Replaced by a newer epoch, but its weights were computed only over evidence that is still permission-eligible; no restricted evidence influenced them | Yes, for already-pinned live sessions inside the retention window (§5) |
| **unsafe (audit-only)** | Its weights were influenced by evidence that is no longer permission-eligible (revocation / withdrawal direction, §4) | **No — zero window.** Cursors pinning it restart (§6) |

A fourth transient state, **suspect**, exists between a permission-affecting
commit and the safety determination (§4.2). Suspect is fail-closed: treated
as unservable until cleared. Without the suspect state there is a race window
in which a committed revocation coexists with a still-servable tainted epoch;
M22 forbids that window.

**Why ordinary corpus churn does not make an epoch unsafe.** A job opening,
closing, changing canonical representative, or moving clusters changes which
jobs are candidates and will change future `df` counts. It does not
retroactively taint weights computed over evidence that was — and remains —
permission-eligible. M16's frozen-snapshot semantics exist precisely to absorb
that churn inside a session. Permission changes are different in kind: they
change whether evidence was ever allowed to influence weights at all. This
design therefore classifies every M17 mutation path as permission-affecting
(unsafe-capable), corpus/liveness (refresh-only), or neutral (§2.2), and only
the first class can produce an unsafe epoch. Corpus churn may trigger a
refresh epoch for new sessions (§2.1, trigger T5) but never forces a live
session to restart by itself.

*Gate-1 decision point (flagged, not silently adopted):* M22's sentence "any
… eligibility-affecting event that would alter any `df` count … bumps
`weights_epoch`" admits a literal reading under which every `df`-altering
liveness event bumps the epoch. This design satisfies that reading too:
bumps may be frequent and coalesced (§2.1), because a bump only moves the
*current* pointer for new sessions. Unsafety — the restart-forcing property —
remains permission-based under either reading. Gate 1 should freeze this
interpretation explicitly; the alternative (every `df` change restarts live
sessions) would make pagination unusable during active extraction and
contradicts M16's session pinning. Consequence of rejecting this
interpretation: live sessions restart on ordinary ingestion churn; the
differential oracle in §9 still passes, but pagination liveness does not.

---

## 1. Objects and version axes

Four independent axes appear in or around a match cursor. None substitutes
for another; §7.3 freezes their joint validation order.

| Axis | Scope | Meaning | Carried in cursor? |
|---|---|---|---|
| `dict_version` | Global, monotonic | Dictionary content version (skill IDs, labels, aliases, retired flags) | Yes |
| `weights_epoch` | Per `dict_version`, monotonic from 1 | Rarity-weight snapshot generation (§3) | Yes |
| provenance epoch (M17) | Per canonical job | Recompute generation; compare-and-swap guard against stale overwrites | No — enforced via `state='current'` + fingerprint predicate at query time |
| `kid` | Global | HMAC key-bundle identifier (cursor MAC key + fingerprint key, §8) | Yes |

`weights_epoch` numbering is per-`dict_version`: a dictionary bump starts a
new epoch lineage at 1 under the new `dict_version`. The pair
`(dict_version, weights_epoch)` is the snapshot key (M16). Epoch 0 is reserved
as the empty-corpus sentinel (§6.3): `N = 0`, no `df` rows, valid and safe.

Weights snapshot content per epoch: one row per skill with `df > 0`
(`skill_id`, `df`, `weight_int`), plus the epoch record (§7.1). Skills absent
from the snapshot have `df = 0` and receive the Gate-1-frozen smoothing weight
at score time (M16: zero-`df` user skills still count in `user_w`). Weights
are integers (`IDF×1000` precomputed at snapshot build, M16); no float at
query time. The smoothing formula and its version identifier are frozen in
Gate 1 and recorded on every epoch record; a smoothing change is a new
`dict_version`-level decision, never a silent epoch mutation.

---

## 2. Epoch lifecycle

### 2.1 Creation triggers (new epoch for new sessions)

A new epoch is computed and becomes `current` on any of:

- **T1 — Skill-approval grant or revoke** (M2 two-key, skill key). Grant and
  revoke both bump; they differ in safety outcome (§4).
- **T2 — Metadata-approval revoke** (M2 two-key, metadata key). Metadata
  *grant* alone does not bump: without the skill key it adds no skill
  evidence, so `df`/`N` cannot change. It is audit-recorded; the bump occurs
  when/if the skill key is granted. (If Gate 1 prefers bump-on-any-approval-
  write for simplicity, T2-grant bumps produce a byte-identical snapshot and
  the §4.2 equality check clears them without restart — behaviour is
  equivalent, cost is one redundant computation. This design skips the
  redundant computation.)
- **T3 — M23 permission-state change** affecting derive/retain/use
  eligibility for any source class (grant or withdrawal; see
  `M23_PERMISSION_MATRIX.md`). Withdrawal direction is unsafe-capable;
  grant direction follows grant semantics.
- **T4 — `dict_version` activation.** First epoch under the new dictionary is
  computed over jobs re-extracted to that version (initially `N` may be 0;
  epoch 0 sentinel applies until `N > 0`).
- **T5 — Freshness refresh (corpus drift).** When `df` drift since the
  current epoch exceeds a Gate-1-frozen threshold (proposed: any skill's
  `df` relative change ≥ 10% **or** epoch age ≥ 24 h, whichever first —
  proposed values, to be frozen with M21 resource evidence), a refresh epoch
  is computed for new sessions. Refresh epochs supersede; they never mark
  predecessors unsafe. T5 exists so new-session rarity does not go stale
  indefinitely between permission events; it is not a correctness mechanism.

Trigger coalescing: multiple triggers inside one recomputation window produce
one new epoch computed over the latest committed permission state. Epoch
creation is never performed inside a match request; match requests only read
epoch state (§6).

### 2.2 Classification of every M17 mutation path

Gate 1 must enumerate every mutation path with its provenance hook (M17);
this table adds the M22 classification for the same paths. A path missing
from this table fails Gate 3 review, mirroring M17's rule.

| Mutation path (M17) | M22 class | Epoch effect |
|---|---|---|
| Skill-approval grant | Permission (grant dir.) | T1 bump; predecessor superseded-safe if §4.2 confirms grant-only delta |
| Skill-approval revoke | Permission (revoke dir.) | T1 bump; predecessor suspect → unsafe iff `df`/`N` differ (§4) |
| Metadata-approval grant | Neutral for weights | No bump (audit only) until skill grant |
| Metadata-approval revoke | Permission (revoke dir.) | T2 bump; suspect → unsafe iff `df`/`N` differ |
| M23 permission grant (derive/retain) | Permission (grant dir.) | T3 bump once derivation yields eligible evidence; before any eligible evidence exists, audit only |
| M23 permission withdrawal | Permission (revoke dir.) | T3 bump; suspect → unsafe iff `df`/`N` differ; purge/quarantine per M23 matrix runs under the same suspect marking |
| Extraction success/failure transition (permitted source) | Corpus | Provenance recompute (M17); T5 drift accounting only |
| Dictionary bump / re-extraction | Lineage | T4; old-dict epochs governed by dict retention (§5.3), not unsafety |
| Occurrence closure / reopening | Corpus | Provenance recompute; T5 accounting only |
| Canonical replacement | Corpus | Provenance recompute; T5 accounting only |
| Cluster merge / split | Corpus | Provenance recompute; T5 accounting only |
| Track E promotion / eviction / tombstone rejoin (retention mechanics) | Corpus | Provenance recompute (M17 scenarios 9–10); T5 accounting only. Eviction *caused by* an M23 withdrawal is classified by the withdrawal (T3), not by the eviction mechanics |
| Skill retirement in dictionary | Lineage | Takes effect at next `dict_version` (retired flag is part of the dict snapshot); no mid-session effect |

### 2.3 Lifecycle state machine

```
                 T1–T5 trigger
                      │
                      ▼
              ┌──────────────┐   safety check (§4.2)
              │  computing   │ ──────────────────────┐
              └──────────────┘                       ▼
                      │                    ┌──────────────────┐
                      ▼                    │  current (safe)  │
              (born suspect if a           └──────────────────┘
               permission commit raced       │  T1–T5 (new epoch current)
               the computation, §3.3)        ▼
                                   ┌───────────────────────┐
              permission commit    │   superseded-safe     │── window expiry ──┐
              (revoke direction)   └───────────────────────┘                   │
                      │                        │ permission commit           ▼
                      ▼                        ▼ (revoke dir.)        ┌──────────────┐
              ┌──────────────┐         ┌──────────────┐              │ audit-only   │
              │   suspect    │ ──────▶ │    unsafe    │ ───────────▶ │  (retired)   │
              └──────────────┘  df     └──────────────┘  weights     └──────────────┘
                      │        differ    rows purged at
                      │ df identical     transition (§7.1)
                      └─────▶ back to current / superseded-safe
                              (audit event recorded; no restart)
```

Invariants:

- Exactly one `current` epoch per retained `dict_version` at any time
  (epoch 0 counts as current when `N = 0`).
- A live epoch is never mutated (M16/M22). Corrections are new epochs.
- `suspect` and `unsafe` epochs serve no match query, including page-1
  pinning (§6.2).
- State transitions are single-writer (epoch manager) with compare-and-swap
  on `(dict_version, weights_epoch, state)`; concurrent transition attempts
  serialize on the epoch row lock (§3.3).

---

## 3. Epoch computation

### 3.1 Population (eligible evidence only)

Computed exactly over the M16 population, frozen here to remove the one
ambiguity in M16's wording:

- **Base set `B`:** canonical jobs with `status='open'`, two-key eligible
  (metadata-approved **AND** skill-approved, M2), provenance-current
  (`state='current'` **and** provenance input fingerprint matches the job's
  current eligible-occurrence set, M17), `skill_dict_version = dict_version`
  of the epoch, and derived union computed over M23-`permitted` (publish/use)
  occurrences only. `restricted_retain_no_use` evidence is retained but
  contributes nothing; `restricted_no_retain` evidence does not exist.
- **`df(s)`:** number of jobs in `B` whose derived union contains `s`.
- **`N`:** `|B|`. Jobs whose eligible occurrences all extracted
  `none_recognized` (success, empty array) are in `B` and in `N`, contributing
  to no `df`. Jobs pending/failed/deferred/unavailable/outdated, stale or
  failed provenance, closed, non-canonical, or two-key-ineligible are in
  neither `df` nor `N`. This makes numerator and denominator the same base
  set, which is the only reading under which `df(s) ≤ N` always holds; Gate 1
  freezes it.

Restricted, closed, non-canonical, failed, outdated, stale-provenance, and
retained-but-not-usable evidence contributes nothing to `df`, `N`, weights,
candidate generation, counts, `bounded`, or any other observable (M2/M16).

### 3.2 Input fingerprint

Each epoch record stores three hashes, all SHA-256 over canonical encodings
(sorted, length-prefixed fields; encoding version recorded):

1. **`input_fingerprint`** (M22's "eligible-set hash + `dict_version` +
   computation timestamp", made precise): hash over `dict_version`,
   smoothing version, computation timestamp, and the eligible-set hash —
   itself a hash over the sorted list of `(job_id, provenance_fingerprint)`
   pairs for jobs in `B`. The provenance fingerprint (M17) already binds
   contributing occurrence IDs, evidence versions, and eligibility inputs, so
   the eligible-set hash transitively binds the evidence. Purpose: audit and
   reproducibility (recompute `B` from the same snapshot ⇒ same hash).
2. **`permission_fingerprint`:** hash over the sorted permission vector —
   one row per known source: `(source_key, metadata_approved,
   skill_approved, m23_permission_state)` — as read in the computation
   snapshot. Purpose: safety determination (§4).
3. **`df_vector_hash`:** hash over sorted `(skill_id, df)` pairs with
   `df > 0`, plus `N`. Purpose: equality check in §4.2 and differential
   oracle comparison (§9) without retaining full vectors for audit epochs.

`input_fingerprint` mismatch alone means *superseded* (the corpus moved).
Unsafety is determined from `permission_fingerprint` + `df` comparison
(§4.2). This two-level reading is what M22's "fingerprint mismatch" detection
means operationally; Gate 1 freezes the encodings.

### 3.3 Computation transaction and lock ordering

Computation runs outside match requests, in a short transaction
(`lock-short-transactions`: no HTTP, no extraction compute inside; extraction
already happened in ingestion per M5/M17):

1. Open transaction, `SET LOCAL statement_timeout` (Gate-1 value; computation
   is one aggregate over `B` plus fingerprint reads).
2. Read the permission vector and compute `df`/`N` from a single consistent
   snapshot. Acceptable implementations (Gate 1 freezes one): (a) one
   statement combining permission read + aggregate via CTEs under READ
   COMMITTED, or (b) REPEATABLE READ transaction. Per-statement READ
   COMMITTED across multiple statements is **rejected**: it can mix
   pre-/post-revocation state inside one epoch.
3. Compute fingerprints from that same snapshot.
4. Insert epoch record (`computing` → safety check) and weights rows.
5. Safety recheck before publishing: re-read `permission_fingerprint` under
   the epoch-row lock; if a permission commit raced the computation, the new
   epoch is born `suspect` and §4.2 runs before it can become `current`.
   Otherwise atomically flip `current` pointer (update predecessor to
   `superseded-safe`, new epoch to `current`) in the same transaction.
6. Commit. Bounded retry on `40P01`/`40001` (M17 discipline); zero unhandled
   deadlock escapes.

Lock order extends M17's order with the epoch row last (epoch state is
derived from approval state, so it is locked after its inputs;
`lock-deadlock-prevention`: one global order everywhere):

```
approval/source row → cluster row(s) by id → job rows ORDER BY id FOR UPDATE
  → occurrence rows ORDER BY id → weights-epoch row(s) by (dict_version, weights_epoch)
```

Permission-affecting transactions (approval grant/revoke, M23 state change)
follow this order and, **in the same transaction** as the approval write and
M17 stale-marking, mark the affected `current` epoch `suspect` (revoke
direction) or enqueue a T1/T3 recomputation (grant direction). Same-transaction
suspect marking is what closes the race window: no committed revocation is
ever visible alongside a still-servable tainted epoch. Grant-direction
transactions do not need suspect marking (old weights exclude the new
evidence, §4.1) but do enqueue recomputation so new sessions pin fresh
weights promptly; Gate 1 freezes the maximum grant-to-new-epoch latency
(proposed: recomputation enqueued synchronously, executed by the epoch
manager before the next page-1 pin is required to observe it — tests assert
the bound, §9 E3).

Match queries never lock epoch rows `FOR UPDATE`; they read epoch state in
the query snapshot (§6.2). Epoch computation therefore never blocks matching
except through the fail-closed suspect state, which is intentional.

---

## 4. Unsafe epochs: definition and detection

### 4.1 Definition

An epoch `E` under `dict_version D` is **unsafe** iff recomputing `df`/`N`
over the currently permission-eligible base set (same `D`, same smoothing
version) yields a `df` vector or `N` different from `E`'s, **and** the
permission delta between `E`'s `permission_fingerprint` and the current
permission vector contains at least one revocation-direction change
(skill revoke, metadata revoke, M23 withdrawal, or a mixed delta containing
any of these).

Corollaries, each load-bearing for §9:

- **Grant-only deltas never make an epoch unsafe.** Old weights were computed
  without the newly granted evidence, so no restricted evidence influenced
  them. The epoch is superseded-safe once the grant epoch becomes current.
  Coverage rule: scoring newly eligible jobs under old weights uses the
  smoothing weight for skills absent from the old snapshot (defined, never
  an error); §9 E3 hand-verifies those scores.
- **Zero-contribution revocations do not make an epoch unsafe.** If the
  revoked source contributed no job to `B` (or its removal leaves every
  `df` and `N` unchanged — possible only when `N` is also unchanged, i.e.
  the source had no base-set jobs), recomputed weights are identical and
  the epoch remains safe. No restart is forced. This is the precise content
  of "fingerprint mismatch" detection: permission mismatch triggers the
  check; `df` identity clears it.
- **Corpus-only deltas never make an epoch unsafe** (§0). `df` will differ
  after ordinary churn, but without a revocation-direction permission delta
  the epoch is at most superseded.

### 4.2 Detection procedure

On every revocation-direction permission commit:

1. Same transaction: approval/M23 write + M17 stale-marking + mark `current`
   epoch `suspect` (and any `superseded-safe` epoch whose
   `permission_fingerprint` predates the commit — in practice all servable
   epochs for that `dict_version` whose permission vector includes the
   revoked source as eligible; marking all servable epochs suspect is the
   simpler correct rule and is adopted: recomputation clears each
   individually). Enqueue epoch recomputation (highest priority).
2. Recomputation (§3.3) computes candidate `df`/`N` and fingerprints over
   current state.
3. Compare candidate `df_vector_hash` + `N` to each suspect epoch:
   - Identical ⇒ clear `suspect` back to its prior state (`current` if it
     still is, else `superseded-safe`); record audit event
     `suspect_cleared_df_identical` with both fingerprints. No new epoch
     needed if the cleared epoch was `current` and no grant delta is pending.
   - Different ⇒ suspect epoch becomes `unsafe` → audit-only (§7.1); the
     candidate becomes the new `current` epoch. Cursors on the unsafe epoch
     restart (§6.1) from the moment of the original revocation commit
     (they already restarted during `suspect`; the restart code may refine
     from suspect to unsafe, §6.1 — client action identical).
4. Grant-direction commits skip step 1's suspect marking; recomputation
   publishes a new `current` and demotes the predecessor to
   `superseded-safe` directly.

Detection latency: the suspect period lasts from revocation commit to
recomputation completion. During it, matching fails closed (§6.2). Gate 1
freezes a recomputation latency budget (proposed: p95 ≤ 5 s on disposable
125K corpus — proposed, to be measured in Gate 5, label: not measured).
The budget is an availability property, never a safety relaxation: exceeding
it extends fail-closed interruption, it never re-enables suspect weights.

---

## 5. Servable-retention bounds

### 5.1 Bounds

- `current`: always servable.
- `superseded-safe`: servable while **all** of: (a) its `dict_version` is
  retained (§5.3); (b) age since supersession ≤ live-session window
  (**proposed freeze: 24 h**, aligned with the M16 `kid` previous-key window
  example so a session is bounded by one clock, not two); (c) it is within
  the servable-count cap (**proposed freeze: current + at most 4
  superseded-safe epochs per `dict_version`**; older ones retire to
  audit-only even inside the time window). Both numbers are Gate-1 freeze
  proposals (label: proposed, not measured); Gate 5 measures storage per
  retained epoch into the M18 handoff (weights rows ≤ 50K skills/epoch,
  M16/R3).
- `suspect`: servable window **zero** (fail-closed from revocation commit).
- `unsafe`: servable window **zero**; transition to audit-only purges weights
  rows (§7.1). Revocation therefore shortens the window to zero for affected
  sessions exactly as M22 requires; grant-superseded sessions keep the full
  window.

Window expiry retires the epoch to audit-only; cursors still pinning it
restart with the retired-epoch code (§6.1). Expiry is evaluated at cursor
validation time against stored `superseded_at`, not by a background sweeper
alone (a sweeper purges rows; validation must not depend on sweeper
timeliness — an expired-but-unswept epoch still restarts).

### 5.2 What retention costs and why it is bounded

Each servable epoch retains its weights rows. Unbounded retention would grow
storage with every permission event and keep stale rarity servable
indefinitely. The time + count caps bound both. Audit records (§7.1) are
retained indefinitely (small, fixed-size rows; counted as operational
records in the M18 handoff) because revocation auditability must outlive
servability.

### 5.3 Interaction with dictionary retention

`dict_version` retention (M16: a pinned session continues while its
dictionary version is retained; unknown/retired version ⇒ 400 restart) is
the outer bound: retiring a `dict_version` retires all its epochs to
audit-only in the same operation. Proposed freeze: retain current
`dict_version` + one predecessor (the version a live session could have
pinned immediately before a bump), each with its §5.1 epoch bounds. A dict
bump does not make predecessor epochs unsafe; retirement makes them
unservable with the dict-retired restart code, distinguishable in logs from
revocation unsafety.

---

## 6. Cursor behaviour

Cursor format, fingerprint, and `kid` mechanics are M16's (HMAC-SHA256,
payload carries `final_score, sort_at, id, dict_version, weights_epoch, kid,
session_salt, fingerprint`; raw skill arrays never stored). This section
freezes the M22-specific behaviour on top of M16.

### 6.1 Restart error contract (historical cursors fail closed)

Any cursor that cannot be served under its pinned `(dict_version,
weights_epoch)` returns:

- **HTTP 400**, `Content-Type: application/json`, body exactly:

```json
{"error": {"code": "<CODE>", "message": "<fixed generic message>", "restart": true}}
```

- `<CODE>` ∈ {
  `MATCH_CURSOR_EPOCH_UNSAFE` (unsafe or suspect epoch),
  `MATCH_CURSOR_EPOCH_RETIRED` (superseded-safe window/count expiry),
  `MATCH_CURSOR_DICT_RETIRED` (dictionary version retired/unknown),
  `MATCH_CURSOR_SKILL_SET_CHANGED` (fingerprint mismatch),
  `MATCH_CURSOR_INVALID` (MAC/format/`kid` failure, incl. expired `kid`)
  }. Validation failures unrelated to pagination (unknown/retired skill in
  pinned dict, empty set, >200 IDs) keep their M6 codes with
  `restart: false` where the client must fix the skill set rather than
  merely restart; Gate 1 freezes the full code table alongside M6.
- **No partial data:** no `results` array, no candidate counts, no
  `bounded`/`has_next`, no scores, no weights, no epoch/dict numbers, no
  timestamps, no echoed skill IDs. The body is byte-identical for all
  requests eliciting the same code (modulo transport headers excluded by
  the §9 normalization list). In particular the body must not reveal which
  source was revoked, whether `df` changed, or current epoch numbers —
  epoch counters would themselves be an observable channel differing across
  differential corpora (§9.2).
- **Client action (contract):** discard the cursor and re-issue a page-1
  request with the same skill set (re-validated server-side). The server
  never silently substitutes page 1 for a failed cursor: silent substitution
  would mix sessions and bypass skill-set revalidation.
- **Suspect vs unsafe codes:** during `suspect`, paged requests return
  `MATCH_CURSOR_EPOCH_UNSAFE` (the epoch may yet clear; the code means
  "not servable now, restart", and a restarted page-1 during the suspect
  window follows §6.2). If the epoch later clears as `df`-identical, the
  original cursor would have been servable — but it already restarted.
  That spurious restart is the accepted cost of fail-closed suspect marking;
  §9 E5 measures its frequency (expected: only zero-contribution
  revocations, rare by construction). Gate 1 may alternatively freeze a
  distinct `MATCH_CURSOR_EPOCH_SUSPECT` code with retry guidance; client
  action (restart) is identical, so this design keeps one code (ponytail:
  no extra code without a distinct client action).

### 6.2 New-session pinning and suspect-window page-1

Page-1 (no cursor): the server reads the `current` epoch pointer, epoch
safety state, candidate generation, and scoring weights in **one consistent
snapshot** (single-statement CTE under READ COMMITTED, or REPEATABLE READ
transaction — Gate 1 freezes one; per-statement snapshots across validation
and query are rejected, §7.3). It pins `(dict_version, weights_epoch)` from
that snapshot into the minted cursor.

- If `current` is safe: serve page 1, mint cursor (or `has_next: false`).
- If `current` is `suspect` (recomputation pending): **HTTP 503**,
  `{"error": {"code": "MATCH_EPOCH_RECOMPUTING", "message": "...",
  "restart": true}}` with `Retry-After` (Gate-1 value, proposed 1 s).
  Never serve suspect weights, never fall back to a superseded epoch for a
  *new* session (new sessions always pin current safe, M22). 503 (not 400)
  because the request is well-formed; the server is temporarily unable to
  serve safely. §9 E10 asserts zero suspect-weight responses.
- Concurrent revocation racing page-1: snapshot semantics guarantee the
  response is fully pre-revocation (old epoch + old candidate set) or fully
  post-revocation (503 during suspect, then new epoch + new candidate set),
  never mixed. §9 E2 classifies every racing response against deterministic
  pre/post oracles.

### 6.3 Empty-corpus sentinel (today's zero-approval state)

With zero two-key approvals (confirmed current state), `B` is empty for
every `dict_version`. Epoch 0 (`N = 0`, no weights rows, safe) is `current`.
Page-1 returns **200** with `results: []`, `bounded: false`,
`has_next: false`, no cursor. Any cursor naming epoch 0 (minted only if a
future contract mints empty-page cursors — this design mints none) would
validate as safe-but-empty. The differential oracle (§9.2) under zero
approvals requires byte-identical empty responses across corpora differing
only in restricted evidence — satisfied trivially, and tested explicitly so
the zero-approval state is proven, not assumed.

---

## 7. Joint validation, provenance interaction, storage

### 7.1 Storage and audit record

Design-level tables (schema authoring is Gate 3a; columns frozen in Gate 1):

**`weights_epoch_record`** — one row per epoch, retained indefinitely:
`(dict_version, weights_epoch)` PK; `state` ∈ {current, superseded_safe,
suspect, unsafe_audit, retired_audit}; `created_at`, `superseded_at`,
`suspect_at`, `unsafe_at`, `retired_at`; `input_fingerprint`,
`permission_fingerprint`, `df_vector_hash`; `n_eligible` (`N`);
`smoothing_version`; `trigger_kind` (T1–T5) + `trigger_ref` (approval-record
or permission-change identifier — an ID, never restricted content);
`encoding_version` for fingerprint canonicalization.

**`weights_snapshot`** — `(dict_version, weights_epoch, skill_id)` PK,
`df`, `weight_int`. Rows exist only while the epoch is servable
(`current`/`superseded_safe`). Transition to `unsafe_audit`/`retired_audit`
deletes the epoch's snapshot rows in the same transaction as the state
change (M22: unsafe epochs retained only as audit records, never as servable
snapshots). The audit record's `df_vector_hash` preserves comparability for
§9 without preserving servable weights.

Access posture (M17/M11, `security-rls-basics`): both tables live in a
non-exposed schema, or in an exposed schema with RLS enabled deny-by-default
(no `anon`/`authenticated` policies) — Gate 1 records which; hosted posture
is **not measured** and re-proof is DEP-C-20. App role only. Audit rows are
append-only except for epoch-manager state transitions (CAS-guarded);
no `UPDATE` path exists for fingerprints or timestamps. Secrets (HMAC keys)
never appear in either table.

M18 handoff fields contributed by this design: bytes per servable epoch
(heap + indexes) × §5.1 caps; audit-record growth rate (rows per permission
event); suspect-window recomputation cost (aggregate scan over `B`).

### 7.2 Interaction with M17 provenance epochs

- Provenance epoch (per job) and weights epoch (per dict) advance
  independently. A provenance recompute does not bump `weights_epoch`
  (corpus class, §2.2); a weights recomputation does not touch provenance.
- Match query enforces both: candidates require provenance-current
  (M17 predicate incl. fingerprint match) **and** scoring uses the pinned
  weights epoch validated servable in the same snapshot (§7.3). A job going
  stale mid-session disappears from later pages (live-keyset); its earlier
  pages remain valid history. A job whose provenance change was caused by
  revocation disappears *and* the epoch goes suspect/unsafe — both
  mechanisms fire from the same revocation transaction (M17 stale-marking +
  §4.2 suspect marking), so no page can serve the job under tainted weights
  in between.
- Weights computation reads provenance-current state at its snapshot (§3.1);
  jobs stale at that instant are excluded from `df`/`N` and re-enter future
  epochs when recompute restores `current`. Recompute failure (`failed`
  provenance) likewise excludes; §9 E9 covers the race.

### 7.3 Joint cursor-validation order (frozen)

Executed in order; first failure returns §6.1's contract; **no candidate
query runs on any failure path** (steps 1–5 need at most a dictionary lookup):

1. **Structure:** version byte, base64url decode, length bounds, field types
   → `MATCH_CURSOR_INVALID`.
2. **`kid`:** must be current, or previous within its rotation window (§8)
   → `MATCH_CURSOR_INVALID`. (Unknown/expired `kid` never reaches MAC or
   epoch checks, so `kid` probing cannot elicit epoch state.)
3. **MAC:** HMAC-SHA256 verify, constant-time → `MATCH_CURSOR_INVALID`.
   (Only MAC-valid cursors can elicit restart codes below; forgery cannot
   probe epoch safety.)
4. **Fingerprint + skill validation:** recompute
   `HMAC(key_fp, session_salt ‖ canonical_sorted_skill_ids ‖
   dict_version_from_cursor)`, constant-time compare → mismatch:
   `MATCH_CURSOR_SKILL_SET_CHANGED`. Skills unknown/retired in the *pinned*
   dict → M6 validation 400. Fingerprint binds the cursor's dict, so a dict
   bump alone never causes fingerprint mismatch.
5. **Dict servability:** pinned `dict_version` retained (§5.3) →
   `MATCH_CURSOR_DICT_RETIRED`.
6. **Epoch servability + safety:** `(dict_version, weights_epoch)` exists,
   state ∈ {current, superseded_safe}, within §5.1 bounds, read **in the
   match query snapshot** → otherwise `MATCH_CURSOR_EPOCH_UNSAFE` /
   `MATCH_CURSOR_EPOCH_RETIRED`.
7. **Query:** keyset predicate + scoring with pinned-epoch weights over
   provenance-current candidates (M16 total order; `bounded` counted over
   the eligible set only).

Steps 6–7 share one snapshot (single statement or REPEATABLE READ, §6.2).
This closes the time-of-check/time-of-use gap: a revocation committing
between validation and query either precedes the snapshot (step 6 sees
`suspect`/`unsafe` → restart) or follows it (response is fully
pre-revocation, acceptable per M22 race semantics). Mixed-epoch scoring is
impossible by construction; §9 E2 proves it empirically.

Order rationale: authenticity (2–3) before semantics, so unauthenticated
input learns nothing; fingerprint (4) before epoch safety (6), so skill-set
probing cannot elicit epoch state; dict (5) before epoch (6) because epochs
are dict-scoped.

---

## 8. Key rotation (`kid`) vs epoch independence

- `kid` identifies a key bundle: cursor MAC key + fingerprint key (`key_fp`),
  versioned together so rotation is atomic per cursor. Keys come from the
  secret store/environment only (Track F owns production separation,
  DEP-C-21); never repo/DB/logs (M16).
- Rotating `kid` does not bump `weights_epoch`; bumping `weights_epoch`
  does not rotate `kid`. New cursors mint only under the current `kid`;
  previous `kid` verifies for a bounded window (**proposed freeze: 24 h**,
  M16's example, aligned with §5.1's window), then rejects as
  `MATCH_CURSOR_INVALID` with `restart: true`.
- Combinations: previous-`kid` + safe epoch ⇒ serve; previous-`kid` +
  unsafe epoch ⇒ epoch restart (MAC passed first, §7.3); expired-`kid` +
  safe epoch ⇒ invalid/restart (authenticity window closed; fail-closed
  even though scores would have been safe).
- Emergency rotation (suspected compromise): immediate `kid` retirement,
  zero window; all cursors restart; epoch safety unchanged; new sessions
  proceed under new `kid` + current safe epoch. Emergency rotation is a
  Track F operational procedure (DEP-C-21); Track C freezes only the
  validation behaviour above.
- `key_fp` rotation without bundle versioning would invalidate every
  fingerprint as `SKILL_SET_CHANGED`; bundle versioning avoids a spurious
  distinct failure mode. Gate 1 freezes the bundle definition with Track F.

---

## 9. Test design (Gate 3b entry proof; Gate 5 integrated repeat)

Environment for every test: disposable PostgreSQL **16 and 17** (M24);
PG16-only evidence never satisfies a criterion. Two-connection barrier
interleavings for concurrency tests (M17 standard). Every run records PG
version, dataset seed, and environment. **Gate 3b** requires E1–E11 + D1–D4
green on both majors before persistent ingestion integration (M24);
**Gate 5** repeats them integrated, plus the 125K-corpus oracle subset and
suspect-latency measurement. A failure in 3b blocks 3c; it is never deferred.

### 9.1 Concurrency scenarios (E1–E11)

Common oracle vocabulary: **pre-response** = deterministic response computed
over the pre-event committed state (eligible set + epoch + weights);
**post-response** = same over post-event state. Deterministic because M16
scoring/selection is total-ordered and integer-only. Byte comparison excludes
only transport headers on the §9.2 normalization list.

| ID | Scenario | Oracle / pass criteria |
|---|---|---|
| E1 | Revoke mid-pagination: page 1 under epoch E, commit skill revoke, request page 2 | 400 `MATCH_CURSOR_EPOCH_UNSAFE`, zero results, body byte-identical to E1-restart in the restricted-evidence-free corpus (D2). Any 200 = fail |
| E2 | Revoke racing match query (page-1 and paged variants; barriers: revoke commits before snapshot / after snapshot before response / during scoring) | Every response equals pre-response **or** post-response (or §6.2 503 in suspect window) byte-for-byte. Mixed-epoch response (post candidate set × pre weights or vice versa) = fail. Zero 5xx other than defined 503 |
| E3 | Grant during session: session on E, grant new source, E+1 becomes current | Old session pages score exclusively with E weights (hand-computed scores incl. smoothing-weight skills from new source); new session pins E+1. Grant-to-E+1 latency within Gate-1 bound. Any old-session score using E+1 weights = fail |
| E4 | Metadata revoke with skill approval standing; and skill revoke with metadata standing | Identical outcomes to E1/E2 via the respective path; epoch unsafe determination matches §4.1 in both |
| E5 | Zero-contribution revoke: revoked source has no base-set jobs | Epoch clears suspect as `df`-identical; pagination continues without restart **after** recomputation; during suspect window paged requests restart (accepted spurious restart, counted and reported). Post-clear scores unchanged. (If Gate 1 freezes conservative any-revoke-restarts instead, E5 asserts permanent restart — decision recorded in Gate 1; this design recommends `df`-identical clearing) |
| E6 | Concurrent double-revoke; grant racing revoke | Final `current` epoch `permission_fingerprint` equals final committed permission vector; every intermediate epoch that included revoked evidence is audit-only; no epoch computed over mixed permission state is ever marked safe. Serialization-order oracle per M17 |
| E7 | Dict bump mid-pagination; then dict retirement | Pre-retirement: old session serves only `skill_dict_version = pinned` candidates, scores under old-dict epoch. Post-retirement: 400 `MATCH_CURSOR_DICT_RETIRED`. New sessions pin new dict. Cross-version candidate in any page = fail |
| E8 | `kid` rotation mid-pagination; window expiry; emergency rotation | In-window previous-`kid` + safe epoch serves; expired/emergency ⇒ 400 `MATCH_CURSOR_INVALID` restart; previous-`kid` + unsafe epoch ⇒ epoch restart code (proves §7.3 order). New cursors always current `kid` |
| E9 | Provenance stale/failure racing match query and epoch recomputation | Stale/failed job absent from every response whose snapshot follows the stale commit; recomputation population excludes it; no partial union ever served (M17 oracle). Fail-closed injection: recompute failure ⇒ 0 appearances until success |
| E10 | Suspect-window behaviour: requests issued continuously across revocation + recomputation | Zero responses scored with suspect weights; paged ⇒ restart, page-1 ⇒ 503 `MATCH_EPOCH_RECOMPUTING`; after recomputation, page-1 serves new epoch. Suspect duration measured and reported vs Gate-1 budget (measurement, not safety gate) |
| E11 | Epoch computation racing revocation commit (computation snapshot before/after/during) | Resulting epoch is clean post-revocation **or** born-suspect then superseded; never safe with pre-revocation weights once revocation is committed. Audit trail (fingerprints + timestamps + CAS outcomes) proves ordering |

Deadlock/serialization pass criteria across E1–E11: bounded retry on
`40P01`/`40001` only; zero unhandled deadlock escapes into ingestion or
match 5xx; lock order (§3.3) violations detected by `log_lock_waits`
review = fail.

### 9.2 Differential leakage oracle (D1–D4)

**Corpus pair.** Base corpus `B`: eligible sources only. Augmented corpus
`B+R`: byte-identical eligible content plus restricted evidence `R`
comprising: metadata-approved/skill-unapproved sources;
skill-approved/metadata-unapproved sources; M23 `restricted_retain_no_use`
evidence; closed and non-canonical variants of eligible jobs. `R` must
contain: skills unique to `R` (rare-`df` probes), skills overlapping eligible
skills (`df`-inflation probes), jobs that would rank first if leaked, and
boilerplate-heavy descriptions (extraction false-positive probes). Corpus
construction is frozen (seed recorded) so Gate 3b and Gate 5 run the same
oracle.

**Query set.** ≥50 frozen queries (M17 floor): M16 classes (common-skill,
mixed 10-skill, rare `df` < 0.1%, single-skill, 200-skill maximum), picker
queries, full cursor walks to exhaustion, and error-path queries (forged
MAC, expired `kid`, retired skill, skill-set change).

**Normalization list (only exclusions from byte comparison):** `Date`,
request-ID, and timing headers. Body bytes, status, `bounded`, `has_next`,
matched counts, order, and scores compare exactly. Weights comparison:
full `(skill_id, df, weight_int)` sets for servable epochs;
`df_vector_hash` + `permission_fingerprint` + `N` for audit epochs.

| ID | Oracle | Pass criteria |
|---|---|---|
| D1 | Current-epoch differential: run query set on `B` vs `B+R` | Byte-identical responses **and** identical current-epoch weights tables. Any differing byte = leakage defect, hard fail |
| D2 | Historical-epoch differential: grant `R` partially (epoch E1), retain E1 as superseded-safe, revoke (E2); compare `B`-history vs `B+R`-history at every retained epoch | Identical weights tables for every servable-retained epoch; identical audit hashes for audit-only epochs; identical responses for sessions pinned to each retained epoch |
| D3 | Pre-revocation cursor replay: mint cursor in `B+R` while `R` eligible, revoke `R`, replay; also restart and compare page 1 to `B`-only page 1 | Replay ⇒ 400 restart, zero restricted influence; restarted page 1 byte-identical to `B`-only page 1. Symmetric case (cursor minted in `B`, replayed in post-revocation `B+R`) ⇒ restart iff epoch unsafe, else byte-identical page |
| D4 | Zero-approval differential: D1 with all approvals revoked (epoch 0) | Byte-identical empty responses (§6.3); weights tables both empty; picker responses identical |

Gate 5 additionally runs D1–D3 on the disposable 125K production-shape corpus
(subset of queries if runtime requires, subset frozen in Gate 1 — criteria
unchanged). Oracle failures are defects with new problem IDs (M20), never
threshold adjustments.

### 9.3 Gate placement summary

| Gate | Required green (PG16 **and** PG17) |
|---|---|
| 3b (pre-integration, M24) | E1–E11, D1–D4 on the frozen oracle corpora; §7.3 order tests (forgery cannot elicit epoch codes); §6.1 body byte-identity tests |
| 4 (API contract) | M16 cursor-abuse matrix incl. E1/E7/E8 restart cases as contract tests; determinism ×100 |
| 5 (integrated) | E1–E11 + D1–D4 repeated integrated; 125K oracle subset; suspect-latency + recomputation-cost measurements; M21 resource evidence with epoch validation in the query path |

---

## 10. Decisions Gate 1 must freeze (this design proposes; Gate 1 disposes)

1. Superseded-vs-unsafe interpretation (§0) — proposed: permission-based
   unsafety, coalesced bumps.
2. Smoothing formula + version; `N` base-set definition (§3.1) — proposed:
   single base set for `df` and `N`.
3. Fingerprint canonical encodings (§3.2) and computation snapshot mechanism
   (§3.3: single-statement CTE vs REPEATABLE READ).
4. Servable bounds (§5.1): live-session window (proposed 24 h), servable
   count cap (proposed current + 4), dict retention (proposed current + 1
   predecessor).
5. Suspect-window page-1 contract (§6.2: 503 + `Retry-After`) and
   recomputation latency budget (proposed p95 ≤ 5 s disposable — to measure).
6. Restart code table (§6.1) incl. suspect-code choice and M6 validation
   code alignment.
7. T5 drift threshold (proposed 10% / 24 h) and grant-to-new-epoch latency
   bound.
8. `kid` bundle definition + rotation window (proposed 24 h) with Track F
   (DEP-C-21).
9. Epoch-table schema placement + RLS posture (§7.1) with DEP-C-20 re-proof
   scope.

Unresolved items are listed here with owner (Track C coordinator proposes,
Gate 1 review + Track F acknowledgement where noted disposes) per M20 —
none is silently adopted by this document.

## 11. Skips (ponytail)

- No per-user or per-client epochs: one snapshot per `(dict_version,
  weights_epoch)` serves all sessions (M16); per-client snapshots would
  multiply storage and break the differential oracle's meaning.
- No snapshot-isolated pagination (frozen candidate sets): M16 live-keyset
  semantics retained; epoch safety does not require candidate freezing.
- No distinct suspect restart code (§6.1): same client action as unsafe.
- No weights-row archival for audit epochs: hash-only audit (§7.1) satisfies
  M22's audit-record requirement at bounded storage.
- Risk the coordinator must carry: §0's interpretation and §5.1's numeric
  bounds are proposals requiring Gate-1 freeze; E5's `df`-identical clearing
  is the one place this design trades a rare spurious restart (during
  suspect) for avoiding permanent spurious restarts — Gate 1 should confirm
  or replace it explicitly.
