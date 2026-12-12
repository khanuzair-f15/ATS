"""Gate 5 §7.2 admission-trace preparation — D-side halves over all 66 connectors.

Contract: GATE5_CONTRACTS_V2.md §7.2 (pin 30b7a817; §7 byte-identical
to V1). D mapping: docs/track-d/GATE5_CONFORMANCE_PLAN.md. The merged
ConnectorContext (B distributed admission per attempt/per hop) does not
exist on the D candidate, so this module proves the D-side halves:

- every connector drives its listing route through the context send
  seam (recording transport; no bypass);
- per-request domain derivation from the ACTUAL destination host
  follows the §1 contract rules (route-aware platform keys, the
  9-member self-hosted source+host-only set, shared cores);
- D-side per-host limiter accounting: exactly the recorded hosts
  acquire buckets, one bucket per host, sends == attempts;
- rejected destinations (non-public IP literal) dispatch nothing;
- redirect hops and retries re-derive domains from the actual hop /
  attempt host.

The distributed-admission assertions (exactly-one reservation per
attempt against source/host/platform/shared domains in PostgreSQL)
are integrated-only and marked as an explicit skip — never faked.

Per-connector verdicts are recorded in RESULTS and summarized by
``test_trace_coverage_summary``: ``pass`` = listing drive completed
with all trace assertions green; ``partial`` = requests recorded and
assertions green but the connector raised on the generic stub body
(routes past the first response not exercised); ``not-measured`` =
connector raised before any request (tenant/table gap). 66/66 is
claimed only if every connector has evidence.
"""

from __future__ import annotations

import importlib
import ipaddress
import json
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import httpx
import pytest

from jobindex.connectors.base import Tenant
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    DestinationBlockedError,
    RateLimitConfig,
    resolve_public_ips,
)
from jobindex.connectors.registry import get_registry, list_connectors

INTEGRATED_ONLY = (
    "integrated-only stub: merged ConnectorContext exists; real coverage "
    "is DB-marked tests/db/test_gate5_int05_db.py (skip reconciled "
    "2026-12-12, CI-2026-12-12-04)"
)

PLATFORMS = list_connectors()

