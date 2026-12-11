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
    Float,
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

    # M23 skill permission basis (Gate 3a R-b): deny-by-default
    # 'restricted_no_retain'; 'permitted' requires an evidence ref.
    skill_permission_basis: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'restricted_no_retain'")
    )
    skill_permission_evidence_ref: Mapped[str | None] = mapped_column(Text)
    skill_permission_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    platform: Mapped[Platform] = relationship(back_populates="sources")

    __table_args__ = (
        UniqueConstraint("platform_key", "tenant_key", name="source_tenant"),
        CheckConstraint(
            "NOT (config ?| ARRAY['token','password','secret','api_key','authorization'])",
            name="config_no_secrets",
        ),
        CheckConstraint(
            "skill_permission_basis IN ('permitted','restricted_retain_no_use',"
            "'restricted_no_retain')",
            name="skill_permission_basis",
        ),
        CheckConstraint(
            "skill_permission_basis <> 'permitted' OR "
            "(skill_permission_evidence_ref IS NOT NULL AND "
            "btrim(skill_permission_evidence_ref) <> '')",
            name="skill_permission_evidence",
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
    # Skill-matching materialization (Gate 3a R-b): the derived skill-id
    # union over eligible occurrences, fenced by skill_provenance_epoch.
    # Written only through the recompute write path; 'current' requires
    # the full shape below and match eligibility implies current +
    # canonical + open (serving fails closed otherwise).
    skill_ids: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))
    skill_dict_version: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("skill_dictionary_version.dict_version", ondelete="RESTRICT"),
    )
    skill_provenance_state: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'stale'")
    )
    skill_provenance_epoch: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    skill_input_fingerprint: Mapped[bytes | None] = mapped_column(LargeBinary)
    skill_match_eligible: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    job_skill_count: Mapped[int] = mapped_column(
        Integer,
        Computed("coalesce(cardinality(skill_ids), 0)", persisted=True),
        nullable=True,
    )
    # Track B partitioned-dedup prototype (B 0031): token-prefix array
    # probed by the dedup candidate lookup; null until materialized.
    dedup_prefix: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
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
        CheckConstraint(
            "skill_provenance_state IN ('current','stale','failed')",
            name="skill_provenance_state",
        ),
        CheckConstraint("skill_provenance_epoch >= 0", name="skill_provenance_epoch"),
        CheckConstraint(
            "skill_input_fingerprint IS NULL OR octet_length(skill_input_fingerprint) = 16",
            name="skill_fingerprint",
        ),
        CheckConstraint(
            "skill_provenance_state <> 'current' OR (skill_ids IS NOT NULL AND "
            "skill_dict_version IS NOT NULL AND skill_input_fingerprint IS NOT NULL)",
            name="skill_current_shape",
        ),
        CheckConstraint(
            "NOT skill_match_eligible OR skill_provenance_state = 'current'",
            name="skill_eligible_implies_current",
        ),
        CheckConstraint(
            "NOT skill_match_eligible OR ((is_canonical OR "
            "(cluster_id IS NULL AND merged_into_job_id IS NULL)) AND status = 'open')",
            name="skill_eligible_implies_canonical_open",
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
        # Gate 3a R-b: skill matching reads only current, eligible,
        # open, canonical jobs; the stale index feeds recompute claims.
        Index(
            "job_skill_ids_gin",
            "skill_ids",
            postgresql_using="gin",
            postgresql_ops={"skill_ids": "gin__int_ops"},
            postgresql_where=text(
                "skill_provenance_state = 'current' AND skill_match_eligible "
                "AND status = 'open' AND (is_canonical OR "
                "(cluster_id IS NULL AND merged_into_job_id IS NULL))"
            ),
        ),
        Index(
            "job_skill_stale",
            "id",
            postgresql_where=text(
                "skill_provenance_state = 'stale' AND (is_canonical OR "
                "(cluster_id IS NULL AND merged_into_job_id IS NULL))"
            ),
        ),
        # B 0031 partitioned-dedup prototype: GIN over the token-prefix
        # array for dedup candidate overlap probes.
        Index("job_dedup_prefix_gin", "dedup_prefix", postgresql_using="gin"),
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

    # Skill extraction evidence (Gate 3a R-b, VA encoding):
    # skill_ids_enc is the delta-varint bytea form (NULL = not extracted
    # or M23-purged; empty bytea = success_none_recognized).
    skill_ids_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    skill_dict_version: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("skill_dictionary_version.dict_version", ondelete="RESTRICT"),
    )
    skill_extraction_state: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    skill_description_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    skill_attempts: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("0")
    )
    skill_next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    skill_last_error_code: Mapped[str | None] = mapped_column(Text)
    skill_purge_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )

    job: Mapped[Job] = relationship(back_populates="occurrences")
    fetch_run: Mapped[FetchRun | None] = relationship()

    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="occurrence_identity"),
        CheckConstraint(
            "skill_extraction_state IN ('pending','success','success_none_recognized',"
            "'failed_transient','failed_permanent','budget_deferred',"
            "'unavailable_retryable','unavailable_terminal','permission_blocked','outdated')",
            name="skill_state",
        ),
        CheckConstraint(
            "skill_description_hash IS NULL OR octet_length(skill_description_hash) = 16",
            name="skill_hash",
        ),
        CheckConstraint("skill_attempts BETWEEN 0 AND 5", name="skill_attempts"),
        CheckConstraint(
            "skill_last_error_code IS NULL OR btrim(skill_last_error_code) <> ''",
            name="skill_error_code",
        ),
        CheckConstraint(
            "(skill_extraction_state <> 'success' OR (skill_ids_enc IS NOT NULL AND "
            "octet_length(skill_ids_enc) >= 1 AND skill_dict_version IS NOT NULL AND "
            "skill_description_hash IS NOT NULL)) AND "
            "(skill_extraction_state <> 'success_none_recognized' OR "
            "(skill_ids_enc IS NOT NULL AND octet_length(skill_ids_enc) = 0 AND "
            "skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL))",
            name="skill_success_shape",
        ),
        CheckConstraint(
            "(NOT skill_purge_required OR skill_extraction_state = 'permission_blocked') AND "
            "(skill_extraction_state <> 'permission_blocked' OR skill_purge_required OR "
            "(skill_ids_enc IS NULL AND skill_description_hash IS NULL))",
            name="skill_purge_shape",
        ),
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
    # S-4 admission surfacing (migration 0025): postings deferred by S-1
    # admission control, deferred postings admitted on re-presentation,
    # and deferred postings expired (vanish rule / horizon) in this run.
    admission_deferred: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    deferred_admitted: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    deferred_expired: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    # E-R02 (Decision-4): denied identities beyond the deferred record
    # cap in this run — counted exactly once, never indexed, never
    # closure evidence. Durable per-run overflow accounting; the
    # budget-state cumulative block covers the reservation path.
    deferred_overflow: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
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
        CheckConstraint("admission_deferred >= 0", name="admission_deferred_nonnegative"),
        CheckConstraint("deferred_admitted >= 0", name="deferred_admitted_nonnegative"),
        CheckConstraint("deferred_expired >= 0", name="deferred_expired_nonnegative"),
        CheckConstraint("deferred_overflow >= 0", name="deferred_overflow_nonnegative"),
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
        # Idempotent replay (review M8), compacted in 0027: content
        # fields change at most once per (occurrence, run) in both
        # persist paths, so new_value leaves the content key; status
        # transitions (open->stale->closed in one run) keep it.
        Index(
            "change_event_idempotent_content",
            "occurrence_id",
            "field",
            "fetch_run_id",
            unique=True,
            postgresql_where=text("field <> 'status'"),
        ),
        Index(
            "change_event_idempotent_status",
            "occurrence_id",
            "new_value",
            "fetch_run_id",
            unique=True,
            postgresql_where=text("field = 'status'"),
        ),
        Index("change_event_job_time", "job_id", text("detected_at DESC")),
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
    auditable as such. The fold orders by (decided_at, recorded_at,
    record_seq) and fails closed on conflicting decisions sharing the
    latest (decided_at, recorded_at) stamp (F mf1).
    """

    __tablename__ = "publication_approval_record"

    id: Mapped[uuid.UUID] = uuid_pk()
    # F mf1: identity tie-break for the (decided_at, recorded_at,
    # record_seq) fold ordering; uniqueness via uq_..._seq below.
    record_seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), nullable=False)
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
        CheckConstraint(
            "tenant_key !~ '^__.*__$'", name="tenant_not_synthetic"
        ),
        Index("uq_publication_approval_record_seq", "record_seq", unique=True),
        Index(
            "publication_approval_record_source_latest",
            "source_key",
            text("decided_at DESC"),
            text("recorded_at DESC"),
            text("record_seq DESC"),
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
    """Singleton S-1 admission-accounting state (migration 0025).

    ``accounted_bytes = resident_bytes + reserved_bytes``: resident is
    the measured size at the current epoch start minus staging-relation
    bytes measured at the same instant (section 59; staged bytes are
    charged through reservations, counted exactly once), plus bytes
    charged since that measurement. ``measured_db_bytes`` itself stays
    the physical ``pg_database_size`` total. The single row (``id = 1``)
    is the admission serializer:
    admission transactions lock it ``FOR UPDATE`` (lock position 1 of the
    safeguards design's global lock ordering). Seeded by migration 0025
    with epoch 1 and an in-migration ``pg_database_size`` measurement.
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
    updated_at: Mapped[datetime] = updated_at()

    __table_args__ = (
        CheckConstraint("id = 1", name="singleton"),
        CheckConstraint("epoch >= 1", name="epoch_positive"),
        CheckConstraint("measured_db_bytes >= 0", name="measured_nonnegative"),
        CheckConstraint("reserved_bytes >= 0", name="reserved_nonnegative"),
    )


class StorageAdmissionReservation(Base):
    """S-1 reservation ledger row for one in-flight admission (0025).

    Admission charges estimated bytes against ``storage_budget_state``
    before persist; the persist transaction trues the reservation up
    exactly once (fenced ``state = 'active'`` transition) and a post-commit
    micro-transaction applies the ``reserved_bytes`` delta, guarded by
    ``delta_applied_at``. ``committed_at`` is set for both ``committed``
    and ``reconciled`` (reconciliation re-labels old-epoch committed
    rows); ``released_at`` for both ``released`` and ``expired`` (the
    expiry sweep stamps it). Expired reservations are the backstop for
    workers that die between reserve and persist.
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
    created_at: Mapped[datetime] = created_at()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delta_applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "state IN ('active', 'committed', 'released', 'expired', 'reconciled')",
            name="state_known",
        ),
        CheckConstraint("epoch >= 1", name="epoch_positive"),
        CheckConstraint("est_new_jobs >= 0", name="est_new_jobs_nonnegative"),
        CheckConstraint("est_new_occurrences >= 0", name="est_new_occurrences_nonneg"),
        CheckConstraint("est_deferred >= 0", name="est_deferred_nonnegative"),
        CheckConstraint("est_bytes >= 0", name="est_bytes_nonnegative"),
        CheckConstraint("actual_new_jobs >= 0", name="actual_new_jobs_nonnegative"),
        CheckConstraint("actual_new_occurrences >= 0", name="actual_new_occurrences_nonneg"),
        CheckConstraint("actual_bytes >= 0", name="actual_bytes_nonnegative"),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint(
            "(state IN ('committed', 'reconciled')) = (committed_at IS NOT NULL)",
            name="committed_pair",
        ),
        CheckConstraint(
            "(state IN ('released', 'expired')) = (released_at IS NOT NULL)",
            name="released_pair",
        ),
        CheckConstraint(
            "state NOT IN ('committed', 'reconciled') OR actual_bytes IS NOT NULL",
            name="committed_requires_actual",
        ),
        CheckConstraint(
            "delta_applied_at IS NULL OR state IN ('committed', 'reconciled')",
            name="delta_requires_committed",
        ),
        Index(
            "reservation_active_expiry",
            "expires_at",
            postgresql_where=text("state = 'active'"),
        ),
        Index("reservation_source_state", "source_id", "state"),
        Index("reservation_epoch_state", "epoch", "state"),
    )


class JobTombstone(Base):
    """S-5 tombstone: one row per (origin identity, kind) (migration 0025).

    Two kinds, never conflated: ``closed_evicted`` (was a job row; closure
    evidence kind/timestamp, ``was_canonical`` and ``first_seen_at``
    required, deferral fields forbidden, 3-year horizon then field-shed)
    and ``quota_deferred`` (never a job row; closure evidence forbidden,
    deferred reason + quota snapshot required, never shed). An identity
    may hold both rows at once. ``cluster_id`` and ``admitted_job_id``
    deliberately have no FK: both are historical references whose targets
    may legitimately be deleted. Every query over this table must name
    its kind predicate (safeguards design §7.4).
    """

    __tablename__ = "job_tombstone"

    origin_source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("source.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    origin_external_id: Mapped[str] = mapped_column(Text, primary_key=True)
    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    content_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    description_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    cluster_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    was_canonical: Mapped[bool | None] = mapped_column(Boolean)
    closure_evidence_kind: Mapped[ClosureEvidence | None] = mapped_column(
        _enum(ClosureEvidence, "closure_evidence"), nullable=True
    )
    closure_evidence_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    change_event_count: Mapped[int | None] = mapped_column(Integer)
    last_change_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_deferred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fetch_run.id", ondelete="SET NULL")
    )
    seen_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    deferred_reason: Mapped[str | None] = mapped_column(Text)
    quota_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    admitted_job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    admitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    shed_stage: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    shed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()

    __table_args__ = (
        CheckConstraint("kind IN ('closed_evicted', 'quota_deferred')", name="kind_known"),
        CheckConstraint("state IN ('active', 'admitted', 'expired')", name="state_known"),
        CheckConstraint(
            "deferred_reason IN ('source_quota', 'global_budget', 'accounting_stale')",
            name="deferred_reason_known",
        ),
        CheckConstraint("change_event_count >= 0", name="change_event_count_nonnegative"),
        CheckConstraint("seen_count >= 0", name="seen_count_nonnegative"),
        CheckConstraint("shed_stage IN (0, 1, 2)", name="shed_stage_known"),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
        CheckConstraint("(state = 'admitted') = (admitted_at IS NOT NULL)", name="admitted_pair"),
        CheckConstraint(
            "state <> 'admitted' OR admitted_job_id IS NOT NULL",
            name="admitted_requires_job",
        ),
        CheckConstraint(
            "kind <> 'closed_evicted' OR ("
            "closure_evidence_kind IS NOT NULL"
            " AND closure_evidence_at IS NOT NULL"
            " AND was_canonical IS NOT NULL"
            " AND first_seen_at IS NOT NULL"
            " AND deferred_reason IS NULL"
            " AND first_deferred_at IS NULL"
            " AND last_seen_at IS NULL"
            " AND quota_snapshot IS NULL)",
            name="closed_evicted_fields",
        ),
        CheckConstraint(
            "kind <> 'quota_deferred' OR ("
            "closure_evidence_kind IS NULL"
            " AND closure_evidence_at IS NULL"
            " AND was_canonical IS NULL"
            " AND change_event_count IS NULL"
            " AND deferred_reason IS NOT NULL"
            " AND first_deferred_at IS NOT NULL"
            " AND last_seen_at IS NOT NULL"
            " AND quota_snapshot IS NOT NULL"
            " AND shed_stage = 0)",
            name="quota_deferred_fields",
        ),
        CheckConstraint(
            "shed_stage <> 1 OR description_hash IS NULL",
            name="shed_stage1_drops_description",
        ),
        CheckConstraint(
            "shed_stage <> 2 OR cluster_id IS NULL",
            name="shed_stage2_drops_cluster",
        ),
        Index(
            "tombstone_deferred_queue",
            "origin_source_id",
            "first_deferred_at",
            postgresql_where=text("kind = 'quota_deferred' AND state = 'active'"),
        ),
        Index(
            "tombstone_expiry",
            "expires_at",
            postgresql_where=text("state = 'active'"),
        ),
        Index(
            "tombstone_cluster",
            "cluster_id",
            postgresql_where=text("kind = 'closed_evicted' AND cluster_id IS NOT NULL"),
        ),
        Index("tombstone_kind_state", "kind", "state"),
    )


class RetentionState(Base):
    """S-3 retention run claim + adaptive controller state (migration 0025).

    One row per task kind (``p1_evict``/``p2_prune``/``tombstone_shed``):
    the singleton claim for that kind's runs, its keyset cursor, the
    persisted controller state (batch size, EWMA, pause), and the horizon
    snapshot taken at run start so a mid-run policy change cannot shift
    the sweep. Seeded unclaimed by migration 0025; horizons stay NULL
    until a run snapshots them.
    """

    __tablename__ = "retention_state"

    task_kind: Mapped[str] = mapped_column(Text, primary_key=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    claim_token: Mapped[str | None] = mapped_column(Text)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cursor_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cursor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("50"))
    ewma_ms_per_row: Mapped[float | None] = mapped_column(Float)
    pause_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("250"))
    consecutive_clean: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    batch_seq: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    horizon_approved_days: Mapped[int | None] = mapped_column(Integer)
    horizon_unapproved_days: Mapped[int | None] = mapped_column(Integer)
    run_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = updated_at()

    __table_args__ = (
        CheckConstraint(
            "task_kind IN ('p1_evict', 'p2_prune', 'tombstone_shed')",
            name="task_kind_known",
        ),
        CheckConstraint("batch_size BETWEEN 25 AND 1000", name="batch_size_bounds"),
        CheckConstraint("ewma_ms_per_row > 0", name="ewma_positive"),
        CheckConstraint("pause_ms BETWEEN 100 AND 30000", name="pause_bounds"),
        CheckConstraint("consecutive_clean >= 0", name="consecutive_clean_nonnegative"),
        CheckConstraint("batch_seq >= 0", name="batch_seq_nonnegative"),
        CheckConstraint("horizon_approved_days > 0", name="horizon_approved_positive"),
        CheckConstraint("horizon_unapproved_days > 0", name="horizon_unapproved_positive"),
        CheckConstraint("(run_id IS NULL) = (claim_token IS NULL)", name="claim_pair"),
    )


class RetentionBatchLog(Base):
    """S-3 per-batch retention telemetry (migration 0025, 30d retention).

    One row per batch, written inside the batch transaction so telemetry
    and cursor advance commit atomically. ``est_bytes_reclaimed`` is an
    estimate (evicted x measured marginal); realized reclaim happens only
    after VACUUM and is reported separately by maintenance rehearsals.
    """

    __tablename__ = "retention_batch_log"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    task_kind: Mapped[str] = mapped_column(Text, nullable=False)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    batch_seq: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cursor_before_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cursor_before_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    cursor_after_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cursor_after_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    batch_size_before: Mapped[int] = mapped_column(Integer, nullable=False)
    batch_size_after: Mapped[int] = mapped_column(Integer, nullable=False)
    rows_selected: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    rows_locked: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    skipped_locked: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    skipped_reopened: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    evicted: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    promotions: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    tombstones_written: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    clusters_deleted: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    lock_wait_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    lock_timeouts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    pause_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    ewma_ms_per_row: Mapped[float | None] = mapped_column(Float)
    est_bytes_reclaimed: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    dead_tuples_job: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = created_at()

    __table_args__ = (
        UniqueConstraint("run_id", "batch_seq", name="uq_retention_batch_log_run_id"),
        CheckConstraint(
            "task_kind IN ('p1_evict', 'p2_prune', 'tombstone_shed')",
            name="task_kind_known",
        ),
        CheckConstraint("batch_seq >= 0", name="batch_seq_nonnegative"),
        CheckConstraint("duration_ms >= 0", name="duration_nonnegative"),
    )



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


class SkillDictionaryVersion(Base):
    """One skill-dictionary build (Gate 3a R-a, `docs/schema.md` §16).

    The row is the current-version pointer instances verify against: it
    pins the artefact SHA-256s and stage-time gate counts. Activation
    is blocked in the database while pending-review aliases or Q1/Q6
    gate counts are non-zero (DO NOT ACTIVATE).
    """

    __tablename__ = "skill_dictionary_version"

    dict_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'building'"))
    normalization_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    esco_version: Mapped[str | None] = mapped_column(Text)
    onet_version: Mapped[str | None] = mapped_column(Text)
    build_manifest_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    id_registry_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    artifact_format_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    skill_count: Mapped[int] = mapped_column(Integer, nullable=False)
    alias_count: Mapped[int] = mapped_column(Integer, nullable=False)
    mapping_count: Mapped[int] = mapped_column(Integer, nullable=False)
    pending_alias_count: Mapped[int] = mapped_column(Integer, nullable=False)
    gate_q1_count: Mapped[int] = mapped_column(Integer, nullable=False)
    gate_q6_count: Mapped[int] = mapped_column(Integer, nullable=False)
    licence_refs: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    created_at: Mapped[datetime] = created_at()
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("dict_version > 0", name="positive"),
        CheckConstraint("status IN ('building','active','superseded','retired')", name="status"),
        CheckConstraint("build_manifest_sha256 ~ '^[0-9a-f]{64}$'", name="manifest_hash"),
        CheckConstraint("artifact_sha256 ~ '^[0-9a-f]{64}$'", name="artifact_hash"),
        CheckConstraint("id_registry_sha256 ~ '^[0-9a-f]{64}$'", name="registry_hash"),
        CheckConstraint("artifact_format_version >= 1", name="format"),
        CheckConstraint(
            "skill_count >= 0 AND alias_count >= 0 AND mapping_count >= 0 AND "
            "pending_alias_count >= 0 AND gate_q1_count >= 0 AND gate_q6_count >= 0",
            name="counts",
        ),
        CheckConstraint("status <> 'active' OR activated_at IS NOT NULL", name="active_stamp"),
        CheckConstraint("status <> 'retired' OR retired_at IS NOT NULL", name="retired_stamp"),
        Index(
            "uq_skill_dictionary_version_one_active",
            "status",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )


class SkillIdRegistry(Base):
    """Slim skill-id existence registry (`docs/schema.md` §17).

    Labels/domains live in the dictionary artefact; identity windows
    and merge targets stay in PostgreSQL so evidence arrays can be
    validated against the dictionary version they were written under.
    Rows are retired, never deleted.
    """

    __tablename__ = "skill_id_registry"

    skill_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    introduced_in: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("skill_dictionary_version.dict_version", ondelete="RESTRICT"),
        nullable=False,
    )
    retired_in: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("skill_dictionary_version.dict_version", ondelete="RESTRICT"),
    )
    merged_into_skill_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "skill_id_registry.skill_id",
            ondelete="RESTRICT",
            name="fk_skill_id_registry_merged_into",
        ),
    )

    __table_args__ = (
        CheckConstraint("skill_id > 0", name="id_positive"),
        CheckConstraint(
            "retired_in IS NULL OR retired_in > introduced_in",
            name="retired_after_introduced",
        ),
        CheckConstraint(
            "merged_into_skill_id IS NULL OR (merged_into_skill_id <> skill_id AND "
            "retired_in IS NOT NULL)",
            name="merge_target",
        ),
    )


class SkillWeightsEpoch(Base):
    """One IDF weights computation per dictionary version (§18).

    Weights bytes live in artefacts; this row pins their SHA-256 and
    the input/permission fingerprints they were computed from. Rows
    are permanent audit evidence: a dropped epoch (outside the
    two-epoch retention window) keeps its hashes and fingerprints.
    """

    __tablename__ = "skill_weights_epoch"

    dict_version: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(
            "skill_dictionary_version.dict_version",
            ondelete="RESTRICT",
            name="fk_skill_weights_epoch_dict",
        ),
        primary_key=True,
    )
    weights_epoch: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'building'"))
    pre_suspect_status: Mapped[str | None] = mapped_column(Text)
    formula_version: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'idf1000_ln_v1'")
    )
    fingerprint_version: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("1")
    )
    input_fingerprint: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    permission_fingerprint: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    df_vector_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    eligible_job_count: Mapped[int] = mapped_column(Integer, nullable=False)
    weights_artifact_sha256: Mapped[str | None] = mapped_column(Text)
    weights_format_version: Mapped[int | None] = mapped_column(SmallInteger)
    trigger_kind: Mapped[str] = mapped_column(Text, nullable=False)
    trigger_ref: Mapped[str | None] = mapped_column(Text)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    suspect_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unsafe_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unsafe_reason: Mapped[str | None] = mapped_column(Text)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dropped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("weights_epoch >= 0", name="number"),
        CheckConstraint(
            "status IN ('building','current','superseded','suspect','unsafe')", name="status"
        ),
        CheckConstraint("pre_suspect_status IN ('current','superseded')", name="pre_suspect"),
        CheckConstraint(
            "status <> 'suspect' OR pre_suspect_status IS NOT NULL", name="suspect_coherent"
        ),
        CheckConstraint("formula_version = 'idf1000_ln_v1'", name="formula"),
        CheckConstraint(
            "octet_length(input_fingerprint) = 32 AND "
            "octet_length(permission_fingerprint) = 32 AND octet_length(df_vector_hash) = 32",
            name="fingerprints",
        ),
        CheckConstraint("eligible_job_count >= 0", name="n"),
        CheckConstraint(
            "trigger_kind IN ('sentinel','skill_grant','skill_revoke','metadata_revoke',"
            "'m23_change','dict_activation','freshness_refresh')",
            name="trigger",
        ),
        CheckConstraint("status <> 'unsafe' OR unsafe_at IS NOT NULL", name="unsafe_stamp"),
        CheckConstraint(
            "status <> 'superseded' OR superseded_at IS NOT NULL", name="superseded_stamp"
        ),
        CheckConstraint(
            "weights_artifact_sha256 IS NULL OR weights_artifact_sha256 ~ '^[0-9a-f]{64}$'",
            name="weights_hash",
        ),
        CheckConstraint(
            "status <> 'current' OR (weights_artifact_sha256 IS NOT NULL AND "
            "weights_format_version IS NOT NULL)",
            name="current_has_weights",
        ),
        CheckConstraint("dropped_at IS NULL OR status <> 'current'", name="dropped_not_current"),
        CheckConstraint(
            "dropped_at IS NULL OR weights_artifact_sha256 IS NOT NULL",
            name="dropped_was_published",
        ),
        CheckConstraint("retired_at IS NULL OR dropped_at IS NOT NULL", name="retired_dropped"),
        Index(
            "uq_skill_weights_epoch_one_current",
            "dict_version",
            unique=True,
            postgresql_where=text("status = 'current'"),
        ),
        Index("ix_skill_weights_epoch_dict_status", "dict_version", "status"),
    )


class SkillApprovalRecord(Base):
    """One append-only skill-key approval decision (`docs/schema.md` §19).

    The skill key of the two-key eligibility fold: the latest decision
    per ``source_key`` by ``recorded_seq`` (a total order, F-C7-1)
    wins. Rows are never updated or deleted.
    """

    __tablename__ = "skill_approval_record"

    id: Mapped[uuid.UUID] = uuid_pk()
    recorded_seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), nullable=False)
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
        UniqueConstraint("recorded_seq", name="uq_skill_approval_record_seq"),
        CheckConstraint("decision IN ('approve', 'revoke')", name="decision_known"),
        CheckConstraint("btrim(tenant_key) <> ''", name="tenant_key_nonempty"),
        CheckConstraint("btrim(source_key) <> ''", name="source_key_nonempty"),
        CheckConstraint("btrim(decided_by) <> ''", name="decided_by_nonempty"),
        CheckConstraint("btrim(evidence_ref) <> ''", name="evidence_ref_nonempty"),
        CheckConstraint("btrim(rationale) <> ''", name="rationale_nonempty"),
        Index(
            "skill_approval_record_source_latest",
            "source_key",
            text("recorded_seq DESC"),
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
    "JobTombstone",
    "Platform",
    "PublicationApprovalRecord",
    "RetentionBatchLog",
    "RetentionState",
    "SkillApprovalRecord",
    "SkillDictionaryVersion",
    "SkillIdRegistry",
    "SkillWeightsEpoch",
    "Source",
    "StorageAdmissionReservation",
    "StorageBudgetState",
]
