"""Sanitized probe fixtures and MockTransport only. No public site calls.

Oracle CE is a documented resource family, so these A15 contract tests
pin every consumed field, the sites-validation acceptance gate (T1),
the facet-partition completeness proof (D6 §1 / D08-07), and the
separate listing/detail verdicts (detail reset degrades, never blocks
listing completeness).
"""

import json
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import pytest

from jobindex.connectors import oracle
from jobindex.connectors.base import Connector, Tenant, closure_eligible
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.oracle import (
    DEP_C_16,
    OracleConnector,
    OraclePosting,
    discover_careers,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "oraclerecruiting"
HOST = "ejwl.fa.us2.oraclecloud.com"
SITE = "CX"
ENTRY = f"https://{HOST}/hcmUI/CandidateExperience/en/sites/{SITE}"


def _fixture(name):
    return (FIX / name).read_bytes()


@pytest.mark.parametrize(
    "url",
    [
        ENTRY,
        ENTRY + "/",
        ENTRY + "/job/25132631",
        f"https://{HOST}/hcmUI/CandidateExperience/de/sites/CX_1/jobs",
        "https://acme.fa.eu2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX",
    ],
)
def test_discovery(url):
    tenant = discover_careers(url)
    assert tenant.tenant_key == url.split("/")[2]
    assert tenant.entry_url == (
        f"https://{tenant.tenant_key}/hcmUI/CandidateExperience/en/sites/"
        + tenant.config["site"]
    )


@pytest.mark.parametrize(
    "url",
    [
        f"https://{HOST}/hcmUI/CandidateExperience/en/sites/",
        f"https://{HOST}/sites/CX",
        "https://ejwl.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX",
        f"http://{HOST}/hcmUI/CandidateExperience/en/sites/CX",
        ENTRY + "?x=1",
        f"https://user@{HOST}/hcmUI/CandidateExperience/en/sites/CX",
        f"https://{HOST}:443/hcmUI/CandidateExperience/en/sites/CX",
        "https://EJWL.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX",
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
                "oraclerecruiting",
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
            headers={"Authorization": "Bearer <redacted>", "X-Private": "fixture"},
            cookies={"session": "fixture"},
        )
        monkeypatch.setattr(context, "_client", client)
        return OracleConnector(context), tenant, client

    return setup


def _row(req_id, **overrides):
    row = {
        "Id": str(req_id),
        "Title": f"Role {req_id}",
        "PostedDate": "2026-12-08",
        "PrimaryLocation": "Berlin, Germany",
        "PrimaryLocationCountry": "DE",
        "WorkplaceType": "",
        "JobSchedule": "None",
        "JobType": "None",
        "Organization": None,
        "LegalEmployer": None,
        "OrganizationId": 111,
        "ShortDescriptionStr": "",
        "secondaryLocations": [],
    }
    row.update(overrides)
    return row


def _rows(start, count, org=111):
    return [_row(f"{start + i:08d}", OrganizationId=org) for i in range(count)]


def _facet_values(pairs):
    return [{"Id": vid, "Name": str(vid), "TotalCount": count} for vid, count in pairs]


def _listing(total, rows, facets=None):
    item = {"TotalJobsCount": total, "SiteNumber": SITE, "requisitionList": rows}
    for field_name, values in (facets or {}).items():
        item[field_name] = values
    return {"items": [item], "count": 1, "hasMore": False}


def _finder(request):
    query = parse_qs(urlsplit(str(request.url)).query)
    raw = unquote(query["finder"][0])
    assert raw.startswith("findReqs;")
    out = {}
    for part in raw[len("findReqs;"):].split(","):
        key, _, value = part.partition("=")
        out[key] = value
    return out


def _assert_public_get(request):
    assert request.method == "GET"
    headers = {k.lower() for k in request.headers}
    assert {"authorization", "cookie", "x-private"}.isdisjoint(headers)
    assert "expand=requisitionList.secondaryLocations" in str(request.url) or (
        "recruitingCESites" in str(request.url) or "Details" in str(request.url)
    )


def _sites_handler(listing_handler, sites_payload=None):
    def handle(request):
        _assert_public_get(request)
        if "recruitingCESites" in str(request.url):
            return httpx.Response(
                200, content=sites_payload or _fixture("sites.json"),
                headers={"content-type": "application/json"},
            )
        return listing_handler(request)

    return handle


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


# -- site validation (T1/T2) ----------------------------------------------


async def test_wrong_site_fails_closed_never_empty(transport):
    # Sites payload without CX: validation must raise before any listing
    # is trusted — the wrong-site 200-with-default-jobs trap.
    sites = json.dumps({
        "items": [{"SiteNumber": "OTHER", "StatusCode": "ORA_ACTIVE",
                   "ReplacementSiteNumber": None}],
        "count": 1, "hasMore": False,
    }).encode()
    called = []

    def listing(request):
        called.append(request)
        return httpx.Response(200, json=_listing(999, _rows(0, 1)))

    connector, tenant, client = transport(_sites_handler(listing, sites))
    async with client:
        with pytest.raises(ValueError, match="wrong-site"):
            await connector.list_page(tenant)
        assert called == []  # listing never fetched


async def test_replaced_or_inactive_site_rejected(transport):
    for entry in (
        {"SiteNumber": SITE, "StatusCode": "ORA_ACTIVE", "ReplacementSiteNumber": "CX_9"},
        {"SiteNumber": SITE, "StatusCode": "ORA_INACTIVE", "ReplacementSiteNumber": None},
    ):
        sites = json.dumps({"items": [entry], "count": 1, "hasMore": False}).encode()
        connector, tenant, client = transport(
            _sites_handler(lambda r: httpx.Response(200, json=_listing(0, [])), sites)
        )
        async with client:
            with pytest.raises(ValueError):
                await connector.list_page(tenant)


async def test_empty_board_full_only_on_validated_site(transport):
    connector, tenant, client = transport(
        _sites_handler(lambda r: httpx.Response(200, json=_listing(0, [])))
    )
    async with client:
        page = await connector.list_page(tenant)
        assert page.is_last and page.total_expected == 0 and page.postings == ()


# -- flat walk -------------------------------------------------------------


async def test_flat_walk_mapping_and_completion(transport, monkeypatch):
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)

    def listing(request):
        finder = _finder(request)
        assert finder["siteNumber"] == SITE and finder["limit"] == "3"
        offset = int(finder["offset"])
        rows = _rows(offset, min(3, 7 - offset))
        facets = {"organizationsFacet": _facet_values([(111, 7)])}
        return httpx.Response(200, json=_listing(7, rows, facets))

    connector, tenant, client = transport(_sites_handler(listing))
    async with client:
        assert isinstance(connector, Connector)
        assert connector.transport is TransportClass.API_JSON
        assert closure_eligible(connector.completeness)
        postings, pages = await _collect(connector, tenant)
        assert pages[-1].total_expected == 7
        assert len({p.external_id for p in postings}) == 7
        post = postings[0]
        assert isinstance(post, OraclePosting)
        assert post.platform_key == "oraclerecruiting" and post.site == SITE
        assert post.source_url == (
            f"https://{HOST}/hcmUI/CandidateExperience/en/sites/{SITE}/job/00000000"
        )
        assert post.posted_at_raw == "2026-12-08"
        assert post.description_html == ""  # detail-required
        assert post.employment_type_raw is None  # "None" string is absent
        assert post.remote_raw is None  # empty WorkplaceType never implies onsite


async def test_flat_total_drift_rewalks_once_then_incomplete(transport, monkeypatch):
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)

    def listing(request):
        offset = int(_finder(request)["offset"])
        total = 7 if offset == 0 else 9  # drift after freeze
        return httpx.Response(200, json=_listing(total, _rows(offset, min(3, 7 - offset))))

    connector, tenant, client = transport(_sites_handler(listing))
    async with client:
        _postings, pages = await _collect(connector, tenant)
        assert pages[-1].is_last and pages[-1].total_expected == 7
        # Two walks happened (rewalk marker consumed); drift persists so
        # the proof never completes — total_expected stays unmet by
        # reconciliation in ingestion (drifted walk).
        assert len(pages) >= 4


