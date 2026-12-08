# Migration dependency analysis — Track C skill schema (C5 workstream B)

**Status:** analysis only. No migration is authored or applied by this
document. Disposable/local reasoning only; never live Supabase.
**Worktree:** `track-c/c5-schema-prep` @ `2b99601` (measured: branch and
HEAD read 2026-12-08). **Inputs:** Gate 1 freeze §2/§3/§6,
`gate3-prep/M24_TEST_PLAN.md`, `gate3-prep/GATE3_ENTRY_CHECKLIST.md`,
`migrations/versions/` (head read below).
**Runtime invariants unchanged:** NullPool, pre-ping ON, read retries 0.
**Evidence labels:** `measured` = read from this worktree; `estimated` =
derived/planning; `not measured` = requires Gate 3 disposable-PG runs.

## 0. Baseline (measured)

- Migration files present: `0001_baseline` … `0024_s7_coverage`
  (measured: directory listing). Head revision string
  `0024_s7_coverage`, `down_revision="0023_greenhouse_coverage"`
  (measured: file header).
- `0018_task_e_eligibility_flag` remains in the raw graph with
  `down_revision="0017_search_performance_indexes"`; it is retired
  terminally by `0020_retire_0018` (`down_revision=
  "0019_combined_filter_index"`), whose upgrade asserts the applied set
  is exactly `{0019_combined_filter_index}` (measured: 0020 guard code).
  Consequence: the lineage is explicit-revision only. Bare
  `alembic upgrade head` is forbidden for every verification and
  landing step in this plan, because head resolution would traverse a
  graph whose retired branch must never be re-applied and would hide
  which revision set was actually applied.
- No C skill-schema migration exists yet (measured: no skill/dictionary
  revision in `migrations/versions/`). Hosted revision state is
  `not measured` here and out of scope.

## 1. Landing order and renumbering

Frozen order (freeze §6, checklist §2; restated, not renegotiated):

1. **`0025` — Track E storage.** `down_revision="0024_s7_coverage"`.
   E owns the number 0025; C must not pre-claim it.
2. **Track B limiter migration** — number assigned by the central
   registry at B's reservation, `down_revision` = the then-current
   head (0025 if nothing else lands between). B adds limiter/reservation
   tables (Gate 1B Option 1A, DEP-C-30 released 2026-12-08 14:50 IST).
3. **Track C skill schema (R-a then R-b, §2)** — renumbered onto the
   actual head at central reservation time (Gate 3 entry). No number
   is pre-claimed in this document; any number written before
   reservation is a placeholder and must be treated as void.
4. **Track D waves** — each wave reserves exactly one coverage data
   migration, numbered at its own reservation, chained after whatever
   head exists then. D migrations are data/coverage revisions; they
   must not be interleaved inside the C R-a→R-b pair (§2 dependency).
5. **Track F migrations** — per the central registry, same rule:
   number at reservation, `down_revision` = actual head.

Renumbering protocol (applies to C, and stated for D/F so the chain
stays auditable):

- At reservation, the coordinator records: revision id, `down_revision`
  (= verified current head revision string, copied verbatim), owner
  track, and scope line. The author writes the migration against that
  `down_revision` only.
- If a sibling lands between reservation and authoring, the migration
  is re-based by editing `down_revision` to the new head **before**
  any verification run; the old base is recorded in the checkpoint as
  superseded. Re-basing after a green verification invalidates that
  verification (re-run S1/S6, M24 §1).
- Verification is explicit-revision only: `alembic upgrade <revision>`,
  `alembic downgrade <down_revision>`, re-upgrade `<revision>`, with
  an applied-set assertion after each step (`SELECT version_num FROM
  alembic_version` equals exactly the expected singleton/set). The
  retired `0018` terminal stays in the raw graph untouched; no step
  may stamp, merge, or delete it.
- Two migrations with the same `down_revision` (a fork) are a stop
  condition: the later reservation re-numbers onto the first's
  revision. Fork resolution is a coordinator action, never an
  author-local merge revision invented inside a track.

