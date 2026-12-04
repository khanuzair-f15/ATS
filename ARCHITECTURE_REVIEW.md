# Architecture Review — migration 0018 eligibility-flag experiment (isolated; adoption decision PENDING)

**Date:** 2026-12-03 · **Reviewer role:** fresh-context review of builder outputs (non-independent — single-agent session; labeled per pack rules).

## Reference vs candidate invariant

- **Reference (accepted, tested):** dynamic publication predicate — open canonical job, approved canonical origin, eligible own-or-cluster-member live occurrence with primary URL, per-request allowlist, final source-specific URL validation. Zero stored authorization verdicts.
- **Candidate (experiment, migration 0018):** transactionally maintained `job.is_eligible` boolean + partial index + two triggers, replacing the EXISTS subqueries when the request policy equals the hardcoded benchmark allowlist.

## Every writer the candidate must own (spec matrix) vs what 0018 implemented

| Writer event | Required | 0018 trigger coverage |
|---|---|---|
| occurrence insert/update/delete (live/URLs) | YES | partial — fires, but E03 corruption inside |
| job status / reopen / closure transitions | YES | **missing** (E04: stale verdicts observed) |
| canonical replacement / cluster merge/split / reassignment (OLD+NEW ids) | YES | **missing** |
| source key/policy change | YES | only `source.enabled` UPDATE (not publication authority per ADR) |
| backfill / bulk ops / retries | YES | only initial backfill; bulk writers unhandled |
| concurrent writers | serialization-safe maintenance | **unproven; lock ordering undefined** |

## Proven defects (isolated fixture reproduction, this batch)

1. **E03 (corrupting):** trigger's cluster UPDATE is uncorrelated with the target row — an occurrence insert on cluster A flipped `is_eligible` True on an unrelated canonical job in a different cluster. Any write workload on a 0018 database corrupts publication decisions silently.
2. **E04:** stored verdict ignores job-state transitions (closed job kept `is_eligible=True` after gaining an approved live occurrence).
3. **E01/E02 (production-path defects):** flag parameter was accepted but never propagated; `Job.is_eligible` unmapped — the experiment was doubly inert AND unsafe. Both removed from production code this batch.
4. **E05:** production depended on `scripts.benchmark.config` — removed.

## Measured performance claim (the experiment's reason to exist)

Q03/Q04 evidence: with the dynamic predicate after Q04's exact shape fixes, the eligibility-dominated workloads run at **sub-millisecond** (newest 0.1 ms, deep keyset 0.1 ms) — the EXISTS cost the flag was meant to remove no longer exists on those paths. Relevance (~2,370 ms) is bound by exact ranking, not eligibility (≤400 ms of it) — the flag cannot close its gap. **The measured benefit of the candidate architecture is now ~0 on every workload.**

## Actual affected rows / drift audit

`jobindex_benchmark_disposable`: stored flag = dynamic predicate exactly (223,550/223,550, zero drift both directions) — no writes have fired the defective trigger since backfill. `jobindex`: empty. **No realized corruption detected** (latency-only risk on any future write).

## Migration and rollback

0018 remains in Alembic history (applied to 2 DBs; deleting the file would orphan their revision state — not done). Rollback path: standard `alembic downgrade 0018→0017` (drops triggers, functions, index, column). On the empty protected DB this is cheap; on the 500K reference DB the column drop rewrites the table. **Proposal only — approval required** (no repair of protected/reference DBs this batch).

## Adoption recommendation

**REJECT for adoption** in the current form: (a) proven corrupting trigger family, (b) missing writer coverage per matrix, (c) zero measured benefit after Q04. If a structural state is revisited, it requires a redesign (set-based affected-ID maintenance, defined lock order, all-writer matrix, concurrency proofs) — a separate initiative with explicit approval.

## Reviewer verdict

PASS as *containment* (production path cleaned, experiment isolated, reproduction recorded). FAIL as *candidate architecture* (do not adopt). Reviewer had access to all raw artifacts listed above; non-independent (same session) — flagged per VERIFICATION.md.

## Q26 addendum (2026-12-04)

Search reads now run under one shared monotonic deadline across connection acquisition, source resolution, candidate selection, hydration and cleanup; a retry re-resolves approved sources on a fresh session and never resets the deadline. Migration 0020 identifies 0018 machinery by relation/signature/definition rather than name alone and fails closed on wrong-shape markers. No architecture change: Vercel + Supabase, NullPool production default, exact ranking retained.

## Q27 addendum (2026-12-04)

Search reads now run in read-only REPEATABLE READ transactions:
source resolution, candidate selection and hydration observe one
snapshot per attempt (retries legitimately see a newer snapshot).
Relevance uses a candidate-first two-statement fetch (narrow
candidate statement + member_map hydration) with probe-shape
visibility for every sort; exact `ts_rank_cd` semantics and
ordering unchanged (equivalence 14/14 identical). The cluster
visibility branch is FK-exact (`source_id = ANY(...)` on the NOT
NULL FK); the hashed-subplan variant was removed. The shared
deadline now bounds the complete operation in every retry
configuration, including the company fallback and occurrence
fall-through, on all four read routes. Migration 0020 identifies
0018 machinery exactly (trigger type/enabled state, function body
checksums, exact index definitions, marker base-table shape,
revision-set guard) and refuses wrong-schema objects. Benchmark
runner percentiles are inclusive and always within the observed
sample range, with raw samples and acceptance labelling preserved.
No architecture change adopted: Vercel + Supabase, NullPool
production default, exact ranking retained, no materialized
publication-eligibility machinery, no retention/deletion policy.
Pending approvals (evidence preserved, adoption not taken):
pooling/pre-ping defaults, relevance direction (role-level
jit=off / prepared statements / rank materialization design),
storage maintenance + index migration, hosted checklist run,
Session B.
