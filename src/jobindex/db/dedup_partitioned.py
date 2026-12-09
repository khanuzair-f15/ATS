"""Signature-partitioned deduplication prototype (B36, JI-PROMPT-2026-12-08-01).

Bounded research/design/disposable prototype under Uzair Decision 2
(2026-12-09). NOT the default path and NOT adopted architecture:
adoption requires its evidence-supported design and verification
results to be approved separately. No durable serialized index
snapshots are used; partition state is recomputed per invocation
from stored per-job prefix tokens.

Design
------
Partition key: the lexicographic prefix of a job's title token set
(`jobindex.dedup.prefix_tokens`), stored on `job.dedup_prefix` at
write time and GIN-indexed (migration 0031, provisional).

Exactness (no cross-partition duplicate can be missed): the
prefix-filter theorem holds for any fixed global token order. Two
token sets with Jaccard >= t share >= ceil(t*max(|A|,|B|)) tokens,
so their prefixes of length |X| - ceil(t*|X|) + 1 intersect. A
duplicate pair therefore always shares a prefix token, i.e. the
candidate's stored prefix overlaps the touched job's prefix, i.e.
the candidate is returned by the partition fetch
(`dedup_prefix && needed_tokens`). Component closure is preserved
by iterating the fetch: neighbour signatures and cluster
co-members discovered in one round contribute their prefix tokens
(and cluster ids) to the next round until the fetched set is
closed under (duplicate neighbours + cluster co-membership).
Rows with NULL dedup_prefix (unbackfilled) are always fetched, so
exactness holds in mixed state; adoption requires a backfill
completion gate to retire that term.

Component conflict-freedom (B35 policy) is not split by
partitions: partitions only generate candidate edges. The full
node set is closed across partitions before any conflict
evaluation, so the conflict decision always sees the complete
component. Grouping and persistence reuse the production
`_partition_and_apply` / `_apply_partition` machinery (C-3
amendment: Kruskal edge order, signature tie-breaks, split
reconciliation, canonical clearing) — the partitioned path
differs from production only in candidate generation.
Durable continuation is unchanged: segments remain the durable
unit; partition fetches are stateless per invocation.

Bounded memory/storage: only the fetched candidate set is
materialized (column-light rows + signature maps). Admission
estimates the fetched-set size with a GIN-backed COUNT over the
window's prefix tokens and applies the approved reserve with
N := fetched-set estimate for the index term.
"""
from __future__ import annotations

import math
from typing import Any

from sqlalchemy import Text as SAText
from sqlalchemy import cast, func, or_, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.db.enums import JobStatus
from jobindex.db.models import Job
from jobindex.dedup import is_duplicate_with_tokens, prefix_tokens, title_tokens
from jobindex.normalize import NormalizedPosting

_POOL_COLUMNS = (
    Job.id,
    Job.title,
    Job.company,
    Job.company_normalized,
    Job.city_raw,
    Job.region_raw,
    Job.country_code,
    Job.location_raw,
    Job.remote_status,
    Job.employment_type,
    Job.salary_min,
    Job.salary_max,
    Job.salary_currency,
    Job.salary_period,
    Job.salary_is_estimated,
    Job.posted_at,
    Job.first_seen_at,
    Job.cluster_id,
)


def _prefix_of_tokens(tokens: frozenset[str], threshold: float) -> tuple[str, ...]:
    if not tokens:
        return ()
    keep = len(tokens) - math.ceil(threshold * len(tokens)) + 1
    return tuple(sorted(tokens)[: max(1, keep)])


def _overlap_predicate(tokens: set[str]) -> Any:
    return Job.dedup_prefix.op("&&")(cast(sorted(tokens), ARRAY(SAText)))


def _count_bounds(sizes: set[int], threshold: float) -> tuple[int, int]:
    """Exact Jaccard length bound: |B| in [t|A|, |A|/t] (superset)."""
    lo = min(int(threshold * s) for s in sizes)
    hi = max(math.ceil(s / threshold) for s in sizes)
    return lo, hi


def _fetch_predicate(tokens: set[str], bounds: tuple[int, int] | None) -> Any:
    """Partition fetch predicate (exact superset of candidates).

    A duplicate candidate must (a) share a prefix token with a
    frontier signature (prefix-filter theorem) or be unbackfilled
    (NULL prefix), and (b) satisfy the token-count length bound or
    be unbackfilled (NULL count).
    """
    token_part = or_(_overlap_predicate(tokens), Job.dedup_prefix.is_(None))
    if bounds is None:
        return token_part
    lo, hi = bounds
    count_part = or_(
        Job.dedup_token_count.between(lo, hi), Job.dedup_token_count.is_(None)
    )
    from sqlalchemy import and_

    return and_(token_part, count_part)


