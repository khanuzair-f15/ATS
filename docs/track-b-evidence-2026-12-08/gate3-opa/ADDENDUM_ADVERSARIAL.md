# B29 — Adversarial dedup verification of B24 complete-component unions

JI-PROMPT-2026-12-08-01, Uzair directive 2026-12-09 §39.28 item 3.
Worktree `track-b-limiter-01`; base `d6b7618` (B26), committed as B29
on current HEAD. Disposable PG16.16 (port 55473) + PG17.12 (port
55474) — ports 55470/55471 were held by sibling tracks B28/B30;
deviation recorded. Migration chain to `0030_staged_ingestion`.
Tests: `tests/db/test_dedup_adversarial_db.py` (17 tests).
The 0.85 direct-match threshold (contract C-3) is unchanged
throughout; no matching semantics were altered.

## Verdicts

### (a) Bridge cases + deterministic canonical — PASS

- 7/8/9/10-token chain (adjacent J ≥ 0.85, endpoints 0.70): all 24
  ingestion-order permutations (seed + dedup incrementally) yield the
  identical partition (one 4-member cluster) and identical canonical
  (earliest `first_seen_at`). Transitive merge matches
  connected-components semantics.
- Diamond (edges AB/AC/BD/CD; AD and BC at J = 0.818): all 24
  permutations yield one cluster, canonical = diaA.
- Canonical choice is a pure function of the member set (live
  occurrence, earliest first_seen, description presence, lowest id);
  ingestion order does not affect partition or canonical.

### (b) Hard-negative conflict rules — PASS, one characterization

- Direct conflicts never cluster: country US/CA, employment
  FT/PT, city Austin/Denver, remote REMOTE/ONSITE.
- Partial-signature bridges never link: bridge sharing country with
  A and city with C (every pairwise edge conflict-blocked) produces
  no clusters; same for the employment/country bridge. Signature
  grouping creates no false edges.
- Remote city-waiver is exact: both-REMOTE pair clusters across
  cities; REMOTE vs ONSITE stays blocked.
- Signature/decision alignment probes: country codes are
  canonicalized by the `country_code_iso2` check constraint
  (lowercase `us` insert is rejected), so the decision's raw country
  comparison cannot see case variants from the database; city
  casefolds (Austin/austin cluster); signature-irrelevant fields
  (region) do not affect the decision; unknown country never blocks.
- **Characterization (adjudication item, not fixed):** a bridge job
  with unknown country/city is a pairwise C-3 duplicate of both a
  US/Austin job and a CA/Toronto job, so under B24's approved
  connected-components semantics all three merge even though the
  endpoints hard-conflict pairwise. C-3's conflict rules are defined
  pairwise; component-level conflict-freedom is not in the approved
  contract, and enforcing it would change B24 matching semantics
  (and break incremental order-independence). Recorded for
  lead/Uzair adjudication; test
  `test_unknown_field_bridge_characterization` pins current
  behaviour explicitly.

### (c) Skew / oversized groups / cross-source / expensive unions — PASS after fixes

Dedup-phase time (`_assign_dedup` + commit) vs approved reserve
`R = 1.25 × (1.0 + 0.0045·S + 0.00047·N + T·(0.005 + 0.0000006·N +
0.001·pairs))`, pairs = N/distinct_titles. Pre-fix measurements
(contended, loadavg 4–8) exceeded reserve on every skew shape
(chain 2.85×, variants 5.99×); profiling found three exactness-
preserving defects, all fixed in B29:

1. Neighbour scoring ran per candidate **job** despite signature
   grouping (variant-dense pools quadratic). Now scored once per
   candidate signature via a signature prefix index.
2. Candidate collection probed the index with every rep token and
   per-job lists (5,000 ids/token under skew). Now probes rep
   prefix tokens against a signature index (prefix-filter theorem;
   exact).
3. Union persistence mutated every member through the ORM
   (5,000-object changeset flush). Now three bulk UPDATEs +
   `set_committed_value` identity sync, same lock/trigger order.
   Titles are also tokenized once per distinct title.

