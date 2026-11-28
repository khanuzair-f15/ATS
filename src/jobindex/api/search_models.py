"""Typed search request and response models conforming to `docs/openapi.yaml`.

Strict public projections: only the fields listed in the OpenAPI schemas are
returned. No private or operational fields (internal UUIDs, original descriptions,
HTML, raw payloads, salary_raw, operational metadata, search_tsv) are exposed.

Monetary values use `Decimal` to avoid floating-point precision loss and are
serialized as lossless decimal strings.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Self, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)
from pydantic.types import StringConstraints

from jobindex.db.enums import (
    EmploymentType as DBEmploymentType,
)
from jobindex.db.enums import (
    RemoteStatus as DBRemoteStatus,
)
from jobindex.db.enums import (
    SalaryPeriod as DBSalaryPeriod,
)

# ---------------------------------------------------------------------------
# Shared constrained types
# ---------------------------------------------------------------------------

DecimalStr = Annotated[
    str,
    StringConstraints(pattern=r"^\d{1,10}(\.\d{1,2})?$", strip_whitespace=True),
]
"""Lossless decimal string bounded to numeric(12,2): up to 12 digits, 2 decimals."""

CurrencyCode = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Z]{3}$", strip_whitespace=True),
]

SafeUrl = Annotated[
    str,
    StringConstraints(
        pattern=r"^https?://[a-zA-Z0-9][a-zA-Z0-9.-]*(?::\d+)?(?:[/?][^\s]*)?$",
        strip_whitespace=True,
    ),
]
"""Conservative public URL: absolute http/https with a host.

No external HTTP requests are made. Rejects javascript:, data:, and other unsafe
schemes, plus relative or malformed URLs.
"""


def _decimal_to_str(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return f"{value:.2f}"


# ---------------------------------------------------------------------------
# Request models (validated query parameters)
# ---------------------------------------------------------------------------

class SearchParams(BaseModel):
    """Validated `GET /v1/jobs` query parameters."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    q: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Keyword over approved indexed fields only.",
    )
    company: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Exact match on normalized company name, trigram fallback.",
    )
    location: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Fuzzy match on structured and raw location.",
    )
    platform: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Filter by source platform key.",
    )
    remote: DBRemoteStatus | None = Field(default=None)
    employment_type: DBEmploymentType | None = Field(default=None)
    salary_min: DecimalStr | None = Field(default=None)
    salary_currency: CurrencyCode | None = Field(default=None)
    salary_period: DBSalaryPeriod | None = Field(default=None)
    posted_after: datetime | None = Field(default=None)
    status: Literal["open"] | None = Field(default=None)
    sort: Literal["relevance", "newest"] = Field(default="newest")
    limit: int = Field(default=20, ge=1, le=50)
    cursor: str | None = Field(default=None, min_length=1, max_length=2048)

    @model_validator(mode="after")
    def _validate_salary_together(self) -> Self:
        """salary_min, salary_currency and salary_period must be supplied together."""
        fields = [
            self.salary_min is not None,
            self.salary_currency is not None,
            self.salary_period is not None,
        ]
        if any(fields) and not all(fields):
            raise ValueError(
                "salary_min, salary_currency and salary_period must be supplied together."
            )
        # salary_period 'unknown' is a stored DB value only; rejected for filtering.
        if (
            self.salary_period is not None
            and self.salary_period == DBSalaryPeriod.UNKNOWN
        ):
            raise ValueError(
                "salary_period 'unknown' is not valid for salary-floor filtering."
            )
        return self

    @model_validator(mode="after")
    def _validate_relevance_requires_q(self) -> Self:
        """Relevance sort requires a non-empty keyword query."""
        if self.sort == "relevance" and not self.q:
            raise ValueError("relevance sort requires a non-empty keyword query `q`.")
        return self




class SourceParams(BaseModel):
    """Validated `GET /v1/sources` query parameters."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    platform: str | None = Field(
        default=None, min_length=1, max_length=100
    )
    limit: int = Field(default=20, ge=1, le=50)
    cursor: str | None = Field(default=None, min_length=1, max_length=2048)


# ---------------------------------------------------------------------------
# Response models (strict public projections)
# ---------------------------------------------------------------------------


class Location(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: str | None = None
    region: str | None = None
    country_code: str | None = None
    raw: str | None = None


    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        return {key: value for key, value in handler(self).items() if value is not None}


class Salary(BaseModel):
    """Normalized salary. The whole object is nullable when nothing is known.

    `currency` and `period` are required together whenever a Salary object is
    present; `min` is optional and nullable (partially known salary). Unknown
    salary never means zero and never matches a salary-floor filter.
    """

    model_config = ConfigDict(extra="forbid")

    min: str | None = Field(default=None, pattern=r"^\d{1,10}(\.\d{1,2})?$")
    max: str | None = Field(default=None, pattern=r"^\d{1,10}(\.\d{1,2})?$")
    currency: CurrencyCode
    period: DBSalaryPeriod
    is_estimated: bool = False


class SourceAttribution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    source_key: str
    platform_key: str
    platform_display_name: str
    employer_display_name: str | None = None
    is_active: bool
    apply_url: SafeUrl | None = None
    apply_urls: list[SafeUrl] = Field(default_factory=list)
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None


class JobOccurrence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    source_key: str
    platform_key: str
    platform_display_name: str
    employer_display_name: str | None = None
    source_url: SafeUrl
    apply_url: SafeUrl | None = None
    apply_urls: list[SafeUrl] = Field(default_factory=list)
    title_as_posted: str
    location_as_posted: str | None = None
    first_seen_at: datetime
    last_seen_at: datetime
    is_active: bool


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    company: str
    company_normalized: str | None = None
    location: Location | None = None
    remote_status: DBRemoteStatus | None = None
    employment_type: DBEmploymentType | None = None
    salary: Salary | None = None
    posted_at: datetime | None = None
    first_seen_at: datetime | None = None
    apply_url: SafeUrl | None = None
    source_attribution: list[SourceAttribution] = Field(default_factory=list)
    status: Literal["open"] = "open"


class JobDetail(BaseModel):
    """Strict public projection for a single canonical job (OpenAPI JobDetail).

    Adds `occurrences` to the Job projection. Only the fields listed above are
    returned; private fields are never exposed.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    company: str
    company_normalized: str | None = None
    location: Location | None = None
    remote_status: DBRemoteStatus | None = None
    employment_type: DBEmploymentType | None = None
    salary: Salary | None = None
    posted_at: datetime | None = None
    first_seen_at: datetime | None = None
    apply_url: SafeUrl | None = None
    source_attribution: list[SourceAttribution] = Field(default_factory=list)
    status: Literal["open"] = "open"
    occurrences: list[JobOccurrence] = Field(default_factory=list)


class JobPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jobs: list[Job] = Field(default_factory=list)
    next_cursor: str | None = None
    page_size: int = Field(ge=1, le=50)
    total_returned: int = Field(ge=0)


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    platform_key: str
    platform_display_name: str
    employer_display_name: str | None = None
    original_source_url: SafeUrl
    primary_apply_url: SafeUrl
    publication_status: Literal["approved"] = "approved"
    live_occurrence_count: int | None = Field(default=None, ge=0)
    """Eligible live occurrence count for this source.

    Omitted (None) from serialization when not computed. The OpenAPI contract
    permits omission (not required, not nullable); null is never serialized.
    Accurate per-source counts require source-specific URL eligibility
    evaluation, which is expensive; omission is preferred over an inaccurate
    count derived from `apply_urls[1] IS NOT NULL` alone (that condition does
    not prove URL eligibility).
    """

    @model_serializer(mode="wrap")
    def _serialize(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        """Serialize, dropping `live_occurrence_count` when None.

        The OpenAPI schema does not list `live_occurrence_count` as required
        and does not mark it nullable, so null must never be serialized;
        omission is used instead. Other nullable fields (e.g.
        `employer_display_name`) are preserved.
        """
        data = cast(dict[str, Any], handler(self))
        if data.get("live_occurrence_count") is None:
            data.pop("live_occurrence_count", None)
        return data


class SourceList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sources: list[Source] = Field(default_factory=list)
    next_cursor: str | None = None
    page_size: int = Field(ge=1, le=50)


class CoverageReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platforms_covered: int = Field(ge=0)
    allowlist_state: Literal["deny_by_default"] = "deny_by_default"
    generated_at: datetime
    required_ats_platforms: int = Field(ge=0)
    required_job_boards: int = Field(ge=0)
    required_total_platforms: int = Field(ge=0)
    implemented_platforms: int = Field(ge=0)
    tested_platforms: int = Field(ge=0)
    live_verified_platforms: int = Field(ge=0)
    live_verified_tenants: int = Field(ge=0)
    evidence_timestamp: datetime
    public_inventory_stats: dict[str, Any] | None = None


class Error(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error: str
    message: str
    request_id: str


# ---------------------------------------------------------------------------
# Salary domain helpers (Decimal, no float precision loss)
# ---------------------------------------------------------------------------


class SalaryDomain(BaseModel):
    """In-memory salary domain model built from DB rows.

    Keeps Decimal values internally and exposes lossless string serialization for
    the public `Salary` response.
    """

    model_config = ConfigDict(extra="forbid")

    min: Decimal | None = None
    max: Decimal | None = None
    currency: str | None = None
    period: DBSalaryPeriod | None = None
    is_estimated: bool = False

    def is_fully_known(self) -> bool:
        return self.min is not None and self.currency is not None and self.period is not None

    def is_unknown(self) -> bool:
        return self.min is None and self.max is None and self.currency is None

    def to_public(self) -> Salary | None:
        """Convert to the public (nullable) Salary projection.

        Returns None when no salary is known at all. A partially known salary
        (currency+period known, min unknown) is represented with min: null.
        """
        if self.is_unknown():
            return None
        if self.currency is None or self.period is None:
            return None
        return Salary(
            min=_decimal_to_str(self.min),
            max=_decimal_to_str(self.max),
            currency=self.currency,
            period=self.period,
            is_estimated=self.is_estimated,
        )

    def matches_floor(self, floor: Decimal, currency: str, period: DBSalaryPeriod) -> bool:
        """True when this salary satisfies a salary-floor filter.

        Only non-estimated salaries with a known min, matching currency and period
        match. Unknown salary never matches.
        """
        if self.is_estimated:
            return False
        if self.min is None:
            return False
        if self.currency != currency:
            return False
        if self.period != period:
            return False
        return self.min >= floor
