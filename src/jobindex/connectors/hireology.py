"""Public Hireology board HTML pagination + detail JobPosting JSON-LD.

Protocol evidence (discovery 2026-12-07, spec ``hireology``):
``GET https://careers.hireology.com/{board}?page={N}`` returns
server-rendered HTML whose job cards link to
``/{org}/{jobId}/description``; an empty page (zero cards) terminates
the walk. Parent boards aggregate child organizations, so the org in
a card URL may differ from the board slug; postings key on
``(org, jobId)`` and the numeric URL jobId is the external id (the
JSON-LD identifier UUID is kept only as a secondary raw value).
Detail pages embed schema.org JobPosting JSON-LD. No public JSON
jobs endpoint exists; the partner API is per-customer keyed and is
never used.

Completeness (spec proof): FULL only when the clean walk's
``(org, jobId)`` set equals the sitemap detail-URL set for the
board's organizations (board slug plus child orgs observed in the
walk), read from the robots-declared sitemap index. The sitemap is
platform-wide and fetched once per run under a sitemap-count bound.
On mismatch the listing reports the sitemap count as
``total_expected`` so ingestion records it incomplete and closes
nothing (the two-consecutive-run agreement rule is an ingestion
concern; this connector never upgrades a mismatch). A page-1 with
zero cards while the sitemap lists jobs for the board is a parse
error (rendering change), never an empty board. Tenant validation:
the board page must carry a canonical link for the exact board slug
(T1 — an unknown slug must never read as a valid empty board).

Detail-required: cards carry no description. Descriptions converge
through the 20/run enrichment budget at one fetch per posting
(per-fetch accounting). ``remote_raw`` stays null: sampled JSON-LD
has no ``jobLocationType`` (only ``TELECOMMUTE`` maps to remote when
present). A22: parsing uses the bounded streaming helpers in
``parsing.py``; Track F's final A22 disposition remains a Step 6
gate.
"""

from __future__ import annotations

import html as html_lib
import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded, parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "hireology"
HOST = "careers.hireology.com"
MAX_PAGES = 200
MAX_SITEMAPS = 20
MAX_LD_BLOCKS = 20

# Frozen extraction contract v1 declaration (DEP-C-16).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (JSON-LD description, entity-unescaped)",
    "detail_fetch_route": "job-page-jsonld (/{org}/{jobId}/description)",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; single platform "
        "host careers.hireology.com; strict spacing 0.5 rps initial; "
        "no published quota; platform-wide sitemap fetched once per run)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent (job closed mid-run; kept open "
        "until next complete walk); JSON-LD absent/identity mismatch "
        "-> permanent-for-run (A15); 403/401/429 -> blocked/"
        "rate-limited (run stops); 5xx/network -> transient; sitemap "
        "mismatch -> run INCOMPLETE, closes nothing"
    ),
    "description_languages": "en (observed)",
    "description_stability": "sha256 of JSON-LD description",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "FULL only on walk/sitemap identity-set equality for the "
        "board's organizations; mismatch reports sitemap total and "
        "closes nothing"
    ),
}

_SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_JOB_PATH = re.compile(r"/([a-z0-9][a-z0-9-]*)/([1-9][0-9]*)/description/?")
_BOARD_PATH = re.compile(r"/([a-z0-9][a-z0-9-]*)/?")