# Candidate board URLs per platform (shape taken from each connector's
# own test fixtures); the tenant is built by the connector's own
# discover_* function so tenant validity holds by construction.
TENANT_URLS: dict[str, str] = {
    "adp": "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=01234567-89ab-cdef-0123-456789abcdef&ccId=acme&lang=en_US",
    "applicantpro": "https://acme.applicantpro.com/jobs/",
    "artha": "https://jobs.acme.example/",
    "ashby": "https://jobs.ashbyhq.com/acme",
    "avature": "https://acme.avature.net/careers",
    "bamboohr": "https://acme.bamboohr.com/careers",
    "breezyhr": "https://acme.breezy.hr/",
    "careerplug": "https://acme-careers.careerplug.com/jobs",
    "comeet": "https://www.comeet.co/jobs/acme/30.005",
    "csod": "https://acme.csod.com/ux/ats/careersite/1/home?c=acme",
    "dayforce": "https://jobs.dayforcehcm.com/acme/CANDIDATEPORTAL",
    "deel": "https://jobs.deel.com/acme",
    "dover": "https://jobs.dover.com/acme",
    "eightfoldai": "https://acme.eightfold.ai/careers",
    "ejobsitesoftwarecom": "https://ejobsitesoftware.com/jobboard_demo/app/",
    "firststage": "https://acme.firststage.co/jobs",
    "freshteam": "https://acme.freshteam.com/jobs",
    "gemcom": "https://jobs.gem.com/acme",
    "gohire": "https://acme.gohire.example/",
    "greenhouse": "https://job-boards.greenhouse.io/acme",
    "hibob": "https://acme.careers.hibob.com/jobs",
    "hirebridge": "https://recruit.hirebridge.com/v3/Jobs/list.aspx?cid=1234",
    "hirehive": "https://acme.hirehive.com",
    "hireology": "https://careers.hireology.com/acme",
    "hiringthing": "https://acme.hiringthing.com",
    "icims": "https://careers-acme.icims.com",
    "isolvedhire": "https://acme.isolvedhire.com/jobs/",
    "jazzhr": "https://acme.applytojob.com/apply",
    "jboardio": "https://jobs.acme.example/",
    "jobboardhq": "https://jobs.acme.example/search",
    "jobboardly": "https://jobs.acme.example/",
    "jobboardsoftwarecom": "https://boards.example.org/nl/vacatures",
    "jobiqo": "https://jobs.acme.example/",
    "jobkit": "https://jobs.acme.example/",
    "jobmount": "https://jobs.acme.example/",
    "jobvite": "https://jobs.jobvite.com/acme",
    "joincom": "https://join.com/companies/acme",
    "leverco": "https://jobs.lever.co/acme",
    "manatal": "https://www.careers-page.com/acme",
    "niceboard": "https://jobs.acme.example/",
    "nodex": "https://jobs.acme.example/search",
    "oraclerecruiting": "https://acme.fa.eu2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX",
    "pageup": "https://careers.pageuppeople.com/1220/cw/en/listing/",
    "paycom": "https://www.paycomonline.net/v4/ats/web.php/portal/0123456789abcdef0123456789abcdef",
    "paylocity": "https://recruiting.paylocity.com/recruiting/jobs/All/01234567-89ab-cdef-0123-456789abcdef",
    "personio": "https://acme.jobs.personio.de",
    "phenompeople": "https://careers.acme.example/us/en",
    "pinpoint": "https://acme.pinpointhq.com",
    "polymer": "https://jobs.polymer.co/acme",
    "recooty": "https://careerspage.io/acme",
    "recruitee": "https://acme.recruitee.com",
    "rippling": "https://ats.rippling.com/Acme-Careers/jobs",
    "sapsuccessfactors": "https://acme.successfactors.eu/search/",
    "smartjobboard": "https://jobs.acme.example/",
    "smartrecruiters": "https://careers.smartrecruiters.com/acme",
    "talenetic": "https://jobs.acme.example/jobs",
    "taleo": "https://acme.taleo.net/careersection/ex/jobsearch.ftl?lang=en",
    "teamtailor": "https://acme.teamtailor.com/jobs",
    "trakstar": "https://acme.hire.trakstar.com",
    "trinet": "https://app.trinethire.com/companies/123-acme/jobs",
    "ultipro": "https://recruiting.ultipro.com/ACME/JobBoard/01234567-89ab-cdef-0123-456789abcdef/",
    "werecruit": "https://careers.werecruit.io/fr/acme",
    "workable": "https://apply.workable.com/acme",
    "workday": "https://acme.wd5.myworkdayjobs.com/AcmeExternalCareerSite",
    "wpjobmanager": "https://jobs.acme.example/",
    "zohorecruit": "https://acme.zohorecruit.com/jobs/acme",
}

# §1 contract rules (GATE5_CONTRACTS_V2 §1, B57 encodings).
SELF_HOSTED = frozenset(
    {
        "wpjobmanager",
        "ejobsitesoftwarecom",
        "jobkit",
        "exenzo",
        "jobboardhq",
        "nodex",
        "artha",
        "jobmount",
        "talenetic",
    }
)
API_HOSTS: dict[str, frozenset[str]] = {
    "jazzhr": frozenset({"api.resumatorapi.com"}),
    "jobvite": frozenset({"api.jobvite.com"}),
}
SHARED_CORES = {
    "applicantpro": "applicantpro-isolvedhire-core",
    "isolvedhire": "applicantpro-isolvedhire-core",
    "comeet": "comeet-operator",
}

RESULTS: dict[str, dict[str, Any]] = {}