## 2. C migration split: R-a vs R-b

### 2.1 R-a — dictionary side (standalone-safe)

Contents (freeze §1/§6): `skill_dictionary_version` registry
(one-active partial unique), `skill_dictionary` (int32 PK, immutable
IDs, retired flag + consistency CHECKs, `merged_into_skill_id`
self-FK), `skill_label_history`, `skill_weights_epoch` (status
building/current/superseded/unsafe, input fingerprint, one-current
partial unique), `skill_weights` (PK `(dict_version, weights_epoch,
skill_id)`, integer weights, zero-df rows mandatory),
`skill_upstream_mapping` (M4 provenance + `segregation_flag`, no ISCO
column), `skill_alias` (normalized form + `normalization_version`,
match modes incl. `context_required`/`exact_case_sensitive`), label
prefix index (`text_pattern_ops`), trigram GIN for the picker,
visibility/mapping/alias partial indexes, immutability triggers
(DELETE forbidden; UPDATE locks identity columns, retirement
set-once), RLS deny-by-default with runtime role SELECT-only, and the
`intarray` extension install (see §3.3 for why the extension lands in
R-a even though its first GIN consumer is R-b).

Why R-a is standalone-safe: it creates only new tables. It takes no
lock on `job`, `job_occurrence`, `source`, or any ingestion-hot
table; no existing query changes plan or result because of it; the
application at the pre-C revision ignores the new tables entirely.
It can land, be verified (S2/S5), and sit idle indefinitely.

### 2.2 R-b — evidence side (touches hot tables)

Contents (freeze §3/§6): per-occurrence evidence columns on
`job_occurrence` (`skill_ids int[]`, extraction state, `dict_version`,
`description_hash`, attempts/`next_retry_at`, `purge_required`,
`permission_basis`), derived columns on `job` (canonical skill union
`int[]`, provenance state `current/stale/failed`, provenance epoch,
input fingerprint), two-key approval metadata (metadata-approved AND
skill-approved flags; default-none per M24 S4), and the partial GIN
index over the derived array (predicate: provenance-current,
two-key-eligible rows only — exact predicate frozen at 3a and pinned
by S2 definition parity).

### 2.3 Dependency and why the split

