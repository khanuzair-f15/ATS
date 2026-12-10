"""Shared connector security bounds (A21-A24, JI-PROMPT-2026-12-08-03 Step 1).

Covers: response byte + decompression caps, parser depth/node bounds,
redirect policy (bounded, no credential forwarding across origins, no
cross-origin POST body), DNS-rebinding destination validation + IP
pinning, POST retry rule, and logging/evidence redaction.
"""

from __future__ import annotations

import gzip
import ipaddress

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
    ResponseTooLargeError,
    _ip_is_public,
    classify_error,
    redact_text,
    resolve_public_ips,
)
from jobindex.connectors.parsing import (
    parse_html_bounded,
    parse_html_fragment_bounded,
    parse_json_bounded,
    parse_xml_bounded,
)
from jobindex.db.enums import ErrorClass


def _context(handler, **overrides) -> ConnectorContext:
    tenant = Tenant(tenant_key="test", entry_url="https://example.com/careers")
    config = ConnectorConfig(
        platform_key="test",
        tenant=tenant,
        source_id="src-test",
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
    )
    return context


# -- A21: byte + decompression bounds -------------------------------------


async def test_oversized_body_rejected():
    big = b"x" * (MAX_RESPONSE_BYTES + 1)
    ctx = _context(lambda request: httpx.Response(200, content=big, request=request))
    with pytest.raises(ResponseTooLargeError):
        await ctx.get("https://example.com/jobs", operation="test.list")
    assert classify_error(ResponseTooLargeError("x")) is ErrorClass.PERMANENT


async def test_decompression_bomb_rejected():
    payload = gzip.compress(b"0" * (MAX_RESPONSE_BYTES + 1024))
    assert len(payload) < MAX_RESPONSE_BYTES  # small on the wire, huge decoded
    ctx = _context(
        lambda request: httpx.Response(
            200, content=payload, headers={"Content-Encoding": "gzip"}, request=request
        )
    )
    with pytest.raises(ResponseTooLargeError):
        await ctx.get("https://example.com/jobs", operation="test.list")


async def test_gzip_response_round_trips_without_double_decode():
    # Regression (D8 probes, measured live): _send_bounded rebuilds the
    # response from aiter_bytes() output, which is already decompressed;
    # retaining Content-Encoding made httpx decode again and raise
    # DecodingError on every gzip upstream.
    body = b'{"jobs": []}'
    payload = gzip.compress(body)
    ctx = _context(
        lambda request: httpx.Response(
            200,
            content=payload,
            headers={
                "Content-Encoding": "gzip",
                "Content-Length": str(len(payload)),
            },
            request=request,
        )
    )
    response = await ctx.get("https://example.com/jobs", operation="test.list")
    assert response.content == body
    assert "content-encoding" not in response.headers
    assert response.headers["content-length"] == str(len(body))


async def test_declared_content_length_over_wire_cap_rejected():
    ctx = _context(
        lambda request: httpx.Response(
            200, content=b"ok", headers={"Content-Length": str(50 * 1024 * 1024)},
            request=request,
        )
    )
    with pytest.raises(ResponseTooLargeError):
        await ctx.get("https://example.com/jobs", operation="test.list")


# -- A23: redirect policy ---------------------------------------------------


async def test_redirect_chain_bounded():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "/loop"}, request=request)

    ctx = _context(handler)
    with pytest.raises(DestinationBlockedError):
        await ctx.get("https://example.com/loop", operation="test.list")


async def test_cross_origin_redirect_strips_credentials():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "example.com":
            return httpx.Response(
                302, headers={"Location": "https://other.example.net/jobs"}, request=request
            )
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(handler)
    response = await ctx.get("https://example.com/jobs", operation="test.list")
    assert response.status_code == 200
    assert "authorization" in seen[0].headers
    assert "authorization" not in seen[1].headers


async def test_cross_origin_307_post_body_refused():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            307, headers={"Location": "https://other.example.net/jobs"}, request=request
        )

    ctx = _context(handler)
    with pytest.raises(DestinationBlockedError):
        await ctx.post(
            "https://example.com/search", json={"q": "x"}, operation="test.search",
            post_read_only=True,
        )


async def test_public_read_does_not_follow_redirect():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "/marketing"}, request=request)

    ctx = _context(handler)
    response = await ctx.get("https://example.com/jobs", operation="test.list", public_read=True)
    assert response.status_code == 302  # connector decides what the 3xx means


