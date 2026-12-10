"""Public JobKit board JSON API on arbitrary board hosts.

Protocol evidence (verified 2026-12-07, discovery batch 6): JobKit
boards (``{board}.jobkit.io`` or a custom domain; the Rails board's
canonical host is jobs.rubyonrails.org) answer
``GET https://{host}/jobs.json`` with a JSON array of every published
job and ``GET https://{host}/jobs/{id}.json`` with the same object
shape per job, both unauthenticated. ``GET /sitemap.xml`` enumerates
job page URLs (``/jobs/{id}-{slug}``) with ``lastmod`` dates and is the
completeness cross-check: FULL only when the array's ID set equals the
sitemap's job-ID set (sitemap IDs missing from the array are resolved
through the detail route; an unresolved mismatch yields an incomplete
listing that closes nothing). ``?q=`` search is robots-disallowed and
is never used. A 404 on ``/jobs.json`` means the host is not a JobKit
tenant.

Large-board behaviour was not measured in discovery: ``/jobs.json`` is
treated as one complete array, and the sitemap-diff detail-fetch path
covers a hypothetical array cap; whether a cap exists, and at what
size, still needs a live large-board proof (recorded as partial in the
evidence pack).

Field honesty: ``arrangement`` passes through only for the explicit
values remote/onsite/hybrid; anything else leaves ``remote_raw`` null
(the verbatim value stays in ``raw``). Salary is composed into
``salary_raw`` from the payload's ``salary`` text plus its
``salary_currency``/``salary_period`` so normalization can parse
amounts with currency and period evidence; the original fields stay
verbatim in ``raw``. ``updated_at`` comes from the sitemap ``lastmod``
(the payload has no updated field). Apply rule: ``application_type``
``url`` uses ``application_url`` verbatim; any other type applies via
the job page and email addresses are never persisted (email-bearing
fields are stripped from ``raw``).

Tenant key is the board host. Per-instance robots.txt is checked by
the coordinator at live verification; this connector only makes
public-read GETs.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any, Literal, overload
from urllib.parse import urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded, parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "jobkit"
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_SLUG = r"(?:[a-z0-9\-]|%[0-9A-Fa-f]{2})+"
_PATH = re.compile(rf"(?:/|/jobs/[1-9][0-9]*-{_SLUG}/?)?")
_JOB_PATH = re.compile(rf"/jobs/([1-9][0-9]*)-{_SLUG}/?")
_ARRANGEMENTS = {"remote", "onsite", "hybrid"}
_MAX_SITEMAPS = 20
_MAX_DETAIL_RESOLUTIONS = 500


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False  # IP literals (private or public) are not board hosts


def discover_board(url: str) -> Tenant:
    """Canonical identity for a JobKit board or job URL on any host."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported JobKit board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported JobKit board URL") from exc
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or not _valid_host(host)
        or not _PATH.fullmatch(parts.path)
    ):
        raise ValueError("Unsupported JobKit board URL")
    return Tenant(host, f"https://{host}/")


@dataclass(frozen=True, slots=True, kw_only=True)
class JobKitPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected JobKit text field")
    return value.strip() or None


@overload
def _url(value: object, *, required: Literal[True]) -> str: ...


@overload
def _url(value: object, *, required: Literal[False]) -> str | None: ...


def _url(value: object, *, required: bool) -> str | None:
    url = _text(value)
    if not url:
        if required:
            raise ConnectorParseError("Missing JobKit job URL")
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid JobKit job URL") from exc
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid JobKit job URL")
    return url


