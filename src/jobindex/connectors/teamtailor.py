"""Public Teamtailor JSON Feed (Wave 2 Slice 1, JI-PROMPT-2026-12-09-02).

Protocol evidence (discovery-verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/teamtailor.md``): careers
sites publish a JSON Feed 1.1 document at ``GET {host}/jobs.json``
(no auth) whose items embed the full ``content_html`` description and
a schema.org ``_jobposting`` object, so Teamtailor is listing-inline
with a zero detail budget. The official JSON:API is token-gated and
is not used. Multi-page boards chain through the top-level
``next_url`` (JSON Feed 1.1); the verified tenant
``career.teamtailor.com`` served 17 items on one page (240,880 B, no
``next_url``) — chain behaviour beyond one page is documented-shape
until a multi-page tenant is live-verified.

Completeness is FULL only by chain-exhaustion proof (W2-M3): every
page 200 + well-formed, ``next_url`` followed to absence under a
visited-set cycle guard, and identity reconciliation
(seen == unique + duplicates + rejected) across the whole walk.
Count equality alone never authorizes closures; generic ingestion
still reconciles ``total_expected`` against distinct discovered ids.
The walk is cursor-streamed (one feed page per ``list_page`` call)
so a long chain fits the production worker budget page-by-page;
only the terminal page carries ``total_expected``.

Tenant eligibility (W2-M5, U-D11 feed-only): the feed is a
per-tenant setting. Feed 404/403 triggers one board-liveness probe
(``GET {host}/jobs``): board alive → :class:`FeedDisabledError`
(recorded ``disabled``, DOCUMENTED disposition — never an empty
board, never an HTML fallback in Wave 2); board dead →
:class:`InvalidTenantError`. A valid empty board is a well-formed
feed with ``items: []`` and no ``next_url`` (T2). Tenant identity is
pinned by host: ``feed_url``/``home_page_url`` and every item ``url``
must name the tenant host, so a wrong-host feed cannot index as
another employer's board (T1).

Rate posture (W2-M7): host-domain attribution (per-tenant careers
host; custom domains attribute to their own host domain), 0.5 rps
initial strict spacing, cadence class ``standard`` with the Track B
conditional cap of ≤3 polls/day declared for admission-side
enforcement. ``robots.txt`` on the verified tenant disallows only
``/app/``, ``/messages/``, ``/messenger/``, ``/facebook/tab/`` and
``/jobs/internal/`` for ``*`` (no crawl-delay) — ``/jobs.json`` is
allowed. GET-only route; no POST surface (W2-M8).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.feeds import (
    CADENCE_STANDARD,
    ChainWalk,
    FeedDisabledError,
    InvalidTenantError,
    classify_feed_status,
    fetch_feed_response,
    inert_html_text,
)
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "teamtailor"
CADENCE_CLASS = CADENCE_STANDARD
# Track B conditional cap (B4): Teamtailor ≤3 polls/day, enforced
# admission-side; declared here for the limiter contract (W2-M7).
MAX_POLLS_PER_DAY = 3
# Runaway guards: chains are page-bounded and the cursor-carried id
# set is item-bounded; exceeding either fails closed (incomplete).
MAX_PAGES = 200
MAX_ITEMS = 20_000

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")
_JOB_PATH = re.compile(r"/jobs/[1-9][0-9]*(?:-[a-z0-9][a-z0-9-]*)?")
_UUID = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)

# DEP-C-16 v1 declaration (frozen 10-field contract; W2-M9).
DEP_C_16: dict[str, str] = {
    "description_availability": "listing-inline",
    "description_format": "HTML (content_html, reduced to inert text HTML)",
    "detail_fetch_route": "none",
    "detail_budget_class": "zero (listing-inline; fetch_detail returns the listing posting)",
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; per-tenant careers "
        "host; strict spacing 0.5 rps initial; cadence standard with "
        "Track B conditional cap <=3 polls/day admission-side)"
    ),
    "extraction_state_mapping": (
        "all items enriched at listing; feed 404/403 + board alive -> "
        "disabled eligibility (run fails closed); board dead -> "
        "invalid_tenant; 429 -> rate-limited (run stops); 5xx/network "
        "-> transient; parse/schema drift -> permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (feed text as posted)",
    "description_stability": "sha256 of content_html (no per-item modified stamp)",
    "permission_basis": (
        "M23 class pending Track F acknowledgement "
        "(0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "chain-exhaustion proof (next_url to absence, visited-set "
        "cycle guard, identity reconciliation seen == unique + "
        "duplicates + rejected); FULL only on exhaustion"
    ),
}


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported Teamtailor careers URLs.

    Accepts ``https://{host}/jobs``, ``/jobs.json`` and posting URLs
    ``/jobs/{numericId}-{slug}`` on a ``*.teamtailor.com`` host or a
    custom careers domain. The host is the tenant key; identity is
    re-pinned against feed/item URLs at fetch time.
    """
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Teamtailor board URL") from exc
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or parts.netloc != host
        or parts.port is not None
        or parts.username is not None
        or parts.query
        or parts.fragment
        or not _HOST.fullmatch(host)
        or not (
            parts.path.rstrip("/") in ("", "/jobs", "/jobs.json")
            or _JOB_PATH.fullmatch(parts.path.rstrip("/"))
        )
    ):
        raise ValueError("Unsupported Teamtailor board URL")
    return Tenant(host, f"https://{host}")


