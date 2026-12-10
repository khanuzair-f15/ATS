# INDEX_JUSTIFICATION.md — S4 batch (2026-12-03)

Measured on jobindex_benchmark_disposable (500K jobs). Sizes in MiB. Scans are
cumulative pg_stat counts (no reset this batch) — zero scans alone is not
deletion evidence per pack. Retention decisions and trade-off notes: see the
register table in q06_storage_evidence.md.

## occurrence_identity (job_occurrence, 114.55 MiB)
- Definition: `CREATE UNIQUE INDEX occurrence_identity ON public.job_occurrence USING btree (source_id, external_id)`
- Cumulative scans: 0

## job_origin_identity (job, 82.32 MiB)
- Definition: `CREATE UNIQUE INDEX job_origin_identity ON public.job USING btree (origin_source_id, origin_external_id)`
- Cumulative scans: 336

## job_keyword_location_trgm (job, 67.27 MiB)
- Definition: `CREATE INDEX job_keyword_location_trgm ON public.job USING gin (location_raw gin_trgm_ops)`
- Cumulative scans: 63

## job_location_trgm (job, 49.23 MiB)
- Definition: `CREATE INDEX job_location_trgm ON public.job USING gin ((((COALESCE(city_raw, ''::text) || ' '::text) || COALESCE(region_raw, ''::text))) gin_trgm_ops)`
- Cumulative scans: 0

## job_company_trgm (job, 42.23 MiB)
- Definition: `CREATE INDEX job_company_trgm ON public.job USING gin (company_normalized gin_trgm_ops)`
- Cumulative scans: 0

## job_keyword_company_trgm (job, 42.23 MiB)
- Definition: `CREATE INDEX job_keyword_company_trgm ON public.job USING gin (company gin_trgm_ops)`
- Cumulative scans: 65

## job_status_sort (job, 40.76 MiB)
- Definition: `CREATE INDEX job_status_sort ON public.job USING btree (status, sort_at DESC, id DESC)`
- Cumulative scans: 319

## occurrence_source_live_order (job_occurrence, 38.96 MiB)
- Definition: `CREATE INDEX occurrence_source_live_order ON public.job_occurrence USING btree (source_id, first_seen_at, id) WHERE is_live`
- Cumulative scans: 185

## occurrence_source_stale (job_occurrence, 33.8 MiB)
- Definition: `CREATE INDEX occurrence_source_stale ON public.job_occurrence USING btree (source_id, is_live, last_seen_at)`
- Cumulative scans: 7

## job_occurrence_pkey (job_occurrence, 32.77 MiB)
- Definition: `CREATE UNIQUE INDEX job_occurrence_pkey ON public.job_occurrence USING btree (id)`
- Cumulative scans: 0

## job_pkey (job, 31.71 MiB)
- Definition: `CREATE UNIQUE INDEX job_pkey ON public.job USING btree (id)`
- Cumulative scans: 5300228

## job_search_tsv_approved_gin (job, 28.86 MiB)
- Definition: `CREATE INDEX job_search_tsv_approved_gin ON public.job USING gin (search_tsv_approved)`
- Cumulative scans: 68

## job_sort (job, 28.07 MiB)
- Definition: `CREATE INDEX job_sort ON public.job USING btree (sort_at DESC, id DESC) WHERE is_canonical`
- Cumulative scans: 6

## job_occurrence_job (job_occurrence, 25.48 MiB)
- Definition: `CREATE INDEX job_occurrence_job ON public.job_occurrence USING btree (job_id)`
- Cumulative scans: 605593

## occurrence_next_check (job_occurrence, 25.2 MiB)
- Definition: `CREATE INDEX occurrence_next_check ON public.job_occurrence USING btree (source_id, last_seen_at)`
- Cumulative scans: 1275

## occurrence_job_live (job_occurrence, 17.48 MiB)
- Definition: `CREATE INDEX occurrence_job_live ON public.job_occurrence USING btree (job_id) WHERE is_live`
- Cumulative scans: 4923650

## job_open_liveness (job, 16.88 MiB)
- Definition: `CREATE INDEX job_open_liveness ON public.job USING btree (id) WHERE ((status = 'open'::job_status) AND is_canonical)`
- Cumulative scans: 6893927

## job_salary_floor (job, 16.22 MiB)
- Definition: `CREATE INDEX job_salary_floor ON public.job USING btree (salary_min) WHERE (salary_min IS NOT NULL)`
- Cumulative scans: 0

## job_search_open_canonical_gin (job, 15.66 MiB)
- Definition: `CREATE INDEX job_search_open_canonical_gin ON public.job USING gin (search_tsv_approved) WHERE ((status = 'open'::job_status) AND is_canonical)`
- Cumulative scans: 28

## job_eligible_open_canonical (job, 8.68 MiB)
- Definition: `CREATE INDEX job_eligible_open_canonical ON public.job USING btree (id) WHERE (is_eligible AND (status = 'open'::job_status) AND is_canonical)`
- Cumulative scans: 5

