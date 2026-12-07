# scripts/benchmark/stage0 — Stage 0 harness rehearsal (BENCHMARK_PACK §2)

Disposable-local method evidence for F-R08: proves seeding, dataset
identity, correctness validators, per-population shards and verdict
assembly end-to-end, including deliberate-failure shards. Stage 0
results are **simulated/disposable** rehearsal evidence, never
acceptance. Acceptance (B-500K / B-HOSTED, p95 <300 ms at conc 1/8,
20 ms RTT, ≥100 requests/cell on the final RC) requires U-06.

## Reuse (valid components kept)

- `scripts/benchmark/generate_dataset.py` — WS5 §7 distributions,
  controls, `provision_search_reader`, URL generators (seed 20261128).
- `scripts/benchmark/run_benchmark.py` — Q27 inclusive percentile
  method and the 17 legacy workload validators (correctness probes).
- `scripts/benchmark/config.py` — approved benchmark sources and URL
  policy contract. `benchmark_app.py` wiring pattern is replicated
  with a pluggable limiter in `app_factory.py`.
- Production defaults untouched: NullPool, pre-ping on, read retries
  0, deny-by-default publication policy (benchmark override lives in
  this process only).

## Populations (M6 — never merged)

| Population | Cell | Verdict basis (Stage 0) |
|---|---|---|
| `search_latency` | W1 conc1, limiter bypassed | zero errors/timeouts/validator failures; reference-page equality on every response |
| `connection_throughput` | W1 conc8, limiter bypassed | completes at max_in_flight=8; throughput + peak backends recorded |
| `limiter_enforcement` | fixed key, Postgres limiter 60 per 120 s rehearsal window (production 60 s; cell exceeds 60 s on this VM), 70 requests at conc8 | exactly 60×200 then 429s, one bucket key, Retry-After on every 429 |
| `limiter_overhead` | equivalent W1 arms, limiter off vs Postgres limiter on | equal successful counts, one bucket key per arm; p95 delta reported |
| `rejection_latency` | the 429 samples only | recorded separately; never enters search p95 |

W2–W17 latency verdicts are **not measured** at Stage 0; single-shot
correctness probes run their validators for real. W4-COLD is a
record-only shard: the Phase G cold relevance timeout stays a recorded
**fail**, not rerun here.

## Deliberate-failure shards (must be detected)

1. `failure__wrong_hash` — tampered manifest hash → identity check fails.
2. `failure__validator_leak` — unpublished leak-probe job (restricted
   source, near-newest) excluded from live responses, and the validator
   rejects a synthetic leaked page.
3. `failure__frozen_mutation` — post-freeze `UPDATE` of one job title →
   frozen-input re-check fails; passes again after exact revert.

## Run (disposable PG16/PG17, loopback only)

Assigned ports 55441/55442 were occupied by sibling WS-A clusters at
rehearsal time, so the recorded rehearsal used alternates PG16 :55445
/ PG17 :55448 (seeder guard allows exactly these four ports). Clusters
live under `.scratch-pg/` in the worktree (never `/tmp`, never ports
55432/55436/55437). PostgreSQL runs as the `postgres` OS user. Migrate
explicitly to `0024_s7_coverage` (never bare `head`).

```bash
WT=$HOME/workspace/jobindex-q22/wt-f06-wsf
PY=$HOME/workspace/jobindex-q22/venv/bin/python
export PYTHONPATH=$WT/src:$WT
cd $WT

# per version (16 shown; 17 uses port 55448, db stage0_pg17, label pg17)
mkdir -p .scratch-pg/pg16-data .scratch-pg/run
chown -R postgres:postgres .scratch-pg
su postgres -c "/usr/lib/postgresql/16/bin/initdb -D $WT/.scratch-pg/pg16-data -U postgres --auth=trust"
su postgres -c "/usr/lib/postgresql/16/bin/pg_ctl -D $WT/.scratch-pg/pg16-data -l $WT/.scratch-pg/pg16.log -o '-p 55445 -h 127.0.0.1 -k $WT/.scratch-pg/run' start"
su postgres -c "/usr/lib/postgresql/16/bin/createdb -h 127.0.0.1 -p 55445 -U postgres stage0_pg16"

export JOBINDEX_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:55445/stage0_pg16
$PY -m alembic upgrade 0024_s7_coverage

export JOBINDEX_BENCHMARK_DATABASE=disposable
OUT=$HOME/workspace/jobindex-q22/integration/evidence/track-f-phase2-2026-12-08/ws-f-verification/benchmark-stage0/pg16
$PY -m scripts.benchmark.stage0.seeder --jobs 10000 --manifest-out $OUT/manifest.json

export JOBINDEX_SEARCH_DATABASE_URL=postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55445/stage0_pg16
export JOBINDEX_SEARCH_CURSOR_SECRET=stage0-rehearsal-secret
export JOBINDEX_SEARCH_LIMITER_MODE=local
export JOBINDEX_USER_AGENT="JobIndexStage0/0.1 (+https://example.invalid/jobindex)"
$PY -m scripts.benchmark.stage0.run_stage0 --label pg16 --manifest $OUT/manifest.json --out-dir $OUT

su postgres -c "/usr/lib/postgresql/16/bin/pg_ctl -D $WT/.scratch-pg/pg16-data stop"
```

Offline unit tests: `$PY -m pytest scripts/benchmark/stage0/test_stage0_offline.py -q`

## Limits (honest scope)

- Route is in-process ASGI (TestClient route), not a networked
  uvicorn + RTT-proxy path; no added-RTT condition at Stage 0.
- Limiter cells use the disposable superuser role for the bucket
  table; the hosted `search_limiter` least-privilege role is not
  measured here.
- Stage 0 request counts (30/40) are rehearsal counts, below the
  ≥100/cell acceptance protocol; shards carry
  `acceptance_eligible: false`.
- 10K jobs prove harness mechanics, not 125K/500K performance.
