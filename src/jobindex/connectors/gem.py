"""Public Gem job-board APIs. Network access is restricted to the Gem origins.

Protocol evidence (discovery 2026-12-07, spec ``gemcom``): the documented
public Job Board REST API ``GET https://api.gem.com/job_board/v0/{slug}/job_posts/``
returns one bare JSON array carrying every open posting with its full HTML
``content`` inline (verified live for board ``gem``). The hosted board's own
public GraphQL batch endpoint ``POST https://jobs.gem.com/api/public/graphql/batch``
answers ``jobBoardExternal(vanityUrlPath)`` (board id + ``teamDisplayName``;
HTTP 200 with ``jobBoardExternal: null`` for an unknown board),
``oatsExternalJobPostings(boardId){jobPostings}`` and the
``ExternalJobPosting(boardId, extId)`` detail (``oatsExternalJobPosting``
with ``descriptionHtml``, ``compensationHtml``, ``firstPublishedTsSec``).
No authentication is required on either surface. ``jobs.gem.com/robots.txt``
answers 404: no robots restrictions are published.

Completeness is PARTIAL, so this connector is WINDOWED and never closes a
job by absence: the REST array carries no total field, so completeness rests
on single-response semantics cross-checked against the GraphQL
``jobPostings`` count on every listing. A count mismatch returns the REST
postings with ``total_expected`` set to the GraphQL count, which generic
ingestion reconciles as incomplete (postings upsert, nothing closes). A
GraphQL transport failure leaves ``total_expected`` unset (still WINDOWED,
still no closures); a GraphQL schema drift fails the run loudly instead of
hiding behind the REST result. A zero-length REST array is a legitimately
empty board only when the GraphQL board lookup confirms the board exists
with zero postings; a null board is an invalid tenant, never an empty board.

D8 probe corrections (measured live 2026-12-08, evidence
``remaining67-wave1b-2026-12-08/probe-gem/PROBE_EVIDENCE.md``): the
boardId-bearing operations take ``$boardId: String!`` with the vanity
slug as its value — the spec-derived ``ID!`` + GraphQL board id form
returns HTTP 400 live (masked server error). The board lookup
(``JobBoardExternal``) remains the company source and the null-board
invalid-tenant gate (T1: REST unknown slug answers 404, never
200-empty; GraphQL answers ``jobBoardExternal: null``), and must run
before any empty-board recording because a slug-keyed list for an
unknown slug would return an empty list. Any non-200 REST answer
propagates as an HTTP error and any 200 non-array body is a parse
error — neither is ever read as an empty board. The probe's
idempotence pair (identical count + id-set hash, no session state)
supports read-only semantics for the corrected documents. WS-F flip
recorded by the coordinator 2026-12-08 after Track B limiter-surface
review and the confirmation re-probe (two independent idempotence
pairs): every POST here runs with ``post_read_only=True``; retries
re-enter limiter admission with a fresh reservation per attempt.
Salary
exists only as GraphQL ``compensationHtml`` text and is carried
verbatim in ``salary_raw``; it is never parsed into structured pay.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "gemcom"
REST_API = "https://api.gem.com/job_board/v0"
GRAPHQL_API = "https://jobs.gem.com/api/public/graphql/batch"
_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_EXT_ID_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}={0,2}"
_EXT_ID = re.compile(_EXT_ID_PATTERN)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+=-]{0,255}")
_BOARD = re.compile(
    rf"https://jobs\.gem\.com/(?P<slug>{_SLUG_PATTERN})"
    rf"(?:/(?P<ext_id>{_EXT_ID_PATTERN}))?/?"
)
_RESERVED = {"api"}
_LOCATION_TYPES = {"remote", "hybrid", "in_office"}
# Every field this connector consumes from a REST job object. The endpoint
# is only partly documented, so a missing or renamed consumed field is a
# schema drift (ConnectorParseError), never a silent null.
_JOB_FIELDS = (
    "id",
    "title",
    "absolute_url",
    "content",
    "location",
    "offices",
    "location_type",
    "employment_type",
    "first_published_at",
    "updated_at",
)

_BOARD_QUERY = (
    "query JobBoardExternal($vanityUrlPath: String!) "
    "{ jobBoardExternal(vanityUrlPath: $vanityUrlPath) { id teamDisplayName } }"
)
# Measured live 2026-12-08 (D8 Packet 2): boardId is String! and takes
# the vanity slug value; ID! with the GraphQL board id returns HTTP 400.
_LIST_QUERY = (
    "query JobBoardList($boardId: String!) "
    "{ oatsExternalJobPostings(boardId: $boardId) { jobPostings { id } } }"
)
_DETAIL_QUERY = (
    "query ExternalJobPosting($boardId: String!, $extId: String!) "
    "{ oatsExternalJobPosting(boardId: $boardId, extId: $extId) "
    "{ id title descriptionHtml compensationHtml firstPublishedTsSec } }"
)


class _BoardNotFound(ConnectorParseError):
    """GraphQL answered ``jobBoardExternal: null``: the tenant is invalid."""


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported hosted Gem board and posting URLs."""
    match = _BOARD.fullmatch(url)
    if not match or match["slug"] in _RESERVED:
        raise ValueError("Unsupported Gem board URL")
    slug = match["slug"]
    return Tenant(slug, f"https://jobs.gem.com/{slug}")