# -- facet partition ---------------------------------------------------------

# Synthetic >cap board (CAP patched to 10): organizations 111=7, 222=5
# (S=12); categories sum 11 (one uncategorized job — rejected as
# partition, Marriott-live behaviour); workplaceTypes ORA_ON_SITE=12
# corroborates S.
BOARD = {111: 7, 222: 5}
FACETS = {
    "categoriesFacet": _facet_values([(9001, 6), (9002, 5)]),
    "organizationsFacet": _facet_values([(111, 7), (222, 5)]),
    "workplaceTypesFacet": _facet_values([("ORA_ON_SITE", 12)]),
    "locationsFacet": _facet_values([(7001, 9), (7002, 6)]),  # sums 15: overlap, rejected
}


def _board_handler(*, overlap=False, drift_bucket=None, end_drift=False, calls=None):
    def listing(request):
        finder = _finder(request)
        if calls is not None:
            calls.append(finder)
        offset = int(finder["offset"])
        org = finder.get("selectedOrganizationsFacet")
        if org is None:
            total = 13 if end_drift and calls and len(calls) > 1 else 12
            return httpx.Response(200, json=_listing(total, _rows(0, 3), FACETS))
        org_id = int(org)
        total = BOARD[org_id] + (2 if drift_bucket == org_id else 0)
        count = min(3, max(0, BOARD[org_id] - offset))
        start = 0 if org_id == 111 else 100
        rows = _rows(start + offset, count, org=org_id)
        if overlap and org_id == 222 and offset == 0:
            rows[0] = _row("00000000", OrganizationId=222)  # id from bucket 111
        return httpx.Response(200, json=_listing(total, rows, FACETS))

    return listing


