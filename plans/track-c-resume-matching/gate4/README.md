# Gate 4 — matching API (Workstream C)

Evidence and deliverables for the Gate 4 matching API
(`POST /api/match` + skill-picker backend), implemented on branch
`track-c/overnight-gate4` under Uzair's overnight directive
2026-12-10. Backend only: no frontend, no resume parsing.

## Files contained in this directory

- `GATE4_REPORT.md` — Gate 4 verification report: contract,
  exactness/recall evidence, quota-class numerics, cursor/admission/
  timeout evidence, picker trade-off, register, activation state.
- `CHECKPOINT_S27_DRAFT.md` — authoring draft for checkpoint §28 (folded at the overnight merge) for the
  coordinator to fold into `PRESERVATION_CHECKPOINT_2026-12-08.md`.
- `bench_gate4.py` — latency/resource bench (disposable PG only).
- `bench_pg16.json` / `bench_pg17.json` — bench outputs with host
  load recorded per block; hosted behaviour **not measured**.

## Code under test

- `src/jobindex/skills/matching/service.py` — match execution core.
- `src/jobindex/skills/matching/picker.py` — artefact-resident picker.
- `src/jobindex/api/match_routes.py` — `POST /api/match`,
  `GET /api/skills/search` (activation-disabled by default).
- `tests/skills/matching/test_match_api_db.py`,
  `test_match_api_offline.py`, `gate4_harness.py`.

## How to run

Disposable clusters (Gate 4-owned): PG16 `127.0.0.1:55541`,
PG17 `127.0.0.1:55542`, databases `gate4_pg16` / `gate4_pg17`.

```
PYTHONPATH=src:. JOBINDEX_DATABASE_URL=postgresql://postgres@127.0.0.1:55541/gate4_pg16 \
  python -m pytest tests/skills/matching/test_match_api_db.py -q
PYTHONPATH=src:. JOBINDEX_DATABASE_URL=postgresql://postgres@127.0.0.1:55541/gate4_pg16 \
  python plans/track-c-resume-matching/gate4/bench_gate4.py \
  plans/track-c-resume-matching/gate4/bench_pg16.json
```

## Change history

- 2026-12-10 — Gate 4 implemented + verified (this directory created).
