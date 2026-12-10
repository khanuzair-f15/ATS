"""Sanitized discovery fixtures and MockTransport only. No public site calls.

CXS is undocumented by the vendor, so these A15 contract tests pin every
consumed field, the facet-partition completeness proof (D6 §1 / D08-07),
the single-attempt POST rule (D08-03), and the wrong-identifier trap
tests T1-T3.
"""

import json
from pathlib import Path

import httpx
import pytest

from jobindex.connectors.base import Connector, Tenant, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.facets import (
    Bucket,
    Facet,
    FacetProofError,
    FacetValue,
    PartitionWalk,
    frozen_total_from_facets,
    is_partition,
    needs_recursion,
    plan_sub_buckets,
)
from jobindex.connectors.workday import (
    DEP_C_16,
    WorkdayConnector,
    WorkdayPosting,
    discover_careers,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "workday"
ENTRY = "https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite"
HOST = "nvidia.wd5.myworkdayjobs.com"
SITE = "NVIDIAExternalCareerSite"


def _fixture(name):
    return (FIX / name).read_bytes()


@pytest.mark.parametrize(
    "url",
    [
        ENTRY,
        ENTRY + "/",
        ENTRY + "/job/UK-Remote/Role_JR1",
        "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite/job/X/Y_JR1",
        "https://acme.wd12.myworkdayjobs.com/External",
    ],
)
def test_discovery(url):
    tenant = discover_careers(url)
    assert tenant.tenant_key == url.split("/")[2]
    assert tenant.entry_url == "https://" + url.split("/")[2] + "/" + tenant.config["site"]


@pytest.mark.parametrize(
    "url",
    [
        "https://nvidia.wd5.myworkdayjobs.com/",
        "https://nvidia.myworkdayjobs.com/Site",
        "https://nvidia.wd5.myworkdaysite.com/recruiting/nvidia/Site",
        "http://nvidia.wd5.myworkdayjobs.com/Site",
        "https://nvidia.wd5.myworkdayjobs.com/Site?x=1",
        "https://user@nvidia.wd5.myworkdayjobs.com/Site",
        "https://nvidia.wd5.myworkdayjobs.com:443/Site",
        "https://NVIDIA.wd5.myworkdayjobs.com/Site",
    ],
)
def test_reject_unsupported(url):
    with pytest.raises(ValueError):
        discover_careers(url)


@pytest.fixture
def transport(monkeypatch):
    def setup(handler, entry=ENTRY, config=None):
        base = discover_careers(entry)
        tenant = Tenant(base.tenant_key, base.entry_url, config=config or dict(base.config))
        context = ConnectorContext(
            ConnectorConfig(
                "workday",
                tenant,
                "source-" + tenant.tenant_key,
                max_attempts=3,
                rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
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
        return WorkdayConnector(context), tenant, client

    return setup


def _row(req_id, **overrides):
    row = {
        "title": f"Role {req_id}",
        "externalPath": f"/job/US-CA/Role-{req_id}_{req_id}",
        "locationsText": "US, CA",
        "postedOn": "Posted Today",
        "bulletFields": [req_id],
    }
    row.update(overrides)
    return row


def _rows(prefix, start, count):
    return [_row(f"{prefix}{i:05d}") for i in range(start, start + count)]


def _page(rows, total, facets=None):
    return {
        "total": total,
        "jobPostings": rows,
        "facets": facets or [],
        "userAuthenticated": False,
    }


def _facet(name, values):
    return {
        "facetParameter": name,
        "descriptor": name,
        "values": [
            {"descriptor": vid, "id": vid, "count": count} for vid, count in values
        ],
    }


async def _collect(connector, tenant):
    postings, pages = [], []
    cursor = None
    while True:
        page = await connector.list_page(tenant, cursor)
        pages.append(page)
        postings.extend(page.postings)
        if page.is_last:
            return postings, pages
        assert page.next_cursor and page.next_cursor != cursor
        cursor = page.next_cursor


def _assert_public_post(request):
    headers = {k.lower() for k in request.headers}
    assert {"authorization", "cookie", "x-private"}.isdisjoint(headers)
    assert request.headers["origin"] == f"https://{HOST}"
    assert request.headers["referer"] == f"https://{HOST}/{SITE}/"
    assert request.headers["content-type"] == "application/json"


# -- flat walk -----------------------------------------------------------


async def test_flat_walk_mapping_and_completion(transport):
    def handle(request):
        _assert_public_post(request)
        body = json.loads(request.content)
        assert body["limit"] == 20 and body["appliedFacets"] == {}
        offset = body["offset"]
        rows = _rows("JR", offset, min(20, 45 - offset))
        # Verified CXS behaviour: total is 0 on later pages; ignored.
        return httpx.Response(200, json=_page(rows, 45 if offset == 0 else 0))

    connector, tenant, client = transport(handle)
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)
        postings, pages = await _collect(connector, tenant)
        assert len(pages) == 3 and pages[-1].total_expected == 45
        assert len({p.external_id for p in postings}) == 45
        post = postings[0]
        assert isinstance(post, WorkdayPosting)
        assert post.platform_key == "workday" and post.site == SITE
        assert post.source_url == f"https://{HOST}/{SITE}/job/US-CA/Role-JR00000_JR00000"
        assert post.apply_urls == (post.source_url,)
        assert post.posted_at_raw is None  # postedOn relative text never parsed
        assert post.description_html == ""  # detail-required (D08-01)
        assert post.remote_raw is None


async def test_flat_shortfall_rewalks_once_then_incomplete(transport):
    def handle(request):
        offset = json.loads(request.content)["offset"]
        rows = _rows("JR", offset, 20) if offset < 40 else []
        return httpx.Response(200, json=_page(rows, 45 if offset == 0 else 0))

    connector, tenant, client = transport(handle)
    async with client:
        postings, pages = await _collect(connector, tenant)
        # Walk 1 collects 40/45, re-walks, walk 2 also 40: total_expected
        # stays 45 (unmet) so ingestion closes nothing.
        assert pages[-1].is_last and pages[-1].total_expected == 45
        assert len({p.external_id for p in postings}) == 40


async def test_empty_board_is_full_only_when_verified(transport):
    connector, tenant, client = transport(
        lambda r: httpx.Response(200, json=_page([], 0))
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.is_last and page.total_expected == 0 and page.postings == ()


# -- facet partition -----------------------------------------------------

# Synthetic >cap board: jobFamilyGroup A=1500 B=1000 (S=2500);
# workerSubType R=2000 I=500 and timeType F=2500 corroborate S.
BOARD = {"A": 1500, "B": 1000}
FACETS = [
    _facet("jobFamilyGroup", [("A", 1500), ("B", 1000)]),
    _facet("workerSubType", [("R", 2000), ("I", 500)]),
    _facet("timeType", [("F", 2500)]),
    _facet("locationHierarchy2", [("Office", 2400), ("Remote", 600)]),  # sums 3000: rejected
]


def _board_handler(board=BOARD, facets=FACETS, *, overlap=False, drift_bucket=None, calls=None):
    def handle(request):
        _assert_public_post(request)
        body = json.loads(request.content)
        if calls is not None:
            calls.append(body)
        applied = body["appliedFacets"]
        offset = body["offset"]
        if not applied:
            return httpx.Response(200, json=_page(_rows("JR", 0, 20), 2000, facets))
        (facet_name, values), = applied.items()
        assert facet_name == "jobFamilyGroup" and len(values) == 1
        value = values[0]
        total = board[value] + (7 if drift_bucket == value else 0)
        count = min(20, max(0, board[value] - offset))
        prefix = value if not overlap else "JR"
        rows = _rows(prefix, offset, count)
        if overlap and value == "B" and offset == 0:
            rows[0] = _row("A00000")  # same id as bucket A: non-exclusive
        return httpx.Response(200, json=_page(rows, total))

    return handle


async def test_facet_partition_proof_full(transport):
    connector, tenant, client = transport(_board_handler())
    async with client:
        postings, pages = await _collect(connector, tenant)
        assert pages[-1].total_expected == 2500
        assert len({p.external_id for p in postings}) == 2500


async def test_facet_overlap_fails_proof(transport):
    connector, tenant, client = transport(_board_handler(overlap=True))
    async with client:
        postings, pages = await _collect(connector, tenant)
        assert pages[-1].total_expected == 2500  # unmet: distinct < 2500
        assert len({p.external_id for p in postings}) < 2500


async def test_bucket_total_drift_rewalks_then_incomplete(transport):
    connector, tenant, client = transport(_board_handler(drift_bucket="B"))
    async with client:
        _postings, pages = await _collect(connector, tenant)
        assert pages[-1].is_last and pages[-1].total_expected == 2500
        # Two walks happened (drift on each): more pages than one walk's 126.
        assert len(pages) > 126


async def test_bucket_at_cap_recurses_with_second_facet(transport):
    board = {"A": 2000, "B": 500}
    facets = [
        _facet("jobFamilyGroup", [("A", 2000), ("B", 500)]),
        _facet("workerSubType", [("R", 2000), ("I", 500)]),
        _facet("timeType", [("F", 2500)]),
    ]
    sub = {"R": 1200, "I": 800}

    def handle(request):
        body = json.loads(request.content)
        applied, offset = body["appliedFacets"], body["offset"]
        if not applied:
            return httpx.Response(200, json=_page(_rows("JR", 0, 20), 2000, facets))
        if set(applied) == {"jobFamilyGroup"} and applied["jobFamilyGroup"] == ["A"]:
            # Capped bucket: scoped facets partition its 2,000.
            scoped = [_facet("workerSubType", [("R", 1200), ("I", 800)])]
            return httpx.Response(200, json=_page(_rows("A", 0, 20), 2000, scoped))
        if "workerSubType" in applied:
            value = applied["workerSubType"][0]
            count = min(20, max(0, sub[value] - offset))
            return httpx.Response(200, json=_page(_rows(value, offset, count), sub[value]))
        count = min(20, max(0, board["B"] - offset))
        return httpx.Response(200, json=_page(_rows("B", offset, count), board["B"]))

    connector, tenant, client = transport(handle)
    async with client:
        postings, pages = await _collect(connector, tenant)
        assert pages[-1].total_expected == 2500
        assert len({p.external_id for p in postings}) == 2500


async def test_no_partition_facet_is_incomplete(transport):
    facets = [_facet("jobFamilyGroup", [("A", 1500), ("B", 1000)])]  # single facet

    def handle(request):
        return httpx.Response(200, json=_page(_rows("JR", 0, 20), 2000, facets))

    connector, tenant, client = transport(handle)
    async with client:
        _postings, pages = await _collect(connector, tenant)
        assert pages[-1].is_last and pages[-1].total_expected == 2000


async def test_real_fixture_facet_plan(transport):
    capped = json.loads(_fixture("listing_capped_p1.json"))
    counts = {
        v["id"]: v["count"]
        for f in capped["facets"]
        if f["facetParameter"] == "jobFamilyGroup"
        for v in f["values"]
    }
    prefixes = {vid: f"B{index:02d}" for index, vid in enumerate(counts)}

    def handle(request):
        body = json.loads(request.content)
        applied, offset = body["appliedFacets"], body["offset"]
        if not applied:
            return httpx.Response(200, content=_fixture("listing_capped_p1.json"))
        (facet_name, values), = applied.items()
        assert facet_name == "jobFamilyGroup"
        total = counts[values[0]]
        count = min(20, max(0, total - offset))
        rows = [
            _row(f"{prefixes[values[0]]}{i:05d}") for i in range(offset, offset + count)
        ]
        return httpx.Response(200, json=_page(rows, total))

    connector, tenant, client = transport(handle)
    async with client:
        postings, pages = await _collect(connector, tenant)
        assert pages[-1].total_expected == 2667
        assert len({p.external_id for p in postings}) == 2667


# -- trap tests T1/T3 + POST discipline -----------------------------------


@pytest.mark.parametrize("status", [403, 404])
async def test_wrong_site_fails_closed_never_empty(transport, status):
    connector, tenant, client = transport(
        lambda r: httpx.Response(status, json={"error": "nope"})
    )
    async with client:
        with pytest.raises(httpx.HTTPStatusError):
            await connector.list_page(tenant)


async def test_post_is_single_attempt(transport):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(500, json={"error": "boom"})

    connector, tenant, client = transport(handle)
    async with client:
        with pytest.raises(httpx.HTTPStatusError):
            await connector.list_page(tenant)
    assert len(calls) == 1  # D08-03: no automatic POST retry


async def test_detail_mapping_and_t3_site_check(transport):
    detail = json.loads(_fixture("detail.json"))

    def handle(request):
        if request.method == "POST":
            row = {
                "title": "EMEA Data Center Ecosystem Manager",
                "externalPath": "/job/UK-Remote/EMEA-Data-Center-Ecosystem-Manager_JR2029134",
                "locationsText": "UK, Remote",
                "postedOn": "Posted Today",
                "bulletFields": ["JR2029134"],
            }
            return httpx.Response(200, json=_page([row], 1))
        assert request.url.path.endswith(
            "/job/UK-Remote/EMEA-Data-Center-Ecosystem-Manager_JR2029134"
        )
        return httpx.Response(200, json=detail)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        enriched = await connector.fetch_detail(tenant, page.postings[0])
        assert enriched.description_html.startswith("<p>")
        assert enriched.posted_at_raw == "2026-12-07"
        assert enriched.employment_type_raw == "Full time"
        assert enriched.company_raw == "GB01 NVIDIA United Kingdom"
        assert enriched.remote_raw == "remote"
        assert enriched.listing_raw is not None


async def test_detail_site_mismatch_rejected(transport):
    detail = json.loads(_fixture("detail.json"))
    detail["jobPostingInfo"]["jobPostingSiteId"] = "OtherSite"

    def handle(request):
        if request.method == "POST":
            return httpx.Response(200, json=_page([_row("JR2029134")], 1))
        return httpx.Response(200, json=detail)

    connector, tenant, client = transport(handle)
    async with client:
        page = await connector.list_page(tenant)
        with pytest.raises(ConnectorParseError):
            await connector.fetch_detail(tenant, page.postings[0])


# -- A15 contract pins -----------------------------------------------------


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(userAuthenticated=True),
        lambda d: d.update(total="45"),
        lambda d: d["jobPostings"][0].pop("bulletFields"),
        lambda d: d["jobPostings"][0].update(externalPath="/elsewhere/x"),
        lambda d: d["jobPostings"][0].update(title=""),
        lambda d: d.update(jobPostings=[_row("JR1")] * 21),
    ],
)
async def test_listing_contract_violations_rejected(transport, mutate):
    payload = _page([_row("JR1")], 1)
    mutate(payload)
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=payload))
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_cursor_tamper_rejected(transport):
    connector, tenant, client = transport(lambda r: httpx.Response(200, json=_page([], 0)))
    async with client:
        with pytest.raises(ValueError):
            await connector.list_page(tenant, "wd1:{\"v\":2}")
        with pytest.raises(ValueError):
            await connector.list_page(tenant, "bogus")