async def test_facet_partition_proof_full(transport, monkeypatch):
    monkeypatch.setattr(oracle, "CAP", 10)
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)
    calls = []
    connector, tenant, client = transport(_sites_handler(_board_handler(calls=calls)))
    async with client:
        postings, pages = await _collect(connector, tenant)
        assert pages[-1].total_expected == 12
        assert len({p.external_id for p in postings}) == 12
        # End re-read happened (final unfiltered facets fetch).
        assert calls[-1].get("selectedOrganizationsFacet") is None
        assert "facetsList" in calls[-1]


async def test_facet_overlap_fails_proof(transport, monkeypatch):
    monkeypatch.setattr(oracle, "CAP", 10)
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)
    connector, tenant, client = transport(_sites_handler(_board_handler(overlap=True)))
    async with client:
        postings, pages = await _collect(connector, tenant)
        assert pages[-1].is_last and pages[-1].total_expected == 12
        assert len({p.external_id for p in postings}) < 12  # proof unmet


async def test_bucket_total_drift_rewalks_then_incomplete(transport, monkeypatch):
    monkeypatch.setattr(oracle, "CAP", 10)
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)
    connector, tenant, client = transport(_sites_handler(_board_handler(drift_bucket=222)))
    async with client:
        _postings, pages = await _collect(connector, tenant)
        assert pages[-1].total_expected == 12
        assert len(pages) >= 6  # rewalk occurred


async def test_end_reread_drift_fails_proof(transport, monkeypatch):
    monkeypatch.setattr(oracle, "CAP", 10)
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)
    connector, tenant, client = transport(
        _sites_handler(_board_handler(end_drift=True, calls=[]))
    )
    async with client:
        postings, pages = await _collect(connector, tenant)
        # End re-read sees total 13 -> rewalk; walk 2 re-freezes at 13,
        # no facet partitions 13, proof stays unmet (12 distinct < 13).
        assert pages[-1].total_expected == 13
        assert len({p.external_id for p in postings}) == 12
        assert len(pages) >= 6