def _localname(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child_text(element: Any, name: str) -> str | None:
    for child in element:
        if _localname(child.tag) == name:
            return (child.text or "").strip() or None
    return None


class JobKitConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _host(self, tenant: Tenant) -> str:
        host = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or host != tenant.tenant_key
        ):
            raise ValueError("JobKit source and board do not match")
        return host

    async def _sitemap_jobs(self, host: str) -> dict[int, tuple[str, str | None]]:
        """Job id -> (canonical job URL, lastmod) from the board sitemap."""
        pending = [f"https://{host}/sitemap.xml"]
        found: dict[int, tuple[str, str | None]] = {}
        seen_sitemaps: set[str] = set()
        while pending:
            if len(seen_sitemaps) >= _MAX_SITEMAPS:
                raise ConnectorParseError("JobKit sitemap index exceeds bound")
            sitemap_url = pending.pop()
            if sitemap_url in seen_sitemaps:
                continue
            seen_sitemaps.add(sitemap_url)
            response = await self.context.get(
                sitemap_url, operation="jobkit.sitemap", public_read=True
            )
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
                    if parts.scheme != "https" or parts.hostname != host:
                        raise ConnectorParseError("JobKit sitemap index leaves the tenant host")
                    pending.append(loc)
                continue
            if kind != "urlset":
                raise ConnectorParseError("JobKit sitemap is not a urlset")
            for entry in root:
                if _localname(entry.tag) != "url":
                    continue
                loc = _child_text(entry, "loc")
                if not loc:
                    continue
                parts = urlsplit(loc)
                match = _JOB_PATH.fullmatch(parts.path)
                if not match:
                    continue  # non-job page (board home, etc.)
                if parts.scheme != "https" or parts.hostname != host:
                    raise ConnectorParseError("JobKit sitemap job URL leaves the tenant host")
                job_id = int(match.group(1))
                if job_id in found:
                    raise ConnectorParseError("Duplicate JobKit job id in sitemap")
                found[job_id] = (loc, _child_text(entry, "lastmod"))
        return found

    def _posting(
        self,
        job: dict[str, Any],
        host: str,
        sitemap: dict[int, tuple[str, str | None]],
    ) -> JobKitPosting:
        job_id = job.get("id")
        if type(job_id) is not int or job_id <= 0:
            raise ConnectorParseError("Invalid JobKit id")
        title = _text(job.get("title"))
        if not title:
            raise ConnectorParseError("Missing JobKit title")
        description = job.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid JobKit description")
        term = job.get("term")
        employment: str | None = None
        if isinstance(term, dict):
            employment = _text(term.get("name"))
        elif term is not None:
            employment = _text(term)
        arrangement = _text(job.get("arrangement"))
        remote = (
            arrangement.lower() if arrangement and arrangement.lower() in _ARRANGEMENTS else None
        )
        salary = job.get("salary")
        if isinstance(salary, (int, float)) and not isinstance(salary, bool):
            salary = str(salary)
        salary_text = _text(salary)
        salary_raw: str | None = None
        if salary_text:
            extras = [
                part
                for part in (_text(job.get("salary_currency")), _text(job.get("salary_period")))
                if part
            ]
            salary_raw = " ".join([salary_text, *extras])
        if job_id in sitemap:
            source_url, lastmod = sitemap[job_id]
        else:
            slug = _text(job.get("slug"))
            if not slug or not re.fullmatch(_SLUG, slug):
                raise ConnectorParseError("JobKit job has no canonical URL")
            source_url, lastmod = f"https://{host}/jobs/{job_id}-{slug}", None
        application_type = _text(job.get("application_type"))
        raw = {
            key: value
            for key, value in job.items()
            if "email" not in key.lower()
            and not (key == "application_url" and application_type != "url")
        }
        if application_type == "url":
            apply_url = _url(job.get("application_url"), required=True)
        else:
            # Email/internal application: apply via the job page; the
            # address (if any) was stripped from raw above.
            apply_url = source_url
        return JobKitPosting(
            external_id=str(job_id),
            title=title,
            source_url=source_url,
            apply_urls=(apply_url,),
            description_html=description or "",
            location_raw=_text(job.get("location")),
            salary_raw=salary_raw,
            posted_at_raw=_text(job.get("created_at")),
            updated_at_raw=lastmod,
            company_raw=_text(job.get("company")),
            employment_type_raw=employment,
            remote_raw=remote,
            raw=raw,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        if cursor is not None:
            raise ValueError("JobKit board listings have no cursor")
        response = await self.context.get(
            f"https://{host}/jobs.json", operation="jobkit.list", public_read=True
        )
        data = parse_json_bounded(response.content)
        if not isinstance(data, list):
            raise ConnectorParseError("Expected a JobKit jobs array")
        sitemap = await self._sitemap_jobs(host)
        jobs: dict[int, dict[str, Any]] = {}
        for job in data:
            if not isinstance(job, dict):
                raise ConnectorParseError("Invalid JobKit job")
            job_id = job.get("id")
            if type(job_id) is not int or job_id <= 0:
                raise ConnectorParseError("Invalid JobKit id")
            if job_id in jobs:
                raise ConnectorParseError("Duplicate JobKit id in jobs array")
            jobs[job_id] = job
        missing = sorted(set(sitemap) - set(jobs))
        if len(missing) > _MAX_DETAIL_RESOLUTIONS:
            raise ConnectorParseError("JobKit sitemap/array mismatch exceeds resolution bound")
        for job_id in missing:
            try:
                detail = await self.context.get(
                    f"https://{host}/jobs/{job_id}.json",
                    operation="jobkit.detail",
                    public_read=True,
                )
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    raise ConnectorParseError(
                        "JobKit sitemap job could not be resolved; listing incomplete"
                    ) from exc
                raise
            resolved = parse_json_bounded(detail.content)
            if not isinstance(resolved, dict) or resolved.get("id") != job_id:
                raise ConnectorParseError("JobKit detail does not match the sitemap job")
            jobs[job_id] = resolved
        postings = tuple(self._posting(jobs[job_id], host, sitemap) for job_id in sorted(jobs))
        # FULL only when the presented set equals the sitemap set; any
        # surplus array ids make discovered != total_expected, which
        # ingestion records as an incomplete listing that closes nothing.
        return ListingPage(
            postings,
            is_last=True,
            total_expected=len(sitemap),
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> JobKitPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, JobKitPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("JobKit detail requires a post belonging to this source")
        response = await self.context.get(
            f"https://{host}/jobs/{posting.external_id}.json",
            operation="jobkit.detail",
            public_read=True,
        )
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict) or str(data.get("id")) != posting.external_id:
            raise ConnectorParseError("JobKit detail does not match the listing post")
        # The sitemap owns the canonical URL and lastmod; reuse the
        # listing's values rather than the slug-constructed fallback.
        return self._posting(
            data, host, {int(posting.external_id): (posting.source_url, posting.updated_at_raw)}
        )