def discover_board(url: str) -> Tenant:
    """Canonical identity for a Hireology board or job URL."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported Hireology board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Hireology board URL") from exc
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or parts.hostname != HOST
    ):
        raise ValueError("Unsupported Hireology board URL")
    job = _JOB_PATH.fullmatch(parts.path)
    if job:
        return Tenant(job.group(1), f"https://{HOST}/{job.group(1)}")
    board = _BOARD_PATH.fullmatch(parts.path)
    if board and _SLUG.fullmatch(board.group(1)):
        return Tenant(board.group(1), f"https://{HOST}/{board.group(1)}")
    raise ValueError("Unsupported Hireology board URL")


@dataclass(frozen=True, slots=True, kw_only=True)
class HireologyPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    org: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Hireology text field")
    return value.strip() or None


def _ld_posting(content: bytes) -> dict[str, Any]:
    """The JobPosting JSON-LD object from a detail page (bounded)."""
    tree = parse_html_bounded(content)
    blocks = tree.xpath('//script[@type="application/ld+json"]')
    if len(blocks) > MAX_LD_BLOCKS:
        raise ConnectorParseError("Hireology JSON-LD block count exceeds bound")
    for block in blocks:
        raw = "".join(block.itertext())
        if not raw.strip():
            continue
        data = parse_json_bounded(raw)
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            graph = candidate.get("@graph")
            items = graph if isinstance(graph, list) else [candidate]
            for item in items:
                if isinstance(item, dict) and item.get("@type") == "JobPosting":
                    return item
    raise ConnectorParseError("Hireology detail page has no JobPosting JSON-LD")


def _salary(ld: dict[str, Any]) -> str | None:
    salary = ld.get("baseSalary")
    if not isinstance(salary, dict):
        return None
    value = salary.get("value")
    if not isinstance(value, dict):
        return None
    parts = [
        str(value[k])
        for k in ("minValue", "maxValue")
        if isinstance(value.get(k), (int, float)) and not isinstance(value.get(k), bool)
    ]
    if not parts:
        single = value.get("value")
        if isinstance(single, (int, float)) and not isinstance(single, bool):
            parts = [str(single)]
    if not parts:
        return None
    currency = _text(salary.get("currency"))
    unit = _text(value.get("unitText"))
    return " ".join([*([currency] if currency else []), "-".join(parts), *([unit] if unit else [])])


def _location(ld: dict[str, Any]) -> str | None:
    location = ld.get("jobLocation")
    if isinstance(location, list):
        location = location[0] if location else None
    if isinstance(location, str):
        return location.strip() or None
    if isinstance(location, dict):
        address = location.get("address")
        if isinstance(address, str):
            return address.strip() or None
        if isinstance(address, dict):
            parts = [
                _text(address.get(k))
                for k in ("addressLocality", "addressRegion", "postalCode", "addressCountry")
            ]
            joined = ", ".join(p for p in parts if p)
            return joined or None
    return None


def _employment(ld: dict[str, Any]) -> str | None:
    value = ld.get("employmentType")
    if isinstance(value, list):
        texts = [_text(v) for v in value]
        joined = ", ".join(t for t in texts if t)
        return joined or None
    return _text(value)


def _localname(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child_text(element: Any, name: str) -> str | None:
    for child in element:
        if _localname(child.tag) == name:
            return (child.text or "").strip() or None
    return None


@dataclass(frozen=True, slots=True)
class _WalkState:
    """Resumable Hireology walk progress carried in the page cursor."""

    page: int
    keys: tuple[tuple[str, str], ...]


_MAX_WALK_KEYS = 100_000


def _encode_cursor(state: _WalkState) -> str:
    return json.dumps(
        {"v": 1, "page": state.page, "keys": [f"{org}:{job_id}" for org, job_id in state.keys]},
        separators=(",", ":"),
    )


def _decode_cursor(cursor: str) -> _WalkState:
    try:
        data = parse_json_bounded(cursor)
        page = int(data["page"])
        raw_keys = data["keys"]
        keys = tuple((org, job_id) for org, _, job_id in (str(k).partition(":") for k in raw_keys))
    except (ValueError, KeyError, TypeError, ConnectorParseError) as exc:
        raise ValueError("Invalid Hireology page cursor") from exc
    if (
        page < 2
        or page > MAX_PAGES
        or len(keys) > _MAX_WALK_KEYS
        or len(set(keys)) != len(keys)
        or any(
            not re.fullmatch(r"[a-z0-9][a-z0-9-]*", org) or not re.fullmatch(r"[1-9][0-9]*", job_id)
            for org, job_id in keys
        )
    ):
        raise ValueError("Invalid Hireology page cursor")
    return _WalkState(page=page, keys=keys)


class HireologyConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _tenant(self, tenant: Tenant) -> str:
        key = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or key != tenant.tenant_key
        ):
            raise ValueError("Hireology source and board do not match")
        return key

    def _validate_board_page(self, content: bytes, board: str) -> None:
        """T1: the page must canonically identify as this board."""
        tree = parse_html_bounded(content)
        for link in tree.xpath('//link[@rel="canonical"]'):
            href = link.get("href") or ""
            parts = urlsplit(urljoin(f"https://{HOST}/", href))
            match = _BOARD_PATH.fullmatch(parts.path)
            if parts.hostname == HOST and match and match.group(1) == board:
                return
        raise ConnectorParseError("Hireology board page does not identify as the tenant board")

    def _cards(self, content: bytes) -> dict[tuple[str, str], dict[str, object]]:
        tree = parse_html_bounded(content)
        cards: dict[tuple[str, str], dict[str, object]] = {}
        for anchor in tree.xpath("//a[@href]"):
            href = anchor.get("href") or ""
            parts = urlsplit(urljoin(f"https://{HOST}/", href))
            match = _JOB_PATH.fullmatch(parts.path)
            if not match or parts.hostname != HOST:
                continue
            key = (match.group(1), match.group(2))
            title = " ".join("".join(anchor.itertext()).split()) or None
            card: dict[str, object] = {
                "href": f"https://{HOST}/{key[0]}/{key[1]}/description",
                "org": key[0],
            }
            if title:
                card["title"] = title
            if key in cards and cards[key].get("title") and title:
                if cards[key]["title"] != title:
                    raise ConnectorParseError("Conflicting Hireology listing cards")
            cards.setdefault(key, card)
            if title and "title" not in cards[key]:
                cards[key]["title"] = title
        return cards

    async def _sitemap_ids(self, orgs: set[str]) -> set[tuple[str, str]]:
        """Detail-URL (org, jobId) set for the board's organizations."""
        pending = [f"https://{HOST}/sitemap_index.xml"]
        found: set[tuple[str, str]] = set()
        seen: set[str] = set()
        while pending:
            if len(seen) >= MAX_SITEMAPS:
                raise ConnectorParseError("Hireology sitemap index exceeds bound")
            url = pending.pop()
            if url in seen:
                continue
            seen.add(url)
            response = await self.context.get(url, operation="hireology.sitemap", public_read=True)
            root = parse_xml_bounded(response.content)
            kind = _localname(root.tag)
            if kind == "sitemapindex":
                for entry in root:
                    if _localname(entry.tag) != "sitemap":
                        continue
                    loc = _child_text(entry, "loc")
                    if not loc:
                        continue
                    parts = urlsplit(loc)
                    if parts.scheme != "https" or parts.hostname != HOST:
                        raise ConnectorParseError(
                            "Hireology sitemap index leaves the platform host"
                        )
                    pending.append(loc)
                continue
            if kind != "urlset":
                raise ConnectorParseError("Hireology sitemap is not a urlset")
            for entry in root:
                if _localname(entry.tag) != "url":
                    continue
                loc = _child_text(entry, "loc")
                if not loc:
                    continue
                parts = urlsplit(loc)
                match = _JOB_PATH.fullmatch(parts.path)
                if not match:
                    continue
                if parts.scheme != "https" or parts.hostname != HOST:
                    raise ConnectorParseError("Hireology sitemap job URL leaves the platform host")
                if match.group(1) in orgs:
                    found.add((match.group(1), match.group(2)))
        return found

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        board = self._tenant(tenant)
        # Cursor-paginated walk (D-O3): one upstream page per call so
        # a large board makes resumable progress inside the worker
        # deadline. The cursor carries the next page and the
        # (org, jobId) keys collected so far; the sitemap cross-check
        # on the terminal page remains the FULL proof, and incomplete
        # segments never carry total_expected.
        state = _decode_cursor(cursor) if cursor is not None else None
        page = state.page if state is not None else 1
        seen_keys: set[tuple[str, str]] = set(state.keys) if state is not None else set()
        if page > MAX_PAGES:
            raise ConnectorParseError("Hireology walk exceeded page bound; listing incomplete")
        try:
            response = await self.context.get(
                f"https://{HOST}/{board}?page={page}",
                operation="hireology.list",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            # Measured live 2026-12-09: an out-of-range page answers
            # 404, not an empty 200. On page > 1 with cards already
            # collected that is the walk's termination signal; the
            # sitemap cross-check still decides FULL vs incomplete.
            # Page-1 404 is an unknown board and propagates.
            if exc.response.status_code == 404 and page > 1 and seen_keys:
                return await self._terminal_page(board, seen_keys, {}, 404)
            raise
        status = response.status_code
        if page == 1:
            self._validate_board_page(response.content, board)
        cards = self._cards(response.content)
        if cards:
            new = {key: card for key, card in cards.items() if key not in seen_keys}
            if not new:
                raise ConnectorParseError(
                    "Hireology walk repeated a page without progress; listing incomplete"
                )
            seen_keys |= set(cards)
            if page < MAX_PAGES:
                return ListingPage(
                    self._postings(board, new),
                    next_cursor=_encode_cursor(
                        _WalkState(page=page + 1, keys=tuple(sorted(seen_keys)))
                    ),
                    is_last=False,
                    http_status=status,
                )
            raise ConnectorParseError("Hireology walk exceeded page bound; listing incomplete")
        return await self._terminal_page(board, seen_keys, cards, status)

    def _postings(
        self, board: str, cards: dict[tuple[str, str], dict[str, object]]
    ) -> tuple[HireologyPosting, ...]:
        postings = []
        for org, job_id in sorted(cards, key=lambda k: (k[0], int(k[1]))):
            card = cards[(org, job_id)]
            title = card.get("title")
            if not isinstance(title, str) or not title:
                raise ConnectorParseError("Hireology listing card has no title")
            url = f"https://{HOST}/{org}/{job_id}/description"
            postings.append(
                HireologyPosting(
                    external_id=job_id,
                    title=title,
                    source_url=url,
                    apply_urls=(url,),
                    raw={"listing": card},
                    tenant_key=board,
                    source_id=self.context.config.source_id,
                    org=org,
                )
            )
        return tuple(postings)

    async def _terminal_page(
        self,
        board: str,
        seen_keys: set[tuple[str, str]],
        final_cards: dict[tuple[str, str], dict[str, object]],
        status: int,
    ) -> ListingPage:
        orgs = {board} | {org for org, _ in seen_keys}
        sitemap_ids = await self._sitemap_ids(orgs)
        if not seen_keys and sitemap_ids:
            raise ConnectorParseError(
                "Hireology board shows no cards but the sitemap lists jobs; listing incomplete"
            )
        # FULL only on identity-set equality; a mismatch reports the
        # sitemap total so ingestion records the run incomplete.
        total = len(sitemap_ids) if seen_keys != sitemap_ids else len(seen_keys)
        return ListingPage(
            self._postings(board, final_cards),
            is_last=True,
            total_expected=total,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> HireologyPosting:
        board = self._tenant(tenant)
        if (
            not isinstance(posting, HireologyPosting)
            or posting.tenant_key != board
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("Hireology detail requires a post belonging to this source")
        url = f"https://{HOST}/{posting.org}/{posting.external_id}/description"
        response = await self.context.get(url, operation="hireology.detail", public_read=True)
        ld = _ld_posting(response.content)
        ld_url = _text(ld.get("url")) or _text(ld.get("@id"))
        if ld_url:
            match = _JOB_PATH.fullmatch(urlsplit(ld_url).path)
            if match and (match.group(1), match.group(2)) != (posting.org, posting.external_id):
                raise ConnectorParseError("Hireology detail does not match the listing post")
        title = _text(ld.get("title")) or posting.title
        description = ld.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid Hireology description")
        org_obj = ld.get("hiringOrganization")
        company = _text(org_obj.get("name")) if isinstance(org_obj, dict) else None
        return HireologyPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=html_lib.unescape(description) if description else "",
            location_raw=_location(ld),
            salary_raw=_salary(ld),
            posted_at_raw=_text(ld.get("datePosted")),
            company_raw=company,
            employment_type_raw=_employment(ld),
            remote_raw="remote" if ld.get("jobLocationType") == "TELECOMMUTE" else None,
            raw={"jsonld": ld, "listing": posting.raw.get("listing")},
            tenant_key=board,
            source_id=self.context.config.source_id,
            org=posting.org,
        )