async def test_bucket_at_cap_recurses_with_second_facet(transport, monkeypatch):
    monkeypatch.setattr(oracle, "CAP", 10)
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)
    # organizations: 111=12 (>= cap -> recurse), 222=3; S=15.
    # Within 111: categories 9001=7, 9002=5 partition 12.
    sub = {9001: 7, 9002: 5}
    facets = {
        "organizationsFacet": _facet_values([(111, 12), (222, 3)]),
        # Top-level categories sum 14 != 15 (one uncategorized): not a
        # partition, so organizations is chosen; categories partition
        # bucket 111 below.
        "categoriesFacet": _facet_values([(9001, 9), (9002, 5)]),
        "workplaceTypesFacet": _facet_values([("ORA_ON_SITE", 15)]),
    }
    sub_facets = {
        "categoriesFacet": _facet_values([(9001, 7), (9002, 5)]),
        "organizationsFacet": _facet_values([(111, 12)]),
    }

    def listing(request):
        finder = _finder(request)
        offset = int(finder["offset"])
        org = finder.get("selectedOrganizationsFacet")
        cat = finder.get("selectedCategoriesFacet")
        if org is None:
            return httpx.Response(200, json=_listing(15, _rows(0, 3), facets))
        if cat is None and org == "111":
            return httpx.Response(200, json=_listing(12, _rows(0, 3), sub_facets))
        if cat is not None:
            total = sub[int(cat)]
            start = 0 if cat == "9001" else 200
            return httpx.Response(
                200, json=_listing(total, _rows(start + offset, min(3, total - offset)))
            )
        rows = _rows(300 + offset, min(3, 3 - offset), org=222)
        return httpx.Response(200, json=_listing(3, rows))

    connector, tenant, client = transport(_sites_handler(listing))
    async with client:
        postings, pages = await _collect(connector, tenant)
        assert pages[-1].total_expected == 15
        assert len({p.external_id for p in postings}) == 15


async def test_no_partition_facet_is_incomplete(transport, monkeypatch):
    monkeypatch.setattr(oracle, "CAP", 10)
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)
    facets = {"categoriesFacet": _facet_values([(9001, 5), (9002, 5)])}  # sums 10 != 12

    def listing(request):
        return httpx.Response(200, json=_listing(12, _rows(0, 3), facets))

    connector, tenant, client = transport(_sites_handler(listing))
    async with client:
        postings, pages = await _collect(connector, tenant)
        assert pages[-1].total_expected == 12 and postings == []


async def test_real_fixture_shape_parses(transport):
    # A15: the trimmed live capture parses through the envelope checks.
    def listing(request):
        return httpx.Response(
            200, content=_fixture("listing_facets_shape.json"),
            headers={"content-type": "application/json"},
        )

    connector, tenant, client = transport(_sites_handler(listing))
    async with client:
        # Trimmed facets cannot prove the partition (only the 1-value
        # workplace facet sums to the total, and it cannot sub-partition
        # itself), so the walk fails closed with the frozen total unmet.
        postings, pages = await _collect(connector, tenant)
        assert pages[-1].total_expected == 12392  # frozen from live capture
        assert pages[-1].is_last and postings == []
        # A15 shape pin: the live row parses through the posting mapper.
        data = json.loads(_fixture("listing_facets_shape.json"))
        _total, rows, facets = connector._check_envelope(data)
        assert {f.name for f in facets} >= {"CATEGORIES", "ORGANIZATIONS"}
        posting = connector._posting(rows[0], HOST, SITE)
        assert posting.external_id == "25132631"
        assert posting.title == "F&B Adminstrative Assistant (m/w/d)"


# -- detail ------------------------------------------------------------------


def _detail_payload(req_id="00000000", **overrides):
    item = {
        "Id": req_id,
        "Title": "Role 00000000",
        "PostedDate": "2026-12-08",
        "PrimaryLocation": "Berlin, Germany",
        "LegalEmployer": "Example Hotels",
        "ExternalDescriptionStr": "<p>About the role</p>",
        "ExternalResponsibilitiesStr": "<p>Duties</p>",
        "ExternalQualificationsStr": "<p>Skills</p>",
    }
    item.update(overrides)
    return {"items": [item], "count": 1, "hasMore": False}


async def _one_posting(connector, tenant):
    page = await connector.list_page(tenant)
    return page.postings[0]


async def test_detail_mapping(transport, monkeypatch):
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)

    def listing(request):
        return httpx.Response(200, json=_listing(1, _rows(0, 1)))

    def handle(request):
        if "recruitingCEJobRequisitionDetails" in str(request.url):
            finder = parse_qs(urlsplit(str(request.url)).query)["finder"][0]
            assert 'Id="00000000"' in unquote(finder)
            return httpx.Response(200, json=_detail_payload())
        return _sites_handler(listing)(request)

    connector, tenant, client = transport(handle)
    async with client:
        posting = await _one_posting(connector, tenant)
        detailed = await connector.fetch_detail(tenant, posting)
        assert "<p>About the role</p>" in detailed.description_html
        assert "<p>Duties</p>" in detailed.description_html
        assert "<p>Skills</p>" in detailed.description_html
        assert detailed.company_raw == "Example Hotels"
        assert detailed.listing_raw is not None


