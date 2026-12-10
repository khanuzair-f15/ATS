# bgperf — Track C background-perf verification, Part 1

Disposable-only measurement of VA (delta-varint occurrence encoding)
vs OLD (int[] occurrence evidence) background/persistence performance.
Hosted not measured.

## Contents

- `load_and_measure_bgperf.py` — harness: sections (a) B-reserve
  consumption, (b) large-board throughput, (c) concurrent
  recomputation, (d) transaction duration + locking + deadlock probe,
  (e) CPU/WAL per 1000 refreshed + WAL-delta mechanism isolation,
  (f) dictionary-version reprocessing, (g) deferred work +
  convergence, (h) cancellation + recovery.
- `run_bgperf.sh` — recreates `bg_va`/`bg_old` on disposable clusters
  55501 (PG16) / 55502 (PG17), applies `../../s11/design/s11_schema.sql`
  (+ `../va/schema/va_schema_delta.sql` on `bg_va`), runs the harness.
- `bgperf_results_pg16.json`, `bgperf_results_pg17.json` — full results.
- `remediation_index_probe.py`, `remediation_pg16.json`,
  `remediation_pg17.json` — `job_occurrence(job_id)` index prototype
  before/after (disposable DBs; adoption flagged for Uzair).
- `BGPERF_REPORT.md` — measured verdicts vs accepted limits.

## Clusters

Fresh disposable clusters on loopback ports 55501/55502 (data dirs
`~/workspace/jobindex-q22/bgperf-pgdata/pg16|pg17`), `autovacuum=off`,
`checkpoint_timeout=30min`, `max_wal_size=4GB` so checkpoint timing is
controlled for the WAL isolation variants. Init/start as the
`postgres` OS user; stopped after the run. Timings are
contention-labelled with host loadavg recorded in the results JSON.

## Recompute definition

Canonical persistence recompute: one transaction locking the segment's
job rows in id order (`SELECT ... ORDER BY id FOR UPDATE`), then
`UPDATE job.skill_ids` to the union of decoded occurrence skills for
exactly those jobs. Full-view (GROUP BY over all occurrences) and
Python-codec (app-side decode) variants measured as remediation
comparisons. Corpora: S11/VA generator seed 20261209, 50,000 jobs,
W1 density primary, 5.911 for WAL isolation replication.