Post-fix measured/reserve (dedup phase only; full-segment timing
incl. startup/persist is B28's item):

| Scenario | PG16 | PG17 | Reserve (s) |
|---|---|---|---|
| skew50 (2,500/5,250 dominant, T=250) | 5.49 s / 0.613 | 3.72 s / 0.416 | 8.94 |
| group500 (500 identical, T=1) | 0.68 s / 0.312 | 0.58 s / 0.265 | 2.18 |
| chain5000 (distinct titles, 5,000-member component, T=250) | 7.59 s / 0.902 | 7.32 s / 0.870 | 8.41 |
| variants (100×50, pairs=50, T=50) | 7.31 s / 0.903 | 6.01 s / 0.742 | 8.09 |
| union501 (two 250-clusters + bridge, T=1) | 0.58 s / 0.331 | 0.76 s / 0.429 | 1.77 |

Correctness held in every scenario (exact member counts, one
canonical, zero canonical violations). Cross-source interleaved
arrivals (3 sources, 2 rounds) converge to the reference partition.

**Pairs-estimate adequacy:** after the fixes the reserve bounds
the dedup phase in all tested shapes, but chain5000 and variants
sit at 0.87–0.90 of reserve for the dedup phase alone under
contention (loadavg up to 6.4 during the PG16 run). The pairs term
(N/distinct_titles) does not price giant-component union size
directly; the bound held here because union cost is now bulk and
signature-linear. Margin is thin: full-segment re-validation
(persist + dedup + checkpoint + startup) at integration remains
required before treating the operating point as final for these
shapes. No coefficient change made (material changes return to
Uzair).

### (d) Concurrent unions — two defects found and fixed

1. **Canonical-flip commit abort (reproduced deterministically).**
   S1 creates cluster {A,B} uncommitted; S2 bridges C whose earlier
   `first_seen_at` flips the canonical. Pre-fix, S2's pre-lock
   `cluster_ids` snapshot missed S1's new cluster row, so the flip
   never updated `canonical_job_id` and the deferred trigger
   aborted S2's commit ("cluster has no canonical job"). Fix:
   `_union_component` now locks members first, then re-expands
   cluster co-membership from the locked rows until the locked set
   is closed under co-membership (a concurrent union cannot add a
   co-member without locking these rows first). Post-fix: commit
   succeeds, one survivor, `canonical_job_id` = C.
2. **Concurrent cross-source split (snapshot convergence gap).**
   Two sources ingesting bridging boards concurrently computed
   components from disjoint snapshots and left two clusters;
   identical refreshes touch nothing, so nothing would ever
   re-bridge them. Fix: transaction-scoped per-company advisory
   lock (`_lock_dedup_companies`, key `dedup:<company>`) acquired
   before the pool snapshot in `_assign_dedup` and before
   `load_existing` job locks in all three persist paths (generic,
   staged segment, Greenhouse). Lock order: claim/share locks →
   dedup advisory (companies sorted) → job rows → cluster rows.
   The second ingestion's dedup now observes the first's committed
   jobs and bridges: one survivor, no orphans, no deadlock in the
   tested scenarios. Residual: direct `_assign_dedup` callers that
   already hold job row locks outside these paths could still
   deadlock against the advisory (PostgreSQL detection aborts one
   transaction; correctness preserved, ingestion retries). All
   production persist paths acquire the advisory before job locks.

## Regression

- PG16: adversarial 17/17 + OP-A 14/14 (31 total) PASS.
- PG17: adversarial 17/17 PASS.
- PG16 regression: ingestion-generic + greenhouse-ingestion +
  staged + enrichment 50/50 PASS.
- Ruff clean on changed files; mypy clean on ingestion/staged
  (2 pre-existing greenhouse union-attr errors on base, untouched
  lines, unchanged).
- Hosted behaviour NOT measured.

## Environment notes

- /tmp tmpfs filled mid-run (512 MB, sibling clusters); clusters
  relocated to `~/workspace/jobindex-q22/b29pg/` on workspace disk
  and the disposable database recreated + re-migrated before the
  recorded runs. A VM restart interrupted one suite run; results
  above are from complete post-restart runs.
- Sibling tracks B28/B30 share this worktree: their uncommitted
  changes (staged.py B30 hunk, test_staged_db.py, gate3-phased
  bench files) were not staged into B29.
