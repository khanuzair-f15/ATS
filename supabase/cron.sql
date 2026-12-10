-- Supabase Cron (pg_cron) for the Phase 5A Vercel + Supabase
-- cloud-only execution path.
--
-- pg_cron is the SINGLE scheduler for this path. It runs inside Supabase
-- PostgreSQL, so indexing continues while the developer's computer is off.
--
-- Two jobs are scheduled here (both active by default):
--   1. jobindex-dispatch-serverless-tasks  -- enqueues pending tasks (every minute)
--   2. jobindex-trigger-vercel-worker      -- triggers the Vercel worker via pg_net (every minute)
--
-- Only ONE scheduler should be active. Do NOT also enable the `crons` entry in
-- vercel.json; that would cause duplicate worker invocations.
--
-- Apply once to the Supabase project (SQL Editor). Requires the pg_cron and
-- pg_net extensions (enabled by default on Supabase; otherwise ask support or
-- enable via `CREATE EXTENSION`).
--
-- Scheduler authentication (SEC-08/SEC-36, migration 0026): requests
-- are HMAC-SHA256 signed with a secret held in public.scheduler_secret
-- (readable only by role jobindex_scheduler). The secret never appears
-- in pg_net headers, URLs or bodies; headers carry key id, timestamp,
-- nonce and signature only. The legacy database GUC
-- (jobindex.cron_secret) and bearer header are retired: see the
-- operator rotation/GUC-removal procedure in the Phase 2 WS-B
-- evidence (hosted execution needs its own approval).
--
-- Activation requires BOTH public.scheduler_state.enabled = true
-- (seeded false) AND JOBINDEX_SCHEDULER_ENABLED=1 in the app
-- environment, so a backup restore alone cannot start scheduling.

-- ---------------------------------------------------------------------------
-- 1. Dispatcher: enqueue at most 25 pending tasks per minute.
--    The dispatcher SQL function lives in migration 0004.
-- ---------------------------------------------------------------------------
SELECT cron.schedule(
  'jobindex-dispatch-serverless-tasks',
  '* * * * *',
  'SELECT dispatch_serverless_tasks(25);'
);

-- ---------------------------------------------------------------------------
-- 2. Trigger the Vercel worker after dispatching.
--    Runs every minute, but only invokes the endpoint when a pending task is due
--    or a running task has exceeded the 15-minute worker lease.
-- ---------------------------------------------------------------------------
SELECT cron.schedule(
  'jobindex-trigger-vercel-worker',
  '* * * * *',
  $$
  SELECT net.http_post(
    'https://<vercel-project>.vercel.app/api/extract',
    headers := public.jobindex_scheduler_headers(
      'POST', '/api/extract', '{"batch_size": 5}', 'production', 'primary'
    ),
    body := '{"batch_size": 5}'::jsonb
  )
  WHERE (SELECT enabled FROM public.scheduler_state WHERE id = 1)
  AND EXISTS (
    SELECT 1
    FROM serverless_task_queue q
    WHERE (q.state = 'pending' AND q.next_claim_at <= clock_timestamp())
       OR (q.state = 'running'
        AND (q.heartbeat_at IS NULL
             OR q.heartbeat_at < clock_timestamp() - interval '15 minutes'))
  );
  $$
);

-- ---------------------------------------------------------------------------
-- 3. Operational SQL:
--    SELECT * FROM cron.job;              -- list scheduled jobs
--    SELECT cron.unschedule('jobindex-dispatch-serverless-tasks');  -- remove a job
--    SELECT cron.unschedule('jobindex-trigger-vercel-worker');
-- ---------------------------------------------------------------------------

-- Notes:
-- - pg_cron fires at minute resolution. Sub-minute schedules are supported by
--   pg_cron via step values (e.g. '*/1 * * * *') but are not required by Phase
--   5A, whose refresh tiers are 6h/12h/24h/72h. Sub-minute scheduling is not
--   required for this prototype.
-- - The dispatcher only ENQUEUES tasks; it does not process them. Processing is
--   the Vercel worker's job (short-lived, bounded batch), which keeps each
--   function invocation well within Vercel's duration limits.
-- - One live attempt per source is enforced by the partial unique index on
--   serverless_task_queue (state IN ('pending','running')), so the cron can run
--   every minute without creating duplicate work.
-- - The Vercel worker endpoint requires a valid scheduler signature
--   (or the administrative cron-secret bearer for manual triggers);
--   invalid/expired/replayed signatures return 401, and missing
--   configuration is fail-closed (503).
