"""D-O4/D-O5 overnight audit regressions (JI-PROMPT-2026-12-10-01).

Covers: Taleo description-stability canonicalization, bounded
embedded-JSON parsing (A22), tenant-validation gaps (GoHire,
JobMount, JBoard), Eightfold vanity fail-closed at the URL-policy
layer, Dover subset-stability never closing, A21 stacked-encoding
bombs, A23 redirect credential controls, A24 IP matrix additions,
and secret-redaction canaries through error/log paths.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import logging
import zlib
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest

from jobindex.connectors.base import Tenant
from jobindex.connectors.context import (
    MAX_RESPONSE_BYTES,
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    DestinationBlockedError,
    RateLimitConfig,
    RedactingFilter,
    ResponseTooLargeError,
    _ip_is_public,
    redact_text,
    setup_connector_logging,
)
from jobindex.connectors.dover import DoverConnector
from jobindex.connectors.gohire import GoHireConnector, GoHirePosting
from jobindex.connectors.gohire import discover_board as gohire_discover
from jobindex.connectors.jboard import JBoardConnector
from jobindex.connectors.jboard import discover_board as jboard_discover
from jobindex.connectors.jobmount import JobMountConnector, JobMountPosting
from jobindex.connectors.jobmount import discover_board as jobmount_discover
from jobindex.connectors.parsing import parse_json_value_bounded
from jobindex.connectors.taleo import _canonicalize_description, _decode_initial_history
from jobindex.db.url_policies import platform_url_policy
from jobindex.db.url_security import validate_source_url
from jobindex.normalize import html_to_text

FIX = Path(__file__).parents[1] / "fixtures"


def _context(handler, platform="test", tenant=None, **overrides) -> ConnectorContext:
    tenant = tenant or Tenant(tenant_key="test", entry_url="https://example.com/careers")
    config = ConnectorConfig(
        platform_key=platform,
        tenant=tenant,
        source_id=f"src-{platform}",
        rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
        retry_base_wait=0,
        retry_max_wait=0.01,
        retry_jitter=0,
        **overrides,
    )
    context = ConnectorContext(config)
    context._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        headers={"Authorization": "Bearer <redacted>", "User-Agent": "JobIndexBot/test"},
        cookies={"session": "canary-cookie"},
    )
    return context


# -- Taleo description stability -------------------------------------------


def _taleo_page(description_html: str, *, plus: bool = False) -> str:
    encoded = quote(description_html, safe="")
    if plus:
        encoded = encoded.replace("%20", "+")
    return f'<input type="hidden" name="initialHistory" value="state!*!{encoded}" />'


def test_taleo_jsessionid_churn_canonicalized() -> None:
    # Live-measured (Wave 1b slice 3): same posting, equal decoded
    # length, different sha256 across sessions. Session ids in
    # description links must not churn the stored description.
    a = '<p>Apply <a href="/careersection/apply.ftl;jsessionid=AAAA1111">here</a></p>'
    b = '<p>Apply <a href="/careersection/apply.ftl;jsessionid=BBBB2222">here</a></p>'
    da, db = _decode_initial_history(_taleo_page(a)), _decode_initial_history(_taleo_page(b))
    assert da == db
    assert "jsessionid" not in da
    assert (
        hashlib.sha256(html_to_text(da).encode()).digest()
        == hashlib.sha256(html_to_text(db).encode()).digest()
    )


def test_taleo_session_query_param_canonicalized() -> None:
    a = '<a href="https://x.example/apply?jsessionid=AAA&lang=en">x</a>'
    b = '<a href="https://x.example/apply?lang=en&sessionid=BBB">x</a>'
    assert _canonicalize_description(a) == '<a href="https://x.example/apply?lang=en">x</a>'
    assert _canonicalize_description(b) == '<a href="https://x.example/apply?lang=en">x</a>'


def test_taleo_plus_form_encoding_decodes_spaces() -> None:
    page = _taleo_page("<p>Plan laboratories.</p>", plus=True)
    assert _decode_initial_history(page) == "<p>Plan laboratories.</p>"


def test_taleo_encoded_plus_stays_plus() -> None:
    page = _taleo_page("<p>C++ role</p>")
    assert _decode_initial_history(page) == "<p>C++ role</p>"


def test_taleo_text_hash_stable_under_markup_variants() -> None:
    base = _decode_initial_history((FIX / "taleo" / "detail_101.html").read_text())
    variants = [
        base.replace("><", ">\r\n<"),
        base.replace("<p>", '<p class="x">'),
        base.replace("<p>", "<P>").replace("</p>", "</P>"),
        base.replace("Plan laboratories", "Plan&nbsp;laboratories"),
    ]
    base_hash = hashlib.sha256(html_to_text(base).encode()).hexdigest()
    for variant in variants:
        assert hashlib.sha256(html_to_text(variant).encode()).hexdigest() == base_hash


# -- A22: bounded embedded JSON --------------------------------------------


def test_embedded_json_value_parses_and_reports_end() -> None:
    text = 'prefix {"a": [1, 2, {"b": "x"}]} trailing'
    value, end = parse_json_value_bounded(text, len("prefix "))
    assert value == {"a": [1, 2, {"b": "x"}]}
    assert text[end:] == " trailing"


def test_embedded_json_node_flood_rejected_before_materialization() -> None:
    flood = "[" + ",".join(["1"] * 600_001) + "]"
    with pytest.raises(ConnectorParseError, match="node count"):
        parse_json_value_bounded(flood)


def test_embedded_json_depth_bomb_rejected() -> None:
    bomb = "[" * 150 + "]" * 150
    with pytest.raises(ConnectorParseError, match="depth"):
        parse_json_value_bounded(bomb)


def test_embedded_json_brackets_in_strings_do_not_count() -> None:
    value, _ = parse_json_value_bounded('{"a": "[[[[{{{{", "b": 1} rest')
    assert value == {"a": "[[[[{{{{", "b": 1}


def test_embedded_json_incomplete_value_rejected() -> None:
    with pytest.raises(ConnectorParseError):
        parse_json_value_bounded('{"a": [1, 2')


def test_embedded_json_scalar_roots() -> None:
    assert parse_json_value_bounded('"hi" rest')[0] == "hi"
    assert parse_json_value_bounded("42 rest")[0] == 42
    assert parse_json_value_bounded("true,")[0] is True


# -- Tenant validation: GoHire / JobMount / JBoard --------------------------


def _board_context(connector_cls, platform, tenant, handler, monkeypatch):
    context = ConnectorContext(
        ConnectorConfig(
            platform,
            tenant,
            f"source-{platform}",
            max_attempts=1,
            rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
            retry_base_wait=0,
            retry_max_wait=0.01,
            retry_jitter=0,
        )
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(context, "_client", client)
    return connector_cls(context), client


async def test_gohire_wrong_tenant_fails_closed_before_requests(monkeypatch) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, content=b"", request=request)

    tenant = gohire_discover("https://careers.gohire.io/")
    connector, client = _board_context(GoHireConnector, "gohire", tenant, handler, monkeypatch)
    foreign = gohire_discover("https://other.gohire.io/")
    async with client:
        with pytest.raises(ValueError, match="do not match"):
            await connector.list_page(foreign)
    assert calls == []


async def test_gohire_foreign_detail_posting_rejected(monkeypatch) -> None:
    tenant = gohire_discover("https://careers.gohire.io/")
    connector, client = _board_context(
        GoHireConnector, "gohire", tenant, lambda r: httpx.Response(200, request=r), monkeypatch
    )
    foreign = GoHirePosting(
        external_id="1001",
        title="X",
        source_url="https://careers.gohire.io/x-1001/",
        apply_urls=(),
        description_html="",
        raw={},
        tenant_key="other.gohire.io",
        source_id="source-gohire",
    )
    async with client:
        with pytest.raises(ValueError, match="belonging to this source"):
            await connector.fetch_detail(tenant, foreign)


async def test_jobmount_wrong_tenant_fails_closed_before_requests(monkeypatch) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, content=b"", request=request)

    tenant = jobmount_discover("https://minnesotajobs.com/")
    connector, client = _board_context(JobMountConnector, "jobmount", tenant, handler, monkeypatch)
    foreign = jobmount_discover("https://otherjobs.example.com/")
    async with client:
        with pytest.raises(ValueError, match="do not match"):
            await connector.list_page(foreign)
    assert calls == []


async def test_jobmount_foreign_detail_posting_rejected(monkeypatch) -> None:
    tenant = jobmount_discover("https://minnesotajobs.com/")
    connector, client = _board_context(
        JobMountConnector,
        "jobmount",
        tenant,
        lambda r: httpx.Response(200, request=r),
        monkeypatch,
    )
    foreign = JobMountPosting(
        external_id="11460804",
        title="X",
        source_url="https://minnesotajobs.com/career/11460804/X",
        apply_urls=(),
        description_html="",
        raw={},
        tenant_key="minnesotajobs.com",
        source_id="other-source",
    )
    async with client:
        with pytest.raises(ValueError, match="posting of this source"):
            await connector.fetch_detail(tenant, foreign)


async def test_jboard_wrong_tenant_fails_closed_before_requests(monkeypatch) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, content=b"", request=request)

    tenant = jboard_discover("https://www.employny.com/")
    connector, client = _board_context(JBoardConnector, "jboardio", tenant, handler, monkeypatch)
    foreign = jboard_discover("https://board.example.com/")
    async with client:
        with pytest.raises(ValueError, match="do not match"):
            await connector.list_page(foreign)
    assert calls == []


# -- Eightfold vanity fail-closed at the URL-policy layer --------------------


def test_eightfold_vanity_host_rejected_by_url_policy() -> None:
    policy = platform_url_policy("eightfoldai")
    assert policy is not None
    # Unverified vanity hosts stay fail-closed (DEP-D-01 carry-over):
    # only the .eightfold.ai suffix is admitted for persistence.
    assert validate_source_url("https://careers.acme.example/careers/job/1", policy=policy) is None
    assert validate_source_url("https://acme.eightfold.ai/careers/job/1", policy=policy) is not None
    assert (
        validate_source_url("https://acme.eightfold.ai.evil.example/careers/job/1", policy=policy)
        is None
    )


# -- Dover subset stability never upgrades to closure ------------------------


async def test_dover_subset_stable_across_runs_never_closes(monkeypatch) -> None:
    import json as _json

    from jobindex.connectors.dover import discover_board as dover_discover

    feed = _json.loads((FIX / "dover" / "feed.json").read_text())
    ids = [job["id"] for job in feed["jobs"]]
    urls = "".join(
        f"<url><loc>https://jobs.dover.com/dover/{job_id}</loc><lastmod>2026-12-08</lastmod></url>"
        for job_id in ids[:-1]
    )
    jobs_map = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    ).encode()
    careers = (FIX / "dover" / "careers_sitemap.xml").read_bytes()
    robots = (FIX / "dover" / "robots.txt").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://jobs.dover.com/robots.txt":
            return httpx.Response(200, content=robots, request=request)
        if url == "https://jobs.dover.com/feed/careers_sitemap":
            return httpx.Response(200, content=careers, request=request)
        if url == "https://jobs.dover.com/feed/jobs_sitemap":
            return httpx.Response(200, content=jobs_map, request=request)
        if url == "https://jobs.dover.com/feed/v1/boards/dover/jobs":
            return httpx.Response(200, json=feed, request=request)
        raise AssertionError(f"unexpected request {url}")

    tenant = dover_discover("https://jobs.dover.com/dover")
    context = ConnectorContext(
        ConnectorConfig(
            "dover",
            tenant,
            "source-dover",
            max_attempts=1,
            rate_limit_config=RateLimitConfig(requests_per_second=1000, burst_allowance=50),
            retry_base_wait=0,
            retry_max_wait=0.01,
            retry_jitter=0,
        )
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(context, "_client", client)
    connector = DoverConnector(context)
    async with client:
        for _ in range(2):  # identical subset twice: stability must not upgrade
            page = await connector.list_page(tenant)
            assert len(page.postings) == len(ids)
            # Ingestion closes only when discovered == total_expected;
            # the subset keeps total_expected above the discovered count.
            assert page.total_expected is not None and page.total_expected > len(ids)


# -- A21: stacked / alternate encoding bombs ---------------------------------


async def test_deflate_bomb_rejected() -> None:
    payload = zlib.compress(b"0" * (MAX_RESPONSE_BYTES + 1024))
    ctx = _context(
        lambda r: httpx.Response(
            200, content=payload, headers={"Content-Encoding": "deflate"}, request=r
        )
    )
    with pytest.raises(ResponseTooLargeError):
        await ctx.get("https://example.com/jobs", operation="test.list")


async def test_stacked_gzip_encoding_bounded() -> None:
    inner = gzip.compress(b"0" * (MAX_RESPONSE_BYTES + 1024))
    outer = gzip.compress(inner)
    ctx = _context(
        lambda r: httpx.Response(
            200, content=outer, headers={"Content-Encoding": "gzip, gzip"}, request=r
        )
    )
    with pytest.raises((ResponseTooLargeError, httpx.DecodingError)):
        await ctx.get("https://example.com/jobs", operation="test.list")


# -- A23: redirect credential controls ---------------------------------------


async def test_same_origin_redirect_keeps_credentials() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/jobs":
            return httpx.Response(302, headers={"Location": "/jobs2"}, request=request)
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(handler)
    response = await ctx.get("https://example.com/jobs", operation="test.list")
    assert response.status_code == 200
    assert "authorization" in seen[1].headers


async def test_scheme_downgrade_redirect_strips_credentials() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.scheme == "https":
            return httpx.Response(
                302, headers={"Location": "http://example.com/jobs"}, request=request
            )
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(handler)
    response = await ctx.get("https://example.com/jobs", operation="test.list")
    assert response.status_code == 200
    assert "authorization" not in seen[1].headers
    assert "cookie" not in seen[1].headers


async def test_private_destination_blocked_at_pinning(monkeypatch) -> None:
    # MockTransport skips resolution by design (_is_real_transport), so
    # the A24 seam is exercised at _pin_destination — the same call the
    # redirect policy makes for every hop under a real transport.
    async def fake_getaddrinfo(host, port, proto=0):
        return [(2, 1, 6, "", ("10.0.0.9", port))]

    monkeypatch.setattr(
        "asyncio.get_running_loop",
        lambda: type("L", (), {"getaddrinfo": staticmethod(fake_getaddrinfo)})(),
    )
    ctx = _context(lambda r: httpx.Response(200, request=r))
    with pytest.raises(DestinationBlockedError):
        await ctx._pin_destination(httpx.Request("GET", "https://private.example/jobs"))


# -- A24: IP matrix additions -------------------------------------------------


@pytest.mark.parametrize(
    "ip",
    [
        "::ffff:10.0.0.1",  # IPv4-mapped private
        "::ffff:8.8.8.8",  # IPv4-mapped public: reserved class, fail-closed
        "64:ff9b::a00:1",  # NAT64 embedding 10.0.0.1
        "64:ff9b::808:808",  # NAT64 embedding 8.8.8.8: reserved class
        "64:ff9b:1::a00:1",  # local-use NAT64
        "2001:db8::1",  # documentation
        "192.0.2.1",  # TEST-NET-1
        "198.18.0.1",  # benchmarking
        "240.0.0.1",  # reserved
        "255.255.255.255",  # broadcast
        "2002:0a00:1::",  # 6to4 embedding 10.0.0.1
        "::ffff:0:10.0.0.1",  # SIIT translation form
    ],
)
def test_embedded_and_special_ips_rejected(ip: str) -> None:
    assert _ip_is_public(ip) is False


@pytest.mark.parametrize(
    "ip",
    [
        "::ffff:192.168.1.1",  # IPv4-mapped private
        "::ffff:127.0.0.1",  # IPv4-mapped loopback
        "::ffff:169.254.1.1",  # IPv4-mapped link-local
        "::ffff:240.0.0.1",  # IPv4-mapped reserved
        "::ffff:0:8.8.8.8",  # SIIT translation of a public address
        "::8.8.8.8",  # deprecated IPv4-compatible, public embedded
        "::10.0.0.1",  # deprecated IPv4-compatible, private embedded
        "2002:0808:0808::",  # 6to4 embedding public 8.8.8.8
        "2002:c0a8:0101::",  # 6to4 embedding private 192.168.1.1
        # Teredo (2001::/32): server IPv4 in bits 32-63, client IPv4
        # XOR-obfuscated in the last 32 bits.
        "2001:0:808:808:0:8000:f5ff:fffe",  # server 8.8.8.8, client 10.0.0.1
        "2001:0:808:808:0:8000:f7f7:fbfb",  # server 8.8.8.8, client 8.8.4.4
        "2001:0:a00:1:0:8000:f7f7:f7f7",  # server 10.0.0.1, client 8.8.8.8
        "2606:4700:4700::1111%eth0",  # scoped form of a public address
    ],
)
def test_embedded_ipv4_forms_rejected_outright(ip: str) -> None:
    # Regression (S1 CI, Python 3.12.16): ::ffff:8.8.8.8 was admitted
    # because mapped addresses inherit is_global from the embedded IPv4
    # address and the reserved-range table no longer covered ::ffff:0:0/96.
    # Embedded forms are rejected regardless of the embedded address.
    assert _ip_is_public(ip) is False


@pytest.mark.parametrize("ip", ["1.1.1.1", "2606:4700:4700::1111"])
def test_public_ips_still_accepted(ip: str) -> None:
    assert _ip_is_public(ip) is True


# -- A24: secret redaction canaries -------------------------------------------

CANARY = "CANARY-SECRET-7f3a9"


def _formatted_log_output(emit) -> str:
    logger = logging.getLogger("jobindex.connectors.audit-test")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    handler.addFilter(RedactingFilter())
    logger.handlers = [handler]
    try:
        emit(logger)
        handler.flush()
        return stream.getvalue()
    finally:
        logger.handlers = []


def test_redaction_canary_in_exception_traceback() -> None:
    def emit(logger: logging.Logger) -> None:
        try:
            raise RuntimeError(f"upstream failed token={CANARY}")
        except RuntimeError:
            logger.exception("fetch failed")

    output = _formatted_log_output(emit)
    assert CANARY not in output
    assert "***REDACTED***" in output


def test_redaction_canary_session_and_signature_params() -> None:
    text = (
        f"GET https://h.example/x?session={CANARY}&sig={CANARY} "
        f"jsessionid={CANARY} sid={CANARY} signature={CANARY}"
    )
    assert CANARY not in redact_text(text)


def test_redaction_canary_in_log_args_and_url() -> None:
    def emit(logger: logging.Logger) -> None:
        logger.warning("HTTP error: GET %s -> %s", f"https://h.example/x?token={CANARY}", "boom")

    assert CANARY not in _formatted_log_output(emit)


def test_retry_logger_carries_redacting_filter() -> None:
    setup_connector_logging()
    retry_logger = logging.getLogger("jobindex.connectors.retry")
    assert any(isinstance(f, RedactingFilter) for f in retry_logger.filters)


def test_redact_text_still_covers_original_shapes() -> None:
    text = (
        "GET https://u:p@host.example/x?token=abc123 Authorization: Bearer sekret "
        '{"api_key": "zzz"} Cookie: session=deadbeef'
    )
    redacted = redact_text(text)
    for secret in ("abc123", "sekret", "zzz", "deadbeef", "u:p@"):
        assert secret not in redacted
