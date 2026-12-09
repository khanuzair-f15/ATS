# Addendum — staging physical storage (B30, 2026-12-09)

JI-PROMPT-2026-12-08-01 outstanding verification 4 (Uzair directive
2026-12-09 §39.28): distinguish deleted logical payloads from
allocated physical relation size; verify reusable space, abandoned-
generation cleanup, concurrent staging peaks, and storage-budget
admission with Track E. Disposable PG16.16 @55470, chain to 0030,
10,000-posting synthetic boards (`initial` scenario postings).
Hosted NOT measured. Raw data: `staging_storage_results.json`;
harness: `staging_storage_bench.py`. A runtime restart interrupted
the first run mid-scenario-(c); the harness now checkpoints results
per scenario and was re-run from a truncated database (partial
state discarded, not measured).

## (a) Physical peak vs logical payload — PASS with physical/logical split

At full staging of 10,000 postings (before drain):

| Measure | Value |
|---|---|
| `ingest_staged_posting` total (heap+idx+toast) | 6.836 MiB |
| heap / indexes | 5.586 / 1.219 MiB |
| `ingest_generation` total | 64 KiB (1 row; table+index floor) |
| **Combined physical peak** | **6.898 MiB** |
| Logical payload+hash (`pg_column_size` sum) | 4.871 MiB (511 B/row) |
| Physical / logical | 1.40× |

B20's 6.84 MiB figure was a logical estimate (~700 B/posting incl.
assumed index share); the measured physical peak is 6.90 MiB —
numerically close, but the composition differs: true logical
payload is 4.87 MiB and tuple/index overhead adds 40%. Mid-drain
the relation grows slightly (6.969 MiB; segment state flips create
dead tuple versions). Jobs displaced at physical peak: **2,951**
(job table measured 2,451 B/job incl. indexes at 10,000 jobs;
B20's 1,477 used a larger assumed per-job cost — Track E G5
should use the measured 2,451 B/job basis or its own).

## (b) Post-finalization retention and reuse — PASS (heap), index high-water noted

Finalization deletes all staged rows, but physical space is
retained until vacuum:

| Point | staged_total | heap | indexes | dead tuples |
|---|---|---|---|---|
| After finalize (pre-vacuum) | 10.125 MiB | 8.812 | 1.273 | 10,148 |
| After VACUUM | 1.297 MiB | 0.000 | 1.273 | 0 |
| Run 2 full staging (reuse test) | 7.688 MiB | 5.586 | 2.070 | 0 |
| After VACUUM FULL | 0.023 MiB | 0.000 | 0.016 | 0 |

- Heap space is fully reusable: run 2's heap peak (5.586 MiB)
  equals run 1's exactly — freed space is reused, not grown.
  VACUUM truncates the emptied heap to 0.
- Indexes do NOT shrink under plain VACUUM: index size grew
  1.219 → 2.070 MiB across one delete/reinsert cycle (dead index
  entries are marked reusable but pages are not returned).
  Steady-state physical footprint is therefore heap peak
  (~5.6 MiB @10k) + an index high-water mark that grows with
  churn history (5.51 MiB after 4 abandonment cycles in the
  post-fix run). REINDEX / VACUUM FULL resets indexes to
  ~1.2 MiB; a periodic maintenance action (or autovacuum-tuned
  REINDEX CONCURRENTLY policy) belongs to Track E's storage
  operations at integration — recorded here, not implemented.
- During a drain the heap grows beyond the staging peak
  (8.812 MiB at finalize) because segment state updates write
  new tuple versions; the transient physical peak of a full
  run is therefore ~10.1 MiB pre-vacuum, not 6.9 MiB. Budget
  accounting for Track E G5 should use ~10.1 MiB transient /
  ~6.9 MiB at staging peak / ~1.3–2.1 MiB retained index floor
  per 10,000-posting board in flight.

## (c) Abandoned generations — FINDING, fixed in B30

Pre-fix: **no cleanup path existed** for superseded generations.
A generation abandoned after 2 segments kept all 10,000 staged
rows after supersession AND after the superseding generation
finalized (physical relation 17.117 MiB retained, 10,000 orphan
rows). Each abandonment cycle added a full board's staging
payload — unbounded accumulation across repeated worker deaths
or supersessions.

