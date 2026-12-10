SELECT id, sort_at FROM jobs WHERE status='open' AND is_canonical ORDER BY sort_at DESC, id ASC LIMIT 20;
