# kill_switch_tests — publication kill-switch verification harness

Track F Workstream D (JI-PROMPT-2026-12-08-04). Disposable-DB tests
for the publication de-publish kill-switch (P8): approve → visible →
revoke → invisible, across search, detail, cursors, caches/snapshots,
concurrent extraction, and republication guards. Verdicts:
`../KILL_SWITCH_VERIFICATION.md`.

## Contents

- `run_kill_switch.py` — the 48-check verification run; writes
  `results.json` (counts, statuses, environment proof).
- `check_url_policy_wiring.py` — supplementary fresh-process check
  proving the search-path URL-policy wiring gap (F-KS-02) without
  manual registry population.
- `setup_db.sh` — recreates `jobindex_test_disposable` from
  scratch: drop/create → Alembic to explicit `0024_s7_coverage` →
  `grants.sql`. Required before every run: publication records are
  append-only, so runs cannot share a database.
- `grants.sql` — S1-style least-privilege grants (`search_reader`,
  `search_limiter`), mirroring the S1 workflow block.
- `results.json` — run 3 (authoritative) machine-readable results.
- `logs/` — run1/run2 (harness-defect iterations, superseded),
  run3 (authoritative), `url_policy_wiring.log`.

## Environment

- PostgreSQL 16 cluster at `/tmp/trackf-killswitch-pg16`, port
  55433 (fresh `initdb` as the `postgres` user; the shared
  `pg16-data` dir is never used). Start it once:
  `su postgres -c "/usr/lib/postgresql/16/bin/pg_ctl -D /tmp/trackf-killswitch-pg16 -o '-p 55433 -k /tmp' -l /tmp/trackf-pg.log start"`.
- Python: `~/workspace/jobindex-q22/venv` (SQLAlchemy 2.1.9,
  asyncpg, Alembic, FastAPI/httpx).
- Repo `~/workspace/jobindex-q22/repo-integration` is read-only;
  tests import it via `PYTHONPATH=src` and add nothing to it.

## Run

```bash
bash setup_db.sh
cd ~/workspace/jobindex-q22/repo-integration
PYTHONPATH=src ~/workspace/jobindex-q22/venv/bin/python \
  ~/workspace/jobindex-q22/integration/evidence/deployment-readiness-2026-12-08/03-publication-readiness/kill_switch_tests/run_kill_switch.py
```

Identity held constant: one DB, source keys `kstest-alpha` /
`kstest-beta`, one HTTP client, search reads via `search_reader`.
Policy loads from `publication_approval_record` on the operational
session (the reader role is denied record reads — asserted).

## Safety

Loopback disposable DB only; synthetic sources only; no real
source is approved anywhere (the `greenhouse/figma` record in
Phase 7 exists only inside this throwaway database and is revoked
in the same run). No hosted system is contacted.
