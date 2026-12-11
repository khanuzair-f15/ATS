# tests/skills/m24res — M24 residual-cell advancement proofs

Local-scope (preparatory) proofs for the activation-phase
`BLOCKED_APPROVAL` residuals of checkpoint §30, advanced under the
JI-PROMPT-2026-12-10 parallel directive. Synthetic secrets and
disposable PostgreSQL only; nothing here is activation proof and no
M24 status is upgraded beyond local scope.

| File | Item | Scope |
|---|---|---|
| `test_epoch_manager_offline.py` | (1) resolver decision logic, retry/idempotency | offline |
| `test_epoch_manager_pg.py` | (1) automated suspect resolution end-to-end on the 0037 definer surface (PG16+PG17) | disposable PG |
| `test_salt_rotation_drill.py` | (2) per-session salt + kid rotation drill semantics | offline, synthetic secrets |
| `test_activation_vectors.py` | (3) activation vector set passes locally with synthetic secrets | offline (+PG kill-switch vectors in the PG files) |
| `test_definer_derivation_pg.py` | (4) RM-C-MERGE-02 derivation extension of the sec battery definer cases | disposable PG |
| `test_snapshot_concurrency_pg.py` | (5) SEC-16 single-snapshot contract at the API layer under concurrent revoke | disposable PG |
| `pg_epoch_store.py` | `EpochManagerStore` over disposable PG as `skill_worker` (definer calls only for writes) | test support |

PG tests run through
`plans/track-c-resume-matching/c7-gate3-entry/m24res/run_m24res.py`
(own clusters PG16 :55611 / PG17 :55612, assembled integrated chain
to provisional 0036). Report:
`plans/track-c-resume-matching/c7-gate3-entry/m24res/M24_RESIDUAL_REPORT.md`.
