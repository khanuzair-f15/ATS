"""WeRecruit platform sitemap + HTML detail (Wave 2 Slice 3).

Protocol evidence (discovery-verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/werecruit.md``): one
platform sitemap at ``GET https://careers.werecruit.io/sitemap.xml``
(3.46 MB observed; ~25k URLs / ~22.6k offers / ~2,460 boards,
third-party count **partial**) enumerates every board's offers at
``/{lang}/{board}/offres/{slug}-{id}``; detail pages are
server-rendered HTML whose ``<title>`` carries
``Title - Contract à City | Employer``, an ``<h1>`` title and a
``div.description.rich-text`` body. No JSON API, no JobPosting
schema, no auth. Sitemap ``<lastmod>`` is a modification stamp,
never a publish date (``updated_at_raw`` only).

Completeness is FULL-conditional (W2-M3): full sitemap parse
(sitemap-index handled) + per-board URL accounting + identity
reconciliation + the engine's stable-set proof (terminal-page
re-fetch must reproduce the id set). Detail-required by
construction: listing postings carry the slug-derived provisional
title and no description; ``fetch_detail`` installs the
authoritative fields under the shared 20/run per-fetch budget.

Convergence windows (U-D12): a board's FULL proof spans the
listing walk; detail enrichment converges across runs at
⌈N/20⌉ runs. An incomplete window — walk not terminated, sitemap
set unstable, cursor from another generation — never carries
``total_expected`` and closes nothing; the run is WINDOWED until
the window completes. The sitemap is fetched once per enumeration
(instance-cached across pages of one run) and re-fetched once for
the stable-set proof; parse cost is measured in the slice evidence
(the slice acceptance risk).

Tenant rule (W2-M5): board slug in path. T1: a board whose path
prefix never appears in the sitemap is an invalid tenant. T2: a
board whose landing URL appears with zero offers is a valid empty
board. T3: ``<title>`` segment parsing is plausibility-checked
(contract segment must map through the taxonomy table or the
detail fails closed as drift).

Rate posture (W2-M7): platform host domain (``careers.werecruit.io``
shared by all boards) + source domain; 0.5 rps initial strict
spacing; sitemap fetched once per enumeration, never per board
page. GET-only route (W2-M8).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from lxml import etree

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.feeds import InvalidTenantError, inert_html_text
from jobindex.connectors.parsing import parse_html_bounded
from jobindex.connectors.sitemap_engine import (
    Enumeration,
    SitemapEntry,
    SitemapWalk,
    fetch_detail_page,
    fetch_sitemap_document,
    localname,
    page_slice,
    require_stable_set,
    slug_title,
    validate_host_url,
)
from jobindex.db.enums import TransportClass

PLATFORM = "werecruit"
HOST = "careers.werecruit.io"
SITEMAP_URL = f"https://{HOST}/sitemap.xml"
MAX_SITEMAPS = 16

_BOARD = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_OFFER_ID = re.compile(r"[0-9a-f]{6}")
# French contract taxonomy → canonical class (raw text is preserved
# in employment_type_raw; the class rides in raw for normalization).
CONTRACT_CLASSES: dict[str, str] = {
    "cdi": "full_time",
    "cdi temps plein": "full_time",
    "cdi temps partiel": "part_time",
    "temps plein": "full_time",
    "temps partiel": "part_time",
    "cdd": "contract",
    "cdd temps plein": "contract",
    "cdd temps partiel": "contract",
    "stage": "internship",
    "alternance": "apprenticeship",
    "apprentissage": "apprenticeship",
    "freelance": "freelance",
    "indépendant": "freelance",
    "intérim": "temporary",
    "interim": "temporary",
    "saisonnier": "temporary",
    "vie": "contract",
    "via": "contract",
}

DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required (every offer; HTML detail)",
    "description_format": "HTML (div.description.rich-text, reduced to inert text HTML)",
    "detail_fetch_route": "GET offer page HTML",
    "detail_budget_class": (
        "high (detail-required; per-fetch accounting against the shared "
        "20/run claim-time budget; multi-run convergence windows U-D12)"
    ),
    "rate_domain": (
        "source+host+platform (platform host careers.werecruit.io shared "
        "by all boards; strict spacing 0.5 rps initial; sitemap once "
        "per enumeration)"
    ),
    "extraction_state_mapping": (
        "listing rows unenriched until detail fetch; detail 404 -> "
        "permanent enrichment failure (sitemap-lag phantom never "
        "publishes); board absent from sitemap -> invalid_tenant; "
        "429 -> rate-limited; 5xx/network -> transient; title-shape "
        "drift -> permanent-for-run (A15)"
    ),
    "description_languages": "fr (per-board language prefix; text as posted)",
    "description_stability": "sitemap lastmod + sha256 of description text",
    "permission_basis": (
        "M23 class pending Track F acknowledgement "
        "(0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "sitemap enumeration proof (full parse + per-board accounting "
        "+ identity reconciliation + stable-set re-fetch); FULL only "
        "on a completed window; incomplete windows close nothing"
    ),
}


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported WeRecruit board/offer URLs."""
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported WeRecruit board URL") from exc
    segments = [s for s in parts.path.split("/") if s]
    board = None
    if len(segments) >= 2 and re.fullmatch(r"[a-z]{2}", segments[0]):
        board = segments[1]
    elif segments:
        board = segments[0]
    if (
        parts.scheme != "https"
        or parts.hostname != HOST
        or parts.netloc != HOST
        or parts.port is not None
        or parts.username is not None
        or parts.query
        or parts.fragment
        or board is None
        or not _BOARD.fullmatch(board)
    ):
        raise ValueError("Unsupported WeRecruit board URL")
    return Tenant(board, f"https://{HOST}/fr/{board}")


