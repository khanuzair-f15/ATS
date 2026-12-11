"""Niceboard sitemap enumeration + JSON-LD detail (Wave 2 Slice 3).

Protocol evidence (discovery-verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/niceboard.md``): boards
(custom domain or ``{board}.niceboard.co``) publish a sitemap
index at ``GET /sitemap.xml`` whose job sitemaps come in two
variants discovered from index locs, never hardcoded: variant A
range-style ``/sitemaps/jobs/job_sitemap_details.xml?start_id=&
finish_id=`` and variant B ``/sitemap-jobs.xml`` (+ ``-N``
siblings listed in the index). Detail pages ``/job/{id}-{slug}``
carry JobPosting JSON-LD. ``/jobs.rss`` is an optional incremental
signal (404 tolerated). ``/api/v1/*`` is board-owner-key gated and
``/api/jobs`` undocumented — never used. Robots-disallowed
``/clk/*``, ``/jobs/*/tracker``, ``/jobs/*/preview`` and
``/jobs/*/applicants`` are never fetched, and ``/clk/`` URLs are
never stored.

Completeness is FULL-conditional (W2-M3): all job sitemaps 200 +
well-formed, identity reconciliation across the walk, the
engine's stable-set proof on the terminal page, and RSS (when
present) reconciled as a subset of the sitemap ids. Range walks
terminate on an empty range page. Detail-required: listing
postings carry the slug-derived provisional title; ``fetch_detail``
installs JSON-LD fields under the shared 20/run per-fetch budget.

Tenant rule (W2-M5): board host, re-detected per host (migrated
boards exist). T1: a host whose sitemap index carries no Niceboard
marker (``.niceboard.co`` host, ``/sitemaps/...`` loc structure,
or ``sitemap-jobs`` locs) is an invalid tenant. T2: index fetched
OK with no job sitemap and RSS empty/absent is a valid empty
board (siliconflorist case). T3: both variants pinned by contract
tests; range termination on empty page; ``/clk/`` never emitted.

Apply URL: the detail page's apply CTA / ``getApplyUrl`` target
when external http(s); email-apply or board-internal flow keeps
the canonical job URL.

Rate posture (W2-M7): per-board host domain; robots crawl-delay
honoured over the 0.5 rps initial default (AvA observed 1 s —
admission-side via Track B limiter contract); GET-only (W2-M8).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
from lxml import etree

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.feeds import (
    FeedDisabledError,
    InvalidTenantError,
    fetch_feed_response,
    inert_html_text,
)
from jobindex.connectors.sitemap_engine import (
    HOST_RE,
    Enumeration,
    EnumerationCache,
    SitemapEntry,
    SitemapWalk,
    extract_jobposting,
    fetch_detail_page,
    fetch_sitemap_document,
    ld_employment_type,
    ld_location_raw,
    ld_remote_raw,
    ld_salary_raw,
    ld_text,
    page_slice,
    parse_rss_items,
    parse_sitemap_document,
    require_stable_set,
    slug_title,
    validate_host_url,
)
from jobindex.db.enums import TransportClass

PLATFORM = "niceboard"
RANGE_SIZE = 1000
MAX_RANGE_PAGES = 200
MAX_SITEMAPS = 64

_JOB_PATH = re.compile(r"/jobs?/([1-9][0-9]*)-([a-z0-9][a-z0-9-]*)")
_RANGE_LOC = re.compile(r"/sitemaps/jobs/job_sitemap_details\.xml")
_VARIANT_B_LOC = re.compile(r"/sitemap-jobs(?:-[0-9]+)?\.xml")
_MARKER_LOC = re.compile(r"/sitemaps/(?:jobs|pages|taxonomy)/|/sitemap-jobs(?:-[0-9]+)?\.xml")
_APPLY_URL = re.compile(r"""getApplyUrl\s*\(\s*['"](https?://[^'"]+)['"]""")

DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required (JobPosting JSON-LD)",
    "description_format": "HTML (JSON-LD description, reduced to inert text HTML)",
    "detail_fetch_route": "GET job page JSON-LD",
    "detail_budget_class": (
        "high (detail-required; per-fetch accounting against the "
        "shared 20/run claim-time budget; convergence windows)"
    ),
    "rate_domain": (
        "source+host+platform (per-board host; robots crawl-delay "
        "honoured over 0.5 rps initial strict spacing)"
    ),
    "extraction_state_mapping": (
        "listing rows unenriched until detail fetch; detail 404 -> "
        "permanent enrichment failure; no Niceboard marker -> "
        "invalid_tenant; sitemap 404 + board alive -> disabled "
        "eligibility; 429 -> rate-limited; 5xx/network -> transient; "
        "JSON-LD drift -> permanent-for-run (A15)"
    ),
    "description_languages": "per-board (JSON-LD text as posted)",
    "description_stability": "sitemap lastmod + sha256 of description text",
    "permission_basis": (
        "M23 class pending Track F acknowledgement "
        "(0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "sitemap enumeration proof (index-discovered variants, "
        "identity reconciliation, stable-set re-fetch, RSS subset "
        "reconciliation when present); FULL only on completed proof"
    ),
}


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported Niceboard board/job URLs."""
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Niceboard board URL") from exc
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or parts.netloc != host
        or parts.port is not None
        or parts.username is not None
        or parts.query
        or parts.fragment
        or not HOST_RE.fullmatch(host)
    ):
        raise ValueError("Unsupported Niceboard board URL")
    return Tenant(host, f"https://{host}")