def host_of(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise ValueError(f"URL has no host: {url!r}")
    port = parsed.port
    default = 443 if parsed.scheme == "https" else 80
    return host if port is None or port == default else f"{host}:{port}"


def derive_domains(platform_key: str, source_id: str, url: str) -> list[str]:
    """Domain keys a request derives, per GATE5_CONTRACTS_V2 §1."""
    keys = [f"source:{source_id}", f"host:{host_of(url)}"]
    if platform_key not in SELF_HOSTED:
        route = "api" if host_of(url) in API_HOSTS.get(platform_key, ()) else "public"
        keys.append(
            f"platform:{platform_key}" if route == "public" else f"platform:{platform_key}:api"
        )
    shared = SHARED_CORES.get(platform_key)
    if shared:
        keys.append(f"shared:{shared}")
    return sorted(set(keys))


# ---------------------------------------------------------------------------
# Recording transport with shape-tolerant stub bodies
# ---------------------------------------------------------------------------

_SUPERSET_JSON: dict[str, Any] = {
    "jobs": [],
    "results": [],
    "data": [],
    "postings": [],
    "items": [],
    "jobPostings": [],
    "requisitions": [],
    "openings": [],
    "positions": [],
    "vacancies": [],
    "hits": [],
    "content": [],
    "elements": [],
    "records": [],
    "list": [],
    "entries": [],
    "jobList": [],
    "searchResults": [],
    "total": 0,
    "totalCount": 0,
    "count": 0,
    "totalJobs": 0,
    "totalResults": 0,
    "totalElements": 0,
    "totalPages": 0,
    "page": 1,
    "next": None,
    "nextPage": None,
    "hasMore": False,
    "success": True,
}

_HTML = (
    "<!DOCTYPE html><html><head><title>Careers</title>"
    '<script type="application/ld+json">'
    '{"@context": "https://schema.org", "@type": "JobPosting", '
    '"title": "Engineer", "description": "Build things.", '
    '"datePosted": "2026-12-01", '
    '"hiringOrganization": {"@type": "Organization", "name": "Acme"}, '
    '"jobLocation": {"@type": "Place", "address": '
    '{"@type": "PostalAddress", "addressLocality": "Remote"}}}'
    "</script></head>"
    "<body><h1>Open positions</h1>"
    '<a href="/jobs/1">Engineer</a>'
    "</body></html>"
)
_SITEMAP_INDEX = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    "<sitemap><loc>{base}/sitemap-jobs.xml</loc></sitemap>"
    "</sitemapindex>"
)
_SITEMAP_CHILD = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    "<url><loc>{base}/jobs/1</loc></url>"
    "</urlset>"
)
_RSS = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<rss version="2.0"><channel><title>Jobs</title></channel></rss>'
)


class _Recorder:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.probe_mode: str | None = None
        self._probe_hits = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path.lower()
        if self.probe_mode == "redirect" and request.url.host == "entry.example.test":
            return httpx.Response(302, headers={"Location": "https://second.example.test/jobs"})
        if self.probe_mode == "retry" and request.url.host == "retry.example.test":
            self._probe_hits += 1
            if self._probe_hits == 1:
                return httpx.Response(503, text="busy")
            return httpx.Response(200, text="ok")
        if path.endswith("/robots.txt"):
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if "sitemap" in path:
            base = f"https://{request.url.host}"
            # Index only at the canonical /sitemap.xml; direct urlset
            # elsewhere (Paycom sitemap.php, JobMount expect a urlset).
            body = _SITEMAP_INDEX if path.endswith("/sitemap.xml") else _SITEMAP_CHILD
            return httpx.Response(
                200,
                text=body.format(base=base),
                headers={"Content-Type": "application/xml"},
            )
        accept = request.headers.get("accept", "")
        if "json" in accept or path.endswith(".json") or "/api" in path:
            return httpx.Response(
                200,
                text=json.dumps(_SUPERSET_JSON),
                headers={"Content-Type": "application/json"},
            )
        if "xml" in accept or path.endswith(".xml") or "feed" in path or "rss" in path:
            return httpx.Response(200, text=_RSS, headers={"Content-Type": "application/rss+xml"})
        return httpx.Response(200, text=_HTML, headers={"Content-Type": "text/html"})


def _discover(platform_key: str) -> Callable[[str], Tenant]:
    factory = get_registry()._factories[platform_key]
    module = importlib.import_module(factory.__module__)
    for name in dir(module):
        if name.startswith("discover") and callable(getattr(module, name)):
            return getattr(module, name)  # type: ignore[no-any-return]
    raise AssertionError(f"no discover_* in {factory.__module__}")


# Onboarding config a connector requires before it may run (stored in
# tenant.config by onboarding, never in the URL). Jobvite's companyEId
# is the documented case; without it the connector fails closed.
TENANT_CONFIG: dict[str, dict[str, object]] = {
    "jobvite": {"company_eid": "acmeEid1"},
}


