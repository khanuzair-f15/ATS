"""Sanitized live-capture fixtures and MockTransport only. No public board calls."""

import copy
import json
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
from jobindex.connectors.trakstar import (
    CAP_REQUESTS_PER_WINDOW,
    CAP_WINDOW_S,
    DEP_C_16,
    TrakstarConnector,
    TrakstarPosting,
    discover_tenant,
)
from jobindex.db.enums import RemoteStatus, TransportClass
from jobindex.normalize import normalize_posting

FIX = Path(__file__).parents[1] / "fixtures" / "trakstar"
BASE = "https://demoaccount.hire.trakstar.com"
SLUG = "demoaccount"


def _load(name):
    return json.loads((FIX / name).read_text())


@pytest.mark.parametrize(
    "url",
    [
        BASE,
        BASE + "/",
        BASE + "/jobs/fk0xngn/",
        BASE + "/jobs/fk0xngn",
        "https://demoaccount.recruiterbox.com",
        "https://demoaccount.recruiterbox.com/jobs/fk0xngn/",
    ],
)
def test_discovery(url):
    assert discover_tenant(url) == discover_tenant(BASE)
    assert discover_tenant(url).tenant_key == SLUG


@pytest.mark.parametrize(
    "url",
    [
        "https://hire.trakstar.com",
        "https://www.hire.trakstar.com",
        "https://demoaccount.trakstar.com",
        "http://demoaccount.hire.trakstar.com",
        "https://demoaccount.hire.trakstar.com.evil.test",
        "https://demoaccount.hire.trakstar.com@evil.test",
        "https://demoaccount.hire.trakstar.com:443",
        "https://DemoAccount.hire.trakstar.com",
        "https://-bad.hire.trakstar.com",
        BASE + "/jobs/",
        BASE + "/jobs/a/b",
        BASE + "/other",
        BASE + "/jobs/fk0xngn?x=1",
        BASE + "/jobs/fk0xngn#x",
        "https://jsapi.recruiterbox.com/v1/openings",
    ],
)
def test_reject_unsafe_or_unknown_tenant(url):
    with pytest.raises(ValueError):
        discover_tenant(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, slug=SLUG):
        tenant = discover_tenant(f"https://{slug}.hire.trakstar.com")
        context = ConnectorContext(
            ConnectorConfig(
                "trakstar",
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
            headers={"Authorization": "Bearer <redacted>", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return TrakstarConnector(context), tenant, client

    return setup


def _paged_handler(calls, fail_offset=None):
    pages = {0: _load("page1.json"), 2: _load("page2.json"), 4: _load("page3.json")}
    detail = _load("detail.json")

    def handle(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        assert request.url.host == "jsapi.recruiterbox.com"
        assert {"authorization", "cookie", "x-private"}.isdisjoint(request.headers)
        assert request.url.params.get("client_name") == SLUG
        if request.url.path.endswith("/fk0xngn/"):
            return httpx.Response(200, json=detail)
        assert request.url.path == "/v1/openings"
        assert request.url.params.get("limit") == "100"
        offset = int(request.url.params.get("offset"))
        if offset == fail_offset:
            return httpx.Response(500, headers={"Retry-After": "0"})
        return httpx.Response(200, json=pages[offset])

    return handle


async def test_pagination_proof_and_mapping(transport):
    calls = []
    connector, tenant, client = transport(_paged_handler(calls))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)

        page1 = await connector.list_page(tenant)
        assert not page1.is_last and page1.next_cursor == "2"
        assert page1.total_expected == 5 and page1.http_status == 200
        assert [p.external_id for p in page1.postings] == ["fk0xngn", "fk0xza5"]

        page2 = await connector.list_page(tenant, cursor=page1.next_cursor)
        assert not page2.is_last and page2.next_cursor == "4"
        assert page2.total_expected == 5

        page3 = await connector.list_page(tenant, cursor=page2.next_cursor)
        assert page3.is_last and page3.next_cursor is None
        assert page3.total_expected == 5
        assert [p.external_id for p in page3.postings] == ["synth005"]

        # Oracle proof: every opening exactly once, count == meta.total.
        discovered = [p.external_id for p in page1.postings + page2.postings + page3.postings]
        assert len(discovered) == page1.total_expected == len(set(discovered))

        post = page1.postings[0]
        assert isinstance(post, TrakstarPosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == (
            "trakstar",
            SLUG,
            "source-" + SLUG,
        )
        assert post.title == "Test from API"
        assert post.location_raw is None  # all-null location dict
        assert post.employment_type_raw == "full_time"
        assert post.remote_raw is None  # allows_remote false: never infer onsite
        assert post.salary_raw is None and post.company_raw is None
        assert post.posted_at_raw is None and post.updated_at_raw is None  # no such fields
        assert post.source_url == "https://demoaccount.hire.trakstar.com/jobs/fk0xngn/"
        assert post.apply_urls == (post.source_url,)
        assert post.description_html == ""  # description null upstream
        assert post.raw == _load("page1.json")["objects"][0]
        assert normalize_posting(post).remote_status is not RemoteStatus.ONSITE

        dict_location = page1.postings[1]
        assert dict_location.location_raw == "Tijuana, Baja California, Mexico"
        assert "Synthetic welding role." in dict_location.description_html

        string_location = page2.postings[0]
        assert string_location.location_raw == "Remote - India"  # string shape verbatim
        assert string_location.remote_raw == "remote"
        assert string_location.employment_type_raw == "contract"
        assert normalize_posting(string_location).remote_status is RemoteStatus.REMOTE

        null_location = page2.postings[1]
        assert null_location.location_raw is None
        assert null_location.raw["close_date"] == "2027-01-31"  # kept in raw only
        assert null_location.posted_at_raw is None
    assert calls == [
        "https://jsapi.recruiterbox.com/v1/openings?client_name=demoaccount&offset=0&limit=100",
        "https://jsapi.recruiterbox.com/v1/openings?client_name=demoaccount&offset=2&limit=100",
        "https://jsapi.recruiterbox.com/v1/openings?client_name=demoaccount&offset=4&limit=100",
    ]


async def test_mid_listing_page_failure_is_incomplete(transport):
    connector, tenant, client = transport(_paged_handler([], fail_offset=2))
    async with client:
        page1 = await connector.list_page(tenant)
        assert not page1.is_last
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant, cursor=page1.next_cursor)
        assert classify_error(exc.value).value == "transient"


async def test_detail_identity_checked(transport):
    calls = []
    connector, tenant, client = transport(_paged_handler(calls))
    async with client:
        post = (await connector.list_page(tenant)).postings[0]
        detail = await connector.fetch_detail(tenant, post)
        assert detail.external_id == "fk0xngn"
        assert detail.raw == _load("detail.json")
    assert calls[-1] == (
        "https://jsapi.recruiterbox.com/v1/openings/fk0xngn/?client_name=demoaccount"
    )


async def test_detail_id_and_client_mismatch(transport):
    for mutate in (
        lambda d: d.update(id="other99", hosted_url=BASE + "/jobs/other99/"),
        lambda d: d.update(client_name="someoneelse"),
    ):
        wrong = copy.deepcopy(_load("detail.json"))
        mutate(wrong)

        def handle(request, wrong=wrong):
            if request.url.path.endswith("/fk0xngn/"):
                return httpx.Response(200, json=wrong)
            return httpx.Response(200, json=_load("page1.json"))

        connector, tenant, client = transport(handle)
        async with client:
            post = (await connector.list_page(tenant)).postings[0]
            with pytest.raises(ConnectorParseError):
                await connector.fetch_detail(tenant, post)


async def test_empty_board_only_on_oracle_zero(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "empty.json").read_bytes()), "emptyco"
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.postings == () and page.is_last and page.next_cursor is None
        assert page.total_expected == 0


def _mutated(mutator):
    data = copy.deepcopy(_load("page1.json"))
    mutator(data)
    return data


@pytest.mark.parametrize(
    "data",
    [
        {},
        [],
        _mutated(lambda d: d.pop("meta")),
        _mutated(lambda d: d.pop("objects")),
        _mutated(lambda d: d["meta"].pop("total")),
        _mutated(lambda d: d["meta"].update(total="5")),
        _mutated(lambda d: d["meta"].update(total=1)),  # page overruns total
        _mutated(lambda d: d["meta"].update(offset=2)),  # echo mismatch
        _mutated(lambda d: d["meta"].update(limit=1)),  # page overruns limit
        _mutated(lambda d: d["meta"].update(limit=0)),
        _mutated(lambda d: d.update(objects=[])),  # empty page before total
        _mutated(lambda d: d["objects"].append(d["objects"][0])),  # duplicate id
        _mutated(lambda d: d["objects"][0].pop("id")),
        _mutated(lambda d: d["objects"][0].update(id="bad id!")),
        _mutated(lambda d: d["objects"][0].pop("title")),
        _mutated(lambda d: d["objects"][0].update(title="   ")),
        _mutated(lambda d: d["objects"][0].pop("client_name")),
        _mutated(lambda d: d["objects"][0].update(client_name="otherco")),
        _mutated(lambda d: d["objects"][0].pop("hosted_url")),
        _mutated(lambda d: d["objects"][0].update(hosted_url="https://evil.test/jobs/fk0xngn/")),
        _mutated(
            lambda d: d["objects"][0].update(
                hosted_url="https://otherco.hire.trakstar.com/jobs/fk0xngn/"
            )
        ),
        _mutated(lambda d: d["objects"][0].update(hosted_url=BASE + "/jobs/wrong99/")),
        _mutated(lambda d: d["objects"][0].update(hosted_url="javascript:alert(1)")),
        _mutated(lambda d: d["objects"][0].update(location=42)),
        _mutated(lambda d: d["objects"][0].update(location={"city": 42})),
        _mutated(lambda d: d["objects"][0].update(allows_remote="yes")),
        _mutated(lambda d: d["objects"][0].update(description=42)),
        _mutated(lambda d: d["objects"][0].update(position_type=42)),
        _mutated(lambda d: d["objects"][0].update(close_date=42)),
    ],
)
async def test_schema_drift_contract_consumed_fields_pinned(transport, data):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        with pytest.raises(ConnectorParseError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == "parse"


async def test_schema_drift_unconsumed_fields_tolerated(transport):
    data = _mutated(
        lambda d: (
            d["objects"][0].update(future_field={"x": 1}),
            d["meta"].update(future_meta=True),
        )
    )
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=data))
    async with client:
        page = await connector.list_page(tenant)
        assert [p.external_id for p in page.postings] == ["fk0xngn", "fk0xza5"]
        assert page.postings[0].raw["future_field"] == {"x": 1}


async def test_malformed_fixture_and_json(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, content=(FIX / "malformed.json").read_bytes())
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)
    connector, tenant, client = transport(lambda r: httpx.Response(200, content=b'{"meta":'))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant)