## job_remote_type (job, 6.9 MiB)
- Definition: `CREATE INDEX job_remote_type ON public.job USING btree (remote_status, employment_type) WHERE (status = 'open'::job_status)`
- Cumulative scans: 14

## job_one_canonical_per_cluster (job, 3.43 MiB)
- Definition: `CREATE UNIQUE INDEX job_one_canonical_per_cluster ON public.job USING btree (cluster_id) WHERE (is_canonical AND (cluster_id IS NOT NULL))`
- Cumulative scans: 88732

## job_cluster_pkey (job_cluster, 2.27 MiB)
- Definition: `CREATE UNIQUE INDEX job_cluster_pkey ON public.job_cluster USING btree (id)`
- Cumulative scans: 0

## job_cluster_canonical_job_id_key (job_cluster, 2.21 MiB)
- Definition: `CREATE UNIQUE INDEX job_cluster_canonical_job_id_key ON public.job_cluster USING btree (canonical_job_id)`
- Cumulative scans: 0

## job_cluster_members (job, 1.38 MiB)
- Definition: `CREATE INDEX job_cluster_members ON public.job USING btree (cluster_id) WHERE ((is_canonical = false) AND (cluster_id IS NOT NULL))`
- Cumulative scans: 603719

## serverless_task_source_run (serverless_task_queue, 0.04 MiB)
- Definition: `CREATE UNIQUE INDEX serverless_task_source_run ON public.serverless_task_queue USING btree (source_id, run_id)`
- Cumulative scans: 0

## source_tenant (source, 0.04 MiB)
- Definition: `CREATE UNIQUE INDEX source_tenant ON public.source USING btree (platform_key, tenant_key)`
- Cumulative scans: 0

## change_event_idempotent_content / _status (change_event, 0027)
- Definition: partial unique indexes replacing `change_event_idempotent` in 0027 (E2): content `(occurrence_id, field, fetch_run_id) WHERE field <> 'status'`; status `(occurrence_id, new_value, fetch_run_id) WHERE field = 'status'`. Production-equivalent idempotency (content fields change at most once per occurrence/run; status keeps new_value for open->stale->closed), measured -30.7 B/event corpus maintained. See file 42.
- Cumulative scans: 0 (new)

## change_event_job_time (change_event, 0.02 MiB)
- Definition: `CREATE INDEX change_event_job_time ON public.change_event USING btree (job_id, detected_at DESC)`
- Cumulative scans: 0

## occurrence_fetch_run (job_occurrence, 0.02 MiB)
- Definition: `CREATE INDEX occurrence_fetch_run ON public.job_occurrence USING btree (fetch_run_id) WHERE (fetch_run_id IS NOT NULL)`
- Cumulative scans: 0

## serverless_task_queue_pkey (serverless_task_queue, 0.02 MiB)
- Definition: `CREATE UNIQUE INDEX serverless_task_queue_pkey ON public.serverless_task_queue USING btree (id)`
- Cumulative scans: 0

## serverless_task_one_live_per_source (serverless_task_queue, 0.02 MiB)
- Definition: `CREATE UNIQUE INDEX serverless_task_one_live_per_source ON public.serverless_task_queue USING btree (source_id) WHERE (state = ANY (ARRAY['pending'::serverless_`
- Cumulative scans: 0

## serverless_task_pending (serverless_task_queue, 0.02 MiB)
- Definition: `CREATE INDEX serverless_task_pending ON public.serverless_task_queue USING btree (next_claim_at) WHERE (state = 'pending'::serverless_task_state)`
- Cumulative scans: 0

## serverless_task_source_state (serverless_task_queue, 0.02 MiB)
- Definition: `CREATE INDEX serverless_task_source_state ON public.serverless_task_queue USING btree (source_id, state)`
- Cumulative scans: 0

## serverless_task_run (serverless_task_queue, 0.02 MiB)
- Definition: `CREATE INDEX serverless_task_run ON public.serverless_task_queue USING btree (run_id)`
- Cumulative scans: 0

## serverless_execution_log_pkey (serverless_execution_log, 0.02 MiB)
- Definition: `CREATE UNIQUE INDEX serverless_execution_log_pkey ON public.serverless_execution_log USING btree (id)`
- Cumulative scans: 0

## serverless_execution_log_task (serverless_execution_log, 0.02 MiB)
- Definition: `CREATE INDEX serverless_execution_log_task ON public.serverless_execution_log USING btree (task_id, created_at DESC)`
- Cumulative scans: 0

## serverless_execution_log_run (serverless_execution_log, 0.02 MiB)
- Definition: `CREATE INDEX serverless_execution_log_run ON public.serverless_execution_log USING btree (run_id)`
- Cumulative scans: 0

## serverless_execution_log_event (serverless_execution_log, 0.02 MiB)
- Definition: `CREATE INDEX serverless_execution_log_event ON public.serverless_execution_log USING btree (event, created_at DESC)`
- Cumulative scans: 0

