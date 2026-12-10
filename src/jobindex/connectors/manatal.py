"""Public Manatal Career Page API. Network access is restricted to the fixed API origin.

Protocol evidence (verified 2026-12-07): Manatal's Career Page Public API
(developers.manatal.com changelog: "Release of the Career Page Public API";
support.manatal.com "Advanced Career Page Integration": the API lists
published jobs and retrieves job details) serves
``GET https://api.manatal.com/open/v3/career-page/{client_slug}/jobs/``
without authentication. A live read of Manatal's own board
(``careers-page.com/manatal``) on 2026-12-07 returned the DRF envelope
``{"count", "next", "previous", "results"}`` with 10 results per page and
``next`` URLs on ``core.api.manatal.com`` carrying ``?page=N``; this
connector never fetches a ``next`` URL verbatim — it validates the URL
against the two Manatal API origins and the tenant's own jobs path,
extracts the page number, and rebuilds the request on
``api.manatal.com``. Completeness is FULL: pagination runs until
``next`` is null and ``total_expected`` carries the envelope ``count``
for reconciliation by generic ingestion (C-4).

Live job shape (2026-12-07): ``id`` (int), ``hash`` (short alnum code),
``organization_name``, ``position_name``, ``description`` (markdown
text), ``country``/``state``/``city``/``address``/``zipcode``,
``location_display``, ``is_salary_visible`` (bool), ``is_remote``
(bool|null), ``contract_details`` (e.g. ``"full_time"``) and
``is_pinned_in_career_page``. The career serializer carries no posted or
updated dates and no salary amounts, so those raw fields stay ``None``;
``raw`` keeps the verbatim job object for normalization fallback.
``GET .../jobs/{id}/`` returns the same job object (verified live);
listings already include ``description``, so ``fetch_detail`` only calls
it when the listing description is empty. The public job page is
``https://www.careers-page.com/{client_slug}/job/{hash}`` (observed in
live descriptions), which hosts the application form, so it is both the
source and apply URL. ``is_remote=false`` is not read as onsite (only
``true`` asserts remote); ``organization_name`` is the job's Manatal
organization (client org for agencies, department-like for direct
employers) and maps to ``company_raw`` verbatim.

Auth/rate limits: the career-page endpoints need no credentials (the
authenticated core Open API with ``Authorization: Token`` on Enterprise
Plus is a different surface and is not used). Manatal publishes no rate
limit for the career-page API; the core API guidance is 100 requests
per minute. ``ConnectorContext`` rate limiting, retries and 429
``Retry-After`` handling apply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "manatal"
API = "https://api.manatal.com/open/v3/career-page"
_NEXT_HOSTS = {"api.manatal.com", "core.api.manatal.com"}
_SLUG_PATTERN = r"[a-z0-9][a-z0-9_-]{0,127}"
_SLUG = re.compile(_SLUG_PATTERN)
_HASH = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{2,63}")
_BOARD = re.compile(
    rf"https://(?:www\.)?careers-page\.com/(?P<token>{_SLUG_PATTERN})"
    rf"(?:/job/(?P<hash>[A-Za-z0-9][A-Za-z0-9_-]{{2,63}}))?/?"
)
_SUBDOMAIN_BOARD = re.compile(
    rf"https://(?P<token>{_SLUG_PATTERN})\.careers-page\.com"
    rf"(?:/jobs/[0-9a-fA-F-]{{36}})?/?"
)
_RESERVED = {"api", "job", "jobs", "www"}


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported hosted career-page and job URLs."""
    match = _BOARD.fullmatch(url) or _SUBDOMAIN_BOARD.fullmatch(url)
    if not match or match["token"] in _RESERVED:
        raise ValueError("Unsupported Manatal career page URL")
    token = match["token"]
    return Tenant(token, f"https://www.careers-page.com/{token}")


@dataclass(frozen=True, slots=True, kw_only=True)
class ManatalPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    job_hash: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Manatal text field")
    return value.strip() or None


def _location_raw(job: dict[str, Any]) -> str | None:
    display = _text(job.get("location_display"))
    if display:
        return display
    parts = [
        part
        for part in (_text(job.get("city")), _text(job.get("state")), _text(job.get("country")))
        if part
    ]
    return ", ".join(parts) or None


def _remote_raw(job: dict[str, Any]) -> str | None:
    value = job.get("is_remote")
    if value is None:
        return None
    if type(value) is not bool:
        raise ConnectorParseError("Invalid Manatal remote flag")
    # False asserts only "not remote"; hybrid roles also read false.
    return "remote" if value else None


