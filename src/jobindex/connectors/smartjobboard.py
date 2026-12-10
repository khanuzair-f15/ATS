"""SmartJobBoard sitemap + capped RSS + JSON-LD detail (Wave 2 Slice 3).

Protocol evidence (discovery-verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/smartjobboard.md``):
boards publish ``GET /sitemap.xml`` enumerating ``/job/{id}/{slug}/``
URLs (the completeness source) and ``GET /rss/`` (canonical
``/feeds/rss.xml``) carrying only the latest ~50 items
(434,794 B observed) — RSS alone is never complete. Detail pages
carry JobPosting JSON-LD (salary, employmentType, directApply).
``/application-redirect/`` is robots-disallowed and never fetched
or resolved.

Completeness is FULL-conditional (W2-M3): sitemap enumeration
(index children followed) + identity reconciliation + stable-set
proof + RSS-subset reconciliation. RSS-only ids (sitemap lag) are
included as postings flagged ``sitemap_lag`` and resolved by
detail fetch; an RSS fetch/parse failure downgrades the run to
WINDOWED (``total_expected=None``) rather than failing it, because
the reconciliation the FULL proof requires was not performed. An
RSS-only run can never label FULL — asserted in code: without a
successful sitemap enumeration there is no listing at all.

Detail-required: listing postings carry the slug/RSS provisional
title; ``fetch_detail`` installs JSON-LD fields under the shared
20/run per-fetch budget. Apply URL: external apply href when
present; ``directApply=false``/board flow keeps the job URL.

Tenant rule (W2-M5): board host. T1: detection requires the RSS
generator ``Smart Job Board`` or sitemap ``/job/{id}/`` URLs;
neither → invalid tenant. T2: sitemap fetched OK with zero job
URLs and RSS zero items → valid empty. T3: RSS-cap guard — a
50-item RSS beside a larger sitemap labels the RSS incremental
(sitemap remains the enumeration).

Rate posture (W2-M7): per-board host domain; robots crawl-delay
honoured over the 0.5 rps initial default; conditional GET for
the large RSS payload is admission-side (Track B); GET-only
(W2-M8).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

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

PLATFORM = "smartjobboard"
MAX_SITEMAPS = 64
RSS_CAP = 50

_JOB_PATH = re.compile(r"/job/([1-9][0-9]*)/([a-z0-9][a-z0-9-]*)")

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
        "permanent enrichment failure; no SmartJobBoard marker -> "
        "invalid_tenant; sitemap 404 + board alive -> disabled "
        "eligibility; RSS failure -> WINDOWED run (no closures); "
        "429 -> rate-limited; 5xx/network -> transient; JSON-LD "
        "drift -> permanent-for-run (A15)"
    ),
    "description_languages": "per-board (JSON-LD text as posted)",
    "description_stability": "sitemap lastmod / RSS pubDate + sha256 of description text",
    "permission_basis": (
        "M23 class pending Track F acknowledgement "
        "(0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "sitemap enumeration proof (identity reconciliation + "
        "stable-set re-fetch) + RSS-subset reconciliation with "
        "RSS-only ids resolved; RSS-only run never FULL"
    ),
}


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported SmartJobBoard board/job URLs."""
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported SmartJobBoard board URL") from exc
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
        raise ValueError("Unsupported SmartJobBoard board URL")
    return Tenant(host, f"https://{host}")


@dataclass(frozen=True, slots=True, kw_only=True)
class SmartJobBoardPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _job_match(path: str) -> tuple[str, str] | None:
    match = _JOB_PATH.fullmatch(path.rstrip("/"))
    if match is None:
        return None
    return match[1], match[2]


@dataclass(frozen=True, slots=True)
class _RssState:
    ids: dict[str, tuple[str, str | None]]  # id -> (url, title)
    generator_ok: bool
    capped: bool


class SmartJobBoardConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._enum_cache: EnumerationCache[Enumeration] = EnumerationCache()
        self._rss_reconciled = False
        self._rss_only_ids: set[str] = set()

    def _host(self, tenant: Tenant) -> str:
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or tenant.entry_url != f"https://{tenant.tenant_key}"
            or not HOST_RE.fullmatch(tenant.tenant_key)
        ):
            raise ValueError("SmartJobBoard source and board do not match")
        return tenant.tenant_key

    async def _board_alive(self, host: str) -> bool:
        try:
            response = await fetch_feed_response(
                self.context, f"https://{host}/", operation="smartjobboard.board_probe"
            )
            status = response.status_code
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
        if status == 200:
            return True
        if status in (404, 410):
            return False
        raise ConnectorParseError(
            f"SmartJobBoard board liveness indeterminate on HTTP {status}"
        )

    async def _rss(self, host: str) -> _RssState | None:
        """RSS state, or None when RSS cannot be reconciled this run."""
        try:
            response = await fetch_feed_response(
                self.context, f"https://{host}/rss/", operation="smartjobboard.rss"
            )
            response.raise_for_status()
            generator, items = parse_rss_items(response.content)
        except (httpx.HTTPError, ConnectorParseError):
            return None
        ids: dict[str, tuple[str, str | None]] = {}
        for item in items:
            url = validate_host_url(item.link, host, what="RSS item link")
            match = _job_match(urlsplit(url).path)
            if match is None:
                raise ConnectorParseError("SmartJobBoard RSS item is not a job URL")
            ids[match[0]] = (url, item.title)
        return _RssState(
            ids=ids,
            generator_ok=(generator or "").strip() == "Smart Job Board",
            capped=len(items) >= RSS_CAP,
        )

    async def _enumerate(self, host: str, *, fresh: bool = False) -> Enumeration:
        if not fresh:
            cached = self._enum_cache.get(host)
            if cached is not None:
                return cached
        walk = SitemapWalk()
        pending = [f"https://{host}/sitemap.xml"]
        seen_sitemaps: set[str] = set()
        status = 200
        first = True
        while pending:
            if len(seen_sitemaps) >= MAX_SITEMAPS:
                raise ConnectorParseError("SmartJobBoard sitemap index exceeds bound")
            sitemap_url = pending.pop()
            if sitemap_url in seen_sitemaps:
                continue
            seen_sitemaps.add(sitemap_url)
            if first:
                kind, entries, status = await self._first_sitemap(host, sitemap_url)
                first = False
            else:
                kind, entries, status = await fetch_sitemap_document(
                    self.context, sitemap_url, operation="smartjobboard.sitemap"
                )
            walk.sitemaps_fetched += 1
            if kind == "sitemapindex":
                for entry in entries:
                    pending.append(
                        validate_host_url(entry.url, host, what="child sitemap loc")
                    )
                continue
            for entry in entries:
                url = validate_host_url(entry.url, host, what="sitemap loc")
                match = _job_match(urlsplit(url).path)
                if match is None:
                    continue  # static board page, not a job entry
                walk.observe(match[0], SitemapEntry(url=url, lastmod=entry.lastmod))
        rss = await self._rss(host)
        sitemap_ids = walk.ids
        if not sitemap_ids and not (rss and rss.generator_ok):
            raise InvalidTenantError(
                "Host carries no SmartJobBoard marker (no /job/{id}/ "
                "sitemap URLs, no Smart Job Board RSS generator)"
            )
        if rss is None:
            self._rss_reconciled = False
        else:
            self._rss_reconciled = True
            self._rss_only_ids = set()
            for rss_id, (url, _title) in sorted(rss.ids.items()):
                if rss_id not in sitemap_ids:
                    # Sitemap lag: include and flag; detail resolves it.
                    self._rss_only_ids.add(rss_id)
                    walk.observe(rss_id, SitemapEntry(url=url, lastmod=None))
        walk.reconcile()
        enumeration = Enumeration(
            entries=walk.sorted_entries, walk=walk, http_status=status
        )
        if not fresh:
            self._enum_cache.put(host, enumeration.set_hash, enumeration)
        return enumeration

    async def _first_sitemap(
        self, host: str, url: str
    ) -> tuple[str, list[SitemapEntry], int]:
        try:
            response = await fetch_feed_response(
                self.context, url, operation="smartjobboard.sitemap"
            )
            status = response.status_code
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            response = exc.response
        if status in (403, 404):
            if await self._board_alive(host):
                raise FeedDisabledError(
                    "SmartJobBoard sitemap disabled for this board "
                    "(board alive); recorded disabled, never empty"
                )
            raise InvalidTenantError(
                "SmartJobBoard tenant does not resolve to a live board"
            )
        response.raise_for_status()
        kind, entries = parse_sitemap_document(response.content)
        return kind, entries, status

    def _posting(
        self, host: str, external_id: str, entry: SitemapEntry
    ) -> SmartJobBoardPosting:
        match = _job_match(urlsplit(entry.url).path)
        if match is None:
            raise ConnectorParseError("SmartJobBoard entry is not a job URL")
        return SmartJobBoardPosting(
            external_id=external_id,
            title=slug_title(match[1]),
            source_url=entry.url,
            apply_urls=(entry.url,),
            description_html="",
            updated_at_raw=entry.lastmod,
            raw={
                "slug": match[1],
                "lastmod": entry.lastmod,
                "title_provisional": True,
                "sitemap_lag": external_id in self._rss_only_ids,
            },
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
        require_stable_set(enumeration.ids, fresh.ids, platform="SmartJobBoard")
        # RSS-subset reconciliation is part of the FULL proof: when
        # RSS could not be reconciled the run stays WINDOWED.
        total = len(enumeration.entries) if self._rss_reconciled else None
        return ListingPage(
            postings,
            is_last=True,
            total_expected=total,
            http_status=enumeration.http_status,
        )

    async def fetch_detail(
        self, tenant: Tenant, posting: RawPosting
    ) -> SmartJobBoardPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, SmartJobBoardPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(r"[1-9][0-9]*", posting.external_id)
        ):
            raise ValueError(
                "SmartJobBoard detail requires a post belonging to this source"
            )
        url = validate_host_url(posting.source_url, host, what="job url")
        match = _job_match(urlsplit(url).path)
        if match is None or match[0] != posting.external_id:
            raise ValueError("SmartJobBoard detail URL does not match the posting")
        response = await fetch_detail_page(
            self.context, url, operation="smartjobboard.detail"
        )
        final = _job_match(urlsplit(str(response.url)).path)
        if final is None or final[0] != posting.external_id:
            raise ConnectorParseError("SmartJobBoard detail redirect left the job")
        ld, tree = extract_jobposting(response.content)
        title = ld_text(ld, "title")
        description = ld_text(ld, "description")
        if title is None or description is None:
            raise ConnectorParseError(
                "SmartJobBoard JobPosting missing title/description"
            )
        org = ld.get("hiringOrganization")
        company = ld_text(org, "name") if isinstance(org, dict) else None
        apply_url = self._apply_url(tree, ld, url)
        raw: dict[str, Any] = {**posting.raw, "title_provisional": False}
        return SmartJobBoardPosting(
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
    def _apply_url(tree: Any, ld: dict[str, Any], job_url: str) -> str:
        """External apply href when present; never /application-redirect/."""
        if ld.get("directApply") is False:
            return job_url
        for anchor in tree.iter("a"):
            href = anchor.get("href") or ""
            if "/application-redirect/" in href:
                continue
            text = "".join(t for t in anchor.itertext() if isinstance(t, str))
            if "apply" not in text.casefold():
                continue
            try:
                parts = urlsplit(href)
                _ = parts.port
            except ValueError:
                continue
            if parts.scheme in ("https", "http") and parts.hostname:
                return href
        return job_url
