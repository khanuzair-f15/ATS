"""Public BambooHR careers JSON. Network access is restricted to the tenant host.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/bamboohr.md``): the undocumented
careers-site endpoints ``GET https://{slug}.bamboohr.com/careers/list`` and
``GET https://{slug}.bamboohr.com/careers/{id}/detail`` answer keyless JSON.
The listing is one object ``{"meta": {"totalCount": N}, "result": [...]}``
enumerating the whole board in a single response; completeness is FULL only
when ``meta.totalCount`` equals the number of distinct job ids, and any
mismatch raises :class:`ConnectorParseError` so an incomplete listing can
never close jobs. An unknown slug 302-redirects to the marketing site
(INFERRED, third-party measured); ``public_read`` returns 3xx unfollowed, so
a redirect is classified here as an invalid tenant, never as an empty board.

Live-shape notes (flyio tenant read 2026-12-07): each list row carries
``id`` (tenant-local numeric string), ``jobOpeningName``, ``departmentId`` /
``departmentLabel``, ``employmentStatusLabel`` (a worker class such as
"US Employee", not a full/part-time enum, so it is kept in ``raw`` only),
``employmentType`` (often null), ``location`` / ``atsLocation`` (frequently
all-null in the list), ``isRemote`` (usually null) and ``locationType``.
The list carries no description, salary or posted date. The detail payload
``{"meta": {}, "result": {"jobOpening": {...}, "formFields": [...]}}`` adds
``description`` (HTML, required), ``jobOpeningShareUrl`` (the verbatim
apply/source URL) and more reliable location fields; ``datePosted`` is
INFERRED (third-party measured) and consumed only when present.
``isRemote=false``/absent means only "not marked remote", so it maps to
``remote_raw=None``, never to onsite. The payload has no company name and
no updated-at field. BambooHR publishes no rate limit for these endpoints
(official API throttling is HTTP 429 + ``Retry-After``, DOCUMENTED), which
``ConnectorContext`` already classifies and retries.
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

PLATFORM = "bamboohr"
_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_JOB_ID = re.compile(r"[0-9]{1,19}")
_BOARD = re.compile(
    rf"https://(?P<token>{_SLUG_PATTERN})\.bamboohr\.com/careers"
    rf"(?:/(?P<job_id>[0-9]{{1,19}}))?/?"
)
_RESERVED = {"api", "www"}


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported hosted board and job-post URLs."""
    match = _BOARD.fullmatch(url)
    if not match or match["token"] in _RESERVED:
        raise ValueError("Unsupported BambooHR board URL")
    token = match["token"]
    return Tenant(token, f"https://{token}.bamboohr.com/careers")


@dataclass(frozen=True, slots=True, kw_only=True)
class BambooHRPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected BambooHR text field")
    return value.strip() or None


@overload
def _url(value: object, *, required: Literal[True]) -> str: ...


@overload
def _url(value: object, *, required: Literal[False]) -> str | None: ...


def _url(value: object, *, required: bool) -> str | None:
    url = _text(value)
    if not url:
        if required:
            raise ConnectorParseError("Missing BambooHR job URL")
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid BambooHR job URL") from exc
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid BambooHR job URL")
    return url


