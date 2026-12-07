# Gate 1A — Disposable prototypes & coordination cost benchmarks

Track B evidence for JI-PROMPT-2026-12-08-01 (Distributed Rate Limiter &
Extraction Performance), Gate 1A per M23. The lead coordinator owns Gate 1B
selection; this directory contains disposable-prototype evidence only. No repo
code was changed.

## Contents

- `schema.sql` — prototype tables (`domain_state`, `slot_lease`). Scratch only,
  created in disposable databases; not a repo migration.
- `limiter.py` — both granularities with M24 multi-domain mathematics:
  (a) per-request reservations, (b) bounded slot leasing. Token-bucket form:
  common dispatch time `T = max_i eligible_i`; if `T > deadline` nothing is
  updated (M15); otherwise every domain is updated atomically to
  `avail_i(T) - 1` at time `T`. Short transactions, fixed `domain_key` lock
  order, DB clock as time authority, no connection held across waits.
- `bench.py` — benchmark matrix + correctness suite; writes `results.json`.
- `run_gate1a.sh` — reinstalls disposable PG16/PG17 binaries if the VM lost
  them, then runs `bench.py` on dedicated `/tmp` clusters (trust auth,
  removed after the run) so WAL/latency are not polluted by parallel tracks
  sharing the workspace clusters.
- `results.json` — machine-readable results with evidence labels in `REPORT.md`.
- `REPORT.md` — per-question verdicts, (a) vs (b) comparison, recommended
  Gate 1B bounds, skipped/not-measured list.

## Evidence rules

Every claim is labelled pass / fail / partial / estimated / not measured /
blocked. All measurements are local disposable PostgreSQL (M29): local pooler
behaviour is a local simulation, never hosted proof. Hosted Supabase behaviour
is **not measured**. Admission correctness, observed dispatch pacing and
residual check-to-send races are reported as separate claims (M28); no
guaranteed maximum race window is claimed from measurements.

## Reproduce

```bash
~/workspace/jobindex-q22/integration/evidence/distributed-limiter-2026-12-08/gate1a/run_gate1a.sh
```

Requires the workspace venv (`asyncpg`) and sudo for package installation.
Disposable clusters use trust auth on localhost and are deleted afterwards;
the shared workspace clusters and their credentials are not used.

Inventory correction (2026-12-08): also contains bench_run.log (benchmark run log).