async def test_detail_id_mismatch_and_missing_fields_rejected(transport, monkeypatch):
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)

    def listing(request):
        return httpx.Response(200, json=_listing(1, _rows(0, 1)))

    for payload in (
        _detail_payload(req_id="99999999"),
        _detail_payload(ExternalDescriptionStr=None,
                        ExternalResponsibilitiesStr=None,
                        ExternalQualificationsStr=None),
    ):
        def handle(request, payload=payload):
            if "Details" in str(request.url):
                return httpx.Response(200, json=payload)
            return _sites_handler(listing)(request)

        connector, tenant, client = transport(handle)
        async with client:
            posting = await _one_posting(connector, tenant)
            with pytest.raises(ConnectorParseError):
                await connector.fetch_detail(tenant, posting)


async def test_detail_connection_reset_is_transient_not_listing_failure(transport, monkeypatch):
    monkeypatch.setattr(oracle, "PAGE_SIZE", 3)

    def listing(request):
        return httpx.Response(200, json=_listing(1, _rows(0, 1)))

    def handle(request):
        if "Details" in str(request.url):
            raise httpx.ConnectError("connection reset", request=request)
        return _sites_handler(listing)(request)

    connector, tenant, client = transport(handle)
    async with client:
        posting = await _one_posting(connector, tenant)
        assert posting.description_html == ""  # listing unaffected
        with pytest.raises(httpx.ConnectError):
            await connector.fetch_detail(tenant, posting)


# -- contract + cursor -------------------------------------------------------


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p["items"][0].update(TotalJobsCount="7"),
        lambda p: p["items"][0].update(requisitionList={}),
        lambda p: p["items"][0]["requisitionList"][0].update(Title=""),
        lambda p: p["items"][0]["requisitionList"][0].update(Id="bad id!"),
        lambda p: p["items"][0]["requisitionList"][0].update(PostedDate="08/12/2026"),
        lambda p: p["items"][0].update(organizationsFacet=[{"Id": 1, "TotalCount": -1}]),
    ],
)
async def test_listing_contract_violations_rejected(transport, mutate):
    payload = _listing(1, _rows(0, 1), {"organizationsFacet": _facet_values([(111, 1)])})
    mutate(payload)
    connector, tenant, client = transport(
        _sites_handler(lambda r: httpx.Response(200, json=payload))
    )
    async with client:
        with pytest.raises(ConnectorParseError):
            await connector.list_page(tenant)


async def test_t3_incoherent_row_rejected(transport):
    payload = _listing(
        1, _rows(0, 1, org=999), {"organizationsFacet": _facet_values([(111, 1)])}
    )
    connector, tenant, client = transport(
        _sites_handler(lambda r: httpx.Response(200, json=payload))
    )
    async with client:
        with pytest.raises(ConnectorParseError, match="incoherent"):
            await connector.list_page(tenant)


async def test_cursor_tamper_rejected(transport):
    connector, tenant, client = transport(
        _sites_handler(lambda r: httpx.Response(200, json=_listing(0, [])))
    )
    async with client:
        for bad in ("or1:{}", "wd1:{}", "or1:notjson", ""):
            with pytest.raises(ValueError):
                await connector.list_page(tenant, bad)


def test_dep_c16_declaration_complete():
    assert set(DEP_C_16) == {
        "description_availability", "description_format", "detail_fetch_route",
        "detail_budget_class", "rate_domain", "extraction_state_mapping",
        "description_languages", "description_stability", "permission_basis",
        "coverage_claim_basis",
    }
    assert DEP_C_16["description_availability"] == "detail-required"
    assert "20/run" in DEP_C_16["detail_budget_class"]
    assert "source+host+platform" in DEP_C_16["rate_domain"]
    assert "M23" in DEP_C_16["permission_basis"]
