# Sample only the local disposable CI service. Never record query text or parameters.
set -eu
: "${BENCHMARK_DB:?}"
[[ "$BENCHMARK_DB" = jobindex_benchmark_disposable ]]
export PGOPTIONS='-c statement_timeout=3000 -c default_transaction_read_only=on'
nproc
df -h /
free -m
while :; do
  date -u +%FT%TZ
  vmstat 1 2
  df -k /
  psql -X -h localhost -U jobindex -d "$BENCHMARK_DB" -v ON_ERROR_STOP=1 <<'SQL'
SELECT pid, state, wait_event_type, wait_event, clock_timestamp()-xact_start AS xact_age
FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid();
SELECT pid, relid::regclass, command, bytes_processed, tuples_processed FROM pg_stat_progress_copy;
SELECT wal_records, wal_fpi, wal_bytes, wal_buffers_full FROM pg_stat_wal;
SELECT checkpoints_timed, checkpoints_req, checkpoint_write_time, checkpoint_sync_time,
       buffers_checkpoint, buffers_backend FROM pg_stat_bgwriter;
SELECT relname, pg_table_size(oid), pg_indexes_size(oid) FROM pg_class
WHERE oid IN ('job'::regclass,'job_cluster'::regclass,'job_occurrence'::regclass);
SHOW max_wal_size;
SHOW checkpoint_timeout;
SHOW checkpoint_completion_target;
SQL
  sleep 30
done