@pytest.mark.parametrize("cursor", ["", "-1", "x", "1.5", " 1", "01"])
async def test_invalid_cursor(transport, cursor):
    connector, tenant, client = transport(lambda r: pytest.fail("unexpected request"))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, cursor=cursor)


async def test_tenant_isolation(transport):
    connector, tenant, client = transport(_paged_handler([]))
    other, other_tenant, other_client = transport(
        lambda r: pytest.fail("unexpected request"), "otherco"
    )
    async with client, other_client:
        post = (await connector.list_page(tenant)).postings[0]
        with pytest.raises(ValueError):
            await other.fetch_detail(other_tenant, post)
        with pytest.raises(ValueError):
            await other.list_page(tenant)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        (404, 1, "not_found"),
        (403, 1, "blocked"),
        (429, 2, "rate_limited"),
        (500, 2, "transient"),
    ],
)
async def test_http_failures(transport, status, attempts, kind):
    calls = []

    def handle(request):
        calls.append(request.url.host)
        return httpx.Response(status, headers={"Retry-After": "0"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPError) as exc:
            await connector.list_page(tenant)
        assert classify_error(exc.value).value == kind
        assert calls == ["jsapi.recruiterbox.com"] * attempts


def test_dep_c16_declaration():
    assert set(DEP_C_16) == {
        "description_availability",
        "description_format",
        "detail_fetch_route",
        "detail_budget_class",
        "rate_domain",
        "extraction_state_mapping",
        "description_languages",
        "description_stability",
        "permission_basis",
        "coverage_claim_basis",
    }
    assert DEP_C_16["description_availability"].startswith("listing-inline")
    assert "100 requests/300 s" in DEP_C_16["rate_domain"]
    # Route applicability of the researched cap stays explicitly
    # unconfirmed; the declaration must never read as vendor proof.
    assert "jsapi applicability unconfirmed" in DEP_C_16["rate_domain"]
    assert "total == 0" in DEP_C_16["coverage_claim_basis"]


def test_cap_declaration_composes_without_loosening():
    # ERR-D-2026-188: the declared ceiling matches B57's encoding
    # (rate_rps=100/300) and is strictly tighter than the 0.5 rps
    # default, so composition can only tighten, never loosen.
    assert (CAP_REQUESTS_PER_WINDOW, CAP_WINDOW_S) == (100, 300)
    assert CAP_REQUESTS_PER_WINDOW / CAP_WINDOW_S < 0.5
