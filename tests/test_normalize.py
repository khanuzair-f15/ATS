"""Normalization tests (contract C-2): pure, no DB, no network.

Covers the salary/location/remote/employment matrices, honest-null cases
(unparseable input stays None/UNKNOWN, never guessed), company and
timestamp handling, HTML-to-text, and realistic Greenhouse fixture payloads.
"""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError, dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from jobindex.connectors.base import RawPosting
from jobindex.connectors.greenhouse import GreenhousePosting, _description
from jobindex.db.enums import EmploymentType, RemoteStatus, SalaryPeriod
from jobindex.normalize import NormalizedPosting, normalize_company, normalize_posting

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "greenhouse"


def make_posting(**overrides: object) -> RawPosting:
    fields: dict[str, object] = {
        "external_id": "1",
        "title": "Engineer",
        "source_url": "https://example.com/jobs/1",
        "apply_urls": ("https://example.com/apply/1",),
    }
    fields.update(overrides)
    return RawPosting(**fields)  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class C1Posting(RawPosting):
    """RawPosting plus the C-1 extension fields (parallel track)."""

    company_raw: str | None = None
    employment_type_raw: str | None = None
    remote_raw: str | None = None
    updated_at_raw: str | None = None


def salary(text: str | None = None, **overrides: object) -> NormalizedPosting:
    return normalize_posting(make_posting(salary_raw=text, **overrides))


# ---------------------------------------------------------------------------
# Salary matrix
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "low", "high", "currency", "period", "estimated"),
    [
        ("$120,000 - $150,000", "120000", "150000", "USD", SalaryPeriod.UNKNOWN, False),
        ("$120,000 - $150,000 per year", "120000", "150000", "USD", SalaryPeriod.YEAR, False),
        ("120k-150k USD", "120000", "150000", "USD", SalaryPeriod.UNKNOWN, False),
        ("120k - 150k USD annually", "120000", "150000", "USD", SalaryPeriod.YEAR, False),
        ("€60.000", "60000", "60000", "EUR", SalaryPeriod.UNKNOWN, False),
        ("€60.000 - €75.000 per annum", "60000", "75000", "EUR", SalaryPeriod.YEAR, False),
        ("$25.50/hr", "25.50", "25.50", "USD", SalaryPeriod.HOUR, False),
        ("$25 - $30 per hour", "25", "30", "USD", SalaryPeriod.HOUR, False),
        ("£3,500 per month", "3500", "3500", "GBP", SalaryPeriod.MONTH, False),
        ("$120k+", "120000", None, "USD", SalaryPeriod.UNKNOWN, False),
        ("From $120k", "120000", None, "USD", SalaryPeriod.UNKNOWN, False),
        ("Up to $150k", None, "150000", "USD", SalaryPeriod.UNKNOWN, False),
        ("Estimated $100k - $120k", "100000", "120000", "USD", SalaryPeriod.UNKNOWN, True),
        ("~$100k", "100000", "100000", "USD", SalaryPeriod.UNKNOWN, True),
        ("$1.2M", "1200000", "1200000", "USD", SalaryPeriod.UNKNOWN, False),
        (
            "INR 12,00,000 - 15,00,000 per year",
            "1200000", "1500000", "INR", SalaryPeriod.YEAR, False,
        ),
        ("A$100k - A$120k", "100000", "120000", "AUD", SalaryPeriod.UNKNOWN, False),
        ("$150k - $120k", "120000", "150000", "USD", SalaryPeriod.UNKNOWN, False),  # swapped
        ("Salary (2024): $120k - $150k", "120000", "150000", "USD", SalaryPeriod.UNKNOWN, False),
        # Connector-composed structured strings: only the second bound is
        # currency-adjacent, but the plain first bound is range-joined.
        ("150000-190000 USD per year", "150000", "190000", "USD", SalaryPeriod.YEAR, False),
        ("150000 EUR - 190000 per year", "150000", "190000", "EUR", SalaryPeriod.YEAR, False),
        ("from 25.5 USD per hour", "25.5", None, "USD", SalaryPeriod.HOUR, False),
        ("up to 90000 EUR per year", None, "90000", "EUR", SalaryPeriod.YEAR, False),
    ],
)
def test_salary_matrix(
    text: str,
    low: str | None,
    high: str | None,
    currency: str,
    period: SalaryPeriod,
    estimated: bool,
) -> None:
    result = salary(text)
    assert result.salary_min == (Decimal(low) if low else None)
    assert result.salary_max == (Decimal(high) if high else None)
    assert result.salary_currency == currency
    assert result.salary_period is period
    assert result.salary_is_estimated is estimated


