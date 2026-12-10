SELECT id, sort_at, skill_count FROM jobs WHERE status='open' AND is_canonical AND provenance_current AND skill_ids && ARRAY[21,45,90]::int[] ORDER BY sort_at DESC, id ASC LIMIT 20;
