"""Public Workable widget API. Network access is restricted to the fixed API origin.

Protocol evidence (verified 2026-12-07): Workable's help centre documents the
public, unauthenticated endpoint
``GET https://www.workable.com/api/accounts/{subdomain}?details=true`` for
building a careers page from published jobs; it redirects to
``https://apply.workable.com/api/v1/widget/accounts/{subdomain}?details=true``,
which this connector calls directly. The response is one JSON object
``{"name", "description", "jobs": [...]}`` enumerating every published job in a
single response — there is no pagination parameter and no total field, so
completeness is FULL with ``total_expected`` set to the number of distinct
jobs parsed. ``details=true`` adds each job's ``description`` to the same
response, so ``fetch_detail`` needs no second request.

Live-shape notes (public accounts read 2026-12-07): each job carries
``title``, ``shortcode``, ``code``, ``employment_type``, ``telecommuting``
(bool), ``department``, ``url``, ``shortlink``, ``application_url``,
``published_on``/``created_at`` (date-only strings), top-level
``country``/``city``/``state``, ``education``, ``experience``, ``function``,
``industry``, ``locations`` (list of ``{country, countryCode, city, region,
hidden}``) and ``description``. A job open in several places may appear as
one row per location with the same ``shortcode``; rows are merged by
shortcode. ``telecommuting=false`` means only "not remote" (hybrid jobs also
read false), so it maps to ``remote_raw=None``, never to onsite. The widget
payload has no salary field and no updated-at field. An unknown account
answers HTTP 404 with a plain-text body. No authentication is required; the
authenticated SPI v3 API is a different surface and is not used. Workable
publishes no rate limit for the widget endpoint; the host is Cloudflare-fronted
and answers HTTP 429 after short bursts, which ``ConnectorContext`` already
classifies and retries with ``Retry-After`` handling.

The task-spec shape (``location`` dict, ``remote`` bool) is also accepted as a
fallback when the live fields are absent; ``raw`` always keeps the verbatim
job object.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any, Literal, overload
from urllib.parse import urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "workable"
API = "https://apply.workable.com/api/v1/widget/accounts"
_SUBDOMAIN_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SUBDOMAIN = re.compile(_SUBDOMAIN_PATTERN)
_SHORTCODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_BOARD = re.compile(
    rf"https://apply\.workable\.com/(?P<token>{_SUBDOMAIN_PATTERN})"
    rf"(?:/j/(?P<shortcode>[A-Za-z0-9][A-Za-z0-9_-]{{0,63}}))?/?"
)
_LEGACY_BOARD = re.compile(
    rf"https://(?P<token>{_SUBDOMAIN_PATTERN})\.workable\.com"
    rf"(?:/j/(?P<shortcode>[A-Za-z0-9][A-Za-z0-9_-]{{0,63}}))?/?"
)
_RESERVED = {"api", "apply", "j", "jobs", "www"}


def discover_account(url: str) -> Tenant:
    """Canonical identity for supported hosted board and job-post URLs."""
    match = _BOARD.fullmatch(url) or _LEGACY_BOARD.fullmatch(url)
    if not match or match["token"] in _RESERVED:
        raise ValueError("Unsupported Workable board URL")
    token = match["token"]
    return Tenant(token, f"https://apply.workable.com/{token}")


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkablePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Workable text field")
    return value.strip() or None


@overload
def _url(value: object, *, required: Literal[True]) -> str: ...


@overload
def _url(value: object, *, required: Literal[False]) -> str | None: ...


def _url(value: object, *, required: bool) -> str | None:
    url = _text(value)
    if not url:
        if required:
            raise ConnectorParseError("Missing Workable job URL")
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Workable job URL") from exc
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid Workable job URL")
    return url


def _remote_raw(job: dict[str, Any]) -> str | None:
    flag: bool | None = None
    for key in ("telecommuting", "remote"):
        value = job.get(key)
        if value is None:
            continue
        if type(value) is not bool:
            raise ConnectorParseError("Invalid Workable remote flag")
        if flag is None:
            flag = value
    # False means only "not remote" (hybrid also reads false); never infer onsite.
    return "remote" if flag else None


def _compose(city: object, region: object, country: object) -> str | None:
    parts = [part for part in (_text(city), _text(region), _text(country)) if part]
    return ", ".join(parts) or None


def _location_raw(job: dict[str, Any]) -> str | None:
    locations = job.get("locations")
    if locations is not None:
        if not isinstance(locations, list) or not all(isinstance(item, dict) for item in locations):
            raise ConnectorParseError("Invalid Workable locations")
        visible: list[str] = []
        country_only: str | None = None
        for item in locations:
            hidden = item.get("hidden")
            if hidden is not None and type(hidden) is not bool:
                raise ConnectorParseError("Invalid Workable location visibility")
            composed = _compose(item.get("city"), item.get("region"), item.get("country"))
            if hidden:
                # A hidden place is not shown on the careers page; its country
                # still names the job's market (e.g. remote-EMEA roles).
                country_only = country_only or _text(item.get("country"))
            elif composed and composed not in visible:
                visible.append(composed)
        if visible:
            return "; ".join(visible)
        if country_only:
            return country_only
    location = job.get("location")
    if location is not None:
        if not isinstance(location, dict):
            raise ConnectorParseError("Invalid Workable location")
        composed = _compose(
            location.get("city"),
            location.get("region", location.get("state")),
            location.get("country"),
        )
        if composed:
            return composed
    return _compose(job.get("city"), job.get("state"), job.get("country"))


class WorkableConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _account(self, tenant: Tenant) -> str:
        token = discover_account(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or token != tenant.tenant_key
            or not _SUBDOMAIN.fullmatch(token)
        ):
            raise ValueError("Workable source and account do not match")
        return token

    def _posting(self, job: dict[str, Any], account: str, company: str | None) -> WorkablePosting:
        shortcode = _text(job.get("shortcode"))
        title = _text(job.get("title"))
        if not shortcode or not _SHORTCODE.fullmatch(shortcode) or not title:
            raise ConnectorParseError("Invalid Workable shortcode or title")
        description = job.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid Workable description")
        apply_url = _url(job.get("application_url"), required=False)
        return WorkablePosting(
            external_id=shortcode,
            title=title,
            source_url=_url(job.get("url"), required=True),
            apply_urls=(apply_url,) if apply_url else (),
            # details=true carries the description in the listing itself;
            # kept verbatim (Workable serves markdown/HTML text here).
            description_html=description or "",
            location_raw=_location_raw(job),
            posted_at_raw=_text(job.get("published_on")) or _text(job.get("created_at")),
            company_raw=company,
            employment_type_raw=_text(job.get("employment_type")),
            remote_raw=_remote_raw(job),
            raw=job,
            tenant_key=account,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        account = self._account(tenant)
        if cursor is not None:
            raise ValueError("Workable widget listings have no cursor")
        response = await self.context.get(
            f"{API}/{account}?details=true", operation="workable.list", public_read=True
        )
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Workable JSON object")
        jobs = data.get("jobs")
        if not isinstance(jobs, list):
            raise ConnectorParseError("Missing Workable jobs list")
        company = _text(data.get("name"))
        postings: dict[str, WorkablePosting] = {}
        for job in jobs:
            if not isinstance(job, dict):
                raise ConnectorParseError("Invalid Workable job")
            posting = self._posting(job, account, company)
            previous = postings.get(posting.external_id)
            if previous is None:
                postings[posting.external_id] = posting
                continue
            # One row per location: same shortcode/title/text, one place each.
            # Merge the places; any other disagreement is a malformed listing.
            core = (
                "title",
                "source_url",
                "apply_urls",
                "description_html",
                "posted_at_raw",
                "employment_type_raw",
                "remote_raw",
            )
            if any(getattr(previous, field) != getattr(posting, field) for field in core):
                raise ConnectorParseError("Conflicting duplicate Workable shortcode")
            places = [place for place in (previous.location_raw, posting.location_raw) if place]
            merged = "; ".join(dict.fromkeys("; ".join(places).split("; "))) or None
            # raw keeps the first row verbatim; merged places live in location_raw.
            postings[posting.external_id] = replace(previous, location_raw=merged)
        result = tuple(postings.values())
        return ListingPage(
            result,
            is_last=True,
            total_expected=len(result),
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> WorkablePosting:
        account = self._account(tenant)
        if (
            not isinstance(posting, WorkablePosting)
            or posting.tenant_key != account
            or posting.source_id != self.context.config.source_id
            or not _SHORTCODE.fullmatch(posting.external_id)
        ):
            raise ValueError("Workable detail requires a post belonging to this source")
        # The listing is fetched with details=true, so it already carries the
        # full description; the widget has no richer per-job public payload.
        return posting
