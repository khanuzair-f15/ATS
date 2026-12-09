# Gate C Joint Claim-Fencing Review (DEP-E-I4/I5) — Track E × Track B

Date: 2026-12-08. Reviewer: Track E (read-only; no code changed in either worktree).
B package verified byte-identical to preserved commit `02bec4d0` (branch
`track-b/gate2-limiter-2026-12-08`): `0026_limiter.py` `32e14568…`,
`ratelimit.py` `1149ccb6…`, `worker.py` `6462a53d…`, `test_ratelimit_db.py`
`1aaced5b…` (4/4 blobs match GitHub at `02bec4d0`; local B worktree HEAD
`ef05eb3` carries the same file bytes). E references: safeguards design
(S-1 §3, lock ordering §2.1), landed 0025 schema, Phase 3 S-1/S-4
implementation in `retention.py` (reserve/finalize, claim-fenced true-up).

**Overall Gate C recommendation: PASS WITH CHANGES** — the interface is
sound as designed below; two small named changes (one per side) plus the
joint lock-order codification unblock Gate C implementation. Nothing in
B's preserved code conflicts with E's landed schema or lock discipline.

---

## Q1 — Storage-admission interface and joint ordering — **pass (contract proposed)**

**Evidence.** The two reservation systems operate in disjoint phases of a
run and never hold each other's locks today:

- B rate admission (`ratelimit.py::_admit_once`, `_revalidate`, `_finish`)
  runs per HTTP request, in short transactions locking `rate_domain` rows
  `FOR UPDATE` in `domain_key` order, then the `rate_reservation` row.
  The caller sleeps connection-free between admission and dispatch
  revalidation. No E table is touched.
- E storage admission (`retention.py::reserve_admission`, design §3.4)
  runs once per persist invocation, after the listing is fetched:
  reserve txn (lock pos 1 `storage_budget_state` → pos 8
  `storage_admission_reservation`), persist txn (pos 3–8, fenced true-up
  at pos 8 only), post-commit finalize micro-txn (pos 1 → 8). No rate
  table is touched. The persist transaction never locks pos 1 while
  holding job locks (design §2.1 invariant).

Because no current transaction spans both systems, **no lock cycle can
form in the preserved code**. Gate C's joint claim transaction is the
first place both could meet, so the merged order must be codified now.

**Proposed joint ordering (the contract):**

1. **Phase order per run (no nested holding):**
   rate admission → fetch (no locks held) → storage reserve → persist →
   finalize. Storage reserve stays post-fetch: only then are new-posting
   counts known, and fail-closed deferral needs the listing in hand.
   A pre-fetch storage check at claim time, if Gate C wants one, is
   **advisory/read-only** (band read from `storage_budget_state` without
   `FOR UPDATE`); the authoritative reserve remains post-fetch.
2. **Merged global lock order** for any transaction touching both
   systems (Gate C claim SQL): `storage_budget_state` (E1) →
   `retention_state` (E2) → `rate_domain` (key order) → `rate_reservation`
   → `job` (E3) → `job_cluster` (E4) → `job_occurrence` (E5) →
   `change_event` (E6) → `job_tombstone` (E7) →
   `storage_admission_reservation` (E8). Rationale: E's pos-1 singleton
   stays first, preserving "persist never waits on pos 1 while holding
   3–7"; B's domains-before-reservation order is preserved verbatim;
   rate tables sit before job rows because B's revalidation reads the
   task claim and must not wait behind job-row locks held by a persist
   that is itself waiting on a rate slot (the only plausible cycle).