@pytest.mark.parametrize(
    "text",
    [
        "120000 - 150000",  # no currency evidence: amounts cannot persist (DB CHECK)
        "Competitive salary",
        "DOE",
        "$120k - $150k or €100k",  # conflicting currencies
        "$50/hr or $100,000/year",  # conflicting periods
        "$120k base plus $30k bonus",  # two amounts, no range separator
        "¥8000000",  # ¥ is JPY-or-CNY ambiguous
        "",
    ],
)
def test_salary_honest_null(text: str) -> None:
    result = salary(text)
    assert result.salary_min is None
    assert result.salary_max is None
    assert result.salary_currency is None
    assert result.salary_period is SalaryPeriod.UNKNOWN
    assert result.salary_is_estimated is False


def test_salary_structured_raw_fields() -> None:
    result = normalize_posting(
        make_posting(
            raw={
                "salary_min": 90000,
                "salary_max": 110000,
                "salary_currency": "usd",
                "salary_period": "year",
            }
        )
    )
    assert (result.salary_min, result.salary_max) == (Decimal("90000"), Decimal("110000"))
    assert result.salary_currency == "USD"
    assert result.salary_period is SalaryPeriod.YEAR


def test_salary_raw_text_and_metadata_fallbacks() -> None:
    from_text = normalize_posting(make_posting(raw={"compensation": "$80k - $100k"}))
    assert from_text.salary_min == Decimal("80000")
    from_metadata = normalize_posting(
        make_posting(raw={"metadata": [{"name": "Salary", "value": "$90k-$110k"}]})
    )
    assert from_metadata.salary_max == Decimal("110000")


def test_salary_raw_takes_precedence_over_raw_dict() -> None:
    result = salary("$50k", raw={"salary_min": 1, "salary_currency": "EUR"})
    assert result.salary_currency == "USD"
    assert result.salary_min == Decimal("50000")


# ---------------------------------------------------------------------------
# Location matrix
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("location", "city", "region", "country"),
    [
        ("San Francisco, CA", "San Francisco", "CA", "US"),
        ("Austin, Texas", "Austin", "Texas", "US"),
        ("Berlin, Germany", "Berlin", None, "DE"),
        ("London, UK", "London", None, "GB"),
        ("Toronto, CA", "Toronto", None, "CA"),  # known city disambiguates CA
        ("Toronto, ON", "Toronto", "ON", "CA"),
        ("Berlin, DE", "Berlin", None, "DE"),
        ("Wilmington, DE", "Wilmington", "DE", "US"),
        ("Bangalore, IN", "Bangalore", None, "IN"),
        ("New York, NY, USA", "New York", "NY", "US"),
        ("Remote - US", None, None, "US"),
        ("Remote - IN", None, None, "IN"),
        ("Hybrid (Berlin)", "Berlin", None, "DE"),
        ("Berlin (Hybrid)", "Berlin", None, "DE"),
        ("London", "London", None, "GB"),
        ("Munich, Bavaria", "Munich", "Bavaria", "DE"),
        ("San Francisco, CA | New York, NY", "San Francisco", "CA", "US"),
        ("Sample location 2", "Sample location 2", None, None),
        ("EMEA", None, None, None),
        ("Remote", None, None, None),
        ("IN", None, "IN", None),  # state-or-country ambiguous alone: no guess
    ],
)
def test_location_matrix(
    location: str, city: str | None, region: str | None, country: str | None
) -> None:
    result = normalize_posting(make_posting(location_raw=location))
    assert result.city_raw == city
    assert result.region_raw == region
    assert result.country_code == country
    assert result.location_raw == location  # raw always preserved


def test_location_missing_is_honest_null() -> None:
    result = normalize_posting(make_posting())
    assert result.city_raw is None
    assert result.region_raw is None
    assert result.country_code is None
    assert result.location_raw is None


def test_location_raw_dict_fallback() -> None:
    result = normalize_posting(make_posting(raw={"location": {"name": "Paris, France"}}))
    assert result.city_raw == "Paris"
    assert result.country_code == "FR"