def test_dep_c16_declaration_complete():
    assert set(DEP_C_16) == {
        "description_availability", "description_format", "detail_fetch_route",
        "detail_budget_class", "rate_domain", "extraction_state_mapping",
        "description_languages", "description_stability", "permission_basis",
        "coverage_claim_basis",
    }
    assert DEP_C_16["description_availability"] == "detail-required"  # D08-01


# -- facets.py unit tests ---------------------------------------------------


def test_facet_partition_arithmetic():
    facet = Facet("f", (FacetValue("a", 30), FacetValue("b", 20)))
    assert is_partition(facet, 50)
    assert not is_partition(facet, 49)  # overlap inflation
    assert not is_partition(facet, 51)  # missing bucket
    assert needs_recursion(2000, 2000) and not needs_recursion(1999, 2000)


def test_frozen_total_needs_two_corroborating_facets():
    a = Facet("a", (FacetValue("x", 10),))
    b = Facet("b", (FacetValue("y", 10),))
    inflated = Facet("loc", (FacetValue("o", 12),))
    assert frozen_total_from_facets((a, b, inflated)) == 10
    with pytest.raises(FacetProofError):
        frozen_total_from_facets((a, inflated))
    c = Facet("c", (FacetValue("z", 12),))
    with pytest.raises(FacetProofError):
        frozen_total_from_facets((a, b, inflated, c))  # ambiguous