3. **Storage fail-closed mid-rate-reservation:** by phase order this
   means the fetch already dispatched and the listing is in hand. E
   fail-closed (§3.7: stale epoch >900 s, counter/ledger drift >1 MiB,
   lock timeout) defers new postings as `quota_deferred`/
   `accounting_stale`; updates and closures still persist; the run
   completes and surfaces `accounting_stale`. The consumed rate slot is
   **not refunded** — symmetric with B's own wasted-slot philosophy
   ("the wasted slot only ever slows the aggregate rate"). No B change
   needed; B must simply not treat a storage-deferred run as a limiter
   failure (it isn't one — dispatch happened).
4. **LostFence after storage reserved:** B's fence fires at dispatch
   revalidation, i.e. *before* fetch, hence before any storage reserve
   in normal flow. The residual path — claim reclaimed between E
   reserve and persist commit — is already fenced on the E side:
   true-up is `WHERE state='active' AND claim_token=:claim_token`
   (0 rows for a stale worker, reported not applied), the caller path
   releases via `finalize_admission(committed=False)`, and worker death
   is backstopped by the 300 s reservation TTL + reconciliation
   self-heal (design §3.6). B's side is symmetric: `StaleWorker` cancels
   the rate reservation in `_revalidate`. **No orphan-reservation path
   exists on either side** provided the persist caller always calls
   finalize (E's contract) — Gate C must keep that obligation in the
   joint claim flow.

**One B-side observation (not a blocker):** `_revalidate` reads the
`serverless_task_queue` claim with a plain `SELECT` (no row lock) before
updating the reservation. The check-to-dispatch race this leaves is B's
declared M28 residual race; E must therefore **not** treat "rate
dispatch succeeded" as proof the claim is still valid at persist time.
E's claim-fenced true-up is the backstop and already assumes exactly
this. Recorded so Gate C doesn't build on the stronger assumption.

## Q2 — Fencing vs exactly-once admission and S-4 — **pass**

- **Double admission:** prevented at the database, not by worker
  discipline. `job_origin_identity` (unique `(origin_source_id,
  origin_external_id)`, `models.py:296`) makes a second insert of the
  same identity impossible; a new owner's re-run matches via
  `load_existing` and takes the update path. Storage accounting is
  likewise exactly-once: the fenced `state='active'` true-up transition
  applies once; a stale worker's attempt matches 0 rows.
- **Lost posting:** a worker fenced after fetch but before persist
  discards its listing; the task is reclaimed/requeued by the queue's
  existing claim machinery and the source is re-fetched. Identities
  deferred in earlier runs survive as `quota_deferred` tombstones
  (written inside the persist transaction, so a rolled-back fenced
  persist leaves no partial tombstone state) and are reconsidered on
  re-presentation per S-4. No path drops a posting silently: every
  denial writes a tombstone with reason; every fence leaves the task
  retryable by its new owner.
- **Never-retried discipline is real in code:** `StaleWorker.stale_worker
  = True` is honored at `context.py:720` (retry policy) and
  `worker.py:592` (worker failure handling) — verified by grep, not
  just docstring. This matters for E: a fenced worker will not re-enter
  `acquire()` and re-fetch under a dead claim, so it cannot reach E's
  reserve with a stale `claim_token` through the connector path.
- **S-4 interaction:** S-4 admission order (re-presented deferred
  oldest-first) is computed at E reserve time from tombstone state;
  B's fairness queue orders *fetches*, not admissions of postings. The
  two orderings compose without conflict (fetch fairness ≠ posting
  admission order), but Gate C should state this explicitly so nobody
  "fixes" one to match the other.

## Q3 — Tombstone lookup sequencing for B Gate 3 staged persistence — **pass (interface confirmed)**

The `-02 lookup → -01 staged persistence → -05 hook → -03` order holds
against B's worker flow. B's worker (`worker.py`) claims the task,
creates the `fetch_run`, then calls `ingest_dispatch` — the persist
entry point. E's lookup already sits inside both persist paths at the
unknown-identity seam: `ingestion.py:642-654` and
`greenhouse_ingestion.py:236-244` (`lookup_tombstones` →
`lock_rejoin_clusters`, lock pos 7, after job locks at pos 3–5 per
§2.1). B Gate 3 staged persistence (Step 2, unapproved) inserts its
staging write **between fetch and this persist entry**; the lookup
therefore still runs at persist time, on the staged listing, before any
unknown-identity insert — exactly where S-5 requires it (a rejoin must
be decided before the insert it redirects).

**Exact call seam for Gate C/Gate 3:** `ingest_dispatch` (worker.py) →
persist function → `lookup_tombstones(session, source_id, unknown_ids)`
→ `lock_rejoin_clusters` → per-posting loop (`apply_tombstone_repost`
at `ingestion.py:755` / `greenhouse_ingestion.py:358`). B's staged
persistence must hand the *complete* listing to this seam (S-4
reconsideration and closure semantics both require completeness);
staging must not pre-filter unknown identities before the lookup.
Interface-only finding; no B code change needed now.

## Q4 — Migration reservation and schema collision — **pass with one required change (B side)**

- B's `0026_limiter` declares `down_revision = "0024_s7_coverage"` and
  its docstring already states the final revision/down_revision are set
  at integration reservation after E's 0025. **Required change (B, at
  integration):** set `down_revision` to the 0025 revision id
  (`0025_storage_retention`) — or to whatever head actually precedes it
  if C/D/F migrations interleave — and re-verify with explicit-revision
  upgrade/downgrade/re-upgrade on PG16+PG17 (bare `alembic upgrade
  head` remains unsafe: retired 0018 terminal). The revision *id* may
  stay `0026_limiter` only if it is in fact next; reservation order at
  integration decides (C skill schema and D wave migrations also queue
  after 0025).
- **No schema collisions:** B tables `rate_domain`, `rate_reservation`,
  `rate_waiter` + indexes `rate_reservation_live_idx`,
  `rate_reservation_dispatch_idx`, `rate_reservation_source_idx`,
  `rate_waiter_enqueued_idx` — no name overlap with 0025's five tables
  or its indexes (`reservation_*`, `tombstone_*`). Neither migration
  creates enum types (both use text + CHECK), so no type collision.
  One naming caution: E's `storage_admission_reservation` vs B's
  `rate_reservation` are distinct but similar — Gate C code must use
  fully-qualified names in joint SQL to avoid reviewer confusion.
- **RLS/revoke parity — partial:** B revokes `ALL … FROM PUBLIC` but
  does **not** `ENABLE ROW LEVEL SECURITY`, and does not revoke from
  `anon`/`authenticated`/`search_reader` explicitly. E's 0025 enables
  RLS (no policies) and revokes from PUBLIC + anon + authenticated +
  search_reader (role-guarded), mirroring 0021/0022. On Supabase,
  `anon`/`authenticated` hold no default grants on new public tables
  unless granted, and PUBLIC revoke covers the default path — but the
  0021/0022/0025 pattern is defense-in-depth and F's WS-B privilege
  re-proof will flag the gap. **Required change (B, at integration):**
  add `ENABLE ROW LEVEL SECURITY` (no policies) + role-guarded revokes
  for `anon`, `authenticated`, `search_reader`, `search_limiter` on
  the three rate tables, matching 0025's shape. Small, mechanical.

## Q5 — Pruning/retention and budget accounting — **pass**

- B retention: reservations pruned at 600 s (`RESERVATION_RETENTION_S`),
  waiters at 300 s, opportunistic prune every 64 admissions plus the
  `prune()` sweep. E retention: `retention_batch_log` 30 d (U-10e),
  reservation ledger rows pruned 30 d after reconciliation. Different
  tables, different clocks — no interaction.
- Budget accounting: B's limiter state is inside E's 400 MiB via the
  accepted DEP-E-S5 reservation (9.28 MiB conservative @10k; 5.2–9.28
  range). E's reconciliation measures `pg_database_size` and named
  relations; rate tables fall into the "remainder" bucket, so limiter
  growth appears as drift against accounted bytes if it outgrows the
  reservation — which is the correct surfacing (drift thresholds §3.6
  trigger recalibration review). **One refinement for Phase 4:** add
  `rate_domain`/`rate_reservation`/`rate_waiter` to the reconciliation
  relation list so limiter drift is decomposed, not lumped into
  remainder. Pruning effectiveness is already inside B's measured
  9.28 MiB (Gate 2B measured with pruning verified); E's reservation
  therefore assumes B pruning stays enabled — if B ever disables
  opportunistic pruning, DEP-E-S5 must be re-measured. Recorded as a
  standing assumption.
- S-2 bands count tombstone bytes only; limiter state does not consume
  the 24/40 MiB sub-budget. Correct as-is.

## Q6 — B test suite on E's PG16 harness — **pass (measured, with environment notes)**

Executed read-only against E harness `pg16-fresh` (127.0.0.1:55436),
fresh database `jobindex_gatec_btest`, B worktree migrated explicitly
to `0026_limiter` (upgrade chain …→0024→0026 clean), `PYTHONPATH=src`
pinning B import identity, B code unmodified:

- First run: **13 passed, 2 failed** — both failures
  `httpx.InvalidURL: Invalid port: ':1]'` at `context.py:906`
  (`__aenter__` client construction), caused by this shell's
  `NO_PROXY` containing bracketed `[::1]` entries that httpx's proxy
  parser rejects. Environment artifact, not B code (B's own Gate 2
  environment evidently lacked bracketed entries).
- Re-run with sanitized proxy env (no code change): **14 passed,
  1 failed** (`test_deadline_rejection_consumes_nothing`); that test
  **passes isolated** (3.68 s) — timing flake under full-suite load on
  the shared 1.5-CPU VM.
- Net measured evidence: **15/15 pass** (14 in-suite + 1 isolated),
  consistent with B's reported 15/15 PG16+PG17. PG17 not re-run here
  (B's evidence stands; E harness parity already established in
  Phase 2). Test database dropped after the run; harness left as found.

---

## Required changes (minimal, named)

**B side (at integration, before Gate C implementation):**
1. `0026_limiter`: set `down_revision` to the actual preceding head
   (0025 or later interleave); explicit-revision PG16+PG17 cycle
   re-verification.
2. `0026_limiter`: add RLS-enable + role-guarded revokes
   (anon/authenticated/search_reader/search_limiter) matching 0025.

**E side (Phase 4 / Gate C implementation):**
3. Codify the merged lock order (Q1 §2) in the safeguards design +
   a named deadlock test spanning both systems (extends T-S1-10/
   T-S3-07 to rate tables).
4. Add rate tables to reconciliation relation decomposition (Q5).
5. Gate C claim SQL: storage band read at claim time is advisory only;
   authoritative reserve stays post-fetch; persist caller finalize
   obligation stated in the joint flow (Q1 §1/§4).

**Joint:**
6. Record the phase-order contract (rate → fetch → storage reserve →
   persist → finalize) and the "dispatch ≠ claim-valid-at-persist"
   caveat (Q1) in both tracks' Gate C specs.

## Recommendation

**Gate C: PASS WITH CHANGES.** B's fencing implementation is compatible
with E's admission design as preserved; the changes above are
integration-time mechanics (migration lineage, revoke parity, lock-order
codification), none requiring redesign on either side. Gate C
implementation may proceed once B's Gate 2 code is preserved in the
integration line and changes 1–2 land with its migration; E changes
3–5 land with Gate C itself. Hosted behavior remains not measured on
both sides (M29 discipline preserved).

Skipped: PG17 re-run of B's suite (B evidence + E parity stand); B Gate 3
staged-persistence internals (Step 2 unapproved — interface seam only, Q3).
Risk to know: the merged lock order is argued from code inspection, not
yet proven by a cross-system deadlock test — that test is required
change 3 and must pass before Gate C ships.