# -- A24: destination validation + pinning ----------------------------------


@pytest.mark.parametrize(
    "ip", ["10.0.0.1", "172.16.0.1", "192.168.1.1", "127.0.0.1", "169.254.1.1",
           "100.64.0.1", "0.0.0.0", "::1", "fe80::1", "fd00::1", "::", "224.0.0.1"]  # noqa: S104 - test data, not a bind
)
def test_non_public_ips_rejected(ip: str):
    assert _ip_is_public(ip) is False
    assert ipaddress.ip_address(ip)  # parses; rejection is policy, not syntax


@pytest.mark.parametrize("ip", ["93.184.216.34", "8.8.8.8", "2606:2800:220:1:248:1893:25c8:1946"])
def test_public_ips_accepted(ip: str):
    assert _ip_is_public(ip) is True


async def test_ip_literal_private_destination_blocked():
    with pytest.raises(DestinationBlockedError):
        await resolve_public_ips("10.0.0.5", 443)


async def test_dns_rebinding_answer_blocked(monkeypatch):
    async def fake_getaddrinfo(host, port, proto=0):
        return [(2, 1, 6, "", ("93.184.216.34", port)), (2, 1, 6, "", ("10.0.0.9", port))]

    monkeypatch.setattr("asyncio.get_running_loop", lambda: type(
        "L", (), {"getaddrinfo": staticmethod(fake_getaddrinfo)})())
    with pytest.raises(DestinationBlockedError):
        await resolve_public_ips("rebind.example.com", 443)


