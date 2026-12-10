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
(B53) estimates the fetched-set size with
``estimate_frontier_closure`` — a token-co-occurrence fixpoint
that includes frontier expansion, replacing the B36 round-1
COUNT which ignored expansion (exceedances to 1.47x and one
22.8 s degenerate segment) — and prices it with the partitioned
reserve in ``staged.reserve_partitioned_s``. Mid-segment
revalidation (``node_cap``) blocks explicitly when the actual
node set or largest component exceeds the admission-derived
cap, before any partition writes.
"""
from __future__ import annotations

import math
import time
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


class PartitionedComponentTooLarge(Exception):
    """Mid-segment revalidation failure (B53): the fetched node set
    or its largest duplicate-connected component exceeds the
    admission-derived node cap. Raised after fetch closure, BEFORE
    any partition/persistence writes, so the caller can roll the
    segment back and record an explicit blocked state instead of
    partially applying an oversized component. Carries the fetch
    ``stats`` (incl. ``max_component_nodes`` and ``node_cap``)."""

    def __init__(self, stats: dict[str, Any]) -> None:
        self.stats = stats
        super().__init__(
            "partitioned component exceeds node cap: "
            f"nodes={stats.get('nodes')} "
            f"max_component_nodes={stats.get('max_component_nodes')} "
            f"node_cap={stats.get('node_cap')}"
        )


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


async def estimate_frontier_closure(
    session: AsyncSession,
    companies: set[str],
    seed_titles: list[tuple[str, str]],
    *,
    cap: int = 200_000,
    max_rounds: int = 8,
    threshold: float = 0.85,
    reserve_stop: tuple[float, float, float, float, float, float, int, int] | None = None,
) -> dict[str, Any]:
    """Estimate of the partitioned fetch closure (B53 part 2).

    Simulates the actual fetch closure at signature level: each
    round fetches rows matching the reached signatures' prefix
    tokens + token-count bounds (plus co-members of reached
    clusters), then expands the reached set only through
    duplicate neighbours (``is_duplicate_with_tokens``) and
    cluster co-membership — the same expansion the real fetch
    performs. ``est_fetched`` counts every distinct row fetched
    across rounds (bucket-mates included), mirroring
    ``fetched_rows``.

    Supersedes the part-1 token-co-occurrence fixpoint, which
    cascaded to most of the pool on realistic titles (common-word
    prefixes with >= 2-token prefixes connect the co-prefix
    graph; measured F=17,326-24,860 on a 25k diverse pool whose
    actual fetch is ~1-3k, blocking admission outright). Seed
    signatures carry unknown country/city/remote/employment, so
    neighbour expansion is a superset of the segment's actual
    expansion (conservative). Two truncations can make the
    estimate a lower bound, both backstopped by mid-segment
    node-cap revalidation: ``cap`` and ``max_rounds`` (a chain
    longer than the round cap; flagged ``stable`` False).

    ``seed_titles``: (title, company_normalized) per candidate
    segment posting. ``threshold`` must equal DEDUP_THRESHOLD.
    ``reserve_stop`` = (budget_s, base, per_segment, per_fetched,
    per_touched, per_pair, segment, touched): stop early once
    the partial reserve 1.25*(base + a*S + b*fetched + c*T +
    d*pairs_so_far) exceeds the budget — fetched and pairs only
    grow, so the candidate is certainly infeasible; the returned
    estimate is then a lower bound with ``stable`` False.
    Returns ``{est_fetched, est_nodes_upper, rounds, round_trips,
    cluster_rows_est, stable}``.
    """
    from jobindex.db.enums import EmploymentType, RemoteStatus, SalaryPeriod

    result: dict[str, Any] = {
        "est_fetched": 0,
        "est_nodes_upper": 0,
        "est_nodes": 0,
        "est_pairs": 0,
        "rounds": 0,
        "round_trips": 0,
        "cluster_rows_est": 0,
        "stable": True,
    }
    if not companies or not seed_titles:
        return result

    def _norm(title: str, company_norm: str, row: Any = None) -> NormalizedPosting:
        if row is None:
            return NormalizedPosting(
                title=title, company="", company_normalized=company_norm,
                city_raw=None, region_raw=None, country_code=None,
                location_raw=None, remote_status=RemoteStatus.UNKNOWN,
                employment_type=EmploymentType.UNKNOWN, salary_min=None,
                salary_max=None, salary_currency=None,
                salary_period=SalaryPeriod.UNKNOWN, salary_is_estimated=False,
                posted_at=None, description_text="",
            )
        return NormalizedPosting(
            title=row.title, company=row.company,
            company_normalized=row.company_normalized, city_raw=row.city_raw,
            region_raw=row.region_raw, country_code=row.country_code,
            location_raw=row.location_raw, remote_status=row.remote_status,
            employment_type=row.employment_type, salary_min=row.salary_min,
            salary_max=row.salary_max, salary_currency=row.salary_currency,
            salary_period=row.salary_period,
            salary_is_estimated=row.salary_is_estimated,
            posted_at=row.posted_at, description_text="",
        )

    # Signature state mirroring assign_dedup_partitioned.
    norm_by_id: dict[Any, NormalizedPosting] = {}
    tokens_by_id: dict[Any, frozenset[str]] = {}
    cluster_of: dict[Any, Any] = {}
    members_of_cluster: dict[Any, set[Any]] = {}
    sig_by_id: dict[Any, tuple[Any, ...]] = {}
    groups: dict[tuple[Any, ...], list[Any]] = {}
    sig_index: dict[tuple[str, str], set[tuple[Any, ...]]] = {}
    neighbour_cache: dict[tuple[Any, ...], frozenset[tuple[Any, ...]]] = {}
    token_cache: dict[str, frozenset[str]] = {}

    def _tokens(title: str) -> frozenset[str]:
        cached = token_cache.get(title)
        if cached is None:
            cached = title_tokens(title)
            token_cache[title] = cached
        return cached

    def _register(jid: Any) -> None:
        n = norm_by_id[jid]
        sig = (
            n.company_normalized, tokens_by_id[jid], n.country_code or None,
            n.employment_type, n.city_raw.casefold() if n.city_raw else None,
            n.remote_status,
        )
        sig_by_id[jid] = sig
        if sig not in groups:
            groups[sig] = []
            for tok in _prefix_of_tokens(tokens_by_id[jid], threshold):
                sig_index.setdefault((n.company_normalized, tok), set()).add(sig)
        groups[sig].append(jid)

    def _add(jid: Any, n: NormalizedPosting, cluster_id: Any) -> None:
        if jid in norm_by_id:
            return
        norm_by_id[jid] = n
        tokens_by_id[jid] = _tokens(n.title)
        cluster_of[jid] = cluster_id
        if cluster_id is not None:
            members_of_cluster.setdefault(cluster_id, set()).add(jid)
        _register(jid)

    seed_ids: list[Any] = []
    for i, (title, comp) in enumerate(seed_titles):
        if not comp:
            continue
        sid = ("seed", i)
        seed_ids.append(sid)
        _add(sid, _norm(title, comp), None)
    if not seed_ids:
        return result

    pairs_scored = 0

    def _reserve_exceeded() -> bool:
        if reserve_stop is None:
            return False
        budget_s, base, a, b, c, d, seg, tch = reserve_stop
        return 1.25 * (base + a * seg + b * fetched + c * tch + d * pairs_scored) > budget_s

    def neighbour_sigs(sig: tuple[Any, ...]) -> frozenset[tuple[Any, ...]]:
        nonlocal pairs_scored
        cached = neighbour_cache.get(sig)
        if cached is not None:
            return cached
        rep = groups[sig][0]
        rep_tokens = tokens_by_id[rep]
        out: set[tuple[Any, ...]] = set()
        if rep_tokens:
            candidates: set[tuple[Any, ...]] = set()
            for tok in _prefix_of_tokens(rep_tokens, threshold):
                candidates |= sig_index.get((norm_by_id[rep].company_normalized, tok), set())
            size_a = len(rep_tokens)
            for csig in candidates:
                cid = groups[csig][0]
                if len(rep_tokens & tokens_by_id[cid]) * (1.0 + threshold) < (
                    threshold * (size_a + len(tokens_by_id[cid])) - 1e-9
                ):
                    continue
                pairs_scored += 1
                if is_duplicate_with_tokens(
                    norm_by_id[rep], norm_by_id[cid], rep_tokens,
                    tokens_by_id[cid], threshold=threshold,
                ):
                    out.add(csig)
        frozen = frozenset(out)
        neighbour_cache[sig] = frozen
        return frozen

    def _reached() -> tuple[set[tuple[Any, ...]], set[Any]]:
        reached_sigs: set[tuple[Any, ...]] = set()
        reached_clusters: set[Any] = set()
        stack = list(seed_ids)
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
    covered_bounds: tuple[int, int] | None = None
    fetched = 0
    cluster_rows = 0
    stable = True
    for _round in range(max_rounds):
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
        result["rounds"] += 1
        new_sigs: set[tuple[Any, ...]] = set()
        if fetch_tokens:
            result["round_trips"] += 1
            rows = await _fetch_rows(
                session, companies=companies, tokens=fetch_tokens,
                bounds=bounds, cluster_ids=None,
                exclude_ids={j for j in norm_by_id if not isinstance(j, tuple)},
            )
            for row in rows:
                _add(row.id, _norm(row.title, row.company_normalized, row), row.cluster_id)
                new_sigs.add(sig_by_id[row.id])
                fetched += 1
                if fetched > cap or _reserve_exceeded():
                    break
            covered_tokens |= fetch_tokens
            if bounds is not None:
                covered_bounds = (
                    bounds if covered_bounds is None
                    else (min(bounds[0], covered_bounds[0]), max(bounds[1], covered_bounds[1]))
                )
        if new_clusters:
            result["round_trips"] += 1
            rows = await _fetch_rows(
                session, companies=companies, tokens=None, bounds=None,
                cluster_ids=new_clusters,
                exclude_ids={j for j in norm_by_id if not isinstance(j, tuple)},
            )
            for row in rows:
                _add(row.id, _norm(row.title, row.company_normalized, row), row.cluster_id)
                new_sigs.add(sig_by_id[row.id])
                fetched += 1
                cluster_rows += 1
                if fetched > cap or _reserve_exceeded():
                    break
            covered_clusters |= new_clusters
        # Invalidate neighbour cache entries touched by new sigs.
        affected: set[tuple[Any, ...]] = set(new_sigs)
        for sig in new_sigs:
            rep = groups[sig][0]
            for tok in _prefix_of_tokens(tokens_by_id[rep], threshold):
                affected |= sig_index.get((norm_by_id[rep].company_normalized, tok), set())
        for sig in affected:
            neighbour_cache.pop(sig, None)
        if fetched > cap or _reserve_exceeded():
            stable = False
            break
    else:
        stable = False
    # Reached node count from the final BFS (rows in reached
    # signatures plus reached-cluster co-members, seeds excluded):
    # the partition-cost driver the reserve prices via est_pairs.
    reached_sigs, reached_clusters = _reached()
    node_ids: set[Any] = set()
    for sig in reached_sigs:
        node_ids.update(groups[sig])
    for cid in reached_clusters:
        node_ids.update(members_of_cluster.get(cid, ()))
    result["est_fetched"] = fetched
    result["est_nodes_upper"] = fetched
    result["est_nodes"] = len([j for j in node_ids if not isinstance(j, tuple)])
    result["est_pairs"] = pairs_scored
    result["cluster_rows_est"] = cluster_rows
    result["stable"] = stable
    return result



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
    session: AsyncSession, touched: list[Job], *, node_cap: int | None = None
) -> dict[str, Any]:
    """Partitioned equivalent of ``_assign_dedup`` (prototype).

    Returns fetch statistics for evidence. Semantics: identical
    duplicate decision (0.85, C-3 conflict rules), identical node
    closure and conflict-free partition/persistence as production;
    only candidate generation is partitioned.

    ``node_cap`` (B53 mid-segment revalidation): when set, after
    fetch closure the node set and its largest duplicate-connected
    component are checked against the cap BEFORE any partition
    writes; exceeding it raises ``PartitionedComponentTooLarge``
    so the caller can roll back and block explicitly. ``None``
    (default) disables revalidation.

    Stats keys: ``fetched_rows``, ``fetch_rounds``, ``round_trips``
    (``_fetch_rows`` executions), ``fetch_s`` (fetch-closure wall
    time), ``partition_s`` (``_partition_and_apply`` wall time),
    ``tokens_covered``, ``nodes``, ``max_component_nodes``,
    ``pairs_scored`` (``is_duplicate_with_tokens`` calls), ``sigs``
    (distinct signatures materialized), ``node_cap``.
    """
    from jobindex.db.ingestion import (
        DEDUP_THRESHOLD,
        _job_normalized,
        _lock_dedup_companies,
        _partition_and_apply,
    )

    stats: dict[str, Any] = {
        "fetched_rows": 0,
        "fetch_rounds": 0,
        "round_trips": 0,
        "fetch_s": 0.0,
        "partition_s": 0.0,
        "tokens_covered": 0,
        "nodes": 0,
        "max_component_nodes": 0,
        "pairs_scored": 0,
        "sigs": 0,
        "node_cap": node_cap,
    }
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
    pairs_scored = 0

    def neighbour_sigs(sig: tuple[Any, ...]) -> frozenset[tuple[Any, ...]]:
        nonlocal pairs_scored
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
                pairs_scored += 1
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
    fetch_started = time.perf_counter()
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
            stats["round_trips"] += 1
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
            stats["round_trips"] += 1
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
    stats["fetch_s"] = time.perf_counter() - fetch_started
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
    # Largest duplicate-connected component within the node set
    # (B53 instrumentation + revalidation input): BFS over the
    # signature-neighbour graph plus cluster co-membership.
    max_component = 0
    unvisited = set(nodes)
    while unvisited:
        start = unvisited.pop()
        component = {start}
        comp_stack = [start]
        while comp_stack:
            cur = comp_stack.pop()
            neighbours: set[Any] = set()
            cur_sig = sig_by_id.get(cur)
            if cur_sig is not None:
                for nsig in neighbour_sigs(cur_sig):
                    neighbours.update(groups[nsig])
            cid = cluster_of.get(cur)
            if cid is not None:
                neighbours.update(members_of_cluster.get(cid, ()))
            for mid in neighbours:
                if mid in unvisited:
                    unvisited.discard(mid)
                    component.add(mid)
                    comp_stack.append(mid)
        max_component = max(max_component, len(component))
    stats["max_component_nodes"] = max_component
    stats["pairs_scored"] = pairs_scored
    stats["sigs"] = len(groups)
    # B53 mid-segment revalidation: an oversized node set/component
    # must block explicitly, never partially apply.
    if node_cap is not None and (len(nodes) > node_cap or max_component > node_cap):
        raise PartitionedComponentTooLarge(stats)
    if len(nodes) >= 2:
        partition_started = time.perf_counter()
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
        stats["partition_s"] = time.perf_counter() - partition_started
        stats["pairs_scored"] = pairs_scored
    return stats


__all__ = [
    "PartitionedComponentTooLarge",
    "assign_dedup_partitioned",
    "estimate_frontier_closure",
    "estimate_partition_rows",
    "prefix_tokens",
]
