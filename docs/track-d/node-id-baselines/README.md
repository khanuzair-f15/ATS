# Node-ID Baselines — frozen regression identity sets

## Purpose

Frozen pytest node-ID sets that define Track D's protected regression
identity. A larger test total never proves previous coverage survived;
only a node-ID set comparison does (JI-PROMPT-2026-12-10-01 §15).

## Frozen state

Refreshed 2026-12-10 (D-O6 landing, JI-PROMPT-2026-12-10-01)
from `97fd708` (cherry-pick of D-O6 prescan fix `acc490b` onto
`0f54a33`), environment sanitized (proxy vars unset,
`PYTHONPATH=<tree>/src`, venv `~/workspace/jobindex-q22/venv`).
Supersedes the D-O3-integration freeze (connectors 3,247
`ec266bac…`, broad 3,863 `917825aa…`, shared-security 304
`efb949ae…`): the delta is purely additive — 0 removed, +2 added
in every scope (the two D-O6 prescan regression tests in
`test_shared_security.py`, a core-subset file, so the core grows
304 → 306 with the prior 304 byte-preserved as a subset; verified
by node-ID set comparison, not by totals).

| File | Scope (exact command) | Nodes | SHA-256 |
|---|---|---:|---|
| `connectors-3249.txt` | `pytest tests/connectors --collect-only -q` | 3,249 | `97ab8e3d9778c84e838e2660f08ba5f778da8787a0ae479dfe1884a710339a01` |
| `shared-security-306.txt` | 12-file core subset (below) `--collect-only -q` | 306 | `edfe879cd1c779d53695ea8191a46cc210e01cb9e2dd20759fba6ac35f136b4e` |
| `broad-3920.txt` | `pytest tests --ignore=tests/db --collect-only -q` | 3,920 | `ab6b2d81e2cb70b2b1b4aaaf06b4982a487abc21f22b6d94a9e9e4da9d0d61fb` |
| `broad-3865.txt` (superseded scope) | `pytest tests --ignore=tests/db --ignore=tests/benchmarks --collect-only -q` | 3,865 | `844cc60384693dec5cbc68efa0c40a53594c95a59dc539e7b7d68af41de2420e` |

Shared-security core subset files: `tests/connectors/test_shared_security.py`,
`test_context.py`, `test_context_accept.py`, `test_retry.py`,
`test_ratelimit.py`, `test_deadline.py`, `test_errors.py`,
`test_logging.py`, `test_registry.py`, `test_strategy.py`,
`tests/test_connector_boundary.py`, `tests/test_url_security.py`.

The superseded broad scope reconciled exactly with its measured
broad run: 3,533 collected = 3,525 passed + 8 skipped (see
`../TEST_COLLECTION_RECONCILIATION.md` skip ledger). The D-O3
connectors scope reconciled with its measured run: 3,247
collected = 3,238 passed + 9 skipped. The D-O6-landing scopes
reconcile with the consolidated regression at `97fd708`:
connectors 3,249 collected = 3,240 passed + 9 skipped; broad
3,865 collected, measured run 3,911 passed + 9 skipped over the
wider `tests --ignore=tests/db` scope (3,920 collected incl.
benchmarks; see d-o6-landing evidence).

## Diff-classification procedure

Before interpreting any collection-count change, diff the candidate
node-ID set against the frozen set for the same scope:

```
pytest <scope> --collect-only -q | grep "::" | sort > candidate.txt
diff baseline.txt candidate.txt
```

Classify every delta line:

- **Added** — new node ID with no baseline counterpart (new test or
  new parametrization case). Acceptable; record the owning change.
- **Renamed** — removed + added pair proven equivalent (same test
  body/assertions, e.g. file rename). Requires explicit equivalence
  evidence (diff of the test bodies); never assumed.
- **Removed** — baseline node with no candidate counterpart and no
  proven rename/consolidation. **Unexplained loss = stop condition**
  for acceptance.
- **Parametrization change** — same function, changed case set
  (`[...]` suffix deltas). Each lost case is a removal unless the
  case was inapplicable by construction (collect-time filter, cf.
  ERR-D-2026-187).
- **Consolidated** — several baseline nodes replaced by fewer
  candidate nodes with proven equivalent assertions.
- **Deselected** — node exists in the tree but the run's selectors
  exclude it; collection-scope artifact, not a loss. Re-collect with
  the baseline scope before classifying.
- **Skipped** — node collects but skips at runtime; collection diff
  is clean, runtime ledger governs (see skip ledger in
  `../TEST_COLLECTION_RECONCILIATION.md`).

Counts from different scopes are never compared. The 2,883
connectors baseline in `../GATE5_CONFORMANCE_PLAN.md` §3 was
superseded by the 2,917 freeze (additive growth: the 34-node
gate5 conformance file; decomposed in the plan's §3 update), and
the 2,917 freeze is superseded by `connectors-3247.txt` above.

## Change history

- 2026-12-10: frozen at `c6a1fb6` (JI-PROMPT-2026-12-10-01 D-O7).
  Evidence: `integration/evidence/overnight-2026-12-10/d-o1-o7/`.
- 2026-12-10: refreshed at D-O3 integration (`1ca7b36` on
  `9bc1607`): connectors 2,917 → 3,247, broad 3,533 → 3,863,
  shared-security 304 byte-identical; delta purely additive
  (0 removed / +330 added both scopes). Evidence:
  `integration/evidence/overnight-2026-12-10/d-o3-integration/`.

- 2026-12-10 (JI-PROMPT-2026-12-10-02 R-D1): `broad-3920.txt`
  added as the authoritative broad baseline, collected with the
  regression scope `pytest tests --ignore=tests/db`. The 55-node
  delta vs `broad-3865.txt` is exactly
  `tests/benchmarks/test_benchmark_offline.py` (scope difference,
  proven by node-ID set diff; 0 reverse). `broad-3865.txt` remains
  the correct frozen set for its narrower scope. Connectors 3,249
  and shared-security 306 re-verified byte-identical at `93c8c2c`
  (R-D3). Evidence: `integration/evidence/resume-2026-12-10/r-d123/`.
