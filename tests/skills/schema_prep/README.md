# tests/skills/schema_prep — Gate 3 schema scaffolding (C5)

Schema-free scaffolding for the M24 test inventory
(`plans/track-c-resume-matching/gate3-prep/M24_TEST_PLAN.md`),
specified in
`plans/track-c-resume-matching/c5-schema-prep/M24_EXECUTION_SPECS.md`.
Nothing here touches a persistent schema; nothing here is an M24
pass. Offline tests run today; the PG smoke test skips without a
disposable DSN.

## Contents

| File | M24 handle | What it proves today |
|---|---|---|
| `test_m19_state_spec.py` | X1/X2/X4 (pure part) | M19 transition-table completeness vs `extraction/state.py`: every (state, event) defined or rejected; terminal states have no retry edge; dict-bump / permission / content-change re-eligibility; attempts bounded per `(hash, dict_version)`; skip rule |
| `test_epoch_servability_spec.py` | E2/E4 oracle | Freeze §3 retention matrix (24 h / current+4 / dict current+1, suspect/unsafe zero window, epoch-0 empty) as a **test-local spec oracle** |
| `test_cursor_binding_spec.py` | C1 (enumeration part) | Every `MatchQuery` parameter is bound in the cursor (`PARAMETER_BINDINGS` vs dataclass fields); minted payload field set == `BOUND_FIELDS`; single-field tamper rejected as `INVALID` |
| `conftest.py` + `test_pg_harness_smoke.py` | §0.1 harness | Disposable-PG wiring: loopback + disposable-name guard, `SELECT version()` probe asserting PG16/PG17 |

## Running

```sh
PYTHONPATH=src python -m pytest tests/skills/schema_prep/ -q  # offline; PG smoke skips
# (PYTHONPATH=src: the shared venv's editable install points at another
# checkout; without it, `jobindex.skills` does not resolve in this worktree)
JOBINDEX_DATABASE_URL=postgresql://…@127.0.0.1:55436/jobindex_test_c5 \
  python -m pytest tests/skills/schema_prep/ -q -m db  # PG16 harness
# PG17: port 55437. The database name must match the disposable
# pattern in conftest.py (e.g. jobindex_test_*); protected names skip.
```

## Gate 3 replacement path (binding)

1. **Epoch oracle → production code.** `decide_servability` in
   `test_epoch_servability_spec.py` is a spec oracle, not
   production code. At Gate 3, implement the production
   epoch-state function, re-point these tests at it, and delete the
   oracle. The matrix and its boundary rows (24 h, distance 4/5,
   dict 1/2) must not change in the process; a production/oracle
   divergence is resolved against the freeze §3 text.
2. **M19 pure tests stay; DB assertions join them.** X1's schema
   part adds: state-column CHECK admits exactly the `state.py`
   value set (vocabulary decision: `MIGRATION_DEPENDENCY.md` C-1),
   illegal transitions rejected through the ingestion write path.
3. **Cursor enumeration extends to the API schema.** C1's
   enumeration must cover the real `POST /api/match` request fields,
   not only `MatchQuery`; the tamper matrix
   (`M24_EXECUTION_SPECS.md` §4.1, T1–T20) runs through the API
   path on both majors.
4. **PG harness becomes the schema fixture.** `conftest.py`'s
   guard semantics (loopback only, disposable name pattern,
   protected refusal) are preserved; the fixture grows to build a
   fresh database at the explicit R-a/R-b revisions per test
   (never bare `upgrade head`) and to provide the two-session
   advisory-lock barrier helpers of `M24_EXECUTION_SPECS.md` §0.2.
   The version probe remains S1's first assertion.
5. **Scaffolding verdicts never upgrade.** A green run here is
   evidence about Gate 2 pure modules and harness wiring only.
   M24 S/P/E/R verdicts come solely from Gate 3a/3b execution
   against the authored schema on PG16 **and** PG17.