async def estimate_partition_rows(
    session: AsyncSession,
    companies: set[str],
    tokens: set[str],
    bounds: tuple[int, int] | None = None,
) -> int:
    """GIN-backed COUNT of the partition fetch for ``tokens``."""
    if not tokens or not companies:
        return 0
    count = await session.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.company_normalized.in_(companies),
            Job.status != JobStatus.CLOSED,
            _fetch_predicate(tokens, bounds),
        )
    )
    return int(count or 0)


async def _fetch_rows(
    session: AsyncSession,
    *,
    companies: set[str],
    tokens: set[str] | None,
    bounds: tuple[int, int] | None,
    cluster_ids: set[Any] | None,
    exclude_ids: set[Any],
) -> list[Any]:
    conditions = [
        Job.company_normalized.in_(companies),
        Job.status != JobStatus.CLOSED,
    ]
    if tokens is not None:
        conditions.append(_fetch_predicate(tokens, bounds))
    if cluster_ids is not None:
        conditions.append(Job.cluster_id.in_(cluster_ids))
    if exclude_ids:
        conditions.append(Job.id.not_in(exclude_ids))
    rows = (
        await session.execute(
            select(*_POOL_COLUMNS)
            .where(*conditions)
            .order_by(Job.first_seen_at, Job.id)
        )
    ).all()
    return list(rows)


