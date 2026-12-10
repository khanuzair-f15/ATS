# Gate 3c verification harness (Track C)

Real-path proof for the Gate 3c ingestion integration: generic
`ingest_listing` and Greenhouse `persist_greenhouse_posts` against
the assembled integrated chain at `0034_c_skill_evidence`, on
disposable PG16 (port 55531) + PG17 (port 55532) clusters under
`~/workspace/jobindex-q22/gate3c-scratch`. Hosted Supabase is never
touched.

## Run

```
~/workspace/jobindex-q22/venv/bin/python run_gate3c.py [--engine 16|17|both]
```

Writes `results_pg16.json` / `results_pg17.json` (per-check verdicts
+ recompute-cost measurements). Exit state per check is printed;
totals land in the JSON.

## Re-running against the E integration candidate

Track E builds the isolated integration candidate and re-proves
DEP-E-I7 there. To run this harness against that candidate:

1. Point `JOBINDEX_GATE3C_SRC` at the candidate's `src` tree:
   `JOBINDEX_GATE3C_SRC=/path/to/candidate/src venv/bin/python run_gate3c.py`
2. The migration chain is assembled by
   `../gate3a-authoring/run_chain.py:assemble()` from the sibling
   worktrees (E 0025 → B 0026..0032 → F mf2/mf4/scheduler/mf1 →
   C 0033/0034). If the candidate carries its own assembled chain,
   replace the `assemble()` call with the candidate's tree and keep
   the explicit-revision upgrade loop.
3. The harness asserts the seam preconditions E must preserve:
   triggers enabled (`tgenabled='O'`), `session_replication_role`
   at `origin`, same-row-write eligibility clearing (X5/X8/X13),
   and no `change_event` rows for skill writes (G10).

The dictionary activation inside the harness is a disposable-cluster
synthetic (seed row gate counts zeroed); production remains
DO NOT ACTIVATE.