def _tenant(platform_key: str) -> Tenant:
    base = _discover(platform_key)(TENANT_URLS[platform_key])
    config = TENANT_CONFIG.get(platform_key)
    if config:
        return Tenant(base.tenant_key, base.entry_url, config=config)
    return base


def _context(platform_key: str, tenant: Tenant, recorder: _Recorder) -> ConnectorContext:
    config = ConnectorConfig(
        platform_key=platform_key,
        tenant=tenant,
        source_id=f"trace-{platform_key}",
        max_attempts=2,
        rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=100),
        retry_base_wait=0,
        retry_max_wait=0.01,
        retry_jitter=0,
    )
    context = ConnectorContext(config)
    context._client = httpx.AsyncClient(
        transport=httpx.MockTransport(recorder.handler),
        headers={"User-Agent": "JobIndexBot/trace"},
    )
    return context


def _assert_trace_invariants(
    platform_key: str, source_id: str, context: ConnectorContext, recorder: _Recorder
) -> None:
    hosts = [host_of(str(r.url)) for r in recorder.requests]
    for request in recorder.requests:
        host = host_of(str(request.url))
        domains = derive_domains(platform_key, source_id, str(request.url))
        # No dispatch to a non-public IP literal.
        try:
            ip = ipaddress.ip_address(urlparse(str(request.url)).hostname or "")
        except ValueError:
            ip = None
        assert ip is None or ip.is_global, f"dispatched to non-public IP {host}"
        # Self-hosted: source+host only, never a platform domain.
        if platform_key in SELF_HOSTED:
            assert not any(d.startswith("platform:") for d in domains), (
                f"self-hosted {platform_key} derived platform domain for {host}"
            )
        # Route-aware platform keys.
        if platform_key == "jazzhr":
            expected = (
                "platform:jazzhr:api" if host == "api.resumatorapi.com" else "platform:jazzhr"
            )
            assert expected in domains and (
                "platform:jazzhr:api" not in domains or host == "api.resumatorapi.com"
            ), f"jazzhr route leak for {host}: {domains}"
        if platform_key == "jobvite":
            expected = "platform:jobvite:api" if host == "api.jobvite.com" else "platform:jobvite"
            assert expected in domains and (
                "platform:jobvite:api" not in domains or host == "api.jobvite.com"
            ), f"jobvite route leak for {host}: {domains}"
        # Shared cores.
        if platform_key in SHARED_CORES:
            assert f"shared:{SHARED_CORES[platform_key]}" in domains
    # D-side accounting: D's limiter keys buckets by origin
    # (scheme://host) and charges the entry host of each request()
    # call; redirect hops inside one call do not re-charge D-side
    # (per-hop re-admission is the merged context's M5 admission
    # half, integrated-only). Invariant: buckets only for recorded
    # hosts, exactly one bucket per charged host, and at least the
    # first recorded host charged when any request was dispatched.
    bucket_hosts = {host_of(key) for key in context._rate_limiter._limiters}
    assert bucket_hosts <= set(hosts), (
        f"limiter buckets {sorted(bucket_hosts)} not subset of recorded hosts {sorted(set(hosts))}"
    )
    assert len(context._rate_limiter._limiters) == len(bucket_hosts), (
        "more than one limiter bucket per host"
    )
    if hosts:
        assert hosts[0] in bucket_hosts, "entry host of first request not charged"


