"""Public HiBob careers-site JSON. Network access is restricted to the tenant host.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/hibob.md``): the undocumented
keyless endpoint ``GET https://{tenant}.careers.hibob.com/api/job-ad``
answers one JSON object ``{"filterGroups": {...}, "jobAdDetails": [...],
"jobOpeningMetadata": {...}}`` carrying the whole board, full ad bodies
included, in a single response (2.87 MB for the verified iren tenant).
The tenant ``Referer: https://{tenant}.careers.hibob.com/jobs`` header is
load-bearing — without it the endpoint answers HTTP 401 (measured both
ways by the D8 probe, 2026-12-08) — so it is sent on every request through the
context's per-request headers and asserted by test. ``public_read`` cannot
carry it (the context strips custom headers on public reads), so this
connector uses the header-carrying GET path with redirects left unfollowed
and classifies the status itself.

Completeness is WINDOWED: no total-count oracle exists in this payload
(measured 2026-12-08), so absence from one response must never close a
job. A well-formed empty ``jobAdDetails`` array is a valid empty listing
page, but it is not closure evidence.

Field names were pinned live by the D8 probe on 2026-12-08 (tenant
``iren``, 312 ads; evidence
``remaining67-wave1b-2026-12-08/probe-hibob/PROBE_EVIDENCE.md``): the
per-ad enum lives in ``workspaceTypeId`` (serverIds
``hybrid``/``remote``/``on_site``), while ``workspaceType`` carries
display strings (``Hybrid``/``Remote``/``On site``) — reading the
display field failed 312/312 ads. A ``workspaceTypeId`` outside the
enum is a parse error; an absent one maps to ``remote_raw=None``,
never to onsite. ``publishedAt`` (ISO-8601 Z, 312/312) is adopted as
``posted_at_raw``; ``applyUrl`` is absent live (0/312), so the
constructed ``/jobs/{id}`` URL is the apply route. Description bodies
are listing-inline — measured: all 312 ads carry full inline blocks
and ``fetch_detail`` is a no-op — superseding the interim
detail-required treatment (DEP-C-16: ``description_availability``
listing-inline, ``detail_fetch_route`` none, ``detail_budget_class``
none). Salary fields (``payTransparency*``) stay unmapped. HiBob
publishes no rate limit for this endpoint; ``ConnectorContext``
already classifies HTTP 429 and honours ``Retry-After``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, overload
from urllib.parse import urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "hibob"
_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_JOB_ID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_BOARD = re.compile(
    rf"https://(?P<token>{_SLUG_PATTERN})\.careers\.hibob\.com/jobs"
    rf"(?:/(?P<job_id>[0-9a-fA-F-]{{36}}))?/?"
)
_DESCRIPTION_BLOCKS = ("description", "responsibilities", "requirements", "benefits")
_WORKSPACE = {"remote": "remote", "hybrid": "hybrid", "on_site": "onsite"}


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported hosted board and job-post URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported HiBob board URL")
    token = match["token"]
    return Tenant(token, f"https://{token}.careers.hibob.com/jobs")


@dataclass(frozen=True, slots=True, kw_only=True)
class HiBobPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected HiBob text field")
    return value.strip() or None


@overload
def _url(value: object, *, required: Literal[True]) -> str: ...


@overload
def _url(value: object, *, required: Literal[False]) -> str | None: ...


def _url(value: object, *, required: bool) -> str | None:
    url = _text(value)
    if not url:
        if required:
            raise ConnectorParseError("Missing HiBob job URL")
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid HiBob job URL") from exc
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid HiBob job URL")
    return url


def _job_id(value: object) -> str:
    text = _text(value)
    if not text or not _JOB_ID.fullmatch(text):
        raise ConnectorParseError("Invalid HiBob job id")
    return text


def _description(job: dict[str, Any]) -> str:
    blocks: list[str] = []
    for key in _DESCRIPTION_BLOCKS:
        value = job.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            raise ConnectorParseError("Invalid HiBob description block")
        if value.strip():
            blocks.append(value)
    if not blocks:
        raise ConnectorParseError("Missing HiBob description")
    return "\n".join(blocks)


def _remote_raw(job: dict[str, Any]) -> str | None:
    # Measured 2026-12-08: the enum is workspaceTypeId; workspaceType is
    # a display string ("Hybrid"/"Remote"/"On site") and must not be read.
    value = job.get("workspaceTypeId")
    if value is None:
        return None
    if not isinstance(value, str) or value not in _WORKSPACE:
        raise ConnectorParseError("Invalid HiBob workspaceTypeId")
    return _WORKSPACE[value]


class HiBobConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.WINDOWED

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
            raise ValueError("HiBob source and tenant do not match")
        return token

    def _posting(self, job: dict[str, Any], slug: str) -> HiBobPosting:
        job_id = _job_id(job.get("id"))
        title = _text(job.get("title"))
        if not title:
            raise ConnectorParseError("Missing HiBob job title")
        jobs_url = f"https://{slug}.careers.hibob.com/jobs/{job_id}"
        apply_url = _url(job.get("applyUrl"), required=False)
        if apply_url is not None:
            parts = urlsplit(apply_url)
            if parts.hostname != f"{slug}.careers.hibob.com" or not parts.path.startswith(
                f"/jobs/{job_id}"
            ):
                raise ConnectorParseError("HiBob apply URL does not name this posting")
        return HiBobPosting(
            external_id=job_id,
            title=title,
            source_url=jobs_url,
            # Spec rule: prefer the payload applyUrl verbatim; otherwise the
            # constructed /jobs/{id} URL is the apply route.
            apply_urls=(apply_url or jobs_url,),
            description_html=_description(job),
            location_raw=_text(job.get("site")),
            # publishedAt measured 312/312 live (ISO-8601 Z).
            posted_at_raw=_text(job.get("publishedAt")),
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
            raise ValueError("HiBob listings have no cursor")
        response = await self.context.get(
            f"https://{slug}.careers.hibob.com/api/job-ad",
            operation="hibob.list",
            headers={"Referer": f"https://{slug}.careers.hibob.com/jobs"},
            follow_redirects=False,
        )
        if 300 <= response.status_code < 400:
            raise ConnectorParseError("HiBob redirect: unexpected tenant response")
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a HiBob JSON object")
        ads = data.get("jobAdDetails")
        if not isinstance(ads, list):
            raise ConnectorParseError("Missing HiBob jobAdDetails list")
        postings: dict[str, HiBobPosting] = {}
        for job in ads:
            if not isinstance(job, dict):
                raise ConnectorParseError("Invalid HiBob job ad")
            posting = self._posting(job, slug)
            if posting.external_id in postings:
                raise ConnectorParseError("Duplicate HiBob job id")
            postings[posting.external_id] = posting
        return ListingPage(
            tuple(postings.values()),
            is_last=True,
            # No count oracle exists for this endpoint; WINDOWED listings
            # never claim a reconciled total.
            total_expected=None,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> HiBobPosting:
        slug = self._slug(tenant)
        if (
            not isinstance(posting, HiBobPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("HiBob detail requires a posting belonging to this source")
        # jobAdDetails carries the full ad body inline; there is no richer
        # per-job public payload to fetch.
        return posting
