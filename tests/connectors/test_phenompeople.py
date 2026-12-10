"""Sanitized discovery fixtures and MockTransport only. No public site calls.

The /widgets surface is public-but-undocumented, so these A15 contract
tests pin every consumed field, the facet-sum + geo-guard completeness
proof (D08-07), the U-D9/D08-06 system-of-record identity rules, the
single-attempt POST rule (D08-03), and the wrong-identifier traps
T1-T3.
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
from jobindex.connectors.phenom import (
    DEP_C_16,
    PhenomConnector,
    PhenomPosting,
    discover_careers,
    sor_evidence,
)
from jobindex.db.enums import TransportClass

FIX = Path(__file__).parents[1] / "fixtures" / "phenompeople"
ENTRY = "https://careers.mastercard.com/us/en"
HOST = "careers.mastercard.com"


def _fixture(name):
    return (FIX / name).read_bytes()


@pytest.mark.parametrize(
    "url",
    [
        ENTRY,
        ENTRY + "/",
        ENTRY + "/job/R-281567/Director",
        "https://jobs.cvshealth.com/",
        "https://careers.allianz.com/en",
    ],
)
def test_discovery(url):
    tenant = discover_careers(url)
    assert tenant.tenant_key == url.split("/")[2]


@pytest.mark.parametrize(
    "url",
    [
        "http://careers.mastercard.com/us/en",
        "https://careers.mastercard.com/us/en?x=1",
        "https://user@careers.mastercard.com/us/en",
        "https://careers.mastercard.com:443/us/en",
        "https://CAREERS.mastercard.com/us/en",
        "https://careers.mastercard.com/a/b/c/d",
        "https://127.0.0.1/us/en",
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
                "phenompeople",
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
        return PhenomConnector(context), tenant, client

    return setup


def _row(job_id, country="United States of America", **overrides):
    row = {
        "jobId": job_id,
        "reqId": job_id,
        "jobSeqNo": f"SEQ{job_id}",
        "title": f"Role {job_id}",
        "type": "Full time",
        "postedDate": "2026-11-29T00:00:00.000+0000",
        "dateCreated": "2026-06-30T16:38:44.229+0000",
        "cityStateCountry": "Purchase, New York, United States of America",
        "location": "Purchase, United States of America, 10577-2509",
        "multi_location_array": [
            {
                "latlong": {"lon": -73.7, "lat": 41.0},
                "location": "Purchase, United States of America, 10577-2509",
            }
        ],
        "country": country,
        "category": "Sales",
        "descriptionTeaser": "Teaser text",
        "applyUrl": (
            "https://mastercard.wd1.myworkdayjobs.com/CorporateCareers/job/"
            f"Purchase-New-York/Role-{job_id}_{job_id}/apply"
        ),
        "externalApply": False,
        "locale": "en_US",
    }
    row.update(overrides)
    return row


def _facets(country_counts, category_counts=None):
    """Live-pinned aggregations shape: [{field, value:{label: count}}]."""
    facets = [{"field": "country", "value": dict(country_counts)}]
    if category_counts is not None:
        facets.append({"field": "category", "value": dict(category_counts)})
    return facets


def _envelope(total, rows, facets=None, status=200):
    data = {"jobs": rows}
    if facets is not None:
        data["aggregations"] = facets
    return {"refineSearch": {"status": status, "hits": len(rows), "totalHits": total, "data": data}}


def _board_handler(rows, facets, totals=None, calls=None):
    """Serve offset pages over ``rows``; ``totals`` overrides per-call totalHits."""

    def handler(request):
        if calls is not None:
            calls.append(request)
        body = json.loads(request.content)
        offset = body["from"]
        size = body["size"]
        selected = body.get("selected_fields") or {}
        pool = rows
        for field_name, values in selected.items():
            pool = [r for r in pool if r.get(field_name) in values]
        page = pool[offset : offset + size]
        total = totals.pop(0) if totals else len(pool)
        return httpx.Response(200, json=_envelope(total, page, facets))

    return handler


async def _walk(connector, tenant):
    postings = []
    cursor = None
    while True:
        page = await connector.list_page(tenant, cursor)
        postings.extend(page.postings)
        if page.is_last:
            return postings, page
        cursor = page.next_cursor
        assert cursor is not None


def test_contract_surface():
    assert PhenomConnector.platform_key == "phenompeople"
    assert PhenomConnector.transport is TransportClass.API_JSON
    assert closure_eligible(PhenomConnector.completeness)
    assert issubclass(PhenomPosting, object)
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
    assert DEP_C_16["description_availability"] == "detail-required"
    assert "20/run" in DEP_C_16["detail_budget_class"]
    assert "per-fetch" in DEP_C_16["detail_budget_class"]
    assert "M23" in DEP_C_16["permission_basis"]
    assert "downstream" in DEP_C_16["coverage_claim_basis"]


def test_connector_protocol(transport):
    connector, _tenant, _client = transport(lambda r: httpx.Response(200, json=_envelope(0, [])))
    assert isinstance(connector, Connector)


async def test_full_walk_with_facet_proof(transport):
    rows = [_row(f"R-{1000 + i}") for i in range(250)]
    # Country counts inflate under multi-location jobs (live-measured
    # 494 vs total 480); category partitions exactly.
    facets = _facets({"United States of America": 260}, {"Sales": 250})
    calls = []
    connector, tenant, _ = transport(_board_handler(rows, facets, calls=calls))
    postings, last = await _walk(connector, tenant)
    # Flat phase (250) + country-union phase (250) both emit postings;
    # ingestion reconciles distinct ids against total_expected.
    assert len(postings) == 250
    assert last.is_last and last.total_expected == 250
    assert {p.external_id for p in postings} == {f"R-{1000 + i}" for i in range(250)}
    # POST discipline: single attempt per page, credentials stripped.
    # 1 start probe + 3 partition-bucket pages (single-walk proof).
    assert len(calls) == 4
    for call in calls:
        assert call.method == "POST"
        assert "authorization" not in call.headers
        assert "cookie" not in call.headers
        body = json.loads(call.content)
        assert body["ddoKey"] == "refineSearch"
        assert body["global"] is True
        assert body["counts"] is True
        assert body["size"] == 100
    first = postings[0]
    assert first.source_url.startswith(f"https://{HOST}/us/en/job/R-1000/")
    assert first.apply_urls[0].endswith("_R-1000/apply")
    assert first.description_html == ""  # teaser is not a description
    assert first.raw["_sor"]["identity_basis"] == "reqid-equality"
    assert first.raw["_sor"]["sor"] == "downstream"


async def test_country_facet_truncation_fails_closed(transport):
    # Geo guard: a country facet summing below totalHits means the
    # aggregations are truncated/personalized — never FULL.
    rows = [_row(f"R-{1000 + i}") for i in range(250)]
    facets = _facets({"United States of America": 100}, {"Sales": 250})
    connector, tenant, _ = transport(_board_handler(rows, facets))
    with pytest.raises(ConnectorParseError, match="completeness proof failed"):
        await _walk(connector, tenant)


async def test_min_countries_breadth_guard(transport):
    # Onboarding-pinned country breadth (geo-personalization guard):
    # a route returning fewer countries than pinned fails closed.
    rows = [_row(f"R-{1000 + i}") for i in range(250)]
    facets = _facets({"United States of America": 260}, {"Sales": 250})
    base = discover_careers(ENTRY)
    config = dict(base.config)
    config["min_countries"] = 5
    connector, tenant, _ = transport(_board_handler(rows, facets), config=config)
    with pytest.raises(ConnectorParseError, match="completeness proof failed"):
        await _walk(connector, tenant)


async def test_missing_facets_never_full(transport):
    rows = [_row(f"R-{1000 + i}") for i in range(3)]
    connector, tenant, _ = transport(_board_handler(rows, None))
    with pytest.raises(ConnectorParseError, match="completeness proof failed"):
        await _walk(connector, tenant)


async def test_no_partition_facet_never_full(transport):
    rows = [_row(f"R-{1000 + i}") for i in range(3)]
    # Neither facet partitions the total (country inflated, category short).
    facets = _facets({"United States of America": 5}, {"Sales": 2})
    connector, tenant, _ = transport(_board_handler(rows, facets))
    with pytest.raises(ConnectorParseError, match="completeness proof failed"):
        await _walk(connector, tenant)


async def test_unstable_total_rewalks_then_full(transport):
    rows = [_row(f"R-{1000 + i}", country="United States of America") for i in range(150)]
    rows += [_row(f"R-{2000 + i}", country="Canada") for i in range(100)]
    facets = _facets({"United States of America": 160, "Canada": 110}, {"Sales": 250})
    # Walk 1 flat total drifts 250 -> 249; walk 2 is stable throughout.
    totals = [250, 249, 250]
    connector, tenant, _ = transport(_board_handler(rows, facets, totals=totals))
    postings, last = await _walk(connector, tenant)
    assert last.is_last and last.total_expected == 250
    ids = [p.external_id for p in postings]
    assert len(set(ids)) == 250


async def test_ordering_churn_overshoot_recovers(transport):
    # Relevance-order churn: pages overlap and skip; the overshoot
    # bucket walk still reconciles distinct ids exactly (live-measured
    # failure mode on Mastercard before this design).
    rows = [_row(f"R-{1000 + i}") for i in range(250)]
    facets = _facets({"United States of America": 260}, {"Sales": 250})
    windows = [(0, 100), (90, 190), (180, 250)]

    def handler(request):
        body = json.loads(request.content)
        selected = body.get("selected_fields") or {}
        pool = rows
        for field_name, values in selected.items():
            pool = [r for r in pool if r.get(field_name) in values]
        offset = body["from"]
        if not selected and offset == 0:
            return httpx.Response(200, json=_envelope(250, pool[:100], facets))
        idx = min(offset // 100, len(windows) - 1)
        lo, hi = windows[idx]
        page = pool[lo:hi]
        if idx == 2:
            page = page + pool[:30]  # wrap-around repeats
        return httpx.Response(200, json=_envelope(len(pool), page, facets))

    connector, tenant, _ = transport(handler)
    postings, last = await _walk(connector, tenant)
    assert last.is_last and last.total_expected == 250
    assert len({p.external_id for p in postings}) == 250


async def test_bucket_retry_from_zero_recovers_hidden_ids(transport):
    # Live-measured failure: page 2 repeats rows, offset reaches the
    # bucket total, next page is empty with ids still hidden behind
    # the boundary. Retry-from-zero (fresh order) surfaces them.
    rows = [_row(f"R-{1000 + i}") for i in range(250)]
    facets = _facets({"United States of America": 260}, {"Sales": 250})
    windows: list[tuple[int, int] | None] = [(0, 100), (90, 190), None, (150, 250)]
    calls: dict[str, int] = {}

    def handler(request):
        body = json.loads(request.content)
        selected = body.get("selected_fields") or {}
        if not selected and not calls:
            return httpx.Response(200, json=_envelope(250, rows[:100], facets))
        key = next(iter(selected.values()))[0] if selected else "flat"
        idx = calls.get(key, 0)
        calls[key] = idx + 1
        window = windows[idx % len(windows)]
        page = [] if window is None else rows[window[0] : window[1]]
        return httpx.Response(200, json=_envelope(250, page, facets))

    connector, tenant, _ = transport(handler)
    postings, last = await _walk(connector, tenant)
    assert last.is_last and last.total_expected == 250
    assert len({p.external_id for p in postings}) == 250


async def test_bucket_total_unstable_fails_closed(transport):
    rows = [_row(f"R-{1000 + i}", country="United States of America") for i in range(150)]
    rows += [_row(f"R-{2000 + i}", country="Canada") for i in range(100)]
    facets = _facets({"United States of America": 150, "Canada": 100}, {"Sales": 250})

    def handler(request):
        body = json.loads(request.content)
        selected = body.get("selected_fields") or {}
        pool = rows
        for field_name, values in selected.items():
            pool = [r for r in pool if r.get(field_name) in values]
        offset = body["from"]
        page = pool[offset : offset + body["size"]]
        total = len(pool)
        if selected:
            total += 10  # bucket total unreachable: distinct can never exhaust it
        return httpx.Response(200, json=_envelope(total, page, facets))

    connector, tenant, _ = transport(handler)
    with pytest.raises(ConnectorParseError, match="completeness proof failed"):
        await _walk(connector, tenant)


async def test_zero_total_indeterminate_t1(transport):
    connector, tenant, _ = transport(lambda r: httpx.Response(200, json=_envelope(0, [])))
    with pytest.raises(ConnectorParseError, match="indeterminate"):
        await connector.list_page(tenant)


async def test_zero_total_verified_empty_t2(transport):
    config = {"url_prefix": "us/en", "empty_verified": True}
    connector, tenant, _ = transport(
        lambda r: httpx.Response(200, json=_envelope(0, [])), config=config
    )
    page = await connector.list_page(tenant)
    assert page.is_last and page.total_expected == 0 and page.postings == ()


async def test_zero_total_contradicted_by_facets(transport):
    facets = _facets({"United States of America": 5}, {"Sales": 5})
    connector, tenant, _ = transport(lambda r: httpx.Response(200, json=_envelope(0, [], facets)))
    with pytest.raises(ConnectorParseError, match="contradict"):
        await connector.list_page(tenant)


async def test_first_page_plausibility_t3(transport):
    # totalHits smaller than the rows on page 1: wrong-host garbage.
    rows = [_row("R-1"), _row("R-2")]
    connector, tenant, _ = transport(
        lambda r: httpx.Response(200, json=_envelope(1, rows, _facets({"X": 1}, {"S": 1})))
    )
    with pytest.raises(ConnectorParseError):
        await connector.list_page(tenant)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda e: e["refineSearch"].update(status=500),
        lambda e: e["refineSearch"].update(totalHits="463"),
        lambda e: e["refineSearch"]["data"].update(jobs={}),
        lambda e: e["refineSearch"].update(hits=99),
        lambda e: e.pop("refineSearch"),
    ],
)
async def test_envelope_drift_rejected(transport, mutate):
    envelope = _envelope(1, [_row("R-1")], _facets({"United States of America": 1}, {"Sales": 1}))
    mutate(envelope)
    connector, tenant, _ = transport(lambda r: httpx.Response(200, json=envelope))
    with pytest.raises(ConnectorParseError):
        await connector.list_page(tenant)


@pytest.mark.parametrize(
    "override",
    [
        {"jobId": "bad id!"},
        {"jobId": ""},
        {"title": ""},
        {"reqId": 42},
        {"applyUrl": "http://mastercard.wd1.myworkdayjobs.com/x"},
        {"applyUrl": "https://user@mastercard.wd1.myworkdayjobs.com/x"},
        {"applyUrl": ""},
        {"postedDate": "29-11-2026"},
        {"multi_location_array": "Purchase"},
    ],
)
async def test_row_drift_rejected(transport, override):
    rows = [_row("R-1", **override)]
    facets = _facets({"United States of America": 1}, {"Sales": 1})
    connector, tenant, _ = transport(_board_handler(rows, facets))
    with pytest.raises(ConnectorParseError):
        await connector.list_page(tenant)


async def test_duplicate_id_in_page_rejected(transport):
    rows = [_row("R-1"), _row("R-1")]
    facets = _facets({"United States of America": 2}, {"Sales": 2})
    connector, tenant, _ = transport(_board_handler(rows, facets))
    with pytest.raises(ConnectorParseError, match="Duplicate"):
        await connector.list_page(tenant)


async def test_remote_only_when_all_locations_remote(transport):
    rows = [
        _row(
            "R-1",
            multi_location_array=[
                {"location": "Remote, United States of America"},
                {"location": "Remote, Canada"},
            ],
        ),
        _row(
            "R-2",
            multi_location_array=[
                {"location": "Remote, United States of America"},
                {"location": "Purchase, United States of America"},
            ],
        ),
    ]
    facets = _facets({"United States of America": 2}, {"Sales": 2})
    connector, tenant, _ = transport(_board_handler(rows, facets))
    postings, _last = await _walk(connector, tenant)
    by_id = {p.external_id: p for p in postings}
    assert by_id["R-1"].remote_raw == "remote"
    assert by_id["R-2"].remote_raw is None


def test_sor_reqid_equality_verified():
    sor = sor_evidence(
        "https://mastercard.wd1.myworkdayjobs.com/CorporateCareers/job/"
        "Purchase-New-York/Director_R-281567/apply",
        "R-281567",
    )
    assert sor["identity_basis"] == "reqid-equality"
    assert sor["sor"] == "downstream"
    assert sor["downstream_platform"] == "workday"
    assert sor["downstream_req_id"] == "R-281567"


async def test_bucket_churn_shifted_sum_still_full(transport):
    # Live churn during the walk: one job moves category (Sales +1,
    # Engineering -1) after the facet read. Bucket totals shift vs
    # facet counts but reconcile in sum with exclusive buckets, so
    # the single partition walk still proves FULL.
    sales = [_row(f"R-{1000 + i}", category="Sales") for i in range(200)]
    eng = [_row(f"R-{2000 + i}", category="Engineering") for i in range(50)]
    facets = _facets({"United States of America": 260}, {"Sales": 200, "Engineering": 50})

    def handler(request):
        body = json.loads(request.content)
        selected = body.get("selected_fields") or {}
        if not selected:
            return httpx.Response(200, json=_envelope(250, sales[:100], facets))
        key = next(iter(selected.values()))[0]
        pool = [*sales, eng[0]] if key == "Sales" else eng[1:]
        offset = body["from"]
        page = pool[offset : offset + body["size"]]
        return httpx.Response(200, json=_envelope(len(pool), page, facets))

    connector, tenant, _ = transport(handler)
    postings, last = await _walk(connector, tenant)
    assert last.is_last and last.total_expected == 250
    assert len({p.external_id for p in postings}) == 250


def test_sor_successfactors_reqid_equality():
    # Allianz live shape: career_job_req_id equals the Phenom reqId.
    ev = sor_evidence(
        "https://career5.successfactors.eu/careers?company=AZGROUPPROD"
        "&career_job_req_id=103928&career_ns=job_application",
        "103928",
    )
    assert ev["identity_basis"] == "reqid-equality"
    assert ev["sor"] == "downstream"
    assert ev["downstream_platform"] == "sapsuccessfactors"
    mismatch = sor_evidence(
        "https://career5.successfactors.eu/careers?career_job_req_id=999999",
        "103928",
    )
    assert mismatch["identity_basis"] == "reqid-mismatch"
    assert mismatch["sor"] == "phenom-occurrence"


async def test_multi_membership_partition_falls_back_to_flat(transport):
    # Allianz live shape: facet counts partition by primary category
    # but the category filter matches multi-category jobs in several
    # buckets (bucket total > facet count). Main falls back to flat;
    # facet arithmetic + two flat digests still prove FULL.
    rows = [_row(f"R-{1000 + i}", category="Sales") for i in range(200)]
    rows += [_row(f"R-{2000 + i}", category="Engineering") for i in range(50)]
    facets = _facets({"United States of America": 260}, {"Sales": 200, "Engineering": 50})

    def handler(request):
        body = json.loads(request.content)
        selected = body.get("selected_fields") or {}
        pool = rows
        for field_name, values in selected.items():
            if field_name == "category":
                # Multi-membership: 10 Engineering jobs also match Sales.
                pool = [
                    r
                    for r in rows
                    if r["category"] in values
                    or (values == ["Sales"] and int(r["jobId"].split("-")[1]) < 2010)
                ]
            else:
                pool = [r for r in pool if r.get(field_name) in values]
        offset = body["from"]
        page = pool[offset : offset + body["size"]]
        return httpx.Response(200, json=_envelope(len(pool), page, facets))

    connector, tenant, _ = transport(handler)
    postings, last = await _walk(connector, tenant)
    assert last.is_last and last.total_expected == 250
    assert len({p.external_id for p in postings}) == 250


def test_sor_host_alone_insufficient():
    # D08-06: downstream host without a matching requisition id never
    # establishes canonical identity.
    sor = sor_evidence(
        "https://mastercard.wd1.myworkdayjobs.com/CorporateCareers/job/Purchase/Director/apply",
        "R-281567",
    )
    assert sor["identity_basis"] in {"host-hint-only", "reqid-mismatch"}
    assert sor["sor"] == "phenom-occurrence"


def test_sor_reqid_versioned_is_candidate_not_verified():
    # Live-measured Workday version suffix (R-281568-1 vs R-281568):
    # candidate link only — ingestion dedup must confirm identity.
    sor = sor_evidence(
        "https://mastercard.wd1.myworkdayjobs.com/CorporateCareers/job/"
        "Purchase/Director_R-281568-1/apply",
        "R-281568",
    )
    assert sor["identity_basis"] == "reqid-versioned"
    assert sor["sor"] == "downstream-candidate"
    assert sor["downstream_req_id"] == "R-281568-1"


def test_sor_reqid_mismatch_never_merges():
    sor = sor_evidence(
        "https://mastercard.wd1.myworkdayjobs.com/CorporateCareers/job/"
        "Purchase/Director_R-999999/apply",
        "R-281567",
    )
    assert sor["identity_basis"] == "reqid-mismatch"
    assert sor["sor"] == "phenom-occurrence"


def test_sor_unknown_downstream():
    sor = sor_evidence("https://example.com/apply/123", "R-281567")
    assert sor["identity_basis"] == "none"
    assert sor["sor"] == "phenom-occurrence"
    assert sor["downstream_platform"] is None


async def test_sor_both_occurrences_preserved(transport):
    """Phenom occurrence keeps its own source_url + downstream applyUrl.

    Dedup clustering (ingestion) preserves both occurrences; the
    connector must not collapse the Phenom occurrence into the
    downstream one or drop its attribution.
    """
    rows = [_row("R-281567")]
    facets = _facets({"United States of America": 1}, {"Sales": 1})
    connector, tenant, _ = transport(_board_handler(rows, facets))
    postings, _last = await _walk(connector, tenant)
    posting = postings[0]
    assert posting.source_url.startswith(f"https://{HOST}/us/en/job/R-281567/")
    assert posting.apply_urls[0].startswith("https://mastercard.wd1.myworkdayjobs.com/")
    assert posting.raw["_sor"]["phenom_req_id"] == "R-281567"
    assert posting.raw["_sor"]["downstream_req_id"] == "R-281567"
    assert posting.raw["jobId"] == "R-281567"  # Phenom occurrence identity intact


async def test_detail_jsonld(transport):
    listing = json.loads(_fixture("listing_mastercard.json"))
    job = listing["refineSearch"]["data"]["jobs"][0]
    facets = _facets({"United States of America": 463}, {"Sales": 463})

    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, json=_envelope(463, [job], facets))
        return httpx.Response(
            200,
            content=_fixture("detail_mastercard.html"),
            headers={"content-type": "text/html"},
        )

    connector, tenant, _ = transport(handler)
    page = await connector.list_page(tenant)
    posting = page.postings[0]
    assert posting.external_id == "R-281567"
    detail = await connector.fetch_detail(tenant, posting)
    assert "Director, North American B2B" in detail.description_html
    assert detail.company_raw == "Mastercard"
    assert detail.employment_type_raw == "FULL_TIME"
    assert detail.posted_at_raw == "2026-11-29"
    assert "Purchase" in (detail.location_raw or "")
    assert detail.listing_raw is not None
    assert detail.listing_raw["jobId"] == "R-281567"


async def test_detail_identifier_mismatch_rejected(transport):
    rows = [_row("R-1")]
    facets = _facets({"United States of America": 1}, {"Sales": 1})

    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, json=_envelope(1, rows, facets))
        return httpx.Response(
            200,
            content=_fixture("detail_mastercard.html"),
            headers={"content-type": "text/html"},
        )

    connector, tenant, _ = transport(handler)
    page = await connector.list_page(tenant)
    with pytest.raises(ConnectorParseError, match="identifier mismatch"):
        await connector.fetch_detail(tenant, page.postings[0])


async def test_detail_missing_jsonld_rejected(transport):
    rows = [_row("R-1")]
    facets = _facets({"United States of America": 1}, {"Sales": 1})

    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, json=_envelope(1, rows, facets))
        return httpx.Response(200, content=b"<html><body>no ld</body></html>")

    connector, tenant, _ = transport(handler)
    page = await connector.list_page(tenant)
    with pytest.raises(ConnectorParseError, match="no JobPosting"):
        await connector.fetch_detail(tenant, page.postings[0])


async def test_detail_requires_own_posting(transport):
    connector, tenant, _ = transport(lambda r: httpx.Response(200, json=_envelope(0, [])))
    foreign = PhenomPosting(
        external_id="R-1",
        title="Role",
        source_url=f"https://{HOST}/us/en/job/R-1/role",
        apply_urls=("https://example.com/apply",),
        tenant_key=HOST,
        source_id="other-source",
        req_id="R-1",
    )
    with pytest.raises(ValueError, match="posting of this source"):
        await connector.fetch_detail(tenant, foreign)


async def test_widgets_host_separate_domain(transport):
    rows = [_row("R-1")]
    facets = _facets({"United States of America": 1}, {"Sales": 1})
    calls = []
    config = {"url_prefix": "us/en", "widgets_host": "widgets.example.com"}
    connector, tenant, _ = transport(_board_handler(rows, facets, calls=calls), config=config)
    postings, last = await _walk(connector, tenant)
    # Flat + union phases both emit the single posting.
    assert len(postings) == 1 and last.total_expected == 1
    assert {p.external_id for p in postings} == {"R-1"}
    assert calls[0].url.host == "widgets.example.com"
    assert postings[0].source_url.startswith(f"https://{HOST}/")


async def test_invalid_cursor_rejected(transport):
    connector, tenant, _ = transport(lambda r: httpx.Response(200, json=_envelope(0, [])))
    with pytest.raises(ValueError, match="cursor"):
        await connector.list_page(tenant, "ph3:not-json")
    with pytest.raises(ValueError, match="cursor"):
        await connector.list_page(tenant, "wd1:{}")
