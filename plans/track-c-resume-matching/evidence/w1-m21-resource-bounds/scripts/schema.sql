-- W1 M21 synthetic schema (disposable PG16 local only)
CREATE EXTENSION IF NOT EXISTS intarray;
DROP TABLE IF EXISTS jobs; DROP TABLE IF EXISTS weights;
CREATE TABLE jobs (
  id bigint PRIMARY KEY,
  status text NOT NULL,
  is_canonical boolean NOT NULL,
  sort_at timestamptz NOT NULL,
  skill_ids int[] NOT NULL DEFAULT '{}',
  skill_count int NOT NULL,
  provenance_current boolean NOT NULL
);
CREATE TABLE weights (
  skill_id int PRIMARY KEY,
  weight int NOT NULL,
  df int NOT NULL
);
\copy jobs(id,status,is_canonical,sort_at,skill_ids,skill_count,provenance_current) FROM '/tmp/trackc-w1/jobs.csv' WITH (FORMAT csv)
\copy weights(skill_id,weight,df) FROM '/tmp/trackc-w1/weights.csv' WITH (FORMAT csv)
CREATE INDEX jobs_skill_gin ON jobs USING gin (skill_ids gin__int_ops)
  WHERE status='open' AND is_canonical AND provenance_current;
CREATE INDEX jobs_sort_idx ON jobs (sort_at DESC, id ASC) WHERE status='open' AND is_canonical;
ANALYZE jobs; ANALYZE weights;
SELECT count(*) AS total, count(*) FILTER (WHERE status='open' AND is_canonical AND provenance_current) AS eligible,
       round(avg(skill_count),2) AS mean_skills FROM jobs;
SELECT pg_size_pretty(pg_relation_size('jobs_skill_gin')) AS gin_size, pg_size_pretty(pg_relation_size('jobs')) AS heap_size;
