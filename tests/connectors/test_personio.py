"""Live-capture-derived sanitized fixtures and MockTransport only. No public site calls."""

from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
    classify_error,
)
from jobindex.connectors.personio import PersonioConnector, PersonioPosting, discover_board
from jobindex.db.enums import EmploymentType, RemoteStatus, SalaryPeriod, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "personio"


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.jobs.personio.com",
        "https://acme.jobs.personio.com/",
        "https://acme.jobs.personio.de",
        "https://acme.jobs.personio.com/job/1001",
        "https://acme.jobs.personio.com/job/1001/apply",
        "https://acme.jobs.personio.com/xml",
        "https://pro4all.jobs.personio.com",
    ],
)
def test_discovery(url):
    assert discover_board(url).tenant_key in {"acme", "pro4all"}


def test_discovery_canonicalizes_domain():
    assert discover_board("https://acme.jobs.personio.de/job/9").entry_url == (
        "https://acme.jobs.personio.de"
    )
    assert discover_board("https://acme.jobs.personio.com/xml").entry_url == (
        "https://acme.jobs.personio.com"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://jobs.personio.com",
        "https://acme.jobs.personio.com.evil.test",
        "https://acme.jobs.personio.com@evil.test",
        "https://acme.jobs.personio.com:443",
        "http://acme.jobs.personio.com",
        "https://ACME.jobs.personio.com",
        "https://ac_me.jobs.personio.com",
        "https://-acme.jobs.personio.com",
        "https://acme-.jobs.personio.com",
        "https://acme.personio.com",
        "https://acme.jobs.personio.com/careers",
        "https://acme.jobs.personio.com/job/abc",
        "https://acme.jobs.personio.com/job/0",
        "https://acme.jobs.personio.com?a=b",
        "https://acme.jobs.personio.com#frag",
        "https://acme.jobs.personio.com/a\nb",
    ],
)
def test_reject_unsafe_or_unknown_board(url):
    with pytest.raises(ValueError):
        discover_board(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug="acme", tld="com"):
        tenant = discover_board(f"https://{slug}.jobs.personio.{tld}")
        context = ConnectorContext(
            ConnectorConfig(
                "personio",
                tenant,
                "source-" + slug,
                max_attempts=2,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=20),
                retry_base_wait=0,
                retry_max_wait=1,
                retry_jitter=0,
            )
        )
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
            headers={"Authorization": "Bearer fixture", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return PersonioConnector(context), tenant, client

    return setup


def _feed(handler_bytes):
    return lambda request: httpx.Response(
        200, content=handler_bytes, headers={"Content-Type": "text/xml"}
    )


async def test_mapping(transport):
    calls = []
    board = (FIX / "board.xml").read_bytes()

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        return httpx.Response(200, content=board, headers={"Content-Type": "text/xml"})

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        assert connector.platform_key == "personio"
        assert connector.transport is TransportClass.BOARD_API
        page = await connector.list_page(tenant)
        assert page.is_last and page.next_cursor is None
        assert page.total_expected == 3 and page.http_status == 200
        assert closure_eligible(connector.completeness)
        assert [p.external_id for p in page.postings] == ["1001", "1002", "1003"]

        first, second, third = page.postings
        assert isinstance(first, PersonioPosting)
        assert (first.platform_key, first.tenant_key, first.source_id) == (
            "personio",
            "acme",
            "source-acme",
        )
        assert first.title == "Backend Engineer (m/w/d)"
        assert first.source_url == "https://acme.jobs.personio.com/job/1001"
        assert first.apply_urls == ("https://acme.jobs.personio.com/job/1001",)
        assert first.location_raw == "Berlin; Berlin (Remote); München"
        assert first.company_raw == "Acme GmbH - 1234"
        assert first.employment_type_raw == "part-time"
        assert first.salary_raw == "EUR 36000.00 - 50000.00 yearly"
        assert first.posted_at_raw == "2026-11-02T09:30:00+00:00"
        assert first.updated_at_raw is None and first.remote_raw is None
        assert first.description_html == (
            "Your mission<br>Build systems &amp; tools.<br>Your profile<br>Python<br>PostgreSQL"
        )
        assert "bad()" not in first.description_html
        assert first.raw["schedule"] == "part-time"
        assert first.raw["employmentType"] == "permanent"
        assert first.raw["additionalOffices"] == ["Berlin (Remote)", "München"]
        assert first.raw["salaryInformation"] == {
            "min": "36000.00",
            "max": "50000.00",
            "currencySymbol": "€",
            "currencyCode": "EUR",
            "type": "yearly",
        }
        assert "jobDescriptionCombined" not in first.raw
        sections = first.raw["jobDescriptions"]
        assert [s["name"] for s in sections] == ["Your mission", "Your profile"]
        assert "<strong>systems</strong>" in sections[0]["value"]

        assert second.company_raw == "acme"  # empty subcompany falls back to tenant
        assert second.employment_type_raw == "intern"
        assert second.location_raw == "Woerden; Hybrid"
        assert second.description_html == ""
        assert second.salary_raw is None
        assert second.apply_urls == ("https://acme.jobs.personio.com/job/1002/apply",)
        assert second.raw["jobDescriptions"] == []

        assert third.employment_type_raw == "freelance"
        assert third.salary_raw == "from EUR 3000.00 monthly"
        assert third.apply_urls == ("https://acme.jobs.personio.com/job/1003/apply",)
        assert third.description_html == "About the role<br>Design interfaces for web &amp; mobile."

        assert (await connector.list_page(tenant)).postings == page.postings
    assert calls == ["https://acme.jobs.personio.com/xml"] * 2


async def test_normalization_contract(transport):
    connector, tenant, client = transport(_feed((FIX / "board.xml").read_bytes()))
    async with client:
        first, second, third = (await connector.list_page(tenant)).postings
    n1 = normalize_posting(first, company_fallback="acme")
    assert n1.employment_type is EmploymentType.PART_TIME
    assert n1.remote_status is RemoteStatus.REMOTE
    assert (n1.salary_min, n1.salary_max) == (Decimal("36000.00"), Decimal("50000.00"))
    assert n1.salary_currency == "EUR" and n1.salary_period is SalaryPeriod.YEAR
    assert n1.salary_is_estimated is False
    n2 = normalize_posting(second, company_fallback="acme")
    assert n2.employment_type is EmploymentType.INTERNSHIP
    assert n2.remote_status is RemoteStatus.HYBRID
    assert n2.salary_min is None and n2.salary_currency is None
    n3 = normalize_posting(third, company_fallback="acme")
    assert n3.employment_type is EmploymentType.CONTRACT
    assert n3.salary_min == Decimal("3000.00") and n3.salary_max is None
    assert n3.salary_period is SalaryPeriod.MONTH


async def test_detail_enriches_empty_description_from_english_variant(transport):
    calls = []
    board = (FIX / "board.xml").read_bytes()
    board_en = (FIX / "board-en.xml").read_bytes()

    def handle(request):
        calls.append(str(request.url))
        if "language=en" in str(request.url):
            return httpx.Response(200, content=board_en, headers={"Content-Type": "text/xml"})
        return httpx.Response(200, content=board, headers={"Content-Type": "text/xml"})

    connector, tenant, client = transport(handle)
    async with client:
        postings = (await connector.list_page(tenant)).postings
        detailed = await connector.fetch_detail(tenant, postings[1])
        assert detailed.external_id == "1002" and detailed.title == "Marketing Intern"
        assert detailed.description_html == (
            "Your mission<br>Run campaigns &amp; social content.<br>"
            "Your profile<br>Canva<br>Copywriting"
        )
        assert detailed.raw["jobDescriptions"][0]["name"] == "Your mission"
        # A posting that already has a description needs no second request.
        same = await connector.fetch_detail(tenant, postings[0])
        assert same is postings[0]
    assert calls == [
        "https://acme.jobs.personio.com/xml",
        "https://acme.jobs.personio.com/xml?language=en",
    ]


async def test_detail_returns_listing_posting_when_variant_lacks_it(transport):
    board = (FIX / "board.xml").read_bytes()
    empty = (FIX / "empty.xml").read_bytes()

    def handle(request):
        body = empty if "language=en" in str(request.url) else board
        return httpx.Response(200, content=body, headers={"Content-Type": "text/xml"})

    connector, tenant, client = transport(handle)
    async with client:
        postings = (await connector.list_page(tenant)).postings
        assert await connector.fetch_detail(tenant, postings[1]) is postings[1]


async def test_de_domain_preserved(transport):
    board = (FIX / "board.xml").read_bytes().replace(b"personio.com", b"personio.de")
    connector, tenant, client = transport(_feed(board), tld="de")
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings[0].source_url == "https://acme.jobs.personio.de/job/1001"
        assert page.postings[0].apply_urls == ("https://acme.jobs.personio.de/job/1001",)
        assert page.postings[1].apply_urls == ("https://acme.jobs.personio.de/job/1002/apply",)


async def test_empty_board_is_complete(transport):
    connector, tenant, client = transport(_feed((FIX / "empty.xml").read_bytes()))
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.total_expected == 0


@pytest.mark.parametrize("fixture", ["malformed.xml", "xxe.xml"])
async def test_malformed_and_xxe_rejected(transport, fixture):
    connector, tenant, client = transport(_feed((FIX / fixture).read_bytes()))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"
        assert "root:" not in str(exc.value) and "PWNED" not in str(exc.value)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"not xml at all",
        b"<!DOCTYPE html><html><body>Page Not Found</body></html>",
        b"<jobs><position><id>1</id><name>Ok</name></position></jobs>",
        b"<workzag-jobs><meta>x</meta></workzag-jobs>",
        b"<workzag-jobs><position><name>No id</name></position></workzag-jobs>",
        b"<workzag-jobs><position><id>abc</id><name>Bad id</name></position></workzag-jobs>",
        b"<workzag-jobs><position><id>0</id><name>Zero id</name></position></workzag-jobs>",
        b"<workzag-jobs><position><id>1</id><name>  </name></position></workzag-jobs>",
        b"<workzag-jobs><position><id>1</id><name>A</name></position>"
        b"<position><id>1</id><name>B</name></position></workzag-jobs>",
        b"<workzag-jobs><position><id>1</id><name>A</name>"
        b"<applyUrl>https://evil.test/job/1</applyUrl></position></workzag-jobs>",
        b"<workzag-jobs><position><id>1</id><name>A</name>"
        b"<applyUrl>https://acme.jobs.personio.com/job/2</applyUrl></position></workzag-jobs>",
        b'<?xml version="1.0"?><!DOCTYPE workzag-jobs [<!ENTITY x "PWNED">]>'
        b"<workzag-jobs><position><id>1</id><name>&x;</name></position></workzag-jobs>",
        b'<?xml version="1.0"?><!DOCTYPE workzag-jobs SYSTEM "https://evil.test/x.dtd">'
        b"<workzag-jobs></workzag-jobs>",
        b"<workzag-jobs><position><id>1</id><name>&undefined;</name></position></workzag-jobs>",
    ],
)
async def test_invalid_feeds_never_return_closure_evidence(transport, data):
    connector, tenant, client = transport(_feed(data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_identical_duplicate_positions_deduped(transport):
    data = (
        b"<workzag-jobs>"
        b"<position><id>7</id><name>Same</name></position>"
        b"<position><id>7</id><name>Same</name></position>"
        b"</workzag-jobs>"
    )
    connector, tenant, client = transport(_feed(data))
    async with client:
        page = await connector.list_page(tenant)
        assert [p.external_id for p in page.postings] == ["7"] and page.total_expected == 1


@pytest.mark.parametrize(
    "employment_type,schedule,expected",
    [
        ("permanent", "full-time", "full-time"),
        ("permanent", "part-time", "part-time"),
        ("permanent", None, "permanent"),
        ("trainee", "full-time", "full-time"),
        ("intern", "full-or-part-time", "intern"),
        ("freelance", "part-time", "freelance"),
        (None, "full-time", "full-time"),
        (None, None, None),
    ],
)
async def test_employment_type_precedence(transport, employment_type, schedule, expected):
    fields = ""
    if employment_type:
        fields += f"<employmentType>{employment_type}</employmentType>"
    if schedule:
        fields += f"<schedule>{schedule}</schedule>"
    data = f"<workzag-jobs><position><id>1</id><name>Ok</name>{fields}</position></workzag-jobs>"
    connector, tenant, client = transport(_feed(data.encode()))
    async with client:
        [posting] = (await connector.list_page(tenant)).postings
        assert posting.employment_type_raw == expected
        assert posting.raw.get("schedule") == schedule
        assert posting.raw.get("employmentType") == employment_type


@pytest.mark.parametrize(
    "salary_xml,expected",
    [
        (
            "<min>25.50</min><max>30.00</max><currencyCode>EUR</currencyCode><type>hourly</type>",
            "EUR 25.50 - 30.00 hourly",
        ),
        (
            "<max>90000</max><currencySymbol>€</currencySymbol><type>yearly</type>",
            "up to € 90000 yearly",
        ),
        ("<min>50000</min><currencyCode>EUR</currencyCode>", "from EUR 50000"),
        ("<min>50000</min><max>60000</max><type>yearly</type>", None),
        ("<min>soon</min><currencyCode>EUR</currencyCode><type>yearly</type>", None),
    ],
)
async def test_salary_composition(transport, salary_xml, expected):
    data = (
        "<workzag-jobs><position><id>1</id><name>Ok</name>"
        f"<salaryInformation>{salary_xml}</salaryInformation>"
        "</position></workzag-jobs>"
    )
    connector, tenant, client = transport(_feed(data.encode()))
    async with client:
        [posting] = (await connector.list_page(tenant)).postings
        assert posting.salary_raw == expected
        assert posting.raw["salaryInformation"]  # verbatim block always kept


async def test_description_sanitization(transport):
    data = (
        "<workzag-jobs><position><id>1</id><name>Ok</name><jobDescriptions>"
        "<jobDescription><name>Role</name><value><![CDATA["
        '<p onclick="evil()">Fish &amp; Chips</p><script>alert(1)</script>'
        '<style>.x{}</style><a href="javascript:evil()">link</a>'
        "]]></value></jobDescription></jobDescriptions></position></workzag-jobs>"
    )
    connector, tenant, client = transport(_feed(data.encode()))
    async with client:
        [posting] = (await connector.list_page(tenant)).postings
        assert posting.description_html == "Role<br>Fish &amp; Chips<br>link"
        for marker in ("<script", "onclick", "javascript:", "alert"):
            assert marker not in posting.description_html


async def test_board_isolation(transport):
    board = (FIX / "board.xml").read_bytes()
    connector, tenant, client = transport(_feed(board))
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), slug="beacon"
    )
    async with client, other_client:
        [posting, *_] = (await connector.list_page(tenant)).postings
        with pytest.raises(ValueError):
            await other.list_page(tenant)
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, posting)
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor="1")
        with pytest.raises(ValueError):
            await connector.fetch_detail(
                tenant,
                posting.__class__(
                    external_id="1001",
                    title="x",
                    source_url=posting.source_url,
                    apply_urls=(),
                    tenant_key="acme",
                    source_id="source-other",
                ),
            )


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        (404, 1, "not_found"),
        (403, 1, "blocked"),
        (429, 2, "rate_limited"),
        (500, 2, "transient"),
        (0, 2, "transient"),
    ],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        if status == 0:
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["acme.jobs.personio.com"] * attempts


async def test_long_retry_after_defers_without_second_request(transport):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "120"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPStatusError):
            await connector.list_page(tenant)
        assert len(calls) == 1