async def test_destination_pinned_to_validated_ip(monkeypatch):
    async def fake_getaddrinfo(host, port, proto=0):
        return [(2, 1, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr("asyncio.get_running_loop", lambda: type(
        "L", (), {"getaddrinfo": staticmethod(fake_getaddrinfo)})())
    ctx = _context(lambda request: httpx.Response(200, request=request))
    request = httpx.Request("GET", "https://example.com/jobs")
    pinned = await ctx._pin_destination(request)
    assert pinned.url.host == "93.184.216.34"
    assert pinned.headers["Host"] == "example.com"
    assert pinned.extensions["sni_hostname"] == "example.com"


# -- POST retry rule --------------------------------------------------------


async def test_post_not_retried_without_read_only_verification():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("boom", request=request)

    ctx = _context(handler, max_attempts=3)
    with pytest.raises(httpx.ConnectError):
        await ctx.post("https://example.com/search", json={}, operation="test.search")
    assert calls == 1


async def test_post_retried_when_read_only_verified():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("boom", request=request)
        return httpx.Response(200, content=b"ok", request=request)

    ctx = _context(handler, max_attempts=3)
    response = await ctx.post(
        "https://example.com/search", json={}, operation="test.search", post_read_only=True
    )
    assert response.status_code == 200
    assert calls == 2


# -- A22: parser bounds -----------------------------------------------------


def test_json_depth_bound():
    deep = "[" * 150 + "]" * 150
    with pytest.raises(ConnectorParseError):
        parse_json_bounded(deep)


def test_json_brackets_inside_strings_do_not_count():
    assert parse_json_bounded('{"a": "[[[[[[[[[["}') == {"a": "[[[[[[[[[["}


def test_json_malformed_is_parse_error():
    with pytest.raises(ConnectorParseError):
        parse_json_bounded(b"{not json")


def test_xml_dtd_rejected():
    payload = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x "y">]><r>&x;</r>'
    with pytest.raises(ConnectorParseError):
        parse_xml_bounded(payload)


def test_xml_wellformed_parses():
    root = parse_xml_bounded(b"<jobs><job id='1'/></jobs>")
    assert root.tag == "jobs"


def test_json_node_bomb_aborts_in_prescan():
    # 600k scalar values: the tokenizer pre-scan must reject before
    # json.loads materializes the list.
    payload = "[" + ",".join(["0"] * 600_000) + "]"
    with pytest.raises(ConnectorParseError):
        parse_json_bounded(payload)


def test_json_node_prescan_counts_values_not_keys():
    # Keys are not nodes: an object with many keys but few values
    # stays under the node cap and parses.
    payload = "{" + ",".join(f'"k{i}":0' for i in range(1000)) + "}"
    assert len(parse_json_bounded(payload)) == 1000


def test_json_prescan_tokenizer_equivalence_cases():
    # Tokenizer pre-scan must keep the per-character counting semantics:
    # escapes (incl. escaped newline, invalid JSON rejected downstream),
    # structural chars inside strings, literals, cap boundary exactness.
    assert parse_json_bounded('{"a":"x\\"y\\\\z"}') == {"a": 'x"y\\z'}
    assert parse_json_bounded('{"a":"[[[{{{,,,:::]]]"}') == {"a": "[[[{{{,,,:::]]]"}
    assert parse_json_bounded("[true,false,null,-1.5e10]") == [True, False, None, -1.5e10]
    with pytest.raises(ConnectorParseError):
        parse_json_bounded('{"a":"esc\\\n"}')
    with pytest.raises(ConnectorParseError):
        parse_json_bounded('{"a":"unterminated}')
    # Node cap boundary: 500k values + 1 container passes at exactly
    # the cap only when total nodes <= MAX_JSON_NODES.
    at_cap = "[" + ",".join(["0"] * 499_999) + "]"
    assert len(parse_json_bounded(at_cap)) == 499_999
    over_cap = "[" + ",".join(["0"] * 500_000) + "]"
    with pytest.raises(ConnectorParseError):
        parse_json_bounded(over_cap)


def test_json_prescan_adversarial_strings_stay_linear():
    # Unterminated strings and backslash runs must not trigger
    # tokenizer backtracking blowup (possessive string runs).
    import time

    for payload in (
        '"' + "a" * 1_000_000 + "\\" * 999,
        '"' + "\\" * 500_000,
        '{"a":"' + "x" * 300_000 + "\\",
    ):
        start = time.process_time()
        with pytest.raises(ConnectorParseError):
            parse_json_bounded(payload)
        assert time.process_time() - start < 2.0


def test_xml_deep_nesting_aborts_during_parse():
    payload = b"<a>" * 500 + b"</a>" * 500
    with pytest.raises(ConnectorParseError):
        parse_xml_bounded(payload)


def test_xml_element_flood_aborts_during_parse():
    payload = b"<r>" + b"<j/>" * 600_000 + b"</r>"
    with pytest.raises(ConnectorParseError):
        parse_xml_bounded(payload)


def test_xml_billion_laughs_rejected():
    payload = (
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "xxxxxxxxxx">'
        b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
        b'<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]><r>&c;</r>'
    )
    with pytest.raises(ConnectorParseError):
        parse_xml_bounded(payload)


def test_xml_huge_text_node_bounded():
    payload = b"<r>" + b"x" * (33 * 1024 * 1024) + b"</r>"
    with pytest.raises(ConnectorParseError):
        parse_xml_bounded(payload)


def test_html_deep_nesting_aborts_in_prescan():
    payload = b"<html><body>" + b"<div>" * 500 + b"</div>" * 500 + b"</body></html>"
    with pytest.raises(ConnectorParseError):
        parse_html_bounded(payload)


def test_html_element_flood_aborts_in_prescan():
    payload = b"<html><body>" + b"<span>x</span>" * 600_000 + b"</body></html>"
    with pytest.raises(ConnectorParseError):
        parse_html_bounded(payload)


def test_html_fragment_deep_nesting_aborts_in_prescan():
    with pytest.raises(ConnectorParseError):
        parse_html_fragment_bounded("<div>" * 500 + "</div>" * 500)


def test_html_legitimate_document_parses():
    tree = parse_html_bounded(b"<html><body><p>one<p>two<ul><li>a<li>b</ul></body></html>")
    assert [el.text for el in tree.iter("li")] == ["a", "b"]


def test_html_fragment_legitimate_parses():
    tree = parse_html_fragment_bounded("<p>hello <b>world</b></p>")
    assert tree.xpath("string(.)").strip() == "hello world"


# -- A24: redaction ---------------------------------------------------------


def test_redact_text_covers_secret_shapes():
    text = (
        "GET https://u:p@host.example/x?token=abc123 Authorization: Bearer <redacted> "
        '{"api_key": "zzz"} Cookie: session=deadbeef'
    )
    redacted = redact_text(text)
    for secret in ("abc123", "sekret", "zzz", "deadbeef", "u:p@"):
        assert secret not in redacted
    assert "***REDACTED***" in redacted