# ---------------------------------------------------------------------------
# Remote status
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("location", "title", "expected"),
    [
        ("Remote - US", "Engineer", RemoteStatus.REMOTE),
        ("Hybrid (Berlin)", "Engineer", RemoteStatus.HYBRID),
        ("On-site - Austin, TX", "Engineer", RemoteStatus.ONSITE),
        ("Berlin, Germany", "Engineer (Remote)", RemoteStatus.REMOTE),
        ("Remote/Hybrid", "Engineer", RemoteStatus.UNKNOWN),  # conflicting markers
        ("Hybrid - Berlin", "Engineer (Remote)", RemoteStatus.UNKNOWN),  # conflict
        ("Berlin, Germany", "Engineer", RemoteStatus.UNKNOWN),
        (None, "Engineer", RemoteStatus.UNKNOWN),
    ],
)
def test_remote_from_location_and_title(
    location: str | None, title: str, expected: RemoteStatus
) -> None:
    result = normalize_posting(make_posting(location_raw=location, title=title))
    assert result.remote_status is expected


@pytest.mark.parametrize(
    ("remote_raw", "expected"),
    [
        ("Remote", RemoteStatus.REMOTE),
        ("OnSite", RemoteStatus.ONSITE),
        ("Hybrid", RemoteStatus.HYBRID),
        ("true", RemoteStatus.REMOTE),
        ("false", RemoteStatus.UNKNOWN),  # not-remote does not prove onsite
        ("Flexible", RemoteStatus.UNKNOWN),
    ],
)
def test_remote_raw_field(remote_raw: str, expected: RemoteStatus) -> None:
    posting = C1Posting(
        external_id="1",
        title="Engineer",
        source_url="https://example.com/jobs/1",
        apply_urls=(),
        location_raw="Berlin, Germany",
        remote_raw=remote_raw,
    )
    assert normalize_posting(posting).remote_status is expected


# ---------------------------------------------------------------------------
# Employment type
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Full-Time", EmploymentType.FULL_TIME),
        ("FullTime", EmploymentType.FULL_TIME),
        ("FT", EmploymentType.FULL_TIME),
        ("Part Time", EmploymentType.PART_TIME),
        ("Contract", EmploymentType.CONTRACT),
        ("Contractor", EmploymentType.CONTRACT),
        ("Freelance", EmploymentType.CONTRACT),
        ("Temporary", EmploymentType.TEMPORARY),
        ("Seasonal", EmploymentType.TEMPORARY),
        ("Fixed-term", EmploymentType.TEMPORARY),
        ("Internship", EmploymentType.INTERNSHIP),
        ("Intern", EmploymentType.INTERNSHIP),
        ("Volunteer", EmploymentType.VOLUNTEER),
        ("Per Diem", EmploymentType.PER_DIEM),
        ("PRN", EmploymentType.PER_DIEM),
        ("Permanent", EmploymentType.UNKNOWN),
        ("Full-time Contract", EmploymentType.UNKNOWN),  # conflicting markers
        ("", EmploymentType.UNKNOWN),
    ],
)
def test_employment_type_field(value: str, expected: EmploymentType) -> None:
    posting = C1Posting(
        external_id="1",
        title="Engineer",
        source_url="https://example.com/jobs/1",
        apply_urls=(),
        employment_type_raw=value,
    )
    assert normalize_posting(posting).employment_type is expected


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Software Engineering Intern", EmploymentType.INTERNSHIP),
        ("Engineer (Contract)", EmploymentType.CONTRACT),
        ("Contract Manager", EmploymentType.UNKNOWN),  # job function, not a marker
        ("Part-time Nurse", EmploymentType.PART_TIME),
        ("Engineer", EmploymentType.UNKNOWN),
    ],
)
def test_employment_type_title_fallback(title: str, expected: EmploymentType) -> None:
    assert normalize_posting(make_posting(title=title)).employment_type is expected


def test_employment_type_raw_dict_fallback() -> None:
    result = normalize_posting(make_posting(raw={"employment_type": "Part-time"}))
    assert result.employment_type is EmploymentType.PART_TIME


# ---------------------------------------------------------------------------
# Company
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Acme, Inc.", "acme"),
        ("ACME LLC", "acme"),
        ("Globex GmbH", "globex"),
        ("Johnson & Johnson", "johnson and johnson"),
        ("The Coca-Cola Company", "coca cola"),
        ("McDonald's", "mcdonalds"),
        ("Initech", "initech"),
        ("", ""),
    ],
)
def test_normalize_company(name: str, expected: str) -> None:
    assert normalize_company(name) == expected