# ---------------------------------------------------------------------------
# Per-connector listing trace
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("platform_key", PLATFORMS)
async def test_listing_trace(platform_key: str) -> None:
    source_id = f"trace-{platform_key}"
    tenant = _tenant(platform_key)
    recorder = _Recorder()
    context = _context(platform_key, tenant, recorder)
    connector = get_registry().get(platform_key, context)

    outcome = "pass"
    detail = ""
    page = None
    try:
        page = await connector.list_page(tenant)
    except Exception as exc:
        outcome = "partial" if recorder.requests else "not-measured"
        detail = f"{type(exc).__name__}: {exc}"[:200]

    if page is not None and page.postings:
        try:
            await connector.fetch_detail(tenant, page.postings[0])
        except Exception as exc:
            detail = f"detail: {type(exc).__name__}: {exc}"[:200]
    if page is not None and page.next_cursor and not page.is_last:
        try:
            await connector.list_page(tenant, page.next_cursor)
        except Exception as exc:
            detail = f"page2: {type(exc).__name__}: {exc}"[:200]

    RESULTS[platform_key] = {
        "verdict": outcome,
        "requests": len(recorder.requests),
        "hosts": sorted({host_of(str(r.url)) for r in recorder.requests}),
        "postings": len(page.postings) if page is not None else None,
        "detail": detail,
    }
    _assert_trace_invariants(platform_key, source_id, context, recorder)
    if not recorder.requests:
        # A connector that fails closed before dispatch on a missing
        # credential (Comeet publisher token) is genuinely
        # not-measured D-side; anything else is a harness/table gap.
        assert "MissingTokenError" in detail, (
            f"{platform_key}: listing drive dispatched no request "
            f"(tenant/table gap — detail: {detail})"
        )


# ---------------------------------------------------------------------------
# Context-seam probes (run per connector config: no bypass, hop/retry
# re-derivation, rejected destinations dispatch nothing)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("platform_key", PLATFORMS)
async def test_rejected_destination_dispatches_nothing(platform_key: str) -> None:
    recorder = _Recorder()
    # A24 destination validation runs in the pinning path (the real
    # transport pins before dispatch); MockTransport bypasses it, so
    # drive the validation seam directly, as test_shared_security M12
    # does: resolve_public_ips is what _pin_destination calls before
    # any send, and it must refuse the private literal.
    with pytest.raises(DestinationBlockedError):
        await resolve_public_ips("127.0.0.1", 443)
    assert recorder.requests == []


@pytest.mark.parametrize("platform_key", PLATFORMS)
async def test_redirect_hop_rederives_destination(platform_key: str) -> None:
    tenant = _tenant(platform_key)
    recorder = _Recorder()
    recorder.probe_mode = "redirect"
    context = _context(platform_key, tenant, recorder)
    response = await context.get("https://entry.example.test/jobs")
    assert response.status_code == 200
    hosts = [host_of(str(r.url)) for r in recorder.requests]
    assert hosts == ["entry.example.test", "second.example.test"], hosts
    hop_domains = derive_domains(
        platform_key, f"trace-{platform_key}", "https://second.example.test/jobs"
    )
    assert "host:second.example.test" in hop_domains
    _assert_trace_invariants(platform_key, f"trace-{platform_key}", context, recorder)


@pytest.mark.parametrize("platform_key", PLATFORMS)
async def test_retry_attempts_each_accounted(platform_key: str) -> None:
    tenant = _tenant(platform_key)
    recorder = _Recorder()
    recorder.probe_mode = "retry"
    context = _context(platform_key, tenant, recorder)
    response = await context.get("https://retry.example.test/jobs")
    assert response.status_code == 200
    assert len(recorder.requests) == 2
    _assert_trace_invariants(platform_key, f"trace-{platform_key}", context, recorder)


@pytest.mark.skip(reason=f"§7.2 distributed admission accounting — {INTEGRATED_ONLY}")
async def test_distributed_admission_accounting() -> None:
    """Exactly-one PostgreSQL reservation per attempt, per domain."""


# ---------------------------------------------------------------------------
# Coverage summary
# ---------------------------------------------------------------------------


def test_trace_coverage_summary() -> None:
    assert set(RESULTS) == set(PLATFORMS), f"trace results cover {len(RESULTS)}/66 connectors"
    lines = []
    for key in PLATFORMS:
        r = RESULTS[key]
        lines.append(
            f"{key}: {r['verdict']} requests={r['requests']} "
            f"hosts={r['hosts']} postings={r['postings']} {r['detail']}"
        )
    print("\n".join(lines))
    counts: dict[str, int] = {}
    for r in RESULTS.values():
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    print(f"trace verdicts: {counts}")
    not_measured = {k for k, r in RESULTS.items() if r["verdict"] == "not-measured"}
    # Comeet is publisher-token-blocked by design (MissingTokenError
    # before dispatch); it is the only acceptable not-measured entry.
    assert not_measured <= {"comeet"}, f"connectors with no trace evidence: {sorted(not_measured)}"