def test_sub_bucket_depth_and_partition_rules():
    bucket = Bucket("f", "a", 100)
    sub = Facet("g", (FacetValue("x", 60), FacetValue("y", 40)))
    subs = plan_sub_buckets(bucket, sub)
    assert [s.expected for s in subs] == [60, 40]
    with pytest.raises(FacetProofError):
        plan_sub_buckets(subs[0], Facet("h", (FacetValue("z", 60),)))
    with pytest.raises(FacetProofError):
        plan_sub_buckets(bucket, Facet("g", (FacetValue("x", 99),)))


def test_partition_walk_verdict():
    buckets = (Bucket("f", "a", 30), Bucket("f", "b", 20))
    walk = PartitionWalk(frozen_total=50, second_facet_total=50, buckets=buckets)
    assert not walk.is_complete()
    walk.observe_bucket_total(buckets[0], 30)
    walk.add_collected(buckets[0], 30)
    walk.observe_bucket_total(buckets[1], 21)  # drift
    walk.add_collected(buckets[1], 20)
    assert walk.drifted and not walk.is_complete()
    walk2 = PartitionWalk(frozen_total=50, second_facet_total=50, buckets=buckets)
    for b in buckets:
        walk2.observe_bucket_total(b, b.expected)
        walk2.add_collected(b, b.expected)
    assert walk2.is_complete() and walk2.failures() == ()
