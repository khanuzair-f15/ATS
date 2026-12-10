WITH u AS (SELECT ARRAY[1,2,3]::int[] AS ids),
uw AS (SELECT COALESCE(sum(weight),0)::bigint AS user_w FROM weights, u WHERE skill_id = ANY(u.ids)),
cand AS (SELECT j.id, j.sort_at, j.skill_count, j.skill_ids FROM jobs j, u
  WHERE j.status='open' AND j.is_canonical AND j.provenance_current AND j.skill_ids && u.ids),
scored AS (SELECT c.id, c.sort_at, c.skill_count,
  (SELECT COALESCE(sum(w.weight),0)::bigint FROM unnest(c.skill_ids) s JOIN weights w ON w.skill_id=s, u WHERE s = ANY(u.ids)) AS matched_w,
  (SELECT count(*)::int FROM unnest(c.skill_ids) s, u WHERE s = ANY(u.ids)) AS matched_n FROM cand c, u),
final AS (SELECT s.id, s.sort_at, s.matched_n,
  CASE WHEN s.skill_count < 5 THEN ((10000 * s.matched_w / uw.user_w) * s.skill_count / 5)
       ELSE (10000 * s.matched_w / uw.user_w) END AS final_score FROM scored s, uw)
SELECT id, final_score, matched_n, sort_at FROM final ORDER BY final_score DESC, sort_at DESC, id ASC LIMIT 5000;