@dataclass(frozen=True, slots=True, kw_only=True)
class NiceboardPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _job_match(path: str) -> tuple[str, str] | None:
    match = _JOB_PATH.fullmatch(path.rstrip("/"))
    if match is None:
        return None
    return match[1], match[2]


class NiceboardConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._enum_cache: EnumerationCache[Enumeration] = EnumerationCache()

    def _host(self, tenant: Tenant) -> str:
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or tenant.entry_url != f"https://{tenant.tenant_key}"
            or not HOST_RE.fullmatch(tenant.tenant_key)
        ):
            raise ValueError("Niceboard source and board do not match")
        return tenant.tenant_key

    async def _board_alive(self, host: str) -> bool:
        try:
            response = await fetch_feed_response(
                self.context, f"https://{host}/", operation="niceboard.board_probe"
            )
            status = response.status_code
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
        if status == 200:
            return True
        if status in (404, 410):
            return False
        raise ConnectorParseError(
            f"Niceboard board liveness indeterminate on HTTP {status}"
        )

    async def _index(self, host: str) -> tuple[list[SitemapEntry], int]:
        """Fetch the sitemap index with eligibility classification."""
        try:
            response = await fetch_feed_response(
                self.context,
                f"https://{host}/sitemap.xml",
                operation="niceboard.sitemap",
            )
            status = response.status_code
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            response = exc.response
        if status in (403, 404):
            if await self._board_alive(host):
                raise FeedDisabledError(
                    "Niceboard sitemap disabled for this board (board "
                    "alive); recorded disabled, never an empty board"
                )
            raise InvalidTenantError(
                "Niceboard tenant does not resolve to a live board"
            )
        response.raise_for_status()
        kind, entries = parse_sitemap_document(response.content)
        if kind == "urlset":
            # A bare urlset at /sitemap.xml is itself the enumeration.
            return entries, status
        return entries, status

    def _has_marker(self, host: str, index_entries: list[SitemapEntry]) -> bool:
        if host.endswith(".niceboard.co"):
            return True
        return any(
            _MARKER_LOC.search(urlsplit(entry.url).path) for entry in index_entries
        )

    async def _walk_range_variant(
        self, host: str, base_url: str, walk: SitemapWalk
    ) -> None:
        start = 0
        for _ in range(MAX_RANGE_PAGES):
            url = f"{base_url}?start_id={start}&finish_id={start + RANGE_SIZE - 1}"
            _, entries, _ = await fetch_sitemap_document(
                self.context, url, operation="niceboard.sitemap"
            )
            walk.sitemaps_fetched += 1
            if not entries:
                return
            self._observe_entries(host, entries, walk)
            start += RANGE_SIZE
        raise ConnectorParseError("Niceboard range sitemap exceeds page bound")

    def _observe_entries(
        self, host: str, entries: list[SitemapEntry], walk: SitemapWalk
    ) -> None:
        for entry in entries:
            url = validate_host_url(entry.url, host, what="sitemap loc")
            match = _job_match(urlsplit(url).path)
            if match is None:
                walk.reject()
                continue
            walk.observe(match[0], SitemapEntry(url=url, lastmod=entry.lastmod))

    async def _enumerate(self, host: str, *, fresh: bool = False) -> Enumeration:
        if not fresh:
            cached = self._enum_cache.get(host)
            if cached is not None:
                return cached
        index_entries, status = await self._index(host)
        walk = SitemapWalk()
        walk.sitemaps_fetched += 1
        # A urlset index response carries job URLs directly.
        direct = [
            e for e in index_entries if _job_match(urlsplit(e.url).path) is not None
        ]
        if direct:
            if not host.endswith(".niceboard.co") and await self._rss_ids(host) is None:
                raise InvalidTenantError(
                    "Host carries no Niceboard marker (not a Niceboard board)"
                )
            self._observe_entries(host, index_entries, walk)
        else:
            if not self._has_marker(host, index_entries):
                raise InvalidTenantError(
                    "Host carries no Niceboard sitemap marker (not a "
                    "Niceboard board, or migrated away)"
                )
            job_sitemaps = 0
            for entry in index_entries:
                loc = validate_host_url(entry.url, host, what="index loc")
                path = urlsplit(loc).path
                if _RANGE_LOC.search(path):
                    job_sitemaps += 1
                    await self._walk_range_variant(host, loc.split("?")[0], walk)
                elif _VARIANT_B_LOC.search(path):
                    job_sitemaps += 1
                    if walk.sitemaps_fetched >= MAX_SITEMAPS:
                        raise ConnectorParseError(
                            "Niceboard sitemap index exceeds bound"
                        )
                    _, entries, _ = await fetch_sitemap_document(
                        self.context, loc, operation="niceboard.sitemap"
                    )
                    walk.sitemaps_fetched += 1
                    self._observe_entries(host, entries, walk)
            if job_sitemaps == 0:
                # Valid-empty candidate: RSS must not contradict it.
                rss_ids = await self._rss_ids(host)
                if rss_ids:
                    raise ConnectorParseError(
                        "Niceboard RSS lists jobs the sitemap index "
                        "does not enumerate; run incomplete"
                    )
                walk.reconcile()
                enumeration = Enumeration(entries=(), walk=walk, http_status=status)
                if not fresh:
                    self._enum_cache.put(host, enumeration.set_hash, enumeration)
                return enumeration
        # RSS subset reconciliation when RSS is present.
        rss_ids = await self._rss_ids(host)
        if rss_ids is not None and not rss_ids.issubset(walk.ids):
            raise ConnectorParseError(
                "Niceboard RSS lists jobs absent from the sitemap "
                "enumeration; run incomplete"
            )
        walk.reconcile()
        enumeration = Enumeration(
            entries=walk.sorted_entries, walk=walk, http_status=status
        )
        if not fresh:
            self._enum_cache.put(host, enumeration.set_hash, enumeration)
        return enumeration

    async def _rss_ids(self, host: str) -> set[str] | None:
        """RSS job ids, or None when RSS is absent (404 tolerated)."""
        try:
            response = await fetch_feed_response(
                self.context, f"https://{host}/jobs.rss", operation="niceboard.rss"
            )
            status = response.status_code
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            response = exc.response
        if status == 404:
            return None
        response.raise_for_status()
        _, items = parse_rss_items(response.content)
        ids: set[str] = set()
        for item in items:
            url = validate_host_url(item.link, host, what="RSS item link")
            match = _job_match(urlsplit(url).path)
            if match is None:
                raise ConnectorParseError("Niceboard RSS item is not a job URL")
            ids.add(match[0])
        return ids

    def _posting(self, host: str, external_id: str, entry: SitemapEntry) -> NiceboardPosting:
        match = _job_match(urlsplit(entry.url).path)
        if match is None:
            raise ConnectorParseError("Niceboard sitemap entry is not a job URL")
        return NiceboardPosting(
            external_id=external_id,
            title=slug_title(match[1]),
            source_url=entry.url,
            apply_urls=(entry.url,),
            description_html="",
            updated_at_raw=entry.lastmod,
            raw={"slug": match[1], "lastmod": entry.lastmod, "title_provisional": True},
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        enumeration = await self._enumerate(host)
        page, next_cursor, is_last = page_slice(enumeration, cursor)
        postings = tuple(
            self._posting(host, external_id, entry) for external_id, entry in page
        )
        if not is_last:
            return ListingPage(
                postings,
                next_cursor=next_cursor,
                is_last=False,
                http_status=enumeration.http_status,
            )
        fresh = await self._enumerate(host, fresh=True)
        require_stable_set(enumeration.ids, fresh.ids, platform="Niceboard")
        return ListingPage(
            postings,
            is_last=True,
            total_expected=len(enumeration.entries),
            http_status=enumeration.http_status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> NiceboardPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, NiceboardPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(r"[1-9][0-9]*", posting.external_id)
        ):
            raise ValueError("Niceboard detail requires a post belonging to this source")
        url = validate_host_url(posting.source_url, host, what="job url")
        match = _job_match(urlsplit(url).path)
        if match is None or match[0] != posting.external_id:
            raise ValueError("Niceboard detail URL does not match the posting")
        response = await fetch_detail_page(
            self.context, url, operation="niceboard.detail"
        )
        final = _job_match(urlsplit(str(response.url)).path)
        if final is None or final[0] != posting.external_id:
            raise ConnectorParseError("Niceboard detail redirect left the job")
        ld, tree = extract_jobposting(response.content)
        identifier = ld.get("identifier")
        ld_id = None
        if isinstance(identifier, dict):
            raw_id = identifier.get("value")
            ld_id = str(raw_id) if isinstance(raw_id, (int, str)) else None
        if ld_id is not None and ld_id != posting.external_id:
            raise ConnectorParseError("Niceboard detail identifier mismatch")
        title = ld_text(ld, "title")
        description = ld_text(ld, "description")
        if title is None or description is None:
            raise ConnectorParseError("Niceboard JobPosting missing title/description")
        org = ld.get("hiringOrganization")
        company = ld_text(org, "name") if isinstance(org, dict) else None
        apply_url = self._apply_url(tree, url)
        raw: dict[str, Any] = {
            **posting.raw,
            "title_provisional": False,
            "identifier": ld_id,
        }
        return NiceboardPosting(
            external_id=posting.external_id,
            title=title,
            source_url=url,
            apply_urls=(apply_url,),
            description_html=inert_html_text(description),
            location_raw=ld_location_raw(ld.get("jobLocation")),
            salary_raw=ld_salary_raw(ld.get("baseSalary")),
            posted_at_raw=ld_text(ld, "datePosted"),
            raw=raw,
            company_raw=company,
            employment_type_raw=ld_employment_type(ld.get("employmentType")),
            remote_raw=ld_remote_raw(ld),
            updated_at_raw=posting.updated_at_raw,
            tenant_key=host,
            source_id=posting.source_id,
        )

    @staticmethod
    def _apply_url(tree: Any, job_url: str) -> str:
        """External apply target when present; never a /clk/ URL."""
        html_text = etree.tostring(tree, encoding="unicode")
        match = _APPLY_URL.search(html_text)
        candidates: list[str] = []
        if match is not None:
            candidates.append(match[1])
        for anchor in tree.iter("a"):
            href = anchor.get("href") or ""
            text = "".join(t for t in anchor.itertext() if isinstance(t, str))
            if "apply" in text.casefold() and href.startswith(("https://", "http://")):
                candidates.append(href)
        for candidate in candidates:
            if "/clk/" in candidate:
                continue
            try:
                parts = urlsplit(candidate)
                _ = parts.port
            except ValueError:
                continue
            if parts.scheme in ("https", "http") and parts.hostname:
                return candidate
        return job_url