## uq_fetch_run_queue_attempt (fetch_run, 0.02 MiB)
- Definition: `CREATE UNIQUE INDEX uq_fetch_run_queue_attempt ON public.fetch_run USING btree (queue_id, attempt)`
- Cumulative scans: 0

## fetch_run_failures (fetch_run, 0.02 MiB)
- Definition: `CREATE INDEX fetch_run_failures ON public.fetch_run USING btree (source_id, started_at DESC) WHERE (outcome = ANY (ARRAY['failure'::fetch_outcome, 'abandoned'::`
- Cumulative scans: 0

## fetch_run_source_time (fetch_run, 0.02 MiB)
- Definition: `CREATE INDEX fetch_run_source_time ON public.fetch_run USING btree (source_id, started_at DESC)`
- Cumulative scans: 0

## alembic_version_pkc (alembic_version, 0.02 MiB)
- Definition: `CREATE UNIQUE INDEX alembic_version_pkc ON public.alembic_version USING btree (version_num)`
- Cumulative scans: 2

## fetch_run_pkey (fetch_run, 0.02 MiB)
- Definition: `CREATE UNIQUE INDEX fetch_run_pkey ON public.fetch_run USING btree (id)`
- Cumulative scans: 0

## change_event_run (change_event) — DROPPED in 0027
- No production reader queries change_event by fetch_run_id and no production path deletes fetch_run rows; dropped in 0027 (E2, file 42). Run-scoped audit queries remain correct via sequential scan.

## source_due (source, 0.02 MiB)
- Definition: `CREATE INDEX source_due ON public.source USING btree (next_due_at) WHERE enabled`
- Cumulative scans: 0

## source_pkey (source, 0.02 MiB)
- Definition: `CREATE UNIQUE INDEX source_pkey ON public.source USING btree (id)`
- Cumulative scans: 17626251

## fetch_run_complete_listing (fetch_run, 0.02 MiB)
- Definition: `CREATE INDEX fetch_run_complete_listing ON public.fetch_run USING btree (source_id, started_at DESC) WHERE listing_complete`
- Cumulative scans: 0

## platform_pkey (platform, 0.02 MiB)
- Definition: `CREATE UNIQUE INDEX platform_pkey ON public.platform USING btree (key)`
- Cumulative scans: 2796

## change_event_pkey (change_event, 0.02 MiB)
- Definition: `CREATE UNIQUE INDEX change_event_pkey ON public.change_event USING btree (id)`
- Cumulative scans: 0

## Q27 addendum (2026-12-04) — measured redundancy review

Index inventory re-measured at 125K/500K with application-shaped
SQL (probe visibility included). Fresh-clone scan counts are all
0 (template copy resets stats) and were never used alone as drop
evidence. Measured safe drops (no regression; control drops of
`job_keyword_company_trgm` and `job_remote_type_sort` slow
workloads 8–87×, confirming harness sensitivity):

- `job_search_tsv_approved_gin` (full GIN, 10,985,472 B): the
  partial `job_search_open_canonical_gin` (9,060,352 B) serves
  every search query; exactly one of the pair is redundant and
  the partial is smaller.
- `job_location_trgm` (17,891,328 B): expression
  `coalesce(city)||' '||coalesce(region)` matches no current
  query; location filtering uses per-column similarity and
  `location_raw %`.
- `job_sort` (7,487,488 B): `job_status_sort` serves always-open
  search.
- `job_salary_floor` (3,465,216 B): salary conditions always
  combine currency/period/visibility/sort.
- `job_remote_type` (1,613,824 B): superseded by
  `job_remote_type_sort` (migration 0019).
- `job_company_trgm` (13,901,824 B): company fuzzy matching uses
  `similarity()`, which trigram GIN does not accelerate; exact
  company search uses the status-sort scan. Replacement measured:
  partial B-tree `(company_normalized, sort_at DESC, id DESC)
  WHERE status='open' AND is_canonical` (4,358,144 B); company-
  exact plan switches to it, fuzzy unchanged.

Kept on role evidence: unique identity indexes
(`occurrence_identity`, `job_origin_identity`),
`job_open_liveness` (liveness trigger/reconciliation),
`occurrence_job_live` + `job_occurrence_job`,
`occurrence_source_live_order` (source directory),
`occurrence_source_stale` + `occurrence_next_check`
(ingestion/refresh; prefix-related but distinct shapes on PG16
without skip scan). Cumulative measured effect: reindexed
345.64 MiB → drops 322.24 MiB → +company B-tree 326.40 MiB →
VACUUM FULL floor 238.12 MiB. ORM index definitions in
`models.py` drift from migrations for several indexes
(`job_sort` columns/order, `job_open_liveness` predicate, partial
GIN missing from model args); an adoption migration must sync
both. No index change adopted in Q27; adoption pending approval.
