# c7-gate3-entry/m24res — M24 residual-cell advancement

Local-scope (preparatory) advancement of the activation-phase
`BLOCKED_APPROVAL` residuals from checkpoint §30, under the
JI-PROMPT-2026-12-10 parallel directive. Synthetic secrets and
disposable PostgreSQL (PG16 :55611 / PG17 :55612) only; nothing here
is activation proof and no M24 status is upgraded beyond local scope.

| File | Role |
|---|---|
| `M24_RESIDUAL_REPORT.md` | Per-item verdicts (LOCAL-PASS preparatory / remains BLOCKED_APPROVAL with exact activation step), evidence, register deltas. |
| `CHECKPOINT_36_DRAFT.md` | Checkpoint §36 draft for coordinator folding. |
| `run_m24res.py` | Disposable-PG harness: integrated chain to provisional 0036, 0036 lifecycle, sec battery re-run (item 4), m24res PG proofs (items 1/3/4/5). Writes `m24res_results_pg{16,17}.json`. |
| `salt_rotation_drill.py` | Item (2) drill: per-session salt + kid rotation semantics; F re-runs with production secrets (`JOBINDEX_DRILL_SECRET_A/B`). Writes a JSON drill record (no secrets). |
| `activation_vectors.json` | Item (3) vector set: 23 cursor vectors + 6 kill-switch vectors, secret-parameterized (no secret material in file). |
| `run_activation_vectors.py` | Cursor-vector runner; secrets from `JOBINDEX_VECTOR_SECRET_CURRENT/PREVIOUS`. Kill-switch vectors run via `tests/skills/m24res/test_kill_switch_vectors_pg.py`. |
| `drill_record_synthetic.json`, `vector_record_synthetic.json` | Local synthetic-secret run records (labelled local-scope only). |

Implementation: `src/jobindex/skills/artifacts/epoch_manager.py`
(worker-side resolver) + provisional migration
`0036_c_epoch_manager` (definer resolution/publish surface). Tests:
`tests/skills/m24res/`.
