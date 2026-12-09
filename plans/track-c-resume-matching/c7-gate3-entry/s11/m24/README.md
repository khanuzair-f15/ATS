# S11 M24 extension proofs (workstream C)

Disposable-only M24 extension proofs for S11 artefact residency,
integrated against workstream A's implementation (811a4d9), the
A2 two-epoch retention amendment (2a914fb, Uzair Decision 2), and
A4 (fe7dd6a: STOP-1/2/3 rulings + F-S11-2/3 closure, integrated by
C2). Hosted behaviour is **not measured**.

## Files contained in this directory

- `README.md` — this file.
- `stage_fixtures.py` — rebuilds the v2 determinism candidate
  (`f491ecea…`, UNAPPROVED fixture only) in an isolated tree and
  stages v1/v2 artefact fixtures with SHA verification.
- `run_proofs.py` — boots disposable PG16 + PG17 clusters, re-runs
  the gate3a-s1 baseline M24 subset (22/22 regression) and the S11
  proof suite (`tests/skills/s11_m24/`), writes `results_pg*.json`.
- `results_pg16.json`, `results_pg17.json` — measured results.
- `M24_S11_REPORT.md` — per-proof verdicts, findings, not-run items.

## Usage, development and testing instructions

```
~/workspace/jobindex-q22/venv/bin/python stage_fixtures.py
~/workspace/jobindex-q22/venv/bin/python run_proofs.py
```

Scratch (clusters, fixtures) lives under
`~/workspace/jobindex-q22/s11m24-scratch/` (the VM `/tmp` tmpfs is
512 MiB). Clusters are loopback-only and stopped after each run.

## Change history

- 2026-12-09 — Created at S11 workstream C; A2 retention proofs added
  under Uzair Decision 2.
- 2026-12-09 — C2 follow-up after A4 (fe7dd6a): pinned-count pointer
  integration (F-S11-2 closed evidence), recorded_seq publication
  fold (F-S11-3 closed evidence), STOP-1/2/3 re-verification proofs
  (15 S11 PG proofs, both engines).