- R-b depends on R-a: evidence `dict_version` and derived-union
  semantics reference the dictionary registry; the partial GIN needs
  `intarray` (installed in R-a); weights epochs referenced by
  provenance live in R-a tables. R-b's `down_revision` is R-a's
  revision. The pair is reserved together, landed in order, never
  interleaved with a D/F revision between them (an interleaved
  revision would force R-b's re-base and re-verification for no gain).
- Split rationale: R-a's risk is data-modelling correctness; R-b's
  risk is lock windows on hot tables (§3) plus fail-closed backfill
  semantics (§4). Splitting lets R-a be verified and the dictionary
  loaded (§4.3) while R-b's ACCESS EXCLUSIVE windows are scheduled
  separately, and lets a defect in R-b roll back without discarding
  verified dictionary tables.
- Models + migration land together per part (M11/M14); S2 parity is
  checked per part, not only at the end.

### 2.4 Downgrade safety per part

- **R-a downgrade (pre-activation):** drops the dictionary-side
  tables, triggers, policies, and indexes; restores the exact
  pre-R-a schema (S6 oracle: schema diff vs pre-upgrade = empty).
  Data-loss boundary: dictionary content loaded under §4.3 is lost,
  but pre-activation that content is reproducible from
  `dictionary_v1.json` via the manifest-verifying loader, so the loss
  is recoverable by re-load. `intarray`: downgrade drops the
  extension only if R-a installed it **and** no other object depends
  on it; if a pre-existing dependent exists, downgrade must leave the
  extension installed and record the exception (dropping a shared
  extension to satisfy a diff oracle would break S3's
  "pre-existing use unaffected" criterion).
- **R-b downgrade (pre-activation):** drops the added columns and
  the partial GIN; restores pre-R-b schema (S6). Pre-activation,
  evidence columns hold only backfill defaults (§4.1), so no
  information is lost.
- **Post-activation boundary (binding):** once extraction has written
  real evidence (Gate 3c onward), R-b downgrade destroys occurrence
  evidence and derived provenance. That is evidence loss, not a
  rollback. **Downgrade of R-b after activation is forbidden without
  a separate purge decision** (recorded decision naming what evidence
  is destroyed, M23 retention consequences, and re-extraction cost).
  The same applies to R-a once any weights epoch has served traffic:
  dropping `skill_weights` destroys the servability record for
  historical cursors. Pre-activation downgrade/re-upgrade cycles
  (S1) are the only sanctioned downgrade use.

## 3. Lock ordering vs E 0025 and the B limiter

### 3.1 Table-level lock compatibility (estimated from frozen scopes)

| Migration | Tables created | Existing tables altered | ACCESS EXCLUSIVE on hot tables |
|---|---|---|---|
| E 0025 | storage/tombstone tables (E scope) | `job`/tombstone-adjacent tables (retention) | yes, on its altered tables |
| B limiter | limiter/reservation tables | none expected (new tables only) | no (new-table DDL only) |
| C R-a | dictionary-side tables (§2.1) | none | no |
| C R-b | — | `job`, `job_occurrence`, approval-metadata host table | yes: `ADD COLUMN` + index build (§3.3) |

Because E and C R-b both alter `job`-family tables, they must never
run concurrently; the §1 landing order already serializes them, and
the reservation protocol (§1) forbids parallel authoring against the
same head. B's new-table DDL is lock-compatible with everything but
still lands in sequence so the revision chain stays linear.

`ADD COLUMN` with a constant default / nullable column is
metadata-only on PG11+ (no table rewrite) — `estimated` from
PostgreSQL semantics, to be confirmed on disposable PG16/PG17 at 3a
(S1 evidence must record whether any rewrite occurred, e.g. via
`pg_stat` relfilenode change or timing on a populated fixture).
Columns with volatile defaults or `NOT NULL` without default would
rewrite; R-b must avoid both (add nullable → backfill §4 → add
constraints `NOT VALID` → `VALIDATE CONSTRAINT`, per
schema-constraints practice: constraints are added idempotently via
`pg_constraint` existence checks, never `ADD CONSTRAINT IF NOT
EXISTS`).

### 3.2 Runtime lock order (freeze §3, extended with E/B rows)

Frozen C order: source/approval row → cluster rows by id → job rows
`ORDER BY id FOR UPDATE` → occurrence rows `ORDER BY id`; epoch row
last; short transactions; `FOR UPDATE SKIP LOCKED` claiming;
`pg_advisory_xact_lock` only. Extensions required by E/B coexistence:

| Order slot | Resource | Owner | Rule |
|---|---|---|---|
| 0 | match admission advisory locks (namespace `20261208`, slots 0/1) | C (Gate 2 T3) | acquired before any row lock; try-lock only, never waited on |
| 1 | B reservation rows (source/host/platform domains) | B | after admission; B-domain order internal to B's contract; C never holds a B row lock while waiting on slot 0 (impossible: slot 0 is try-only) |
| 2 | source/approval row | shared | freeze §3 first row lock |
| 3 | cluster rows by id | C provenance | ascending id |
| 4 | job rows `ORDER BY id FOR UPDATE` | shared C/E | E retention eviction takes job rows in the same ascending order; eviction and provenance recompute on the same job serialize on this lock — whoever loses re-reads state after lock acquisition (no stale-snapshot writes) |
| 5 | occurrence rows `ORDER BY id` | C | ascending id |
| 6 | tombstone rows (E) | E | after job rows: eviction writes tombstone only while holding the job lock, so C recompute never sees a tombstoned-but-unlocked job |
| 7 | epoch row (`skill_weights_epoch`) | C | last, per freeze §3; suspect-marking happens inside the revocation transaction that already holds slots 2–5 |

Deadlock discipline (lock-deadlock-prevention): every multi-row
write acquires locks in the table's slot order and ascending id
within a slot, ideally via a single `SELECT … ORDER BY id FOR
UPDATE` pre-lock or a single atomic statement. E retention jobs and
B reservation writes are bound by the same slots; a path that cannot
respect the order must be split into two transactions (release, then
re-acquire in order) rather than locking out of order. This table is
the registration artefact for the checklist §2 "lock inventory"
item; B's reservation lock order is registered against slots 0–1
(match admission before B-domain row locks).

### 3.3 Index builds, CONCURRENTLY, and timeouts

- `CREATE INDEX CONCURRENTLY` cannot run inside a transaction block.
  Alembic wraps migrations in a transaction by default, so R-b's
  partial GIN build forces a structural choice, to be made at 3a and
  recorded in the migration header:
  (a) split R-b into R-b1 (columns + constraints, transactional) and
  R-b2 (index build, `transactional_ddl = False` / autocommit block),
  or (b) build the index non-concurrently inside the transaction.
  Option (b) holds ACCESS EXCLUSIVE on `job` for the full build —
  acceptable only on an empty/small pre-activation table
  (`estimated`: pre-activation `job` carries no skill data, but the
  table itself is production-sized at hosted scale — hosted build
  time `not measured`). Default plan: (a). R-a's indexes are on new
  empty tables and build transactionally with no hot-table window.
  The same analysis applies to any E 0025 index on existing tables;
  C's reservation does not decide E's choice, but R-b must not assume
  E left any index-build window unused.
- `intarray` ordering: `CREATE EXTENSION IF NOT EXISTS intarray`
  in R-a, before any GIN creation in R-b (S3). OPERATOR-qualification
  caution (freeze §6): `intarray` installs operators for `int[]`;
  pre-existing `smallint[]` use must be unaffected — S3 asserts the
  existing search test suite is unchanged after install, and any
  ambiguous-operator error in existing queries is an R-a stop
  condition, not something to patch around in application code.
- Timeouts for migration sessions (lock-short-transactions):
  `SET lock_timeout = '5s'` (fail fast rather than queue behind a
  long reader and block the queue behind the migration),
  `SET statement_timeout` generous but finite for DDL steps
  (`'120s'` per statement; the CONCURRENTLY build in R-b2 gets its
  own session with `statement_timeout = '0'` only for the build
  statement, recorded in the run log). A `lock_timeout` abort is a
  retry-after-drain event, never a reason to raise the timeout
  silently. Backfill batches (§4) run with `statement_timeout` per
  batch and commit between batches (short transactions; no lock held
  across batches).
- Runtime match queries keep the frozen 2 s `SET LOCAL
  statement_timeout` (freeze §5); migration timeouts never change
  runtime settings.

## 4. Backfill plan

### 4.1 Existing-row defaults (fail-closed)

- Occurrence evidence columns backfill to: extraction state
  `pending` (M19 initial state; the freeze §2 eligibility vocabulary
  calls the pre-attempt condition `not_attempted` — see §6 conflict
  note C-1), `dict_version = 0` (no dictionary applied),
  `description_hash = ''` until first extraction computes it,
  attempts `0`, `next_retry_at = NULL`, `purge_required = false`,
  `permission_basis` = the M23 class default for the occurrence's
  source (`restricted_no_retain` where unacknowledged — 0 classes
  permitted today, checklist §4).
- Job derived columns backfill to: skill union `NULL`/empty,
  provenance state `stale`, provenance epoch `0`, fingerprint `NULL`.
  **Fail-closed consequence (binding):** match predicates require
  provenance `current` (freeze §3), so no pre-existing job matches
  until its first materialization under a current epoch. There is no
  backfill shortcut that marks rows current without extraction
  evidence; `stale` until proven current is the only legal initial
  state.
- Two-key metadata backfills to default-none (both flags false, S4):
  existing approval records do not imply skill approval. A job
  becomes match-eligible only via an explicit skill-approval grant
  after R-b.

### 4.2 Backfill mechanics

Batched by ascending `job_occurrence.id` / `job.id` ranges, one
transaction per batch, `lock_timeout`/`statement_timeout` per §3.3,
idempotent (`WHERE <column> IS NULL` guards) so a crashed backfill
resumes without double-writing. Batch size is a 3a measurement on
disposable PG16/PG17 (`not measured` here); the plan forbids a
single whole-table UPDATE. Backfill runs after R-b1 columns exist
and before R-b2's partial GIN is relied on (the index predicate
excludes non-current rows, so build order vs backfill does not
affect correctness, only build cost — build after backfill to avoid
indexing rows that will immediately change state; either order must
be justified in the 3a evidence).