def test_company_source_priority() -> None:
    c1 = C1Posting(
        external_id="1",
        title="Engineer",
        source_url="https://example.com/jobs/1",
        apply_urls=(),
        company_raw="C1 Corp",
    )
    assert normalize_posting(c1, company_fallback="Fallback").company == "C1 Corp"
    fallback = normalize_posting(make_posting(), company_fallback="Fallback Inc")
    assert fallback.company == "Fallback Inc"
    unknown = normalize_posting(make_posting())
    assert unknown.company == ""
    assert unknown.company_normalized == ""


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2025-01-28T18:57:29-05:00", datetime(2025, 1, 28, 23, 57, 29, tzinfo=UTC)),
        ("2024-01-15T10:00:00Z", datetime(2024, 1, 15, 10, 0, tzinfo=UTC)),
        ("2024-01-15T15:30:00+05:30", datetime(2024, 1, 15, 10, 0, tzinfo=UTC)),
        ("1705320000", datetime(2024, 1, 15, 12, 0, tzinfo=UTC)),  # epoch seconds
        ("1705320000000", datetime(2024, 1, 15, 12, 0, tzinfo=UTC)),  # epoch ms
        ("Mon, 15 Jan 2024 10:00:00 GMT", datetime(2024, 1, 15, 10, 0, tzinfo=UTC)),
        ("Mon, 15 Jan 2024 15:30:00 +0530", datetime(2024, 1, 15, 10, 0, tzinfo=UTC)),
    ],
)
def test_posted_at_parsing(raw: str, expected: datetime) -> None:
    assert normalize_posting(make_posting(posted_at_raw=raw)).posted_at == expected


@pytest.mark.parametrize(
    "raw",
    ["2024-01-15T10:00:00", "2024-01-15", "not a date", "", "15/01/2024"],
)
def test_posted_at_honest_null(raw: str) -> None:
    # Naive timestamps have no knowable instant; never guess a zone.
    assert normalize_posting(make_posting(posted_at_raw=raw)).posted_at is None


def test_updated_at_is_not_posted_at() -> None:
    posting = C1Posting(
        external_id="1",
        title="Engineer",
        source_url="https://example.com/jobs/1",
        apply_urls=(),
        updated_at_raw="2024-01-15T10:00:00Z",
    )
    assert normalize_posting(posting).posted_at is None


# ---------------------------------------------------------------------------
# Description HTML -> text
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<p>Hello</p><p>World</p>", "Hello\nWorld"),
        ("<p>Build</p><script>bad()</script><style>x{}</style>", "Build"),
        ("Line one<br>Line two", "Line one\nLine two"),
        ("Fish &amp; Chips", "Fish & Chips"),
        ("Plain text role", "Plain text role"),
        ("", ""),
        ("<ul><li>One</li><li>Two</li></ul>", "One\nTwo"),
    ],
)
def test_description_html_to_text(html: str, expected: str) -> None:
    assert normalize_posting(make_posting(description_html=html)).description_text == expected


# ---------------------------------------------------------------------------
# Greenhouse fixtures (realistic payloads)
# ---------------------------------------------------------------------------


def _greenhouse_posting(job: dict[str, object]) -> GreenhousePosting:
    location = job.get("location")
    return GreenhousePosting(
        external_id=str(job["id"]),
        title=str(job["title"]).strip(),
        source_url=f"https://job-boards.greenhouse.io/atlas/jobs/{job['id']}",
        apply_urls=(str(job["absolute_url"]),) if job.get("absolute_url") else (),
        description_html=_description(job.get("content")),  # type: ignore[arg-type]
        location_raw=(location or {}).get("name") if isinstance(location, dict) else None,
        posted_at_raw=job.get("first_published"),  # type: ignore[arg-type]
        updated_at_raw=job.get("updated_at"),  # type: ignore[arg-type]
        internal_job_id=job.get("internal_job_id"),  # type: ignore[arg-type]
        company_name=job.get("company_name"),  # type: ignore[arg-type]
        departments=(),
        offices=(),
        raw=job,
        tenant_key="atlas",
        source_id="atlas",
    )


def test_greenhouse_atlas_fixture() -> None:
    body = json.loads((FIXTURES / "atlas.json").read_text(encoding="utf-8"))
    result = normalize_posting(_greenhouse_posting(body["jobs"][0]))
    assert result.title == "Engineer"
    assert result.city_raw == "London"
    assert result.country_code == "GB"
    assert result.description_text == "Build systems"  # script stripped by connector
    assert result.posted_at is None  # fixture has updated_at only: honest null
    assert result.salary_min is None  # Greenhouse carries no salary evidence


