"""Public Rippling board JSON. Network access is restricted to the API origin.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/rippling.md``): the undocumented
board endpoints ``GET https://api.rippling.com/platform/api/ats/v2/board/
{slug}/jobs?groupJobsByLocation=true&page={n}&pageSize={m}`` and
``GET https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs/{id}``
answer keyless JSON. ``groupJobsByLocation=true`` is load-bearing: without
it the listing repeats one row per location with duplicate ids. The v2
listing carries the completeness oracle ``totalItems``/``totalPages``;
completeness is FULL only when the distinct ids collected across pages
reconcile with ``totalItems``, a mid-run change of ``totalItems`` or an
early empty page raises :class:`ConnectorParseError`, and an incomplete
listing can therefore never close jobs.

Live-shape notes (rippling board read 2026-12-07): each list item carries
``id`` (UUID), ``name`` (may carry trailing spaces), ``url``
(``https://ats.rippling.com/{slug}/jobs/{id}``), ``department``
(``{name, displayName}``), ``locations`` (structured city/state/country
plus ``workplaceType`` ON_SITE/HYBRID/REMOTE per location) and
``language``. The list carries no description, salary, employment type or
posted date. The v1 detail adds ``description`` (HTML blocks keyed
``company``, ``role``, …), ``employmentType``, ``createdOn`` (ISO with
offset), ``payRangeDetails`` (structured ranges, often empty),
``companyName`` and ``uuid``. Salary stays null unless ``payRangeDetails``
is non-empty; remote derives only from the structured ``workplaceType``
values, never from their absence. There is no updated-at field. The board
slug is case-sensitive (a wrong-case slug 404s like an unknown board,
INFERRED), so discovery preserves case and rejects unsafe shapes. Rippling
publishes no rate limit for board endpoints; ``ConnectorContext`` already
classifies HTTP 429 and honours ``Retry-After``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from typing import Any, Literal, overload
from urllib.parse import urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "rippling"
API = "https://api.rippling.com/platform/api/ats"
PAGE_SIZE = 100
MAX_PAGES = 1000
_SLUG_PATTERN = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_JOB_ID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_BOARD = re.compile(
    rf"https://ats\.rippling\.com/(?P<token>{_SLUG_PATTERN})/jobs"
    rf"(?:/(?P<job_id>[0-9a-fA-F-]{{36}}))?/?"
)
_CURSOR = re.compile(r"[0-9]{1,6}")
_WORKPLACE = {"ON_SITE": "onsite", "HYBRID": "hybrid", "REMOTE": "remote"}


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported hosted board and job-post URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Rippling board URL")
    token = match["token"]
    return Tenant(token, f"https://ats.rippling.com/{token}/jobs")


@dataclass(frozen=True, slots=True, kw_only=True)
class RipplingPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Rippling text field")
    return value.strip() or None


@overload
def _url(value: object, *, required: Literal[True]) -> str: ...


@overload
def _url(value: object, *, required: Literal[False]) -> str | None: ...


def _url(value: object, *, required: bool) -> str | None:
    url = _text(value)
    if not url:
        if required:
            raise ConnectorParseError("Missing Rippling job URL")
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Rippling job URL") from exc
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid Rippling job URL")
    return url


def _job_id(value: object) -> str:
    text = _text(value)
    if not text or not _JOB_ID.fullmatch(text):
        raise ConnectorParseError("Invalid Rippling job id")
    return text


def _count(value: object, field: str) -> int:
    if type(value) is not int or value < 0:
        raise ConnectorParseError(f"Invalid Rippling {field}")
    return value


def _locations(job: dict[str, Any]) -> list[dict[str, Any]]:
    locations = job.get("locations")
    if locations is None:
        return []
    if not isinstance(locations, list) or not all(
        isinstance(item, dict) for item in locations
    ):
        raise ConnectorParseError("Invalid Rippling locations")
    return locations


def _location_raw(job: dict[str, Any]) -> str | None:
    places: list[str] = []
    for item in _locations(job):
        composed = ", ".join(
            part
            for part in (
                _text(item.get("city")),
                _text(item.get("state")),
                _text(item.get("country")),
            )
            if part
        ) or _text(item.get("name"))
        if composed and composed not in places:
            places.append(composed)
    return "; ".join(places) or None


def _remote_raw(job: dict[str, Any]) -> str | None:
    kinds: list[str] = []
    for item in _locations(job):
        value = item.get("workplaceType")
        if value is None:
            continue
        if not isinstance(value, str) or value not in _WORKPLACE:
            raise ConnectorParseError("Invalid Rippling workplaceType")
        mapped = _WORKPLACE[value]
        if mapped not in kinds:
            kinds.append(mapped)
    if not kinds:
        return None
    if kinds == ["remote"]:
        return "remote"
    if kinds == ["onsite"]:
        return "onsite"
    # Any mix, or an explicit hybrid location: the posting is not purely
    # remote or onsite; per-location values stay verbatim in raw.
    return "hybrid"


def _raw_digest(raw: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _salary_raw(detail: dict[str, Any]) -> str | None:
    ranges = detail.get("payRangeDetails")
    if ranges is None:
        return None
    if not isinstance(ranges, list):
        raise ConnectorParseError("Invalid Rippling payRangeDetails")
    parts: list[str] = []
    for entry in ranges:
        if not isinstance(entry, dict):
            raise ConnectorParseError("Invalid Rippling pay range")
        start, end = entry.get("rangeStart"), entry.get("rangeEnd")
        for bound in (start, end):
            if bound is not None and (
                isinstance(bound, bool) or not isinstance(bound, (int, float))
            ):
                raise ConnectorParseError("Invalid Rippling pay range bound")
        if start is None and end is None:
            continue
        currency = _text(entry.get("currency")) or ""
        frequency = _text(entry.get("frequency")) or ""
        span = "-".join(
            f"{bound:g}" if isinstance(bound, float) else str(bound)
            for bound in (start, end)
            if bound is not None
        )
        parts.append(" ".join(piece for piece in (currency, span, frequency) if piece))
    return "; ".join(parts) or None


def _employment_type(detail: dict[str, Any]) -> str | None:
    value = detail.get("employmentType")
    if isinstance(value, dict):
        return _text(value.get("name"))
    return _text(value)


def _description(detail: dict[str, Any]) -> str:
    description = detail.get("description")
    if not isinstance(description, dict) or not description:
        raise ConnectorParseError("Missing Rippling description")
    blocks: list[str] = []
    for value in description.values():
        if not isinstance(value, str):
            raise ConnectorParseError("Invalid Rippling description block")
        if value.strip():
            blocks.append(value)
    if not blocks:
        raise ConnectorParseError("Missing Rippling description")
    return "\n".join(blocks)


class RipplingConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._seen: dict[str, str] = {}
        self._total: int | None = None

    def _board(self, tenant: Tenant) -> str:
        token = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or token != tenant.tenant_key
            or not _SLUG.fullmatch(token)
        ):
            raise ValueError("Rippling source and board do not match")
        return token

    def _posting(self, job: dict[str, Any], slug: str) -> RipplingPosting:
        job_id = _job_id(job.get("id"))
        title = _text(job.get("name"))
        if not title:
            raise ConnectorParseError("Missing Rippling job title")
        url = _url(job.get("url"), required=True)
        parts = urlsplit(url)
        if parts.hostname != "ats.rippling.com" or parts.path != f"/{slug}/jobs/{job_id}":
            raise ConnectorParseError("Rippling job URL does not name this posting")
        return RipplingPosting(
            external_id=job_id,
            title=title,
            source_url=url,
            apply_urls=(url,),
            description_html="",
            location_raw=_location_raw(job),
            posted_at_raw=None,
            company_raw=None,
            employment_type_raw=None,
            remote_raw=_remote_raw(job),
            raw=job,
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._board(tenant)
        if cursor is None:
            page = 0
        elif _CURSOR.fullmatch(cursor):
            page = int(cursor)
        else:
            raise ValueError("Invalid Rippling pagination cursor")
        if page > MAX_PAGES:
            raise ValueError("Invalid Rippling pagination cursor")
        if page == 0:
            self._seen = {}
            self._total = None
        response = await self.context.get(
            f"{API}/v2/board/{slug}/jobs?groupJobsByLocation=true"
            f"&page={page}&pageSize={PAGE_SIZE}",
            operation="rippling.list",
            public_read=True,
        )
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Rippling JSON object")
        items = data.get("items")
        if not isinstance(items, list):
            raise ConnectorParseError("Missing Rippling items list")
        total = _count(data.get("totalItems"), "totalItems")
        if _count(data.get("page"), "page") != page:
            raise ConnectorParseError("Rippling page echo mismatch")
        if self._total is None:
            self._total = total
        elif total != self._total:
            # The oracle moved mid-run: the collected set cannot be proven
            # whole, so the run is incomplete and closes nothing.
            raise ConnectorParseError("Rippling totalItems changed mid-run")
        postings: list[RipplingPosting] = []
        for job in items:
            if not isinstance(job, dict):
                raise ConnectorParseError("Invalid Rippling job")
            posting = self._posting(job, slug)
            digest = _raw_digest(posting.raw)
            previous = self._seen.get(posting.external_id)
            if previous is not None:
                if previous != digest:
                    raise ConnectorParseError("Conflicting duplicate Rippling posting")
                continue
            self._seen[posting.external_id] = digest
            postings.append(posting)
        if len(self._seen) > total:
            raise ConnectorParseError("Rippling totalItems does not reconcile")
        is_last = len(self._seen) == total
        if not items and not is_last:
            raise ConnectorParseError("Rippling listing ended before totalItems")
        if page == MAX_PAGES and not is_last:
            raise ConnectorParseError("Rippling pagination runaway guard tripped")
        return ListingPage(
            tuple(postings),
            next_cursor=None if is_last else str(page + 1),
            is_last=is_last,
            total_expected=total if is_last else None,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> RipplingPosting:
        slug = self._board(tenant)
        if (
            not isinstance(posting, RipplingPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("Rippling detail requires a posting belonging to this source")
        response = await self.context.get(
            f"{API}/v1/board/{slug}/jobs/{posting.external_id}",
            operation="rippling.detail",
            public_read=True,
        )
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Rippling JSON object")
        if _job_id(data.get("uuid")) != posting.external_id:
            raise ConnectorParseError("Rippling detail ID mismatch")
        return replace(
            posting,
            title=_text(data.get("name")) or posting.title,
            description_html=_description(data),
            salary_raw=_salary_raw(data),
            posted_at_raw=_text(data.get("createdOn")),
            company_raw=_text(data.get("companyName")),
            employment_type_raw=_employment_type(data),
            raw={**posting.raw, "detail": data},
        )