def _job_id(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ConnectorParseError("Invalid BambooHR job id")
    text = str(value).strip()
    if not _JOB_ID.fullmatch(text):
        raise ConnectorParseError("Invalid BambooHR job id")
    return text


def _remote_raw(job: dict[str, Any]) -> str | None:
    value = job.get("isRemote")
    if value is None:
        return None
    if type(value) is not bool:
        raise ConnectorParseError("Invalid BambooHR remote flag")
    # False means only "not marked remote"; never infer onsite.
    return "remote" if value else None


def _compose(*values: object) -> str | None:
    parts = [part for part in (_text(value) for value in values) if part]
    return ", ".join(parts) or None


def _location_raw(job: dict[str, Any]) -> str | None:
    ats = job.get("atsLocation")
    if ats is not None:
        if not isinstance(ats, dict):
            raise ConnectorParseError("Invalid BambooHR atsLocation")
        composed = _compose(ats.get("city"), ats.get("state"), ats.get("country"))
        if composed:
            return composed
    location = job.get("location")
    if location is not None:
        if not isinstance(location, dict):
            raise ConnectorParseError("Invalid BambooHR location")
        return _compose(location.get("city"), location.get("state"), location.get("addressCountry"))
    return None


class BambooHRConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _slug(self, tenant: Tenant) -> str:
        token = discover_tenant(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or token != tenant.tenant_key
            or not _SLUG.fullmatch(token)
        ):
            raise ValueError("BambooHR source and tenant do not match")
        return token

    def _check_status(self, status: int) -> None:
        # public_read returns 3xx unfollowed: a redirect to the marketing
        # site means the tenant slug does not exist, never an empty board.
        if 300 <= status < 400:
            raise ConnectorParseError("BambooHR redirect: invalid tenant")

    def _posting(self, job: dict[str, Any], slug: str) -> BambooHRPosting:
        job_id = _job_id(job.get("id"))
        title = _text(job.get("jobOpeningName"))
        if not title:
            raise ConnectorParseError("Missing BambooHR job title")
        careers_url = f"https://{slug}.bamboohr.com/careers/{job_id}"
        return BambooHRPosting(
            external_id=job_id,
            title=title,
            source_url=careers_url,
            # Spec fallback: the constructed careers URL until the detail
            # payload supplies jobOpeningShareUrl verbatim.
            apply_urls=(careers_url,),
            description_html="",
            location_raw=_location_raw(job),
            posted_at_raw=None,
            company_raw=None,
            employment_type_raw=_text(job.get("employmentType")),
            remote_raw=_remote_raw(job),
            raw=job,
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._slug(tenant)
        if cursor is not None:
            raise ValueError("BambooHR listings have no cursor")
        response = await self.context.get(
            f"https://{slug}.bamboohr.com/careers/list",
            operation="bamboohr.list",
            public_read=True,
        )
        self._check_status(response.status_code)
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a BambooHR JSON object")
        meta = data.get("meta")
        result = data.get("result")
        if not isinstance(meta, dict) or not isinstance(result, list):
            raise ConnectorParseError("Missing BambooHR listing envelope")
        total = meta.get("totalCount")
        if type(total) is not int or total < 0:
            raise ConnectorParseError("Invalid BambooHR totalCount")
        postings: dict[str, BambooHRPosting] = {}
        for job in result:
            if not isinstance(job, dict):
                raise ConnectorParseError("Invalid BambooHR job")
            posting = self._posting(job, slug)
            if posting.external_id in postings:
                raise ConnectorParseError("Duplicate BambooHR job id")
            postings[posting.external_id] = posting
        if len(postings) != total:
            # Oracle arithmetic: a short or over-long listing is incomplete
            # and must close nothing.
            raise ConnectorParseError("BambooHR totalCount does not reconcile")
        return ListingPage(
            tuple(postings.values()),
            is_last=True,
            total_expected=total,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> BambooHRPosting:
        slug = self._slug(tenant)
        if (
            not isinstance(posting, BambooHRPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("BambooHR detail requires a posting belonging to this source")
        response = await self.context.get(
            f"https://{slug}.bamboohr.com/careers/{posting.external_id}/detail",
            operation="bamboohr.detail",
            public_read=True,
        )
        self._check_status(response.status_code)
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a BambooHR JSON object")
        result = data.get("result")
        if not isinstance(result, dict):
            raise ConnectorParseError("Missing BambooHR detail result")
        opening = result.get("jobOpening")
        if not isinstance(opening, dict):
            raise ConnectorParseError("Missing BambooHR jobOpening")
        description = opening.get("description")
        if not isinstance(description, str):
            raise ConnectorParseError("Missing BambooHR description")
        share_url = _url(opening.get("jobOpeningShareUrl"), required=False)
        careers_url = f"https://{slug}.bamboohr.com/careers/{posting.external_id}"
        if share_url is not None:
            # Identity check: the verbatim share URL must name this tenant
            # and this job id, else the detail is not for this posting.
            parts = urlsplit(share_url)
            if parts.hostname != f"{slug}.bamboohr.com" or parts.path != (
                f"/careers/{posting.external_id}"
            ):
                raise ConnectorParseError("BambooHR detail identity mismatch")
        else:
            # Recorded fallback: share URL absent, construct the careers URL.
            share_url = careers_url
        title = _text(opening.get("jobOpeningName")) or posting.title
        return replace(
            posting,
            title=title,
            source_url=share_url,
            apply_urls=(share_url,),
            description_html=description,
            location_raw=_location_raw(opening) or posting.location_raw,
            posted_at_raw=_text(opening.get("datePosted")) or posting.posted_at_raw,
            employment_type_raw=_text(opening.get("employmentType"))
            or posting.employment_type_raw,
            remote_raw=_remote_raw(opening) or posting.remote_raw,
            raw={**posting.raw, "detail": opening},
        )
