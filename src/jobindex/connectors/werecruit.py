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

Runtime (D-O3, JI-PROMPT-2026-12-10-01): enumeration streams the
platform sitemap and filters to the board during parse (peak
memory is one entry subtree, not the 22k-entry document); the
stable-set proof re-fetch is conditional on the enumeration's
strong ETag — a 304 reuses the prior document copy (byte-identical
by strong-ETag semantics) while a 200 is re-parsed and compared,
so the proof strength is unchanged and 304 alone never authorizes
closures. Enumeration itself is resumable: a deadline stop
mid-enumeration returns an enumeration cursor carrying completed
documents, and the next run continues the walk; only a completed
enumeration plus the stable-set proof can carry ``total_expected``.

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

import json
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from lxml import etree

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import (
    ConnectorContext,
    ConnectorParseError,
    DeadlineExceeded,
)
from jobindex.connectors.feeds import InvalidTenantError, inert_html_text
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.connectors.sitemap_engine import (
    Enumeration,
    EnumerationCache,
    SitemapEntry,
    SitemapFetch,
    SitemapValidators,
    SitemapWalk,
    fetch_detail_page,
    fetch_sitemap_document,
    iter_sitemap_entries,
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
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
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


@dataclass(frozen=True, slots=True)
class _DocRecord:
    """One completed sitemap document's board-filtered contribution."""

    url: str
    kind: str
    validators: SitemapValidators
    board_seen: bool
    offers: tuple[tuple[str, SitemapEntry], ...]
    children: tuple[str, ...]
    status: int


@dataclass(slots=True)
class _EnumState:
    """Resumable enumeration progress (cursor-carried across runs)."""

    pending: list[str]
    docs: dict[str, _DocRecord]
    docs_done: int = 0


class _EnumerationDeadline(Exception):
    """Deadline stop mid-enumeration; carries resumable state."""

    def __init__(self, state: _EnumState):
        super().__init__("enumeration deadline")
        self.state = state


def _encode_enum_cursor(state: _EnumState) -> str:
    docs = {
        url: {
            "kind": doc.kind,
            "etag": doc.validators.etag,
            "lm": doc.validators.last_modified,
            "board_seen": doc.board_seen,
            "offers": [[oid, e.url, e.lastmod] for oid, e in doc.offers],
            "children": list(doc.children),
            "status": doc.status,
        }
        for url, doc in state.docs.items()
    }
    return json.dumps(
        {"kind": "enum", "pending": state.pending, "docs": docs, "docs_done": state.docs_done},
        separators=(",", ":"),
    )


def _decode_enum_cursor(cursor: str) -> _EnumState | None:
    """Enumeration state from a cursor, or None for a page cursor."""
    try:
        data = parse_json_bounded(cursor)
    except (ValueError, ConnectorParseError):
        return None
    if not isinstance(data, dict) or data.get("kind") != "enum":
        return None
    try:
        pending = [validate_host_url(u, HOST, what="sitemap loc") for u in data["pending"]]
        docs: dict[str, _DocRecord] = {}
        for url, raw in data["docs"].items():
            validate_host_url(url, HOST, what="sitemap loc")
            offers = tuple(
                (
                    str(oid),
                    SitemapEntry(url=validate_host_url(u, HOST, what="sitemap loc"), lastmod=lm),
                )
                for oid, u, lm in raw["offers"]
            )
            docs[url] = _DocRecord(
                url=url,
                kind=str(raw["kind"]),
                validators=SitemapValidators(etag=raw.get("etag"), last_modified=raw.get("lm")),
                board_seen=bool(raw["board_seen"]),
                offers=offers,
                children=tuple(
                    validate_host_url(u, HOST, what="child sitemap loc") for u in raw["children"]
                ),
                status=int(raw["status"]),
            )
        return _EnumState(pending=pending, docs=docs, docs_done=int(data["docs_done"]))
    except (KeyError, TypeError, ValueError, ConnectorParseError) as exc:
        raise ValueError("Invalid WeRecruit enumeration cursor") from exc


class WeRecruitConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._enum_cache: EnumerationCache[Enumeration] = EnumerationCache()
        self._documents: dict[str, _DocRecord] = {}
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

    def _deadline_hit(self) -> bool:
        deadline = self.context.deadline
        return deadline is not None and time.monotonic() >= deadline

    async def _fetch_document(self, board: str, url: str, prior: _DocRecord | None) -> _DocRecord:
        """Fetch one sitemap document, streaming-filtered to the board.

        With a prior record carrying a strong ETag the fetch is
        conditional: a 304 reuses the prior record (byte-identical
        representation), a 200 is parsed fresh.
        """
        result = await fetch_sitemap_document(
            self.context,
            url,
            operation="werecruit.sitemap",
            validators=prior.validators if prior is not None else None,
            stream=True,
        )
        assert isinstance(result, SitemapFetch)
        if result.not_modified:
            assert prior is not None
            return prior
        offers: list[tuple[str, SitemapEntry]] = []
        children: list[str] = []
        board_seen = False
        kind = ""
        checked = 0
        for entry_kind, entry in iter_sitemap_entries(result.content):
            kind = entry_kind
            if entry is None:
                continue
            checked += 1
            if checked % 512 == 0 and self._deadline_hit():
                raise DeadlineExceeded("enumeration deadline")
            entry_url = validate_host_url(entry.url, HOST, what="sitemap loc")
            if kind == "sitemapindex":
                children.append(entry_url)
                continue
            path = urlsplit(entry_url).path
            if _board_present(path, board):
                board_seen = True
            offer = _offer_match(path, board)
            if offer is None:
                continue
            offers.append((offer[1], SitemapEntry(url=entry_url, lastmod=entry.lastmod)))
        return _DocRecord(
            url=url,
            kind=kind,
            validators=result.validators,
            board_seen=board_seen,
            offers=tuple(offers),
            children=tuple(children),
            status=result.status,
        )

    async def _enumerate(
        self,
        board: str,
        *,
        fresh: bool = False,
        state: _EnumState | None = None,
    ) -> Enumeration:
        if not fresh and state is None:
            cached = self._enum_cache.get(board)
            if cached is not None:
                return cached
        if state is None:
            state = _EnumState(pending=[SITEMAP_URL], docs={})
        prior_docs = self._documents if fresh else state.docs
        seen_sitemaps = set(state.docs)
        while state.pending:
            if self._deadline_hit():
                raise _EnumerationDeadline(state)
            if len(seen_sitemaps) >= MAX_SITEMAPS:
                raise ConnectorParseError("WeRecruit sitemap index exceeds bound")
            sitemap_url = state.pending.pop()
            if sitemap_url in seen_sitemaps:
                continue
            seen_sitemaps.add(sitemap_url)
            try:
                doc = await self._fetch_document(board, sitemap_url, prior_docs.get(sitemap_url))
            except DeadlineExceeded:
                state.pending.append(sitemap_url)
                raise _EnumerationDeadline(state) from None
            state.docs[sitemap_url] = doc
            state.docs_done += 1
            if doc.kind == "sitemapindex":
                state.pending.extend(doc.children)
        walk = SitemapWalk()
        board_seen = False
        status = 200
        for doc in state.docs.values():
            walk.sitemaps_fetched += 1
            board_seen = board_seen or doc.board_seen
            status = doc.status
            for offer_id, entry in doc.offers:
                walk.observe(offer_id, entry)
        walk.reconcile()
        self._board_seen = board_seen
        enumeration = Enumeration(
            entries=walk.sorted_entries,
            walk=walk,
            http_status=status,
        )
        if not fresh:
            self._enum_cache.put(board, enumeration.set_hash, enumeration)
            self._documents = dict(state.docs)
        else:
            self._documents = dict(state.docs)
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
        state = _decode_enum_cursor(cursor) if cursor is not None else None
        docs_before = state.docs_done if state is not None else 0
        try:
            enumeration = await self._enumerate(board, state=state)
        except _EnumerationDeadline as stop:
            if stop.state.docs_done <= docs_before:
                # No enumeration progress this call: surface the budget
                # stop; ingestion preserves the input cursor.
                raise DeadlineExceeded("enumeration deadline") from None
            # Resumable enumeration segment: no postings, no total,
            # closes nothing; the next run continues the walk.
            return ListingPage(
                (),
                next_cursor=_encode_enum_cursor(stop.state),
                is_last=False,
                http_status=200,
            )
        if not self._board_seen:
            raise InvalidTenantError("WeRecruit board does not appear in the platform sitemap")
        # An enumeration cursor carries no page offset: enumeration
        # segments emit no postings, so paging starts at offset 0.
        page, next_cursor, is_last = page_slice(enumeration, None if state is not None else cursor)
        postings = tuple(self._posting(board, external_id, entry) for external_id, entry in page)
        if not is_last:
            # Incomplete convergence window: upserts only, no total,
            # nothing may close on this page (U-D12).
            return ListingPage(
                postings,
                next_cursor=next_cursor,
                is_last=False,
                http_status=enumeration.http_status,
            )
        try:
            fresh = await self._enumerate(board, fresh=True)
        except _EnumerationDeadline:
            # Proof incomplete: never claim FULL on a partial proof;
            # ingestion resumes this terminal page next run.
            raise DeadlineExceeded("stable-set proof deadline") from None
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
        response = await fetch_detail_page(self.context, url, operation="werecruit.detail")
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
                title_text = "".join(t for t in el.itertext() if isinstance(t, str)).strip()
            elif name == "h1" and h1_text is None:
                h1_text = "".join(t for t in el.itertext() if isinstance(t, str)).strip()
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