### 4.3 Dictionary load: loaded-but-inactive

- Source: `dictionary_v1.json` produced by
  `scripts/skills/build_dictionary.py` from pinned upstream
  (ESCO v1.2.1, O*NET 31.0), SHA-256 pinned in the build manifest
  (`3b9f3598…` at Gate 2 close, measured from the preservation
  checkpoint). The loader verifies the manifest hash before writing
  any row; a hash mismatch aborts the load with zero rows written.
- Load target state: `skill_dictionary_version` row present with
  status **loaded-but-inactive** (not the one-active row);
  `skill_dictionary`, `skill_alias`, `skill_upstream_mapping`,
  `skill_label_history` populated; `skill_weights_epoch` contains
  only the epoch-0 sentinel (zero-approval state, freeze §3) or a
  `building` epoch that has never been current. No weights epoch is
  `current` with real weights until activation.
- **Activation is a separate gate, not part of the migration.**
  Schema landing + load do not activate the dictionary. Activation
  (flipping the one-active version, building the first real weights
  epoch, enabling extraction writes at 3c) is blocked on: alias
  double-review completion (Gate 2 T1 curation quality gate),
  DEP-C-32/33 disposition for budget/freshness inputs, and the M24
  3a/3b sequence (§5). Until activation, extraction writes nothing
  persistent and matching serves epoch-0 empty results (200 empty,
  freeze §3). The loaded-but-inactive state must be assertable by
  query (one-active partial unique has no row for the loaded
  version) so "loaded" can never be mistaken for "live".