@dataclass(frozen=True, slots=True, kw_only=True)
class WeRecruitPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _offer_match(path: str, board: str) -> tuple[str, str] | None:
    """(slug, offer_id) when path is an offer URL for this board."""
    match = re.fullmatch(rf"/[a-z]{{2}}/{re.escape(board)}/offres/(.+)-([0-9a-f]{{6}})", path)
    if match is None:
        return None
    return match[1], match[2]


def _board_present(path: str, board: str) -> bool:
    return re.fullmatch(rf"/[a-z]{{2}}/{re.escape(board)}(?:/.*)?", path) is not None


def contract_class(contract: str) -> str | None:
    return CONTRACT_CLASSES.get(" ".join(contract.casefold().split()))


def _parse_title_tag(title: str) -> tuple[str, str, str | None, str | None]:
    """Split 'Title - Contract à City | Employer' (T3 plausibility).

    Returns (title, contract, city, employer). A title tag that does
    not carry the contract segment shape is drift and fails closed.
    """
    head, sep, employer = title.rpartition("|")
    if not sep or not employer.strip():
        raise ConnectorParseError("WeRecruit title tag missing employer segment")
    match = re.fullmatch(r"(.+?) - (.+?) à (.+)", head.strip())
    if match is None:
        raise ConnectorParseError("WeRecruit title tag missing contract segment")
    job_title, contract, city = (part.strip() for part in match.groups())
    if not job_title or not contract:
        raise ConnectorParseError("WeRecruit title tag has empty segments")
    return job_title, contract, city or None, employer.strip()


class WeRecruitConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._enumeration: Enumeration | None = None
        self._board_seen = False

    def _board(self, tenant: Tenant) -> str:
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or tenant.entry_url != f"https://{HOST}/fr/{tenant.tenant_key}"
            or not _BOARD.fullmatch(tenant.tenant_key)
        ):
            raise ValueError("WeRecruit source and board do not match")
        return tenant.tenant_key

    async def _enumerate(self, board: str, *, fresh: bool = False) -> Enumeration:
        if self._enumeration is not None and not fresh:
            return self._enumeration
        walk = SitemapWalk()
        pending = [SITEMAP_URL]
        seen_sitemaps: set[str] = set()
        status = 200
        board_seen = False
        while pending:
            if len(seen_sitemaps) >= MAX_SITEMAPS:
                raise ConnectorParseError("WeRecruit sitemap index exceeds bound")
            sitemap_url = pending.pop()
            if sitemap_url in seen_sitemaps:
                continue
            seen_sitemaps.add(sitemap_url)
            kind, entries, status = await fetch_sitemap_document(
                self.context, sitemap_url, operation="werecruit.sitemap"
            )
            walk.sitemaps_fetched += 1
            if kind == "sitemapindex":
                for entry in entries:
                    pending.append(
                        validate_host_url(entry.url, HOST, what="child sitemap loc")
                    )
                continue
            for entry in entries:
                url = validate_host_url(entry.url, HOST, what="sitemap loc")
                path = urlsplit(url).path
                if _board_present(path, board):
                    board_seen = True
                offer = _offer_match(path, board)
                if offer is None:
                    continue
                _, offer_id = offer
                walk.observe(offer_id, SitemapEntry(url=url, lastmod=entry.lastmod))
        walk.reconcile()
        self._board_seen = board_seen
        enumeration = Enumeration(
            entries=walk.sorted_entries,
            walk=walk,
            http_status=status,
        )
        if not fresh:
            self._enumeration = enumeration
        return enumeration

    def _posting(self, board: str, external_id: str, entry: SitemapEntry) -> WeRecruitPosting:
        offer = _offer_match(urlsplit(entry.url).path, board)
        if offer is None:
            raise ConnectorParseError("WeRecruit sitemap entry is not an offer URL")
        slug, _ = offer
        return WeRecruitPosting(
            external_id=external_id,
            title=slug_title(slug),
            source_url=entry.url,
            apply_urls=(entry.url,),
            description_html="",
            updated_at_raw=entry.lastmod,
            raw={
                "slug": slug,
                "lastmod": entry.lastmod,
                "title_provisional": True,
            },
            tenant_key=board,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        board = self._board(tenant)
        enumeration = await self._enumerate(board)
        if not self._board_seen:
            raise InvalidTenantError(
                "WeRecruit board does not appear in the platform sitemap"
            )
        page, next_cursor, is_last = page_slice(enumeration, cursor)
        postings = tuple(
            self._posting(board, external_id, entry) for external_id, entry in page
        )
        if not is_last:
            # Incomplete convergence window: upserts only, no total,
            # nothing may close on this page (U-D12).
            return ListingPage(
                postings,
                next_cursor=next_cursor,
                is_last=False,
                http_status=enumeration.http_status,
            )
        fresh = await self._enumerate(board, fresh=True)
        require_stable_set(enumeration.ids, fresh.ids, platform="WeRecruit")
        return ListingPage(
            postings,
            is_last=True,
            total_expected=len(enumeration.entries),
            http_status=enumeration.http_status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> WeRecruitPosting:
        board = self._board(tenant)
        if (
            not isinstance(posting, WeRecruitPosting)
            or posting.tenant_key != board
            or posting.source_id != self.context.config.source_id
            or not _OFFER_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("WeRecruit detail requires a post belonging to this source")
        url = validate_host_url(posting.source_url, HOST, what="offer url")
        offer = _offer_match(urlsplit(url).path, board)
        if offer is None or offer[1] != posting.external_id:
            raise ValueError("WeRecruit detail URL does not match the posting")
        response = await fetch_detail_page(
            self.context, url, operation="werecruit.detail"
        )
        final_offer = _offer_match(urlsplit(str(response.url)).path, board)
        if final_offer is None or final_offer[1] != posting.external_id:
            raise ConnectorParseError("WeRecruit detail redirect left the offer")
        try:
            tree = parse_html_bounded(response.content)
        except (etree.ParserError, ValueError, ConnectorParseError) as exc:
            raise ConnectorParseError("Invalid WeRecruit offer page") from exc
        title_text = None
        h1_text = None
        description_html = None
        for el in tree.iter():
            name = localname(el.tag)
            if name == "title" and title_text is None:
                title_text = "".join(
                    t for t in el.itertext() if isinstance(t, str)
                ).strip()
            elif name == "h1" and h1_text is None:
                h1_text = "".join(
                    t for t in el.itertext() if isinstance(t, str)
                ).strip()
            elif name == "div" and description_html is None:
                classes = (el.get("class") or "").split()
                if "description" in classes and "rich-text" in classes:
                    description_html = etree.tostring(el, encoding="unicode")
        if not title_text:
            raise ConnectorParseError("WeRecruit offer page missing title tag")
        job_title, contract, city, employer = _parse_title_tag(title_text)
        if h1_text and h1_text != job_title:
            raise ConnectorParseError("WeRecruit h1 disagrees with title tag")
        if description_html is None:
            raise ConnectorParseError("WeRecruit offer page missing description body")
        description = inert_html_text(description_html)
        if not description.strip():
            raise ConnectorParseError("WeRecruit offer description is empty")
        raw: dict[str, Any] = {
            **posting.raw,
            "title_provisional": False,
            "contract_raw": contract,
            "contract_class": contract_class(contract),
            "title_tag": title_text,
        }
        return WeRecruitPosting(
            external_id=posting.external_id,
            title=job_title,
            source_url=url,
            apply_urls=(url,),
            description_html=description,
            location_raw=city,
            updated_at_raw=posting.updated_at_raw,
            raw=raw,
            company_raw=employer,
            employment_type_raw=contract,
            tenant_key=board,
            source_id=posting.source_id,
        )
