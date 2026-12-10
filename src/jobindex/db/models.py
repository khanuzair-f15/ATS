"""SQLAlchemy models for the S1 baseline table set (`docs/schema.md` §13).

The Alembic baseline is hand-written DDL that mirrors `docs/schema.md` exactly; these
models are the application's typed view of the same tables. `tests/test_schema_parity.py`
asserts the two agree on table and column names, so they cannot drift silently.

Deliberately absent in S1: `source_run_queue` (S5), `dedup_candidate`,
`dedup_rejected_edge`, `job_description_shingle` (S9).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

import sqlalchemy
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from jobindex.db.base import Base, created_at, updated_at, uuid_pk
from jobindex.db.enums import (
    ClosureEvidence,
    CoverageState,
    EmploymentType,
    ErrorClass,
    FetchOutcome,
    JobStatus,
    PlatformClass,
    RefreshTier,
    RemoteStatus,
    SalaryPeriod,
    SourceHealth,
    TenantStatus,
    TransportClass,
    VerificationStatus,
)

# The generated `search_tsv` expression. ADR 0004 defers the definition to
# `docs/schema.md` §5, which now states it verbatim; this constant is the same string.
SEARCH_TSV_SQL = (
    "to_tsvector('english', "
    "coalesce(title, '') || ' ' || coalesce(company, '') || ' ' || "
    "coalesce(city_raw, '') || ' ' || coalesce(region_raw, '') || ' ' || "
    "coalesce(description_text, ''))"
)


def _enum(enum_cls: type, name: str) -> sqlalchemy.Enum:
    from sqlalchemy import Enum as SAEnum

    return SAEnum(
        enum_cls,
        name=name,
        native_enum=True,
        create_constraint=False,
        values_callable=lambda cls: [member.value for member in cls],
    )


class Platform(Base):
    __tablename__ = "platform"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    family: Mapped[str] = mapped_column(Text, nullable=False)
    platform_class: Mapped[PlatformClass] = mapped_column(
        "class", _enum(PlatformClass, "platform_class"), nullable=False
    )
    wave: Mapped[str] = mapped_column(Text, nullable=False)
    transport: Mapped[TransportClass | None] = mapped_column(
        _enum(TransportClass, "transport_class"), nullable=True
    )
    auth_kind: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'none'"))
    coverage_state: Mapped[CoverageState] = mapped_column(
        _enum(CoverageState, "coverage_state"),
        nullable=False,
        server_default=text("'outstanding'"),
    )
    coverage_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    strategy_token: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    strategy_lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    strategy_next_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    strategy_cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    sources: Mapped[list[Source]] = relationship(back_populates="platform")

    __table_args__ = (
        CheckConstraint("(strategy_token IS NULL) = (strategy_lease_until IS NULL)",
                        name="strategy_lease_pair"),
        CheckConstraint(
            "coverage_state <> 'outstanding' OR coverage_reason IS NOT NULL",
            name="outstanding_requires_reason",
        ),
        CheckConstraint("family IN ('ats', 'board')", name="family_known"),
    )


class Source(Base):
    """One row per **tenant**, not per platform (`docs/schema.md` §4)."""

    __tablename__ = "source"

    id: Mapped[uuid.UUID] = uuid_pk()
    platform_key: Mapped[str] = mapped_column(
        Text, ForeignKey("platform.key", ondelete="RESTRICT"), nullable=False
    )
    tenant_key: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    entry_url: Mapped[str] = mapped_column(Text, nullable=False)
    discovery_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    discovered_via: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'manual'")
    )
    tenant_status: Mapped[TenantStatus] = mapped_column(
        _enum(TenantStatus, "tenant_status"), nullable=False, server_default=text("'candidate'")
    )
    transport_class: Mapped[TransportClass] = mapped_column(
        _enum(TransportClass, "transport_class"), nullable=False
    )
    connector: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_tier: Mapped[RefreshTier] = mapped_column(
        _enum(RefreshTier, "refresh_tier"), nullable=False, server_default=text("'warm'")
    )
    health: Mapped[SourceHealth] = mapped_column(
        _enum(SourceHealth, "source_health"), nullable=False, server_default=text("'healthy'")
    )
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    expected_min_jobs: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    backoff_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    robots_note: Mapped[str | None] = mapped_column(Text)
    tos_note: Mapped[str | None] = mapped_column(Text)
    rate_limit_rps: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), nullable=False, server_default=text("0.5")
    )
    max_concurrency: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()

    strategy_checkpoint: Mapped[bytes | None] = mapped_column(LargeBinary)
    strategy_status: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    platform: Mapped[Platform] = relationship(back_populates="sources")

    __table_args__ = (
        UniqueConstraint("platform_key", "tenant_key", name="source_tenant"),
        CheckConstraint(
            "NOT (config ?| ARRAY['token','password','secret','api_key','authorization'])",
            name="config_no_secrets",
        ),
        Index("source_due", "next_due_at", postgresql_where=text("enabled")),
    )


class JobCluster(Base):
    __tablename__ = "job_cluster"

    id: Mapped[uuid.UUID] = uuid_pk()
    canonical_job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job.id", name="job_cluster_canonical_job_id_fkey", use_alter=True),
        nullable=False,
        unique=True,
    )
    dedup_version: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class Job(Base):
    """One row per ingested posting, pre-dedup (`docs/schema.md` §5)."""

    __tablename__ = "job"

    id: Mapped[uuid.UUID] = uuid_pk()
    origin_source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("source.id", ondelete="RESTRICT"), nullable=False
    )
    origin_external_id: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    company: Mapped[str] = mapped_column(Text, nullable=False)
    company_normalized: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    description_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    city_raw: Mapped[str | None] = mapped_column(Text)
    region_raw: Mapped[str | None] = mapped_column(Text)
    country_code: Mapped[str | None] = mapped_column(Text)
    location_raw: Mapped[str | None] = mapped_column(Text)
    remote_status: Mapped[RemoteStatus] = mapped_column(
        _enum(RemoteStatus, "remote_status"), nullable=False, server_default=text("'unknown'")
    )
    employment_type: Mapped[EmploymentType] = mapped_column(
        _enum(EmploymentType, "employment_type"), nullable=False, server_default=text("'unknown'")
    )
    salary_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    salary_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    salary_currency: Mapped[str | None] = mapped_column(Text)
    salary_period: Mapped[SalaryPeriod] = mapped_column(
        _enum(SalaryPeriod, "salary_period"), nullable=False, server_default=text("'unknown'")
    )
    salary_is_estimated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[JobStatus] = mapped_column(
        _enum(JobStatus, "job_status"), nullable=False, server_default=text("'unverified'")
    )
    stale_since_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closure_evidence_kind: Mapped[ClosureEvidence | None] = mapped_column(
        _enum(ClosureEvidence, "closure_evidence"), nullable=True
    )
    closure_evidence_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cluster_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "job_cluster.id", name="job_cluster_id_fkey", use_alter=True, ondelete="SET NULL"
        ),
    )
    is_canonical: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    merged_into_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job.id", ondelete="SET NULL")
    )
    sort_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        Computed("coalesce(posted_at, first_seen_at)", persisted=True),
        nullable=False,
    )
    # Approved-field-only full-text vector (excludes description_text). Mirrors
    # migration 0010's stored generated column so public search can use the
    # matching GIN index instead of recomputing to_tsvector per candidate (P08/P22).
    search_tsv_approved: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('english', "
            "coalesce(title, '') || ' ' || coalesce(company, '') || ' ' || "
            "coalesce(company_normalized, '') || ' ' || coalesce(city_raw, '') || ' ' || "
            "coalesce(region_raw, '') || ' ' || coalesce(country_code, '') || ' ' || "
            "coalesce(location_raw, ''))",
            persisted=True,
        ),
    )
    # Parent-row live-occurrence counter, maintained atomically by the deferred
    # liveness trigger (migration 0011) to prevent write skew under REPEATABLE READ
    # (P12). Zero means no live occurrences; open jobs must keep it >= 1.
    live_occurrence_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    # B36 partitioned-dedup prototype (migration 0031, provisional):
    # lexicographic prefix tokens of the title (prefix-filter
    # partition key). NULL = not yet backfilled; the prototype
    # candidate fetch treats NULL as "must fetch" so exactness holds
    # in mixed state. Not used by the default dedup path.
    dedup_prefix: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    # B36 prototype: title token-set size, for the exact
    # Jaccard length-compatibility fetch bound (|B| in [t|A|, |A|/t]).
    dedup_token_count: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()

    occurrences: Mapped[list[JobOccurrence]] = relationship(back_populates="job")

    __table_args__ = (
        UniqueConstraint("origin_source_id", "origin_external_id", name="job_origin_identity"),
        CheckConstraint(
            "salary_min IS NULL OR salary_max IS NULL OR salary_min <= salary_max",
            name="salary_range_valid",
        ),
        CheckConstraint(
            "(salary_min IS NULL AND salary_max IS NULL) OR salary_currency IS NOT NULL",
            name="salary_currency_required",
        ),
        CheckConstraint(
            "status <> 'closed' OR (closure_evidence_kind IS NOT NULL"
            " AND closure_evidence_at IS NOT NULL)",
            name="closed_requires_evidence",
        ),
        CheckConstraint(
            "status <> 'open' OR (closure_evidence_kind IS NULL AND stale_since_at IS NULL)",
            name="open_forbids_evidence",
        ),
        CheckConstraint(
            "status <> 'stale' OR stale_since_at IS NOT NULL",
            name="stale_requires_since",
        ),
        CheckConstraint(
            "merged_into_job_id IS NULL OR cluster_id IS NOT NULL", name="merged_requires_cluster"
        ),
        CheckConstraint(
            "NOT (is_canonical AND merged_into_job_id IS NOT NULL)",
            name="canonical_cannot_be_merged",
        ),
        CheckConstraint(
            "country_code IS NULL OR country_code ~ '^[A-Z]{2}$'", name="country_code_iso2"
        ),
        CheckConstraint(
            "salary_currency IS NULL OR salary_currency ~ '^[A-Z]{3}$'",
            name="salary_currency_iso4217",
        ),
        Index(
            "job_one_canonical_per_cluster",
            "cluster_id",
            unique=True,
            postgresql_where=text("is_canonical AND cluster_id IS NOT NULL"),
        ),
        # Migration 0017: predicate tightened to open AND canonical.
        Index(
            "job_open_liveness",
            "id",
            postgresql_where=text("status = 'open' AND is_canonical"),
        ),
        Index("job_salary_floor", "salary_min", postgresql_where=text("salary_min IS NOT NULL")),
        Index(
            "job_sort",
            text("sort_at DESC"),
            text("id DESC"),
            postgresql_where=text("is_canonical"),
        ),
        Index(
            "job_remote_type",
            "remote_status",
            "employment_type",
            postgresql_where=text("status = 'open'"),
        ),
        Index("job_status_sort", "status", text("sort_at DESC"), text("id DESC")),
        # Migration 0010: full approved-vector GIN; 0017 adds the partial
        # open-canonical GIN below for selective relevance ranking.
        Index("job_search_tsv_approved_gin", "search_tsv_approved", postgresql_using="gin"),
        Index(
            "job_search_open_canonical_gin",
            "search_tsv_approved",
            postgresql_using="gin",
            postgresql_where=text("status = 'open' AND is_canonical"),
        ),
        Index(
            "job_company_trgm",
            "company_normalized",
            postgresql_using="gin",
            postgresql_ops={"company_normalized": "gin_trgm_ops"},
        ),
        # B36 prototype: partition fetch by prefix-token overlap.
        Index("job_dedup_prefix_gin", "dedup_prefix", postgresql_using="gin"),
        # Migration 0001: expression carries gin_trgm_ops; the text below is
        # PostgreSQL's normalized rendering of that expression so metadata
        # matches the catalog form (autogenerate compares it literally).
        Index(
            "job_location_trgm",
            text("((COALESCE(city_raw, ''::text) || ' '::text) || COALESCE(region_raw, ''::text))"),
            postgresql_using="gin",
            postgresql_ops={
                "((COALESCE(city_raw, ''::text) || ' '::text) "
                "|| COALESCE(region_raw, ''::text))": "gin_trgm_ops"
            },
        ),
        # S4-D repair Stage E: index the raw trigram OR branches of the keyword
        # predicate (job_location_trgm/job_company_trgm cover other columns).
        Index(
            "job_keyword_location_trgm",
            "location_raw",
            postgresql_using="gin",
            postgresql_ops={"location_raw": "gin_trgm_ops"},
        ),
        Index(
            "job_keyword_company_trgm",
            "company",
            postgresql_using="gin",
            postgresql_ops={"company": "gin_trgm_ops"},
        ),
        # S4-D repair Stage D: non-canonical cluster-member lookups.
        Index(
            "job_cluster_members",
            "cluster_id",
            postgresql_where=text("is_canonical = false AND cluster_id IS NOT NULL"),
        ),
        # Q14 (2026-12-03): combined-filter workload — folds remote_status +
        # employment_type equality into the sort-order scan (migration 0019,
        # branch "combined_filter_index" from 0017). Measured: combined-filter
        # candidate fetch 125 ms -> 0-16 ms at 500K jobs, zero workers.
        Index(
            "job_remote_type_sort",
            "remote_status",
            "employment_type",
            text("sort_at DESC"),
            text("id DESC"),
            postgresql_where=text("status = 'open' AND is_canonical"),
        ),
    )


class JobEnrichment(Base):
    """Per-posting detail-enrichment state (Gate 4 CONTRACT_V1 §2).

    One row per job that has ever been observed by enrichment
    observation; absence of a row means "not yet observed" and the
    next listing observation creates it. ``detail_revision`` is the
    idempotency component: a §3 freshness trigger increments it, so
    re-enrichment is a new task, never a duplicate.
    """

    __tablename__ = "job_enrichment"

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job.id", ondelete="CASCADE"),
        primary_key=True,
    )
    state: Mapped[str] = mapped_column(Text, nullable=False)
    detail_revision: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_eligible_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    enriched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    enriched_description_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    last_trigger: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class JobOccurrence(Base):
    """Where a posting was seen. Never deleted, never merged (`docs/schema.md` §6).

    The `fetch_run_id` links an occurrence to the specific fetch run that recorded it.
    This enables exact verification evidence: a VERIFIED coverage state requires at
    least one live occurrence whose `fetch_run_id` points to a successful, complete
    fetch run for the same source.
    """

    __tablename__ = "job_occurrence"

    id: Mapped[uuid.UUID] = uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job.id", ondelete="RESTRICT"), nullable=False
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("source.id", ondelete="RESTRICT"), nullable=False
    )
    # The fetch run that recorded this occurrence. Nullable for historical rows
    # created before this column existed; new occurrences MUST have it set.
    fetch_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fetch_run.id", ondelete="SET NULL")
    )
    external_id: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    apply_urls: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    title_as_posted: Mapped[str] = mapped_column(Text, nullable=False)
    location_as_posted: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_verification_status: Mapped[VerificationStatus | None] = mapped_column(
        _enum(VerificationStatus, "verification_status"), nullable=True
    )
    is_live: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    job: Mapped[Job] = relationship(back_populates="occurrences")
    fetch_run: Mapped[FetchRun | None] = relationship()

    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="occurrence_identity"),
        Index("occurrence_job_live", "job_id", postgresql_where=text("is_live")),
        Index("occurrence_source_stale", "source_id", "is_live", "last_seen_at"),
        Index("occurrence_next_check", "source_id", "last_seen_at"),
        # S4-D repair Stage D: candidate hydration joins.
        Index("job_occurrence_job", "job_id"),
        # S4-D repair Stage F: ordered live-occurrence access path for the
        # source directory (LATERAL window reads without a blocking sort).
        Index(
            "occurrence_source_live_order",
            "source_id",
            "first_seen_at",
            "id",
            postgresql_where=text("is_live"),
        ),
        Index(
            "occurrence_fetch_run",
            "fetch_run_id",
            postgresql_where=text("fetch_run_id IS NOT NULL"),
        ),
    )


class FetchRun(Base):
    """Written at claim, finalized at completion (`docs/schema.md` §7)."""

    __tablename__ = "fetch_run"

    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("source.id", ondelete="RESTRICT"), nullable=False
    )
    # Deliberately NOT a foreign key: the queue is prunable, this is the audit record.
    queue_id: Mapped[int | None] = mapped_column(BigInteger)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[FetchOutcome | None] = mapped_column(_enum(FetchOutcome, "fetch_outcome"))
    http_status: Mapped[int | None] = mapped_column(Integer)
    error_class: Mapped[ErrorClass] = mapped_column(
        _enum(ErrorClass, "error_class"), nullable=False, server_default=text("'none'")
    )
    error_detail: Mapped[str | None] = mapped_column(Text)
    jobs_found: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    jobs_new: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    jobs_unchanged: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    jobs_rejected: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    jobs_updated: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    jobs_stale: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    jobs_closed: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    pages_fetched: Mapped[int | None] = mapped_column(Integer)
    pages_expected: Mapped[int | None] = mapped_column(Integer)
    listing_complete: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    worker_id: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("queue_id", "attempt", name="uq_fetch_run_queue_attempt"),
        CheckConstraint("attempt > 0", name="positive_attempt"),
        Index("fetch_run_source_time", "source_id", text("started_at DESC")),
        Index(
            "fetch_run_failures",
            "source_id",
            text("started_at DESC"),
            postgresql_where=text("outcome IN ('failure','abandoned')"),
        ),
        Index(
            "fetch_run_complete_listing",
            "source_id",
            text("started_at DESC"),
            postgresql_where=text("listing_complete"),
        ),
    )


class ChangeEvent(Base):
    __tablename__ = "change_event"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job.id", ondelete="RESTRICT"), nullable=False
    )
    occurrence_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job_occurrence.id", ondelete="RESTRICT")
    )
    fetch_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fetch_run.id", ondelete="RESTRICT")
    )
    field: Mapped[str] = mapped_column(Text, nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "occurrence_id",
            "field",
            "new_value",
            "fetch_run_id",
            name="change_event_idempotent",
        ),
        Index("change_event_job_time", "job_id", text("detected_at DESC")),
        Index("change_event_run", "fetch_run_id"),
    )


class PublicationApprovalRecord(Base):
    """One append-only publication approval decision (Phase H U-16).

    Records who approved or revoked publication for a source, when, on what
    evidence, and why. Rows are never updated or deleted: migration 0022
    enforces this with a BEFORE UPDATE OR DELETE trigger. The latest
    decision per ``source_key`` wins; a revoke removes the source from any
    policy built from the records.

    Keyed by stable public identity (``platform_key`` + ``tenant_key``,
    rendered as ``source_key``) rather than ``source.id``, matching
    ``PublicationPolicy``'s key space: records survive source-row recreation
    and resolve to source ids at request time. ``platform_key`` is a foreign
    key so a decision cannot name an unregistered platform.

    ``decided_at`` is when the decision was made; ``recorded_at`` is when
    the row was written. Both are kept so a late-recorded decision stays
    auditable as such.
    """

    __tablename__ = "publication_approval_record"

    id: Mapped[uuid.UUID] = uuid_pk()
    platform_key: Mapped[str] = mapped_column(
        Text, ForeignKey("platform.key", ondelete="RESTRICT"), nullable=False
    )
    tenant_key: Mapped[str] = mapped_column(Text, nullable=False)
    source_key: Mapped[str] = mapped_column(Text, nullable=False)
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    decided_by: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    evidence_ref: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("decision IN ('approve', 'revoke')", name="decision_known"),
        CheckConstraint("btrim(tenant_key) <> ''", name="tenant_key_nonempty"),
        CheckConstraint("btrim(source_key) <> ''", name="source_key_nonempty"),
        CheckConstraint("btrim(decided_by) <> ''", name="decided_by_nonempty"),
        CheckConstraint("btrim(evidence_ref) <> ''", name="evidence_ref_nonempty"),
        CheckConstraint("btrim(rationale) <> ''", name="rationale_nonempty"),
        Index(
            "publication_approval_record_source_latest",
            "source_key",
            text("decided_at DESC"),
            text("recorded_at DESC"),
            text("id DESC"),
        ),
    )


class IngestGeneration(Base):
    """Durable staged-ingestion generation (Phase D, migration 0030)."""

    __tablename__ = "ingest_generation"

    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("source.id"), nullable=False
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fetch_run.id")
    )
    generation_no: Mapped[int] = mapped_column(BigInteger, nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'staging'"))
    claim_token: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    pagination_complete: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    total_expected: Mapped[int | None] = mapped_column(Integer)
    pages_received: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_cursor: Mapped[str | None] = mapped_column(Text)
    seen_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    rejected_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    segments_done: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    postings_persisted: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # B36 oversized-pool blocking record (migration 0031): set when
    # no feasible segment exists structurally (reserve index term
    # alone exceeds the ceiling). next_retry_at bounds retry
    # cadence so blocked generations are not retried at scheduler
    # frequency; blocked_attempts drives exponential backoff.
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    blocked_pool_size: Mapped[int | None] = mapped_column(Integer)
    blocked_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # B37 global staging bound (migration 0032).
    reserved_bytes: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    admission_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    admission_deferrals: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    drain_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_progress_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
    # B48 storage-aware lone-board admission (migration 0033):
    # storage_headroom deferral bookkeeping. storage_supported_max
    # is the largest board (postings) that fit verified headroom at
    # the last deferral; storage_blocked_reason is set after the
    # bounded attempt count (persistent non-fit boundary report).
    storage_deferrals: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    storage_supported_max: Mapped[int | None] = mapped_column(Integer)
    storage_blocked_reason: Mapped[str | None] = mapped_column(Text)
    # B49 E-R08 alignment: E lone-board reservation token held by
    # this generation (storage_admission_reservation id + epoch).
    # Written under the staging-bound lock after E's reservation
    # commits under the budget lock (lock order 1 -> 4). FK to
    # E's ledger (E 0025 canonical; B 0033 adds the constraint
    # where E's table exists). SET NULL: E reservation cleanup
    # never blocks generation audit rows.
    lone_reservation_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("storage_admission_reservation.id", ondelete="SET NULL"),
    )
    lone_reservation_epoch: Mapped[int | None] = mapped_column(BigInteger)

    __table_args__ = (
        CheckConstraint(
            "state IN ('staging','persisting','finalized','superseded','aborted')",
            name="ingest_generation_state_check",
        ),
        UniqueConstraint("source_id", "generation_no", name="ingest_generation_source_no_key"),
        Index("ingest_generation_source_state_idx", "source_id", "state"),
    )


class StorageBudgetState(Base):
    """S-1 admission-accounting singleton (E contract, E 0025 canonical).

    E-owned accounting state; Track B consumes E's
    reserve/revalidate/release functions (storage_admission.py)
    and never writes this row directly. The row lock is
    merged-order position 1 (budget lock).
    """

    __tablename__ = "storage_budget_state"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    epoch: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("1"))
    measured_db_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    relation_bytes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    reserved_bytes: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    drift_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    drift_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (CheckConstraint("id = 1", name="ck_storage_budget_state_singleton"),)


class StorageAdmissionReservation(Base):
    """S-1 reservation ledger row (E contract, E 0025 canonical).

    Lone-board reservations are created/revalidated/released only
    through E's storage_admission functions; the committed row is
    the atomic token B checks under its staging-bound lock.
    """

    __tablename__ = "storage_admission_reservation"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("source.id", ondelete="RESTRICT"), nullable=False
    )
    fetch_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fetch_run.id", ondelete="SET NULL")
    )
    worker_id: Mapped[str] = mapped_column(Text, nullable=False)
    claim_token: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, nullable=False)
    epoch: Mapped[int] = mapped_column(BigInteger, nullable=False)
    est_new_jobs: Mapped[int] = mapped_column(Integer, nullable=False)
    est_new_occurrences: Mapped[int] = mapped_column(Integer, nullable=False)
    est_deferred: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    est_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actual_new_jobs: Mapped[int | None] = mapped_column(Integer)
    actual_new_occurrences: Mapped[int | None] = mapped_column(Integer)
    actual_bytes: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delta_applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IngestStagedPosting(Base):
    """One staged listing row within a generation (Phase D)."""

    __tablename__ = "ingest_staged_posting"

    generation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ingest_generation.id", ondelete="CASCADE"),
        primary_key=True,
    )
    external_id: Mapped[str] = mapped_column(Text, primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    content_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'staged'"))
    segment_no: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        CheckConstraint(
            "state IN ('staged','persisted')",
            name="ingest_staged_posting_state_check",
        ),
        Index(
            "ingest_staged_posting_pending_idx",
            "generation_id",
            "seq",
            postgresql_where=text("state = 'staged'"),
        ),
    )


__all__ = [
    "ChangeEvent",
    "FetchRun",
    "IngestGeneration",
    "IngestStagedPosting",
    "Job",
    "JobCluster",
    "JobOccurrence",
    "Platform",
    "PublicationApprovalRecord",
    "Source",
]