async def assign_dedup_partitioned(
    session: AsyncSession, touched: list[Job]
) -> dict[str, Any]:
    """Partitioned equivalent of ``_assign_dedup`` (prototype).

    Returns fetch statistics for evidence. Semantics: identical
    duplicate decision (0.85, C-3 conflict rules), identical node
    closure and conflict-free partition/persistence as production;
    only candidate generation is partitioned.
    """
    from jobindex.db.ingestion import (
        DEDUP_THRESHOLD,
        _job_normalized,
        _lock_dedup_companies,
        _partition_and_apply,
    )

    stats: dict[str, Any] = {"fetched_rows": 0, "fetch_rounds": 0, "tokens_covered": 0}
    jobs = [j for j in touched if j.status is not JobStatus.CLOSED]
    if not jobs:
        return stats
    await session.flush()
    companies = {j.company_normalized for j in jobs if j.company_normalized}
    if not companies:
        return stats
    await _lock_dedup_companies(session, companies)
    threshold = DEDUP_THRESHOLD

    normalized_by_id: dict[Any, NormalizedPosting] = {}
    tokens_by_id: dict[Any, frozenset[str]] = {}
    company_by_id: dict[Any, str] = {}
    cluster_of: dict[Any, Any] = {}
    members_of_cluster: dict[Any, set[Any]] = {}
    first_seen_by_id: dict[Any, Any] = {}
    order: list[Any] = []
    _token_cache: dict[str, frozenset[str]] = {}

    def _tokens(title: str) -> frozenset[str]:
        cached = _token_cache.get(title)
        if cached is None:
            cached = title_tokens(title)
            _token_cache[title] = cached
        return cached

    # Incremental signature index: rows register as they are
    # fetched; neighbour-cache entries for signatures sharing a
    # prefix bucket with a newly added signature are invalidated.
    sig_by_id: dict[Any, tuple[Any, ...]] = {}
    groups: dict[tuple[Any, ...], list[Any]] = {}
    sig_index: dict[tuple[str, str], set[tuple[Any, ...]]] = {}
    neighbour_cache: dict[tuple[Any, ...], frozenset[tuple[Any, ...]]] = {}

    def _signature_of(jid: Any) -> tuple[Any, ...]:
        n = normalized_by_id[jid]
        return (
            n.company_normalized,
            tokens_by_id[jid],
            n.country_code or None,
            n.employment_type,
            n.city_raw.casefold() if n.city_raw else None,
            n.remote_status,
        )

    def _register(jid: Any) -> None:
        sig = _signature_of(jid)
        sig_by_id[jid] = sig
        if sig not in groups:
            groups[sig] = []
            for tok in _prefix_of_tokens(tokens_by_id[jid], threshold):
                sig_index.setdefault((company_by_id[jid], tok), set()).add(sig)
        groups[sig].append(jid)

    def _invalidate_for(new_sigs: set[tuple[Any, ...]]) -> None:
        affected: set[tuple[Any, ...]] = set(new_sigs)
        for sig in new_sigs:
            rep = groups[sig][0]
            for tok in _prefix_of_tokens(tokens_by_id[rep], threshold):
                affected |= sig_index.get((company_by_id[rep], tok), set())
        for sig in affected:
            neighbour_cache.pop(sig, None)

    def _add_row(row: Any) -> None:
        if row.id in normalized_by_id:
            return
        normalized_by_id[row.id] = NormalizedPosting(
            title=row.title,
            company=row.company,
            company_normalized=row.company_normalized,
            city_raw=row.city_raw,
            region_raw=row.region_raw,
            country_code=row.country_code,
            location_raw=row.location_raw,
            remote_status=row.remote_status,
            employment_type=row.employment_type,
            salary_min=row.salary_min,
            salary_max=row.salary_max,
            salary_currency=row.salary_currency,
            salary_period=row.salary_period,
            salary_is_estimated=row.salary_is_estimated,
            posted_at=row.posted_at,
            description_text="",
        )
        tokens_by_id[row.id] = _tokens(row.title)
        company_by_id[row.id] = row.company_normalized
        first_seen_by_id[row.id] = row.first_seen_at
        cluster_of[row.id] = row.cluster_id
        if row.cluster_id is not None:
            members_of_cluster.setdefault(row.cluster_id, set()).add(row.id)
        order.append(row.id)
        _register(row.id)

    # Touched jobs join the maps directly (covers company-changed
    # rows missing from partition fetches, mirroring production).
    for job in jobs:
        if job.company_normalized and job.id not in normalized_by_id:
            normalized_by_id[job.id] = _job_normalized(job)
            tokens_by_id[job.id] = _tokens(job.title)
            company_by_id[job.id] = job.company_normalized
            first_seen_by_id[job.id] = job.first_seen_at
            cluster_of[job.id] = job.cluster_id
            if job.cluster_id is not None:
                members_of_cluster.setdefault(job.cluster_id, set()).add(job.id)
            order.append(job.id)
            _register(job.id)

    # --- Partition fetch closure (frontier-driven) -----------------
    # The frontier is the set of signatures reachable from touched
    # jobs via duplicate edges and cluster co-membership over the
    # fetched set. Each round fetches the partitions of frontier
    # signatures whose prefix tokens are not yet covered, plus
    # co-members of frontier clusters. A neighbour signature of a
    # frontier signature shares a prefix token with it, so once a
    # frontier signature's tokens are covered, its neighbour set
    # over the fetched set is complete. Fetched-but-unreached rows
    # never expand the frontier, so degenerate token chains in
    # unreached parts of the pool cannot cascade the fetch.
    def neighbour_sigs(sig: tuple[Any, ...]) -> frozenset[tuple[Any, ...]]:
        cached = neighbour_cache.get(sig)
        if cached is not None:
            return cached
        rep = groups[sig][0]
        rep_tokens = tokens_by_id[rep]
        result: set[tuple[Any, ...]] = set()
        if rep_tokens:
            candidate_sigs: set[tuple[Any, ...]] = set()
            for tok in _prefix_of_tokens(rep_tokens, threshold):
                candidate_sigs |= sig_index.get((company_by_id[rep], tok), set())
            size_a = len(rep_tokens)
            for csig in candidate_sigs:
                cid = groups[csig][0]
                if len(rep_tokens & tokens_by_id[cid]) * (1.0 + threshold) < (
                    threshold * (size_a + len(tokens_by_id[cid])) - 1e-9
                ):
                    continue
                if is_duplicate_with_tokens(
                    normalized_by_id[rep],
                    normalized_by_id[cid],
                    rep_tokens,
                    tokens_by_id[cid],
                    threshold=threshold,
                ):
                    result.add(csig)
        frozen = frozenset(result)
        neighbour_cache[sig] = frozen
        return frozen

    def _reached() -> tuple[set[tuple[Any, ...]], set[Any]]:
        """Signatures/clusters reachable from touched jobs (fetched set)."""
        reached_sigs: set[tuple[Any, ...]] = set()
        reached_clusters: set[Any] = set()
        stack = [j.id for j in jobs if j.company_normalized]
        seen: set[Any] = set()
        while stack:
            cur = stack.pop()
            if cur in seen or cur not in sig_by_id:
                continue
            seen.add(cur)
            sig = sig_by_id[cur]
            if sig not in reached_sigs:
                reached_sigs.add(sig)
                for nsig in neighbour_sigs(sig):
                    for mid in groups[nsig]:
                        if mid not in seen:
                            stack.append(mid)
            cid = cluster_of.get(cur)
            if cid is not None and cid not in reached_clusters:
                reached_clusters.add(cid)
                for mid in members_of_cluster.get(cid, ()):
                    if mid not in seen:
                        stack.append(mid)
        return reached_sigs, reached_clusters

    covered_tokens: set[str] = set()
    covered_clusters: set[Any] = set()
    # Bounds only widen as the frontier grows; a token fetched
    # under narrower bounds must be refetched when bounds widen,
    # otherwise a candidate whose count fits only the wider bound
    # would be missed (exactness).
    covered_bounds: tuple[int, int] | None = None
    while True:
        reached_sigs, reached_clusters = _reached()
        frontier_tokens: set[str] = set()
        frontier_sizes: set[int] = set()
        for sig in reached_sigs:
            rep = groups[sig][0]
            frontier_tokens.update(_prefix_of_tokens(tokens_by_id[rep], threshold))
            if tokens_by_id[rep]:
                frontier_sizes.add(len(tokens_by_id[rep]))
        bounds = _count_bounds(frontier_sizes, threshold) if frontier_sizes else None
        widened = bounds is not None and (
            covered_bounds is None
            or bounds[0] < covered_bounds[0]
            or bounds[1] > covered_bounds[1]
        )
        new_tokens = frontier_tokens - covered_tokens
        fetch_tokens = new_tokens | (covered_tokens if widened else set())
        new_clusters = reached_clusters - covered_clusters
        if not fetch_tokens and not new_clusters:
            break
        stats["fetch_rounds"] += 1
        new_sigs: set[tuple[Any, ...]] = set()
        if fetch_tokens:
            rows = await _fetch_rows(
                session,
                companies=companies,
                tokens=fetch_tokens,
                bounds=bounds,
                cluster_ids=None,
                exclude_ids=set(normalized_by_id),
            )
            for row in rows:
                _add_row(row)
                new_sigs.add(sig_by_id[row.id])
            covered_tokens |= fetch_tokens
            if bounds is not None:
                covered_bounds = (
                    bounds
                    if covered_bounds is None
                    else (min(bounds[0], covered_bounds[0]), max(bounds[1], covered_bounds[1]))
                )
        if new_clusters:
            rows = await _fetch_rows(
                session,
                companies=companies,
                tokens=None,
                bounds=None,
                cluster_ids=new_clusters,
                exclude_ids=set(normalized_by_id),
            )
            for row in rows:
                _add_row(row)
                new_sigs.add(sig_by_id[row.id])
            covered_clusters |= new_clusters
        if new_sigs:
            _invalidate_for(new_sigs)
    stats["fetched_rows"] = len(order)
    stats["tokens_covered"] = len(covered_tokens)

    # --- Node closure + conflict-free partition (B35 policy) -------
    # The fetched set is closed under duplicate neighbours and
    # cluster co-membership (fetch loop above), so the node set
    # computed here equals production's. Grouping/persistence are
    # the production `_partition_and_apply`: partitions generate
    # candidates only; B35 policy decides groups.
    nodes: set[Any] = {j.id for j in jobs if j.company_normalized}
    stack = list(nodes)
    expanded_sigs: set[tuple[Any, ...]] = set()
    expanded_clusters: set[Any] = set()
    while stack:
        cur = stack.pop()
        cur_sig = sig_by_id.get(cur)
        if cur_sig is not None and cur_sig not in expanded_sigs:
            expanded_sigs.add(cur_sig)
            for nsig in neighbour_sigs(cur_sig):
                for mid in groups[nsig]:
                    if mid not in nodes:
                        nodes.add(mid)
                        stack.append(mid)
        cid = cluster_of.get(cur)
        if cid is not None and cid not in expanded_clusters:
            expanded_clusters.add(cid)
            for mid in members_of_cluster.get(cid, ()):
                if mid not in nodes:
                    nodes.add(mid)
                    stack.append(mid)
    stats["nodes"] = len(nodes)
    if len(nodes) >= 2:
        await _partition_and_apply(
            session,
            nodes=nodes,
            order=order,
            normalized_by_id=normalized_by_id,
            sig_by_id=sig_by_id,
            neighbour_sigs=neighbour_sigs,
            first_seen_by_id=first_seen_by_id,
            expanded_clusters=expanded_clusters,
            members_of_cluster=members_of_cluster,
        )
    return stats


__all__ = ["assign_dedup_partitioned", "estimate_partition_rows", "prefix_tokens"]