- Re-load/idempotency: loader is keyed on `(dict_version, manifest
  sha256)`; re-running with the same manifest is a no-op verified by
  row counts + content hash; a different manifest under the same
  version number is an error (new version required — IDs are
  immutable, S5).

### 4.4 S1 guard re-measurement duty

Landing R-a/R-b schema tests changes the pytest collection count.
Per freeze §6 / checklist §2: after the Gate 3 schema tests land,
the S1 collection guard is re-measured and the count updated via the
**operator route at Gate 6c** (prepared operator patch; C does not
edit workflow files). Until the operator patch lands, the guard
delta is recorded in the Gate 3 checkpoint as a known, owned
difference — never silently absorbed by editing the guard in-track.

## 5. Reservation request (ready to file at Gate 3 entry)

> **Migration reservation request — Track C skill schema**
>
> - **Requester:** Track C (JI-PROMPT-2026-12-08-05), filed at Gate 3
>   entry.
> - **Revisions requested:** two consecutive revisions,
>   `R-a = <NNNN>_skill_dictionary` and
>   `R-b = <NNNN+1>_skill_evidence` (numbers assigned by the central
>   registry at filing; `<NNNN>` is a placeholder, not a claim).
>   R-b may split into R-b1/R-b2 at authoring if the CONCURRENTLY
>   structure (§3.3) requires it; the split consumes one additional
>   consecutive number and is declared in the filing amendment.
> - **Base:** `down_revision` of R-a = actual head at filing
>   (expected: B limiter revision, itself on E `0025`; verified
>   verbatim at filing, §1 protocol). R-b `down_revision` = R-a.
> - **Scope R-a:** dictionary/mapping/alias/weights tables, int32
>   immutable IDs, immutability triggers, RLS deny-by-default,
>   `intarray` extension install. No existing table altered.
> - **Scope R-b:** occurrence evidence columns, job derived/
>   provenance columns, two-key approval metadata (default-none),
>   partial GIN over provenance-current derived arrays. Backfill to
>   fail-closed defaults (§4.1); dictionary loaded-but-inactive
>   (§4.3); activation separately gated.
> - **Prerequisites checklist (all must be green before authoring):**
>   - [ ] E `0025` landed and verified (explicit revision, applied
>         set asserted).
>   - [ ] B limiter migration landed and verified; B admission
>         interface published (DEP-C-30 released 2026-12-08 14:50
>         IST; Gate 2 interface is the remaining B deliverable).
>   - [ ] DEP-C-32 (B derived persistence reserve) delivered, or
>         explicitly waived for schema authoring with budget
>         finalization deferred (waiver recorded; 3c still blocked).
>   - [ ] DEP-C-33 (B Gate 4 measured f) delivered and C stability
>         re-run `λ < S_skill(1−f)` recorded, or same waiver form.
>   - [ ] M24 sequence agreed: 3a (S1–S6 + C6) → 3b (P/E/C/X/R)
>         green on PG16+PG17 before 3c ingestion integration; no
>         ingestion integration on a 3a-only pass.
>   - [ ] Lock inventory (§3.2) registered with B reservation order;
>         admission namespace `20261208` confirmed uncontested.
>   - [ ] D-2 ceilings unchanged (Option A accepted 2026-12-08);
>         M18 measurement duty scheduled at Gate 5.
> - **Verification:** explicit-revision upgrade/downgrade/re-upgrade
>   on disposable PG16 and PG17 (S1), definition parity (S2),
>   downgrade-restores-state (S6); never bare `upgrade head`;
>   retired `0018` terminal untouched.
> - **Rollback statement:** pre-activation, R-b then R-a downgrade
>   restores the exact pre-C schema with no information loss
>   (dictionary content reproducible from the manifest-pinned
>   artefact). Post-activation downgrade is forbidden without a
>   separate recorded purge decision (§2.4). Hosted application of
>   either revision requires its own separate approval and is not
>   requested here.
> - **S1 guard:** collection re-measured after schema tests land;
>   operator patch at Gate 6c (§4.4).