@dataclass(frozen=True, slots=True, kw_only=True)
class TeamtailorPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


@dataclass(slots=True)
class _Cursor:
    """Chain-walk state carried between pages (opaque to ingestion)."""

    next_url: str
    visited: list[str]
    ids: list[str]
    seen: int
    duplicates: int
    rejected: int

    def encode(self) -> str:
        return json.dumps(
            {
                "next_url": self.next_url,
                "visited": self.visited,
                "ids": self.ids,
                "seen": self.seen,
                "duplicates": self.duplicates,
                "rejected": self.rejected,
            },
            separators=(",", ":"),
        )

    @staticmethod
    def decode(cursor: str) -> _Cursor:
        try:
            data = parse_json_bounded(cursor)
            return _Cursor(
                next_url=str(data["next_url"]),
                visited=[str(v) for v in data["visited"]],
                ids=[str(i) for i in data["ids"]],
                seen=int(data["seen"]),
                duplicates=int(data["duplicates"]),
                rejected=int(data["rejected"]),
            )
        except (ValueError, KeyError, TypeError, ConnectorParseError) as exc:
            raise ValueError("Invalid Teamtailor chain cursor") from exc


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _amount(value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        Decimal(str(value))
    except InvalidOperation:
        return None
    return str(value)


def _salary_raw(base_salary: object) -> str | None:
    """Compose salary_raw only with currency evidence (A7 honesty)."""
    if not isinstance(base_salary, dict):
        return None
    currency = _text(base_salary.get("currency"))
    if not currency or not re.fullmatch(r"[A-Za-z]{3}", currency):
        return None
    value = base_salary.get("value")
    low = high = None
    period = ""
    if isinstance(value, dict):
        low, high = _amount(value.get("minValue")), _amount(value.get("maxValue"))
        if low is None and high is None:
            low = high = _amount(value.get("value"))
        unit = (_text(value.get("unitText")) or "").casefold()
        period = unit if unit in {"year", "month", "week", "day", "hour"} else ""
    else:
        low = high = _amount(value)
    if low is None and high is None:
        return None
    if low is not None and high is not None and low != high:
        text = f"{currency.upper()} {low} - {high}"
    else:
        text = f"{currency.upper()} {low if low is not None else high}"
    return f"{text} {period}".strip()


def _location_raw(job_location: object) -> str | None:
    places: list[str] = []
    locations = job_location if isinstance(job_location, list) else [job_location]
    for location in locations:
        if not isinstance(location, dict):
            continue
        address = location.get("address")
        if not isinstance(address, dict):
            continue
        country = address.get("addressCountry")
        country_text = (
            _text(country.get("name")) if isinstance(country, dict) else _text(country)
        )
        parts = [
            part
            for part in (
                _text(address.get("addressLocality")),
                _text(address.get("addressRegion")),
                country_text,
            )
            if part
        ]
        if parts:
            places.append(", ".join(parts))
    return "; ".join(dict.fromkeys(places)) or None


def _employment_type_raw(value: object) -> str | None:
    if isinstance(value, list):
        joined = ", ".join(t for item in value if (t := _text(item)))
        return joined or None
    return _text(value)


def _validate_tenant_url(url: object, host: str, *, what: str) -> str:
    text = _text(url)
    if text is None:
        raise ConnectorParseError(f"Teamtailor feed missing {what}")
    try:
        parts = urlsplit(text)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError(f"Invalid Teamtailor {what}") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != host
        or parts.netloc != host
        or parts.port is not None
        or parts.username is not None
        or parts.fragment
        or "\\" in text
        or any(ord(c) <= 32 or ord(c) == 127 for c in text)
    ):
        raise ConnectorParseError(f"Teamtailor {what} does not name the tenant host")
    return text


class TeamtailorConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _host(self, tenant: Tenant) -> str:
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or tenant.entry_url != f"https://{tenant.tenant_key}"
            or not _HOST.fullmatch(tenant.tenant_key)
        ):
            raise ValueError("Teamtailor source and board do not match")
        return tenant.tenant_key

    async def _board_alive(self, host: str) -> bool:
        try:
            response = await fetch_feed_response(
                self.context, f"https://{host}/jobs", operation="teamtailor.board_probe"
            )
            status = response.status_code
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
        if status == 200:
            return True
        if status in (404, 410):
            return False
        raise ConnectorParseError(
            f"Teamtailor board liveness indeterminate on HTTP {status}"
        )

    async def _fetch_page(self, host: str, url: str) -> tuple[dict[str, Any], int]:
        try:
            response = await fetch_feed_response(
                self.context, url, operation="teamtailor.list"
            )
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status not in (403, 404):
                raise
            eligibility = classify_feed_status(
                status, board_alive=await self._board_alive(host)
            )
            if eligibility.value == "disabled":
                raise FeedDisabledError(
                    "Teamtailor feed disabled for this tenant (board alive); "
                    "recorded disabled, never an empty board"
                ) from exc
            raise InvalidTenantError(
                "Teamtailor tenant does not resolve to a live board"
            ) from exc
        if response.status_code in (403, 404):
            eligibility = classify_feed_status(
                response.status_code, board_alive=await self._board_alive(host)
            )
            if eligibility.value == "disabled":
                raise FeedDisabledError(
                    "Teamtailor feed disabled for this tenant (board alive); "
                    "recorded disabled, never an empty board"
                )
            raise InvalidTenantError(
                "Teamtailor tenant does not resolve to a live board"
            )
        response.raise_for_status()
        payload = parse_json_bounded(response.content)
        if not isinstance(payload, dict):
            raise ConnectorParseError("Teamtailor feed root is not an object")
        return payload, response.status_code

    def _posting(
        self, item: object, host: str, feed_title: str | None
    ) -> TeamtailorPosting:
        if not isinstance(item, dict):
            raise ConnectorParseError("Teamtailor feed item is not an object")
        external_id = _text(item.get("id"))
        title = _text(item.get("title"))
        content_html = item.get("content_html")
        jobposting = item.get("_jobposting")
        if (
            external_id is None
            or not _UUID.fullmatch(external_id)
            or title is None
            or not isinstance(content_html, str)
            or not isinstance(jobposting, dict)
        ):
            raise ConnectorParseError("Teamtailor feed item missing contract fields")
        source_url = _validate_tenant_url(item.get("url"), host, what="item url")
        if not _JOB_PATH.fullmatch(urlsplit(source_url).path.rstrip("/")):
            raise ConnectorParseError("Teamtailor item url is not a job page")
        jp_title = _text(jobposting.get("title"))
        if jp_title is None:
            raise ConnectorParseError("Teamtailor _jobposting missing title")
        org = jobposting.get("hiringOrganization")
        company = _text(org.get("name")) if isinstance(org, dict) else None
        remote_raw = (
            "remote"
            if _text(jobposting.get("jobLocationType")) == "TELECOMMUTE"
            else None
        )
        raw_jobposting = {
            key: value for key, value in jobposting.items() if key != "description"
        }
        raw: dict[str, object] = {
            "id": external_id,
            "url": source_url,
            "date_published": _text(item.get("date_published")),
            "_jobposting": raw_jobposting,
            "content_sha256": hashlib.sha256(content_html.encode("utf-8")).hexdigest(),
        }
        return TeamtailorPosting(
            external_id=external_id,
            title=title,
            source_url=source_url,
            apply_urls=(source_url,),
            description_html=inert_html_text(content_html),
            location_raw=_location_raw(jobposting.get("jobLocation")),
            salary_raw=_salary_raw(jobposting.get("baseSalary")),
            posted_at_raw=_text(jobposting.get("datePosted"))
            or _text(item.get("date_published")),
            raw=raw,
            company_raw=company or feed_title or host,
            employment_type_raw=_employment_type_raw(jobposting.get("employmentType")),
            remote_raw=remote_raw,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        if cursor is None:
            state = _Cursor(
                next_url=f"https://{host}/jobs.json",
                visited=[],
                ids=[],
                seen=0,
                duplicates=0,
                rejected=0,
            )
        else:
            state = _Cursor.decode(cursor)
            _validate_tenant_url(state.next_url, host, what="chain next_url")
        walk = ChainWalk(max_pages=MAX_PAGES, visited=set(state.visited))
        walk.pages = len(state.visited)
        walk.items_seen = state.seen
        walk.duplicates = state.duplicates
        walk.rejected = state.rejected
        known: dict[str, TeamtailorPosting] = {}
        url = state.next_url
        walk.visit(url)
        payload, status = await self._fetch_page(host, url)
        if "feed_url" in payload:
            _validate_tenant_url(payload.get("feed_url"), host, what="feed_url")
        if "home_page_url" in payload:
            _validate_tenant_url(payload.get("home_page_url"), host, what="home_page_url")
        items = payload.get("items")
        if not isinstance(items, list):
            raise ConnectorParseError("Teamtailor feed missing items list")
        feed_title = _text(payload.get("title"))
        page_postings: list[TeamtailorPosting] = []
        duplicates = 0
        # Cursor ids carry "uuid|content-hash16" so a conflicting
        # duplicate (same id, different content) fails closed across
        # pages, not just within one page.
        seen_hashes: dict[str, str] = {}
        for entry in state.ids:
            seen_id, _, seen_hash = entry.partition("|")
            seen_hashes[seen_id] = seen_hash
        for item in items:
            posting = self._posting(item, host, feed_title)
            content_hash = str(posting.raw["content_sha256"])[:16]
            previous_hash = seen_hashes.get(posting.external_id)
            if previous_hash is not None:
                if previous_hash != content_hash:
                    raise ConnectorParseError(
                        "Conflicting duplicate Teamtailor feed item"
                    )
                duplicates += 1
                continue
            if len(seen_hashes) >= MAX_ITEMS:
                raise ConnectorParseError("Teamtailor feed exceeds item bound")
            seen_hashes[posting.external_id] = content_hash
            known[posting.external_id] = posting
            page_postings.append(posting)
        seen_ids = set(seen_hashes)
        walk.observe(items=len(items), duplicates=duplicates, rejected=0)
        next_url = payload.get("next_url")
        if next_url is None:
            walk.exhaust()
            total = walk.reconcile(len(seen_ids))
            return ListingPage(
                tuple(page_postings),
                is_last=True,
                total_expected=total,
                http_status=status,
            )
        next_text = _validate_tenant_url(next_url, host, what="next_url")
        state = _Cursor(
            next_url=next_text,
            visited=sorted(walk.visited or set()),
            ids=sorted(f"{i}|{h}" for i, h in seen_hashes.items()),
            seen=walk.items_seen,
            duplicates=walk.duplicates,
            rejected=walk.rejected,
        )
        return ListingPage(
            tuple(page_postings),
            next_cursor=state.encode(),
            is_last=False,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> TeamtailorPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, TeamtailorPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not _UUID.fullmatch(posting.external_id)
        ):
            raise ValueError("Teamtailor detail requires a post belonging to this source")
        return posting  # listing-inline: the feed already carries full detail
