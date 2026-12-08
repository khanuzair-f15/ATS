\set QUIET on
\pset tuples_only on
\pset footer off
SELECT 'PID=' || pg_backend_pid();
\timing on
-- baseline worst case (common shape A, count form)
WITH u AS (SELECT ARRAY[1,2,3]::int[] AS ids),
uw AS (SELECT COALESCE(sum(weight),0)::bigint AS user_w FROM weights, u WHERE skill_id = ANY(u.ids)),
cand AS (SELECT j.id, j.sort_at, j.skill_count, j.skill_ids FROM jobs j, u
  WHERE j.status='open' AND j.is_canonical AND j.provenance_current AND j.skill_ids && u.ids),
scored AS (SELECT c.id, c.sort_at, c.skill_count, sum(w.weight)::bigint AS matched_w
  FROM cand c, u JOIN LATERAL unnest(c.skill_ids & u.ids) s ON true JOIN weights w ON w.skill_id=s
  GROUP BY c.id, c.sort_at, c.skill_count),
final AS (SELECT s.id, CASE WHEN s.skill_count < 5 THEN ((10000 * s.matched_w / uw.user_w) * s.skill_count / 5)
       ELSE (10000 * s.matched_w / uw.user_w) END AS final_score FROM scored s, uw)
SELECT 'BASELINE_COUNT=' || count(*) FROM final;
\timing off
BEGIN;
SET LOCAL statement_timeout='50ms';
WITH u AS (SELECT ARRAY[1,2,3]::int[] AS ids),
uw AS (SELECT COALESCE(sum(weight),0)::bigint AS user_w FROM weights, u WHERE skill_id = ANY(u.ids)),
cand AS (SELECT j.id, j.sort_at, j.skill_count, j.skill_ids FROM jobs j, u
  WHERE j.status='open' AND j.is_canonical AND j.provenance_current AND j.skill_ids && u.ids),
scored AS (SELECT c.id, c.sort_at, c.skill_count, sum(w.weight)::bigint AS matched_w
  FROM cand c, u JOIN LATERAL unnest(c.skill_ids & u.ids) s ON true JOIN weights w ON w.skill_id=s
  GROUP BY c.id, c.sort_at, c.skill_count),
final AS (SELECT s.id, CASE WHEN s.skill_count < 5 THEN ((10000 * s.matched_w / uw.user_w) * s.skill_count / 5)
       ELSE (10000 * s.matched_w / uw.user_w) END AS final_score FROM scored s, uw)
SELECT 'SHOULD_NOT_APPEAR=' || count(*) FROM final;
ROLLBACK;
SELECT 'AFTER_ROLLBACK_SELECT1=' || 1;
SELECT 'TIMEOUT_SETTING=' || current_setting('statement_timeout');
SELECT 'XACT_ID_ASSIGNED=' || COALESCE(pg_current_xact_id_if_assigned()::text,'NULL');
SELECT 'NORMAL_QUERY=' || count(*) FROM jobs WHERE status='open' AND is_canonical AND provenance_current AND skill_ids && ARRAY[1,2,3]::int[];
-- hold session open 6s so a second connection can inspect pg_stat_activity
SELECT pg_sleep(6);
-- 2s timeout: worst case must complete
BEGIN;
SET LOCAL statement_timeout='2s';
\timing on
WITH u AS (SELECT ARRAY[1,2,3]::int[] AS ids),
uw AS (SELECT COALESCE(sum(weight),0)::bigint AS user_w FROM weights, u WHERE skill_id = ANY(u.ids)),
cand AS (SELECT j.id, j.sort_at, j.skill_count, j.skill_ids FROM jobs j, u
  WHERE j.status='open' AND j.is_canonical AND j.provenance_current AND j.skill_ids && u.ids),
scored AS (SELECT c.id, c.sort_at, c.skill_count, sum(w.weight)::bigint AS matched_w
  FROM cand c, u JOIN LATERAL unnest(c.skill_ids & u.ids) s ON true JOIN weights w ON w.skill_id=s
  GROUP BY c.id, c.sort_at, c.skill_count),
final AS (SELECT s.id, CASE WHEN s.skill_count < 5 THEN ((10000 * s.matched_w / uw.user_w) * s.skill_count / 5)
       ELSE (10000 * s.matched_w / uw.user_w) END AS final_score FROM scored s, uw)
SELECT 'TWOS_COUNT=' || count(*) FROM final;
\timing off
COMMIT;
-- pool-reuse simulation: 6 cancel/reuse cycles on this same connection
BEGIN; SET LOCAL statement_timeout='50ms';
SELECT 'CYCLE1_SHOULD_NOT_APPEAR=' || count(*) FROM jobs j WHERE j.skill_ids && ARRAY[1,2,3]::int[] AND EXISTS (SELECT 1 FROM unnest(j.skill_ids) s JOIN weights w ON w.skill_id=s);
ROLLBACK; SELECT 'CYCLE1_REUSE=' || 42 || ' timeout=' || current_setting('statement_timeout');
BEGIN; SET LOCAL statement_timeout='50ms';
SELECT 'CYCLE2_SHOULD_NOT_APPEAR=' || count(*) FROM jobs j WHERE j.skill_ids && ARRAY[1,2,3]::int[] AND EXISTS (SELECT 1 FROM unnest(j.skill_ids) s JOIN weights w ON w.skill_id=s);
ROLLBACK; SELECT 'CYCLE2_REUSE=' || 42 || ' timeout=' || current_setting('statement_timeout');
BEGIN; SET LOCAL statement_timeout='50ms';
SELECT 'CYCLE3_SHOULD_NOT_APPEAR=' || count(*) FROM jobs j WHERE j.skill_ids && ARRAY[1,2,3]::int[] AND EXISTS (SELECT 1 FROM unnest(j.skill_ids) s JOIN weights w ON w.skill_id=s);
ROLLBACK; SELECT 'CYCLE3_REUSE=' || 42 || ' timeout=' || current_setting('statement_timeout');
SELECT 'MAIN_DONE';
