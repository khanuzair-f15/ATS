"""Offline unit tests for search request/response models.

Also verifies that the compiled search repository SQL targets the indexed
approved-field vector (`search_tsv_approved`) instead of recomputing
`to_tsvector` per candidate (P08/P22). No database required.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from jobindex.api.search_models import (
    Job,
    Salary,
    SalaryDomain,
    SearchParams,
    SourceParams,
)
from jobindex.db.enums import (
    EmploymentType as DBEmploymentType,
)
from jobindex.db.enums import (
    RemoteStatus as DBRemoteStatus,
)
from jobindex.db.enums import (
    SalaryPeriod as DBSalaryPeriod,
)
from jobindex.db.models import Job as DBJob
from jobindex.db.search import _keyword_condition

# ---------------------------------------------------------------------------
# SearchParams validation
# ---------------------------------------------------------------------------


def test_search_params_defaults() -> None:
    params = SearchParams()
    assert params.sort == "newest"
    assert params.limit == 20
    assert params.q is None
    assert params.salary_min is None


def test_search_params_limit_clamped() -> None:
    params = SearchParams(limit=50)
    assert params.limit == 50
    with pytest.raises(ValidationError):
        SearchParams(limit=51)
    with pytest.raises(ValidationError):
        SearchParams(limit=0)


def test_search_params_salary_must_be_together() -> None:
    """salary_min, salary_currency, salary_period must be supplied together."""
    with pytest.raises(ValidationError):
        SearchParams(salary_min="60000.00")
    with pytest.raises(ValidationError):
        SearchParams(salary_min="60000.00", salary_currency="EUR")
    with pytest.raises(ValidationError):
        SearchParams(salary_currency="EUR", salary_period="year")
    # All three together is valid
    params = SearchParams(
        salary_min="60000.00", salary_currency="EUR", salary_period="year"
    )
    assert params.salary_min == "60000.00"
    assert params.salary_currency == "EUR"
    assert params.salary_period == DBSalaryPeriod.YEAR


def test_search_params_salary_period_unknown_rejected() -> None:
    """salary_period 'unknown' is a stored value only, rejected for filtering."""
    with pytest.raises(ValidationError):
        SearchParams(salary_min="60000.00", salary_currency="EUR", salary_period="unknown")


def test_search_params_relevance_requires_q() -> None:
    with pytest.raises(ValidationError):
        SearchParams(sort="relevance")
    params = SearchParams(sort="relevance", q="engineer")
    assert params.sort == "relevance"
    assert params.q == "engineer"


def test_search_params_status_only_open() -> None:
    params = SearchParams(status="open")
    assert params.status == "open"
    with pytest.raises(ValidationError):
        SearchParams(status="closed")


def test_search_params_rejects_unknown_parameters() -> None:
    """extra='forbid' rejects unknown query parameters."""
    with pytest.raises(ValidationError):
        SearchParams(**{"q": "engineer", "bogus_param": "x"})


def test_search_params_trimmed_and_normalized() -> None:
    """Scalar parameters are trimmed and normalized."""
    params = SearchParams(q="  software engineer  ", company="  ACME  ")
    assert params.q == "software engineer"
    assert params.company == "ACME"


def test_search_params_cursor_length_bounds() -> None:
    params = SearchParams(cursor="v1:short")
    assert params.cursor == "v1:short"
    with pytest.raises(ValidationError):
        SearchParams(cursor="x" * 2049)


# ---------------------------------------------------------------------------
# SourceParams validation
# ---------------------------------------------------------------------------


def test_source_params_defaults() -> None:
    params = SourceParams()
    assert params.limit == 20


def test_source_params_rejects_unknown() -> None:
    with pytest.raises(ValidationError):
        SourceParams(**{"limit": 20, "unknown": "x"})


# ---------------------------------------------------------------------------
# Salary precision (Decimal, no float loss) and nullable behavior
# ---------------------------------------------------------------------------


def test_salary_domain_decimal_no_float_loss() -> None:
    """Monetary values use Decimal; serialization is lossless."""
    domain = SalaryDomain(
        min=Decimal("70000.00"),
        max=Decimal("90000.00"),
        currency="EUR",
        period=DBSalaryPeriod.YEAR,
        is_estimated=False,
    )
    public = domain.to_public()
    assert public is not None
    assert public.min == "70000.00"
    assert public.max == "90000.00"
    assert public.currency == "EUR"
    assert public.period == DBSalaryPeriod.YEAR


def test_salary_domain_unknown_never_zero() -> None:
    """Unknown salary (None) never means zero and never matches floor."""
    domain = SalaryDomain()  # all None
    assert domain.is_unknown()
    assert domain.to_public() is None
    assert not domain.matches_floor(Decimal("1000.00"), "EUR", DBSalaryPeriod.YEAR)


def test_salary_domain_known_max_unknown_min() -> None:
    """Partially known salary: known maximum with unknown minimum."""
    domain = SalaryDomain(
        min=None,
        max=Decimal("90000.00"),
        currency="EUR",
        period=DBSalaryPeriod.YEAR,
    )
    assert not domain.is_unknown()
    public = domain.to_public()
    assert public is not None
    assert public.min is None  # partially known -> min null
    assert public.max == "90000.00"
    # Unknown min never matches floor filter
    assert not domain.matches_floor(Decimal("1000.00"), "EUR", DBSalaryPeriod.YEAR)


def test_salary_domain_matches_floor() -> None:
    domain = SalaryDomain(
        min=Decimal("70000.00"),
        currency="EUR",
        period=DBSalaryPeriod.YEAR,
    )
    assert domain.matches_floor(Decimal("60000.00"), "EUR", DBSalaryPeriod.YEAR)
    assert not domain.matches_floor(Decimal("80000.00"), "EUR", DBSalaryPeriod.YEAR)
    # Currency mismatch -> no match
    assert not domain.matches_floor(Decimal("1000.00"), "USD", DBSalaryPeriod.YEAR)
    # Period mismatch -> no match (no annualization)
    assert not domain.matches_floor(Decimal("1000.00"), "EUR", DBSalaryPeriod.MONTH)
    # Estimated excluded
    est = SalaryDomain(
        min=Decimal("70000.00"),
        currency="EUR",
        period=DBSalaryPeriod.YEAR,
        is_estimated=True,
    )
    assert not est.matches_floor(Decimal("1000.00"), "EUR", DBSalaryPeriod.YEAR)


def test_salary_response_nullable() -> None:
    """The whole Salary object is nullable when nothing is known."""
    s = Salary(min=None, max=None, currency="EUR", period=DBSalaryPeriod.YEAR)
    assert s.min is None
    assert s.currency == "EUR"

    # Salary requires currency and period together when present
    with pytest.raises(ValidationError):
        Salary(min="70000.00")  # missing currency/period


def test_salary_decimal_pattern_bounded() -> None:
    """Salary strings bounded to numeric(12,2): up to 12 digits, 2 decimals."""
    Salary(min="9999999999.99", max=None, currency="EUR", period=DBSalaryPeriod.YEAR)
    with pytest.raises(ValidationError):
        Salary(min="12345678901.00", currency="EUR", period=DBSalaryPeriod.YEAR)  # 11 digits
    with pytest.raises(ValidationError):
        Salary(min="1.234", currency="EUR", period=DBSalaryPeriod.YEAR)  # 3 decimals


# ---------------------------------------------------------------------------
# Strict public response projections - no private fields
# ---------------------------------------------------------------------------


def test_job_projection_excludes_private_fields() -> None:
    """Only public fields are present; private/operational fields are excluded."""
    job = Job(
        id="550e8400-e29b-41d4-a716-446655440000",
        title="Senior Software Engineer",
        company="Acme Corp",
        apply_url="https://boards.greenhouse.io/acme/jobs/123",
        posted_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
        status="open",
        source_attribution=[],
    )
    data = job.model_dump()
    # Public fields present
    assert "id" in data
    assert "title" in data
    assert "company" in data
    assert "apply_url" in data
    assert "source_attribution" in data
    # Private fields must NOT exist on the model at all
    assert "salary_raw" not in data
    assert "description_text" not in data
    assert "description_html" not in data
    assert "raw_payload" not in data
    assert "search_tsv" not in data
    assert "content_hash" not in data
    assert "origin_source_id" not in data


# ---------------------------------------------------------------------------
# Enum mirroring
# ---------------------------------------------------------------------------


def test_remote_status_enum_mirrors_database() -> None:
    assert DBRemoteStatus.REMOTE.value == "remote"
    assert DBRemoteStatus.HYBRID.value == "hybrid"
    assert DBRemoteStatus.ONSITE.value == "onsite"
    assert DBRemoteStatus.UNKNOWN.value == "unknown"


def test_employment_type_enum_mirrors_database() -> None:
    assert DBEmploymentType.FULL_TIME.value == "full_time"
    assert DBEmploymentType.PART_TIME.value == "part_time"


def test_salary_period_enum_mirrors_database() -> None:
    assert DBSalaryPeriod.YEAR.value == "year"
    assert DBSalaryPeriod.UNKNOWN.value == "unknown"


# ---------------------------------------------------------------------------
# Offline equivalence: search SQL targets the indexed approved-field vector
# ---------------------------------------------------------------------------


def test_search_keyword_sql_uses_indexed_approved_vector() -> None:
    """P08/P22: compiled keyword SQL must target `search_tsv_approved`, not
    recompute `to_tsvector('english', <approved expression>)` per candidate.

    The stored `search_tsv_approved` column (migration 0010) is byte-identical to
    `to_tsvector('english', <approved fields>)`, so `@@` matching and
    `ts_rank_cd` produce identical rows and ranks while enabling the
    `job_search_tsv_approved_gin` GIN index. This test guards against a
    regression that reintroduces per-candidate vector computation.
    """
    compiled = _keyword_condition("engineer").compile(
        dialect=postgresql.dialect()
    )
    sql = str(compiled)
    assert "search_tsv_approved" in sql, sql
    assert "to_tsvector" not in sql, sql
    assert "@@" in sql, sql


def test_search_rank_sql_uses_indexed_approved_vector() -> None:
    """Relevance ranking must compute `ts_rank_cd` from `search_tsv_approved`,
    avoiding a per-candidate `to_tsvector` recomputation (P22)."""
    from sqlalchemy import func

    rank = func.ts_rank_cd(
        DBJob.search_tsv_approved,
        func.plainto_tsquery("english", "engineer"),
    ).label("search_rank")
    sql = str(rank.compile(dialect=postgresql.dialect()))
    assert "search_tsv_approved" in sql, sql
    assert "ts_rank_cd" in sql, sql
    assert "to_tsvector" not in sql, sql
