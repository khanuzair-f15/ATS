"""Shared HTML engine units: robots, proofs, walks, RSC, JSON-LD.

Fixtures are synthetic shapes pinned to the D4 design; platform
contract shapes live in the per-connector suites.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from jobindex.connectors.context import ConnectorParseError
from jobindex.connectors.html_engine import (
    LinkSetEnumerator,
    decode_rsc_flight,
    find_jobposting,
    label_value_fields,
    ld_location_parts,
    microdata_fields,
    page_walk,
    reconcile_sets,
    require_proof,
    resolve_rsc_ref,
    robots_allows,
    robots_crawl_delay,
    rsc_json_array,
)
from jobindex.connectors.parsing import parse_html_bounded

# --- robots ---------------------------------------------------------------


def test_robots_longest_match_allow_wins() -> None:
    text = "User-agent: *\nAllow: /jobs\nDisallow: /\n"
    assert robots_allows(text, "/jobs")
    assert robots_allows(text, "/jobs/abc/def")
    assert not robots_allows(text, "/admin")


def test_robots_wildcard_and_anchor() -> None:
    text = "User-agent: *\nDisallow: /*/job-details/*/application\nDisallow: /api/\n"
    assert not robots_allows(text, "/klarna/job-details/x/application")
    assert robots_allows(text, "/klarna/job-details/x/overview")
    assert not robots_allows(text, "/api/jobs")


def test_robots_other_groups_ignored_and_crawl_delay() -> None:
    text = (
        "User-agent: Twitterbot\nDisallow: /\n\n"
        "User-agent: *\nCrawl-delay: 10\nDisallow: /private\n"
    )
    assert robots_allows(text, "/jobs")
    assert not robots_allows(text, "/private/x")
    assert robots_crawl_delay(text) == 10.0


# --- proofs ---------------------------------------------------------------


def test_reconcile_sets_identity_equality() -> None:
    proof = reconcile_sets({"a", "b"}, {"b", "a"}, label="x")
    assert proof.complete and proof.total_expected == 2
    assert require_proof(proof, platform="X") == 2
    bad = reconcile_sets({"a"}, {"a", "b"}, label="x")
    assert not bad.complete
    with pytest.raises(ConnectorParseError):
        require_proof(bad, platform="X")


# --- page walk --------------------------------------------------------------


@dataclass
class _Page:
    ids: tuple[str, ...]
    stated_total: int | None = None
    stated_pages: int | None = None


async def test_walk_stated_pages_exhaustion_is_full() -> None:
    pages = {1: _Page(("a", "b"), stated_pages=2), 2: _Page(("c",), stated_pages=2)}

    async def fetch(n: int) -> _Page:
        return pages[n]

    result = await page_walk(fetch, label="t")
    assert result.proof.complete and result.ids == ("a", "b", "c")


async def test_walk_zero_new_ids_without_oracle_is_not_full() -> None:
    pages = {1: _Page(("a",)), 2: _Page(("a",))}

    async def fetch(n: int) -> _Page:
        return pages[n]

    result = await page_walk(fetch, label="t")
    assert not result.proof.complete


async def test_walk_total_drift_fails_proof() -> None:
    pages = {1: _Page(("a",), stated_total=2), 2: _Page(("b",), stated_total=3)}

    async def fetch(n: int) -> _Page:
        return pages[n]

    result = await page_walk(fetch, label="t")
    assert not result.proof.complete


async def test_walk_mid_walk_failure_propagates() -> None:
    async def fetch(n: int) -> _Page:
        if n == 2:
            raise ConnectorParseError("boom")
        return _Page(("a",), stated_pages=3)

    with pytest.raises(ConnectorParseError):
        await page_walk(fetch, label="t")


# --- link set ---------------------------------------------------------------


def test_link_set_dedup_and_conflict() -> None:
    import re

    tree = parse_html_bounded(
        b'<html><body><a href="/jobs/abc123/x">a</a>'
        b'<a href="/jobs/abc123/x">dup</a>'
        b'<a href="/other">no</a></body></html>'
    )
    hits = LinkSetEnumerator.collect(
        tree, re.compile(r"/jobs/(?P<id>[a-z0-9]+)/[^/]+"), base_url="https://h.test/jobs"
    )
    assert [h.external_id for h in hits] == ["abc123"]
    conflict = parse_html_bounded(
        b'<html><body><a href="/jobs/abc123/x">a</a>'
        b'<a href="/jobs/abc123/y">b</a></body></html>'
    )
    with pytest.raises(ConnectorParseError):
        LinkSetEnumerator.collect(
            conflict,
            re.compile(r"/jobs/(?P<id>[a-z0-9]+)/[^/]+"),
            base_url="https://h.test/jobs",
        )


# --- RSC --------------------------------------------------------------------


def _flight_html(rows: list[tuple[str, str]]) -> bytes:
    parts = []
    for row_id, value in rows:
        if value.startswith("T:"):
            text = value[2:]
            parts.append(f"{row_id}:T{len(text.encode()):x},{text}")
        else:
            parts.append(f"{row_id}:{value}")
    flight = "\n".join(parts) + "\n"
    chunk = json.dumps(flight)
    return f"<html><body><script>self.__next_f.push([1,{chunk}])</script></body></html>".encode()


def test_rsc_decode_rows_and_refs() -> None:
    html = _flight_html(
        [
            ("1d", '{"jobPostings":[{"id":"x","richtextDescription":"$3b"}]}'),
            ("3b", "T:<p>hello</p>"),
            ("", ':HL["/x.css","style"]'),
        ]
    )
    rows = decode_rsc_flight(html)
    arr = rsc_json_array(rows, "jobPostings")
    assert arr[0]["id"] == "x"
    assert resolve_rsc_ref(rows, "$3b", platform="X") == "<p>hello</p>"
    with pytest.raises(ConnectorParseError):
        resolve_rsc_ref(rows, "$zz", platform="X")


def test_rsc_truncated_text_row_fails() -> None:
    flight = "3b:Tff,short\n"
    html = f"<script>self.__next_f.push([1,{json.dumps(flight)}])</script>".encode()
    with pytest.raises(ConnectorParseError):
        decode_rsc_flight(html)


def test_rsc_malformed_chunk_escape_keeps_error_contract() -> None:
    # Invalid escape inside the chunk literal: bounded parse must
    # surface the same ConnectorParseError contract as before (A22).
    html = b'<script>self.__next_f.push([1,"\\x"])</script>'
    with pytest.raises(ConnectorParseError, match="Malformed RSC flight chunk"):
        decode_rsc_flight(html)


def test_rsc_deep_nesting_aborts_bounded() -> None:
    # Adversarial flight data: array nested far beyond the JSON
    # depth cap must abort in the bounded parse, not recurse.
    nested = "[" * 5000 + "]" * 5000
    html = _flight_html([("1d", '{"jobPostings":' + nested + "}")])
    rows = decode_rsc_flight(html)
    with pytest.raises(ConnectorParseError):
        rsc_json_array(rows, "jobPostings")


def test_rsc_node_flood_aborts_bounded() -> None:
    # Adversarial flight data: element count beyond the JSON node
    # cap must abort in the pre-scan, before materialization.
    flood = "[" + ",".join(["1"] * 600_001) + "]"
    html = _flight_html([("1d", '{"jobPostings":' + flood + "}")])
    rows = decode_rsc_flight(html)
    with pytest.raises(ConnectorParseError):
        rsc_json_array(rows, "jobPostings")


# --- JSON-LD / microdata / label-value ---------------------------------------


def test_find_jobposting_and_location_parts() -> None:
    ld = {
        "@type": "JobPosting",
        "title": "T",
        "jobLocation": {
            "@type": "Place",
            "address": {
                "addressLocality": "Haryana",
                "addressRegion": "Gurugram",
                "addressCountry": "India",
            },
        },
    }
    html = (
        '<html><head><script type="application/ld+json">'
        + json.dumps(ld)
        + "</script></head></html>"
    ).encode()
    tree = parse_html_bounded(html)
    found = find_jobposting(tree, platform="X")
    parts = ld_location_parts(found)
    assert parts["region"] == "Gurugram" and parts["locality"] == "Haryana"


def test_microdata_and_label_value() -> None:
    html = (
        b'<html><body><div itemscope itemtype="https://schema.org/JobPosting">'
        b'<span itemprop="title">Engineer</span></div>'
        b"<dl><dt>Location:</dt><dd>Berlin</dd></dl></body></html>"
    )
    tree = parse_html_bounded(html)
    assert microdata_fields(tree)["title"] == "Engineer"
    assert label_value_fields(tree, ("Location",))["Location"] == "Berlin"


def test_robots_pre_group_rules_bind_as_star_rules() -> None:
    # ERR-D-2026-153: emotivtech-shaped robots.txt places Disallow
    # lines before the first User-agent group; they must bind, not
    # be silently dropped.
    text = "Disallow: /search?*\nDisallow: /login\n\nUser-agent: *\nAllow: /\n"
    assert not robots_allows(text, "/search?q=x")
    assert not robots_allows(text, "/login")
    assert robots_allows(text, "/job/quality/846")


def test_robots_pre_group_allow_loses_to_longer_star_disallow() -> None:
    text = "Allow: /jobs\n\nUser-agent: *\nDisallow: /jobs/private\n"
    assert robots_allows(text, "/jobs")
    assert not robots_allows(text, "/jobs/private/x")


def test_robots_first_non_star_group_rules_still_ignored() -> None:
    # The pre-group rule must not leak into the first named group:
    # rules under a non-* first group stay ignored.
    text = "User-agent: otherbot\nDisallow: /jobs\n\nUser-agent: *\nAllow: /\n"
    assert robots_allows(text, "/jobs")


def test_robots_pre_group_crawl_delay_binds() -> None:
    text = "Crawl-delay: 7\n\nUser-agent: *\nAllow: /\n"
    assert robots_crawl_delay(text) == 7.0