Fix (fits the existing staged.py contract, no new architecture):
`create_generation` now deletes the staged postings of the
generations it supersedes, in the same transaction. A superseded
generation is fenced forever (`_lock_generation` rejects it), so
its payloads can never be resumed or finalized; generation rows
remain as the durable fencing/audit record. Regression test
`test_superseded_generation_staged_rows_cleaned` added.

Post-fix verification (3 abandonment cycles + final drain):
staged row count bounded at 10,000 across cycles (pre-fix:
10,000 → 20,000 → 30,000); after finalization 0 rows. Physical
relation still grows across rapid cycles before vacuum
(6.96 → 21.09 → 27.21 MiB dead space) because inserts outrun
autovacuum cadence in the bench loop; after VACUUM heap → 0 and
a restage reuses exactly the single-run heap peak (5.59 MiB).
Production poll cadence gives autovacuum time between cycles;
the retained-space bound is ~2× single-run peak between vacuums,
not unbounded.

Residual: a generation whose source never runs again stays
`staging`/`persisting` with its payloads until the source's next
run supersedes it (bounded by one board per dormant source) or
Track E retention reclaims it. Generation-row retention itself
(64 KiB floor, grows slowly with generation count) is Track E
territory.

## (d) Concurrent staging peaks — peak PASS; liveness bound found

3 sources × 10,000 staged simultaneously: **combined physical
peak 20.77 MiB, 8,887 jobs displaced** (2,451 B/job basis) —
linear in concurrent boards as expected (3 × 6.9 MiB).

Finding (operating-envelope, not storage): only the first
generation finalized. The same-company pool grows as generations
persist (10,000 → 16,336 → ~19,300+); segment size shrinks
(229 → 42 → …) and at pool ≳19,318 the reserve's
index-construction term alone (1.25 × (1 + 0.00047·N)) exceeds
the 12 s ceiling, so `choose_segment_size` returns None and
every later segment defers permanently. Fail-closed behaviour
is contract-correct, but a same-company pool above ~19.3k can
never make staged progress under the approved reserve. B25
verified N=15,000. Relief options (index-cost sharing across
segments of one generation, pool partitioning, or a revised
index coefficient) are material operating-point changes for
Uzair — reported, not adopted. Staged rows of deferred
generations remain bounded (one board per source) but are
retained indefinitely while deferred.

## (e) Storage-admission deferral — bounded PASS

With storage admission closed, 5 consecutive segment calls each
returned `persisted` with detail "storage admission deferred new
postings" and staged rows stayed exactly 10,000 (no growth, no
loss; updates would persist, new postings stay staged). A
supersede cycle pre-fix doubled staged rows to 20,000 (orphan
accumulation, same root cause as (c)); with the B30 cleanup the
old generation's rows are deleted at supersession, bounding
deferred staging at one board per source across repeated
generations. When admission reopened, the new generation
drained and finalized normally. Minor note: fully-deferred
segment calls still increment `segments_done` (checkpoint
counter churn, no storage effect).

## Jobs-displaced summary for Track E G5 (400 MiB budget)

| Scenario | Physical peak | Jobs displaced @2,451 B/job |
|---|---|---|
| 1 board staging peak | 6.90 MiB | 2,951 |
| 1 board full-run transient (pre-vacuum) | 10.19 MiB | 4,359 |
| 3 concurrent boards | 20.77 MiB | 8,887 |
| Retained after finalize+vacuum | 1.30 MiB (index floor) | 555 |

All transient; 0 logical rows retained after finalization.
Staging is not double-counted against the 9.28 MiB limiter
reservation (separate relations).

## Verification

- `tests/db/test_staged_db.py`: 8/8 PG16 (incl. new B30 test).
- Combined staged+ingestion-generic+greenhouse-ingestion+
  dedup-OPA+enrichment: 64/64 PG16.
- Ruff clean on touched files.
- Clusters stopped, disposable DBs dropped (0 remain).
- Hosted NOT measured; PG17 spot not run for storage sizes
  (relation-size mechanics are engine-identical; PG16 only,
  recorded honestly).