def test_greenhouse_figma_fixture() -> None:
    raw = (FIXTURES / "figma_list" / "response.json").read_text(encoding="utf-8")
    body = json.loads(raw)["body"]
    result = normalize_posting(_greenhouse_posting(body["jobs"][0]))
    assert result.company == "Figma"
    assert result.company_normalized == "figma"
    assert result.posted_at == datetime(2025, 1, 28, 23, 57, 29, tzinfo=UTC)
    assert result.description_text.startswith("Synthetic fixture")
    assert result.country_code is None  # "Sample location 2" proves no country


def test_normalized_posting_is_frozen() -> None:
    result = normalize_posting(make_posting())
    with pytest.raises(FrozenInstanceError):
        result.title = "Other"  # type: ignore[misc]


def test_employment_underscore_forms() -> None:
    from jobindex.connectors.base import RawPosting
    from jobindex.db.enums import EmploymentType
    from jobindex.normalize import normalize_posting

    p = RawPosting(
        external_id="1", title="Engineer", source_url="https://x.example/1",
        apply_urls=(), employment_type_raw="full_time",
    )
    assert normalize_posting(p).employment_type is EmploymentType.FULL_TIME
    p2 = RawPosting(
        external_id="1", title="Engineer", source_url="https://x.example/1",
        apply_urls=(), employment_type_raw="fulltime_permanent",
    )
    assert normalize_posting(p2).employment_type is EmploymentType.FULL_TIME


def test_salary_display_suppression_flag() -> None:
    from jobindex.normalize.salary import EMPTY, extract_salary

    raw = {"shouldDisplayCompensationOnJobPostings": False, "compensation": "$100,000 - $120,000"}
    assert extract_salary(None, raw) == EMPTY
    raw2 = {"compensation_visible": False, "compensation": "$100,000"}
    assert extract_salary(None, raw2) == EMPTY


def _ashby_raw(components, **overrides):
    raw = {
        "compensation": {
            "scrapeableCompensationSalarySummary": "$120K - $150K",
            "compensationTiers": [{"components": components}],
        }
    }
    raw.update(overrides)
    return raw


def test_ashby_structured_tier_salary() -> None:
    from jobindex.normalize.salary import EMPTY, extract_salary

    salary_component = {
        "compensationType": "Salary",
        "interval": "1 YEAR",
        "currencyCode": "EUR",
        "minValue": 150000,
        "maxValue": 250000,
    }
    raw = _ashby_raw([salary_component])
    # No salary_raw: the structured tier is the evidence.
    result = extract_salary(None, raw)
    assert (result.salary_min, result.salary_max) == (Decimal("150000"), Decimal("250000"))
    assert result.salary_currency == "EUR" and result.salary_period is SalaryPeriod.YEAR
    # Unparseable salary text falls back to the tier instead of giving up.
    fallback = extract_salary("Competitive salary", raw)
    assert fallback.salary_min == Decimal("150000") and fallback.salary_currency == "EUR"
    # Parseable salary_raw still wins over raw tiers.
    preferred = extract_salary("$50k", raw)
    assert preferred.salary_currency == "USD" and preferred.salary_min == Decimal("50000")
    # Multiple Salary components are ambiguous: no tier mapping, so the
    # scrapeable summary (carried as salary_raw by the connector) parses.
    multi = _ashby_raw([salary_component, {**salary_component, "minValue": 90000}])
    assert extract_salary("$120K - $150K", multi).salary_min == Decimal("120000")
    assert extract_salary(None, multi) == EMPTY
    # Display suppression hides tiers too.
    hidden = _ashby_raw(
        [salary_component], shouldDisplayCompensationOnJobPostings=False
    )
    assert extract_salary(None, hidden) == EMPTY
    # Hourly single-bound tier.
    hourly = _ashby_raw(
        [{**salary_component, "interval": "1 HOUR", "minValue": 25, "maxValue": None,
          "currencyCode": "USD"}]
    )
    hourly_result = extract_salary(None, hourly)
    assert hourly_result.salary_min == Decimal("25") and hourly_result.salary_max is None
    assert hourly_result.salary_period is SalaryPeriod.HOUR
