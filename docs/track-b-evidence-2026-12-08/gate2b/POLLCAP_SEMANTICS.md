# Poll-cap semantics verification (B60)

JI-PROMPT-2026-12-08-01, Uzair closeout item 7 (2026-12-10).
Disposable PG16.15 (:55495) + PG17.12 (:55501) only; hosted NOT
measured. Branch `ji-2026-12-08-01-pollcaps` from B57 `61911e0`.

## Audit verdict: DEFECT FOUND AND FIXED

Pre-B60, `PgRateLimiter.acquire(url, deadline)` had no
request-kind distinction. `_eligible` applied the poll floor
`next_slot_at + poll_interval_s` to **every** admission, and every
admission re-stamps `next_slot_at := T`. The poll cap therefore
acted as an inter-request spacing on the source domain:

| platform | poll cap | pre-B60 page-2/detail deferral |
|---|---|---|
| personio | 900 s | up to 900 s after page 1 |
| jazzhr (public) | 86,400 s | up to 86,400 s |
| hirebridge | 86,400 s | up to 86,400 s |
| teamtailor | 28,800 s | up to 28,800 s |

Enrichment detail fetches on these sources were likewise blocked
by the poll floor. A multi-page listing could not complete inside
any invocation deadline: page 1 admitted, page 2 rejected
(`RateLimitRejected` → `DeadlineExceeded`, nothing consumed), the
run deferred — and every retry repeated page 1 then deferred
again. Poll caps were unintentionally preventing required
pagination and detail requests.

## Fix (poll-initiation token semantics)

- `PgRateLimiter.mark_poll_initiation()` marks the next
  `acquire()` as a listing-poll initiation. The mark is consumed
  once per acquire; readmits of that acquire keep poll semantics.
- Poll-initiation admissions apply the poll floor anchored on the
  new `rate_domain.last_poll_at` (migration `0035_poll_anchor`,
  down `0034_e_s1_contract` in this lineage; backfill inherits
  `next_slot_at` on poll-capped domains so no live floor loosens)
  and stamp `last_poll_at := T` on poll-capped domains only.
- All other admissions — pagination, detail, enrichment,
  staged continuations — ignore the poll floor, never stamp the
  anchor, and remain governed by rate/burst/spacing/daily-quota/
  cooldown/concurrency domains.
- Worker wiring: `process_task_real` marks poll initiation only
  for a fresh run (no cursor and no seen-id checkpoint in the
  task payload). Budget-stop continuations resume the same poll;
  enrichment (`_real_connector` default) never marks. Per-source
  claim exclusion (M5) keeps the instance-local token safe
  against double-stamping.
- Admission atomicity, fairness queue, deadline rejection
  (consumes nothing), lock order and WAL shape are unchanged;
  the poll floor moved anchor, it did not weaken.

## Verification

New `tests/db/test_ratelimit_pollcap_db.py` (5 tests) + unit test
`test_poll_floor_binds_poll_initiation_only`:

Per poll-capped platform (personio, hirebridge, jazzhr-public,
teamtailor): marked page 1 admits and stamps `last_poll_at`;
page 2 and a detail request dispatch ≤10 s after page 1 (0.5 rps
token spacing), anchor unmoved; an unmarked continuation instance
admits inside the interval; a second marked poll inside the
interval raises `DeadlineExceeded` and consumes nothing; after
ageing `last_poll_at` past the interval a new poll admits and
re-stamps. Unmarked (enrichment-style) requests never stamp the
anchor and the first real poll still initiates immediately.

Results (disposable, chain to `0035_poll_anchor`):

- PG16: pollcap 5/5 + provisioning 12/12; gate5 6/6; walopt +
  connectors ratelimit (35 with gate5); enrichment 11/11.
- PG17 spot: pollcap + gate5 11/11.
- Migration 0035 down/up PASS PG16.
- Ruff clean on touched files; mypy clean on ratelimit/worker.

Pre-existing failures (not B60-caused, reproduced on unmodified
B57 code against a fresh DB at chain 0034):
`test_perf_deadline.py::test_worker_ingestion_crash_finalizes_failure_and_retries`
and `::test_worker_fence_loss_rolls_back_only_that_task` fail in
test teardown — `_cleanup_source` deletes `job_cluster` while a
cross-source merged job still references it
(`merged_requires_cluster` check). Recorded for the integration
gate; B60 does not touch job/cluster cleanup.
`test_storage_aware_db.py::test_competing_workers_single_reservation`
failed once under sibling load, passes solo (environmental).

## Per-platform verdict

| platform | verdict |
|---|---|
| personio (900 s) | FIXED — poll governs run starts; pages/details rate-governed |
| hirebridge (86,400 s) | FIXED — same |
| jazzhr public (86,400 s) | FIXED — same; API route unaffected (no source poll floor, R2) |
| teamtailor (28,800 s) | FIXED — same (≤3 poll initiations/day preserved) |

Poll initiation frequency is unchanged: at most one poll start
per interval per source, enforced atomically at admission under
the domain advisory locks. What changed is only that requests
belonging to an already-started poll (or to enrichment) are no
longer mistaken for new polls.

Residuals: hosted re-measurement outstanding; a connector whose
first request of a fresh run is not the listing page 1 would
consume the poll mark on that request (documented semantics:
first request of a fresh listing run is the poll initiation);
legacy process-local limiter has no poll caps (distributed
limiter is the extraction path; unchanged).