@dataclass(frozen=True, slots=True, kw_only=True)
class GemPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    ext_id: str
    listing_raw: dict[str, object] | None = None


def _require(job: dict[str, Any], field: str) -> Any:
    if field not in job:
        raise ConnectorParseError(f"Missing Gem field {field}")
    return job[field]


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Gem text field")
    return value.strip() or None


def _required_text(value: object) -> str:
    text = _text(value)
    if not text:
        raise ConnectorParseError("Missing Gem required text field")
    return text


def _location_raw(job: dict[str, Any]) -> str | None:
    location = _require(job, "location")
    if not isinstance(location, dict) or "name" not in location:
        raise ConnectorParseError("Invalid Gem location")
    places: list[str] = []
    name = _text(location["name"])
    if name:
        places.append(name)
    offices = _require(job, "offices")
    if not isinstance(offices, list):
        raise ConnectorParseError("Invalid Gem offices")
    for office in offices:
        if not isinstance(office, dict):
            raise ConnectorParseError("Invalid Gem office")
        # Only office names are consumed; an office without one adds no place.
        office_name = _text(office.get("name"))
        if office_name and office_name not in places:
            places.append(office_name)
    return "; ".join(places) or None


def _remote_raw(job: dict[str, Any]) -> str | None:
    value = _require(job, "location_type")
    if value is None:
        return None
    if not isinstance(value, str) or value not in _LOCATION_TYPES:
        raise ConnectorParseError("Invalid Gem location_type")
    # Explicit platform enum (remote/hybrid/in_office), carried verbatim.
    return value


class GemConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    # PARTIAL oracle: no REST total; GraphQL count cross-check on every
    # listing. WINDOWED listings never close jobs by absence.
    completeness = Completeness.WINDOWED

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._board_cache: dict[str, tuple[str, str | None]] = {}

    def _slug(self, tenant: Tenant) -> str:
        slug = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or slug != tenant.tenant_key
            or not _SLUG.fullmatch(slug)
        ):
            raise ValueError("Gem source and board do not match")
        return slug

    def _posting(
        self, job: dict[str, Any], slug: str, company: str | None
    ) -> GemPosting:
        job_id = _require(job, "id")
        if (
            not isinstance(job_id, str)
            or not _ID.fullmatch(job_id)
            or job_id in {".", ".."}
        ):
            raise ConnectorParseError("Invalid Gem job id")
        title = _required_text(_require(job, "title"))
        absolute_url = _required_text(_require(job, "absolute_url"))
        match = _BOARD.fullmatch(absolute_url)
        if not match or match["slug"] != slug or not match["ext_id"]:
            raise ConnectorParseError("Invalid Gem absolute_url")
        content = _require(job, "content")
        if not isinstance(content, str):
            raise ConnectorParseError("Invalid Gem content")
        return GemPosting(
            external_id=job_id,
            title=title,
            source_url=absolute_url,
            apply_urls=(absolute_url,),
            description_html=content,
            location_raw=_location_raw(job),
            salary_raw=None,
            posted_at_raw=_text(_require(job, "first_published_at")),
            company_raw=company,
            employment_type_raw=_text(_require(job, "employment_type")),
            remote_raw=_remote_raw(job),
            updated_at_raw=_text(_require(job, "updated_at")),
            raw=job,
            tenant_key=slug,
            source_id=self.context.config.source_id,
            ext_id=match["ext_id"],
        )

    async def _graphql(self, operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """One GraphQL batch POST (WS-F flip recorded 2026-12-08)."""
        response = await self.context.request(
            "POST",
            GRAPHQL_API,
            operation="gem.graphql",
            post_read_only=True,
            json=operations,
            headers={"Origin": "https://jobs.gem.com"},
        )
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, list) or len(data) != len(operations):
            raise ConnectorParseError("Invalid Gem GraphQL batch response")
        results: list[dict[str, Any]] = []
        for entry in data:
            if not isinstance(entry, dict):
                raise ConnectorParseError("Invalid Gem GraphQL batch entry")
            errors = entry.get("errors")
            if errors:
                raise ConnectorParseError("Gem GraphQL operation returned errors")
            payload = entry.get("data")
            if not isinstance(payload, dict):
                raise ConnectorParseError("Missing Gem GraphQL data")
            results.append(payload)
        return results

    async def _board(self, slug: str) -> tuple[str, str | None]:
        """Resolve (boardId, teamDisplayName); null board means invalid tenant."""
        cached = self._board_cache.get(slug)
        if cached is not None:
            return cached
        [data] = await self._graphql(
            [
                {
                    "operationName": "JobBoardExternal",
                    "query": _BOARD_QUERY,
                    "variables": {"vanityUrlPath": slug},
                }
            ]
        )
        if "jobBoardExternal" not in data:
            raise ConnectorParseError("Missing Gem jobBoardExternal")
        board = data["jobBoardExternal"]
        if board is None:
            raise _BoardNotFound("Gem board not found for slug")
        if not isinstance(board, dict) or "teamDisplayName" not in board:
            raise ConnectorParseError("Invalid Gem jobBoardExternal")
        board_id = _required_text(board.get("id"))
        resolved = (board_id, _text(board["teamDisplayName"]))
        self._board_cache[slug] = resolved
        return resolved

    async def _graphql_count(self, slug: str) -> int:
        # boardId takes the vanity slug value (measured 2026-12-08).
        [data] = await self._graphql(
            [
                {
                    "operationName": "JobBoardList",
                    "query": _LIST_QUERY,
                    "variables": {"boardId": slug},
                }
            ]
        )
        postings_box = data.get("oatsExternalJobPostings")
        if not isinstance(postings_box, dict):
            raise ConnectorParseError("Missing Gem oatsExternalJobPostings")
        job_postings = postings_box.get("jobPostings")
        if not isinstance(job_postings, list):
            raise ConnectorParseError("Missing Gem jobPostings")
        for entry in job_postings:
            if not isinstance(entry, dict):
                raise ConnectorParseError("Invalid Gem jobPosting entry")
            _required_text(entry.get("id"))
        return len(job_postings)

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._slug(tenant)
        if cursor is not None:
            raise ValueError("Gem board listings have no cursor")
        response = await self.context.get(
            f"{REST_API}/{slug}/job_posts/", operation="gem.list", public_read=True
        )
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, list):
            # Unknown-slug REST behaviour is unverified; a non-array body is
            # never an empty board.
            raise ConnectorParseError("Expected a Gem job_posts array")
        jobs: list[dict[str, Any]] = []
        for job in data:
            if not isinstance(job, dict):
                raise ConnectorParseError("Invalid Gem job")
            for field in _JOB_FIELDS:
                _require(job, field)
            jobs.append(job)
        # GraphQL count cross-check: the completeness oracle for this PARTIAL
        # platform. Transport failure leaves the count unknown (WINDOWED
        # still closes nothing); schema drift fails loudly; a null board is
        # an invalid tenant.
        total_expected: int | None = None
        company: str | None = None
        try:
            # Board lookup first: company source + null-board T1 gate. The
            # count itself is slug-keyed (measured 2026-12-08).
            _board_id, company = await self._board(slug)
            total_expected = await self._graphql_count(slug)
        except _BoardNotFound:
            raise
        except httpx.HTTPError:
            total_expected = None
            company = None
        postings: list[GemPosting] = []
        seen_ids: set[str] = set()
        seen_ext_ids: set[str] = set()
        for job in jobs:
            posting = self._posting(job, slug, company)
            if posting.external_id in seen_ids or posting.ext_id in seen_ext_ids:
                raise ConnectorParseError("Duplicate Gem job identity in listing")
            seen_ids.add(posting.external_id)
            seen_ext_ids.add(posting.ext_id)
            postings.append(posting)
        return ListingPage(
            tuple(postings),
            is_last=True,
            total_expected=total_expected,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> GemPosting:
        slug = self._slug(tenant)
        if (
            not isinstance(posting, GemPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _ID.fullmatch(posting.external_id)
            or not _EXT_ID.fullmatch(posting.ext_id)
        ):
            raise ValueError("Gem detail requires a posting of this source")
        # Board lookup keeps the null-board T1 gate; the detail itself is
        # slug-keyed (measured 2026-12-08).
        _board_id, _company = await self._board(slug)
        [data] = await self._graphql(
            [
                {
                    "operationName": "ExternalJobPosting",
                    "query": _DETAIL_QUERY,
                    "variables": {"boardId": slug, "extId": posting.ext_id},
                }
            ]
        )
        if "oatsExternalJobPosting" not in data:
            raise ConnectorParseError("Missing Gem oatsExternalJobPosting")
        detail = data["oatsExternalJobPosting"]
        if detail is None:
            raise ConnectorParseError("Gem detail posting not found")
        if not isinstance(detail, dict):
            raise ConnectorParseError("Invalid Gem detail posting")
        _required_text(detail.get("id"))
        if _required_text(detail.get("title")) != posting.title:
            raise ConnectorParseError("Gem detail title mismatch")
        description = detail.get("descriptionHtml")
        if not isinstance(description, str):
            raise ConnectorParseError("Invalid Gem descriptionHtml")
        if "compensationHtml" not in detail or "firstPublishedTsSec" not in detail:
            raise ConnectorParseError("Missing Gem detail fields")
        compensation = detail["compensationHtml"]
        if compensation is not None and not isinstance(compensation, str):
            raise ConnectorParseError("Invalid Gem compensationHtml")
        published_ts = detail["firstPublishedTsSec"]
        if published_ts is not None and type(published_ts) is not int:
            raise ConnectorParseError("Invalid Gem firstPublishedTsSec")
        return replace(
            posting,
            # The REST listing already inlines the full content; the detail
            # description replaces it only when the detail carries text.
            description_html=description or posting.description_html,
            # compensationHtml is pay text only: verbatim, never parsed.
            salary_raw=(compensation.strip() or None) if compensation else None,
            posted_at_raw=posting.posted_at_raw
            or (str(published_ts) if published_ts is not None else None),
            raw=detail,
            listing_raw=posting.raw,
        )
