# Node-ID Baselines — frozen regression identity sets

## Purpose

Frozen pytest node-ID sets that define Track D's protected regression
identity. A larger test total never proves previous coverage survived;
only a node-ID set comparison does (JI-PROMPT-2026-12-10-01 §15).

## Frozen state

Refreshed 2026-12-10 (final resume integration, JI-PROMPT-2026-12-10-02)
from `8b8d906` (cherry-pick of `3f4649a` ERR-144/044 caches onto
`8ac2ea7`), environment sanitized (proxy vars unset,
`PYTHONPATH=<tree>/src`, venv `~/workspace/jobindex-q22/venv`).
Supersedes the resume-integration freeze (connectors 3,259
`6b31140b…`, broad 3,930 `0fb1ce3f…`, shared-security 306
`edfe879c…`): the delta is purely additive — 0 removed, +10 added
in connectors and broad scopes (the ten `test_sitemap_caches.py`
tests for ERR-144/044), shared-security byte-identical at 306;
verified by node-ID set comparison, not by totals.

| File | Scope (exact command) | Nodes | SHA-256 |
|---|---|---:|---|
| `connectors-3269.txt` | `pytest tests/connectors --collect-only -q` | 3,269 | `dc801b12f52e0fe62a8db1a592b80efe0349cb92e321172376c9242627e59e98` |
| `connectors-3259.txt` (superseded) | `pytest tests/connectors --collect-only -q` | 3,259 | `6b31140bd1cefbd7e87334c53e8d4cecc00e862f38f3d17049e703f256c8bb82` |
| `connectors-3249.txt` (superseded) | `pytest tests/connectors --collect-only -q` | 3,249 | `97ab8e3d9778c84e838e2660f08ba5f778da8787a0ae479dfe1884a710339a01` |
| `shared-security-306.txt` | 12-file core subset (below) `--collect-only -q` | 306 | `edfe879cd1c779d53695ea8191a46cc210e01cb9e2dd20759fba6ac35f136b4e` |
| `broad-3940.txt` | `pytest tests --ignore=tests/db --collect-only -q` | 3,940 | `1f839534bb69141e3704dda7bc1f856b15d7f24a3e74013c9c7103ab713e8043` |
| `broad-3930.txt` (superseded) | `pytest tests --ignore=tests/db --collect-only -q` | 3,930 | `0fb1ce3fbec929ee0c6bda6fbf3e1e6c55c4875ec776bef768b2e3640f632e30` |
| `broad-3920.txt` (superseded) | `pytest tests --ignore=tests/db --collect-only -q` | 3,920 | `ab6b2d81e2cb70b2b1b4aaaf06b4982a487abc21f22b6d94a9e9e4da9d0d61fb` |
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
- 2026-12-10 (JI-PROMPT-2026-12-10-02 resume integration):
  connectors 3,249 -> 3,259 and broad 3,920 -> 3,930 refreshed
  at the integrated resume HEAD; delta purely additive (0 removed /
  +10 added both scopes: 6 ERR-153/117/063 regression pins from
  e070d40 + 4 iCIMS carried-id/restart tests from bb8ec28, all in
  tests/connectors). Shared-security 306 byte-identical
  (re-collected, empty diff). Evidence:
  `integration/evidence/resume-2026-12-10/integration/`.
