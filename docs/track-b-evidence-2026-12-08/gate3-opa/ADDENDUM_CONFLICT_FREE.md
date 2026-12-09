# C-3 amendment: component-level conflict-freedom (B35)

JI-PROMPT-2026-12-08-01, Uzair Decision 1 (2026-12-09) — explicit
matching-policy amendment. Disposable PG16/PG17 only; hosted NOT
measured.

## Policy (exact)

Retained: 0.85 direct-match threshold (`is_duplicate_with_tokens`),
remote-location exceptions (city conflict waived when both postings
are REMOTE), company gate, canonical choice rules.

Amended: a cluster must contain no pair of members with a known
hard-attribute conflict (`dedup.hard_conflict`: country, employment
type, city unless both remote, remote-vs-onsite — known on both
sides and disagreeing).

Partition policy (`dedup.partition_conflict_free`): edges between
signatures are processed Kruskal-style — duplicate edges first,
then existing-cluster co-membership edges (weaker connectivity
preserving PERF-03 steal-case unions), each class ordered by
(smaller endpoint profile signature, larger endpoint profile
signature, signature indices). An edge unions its groups iff the
merged group stays pairwise conflict-free (decided exactly on
merged-profile summaries); otherwise it is skipped. Postings
sharing a signature always stay together. Consequences:

- An unknown-attribute bridge between two mutually conflicting
  sides attaches to exactly one side — the signature-smallest
  conflict-free side — and never merges the sides.
- A bridge conflicting with every linked group stays unclustered
  (its own group) rather than being arbitrarily assigned.
- Group membership always respects duplicate-connectivity: a
  posting joins only a group it is duplicate-linked to.

Determinism: the result is a pure function of attributes,
duplicate edges and order keys; ingestion order does not enter.
Existing clusters are reconciled whenever dedup touches any member:
the node set is the closure under duplicate edges and cluster
co-membership, re-partitioned and re-applied; pre-amendment
conflicting clusters split deterministically, canonical ownership
recomputed per group by `choose_canonical`, survivor cluster =
canonical winner's cluster when unclaimed (else lowest-id
unclaimed involved cluster, else new), emptied clusters deleted.
`DEDUP_VERSION` bumped to `phase-h-v2-conflict-free`.

## Verification

- Offline (`tests/test_dedup_partition.py`, 7 tests PASS): bridge
  non-merge, 40-shuffle ingestion-order independence, remote city
  waiver, bridge-conflicts-everywhere stays separate, multi-bridge
  chain split, co-membership steal-union preservation,
  no-conflict component unchanged.
- DB (`tests/db/test_dedup_conflict_free_db.py`, 5 tests PASS
  PG16; PG17 spot 7/7 incl. the 120-permutation test):
  120-permutation bridge partition + canonical determinism;
  pre-amendment conflicting cluster split on touch (survivor +
  version + no empty shell); enrichment attribute flip splits via
  the `_assign_dedup` re-evaluation seam; concurrent bridging
  unions stay conflict-free with one survivor cluster;
  cross-source complementary-unknown recall (no false split
  without conflict). Every persisted cluster is asserted pairwise
  conflict-free.
- Regressions PG16: B29 adversarial + B15 OPA correctness subsets
  31/31 (unknown-bridge characterization updated to the amended
  expectation; OPA brute-force reference updated to the
  conflict-free partition; one latent B29 test-helper bug fixed —
  singleton groups asserted to hold a canonical);
  staged+enrichment+Greenhouse+ingestion-generic 50/50.
- Skew timing (B29 shapes): at loadavg 1.72 all 5 PASS with
  ratios skew50 0.368, group500 0.134, chain5000 0.462,
  variants 0.497, union501 0.217 — better than B29's 0.87–0.90
  (bulk updates now skip ORM session synchronization, which we
  perform manually; canonical-flag clearing is targeted). Under
  loadavg 3.1–7.8 the chain/variants ratios ranged 0.94–1.97
  (contention; repeated measurements recorded in §39.36 —
  contended runs are not acceptance evidence; uncontended CI at
  integration remains the closure check).
- Ruff clean on touched files (one pre-existing S311 in the OPA
  fixture RNG remains, as recorded by B29); mypy clean on
  `dedup/__init__.py` + `db/ingestion.py`.

## Recall / false merges / false splits

Ground-truth corpus (`conflict_recall.py`, 125 postings, 44 truth
groups, 132 true pairs; results `conflict_recall_results.json`):

- Pre-amendment connected components: 530 false-merge pairs,
  0 false splits (recall 1.000).
- Conflict-free partition: 53 false-merge pairs, 35 false splits
  (recall 0.735).
- False merges prevented: 477. False splits introduced: 35.

Residual false merges/splits are the inherent ambiguity of
unknown-attribute postings: a (None, None) posting is pairwise
identical against several truth groups, and any deterministic rule
attributes it to one. The policy attributes it to the
signature-smallest conflict-free side; the counts above measure
that trade-off on this corpus, not a defect in conflict-freedom
(no persisted group contains a hard conflict).

## Skipped / not checked

- Hosted behaviour (not measured, per scope).
- Clusters never touched by dedup after the amendment keep their
  pre-amendment membership until a member is touched (reconciliation
  is touch-triggered, as with all dedup re-evaluation); a one-off
  backfill sweep is an integration/activation decision.
- Full-segment reserve re-validation at integration (pairs
  estimate adequacy already flagged there); skew ratios above are
  dedup-phase only, as in B29.