## 6. Conflicts and open items found while writing this analysis

- **C-1 (naming divergence, needs Gate 3 resolution):** freeze §2's
  M19↔eligibility mapping names skill states `not_attempted`,
  `deferred_budget`, `deferred_rate`, `extracted`, `stale_dict`,
  `stale_description`, while the implemented Gate 2 state machine
  (`src/jobindex/skills/extraction/state.py`, measured) uses
  `pending`, `budget_deferred`, `success`, `outdated`, etc. The
  freeze mapping is an eligibility vocabulary; `state.py` is the
  extraction-state vocabulary. R-b's state column must store exactly
  one vocabulary (recommendation: `state.py` values, with the
  eligibility mapping implemented as a derived view/function), and
  the mapping table must be re-stated in those terms at 3a. Storing
  both vocabularies in one column would make X1/X2 untestable.
- **C-2:** freeze §2 lists `success` incl. `none_recognized` as one
  terminal state; `state.py` models `success_none_recognized` as a
  distinct state with `is_success`. Schema must preserve the
  distinction (the skip rule and re-eligibility treat them alike,
  but V1 reporting separates them). Not a blocker; recorded so 3a
  does not collapse them.
- **C-3:** B limiter migration's table set is B-owned and not yet
  authored (`not measured`); §3.1's "no existing tables altered"
  for B is `estimated` from the Gate 1B selection. If B's migration
  alters `job`-family tables, §3.1/§3.2 must be re-issued before C
  reservation.
- **C-4:** E 0025's exact DDL (which tables, which indexes,
  CONCURRENTLY or not) is E-owned and `not measured` here; §3.3's
  R-b structure does not depend on it, but the hosted lock-window
  schedule at activation time will.

*Skipped/not checked: hosted schema state, E 0025/B limiter DDL
content, and all runtime behaviour — each is owned elsewhere or
requires Gate 3 disposable-PG evidence. Risk: §3.1 compatibility
table is estimated until E/B migrations exist to read.*
