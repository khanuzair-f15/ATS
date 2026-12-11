"""Generic, platform-agnostic ingestion (Phase H C-4).

One engine persists any connector's listing: per-posting validation
(WS2 D2 — a bad posting is rejected and counted, never fatal to the
board), normalization via the C-2 contract, Job/JobOccurrence upserts,
dedup assignment via the C-3 contract, and lifecycle transitions
(stale/close) under the C-4 completeness and mass-closure rules.
Greenhouse keeps its existing module untouched; ``ingest_dispatch``
routes greenhouse sources to that path and everything else here.

Normalization and dedup decisions come from the C-2/C-3 contract
packages (``jobindex.normalize`` / ``jobindex.dedup``); this module
owns only the DB-facing helpers (validation, upserts, cluster
assignment, lifecycle transitions).

Transaction ownership: callers own the transaction and commit. Ingestion
runs in three phases — fetch (listing pages), detail (optional
enrichment), persist — and only the persist phase touches the
database, so no transaction or row lock is held across upstream HTTP
waits (PERF-2026-12-07-02). The persist phase is one transaction
segment: row locks are taken at ``load_existing`` and held to the
caller's commit. The whole run is bounded by a monotonic deadline;
optional detail work stops at the deadline minus a persistence
reserve, while an incomplete mandatory listing is never reported
complete (it resumes via ``next_cursor``).
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import attributes as orm_attributes

from jobindex.connectors.base import Connector, RawPosting, Tenant, closure_eligible
from jobindex.connectors.context import (
    DETAIL_REQUEST_ALLOWANCE_S,
    DeadlineExceeded,
    DetailCounters,
    classify_error,
    derive_detail_budget,
    parse_retry_after,
    persistence_reserve_s,
)
from jobindex.db.enums import (
    ClosureEvidence,
    ErrorClass,
    FetchOutcome,
    JobStatus,
    TenantStatus,
    VerificationStatus,
)
from jobindex.db.models import ChangeEvent, FetchRun, Job, JobCluster, JobOccurrence, Source
from jobindex.db.retention import (
    AdmissionContext,
    AdmissionFencedError,
    AdmissionPlan,
    apply_tombstone_repost,
    expire_deferred_for_complete_listing,
    lock_rejoin_clusters,
    lookup_tombstones,
    record_deferred_posting,
    reserve_admission,
    true_up_reservation,
    validate_persist_claim,
)
from jobindex.db.url_policies import platform_url_policy, resolve_url_policy
from jobindex.db.url_security import (
    SourceUrlPolicy,
    validate_application_urls,
    validate_source_url,
)
from jobindex.dedup import (
    CanonicalCandidate,
    choose_canonical,
    is_duplicate_with_tokens,
    partition_conflict_free,
    title_tokens,
)
from jobindex.normalize import NormalizedPosting, normalize_posting
from jobindex.skills.worker import (
    ExtractionCounters,
    extract_occurrences,
    is_singleton_self_canonical,
    load_runtime,
    recompute_jobs,
)

DEDUP_VERSION = "phase-h-v2-conflict-free"
DEFAULT_DETAIL_BUDGET = 20

# ---------------------------------------------------------------------------
# Validation (per-posting rejection, WS2 D2)
# ---------------------------------------------------------------------------


def _json_safe(value: object) -> bool:
    try:
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
        encoded.encode("utf-8")
    except (TypeError, ValueError, OverflowError):
        return False
    return "\x00" not in encoded


# Sentinel distinguishing "resolve the platform policy here" (legacy
# callers/tests) from "the caller resolved a policy for this source"
# (possibly None = fail closed) — DEP-D-2026-12-08-01.
_POLICY_UNSET: Any = object()


def validate_posting(
    posting: RawPosting,
    platform_key: str,
    policy: SourceUrlPolicy | None = _POLICY_UNSET,
) -> tuple[RawPosting | None, str | None]:
    """Validate one posting generically.

    Returns ``(posting, None)`` when acceptable (apply URLs filtered to
    policy-safe ones) or ``(None, reason)`` when the posting is rejected.
    Rejection is per-posting: it never fails the listing (WS2 D2).

    ``policy`` carries the per-source policy resolved once per ingest
    (``resolve_url_policy``); when omitted, the platform-only policy is
    resolved here, preserving legacy behaviour byte-for-byte.
    """
    if not isinstance(posting.external_id, str) or not posting.external_id.strip():
        return None, "missing_external_id"
    if not posting.title or not posting.title.strip():
        return None, "missing_title"
    if policy is _POLICY_UNSET:
        policy = platform_url_policy(platform_key)
    if policy is None:
        return None, "no_url_policy"
    if validate_source_url(posting.source_url, policy=policy) is None:
        return None, "invalid_source_url"
    if not _json_safe([posting.raw, posting.title, posting.description_html]):
        return None, "unsafe_payload"
    safe_apply = validate_application_urls(list(posting.apply_urls), policy=policy)
    if tuple(safe_apply) != tuple(posting.apply_urls):
        posting = replace(posting, apply_urls=tuple(safe_apply))
    return posting, None


# ---------------------------------------------------------------------------
# Ingestion result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IngestionResult:
    fetch_run_id: Any
    outcome: FetchOutcome
    listing_complete: bool
    jobs_found: int
    jobs_new: int
    jobs_updated: int
    jobs_unchanged: int
    jobs_rejected: int
    jobs_stale: int
    jobs_closed: int
    pages_fetched: int
    pages_expected: int | None
    next_cursor: str | None
    seen_external_ids: frozenset[str]
    error_class: ErrorClass
    error_detail: str | None
    http_status: int | None
    retry_after_seconds: float | None = None
    closures_deferred: int = 0
    detail_fetches: int = 0
    # Optional-detail accounting (PERF-2026-12-07-03); detail_fetches
    # remains as the attempted count for compatibility.
    detail_attempted: int = 0
    detail_succeeded: int = 0
    detail_failed: int = 0
    detail_skipped: int = 0
    detail_deadline_deferred: int = 0
    # Track E Phase 3 admission/deferred accounting (S-1/S-4).
    admission_deferred: int = 0
    deferred_admitted: int = 0
    deferred_expired: int = 0
    # E-R02: denied identities beyond the deferred record cap,
    # accounted as explicit overflow (no tombstone row written).
    deferred_overflow: int = 0
    accounting_stale: bool = False
    admission_reservation_id: int | None = None
    admission_persist_duration_ms: float | None = None
    admission_plan: AdmissionPlan | None = None
    # Gate 3c skill-extraction accounting (shared hook after
    # normalization; defaults keep pre-3c constructions valid).
    skill_extracted: int = 0
    skill_none_recognized: int = 0
    skill_skipped_current: int = 0
    skill_deferred: int = 0
    skill_fenced: int = 0
    skill_recomputed: int = 0

    @property
    def resumable(self) -> bool:
        return self.next_cursor is not None and not self.listing_complete


@dataclass
class _Counters:
    found: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: int = 0
    stale: int = 0
    closed: int = 0
    closures_deferred: int = 0
    detail_fetches: int = 0
    admission_deferred: int = 0
    deferred_admitted: int = 0
    deferred_expired: int = 0
    deferred_overflow: int = 0


def _audit_value(value: str | None) -> str | None:
    if value is not None and len(value.encode()) > 512:
        return "sha256:" + hashlib.sha256(value.encode()).hexdigest()
    return value


def _audit_text(value: object) -> str | None:
    # Mirrors greenhouse_ingestion._audit_text so both persist paths
    # render normalized-field audit values identically (E-R11).
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


# Job columns fed by normalization, in audit order (E-R11: the generic
# path previously updated these silently while the Greenhouse path
# emitted per-field change_events; both paths now emit identically).
_NORMALIZED_AUDIT_FIELDS = (
    "company_normalized",
    "city_raw",
    "region_raw",
    "country_code",
    "remote_status",
    "employment_type",
    "salary_min",
    "salary_max",
    "salary_currency",
    "salary_period",
    "salary_is_estimated",
)


class _IdRef(Protocol):
    id: UUID


def _event(
    pending: list[ChangeEvent],
    run: FetchRun,
    job: _IdRef,
    occurrence: _IdRef,
    field_name: str,
    before: str | None,
    after: str | None,
) -> None:
    # Collected, not added: ChangeEvent has no ORM relationship to Job,
    # so the unit of work cannot order its INSERT after a fresh Job's.
    # Callers flush jobs/occurrences first, then add the pending events.
    pending.append(
        ChangeEvent(
            job_id=job.id,
            occurrence_id=occurrence.id,
            fetch_run_id=run.id,
            field=field_name,
            old_value=_audit_value(before),
            new_value=_audit_value(after),
        )
    )


def _content_hash(n: NormalizedPosting, posting: RawPosting) -> bytes:
    payload = {
        "title": n.title,
        "company": n.company,
        "company_normalized": n.company_normalized,
        "city_raw": n.city_raw,
        "region_raw": n.region_raw,
        "country_code": n.country_code,
        "location_raw": n.location_raw,
        "remote_status": str(n.remote_status),
        "employment_type": str(n.employment_type),
        "salary_min": str(n.salary_min) if n.salary_min is not None else None,
        "salary_max": str(n.salary_max) if n.salary_max is not None else None,
        "salary_currency": n.salary_currency,
        "salary_period": str(n.salary_period),
        "salary_is_estimated": n.salary_is_estimated,
        "posted_at": n.posted_at.isoformat() if n.posted_at else None,
        "description_text": n.description_text,
        "source_url": posting.source_url,
        "apply_urls": list(posting.apply_urls),
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).digest()


# ---------------------------------------------------------------------------
# Dedup assignment (C-3 DB-facing helper)
# ---------------------------------------------------------------------------


def _job_normalized(job: Job) -> NormalizedPosting:
    return NormalizedPosting(
        title=job.title,
        company=job.company,
        company_normalized=job.company_normalized,
        city_raw=job.city_raw,
        region_raw=job.region_raw,
        country_code=job.country_code,
        location_raw=job.location_raw,
        remote_status=job.remote_status,
        employment_type=job.employment_type,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        salary_period=job.salary_period,
        salary_is_estimated=job.salary_is_estimated,
        posted_at=job.posted_at,
        description_text="",
    )


DEDUP_THRESHOLD = 0.85


async def _lock_dedup_companies(session: AsyncSession, companies: Any) -> None:
    """Serialize dedup per company for this transaction (B29).

    Concurrent cross-source ingestions compute duplicate components
    from disjoint snapshots and can leave permanently split
    clusters (identical refreshes touch nothing, so nothing ever
    re-bridges them). A transaction-scoped advisory lock per
    company, taken before the pool snapshot, makes the second
    ingestion's dedup observe the first's committed jobs and
    bridge. Lock order: claim/share locks, then this advisory
    (companies sorted), then job rows, then cluster rows — persist
    paths acquire it before load_existing so no cycle can form
    with job row locks. Re-acquiring in the same transaction (the
    _assign_dedup call below) is immediate.
    """
    for company in sorted({c for c in companies if c}):
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"dedup:{company}"},
        )


async def _apply_partition(session: AsyncSession, id_groups: list[list[Any]]) -> None:
    """Persist a conflict-free partition of dedup nodes (C-3 amendment).

    Groups of >=2 members become one cluster each; singleton groups
    are detached from any cluster. Existing clusters are reconciled:
    a pre-amendment cluster whose members land in different groups
    is split, members moving to their group's survivor cluster (the
    canonical winner's cluster when unclaimed, else the lowest-id
    unclaimed involved cluster, else a new cluster); involved
    clusters left empty are deleted. Lock order follows the merged
    Gate C order (job rows by id, then job_cluster rows by id), and
    membership is read from the locked rows so a concurrent union
    cannot leave a co-member behind (B29). Canonical ownership per
    group follows `choose_canonical` over the group's members.
    """
    from sqlalchemy import delete as sa_delete
    from sqlalchemy import update as sa_update
    from sqlalchemy.orm import attributes as orm_attributes

    all_ids = [jid for g in id_groups for jid in g]
    locked: dict[Any, Job] = {}
    cluster_ids: set[Any] = set()
    pending_ids: set[Any] = set(all_ids)
    while pending_ids:
        rows = list(
            await session.scalars(
                select(Job)
                .where(Job.id.in_(pending_ids))
                .order_by(Job.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        for row in rows:
            locked[row.id] = row
        new_clusters = {
            row.cluster_id
            for row in locked.values()
            if row.cluster_id is not None and row.cluster_id not in cluster_ids
        }
        cluster_ids |= new_clusters
        pending_ids = set()
        if new_clusters:
            co_member_ids = set(
                await session.scalars(select(Job.id).where(Job.cluster_id.in_(new_clusters)))
            )
            # Co-members outside the partition keep their cluster
            # only if the cluster survives for their group; pull
            # them in as singleton-detach candidates is wrong (they
            # were in the node closure), so any co-member not in
            # all_ids is a concurrent addition: lock it and treat
            # it as its own singleton group below.
            pending_ids = co_member_ids - locked.keys()
    all_id_set = set(all_ids)
    extra_singletons = [jid for jid in locked if jid not in all_id_set]
    groups = [list(g) for g in id_groups] + [[jid] for jid in extra_singletons]
    clusters: list[JobCluster] = []
    if cluster_ids:
        clusters = list(
            await session.scalars(
                select(JobCluster)
                .where(JobCluster.id.in_(cluster_ids))
                .order_by(JobCluster.id)
                .with_for_update()
            )
        )
    cluster_by_id = {c.id: c for c in clusters}
    live_ids = set(
        await session.scalars(
            select(JobOccurrence.job_id).where(
                JobOccurrence.job_id.in_([m.id for m in locked.values()]),
                JobOccurrence.is_live.is_(True),
            )
        )
    )
    # Plan first, then write: canonical flags are cleared for every
    # involved job before any new canonical is set, so the
    # one-canonical-per-cluster unique index never sees the old
    # canonical (possibly a split-off singleton) alongside the new.
    plans: list[tuple[list[Job], Job, Any]] = []
    claimed: set[Any] = set()
    deferred_clusters: list[JobCluster] = []
    for group in groups:
        members = [locked[jid] for jid in group if jid in locked]
        if len(members) < 2:
            continue
        cand_objs = [
            CanonicalCandidate(
                id=m.id,
                is_live=m.id in live_ids,
                first_seen_at=m.first_seen_at,
                description_text="x" if m.description_hash else "",
            )
            for m in members
        ]
        canonical = members[choose_canonical(cand_objs)]
        involved = sorted(
            {m.cluster_id for m in members if m.cluster_id is not None},
            key=str,
        )
        survivor_id = canonical.cluster_id
        if survivor_id is None or survivor_id in claimed:
            survivor_id = next((cid for cid in involved if cid not in claimed), None)
        if survivor_id is None:
            # The new cluster's canonical may still be the
            # canonical_job_id of an involved cluster claimed by an
            # earlier plan (e.g. a forged pre-amendment cluster whose
            # canonical lands in a later group): inserting now would
            # violate the unique canonical pointer before the write
            # phase repoints that survivor. Repoint it to its planned
            # canonical first (B54 convergence defect).
            for cid in involved:
                holder = cluster_by_id.get(cid)
                if holder is not None and holder.canonical_job_id == canonical.id:
                    planned = next(
                        (c.id for _, c, s in plans if s == cid), None
                    )
                    if planned is not None and planned != canonical.id:
                        await session.execute(
                            sa_update(JobCluster)
                            .where(JobCluster.id == cid)
                            .values(canonical_job_id=planned)
                            .execution_options(synchronize_session=False)
                        )
                        orm_attributes.set_committed_value(
                            holder, "canonical_job_id", planned
                        )
                    break
            # If the canonical is still a current pointer (the
            # planned canonical itself was taken — B53 bench
            # finding), insert with a placeholder canonical or
            # defer the insert to the write phase.
            taken = {c.canonical_job_id for c in cluster_by_id.values()}
            placeholder = None
            if canonical.id in taken:
                # Singleton-group jobs never become canonicals, so
                # they are safe placeholders; then this group's
                # members (a member is canonical only of this group).
                placeholder = next(
                    (
                        jid
                        for g in groups
                        if len(g) < 2
                        for jid in g
                        if jid not in taken
                    ),
                    next((m.id for m in members if m.id not in taken), None),
                )
            cluster = JobCluster(
                id=uuid4(),
                canonical_job_id=placeholder if placeholder is not None else canonical.id,
                dedup_version=DEDUP_VERSION,
            )
            if canonical.id not in taken or placeholder is not None:
                session.add(cluster)
                await session.flush()
            else:
                # No safe placeholder: defer the insert until the
                # write phase has reassigned survivor canonicals.
                deferred_clusters.append(cluster)
            survivor_id = cluster.id
            cluster_by_id[survivor_id] = cluster
        claimed.add(survivor_id)
        plans.append((members, canonical, survivor_id))
    # Clear every current canonical flag among locked jobs before
    # the write phase sets the new ones. Exempting new canonicals
    # (the previous optimization) breaks when a new canonical still
    # sits in a cluster an earlier plan writes first: that plan's
    # canonical-True update then collides with the not-yet-moved
    # canonical under job_one_canonical_per_cluster (B54). The
    # cleared set is bounded by the involved clusters' canonicals,
    # and every planned canonical is re-set in its plan's write.
    # Skip-unchanged (E-R01 integrated write amplification): a
    # planned canonical already canonical in its survivor cluster
    # needs no clear/move/set cycle; no other plan writes that
    # cluster's canonical (survivors are claimed uniquely), so the
    # B54 collision the clear pass prevents cannot involve it.
    staying_canonicals = {
        canonical.id
        for members, canonical, survivor_id in plans
        if canonical.is_canonical and canonical.cluster_id == survivor_id
    }
    clear_ids = [
        m.id for m in locked.values() if m.is_canonical and m.id not in staying_canonicals
    ]
    if clear_ids:
        await session.execute(
            sa_update(Job)
            .where(Job.id.in_(clear_ids))
            .values(is_canonical=False)
            .execution_options(synchronize_session=False)
        )
        for jid in clear_ids:
            orm_attributes.set_committed_value(locked[jid], "is_canonical", False)
    if deferred_clusters:
        # Survivor canonical reassignments first (claim order frees
        # each canonical_job_id before the plan that needs it),
        # then insert deferred clusters with their real canonicals.
        for _members, canonical, survivor_id in plans:
            if survivor_id in cluster_ids:
                await session.execute(
                    sa_update(JobCluster)
                    .where(JobCluster.id == survivor_id)
                    .values(canonical_job_id=canonical.id, dedup_version=DEDUP_VERSION)
                    .execution_options(synchronize_session=False)
                )
        for cluster in deferred_clusters:
            session.add(cluster)
        await session.flush()
    planned_ids = {m.id for members, _, _ in plans for m in members}
    for member in locked.values():
        if member.id not in planned_ids and member.cluster_id is not None:
            await session.execute(
                sa_update(Job)
                .where(Job.id == member.id)
                .values(
                    cluster_id=None,
                    merged_into_job_id=None,
                )
                .execution_options(synchronize_session=False)
            )
            orm_attributes.set_committed_value(member, "cluster_id", None)
            orm_attributes.set_committed_value(member, "merged_into_job_id", None)
    # Two passes: move every planned member to its survivor
    # cluster (canonical flags off) before setting any new
    # canonical, so a split-off old canonical still sitting in a
    # survivor cluster cannot collide with that cluster's new
    # canonical under job_one_canonical_per_cluster (B53 bench
    # finding; the clear_ids pass above only clears canonicals
    # that do not become canonical again in another cluster).
    for members, canonical, survivor_id in plans:
        # Only members whose planned state differs are written;
        # unchanged members produce no row version (E-R01).
        member_ids_all = [
            m.id
            for m in members
            if m.id != canonical.id
            and (
                m.cluster_id != survivor_id
                or m.merged_into_job_id != canonical.id
                or m.is_canonical
            )
        ]
        if member_ids_all:
            await session.execute(
                sa_update(Job)
                .where(Job.id.in_(member_ids_all))
                .values(
                    cluster_id=survivor_id,
                    is_canonical=False,
                    merged_into_job_id=canonical.id,
                )
                .execution_options(synchronize_session=False)
            )
        # The canonical itself moves clusters only when its current
        # cluster differs; the canonical flag is set in pass two.
        if canonical.cluster_id != survivor_id:
            await session.execute(
                sa_update(Job)
                .where(Job.id == canonical.id)
                .values(
                    cluster_id=survivor_id,
                    is_canonical=False,
                    merged_into_job_id=canonical.id,
                )
                .execution_options(synchronize_session=False)
            )
    for members, canonical, survivor_id in plans:
        if canonical.id not in staying_canonicals:
            await session.execute(
                sa_update(Job)
                .where(Job.id == canonical.id)
                .values(is_canonical=True, merged_into_job_id=None)
                .execution_options(synchronize_session=False)
            )
        survivor_row = cluster_by_id.get(survivor_id)
        if survivor_row is None or (
            survivor_row.canonical_job_id != canonical.id
            or survivor_row.dedup_version != DEDUP_VERSION
        ):
            await session.execute(
                sa_update(JobCluster)
                .where(JobCluster.id == survivor_id)
                .values(canonical_job_id=canonical.id, dedup_version=DEDUP_VERSION)
                .execution_options(synchronize_session=False)
            )
        for member in members:
            orm_attributes.set_committed_value(member, "cluster_id", survivor_id)
            orm_attributes.set_committed_value(member, "is_canonical", member.id == canonical.id)
            orm_attributes.set_committed_value(
                member,
                "merged_into_job_id",
                None if member.id == canonical.id else canonical.id,
            )
        survivor_row = cluster_by_id.get(survivor_id)
        if survivor_row is not None:
            orm_attributes.set_committed_value(survivor_row, "canonical_job_id", canonical.id)
            orm_attributes.set_committed_value(survivor_row, "dedup_version", DEDUP_VERSION)
    empty_ids = [cid for cid in cluster_ids if cid not in claimed]
    if empty_ids:
        await session.execute(
            sa_delete(JobCluster)
            .where(JobCluster.id.in_(empty_ids))
            .execution_options(synchronize_session=False)
        )
        for cid in empty_ids:
            cluster_row = cluster_by_id.get(cid)
            if cluster_row is not None:
                session.expunge(cluster_row)


async def _partition_and_apply(
    session: AsyncSession,
    *,
    nodes: set[Any],
    order: list[Any],
    normalized_by_id: dict[Any, NormalizedPosting],
    sig_by_id: dict[Any, tuple[Any, ...]],
    neighbour_sigs: Any,
    first_seen_by_id: dict[Any, Any],
    expanded_clusters: set[Any],
    members_of_cluster: dict[Any, set[Any]],
) -> None:
    """Partition a closed dedup node set conflict-free and persist it.

    Shared by the production V3fix path and the B36 partitioned
    prototype: candidate generation differs, but grouping policy
    (C-3 amendment) and persistence are identical. Deterministic
    and ingestion-order independent; unknown-attribute bridges
    attach to at most one conflict-free side and never merge
    conflicting components. See `dedup.partition_conflict_free`
    for the policy.
    """
    node_ids = [jid for jid in order if jid in nodes]
    sig_index_of: dict[tuple[Any, ...], int] = {}
    sig_of: list[int] = []
    for jid in node_ids:
        sig = sig_by_id[jid]
        sig_of.append(sig_index_of.setdefault(sig, len(sig_index_of)))
    sig_neighbours: dict[int, frozenset[int]] = {}
    for sig, idx in sig_index_of.items():
        sig_neighbours[idx] = frozenset(
            sig_index_of[nsig] for nsig in neighbour_sigs(sig) if nsig in sig_index_of
        )
    order_keys = [
        (
            first_seen_by_id[jid].isoformat()
            if first_seen_by_id.get(jid) is not None
            else "\uffff",
            str(jid),
        )
        for jid in node_ids
    ]
    # Co-membership edges (weaker than duplicate edges): signatures
    # sharing an existing cluster, for steal-case union preservation
    # without keeping conflicting clusters together.
    co_neighbours: dict[int, set[int]] = {}
    for cid in expanded_clusters:
        member_sigs = {
            sig_index_of[sig_by_id[mid]] for mid in members_of_cluster.get(cid, ()) if mid in nodes
        }
        for s in member_sigs:
            co_neighbours.setdefault(s, set()).update(member_sigs - {s})
    index_groups = partition_conflict_free(
        [normalized_by_id[jid] for jid in node_ids],
        sig_of,
        sig_neighbours,
        order_keys,
        co_neighbours={s: frozenset(v) for s, v in co_neighbours.items()},
    )
    id_groups = [[node_ids[i] for i in g] for g in index_groups]
    await _apply_partition(session, id_groups)


async def _assign_dedup(
    session: AsyncSession,
    touched: list[Job],
    *,
    partitioned: bool = False,
    node_cap: int | None = None,
) -> dict[str, Any] | None:
    """Cluster touched jobs with existing duplicates; never delete occurrences.

    V3fix (OP-A): the same-company candidate pool is fetched once
    per call (column-light), each title is tokenized once, and an
    in-call inverted token index restricts scoring to candidates
    that can reach the Jaccard threshold. The node set is the
    closure of the touched jobs under duplicate edges and existing
    cluster co-membership. C-3 amendment (2026-12-09): nodes are
    partitioned into conflict-free, duplicate-connected groups by
    `dedup.partition_conflict_free` — no group contains a known
    hard-attribute conflict, unknown-attribute bridges attach to
    at most one conflict-free side, and pre-amendment clusters
    containing conflicts are split. The 0.85 duplicate decision
    itself is unchanged; sub-threshold pairs never link.

    ``partitioned=True`` selects the B36 prototype path
    (feature-flagged, not default): exact signature-partitioned
    candidate generation closes the same node set across
    partitions, then feeds it into the same conflict-free
    partition and `_apply_partition` persistence as production.
    ``node_cap`` (partitioned path only, B53) enables mid-segment
    revalidation: an oversized node set/component raises
    ``PartitionedComponentTooLarge`` before any writes.
    """
    if partitioned:
        from jobindex.db.dedup_partitioned import assign_dedup_partitioned

        return await assign_dedup_partitioned(session, touched, node_cap=node_cap)
    # Default V3fix path: the same-company candidate pool is
    # fetched once per call (column-light), each title tokenized
    # once, an in-call inverted token index restricts scoring to
    # candidates that can reach the Jaccard threshold, and each
    # touched job's whole duplicate component is unioned.
    jobs = [j for j in touched if j.status is not JobStatus.CLOSED]
    if not jobs:
        return None
    await session.flush()
    companies = {j.company_normalized for j in jobs if j.company_normalized}
    if not companies:
        return None
    await _lock_dedup_companies(session, companies)
    rows = (
        await session.execute(
            select(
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
            .where(
                Job.company_normalized.in_(companies),
                Job.status != JobStatus.CLOSED,
            )
            .order_by(Job.first_seen_at, Job.id)
        )
    ).all()
    normalized_by_id: dict[Any, NormalizedPosting] = {}
    tokens_by_id: dict[Any, frozenset[str]] = {}
    # Tokenize once per distinct title (B29: duplicate-dense pools
    # repeat titles thousands of times).
    _token_cache: dict[str, frozenset[str]] = {}

    def _tokens(title: str) -> frozenset[str]:
        cached = _token_cache.get(title)
        if cached is None:
            cached = title_tokens(title)
            _token_cache[title] = cached
        return cached

    order: list[Any] = []
    company_by_id: dict[Any, str] = {}
    cluster_of: dict[Any, Any] = {}
    members_of_cluster: dict[Any, set[Any]] = {}
    for row in rows:
        n = NormalizedPosting(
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
        normalized_by_id[row.id] = n
        tokens_by_id[row.id] = _tokens(row.title)
        company_by_id[row.id] = row.company_normalized
        cluster_of[row.id] = row.cluster_id
        if row.cluster_id is not None:
            members_of_cluster.setdefault(row.cluster_id, set()).add(row.id)
        order.append(row.id)
    # Defensive: a touched job missing from the pool rows (e.g. its
    # company changed in this transaction) still joins the pool maps
    # so component expansion treats it uniformly.
    for job in jobs:
        if job.company_normalized and job.id not in normalized_by_id:
            normalized_by_id[job.id] = _job_normalized(job)
            tokens_by_id[job.id] = _tokens(job.title)
            company_by_id[job.id] = job.company_normalized
            cluster_of[job.id] = job.cluster_id
            if job.cluster_id is not None:
                members_of_cluster.setdefault(job.cluster_id, set()).add(job.id)
            order.append(job.id)
    threshold = DEDUP_THRESHOLD
    # Prefix-filtered inverted index (exact set-similarity join):
    # Jaccard >= t implies |A&B| >= ceil(t*max(|A|,|B|)), so prefixes
    # of length |X| - ceil(t*|X|) + 1 (rarest tokens first) of any
    # matching pair must intersect. Indexing only prefixes keeps
    # common tokens ("engineer") out of the hot path without losing
    # any candidate that can reach the threshold.
    frequency: dict[str, int] = {}
    for toks in tokens_by_id.values():
        for tok in toks:
            frequency[tok] = frequency.get(tok, 0) + 1

    def prefix(toks: frozenset[str]) -> list[str]:
        if not toks:
            return []
        ordered = sorted(toks, key=lambda tok: (frequency.get(tok, 0), tok))
        keep = len(toks) - math.ceil(threshold * len(toks)) + 1
        return ordered[: max(1, keep)]

    # Duplicate decisions depend only on (company, tokens, country,
    # employment, city, remote), so pool members sharing that
    # signature share one neighbour set. Grouping by signature keeps
    # duplicate-dense pools linear instead of quadratic: neighbour
    # signatures are scored once per signature, then expanded by
    # group. The decision itself is unchanged.
    def signature(jid: Any) -> tuple[Any, ...]:
        n = normalized_by_id[jid]
        return (
            n.company_normalized,
            tokens_by_id[jid],
            n.country_code or None,
            n.employment_type,
            n.city_raw.casefold() if n.city_raw else None,
            n.remote_status,
        )

    sig_by_id = {jid: signature(jid) for jid in order}
    groups: dict[tuple[Any, ...], list[Any]] = {}
    for jid in order:
        groups.setdefault(sig_by_id[jid], []).append(jid)

    # Prefix index over SIGNATURES, not jobs (B29): probing returns
    # candidate signatures directly, so candidate collection stays
    # proportional to distinct signatures even when one title
    # dominates the pool (per-job lists held 5,000 ids per token).
    sig_index: dict[tuple[str, str], set[tuple[Any, ...]]] = {}
    for gsig, members_ in groups.items():
        rep = members_[0]
        for tok in prefix(tokens_by_id[rep]):
            sig_index.setdefault((company_by_id[rep], tok), set()).add(gsig)

    neighbour_sigs_cache: dict[tuple[Any, ...], frozenset[tuple[Any, ...]]] = {}

    def neighbour_sigs(sig: tuple[Any, ...]) -> frozenset[tuple[Any, ...]]:
        """Signatures duplicate-linked to ``sig`` (exact, via the index)."""
        cached = neighbour_sigs_cache.get(sig)
        if cached is not None:
            return cached
        rep = groups[sig][0]
        rep_tokens = tokens_by_id[rep]
        result: set[tuple[Any, ...]] = set()
        if rep_tokens:  # empty tokens: similarity 0 against everyone
            # Prefix-filter theorem: a matching pair's prefixes
            # intersect, so probing the signature index with the
            # rep's prefix tokens only (not every token) finds every
            # candidate signature that can reach the threshold
            # (B29 adversarial timing: per-job probing/scoring made
            # variant-dense pools quadratic despite grouping).
            candidate_sigs: set[tuple[Any, ...]] = set()
            for tok in prefix(rep_tokens):
                candidate_sigs |= sig_index.get((company_by_id[rep], tok), set())
            # Exact bound: Jaccard >= t requires
            # shared*(1+t) >= t*(|A|+|B|) with shared = |A&B|.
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
        neighbour_sigs_cache[sig] = frozen
        return frozen

    # Node set: closure of the touched jobs under duplicate edges
    # and existing cluster co-membership, so pre-amendment clusters
    # containing hard conflicts are reconciled (split) whenever any
    # member is touched. Connectivity for grouping comes from
    # duplicate edges only; co-membership merely pulls members into
    # the node set for re-partitioning.
    nodes: set[Any] = {j.id for j in jobs if j.company_normalized}
    stack = list(nodes)
    expanded_sigs: set[tuple[Any, ...]] = set()
    expanded_clusters: set[Any] = set()
    while stack:
        cur = stack.pop()
        sig = sig_by_id.get(cur)
        if sig is not None and sig not in expanded_sigs:
            expanded_sigs.add(sig)
            for nsig in neighbour_sigs(sig):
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
    if len(nodes) < 2:
        return None
    await _partition_and_apply(
        session,
        nodes=nodes,
        order=order,
        normalized_by_id=normalized_by_id,
        sig_by_id=sig_by_id,
        neighbour_sigs=neighbour_sigs,
        first_seen_by_id={row.id: row.first_seen_at for row in rows},
        expanded_clusters=expanded_clusters,
        members_of_cluster=members_of_cluster,
    )
    return None


# ---------------------------------------------------------------------------
# Core ingestion
# ---------------------------------------------------------------------------


async def _persist_accepted(
    session: AsyncSession,
    *,
    source: Source,
    run: FetchRun,
    accepted: list[tuple[RawPosting, bool]],
    jobs: dict[str, Job],
    occurrences: dict[str, JobOccurrence],
    counters: _Counters,
    pending_events: list[ChangeEvent],
    enrichment_observations: list[Any],
    admission_plan: AdmissionPlan | None = None,
    tombstone_hits: dict[str, Any] | None = None,
    rejoin_canonicals: dict[Any, Any] | None = None,
    skill_items: list[tuple[JobOccurrence, str, bool]] | None = None,
) -> tuple[list[Job], list[Job]]:
    """Upsert accepted postings; returns (touched, version_check).

    Shared by the single-shot ingest path and Phase D segment
    persistence so both apply identical job/occurrence/event
    semantics. Caller owns load_existing locking and the
    transaction boundary. With ``admission_plan`` (Track E S-1/S-4),
    processing order is existing/mismatch first, then admitted
    deferred re-presentations oldest-first, then brand-new admitted
    in listing order, then denied postings sorted by external_id
    (deferred tombstone writes stay ordered); denied new postings
    are recorded as quota_deferred tombstones (or counted as
    exactly-once overflow, E-R02) instead of creating jobs.
    ``tombstone_hits``/``rejoin_canonicals`` carry the repost-rejoin
    seam (caller locked jobs, then rejoin clusters, then
    occurrences).
    """
    touched: list[Job] = []
    version_check: list[Job] = []
    persist_now = datetime.now(UTC)
    ordered_accepted = accepted
    if admission_plan is not None:
        existing_items: list[tuple[RawPosting, bool]] = []
        deferred_admitted_items: list[tuple[RawPosting, bool]] = []
        brand_new_items: list[tuple[RawPosting, bool]] = []
        deferred_items: list[tuple[RawPosting, bool]] = []
        for item in accepted:
            ext = item[0].external_id
            job = jobs.get(ext)
            occurrence = occurrences.get(ext)
            mismatch = (job is None) != (occurrence is None) or (
                job is not None
                and occurrence is not None
                and occurrence.job_id != job.id
            )
            if mismatch or job is not None:
                existing_items.append(item)
                continue
            decision = admission_plan.decision_for(ext, is_existing=False)
            if decision.identity_mismatch:
                existing_items.append(item)
            elif decision.admitted and decision.deferred_representation:
                deferred_admitted_items.append(item)
            elif decision.admitted:
                brand_new_items.append(item)
            else:
                deferred_items.append(item)
        deferred_admitted_items.sort(
            key=lambda item: (
                admission_plan.decision_for(
                    item[0].external_id, is_existing=False
                ).first_deferred_at
                or datetime.max.replace(tzinfo=UTC),
                item[0].external_id,
            )
        )
        deferred_items.sort(key=lambda item: item[0].external_id)
        ordered_accepted = (
            existing_items + deferred_admitted_items + brand_new_items + deferred_items
        )
    for posting, verified in ordered_accepted:
        normalized = normalize_posting(
            posting,
            company_fallback=source.display_name or source.tenant_key,
        )
        job = jobs.get(posting.external_id)
        occurrence = occurrences.get(posting.external_id)
        fresh = job is None
        if (job is None) != (occurrence is None) or (
            occurrence is not None and job is not None and occurrence.job_id != job.id
        ):
            counters.rejected += 1
            continue
        if job is None and admission_plan is not None:
            decision = admission_plan.decision_for(
                posting.external_id, is_existing=False
            )
            if not decision.admitted and not decision.identity_mismatch:
                if decision.overflow:
                    # E-R02: beyond the record cap; counted as
                    # explicit overflow at finalize, no row.
                    counters.deferred_overflow += 1
                    continue
                await record_deferred_posting(
                    session,
                    plan=admission_plan,
                    external_id=posting.external_id,
                    content_hash=_content_hash(normalized, posting),
                    description_hash=(
                        hashlib.sha256(
                            normalized.description_text.encode("utf-8")
                        ).digest()
                        if normalized.description_text
                        else None
                    ),
                    fetch_run_id=run.id,
                    now=persist_now,
                )
                counters.admission_deferred += 1
                continue
        if job is None or occurrence is None:
            hit = (tombstone_hits or {}).get(posting.external_id)
            if hit is not None and hit.closed_evicted is not None:
                # Repost of an evicted identity: restore first_seen_at
                # at INSERT (the guard trigger forbids UPDATE).
                job = Job(
                    id=uuid4(),
                    origin_source_id=source.id,
                    origin_external_id=posting.external_id,
                    first_seen_at=hit.closed_evicted.first_seen_at,
                )
            else:
                job = Job(
                    id=uuid4(),
                    origin_source_id=source.id,
                    origin_external_id=posting.external_id,
                )
            occurrence = JobOccurrence(
                id=uuid4(), job=job, source_id=source.id, external_id=posting.external_id
            )
            session.add_all([job, occurrence])
            if hit is not None:
                outcome_repost = await apply_tombstone_repost(
                    session,
                    job=job,
                    hit=hit,
                    canonical_by_cluster=rejoin_canonicals or {},
                    now=persist_now,
                    content_hash=_content_hash(normalized, posting),
                    description_hash=(
                        hashlib.sha256(
                            normalized.description_text.encode("utf-8")
                        ).digest()
                        if normalized.description_text
                        else None
                    ),
                    fetch_run_id=run.id,
                )
                if outcome_repost.deferred_consumed:
                    counters.deferred_admitted += 1
            jobs[posting.external_id] = job
            occurrences[posting.external_id] = occurrence
        desc_hash = (
            hashlib.sha256(normalized.description_text.encode("utf-8")).digest()
            if normalized.description_text
            else None
        )
        from jobindex.cloud.enrichment import Observation as _EnrichmentObservation

        enrichment_observations.append(
            _EnrichmentObservation(
                job=job,
                prev_description_hash=None if fresh else job.description_hash,
                prev_status=None if fresh else job.status,
            )
        )
        new_hash = _content_hash(normalized, posting)
        changed = fresh or job.content_hash != new_hash or job.status is not JobStatus.OPEN
        if not fresh and job.title != normalized.title:
            _event(pending_events, run, job, occurrence, "title", job.title, normalized.title)
        if not fresh and job.company != normalized.company:
            _event(
                pending_events,
                run,
                job,
                occurrence,
                "company",
                job.company,
                normalized.company,
            )
        if not fresh and job.description_hash != desc_hash:
            _event(
                pending_events,
                run,
                job,
                occurrence,
                "description_hash",
                job.description_hash.hex() if job.description_hash else None,
                desc_hash.hex() if desc_hash else None,
            )
        if not fresh and job.location_raw != normalized.location_raw:
            _event(
                pending_events,
                run,
                job,
                occurrence,
                "location_raw",
                job.location_raw,
                normalized.location_raw,
            )
        if not fresh and list(occurrence.apply_urls or []) != list(posting.apply_urls):
            _event(
                pending_events,
                run,
                job,
                occurrence,
                "apply_urls",
                json.dumps(list(occurrence.apply_urls or [])),
                json.dumps(list(posting.apply_urls)),
            )
        prev_posted = job.posted_at.astimezone(UTC).isoformat() if job.posted_at else None
        new_posted = normalized.posted_at.isoformat() if normalized.posted_at else None
        if not fresh and prev_posted != new_posted:
            _event(pending_events, run, job, occurrence, "posted_at", prev_posted, new_posted)
        if not fresh:
            # Normalized-field changes (salary, location components,
            # remote/employment) emit per-field events exactly as
            # the Greenhouse path does (E-R11).
            for audit_field in _NORMALIZED_AUDIT_FIELDS:
                before = getattr(job, audit_field)
                after = getattr(normalized, audit_field)
                if after != before:
                    _event(
                        pending_events,
                        run,
                        job,
                        occurrence,
                        audit_field,
                        _audit_text(before),
                        _audit_text(after),
                    )
        if fresh or job.status is not JobStatus.OPEN:
            _event(
                pending_events,
                run,
                job,
                occurrence,
                "status",
                None if fresh else str(job.status),
                "open",
            )
        if fresh:
            counters.new += 1
        elif changed:
            counters.updated += 1
        else:
            counters.unchanged += 1
        job.title = normalized.title
        # B36 prototype partition key, maintained with the title so
        # the partitioned candidate fetch never sees a stale prefix.
        from jobindex.dedup import prefix_tokens, title_tokens

        job.dedup_prefix = list(prefix_tokens(normalized.title))
        job.dedup_token_count = len(title_tokens(normalized.title))
        job.company = normalized.company
        job.company_normalized = normalized.company_normalized
        job.city_raw = normalized.city_raw
        job.region_raw = normalized.region_raw
        job.country_code = normalized.country_code
        job.location_raw = normalized.location_raw
        job.remote_status = normalized.remote_status
        job.employment_type = normalized.employment_type
        job.salary_min = normalized.salary_min
        job.salary_max = normalized.salary_max
        job.salary_currency = normalized.salary_currency
        job.salary_period = normalized.salary_period
        job.salary_is_estimated = normalized.salary_is_estimated
        job.posted_at = normalized.posted_at
        job.description_hash = desc_hash
        job.content_hash = new_hash
        job.last_checked_at = persist_now
        if changed:
            job.last_changed_at = persist_now
        job.status = JobStatus.OPEN
        job.stale_since_at = None
        job.closure_evidence_kind = None
        job.closure_evidence_at = None
        occurrence.title_as_posted = posting.title
        occurrence.location_as_posted = posting.location_raw
        occurrence.source_url = posting.source_url
        occurrence.apply_urls = list(posting.apply_urls)
        occurrence.fetch_run_id = run.id
        occurrence.last_seen_at = persist_now
        occurrence.is_live = True
        if verified:
            occurrence.last_verified_at = persist_now
            occurrence.last_verification_status = VerificationStatus.OK
        if skill_items is not None:
            # Gate 3c shared extraction hook input: normalized text +
            # whether the shared detail budget fetched this posting.
            skill_items.append((occurrence, normalized.description_text, verified))
        # Touched-job filtering (OP-A): dedup re-evaluation is
        # required only when matching state may have changed.
        # ``changed`` covers new jobs, every dedup-relevant field
        # (content_hash spans the full normalized payload incl.
        # description) and reopening (status was not OPEN).
        # Unchanged jobs are re-evaluated only when their
        # cluster's dedup_version is stale (policy change).
        # Enrichment-driven changes invalidate via the enrichment
        # persist path calling _assign_dedup directly.
        if changed:
            touched.append(job)
        elif job.cluster_id is not None:
            version_check.append(job)
    await session.flush()
    session.add_all(pending_events)
    pending_events.clear()
    await session.flush()
    return touched, version_check


@dataclass
class _ClosureJob:
    """Column-light closure input for one job (B33).

    Closure evaluation reads only id/status/stale_since_at and
    writes status/stale_since_at/closure evidence/last_changed_at;
    loading full Job entities for the whole board cost ~40 MB of
    the finalizing invocation's memory at N=10,000 (B28).
    """

    id: UUID
    status: JobStatus
    stale_since_at: datetime | None


@dataclass
class _ClosureOccurrence:
    id: UUID
    job_id: UUID
    is_live: bool


async def _load_closure_inputs(
    session: AsyncSession, source: Source
) -> tuple[dict[str, _ClosureJob], dict[str, _ClosureOccurrence]]:
    """Column-light closure inputs, rows locked FOR UPDATE.

    Lock order matches the previous whole-board ORM load (job rows
    by id, then occurrence rows by id); only the columns closure
    evaluation needs are materialized.
    """
    jobs: dict[str, _ClosureJob] = {}
    job_rows = await session.execute(
        select(Job.id, Job.origin_external_id, Job.status, Job.stale_since_at)
        .where(Job.origin_source_id == source.id)
        .order_by(Job.id)
        .with_for_update()
    )
    for job_row in job_rows:
        jobs[job_row.origin_external_id] = _ClosureJob(
            id=job_row.id,
            status=job_row.status,
            stale_since_at=job_row.stale_since_at,
        )
    occurrences: dict[str, _ClosureOccurrence] = {}
    occurrence_rows = await session.execute(
        select(
            JobOccurrence.id,
            JobOccurrence.external_id,
            JobOccurrence.job_id,
            JobOccurrence.is_live,
        )
        .where(JobOccurrence.source_id == source.id)
        .order_by(JobOccurrence.id)
        .with_for_update()
    )
    for occurrence_row in occurrence_rows:
        occurrences[occurrence_row.external_id] = _ClosureOccurrence(
            id=occurrence_row.id,
            job_id=occurrence_row.job_id,
            is_live=occurrence_row.is_live,
        )
    return jobs, occurrences


def _closure_inputs_from_orm(
    jobs: dict[str, Job], occurrences: dict[str, JobOccurrence]
) -> tuple[dict[str, _ClosureJob], dict[str, _ClosureOccurrence]]:
    """Light closure inputs from already-loaded ORM dicts.

    Preserves the caller's dict keys and iteration order exactly.
    """
    return (
        {
            k: _ClosureJob(id=j.id, status=j.status, stale_since_at=j.stale_since_at)
            for k, j in jobs.items()
        },
        {
            k: _ClosureOccurrence(id=o.id, job_id=o.job_id, is_live=o.is_live)
            for k, o in occurrences.items()
        },
    )


async def _bulk_update_by_ids(
    session: AsyncSession,
    model: type[Job] | type[JobOccurrence],
    ids: list[UUID],
    **values: Any,
) -> None:
    """Uniform bulk UPDATE by id + identity-map sync (B33).

    Closure transitions set the same values on every affected row,
    so one Core UPDATE per transition group replaces per-entity
    ORM flushes. ORM objects already in the session (segment or
    persist working set) are synced via set_committed_value so
    later same-transaction readers (e.g. _assign_dedup's status
    filter) observe the transition; server-evaluated values
    (updated_at=now()) are expired instead.
    """
    if not ids:
        return
    for start in range(0, len(ids), 2000):
        await session.execute(
            update(model)
            .where(model.id.in_(ids[start : start + 2000]))
            .values(**values)
            .execution_options(synchronize_session=False)
        )
    id_set = set(ids)
    for obj in list(session.identity_map.values()):
        if isinstance(obj, model) and obj.id in id_set:
            for key, value in values.items():
                if key == "updated_at":
                    session.expire(obj, ["updated_at"])
                else:
                    orm_attributes.set_committed_value(obj, key, value)


async def _evaluate_closures(
    session: AsyncSession,
    *,
    source: Source,
    run: FetchRun,
    jobs: dict[str, _ClosureJob],
    occurrences: dict[str, _ClosureOccurrence],
    seen: set[str],
    live_before: int,
    counters: _Counters,
    pending_events: list[ChangeEvent],
    enrichment_closed_ids: list[Any],
) -> None:
    """Absence-based stale/close transitions for a complete listing.

    Caller must have established complete-listing proof (single-shot:
    listing_complete; Phase D: complete-generation proof) and locked
    the job/occurrence rows FOR UPDATE (see _load_closure_inputs).
    Mass-closure guard (C-4) preserved. Inputs are column-light
    records (B33); transitions are uniform bulk UPDATEs applied at
    the same points the ORM flushes previously made them visible.
    """
    # Publish this run as complete evidence before consulting the
    # closure view (which requires a successful complete run started
    # after stale_since_at) — the same ordering the Greenhouse path
    # uses. With defer_finalize the outcome returns to NULL after
    # the closure phase so the worker's fenced finalize still owns it.
    run.listing_complete = True
    run.outcome = FetchOutcome.SUCCESS
    await session.flush()
    close_now = datetime.now(UTC)
    absent = [
        (jobs[k], o)
        for k, o in occurrences.items()
        if k not in seen and k in jobs and jobs[k].id == o.job_id and o.is_live
    ]
    await _bulk_update_by_ids(
        session, JobOccurrence, [o.id for _, o in absent], is_live=False
    )
    for _, occurrence in absent:
        occurrence.is_live = False
    other_live = set(
        await session.scalars(
            select(JobOccurrence.job_id)
            .join(Job)
            .where(Job.origin_source_id == source.id, JobOccurrence.is_live.is_(True))
        )
    )
    absent_jobs = [(j, o) for j, o in absent if j.id not in other_live]
    staling = [(j, o) for j, o in absent_jobs if j.status is JobStatus.OPEN]
    for job, occurrence in staling:
        job.status = JobStatus.STALE
        job.stale_since_at = close_now
        counters.stale += 1
        _event(pending_events, run, job, occurrence, "status", "open", "stale")
    await _bulk_update_by_ids(
        session,
        Job,
        [j.id for j, _ in staling],
        status=JobStatus.STALE,
        stale_since_at=close_now,
        last_changed_at=close_now,
        updated_at=func.now(),
    )
    candidates = set(
        await session.scalars(
            text(
                "SELECT c.id FROM job_closure_candidates c JOIN job j ON j.id = c.id "
                "WHERE j.origin_source_id = :source"
            ),
            {"source": source.id},
        )
    )
    closable = [(j, o) for j, o in absent_jobs if j.id in candidates]
    # Also consider previously-staled jobs still absent (not in `absent`
    # because their occurrence was already non-live): they are closure
    # candidates too when the view admits them.
    closable_ids = {j.id for j, _ in closable}
    stale_absent = [
        (jobs[k], o)
        for k, o in occurrences.items()
        if k not in seen
        and k in jobs
        and jobs[k].id == o.job_id
        and jobs[k].id in candidates
        and jobs[k].id not in other_live
        and jobs[k].id not in closable_ids
    ]
    closable.extend(stale_absent)
    threshold = max(10, math.ceil(0.5 * live_before))
    if len(closable) > threshold:
        # Mass-closure guard (C-4): only jobs already confirmed absent
        # by a previous consecutive complete run may close now; the
        # rest stay STALE until the next complete run confirms them.
        prev_complete_at = await session.scalar(
            select(func.max(FetchRun.started_at)).where(
                FetchRun.source_id == source.id,
                FetchRun.listing_complete.is_(True),
                FetchRun.outcome == FetchOutcome.SUCCESS,
                FetchRun.id != run.id,
            )
        )
        confirmed, deferred = [], []
        for job, occurrence in closable:
            if (
                prev_complete_at is not None
                and job.stale_since_at is not None
                and prev_complete_at > job.stale_since_at
            ):
                confirmed.append((job, occurrence))
            else:
                deferred.append((job, occurrence))
        counters.closures_deferred = len(deferred)
        closable = confirmed
    for job, occurrence in closable:
        job.status = JobStatus.CLOSED
        counters.closed += 1
        enrichment_closed_ids.append(job.id)
        _event(pending_events, run, job, occurrence, "status", "stale", "closed")
    await _bulk_update_by_ids(
        session,
        Job,
        [j.id for j, _ in closable],
        status=JobStatus.CLOSED,
        closure_evidence_kind=ClosureEvidence.ABSENT_FROM_FULL_LISTING,
        closure_evidence_at=close_now,
        last_changed_at=close_now,
        updated_at=func.now(),
    )
    session.add_all(pending_events)
    pending_events.clear()
    await session.flush()


async def ingest_listing(
    session: AsyncSession,
    *,
    source: Source,
    connector: Connector,
    tenant: Tenant | None = None,
    run: FetchRun | None = None,
    start_cursor: str | None = None,
    seen_external_ids: Any = (),
    rejected_before: int = 0,
    deadline: float | None = None,
    max_pages: int | None = None,
    detail_budget: int = DEFAULT_DETAIL_BUDGET,
    now: datetime | None = None,
    defer_finalize: bool = False,
    admission_context: AdmissionContext | None = None,
) -> IngestionResult:
    """Ingest one listing (or one resumable segment of it) for ``source``.

    Pages are persisted incrementally so a budget stop keeps progress;
    ``next_cursor`` + ``seen_external_ids`` in the result let the worker
    resume pagination instead of restarting. Absence-based stale/close
    transitions run only on provably complete listings (C-4).

    With ``defer_finalize`` the fetch run's outcome/finished_at are left
    unset so the queue worker can finalize it through the claim-fenced
    SQL (which requires ``outcome IS NULL``); counts are still written
    and returned.

    With ``admission_context`` (Track E Phase 3), new-job admission is
    reserved before persist locks and trued up inside the persist
    transaction; the caller applies/releases the reservation after its
    commit/rollback via ``finalize_admission``. Without a context the
    legacy ungated path is preserved for direct callers/tests.
    """
    started_wall = now or datetime.now(UTC)
    started_mono = time.monotonic()
    tenant = tenant or Tenant(source.tenant_key, source.entry_url, source.discovery_url)

    # Resolve the source URL policy once per ingest, before the fetch
    # phase and outside any DB transaction (DEP-D-2026-12-08-01, D7
    # §5.2): pure computation over the validated source row. Board
    # engines derive an exact-host policy from the validated
    # entry_url; everything else keeps its platform policy unchanged.
    url_policy = resolve_url_policy(
        source.platform_key,
        tenant.tenant_key,
        tenant.entry_url,
        tenant_validated=source.tenant_status is TenantStatus.VALIDATED,
    )

    counters = _Counters()
    detail_counters = DetailCounters()
    pending_events: list[ChangeEvent] = []
    seen: set[str] = {str(x) for x in seen_external_ids}
    discovered_ids: set[str] = set(seen)
    jobs: dict[str, Job] | None = None
    occurrences: dict[str, JobOccurrence] | None = None
    touched: list[Job] = []
    version_check: list[Job] = []
    pages_fetched = 0
    total_expected: int | None = None
    http_status: int | None = None
    error_class = ErrorClass.NONE
    error_detail: str | None = None
    retry_after: float | None = None
    exhausted = False
    next_cursor: str | None = start_cursor
    cursor = start_cursor

    context = getattr(connector, "context", None)
    if context is not None and deadline is not None:
        context.deadline = deadline

    # -- Fetch phase: listing pages only; no database access, so no
    # transaction or lock is held across HTTP (PERF-2026-12-07-02).
    validated: list[RawPosting] = []
    while True:
        # Always fetch at least one page per invocation so a zero/expired
        # budget still makes progress instead of checkpointing forever.
        if pages_fetched > 0 and deadline is not None and time.monotonic() >= deadline:
            next_cursor = cursor
            break
        if max_pages is not None and pages_fetched >= max_pages:
            next_cursor = cursor
            break
        try:
            page = await connector.list_page(tenant, cursor)
        except DeadlineExceeded:
            if pages_fetched > 0:
                # Budget stop mid-pagination: resumable, never complete.
                next_cursor = cursor
            else:
                error_class = ErrorClass.TRANSIENT
                error_detail = "listing deadline exceeded"
                next_cursor = cursor
            break
        except Exception as exc:  # connector/HTTP failure: incomplete, never closes
            error_class = (
                classify_error(exc)
                if isinstance(exc, httpx.HTTPError)
                else (ErrorClass.PARSE if isinstance(exc, ValueError) else ErrorClass.TRANSIENT)
            )
            error_detail = type(exc).__name__
            if isinstance(exc, httpx.HTTPStatusError):
                http_status = exc.response.status_code
                header = exc.response.headers.get("retry-after")
                retry_after = parse_retry_after(header) if header else None
            next_cursor = cursor
            break
        pages_fetched += 1
        http_status = page.http_status if page.http_status is not None else 200
        if page.total_expected is not None:
            total_expected = page.total_expected

        for raw_posting in page.postings:
            counters.found += 1
            posting, _reason = validate_posting(
                raw_posting, source.platform_key, policy=url_policy
            )
            if posting is None:
                counters.rejected += 1
                continue
            if posting.external_id in discovered_ids:
                counters.rejected += 1
                continue
            discovered_ids.add(posting.external_id)
            validated.append(posting)

        if page.is_last or page.next_cursor is None:
            exhausted = True
            next_cursor = None
            break
        if page.next_cursor == cursor:
            error_class = ErrorClass.PARSE
            error_detail = "pagination cursor did not advance"
            next_cursor = cursor
            break
        cursor = page.next_cursor
        next_cursor = cursor

    # -- Detail phase: optional description enrichment (WS2 D4),
    # deadline-bounded with a persistence reserve; failures keep the
    # listing row. Still no database access.
    reserve_s = persistence_reserve_s(len(validated))
    eligible = [i for i, posting in enumerate(validated) if not posting.description_html.strip()]
    budget = max(0, detail_budget)
    deadline_bound = False
    if deadline is not None and budget > 0 and eligible:
        if context is not None:
            # Limiter state for the detail host; the source URL host is
            # the approximation available here — per-call deadline
            # checks below remain the hard guarantee.
            available, rate, burst = await context.rate_snapshot(validated[eligible[0]].source_url)
        else:
            available, rate, burst = 1.0, 0.5, 1.0
        derived = derive_detail_budget(
            now=time.monotonic(),
            deadline=deadline,
            reserve_s=reserve_s,
            allowance_s=DETAIL_REQUEST_ALLOWANCE_S,
            rate_per_second=rate,
            available_tokens=available,
            burst=burst,
            cap=budget,
        )
        deadline_bound = derived < budget
        budget = derived
    detailed_by_index: dict[int, RawPosting] = {}
    for position, index in enumerate(eligible):
        remaining_eligible = len(eligible) - position
        if budget <= 0:
            if deadline_bound:
                detail_counters.deadline_deferred += remaining_eligible
            else:
                detail_counters.skipped += remaining_eligible
            break
        if deadline is not None and time.monotonic() + DETAIL_REQUEST_ALLOWANCE_S > (
            deadline - reserve_s
        ):
            detail_counters.deadline_deferred += remaining_eligible
            break
        budget -= 1
        detail_counters.attempted += 1
        counters.detail_fetches += 1
        try:
            detailed = await connector.fetch_detail(tenant, validated[index])
        except DeadlineExceeded:
            detail_counters.deadline_deferred += remaining_eligible
            break
        except Exception as exc:
            detail_counters.failed += 1
            if classify_error(exc) is ErrorClass.RATE_LIMITED:
                detail_counters.skipped += remaining_eligible - 1
                if isinstance(exc, httpx.HTTPStatusError):
                    header = exc.response.headers.get("retry-after")
                    if header:
                        detail_counters.retry_after_seconds = parse_retry_after(header)
                break
            continue
        if detailed is not None:
            revalidated, _ = validate_posting(
                detailed, source.platform_key, policy=url_policy
            )
            if (
                revalidated is not None
                and revalidated.external_id == validated[index].external_id
            ):
                detailed_by_index[index] = revalidated
                detail_counters.succeeded += 1
                continue
        detail_counters.failed += 1
    accepted: list[tuple[RawPosting, bool]] = [
        (detailed_by_index.get(i, posting), i in detailed_by_index)
        for i, posting in enumerate(validated)
    ]
    if detail_counters.retry_after_seconds is not None:
        retry_after = max(retry_after or 0.0, detail_counters.retry_after_seconds)

    # -- Persist phase: the database transaction begins here. Row locks
    # (load_existing FOR UPDATE) are taken now and held to commit.
    if run is None:
        run = FetchRun(
            id=uuid4(),
            source_id=source.id,
            started_at=started_wall,
            worker_id="generic-ingestion",
            jobs_new=0,
            jobs_updated=0,
            jobs_unchanged=0,
            jobs_rejected=0,
            jobs_stale=0,
            jobs_closed=0,
            jobs_found=0,
            listing_complete=False,
        )
        session.add(run)
        await session.flush()

    admission_plan: AdmissionPlan | None = None
    if admission_context is not None and accepted:
        admission_plan = await reserve_admission(
            admission_context,
            source_id=source.id,
            fetch_run_id=run.id,
            external_ids=[posting.external_id for posting, _verified in accepted],
        )

    # Persist-time claim validation (E-R05): re-read the live queue
    # claim at the merged-order position before job locks and hold a
    # share lock on the queue row to commit. A stale worker aborts
    # here; the caller rolls back and finalizes committed=False.
    # Runs even with no accepted postings (closure/stale writes below
    # are persist writes too).
    if admission_context is not None and not await validate_persist_claim(
        session,
        task_id=admission_context.task_id,
        claim_token=admission_context.claim_token,
    ):
        raise AdmissionFencedError(
            "persist claim fenced out (claim stolen or task not running)",
            admission_plan,
        )

    live_before = int(
        await session.scalar(
            select(func.count())
            .select_from(JobOccurrence)
            .where(JobOccurrence.source_id == source.id, JobOccurrence.is_live.is_(True))
        )
        or 0
    )

    async def load_jobs() -> None:
        nonlocal jobs
        if jobs is not None:
            return
        jobs = {
            j.origin_external_id: j
            for j in await session.scalars(
                select(Job)
                .where(Job.origin_source_id == source.id)
                .order_by(Job.origin_external_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        }

    async def load_occurrences() -> None:
        nonlocal occurrences
        if occurrences is not None:
            return
        occurrences = {
            o.external_id: o
            for o in await session.scalars(
                select(JobOccurrence)
                .where(JobOccurrence.source_id == source.id)
                .order_by(JobOccurrence.external_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        }

    async def load_existing() -> None:
        await load_jobs()
        await load_occurrences()

    seen.update(posting.external_id for posting, _verified in accepted)
    # Gate 4 enrichment observations: pre-mutation detail state per job.
    enrichment_observations: list[Any] = []
    enrichment_closed_ids: list[Any] = []
    skill_counters = ExtractionCounters()
    skill_recomputed = 0
    skill_items: list[tuple[JobOccurrence, str, bool]] = []
    if accepted:
        # B29: dedup company advisory before load_existing job locks
        # (lock order: advisory -> job rows -> cluster rows).
        await _lock_dedup_companies(
            session,
            {
                normalize_posting(
                    posting,
                    company_fallback=source.display_name or source.tenant_key,
                ).company_normalized
                for posting, _verified in accepted
            },
        )
        await load_jobs()
        assert jobs is not None
        # Tombstone lookup for unknown identities (retention §7.4):
        # jobs are locked; rejoin clusters lock next, before
        # occurrence locks (Gate C merged order).
        tombstone_hits = await lookup_tombstones(
            session,
            source_id=source.id,
            external_ids=[
                posting.external_id
                for posting, _verified in accepted
                if posting.external_id not in jobs
            ],
        )
        rejoin_canonicals = await lock_rejoin_clusters(session, tombstone_hits)
        await load_occurrences()
        assert occurrences is not None
        touched, version_check = await _persist_accepted(
            session,
            source=source,
            run=run,
            accepted=accepted,
            jobs=jobs,
            occurrences=occurrences,
            counters=counters,
            pending_events=pending_events,
            enrichment_observations=enrichment_observations,
            admission_plan=admission_plan,
            tombstone_hits=tombstone_hits,
            rejoin_canonicals=rejoin_canonicals,
            skill_items=skill_items,
        )
        # Extraction runs inside the persist transaction, after
        # normalization (Gate 3c contract v1). Skill writes emit no
        # change_events; stale-mark triggers compose in-transaction.
        skill_runtime = await load_runtime(session)
        skill_counters = await extract_occurrences(
            session,
            source=source,
            items=skill_items,
            runtime=skill_runtime,
            now=datetime.now(UTC),
        )

    # Discovered counts every distinct posting the listing presented:
    # accepted (seen) + rejected, across resumed segments.
    discovered_total = len(seen) + counters.rejected + rejected_before
    listing_complete = bool(
        exhausted
        and error_class is ErrorClass.NONE
        and closure_eligible(connector.completeness)
        and (total_expected is None or discovered_total == total_expected)
    )
    if (
        exhausted
        and error_class is ErrorClass.NONE
        and total_expected is not None
        and discovered_total != total_expected
    ):
        error_class = ErrorClass.PARSE
        error_detail = "listing total did not reconcile"

    if listing_complete:
        await load_existing()
        assert jobs is not None and occurrences is not None
        closure_jobs, closure_occurrences = _closure_inputs_from_orm(
            jobs, occurrences
        )
        await _evaluate_closures(
            session,
            source=source,
            run=run,
            jobs=closure_jobs,
            occurrences=closure_occurrences,
            seen=seen,
            live_before=live_before,
            counters=counters,
            pending_events=pending_events,
            enrichment_closed_ids=enrichment_closed_ids,
        )
    if version_check:
        stale_clusters = set(
            await session.scalars(
                select(JobCluster.id).where(
                    JobCluster.id.in_([j.cluster_id for j in version_check]),
                    JobCluster.dedup_version != DEDUP_VERSION,
                )
            )
        )
        touched.extend(j for j in version_check if j.cluster_id in stale_clusters)
    await _assign_dedup(session, touched)

    # Gate 4: enrichment state transitions + immediate follow-up
    # enqueue inside this persist transaction (CONTRACT_V1 §1-§3).
    from jobindex.cloud.enrichment import observe_listing

    await observe_listing(
        session,
        source=source,
        observations=enrichment_observations,
        closed_job_ids=enrichment_closed_ids,
        now=datetime.now(UTC),
    )

    # Gate 3c canonical recompute for jobs this run touched: the
    # canonical member of each touched job's cluster (or the job
    # itself when unclustered), via the definer epoch-CAS path.
    if touched:
        skill_runtime = await load_runtime(session)
        if skill_runtime is not None:
            canonical_ids: set[Any] = set()
            for job in touched:
                if job.cluster_id is not None:
                    cluster = await session.get(JobCluster, job.cluster_id)
                    if cluster is not None:
                        canonical_ids.add(cluster.canonical_job_id)
                elif job.is_canonical or is_singleton_self_canonical(job):
                    # B-CAND-01 route (b): a clusterless singleton is
                    # its own canonical for inline recompute firing.
                    canonical_ids.add(job.id)
            if canonical_ids:
                recompute_counters = await recompute_jobs(
                    session, sorted(canonical_ids, key=str), skill_runtime
                )
                skill_recomputed = recompute_counters.recomputed

    if listing_complete:
        counters.deferred_expired += await expire_deferred_for_complete_listing(
            session,
            source_id=source.id,
            seen_external_ids=seen,
            refresh_tier=str(source.refresh_tier),
            now=datetime.now(UTC),
        )

    if admission_plan is not None:
        trued = await true_up_reservation(
            session,
            admission_plan,
            actual_new_jobs=counters.new,
            actual_new_occurrences=counters.new,
            actual_deferred=counters.admission_deferred,
            accepted_count=len(accepted),
            actual_deferred_overflow=counters.deferred_overflow,
        )
        if not trued:
            raise AdmissionFencedError(
                "admission reservation true-up fenced out", admission_plan
            )

    if error_class is not ErrorClass.NONE:
        outcome = (
            FetchOutcome.FAILURE
            if pages_fetched == 0 and counters.found == 0
            else FetchOutcome.PARTIAL
        )
    elif listing_complete or exhausted:
        outcome = FetchOutcome.SUCCESS
    else:
        outcome = FetchOutcome.PARTIAL
        error_class = ErrorClass.TRANSIENT
        error_detail = error_detail or "run budget exhausted; resumable"

    finished = datetime.now(UTC)
    if defer_finalize:
        # Undo the provisional outcome published for the closure view;
        # the worker's claim-fenced finalize requires outcome IS NULL.
        run.outcome = None
        run.finished_at = None
    else:
        run.outcome = outcome
        run.finished_at = finished
        run.duration_ms = int((time.monotonic() - started_mono) * 1000)
    run.error_class = error_class
    run.error_detail = error_detail
    run.http_status = http_status
    run.jobs_found = counters.found
    run.jobs_new = counters.new
    run.jobs_updated = counters.updated
    run.jobs_unchanged = counters.unchanged
    run.jobs_rejected = counters.rejected
    run.jobs_stale = counters.stale
    run.jobs_closed = counters.closed
    run.admission_deferred = counters.admission_deferred
    run.deferred_admitted = counters.deferred_admitted
    run.deferred_expired = counters.deferred_expired
    run.deferred_overflow = counters.deferred_overflow
    run.pages_fetched = pages_fetched
    run.pages_expected = pages_fetched if exhausted else None
    run.listing_complete = listing_complete
    await session.flush()

    return IngestionResult(
        fetch_run_id=run.id,
        outcome=outcome,
        listing_complete=listing_complete,
        jobs_found=counters.found,
        jobs_new=counters.new,
        jobs_updated=counters.updated,
        jobs_unchanged=counters.unchanged,
        jobs_rejected=counters.rejected,
        jobs_stale=counters.stale,
        jobs_closed=counters.closed,
        pages_fetched=pages_fetched,
        pages_expected=run.pages_expected,
        next_cursor=next_cursor,
        seen_external_ids=frozenset(seen),
        error_class=error_class,
        error_detail=error_detail,
        http_status=http_status,
        retry_after_seconds=retry_after,
        closures_deferred=counters.closures_deferred,
        detail_fetches=counters.detail_fetches,
        detail_attempted=detail_counters.attempted,
        detail_succeeded=detail_counters.succeeded,
        detail_failed=detail_counters.failed,
        detail_skipped=detail_counters.skipped,
        detail_deadline_deferred=detail_counters.deadline_deferred,
        admission_deferred=counters.admission_deferred,
        deferred_admitted=counters.deferred_admitted,
        deferred_expired=counters.deferred_expired,
        deferred_overflow=counters.deferred_overflow,
        accounting_stale=bool(admission_plan.accounting_stale) if admission_plan else False,
        admission_reservation_id=admission_plan.reservation_id if admission_plan else None,
        admission_persist_duration_ms=(
            admission_plan.persist_duration_ms if admission_plan else None
        ),
        admission_plan=admission_plan,
        skill_extracted=skill_counters.extracted,
        skill_none_recognized=skill_counters.none_recognized,
        skill_skipped_current=skill_counters.skipped_current,
        skill_deferred=skill_counters.deferred,
        skill_fenced=skill_counters.fenced,
        skill_recomputed=skill_recomputed,
    )


async def ingest_dispatch(
    session: AsyncSession,
    *,
    source: Source,
    connector: Connector,
    tenant: Tenant | None = None,
    run: FetchRun | None = None,
    **kwargs: Any,
) -> IngestionResult:
    """Route greenhouse to its existing path; everything else to generic.

    The greenhouse branch reuses ``assess_greenhouse_listing`` +
    ``persist_greenhouse_posts`` with the caller's fetch run, so its
    validation/lifecycle behavior is exactly the existing module's.
    """
    if source.platform_key == "greenhouse":
        from jobindex.db.greenhouse_ingestion import (
            DETAIL_BUDGET,
            assess_greenhouse_listing,
            persist_greenhouse_posts,
        )

        deadline = kwargs.get("deadline")
        detail_counters = DetailCounters()
        if run is None:
            run = FetchRun(
                id=uuid4(),
                source_id=source.id,
                started_at=datetime.now(UTC),
                worker_id="greenhouse-ingestion",
                listing_complete=False,
            )
            # Added but not flushed: the listing assessment is HTTP-only
            # and must not open the database transaction (PERF-02).
            session.add(run)
        posts = await assess_greenhouse_listing(
            connector,  # type: ignore[arg-type]
            source,
            run,
            deadline=deadline,
            detail_budget=kwargs.get("detail_budget", DETAIL_BUDGET),
            counters=detail_counters,
        )
        admission_plan: AdmissionPlan | None = None
        admission_context = kwargs.get("admission_context")
        if run.listing_complete:
            if admission_context is not None and posts:
                admission_plan = await reserve_admission(
                    admission_context,
                    source_id=source.id,
                    fetch_run_id=run.id,
                    external_ids=list(posts.keys()),
                )
            await persist_greenhouse_posts(
                session,
                source,
                run,
                posts,
                datetime.now(UTC),
                admission_plan=admission_plan,
            )
        outcome = run.outcome or FetchOutcome.FAILURE
        if kwargs.get("defer_finalize"):
            # Leave outcome/finished_at for the worker's fenced finalize.
            run.outcome = None
            run.finished_at = None
        else:
            run.finished_at = datetime.now(UTC)
        await session.flush()
        return IngestionResult(
            fetch_run_id=run.id,
            outcome=outcome,
            listing_complete=bool(run.listing_complete),
            jobs_found=run.jobs_found,
            jobs_new=run.jobs_new,
            jobs_updated=run.jobs_updated,
            jobs_unchanged=run.jobs_unchanged,
            jobs_rejected=run.jobs_rejected,
            jobs_stale=run.jobs_stale,
            jobs_closed=run.jobs_closed,
            pages_fetched=run.pages_fetched or 0,
            pages_expected=run.pages_expected,
            next_cursor=None,
            seen_external_ids=frozenset(posts),
            error_class=run.error_class,
            error_detail=run.error_detail,
            http_status=run.http_status,
            retry_after_seconds=detail_counters.retry_after_seconds,
            detail_fetches=detail_counters.attempted,
            detail_attempted=detail_counters.attempted,
            detail_succeeded=detail_counters.succeeded,
            detail_failed=detail_counters.failed,
            detail_skipped=detail_counters.skipped,
            detail_deadline_deferred=detail_counters.deadline_deferred,
            admission_deferred=int(run.admission_deferred or 0),
            deferred_admitted=int(run.deferred_admitted or 0),
            deferred_expired=int(run.deferred_expired or 0),
            deferred_overflow=(
                int(
                    admission_plan.actual_deferred_overflow
                    if admission_plan.actual_deferred_overflow is not None
                    else admission_plan.deferred_overflow
                )
                if admission_plan else 0
            ),
            accounting_stale=bool(admission_plan.accounting_stale) if admission_plan else False,
            admission_reservation_id=admission_plan.reservation_id if admission_plan else None,
            admission_persist_duration_ms=(
                admission_plan.persist_duration_ms if admission_plan else None
            ),
            admission_plan=admission_plan,
        )
    if kwargs.pop("staged", False):
        # Phase D durable staged persistence (generic path).
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from jobindex.db.staged import staged_ingest

        factory = async_sessionmaker(session.bind, expire_on_commit=False)
        assert run is not None
        return await staged_ingest(
            factory,
            source=source,
            connector=connector,
            tenant=tenant,
            run=run,
            claim_token=(UUID(str(_ct)) if (_ct := kwargs.pop("claim_token", None)) else None),
            deadline=kwargs.get("deadline"),
            tombstone_lookup=kwargs.pop("tombstone_lookup", None),
            storage_admission=kwargs.pop("storage_admission", None),
            admission_context=kwargs.pop("admission_context", None),
            defer_finalize=bool(kwargs.get("defer_finalize")),
        )
    return await ingest_listing(
        session, source=source, connector=connector, tenant=tenant, run=run, **kwargs
    )


__all__ = [
    "DEDUP_VERSION",
    "DEFAULT_DETAIL_BUDGET",
    "IngestionResult",
    "ingest_dispatch",
    "ingest_listing",
    "validate_posting",
]