def _next_page(value: object, org: str, current: int) -> int | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise ConnectorParseError("Invalid Manatal pagination link")
    try:
        parts = urlsplit(value)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Manatal pagination link") from exc
    if (
        parts.scheme != "https"
        or parts.hostname not in _NEXT_HOSTS
        or parts.username is not None
        or parts.path != f"/open/v3/career-page/{org}/jobs/"
        or parts.fragment
    ):
        raise ConnectorParseError("Manatal pagination link left the API origin")
    pages = parse_qs(parts.query).get("page", [])
    if len(pages) != 1 or not re.fullmatch(r"[1-9][0-9]*", pages[0]):
        raise ConnectorParseError("Invalid Manatal pagination page")
    page = int(pages[0])
    if page <= current:
        raise ConnectorParseError("Manatal pagination did not advance")
    return page


class ManatalConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _org(self, tenant: Tenant) -> str:
        token = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or token != tenant.tenant_key
            or not _SLUG.fullmatch(token)
        ):
            raise ValueError("Manatal source and career page do not match")
        return token

    async def _read(self, url: str, operation: str) -> tuple[dict[str, Any], int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Manatal JSON object")
        return data, response.status_code

    def _posting(self, job: dict[str, Any], org: str) -> ManatalPosting:
        job_id = job.get("id")
        title = _text(job.get("position_name"))
        job_hash = _text(job.get("hash"))
        if type(job_id) is not int or job_id <= 0 or not title:
            raise ConnectorParseError("Invalid Manatal job ID or title")
        if not job_hash or not _HASH.fullmatch(job_hash):
            raise ConnectorParseError("Invalid Manatal job hash")
        description = job.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid Manatal description")
        job_url = f"https://www.careers-page.com/{org}/job/{job_hash}"
        return ManatalPosting(
            external_id=str(job_id),
            title=title,
            source_url=job_url,
            apply_urls=(job_url,),
            # Career listings carry the full markdown description verbatim.
            description_html=description or "",
            location_raw=_location_raw(job),
            company_raw=_text(job.get("organization_name")),
            employment_type_raw=_text(job.get("contract_details")),
            remote_raw=_remote_raw(job),
            raw=job,
            tenant_key=org,
            source_id=self.context.config.source_id,
            job_hash=job_hash,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        org = self._org(tenant)
        if cursor is None:
            page = 1
        elif re.fullmatch(r"[1-9][0-9]*", cursor):
            page = int(cursor)
        else:
            raise ValueError("Manatal cursor must be a page number")
        url = f"{API}/{org}/jobs/" if page == 1 else f"{API}/{org}/jobs/?page={page}"
        data, status = await self._read(url, "manatal.list")
        count, results = data.get("count"), data.get("results")
        if type(count) is not int or count < 0 or not isinstance(results, list):
            raise ConnectorParseError("Missing Manatal listing count or results")
        previous = data.get("previous")
        if previous is not None and not isinstance(previous, str):
            raise ConnectorParseError("Invalid Manatal pagination link")
        next_page = _next_page(data.get("next"), org, page)
        if len(results) > count or (count == 0 and (results or next_page is not None)):
            raise ConnectorParseError("Manatal listing count does not reconcile")
        if next_page is not None and not results:
            raise ConnectorParseError("Manatal pagination advanced past an empty page")
        postings: dict[str, ManatalPosting] = {}
        for job in results:
            if not isinstance(job, dict):
                raise ConnectorParseError("Invalid Manatal job")
            posting = self._posting(job, org)
            if posting.external_id in postings:
                raise ConnectorParseError("Duplicate Manatal job ID in page")
            postings[posting.external_id] = posting
        return ListingPage(
            tuple(postings.values()),
            next_cursor=str(next_page) if next_page is not None else None,
            is_last=next_page is None,
            total_expected=count,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> ManatalPosting:
        org = self._org(tenant)
        if (
            not isinstance(posting, ManatalPosting)
            or posting.tenant_key != org
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(r"[1-9][0-9]*", posting.external_id)
        ):
            raise ValueError("Manatal detail requires a post belonging to this source")
        if posting.description_html:
            # Listings already carry the full description; the detail
            # endpoint returns the same job object (verified live).
            return posting
        data, _ = await self._read(f"{API}/{org}/jobs/{posting.external_id}/", "manatal.detail")
        if type(data.get("id")) is not int or str(data["id"]) != posting.external_id:
            raise ConnectorParseError("Manatal detail ID mismatch")
        return self._posting(data, org)
