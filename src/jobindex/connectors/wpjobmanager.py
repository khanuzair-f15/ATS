"""Public WP Job Manager REST API on arbitrary WordPress hosts.

Protocol evidence (verified 2026-12-07, discovery batch 6): WP Job Manager
registers the ``job_listing`` post type with REST exposure on sites that
enable it, answering ``GET https://{host}/wp-json/wp/v2/job-listings``
with ``X-WP-Total`` / ``X-WP-TotalPages`` headers (verified live on
land8.com, HTTP 200 with totals; the post-type name ``job_listing`` is the
item ``type`` field, the route is ``job-listings``). Route availability is
per-site: jobs.wordpress.net and ppdg.com answer ``404 rest_no_route`` /
expose no job routes in ``/wp-json/``, so every tenant is capability-probed
once per run (``GET /wp-json/`` must list ``/wp/v2/job-listings``); a
missing route raises :class:`NotApiTenantError`, distinct from an empty
board (``X-WP-Total: 0`` with ``[]``, a valid complete listing) and from
fetch failures (HTTP/transport errors propagate). Listing items already
carry ``content`` and ``meta``; ``fetch_detail`` re-reads the single-item
route. ``job-types`` term IDs are resolved through
``GET /wp-json/wp/v2/job-types`` (a 404 there means the taxonomy is not
REST-exposed: type/remote stay null, never invented).

Completeness is FULL only under the header proof: every listing response
must carry integer ``X-WP-Total``/``X-WP-TotalPages`` (absence is a parse
failure, never a complete listing), totals must agree across pages, page
sizes must reconcile arithmetically with the total, and ingestion
reconciles distinct presented postings against ``total_expected``.
Filled (``meta._filled``) and non-``publish`` items count toward the
enumeration proof but are not presented, so a job that becomes filled
closes on the next complete run.

Field honesty: WP Job Manager core has no salary field, so
``salary_raw`` is always None. ``remote_raw`` is INFERRED from job-type
term slugs (slug contains ``remote`` -> ``remote``, ``hybrid`` ->
``hybrid``, otherwise ``onsite`` when terms exist); with no terms it
stays None — remote is never inferred from absence of data. Apply rule:
``meta._application`` starting ``http://``/``https://`` is the apply URL;
anything else (including an email address) applies via the job ``link``
and the email address is never persisted (it is stripped from ``raw``).

Tenant key is the site host; ``external_id`` is ``{host}:{id}``.
Per-instance robots.txt is checked by the coordinator at live
verification; this connector only makes public-read GETs.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from html import unescape
from typing import Any, Literal, overload
from urllib.parse import urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "wpjobmanager"
_ROUTE = "/wp/v2/job-listings"
_PER_PAGE = 100
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_SLUG = r"(?:[a-z0-9\-]|%[0-9A-Fa-f]{2})+"
_PATH = re.compile(rf"(?:/|/jobs/?|/job/{_SLUG}/?)?")
_CURSOR = re.compile(r"([1-9][0-9]*):([0-9]+):([0-9]+):([0-9]+):([0-9]+)")


class NotApiTenantError(ConnectorParseError):
    """The site does not expose the WP Job Manager REST route.

    Distinct from an empty board (a valid complete listing) and from a
    fetch failure (HTTP/transport errors): the tenant needs the
    sitemap/HTML fallback path, not a retry.
    """


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False  # IP literals (private or public) are not board hosts


def discover_board(url: str) -> Tenant:
    """Canonical identity for a WP Job Manager site, board, or job URL."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported WP Job Manager board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported WP Job Manager board URL") from exc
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
        raise ValueError("Unsupported WP Job Manager board URL")
    return Tenant(host, f"https://{host}/")


@dataclass(frozen=True, slots=True, kw_only=True)
class WpJobManagerPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected WP Job Manager text field")
    return value.strip() or None


@overload
def _url(value: object, *, required: Literal[True]) -> str: ...


@overload
def _url(value: object, *, required: Literal[False]) -> str | None: ...


def _url(value: object, *, required: bool) -> str | None:
    url = _text(value)
    if not url:
        if required:
            raise ConnectorParseError("Missing WP Job Manager job URL")
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid WP Job Manager job URL") from exc
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid WP Job Manager job URL")
    return url


def _header_int(headers: httpx.Headers, name: str) -> int:
    raw = headers.get(name)
    if raw is None:
        raise ConnectorParseError(f"Missing {name} header; completeness unprovable")
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConnectorParseError(f"Invalid {name} header") from exc
    if value < 0:
        raise ConnectorParseError(f"Invalid {name} header")
    return value


def _rendered(value: object, field: str) -> str:
    if not isinstance(value, dict):
        raise ConnectorParseError(f"Invalid WP Job Manager {field}")
    rendered = value.get("rendered")
    if not isinstance(rendered, str):
        raise ConnectorParseError(f"Invalid WP Job Manager {field}")
    return rendered


class WpJobManagerConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._terms: dict[int, tuple[str, str]] | None = None

    def _host(self, tenant: Tenant) -> str:
        host = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or host != tenant.tenant_key
        ):
            raise ValueError("WP Job Manager source and site do not match")
        return host

    async def _probe(self, host: str) -> None:
        try:
            response = await self.context.get(
                f"https://{host}/wp-json/", operation="wpjobmanager.probe", public_read=True
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise NotApiTenantError(
                    "WP REST index not found; not a WP Job Manager API tenant"
                ) from exc
            raise
        data = parse_json_bounded(response.content)
        routes = data.get("routes") if isinstance(data, dict) else None
        if not isinstance(routes, dict) or _ROUTE not in routes:
            raise NotApiTenantError(
                "WP Job Manager route absent from REST index; not an API tenant"
            )

    async def _job_types(self, host: str) -> dict[int, tuple[str, str]]:
        if self._terms is not None:
            return self._terms
        terms: dict[int, tuple[str, str]] = {}
        page = 1
        while page <= 50:
            try:
                response = await self.context.get(
                    f"https://{host}/wp-json/wp/v2/job-types?per_page={_PER_PAGE}&page={page}",
                    operation="wpjobmanager.terms",
                    public_read=True,
                )
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404 and page == 1:
                    break  # taxonomy not REST-exposed: type/remote stay null
                raise
            data = parse_json_bounded(response.content)
            if not isinstance(data, list):
                raise ConnectorParseError("Expected a WP Job Manager job-types list")
            for term in data:
                if not isinstance(term, dict):
                    raise ConnectorParseError("Invalid WP Job Manager job-type term")
                term_id, name, slug = (
                    term.get("id"),
                    _text(term.get("name")),
                    _text(term.get("slug")),
                )
                if type(term_id) is not int or term_id <= 0 or not name or not slug:
                    raise ConnectorParseError("Invalid WP Job Manager job-type term")
                terms[term_id] = (name, slug)
            if len(data) < _PER_PAGE:
                break
            page += 1
        else:
            raise ConnectorParseError("WP Job Manager job-types pagination exceeds bound")
        self._terms = terms
        return terms

    def _posting(
        self, item: dict[str, Any], host: str, terms: dict[int, tuple[str, str]]
    ) -> WpJobManagerPosting | None:
        """Parse one item; None means counted in the proof but not presented."""
        item_id = item.get("id")
        status = item.get("status")
        if type(item_id) is not int or item_id <= 0 or not isinstance(status, str):
            raise ConnectorParseError("Invalid WP Job Manager id or status")
        if status != "publish":
            return None
        post_type = item.get("type")
        if post_type is not None and post_type != "job_listing":
            raise ConnectorParseError("Unexpected post type on job-listings route")
        meta = item.get("meta")
        if meta is None:
            meta = {}
        if not isinstance(meta, dict):
            raise ConnectorParseError("Invalid WP Job Manager meta")
        filled = meta.get("_filled")
        if filled not in (None, "", "0", 0, False, "1", 1, True):
            raise ConnectorParseError("Invalid WP Job Manager _filled meta")
        if filled in ("1", 1, True):
            return None
        title = unescape(_rendered(item.get("title"), "title")).strip()
        if not title:
            raise ConnectorParseError("Missing WP Job Manager title")
        link = _url(item.get("link"), required=True)
        if urlsplit(link).hostname != host:
            raise ConnectorParseError("WP Job Manager job link leaves the tenant host")
        description = _rendered(item.get("content"), "content")
        term_ids = item.get("job-types")
        if term_ids is None:
            term_ids = []
        if not isinstance(term_ids, list) or not all(type(t) is int and t > 0 for t in term_ids):
            raise ConnectorParseError("Invalid WP Job Manager job-types")
        names = [terms[t][0] for t in term_ids if t in terms]
        slugs = [terms[t][1] for t in term_ids if t in terms]
        # Inferred heuristic (see module docstring): only when terms resolve.
        remote: str | None = None
        if slugs:
            if any("remote" in slug for slug in slugs):
                remote = "remote"
            elif any("hybrid" in slug for slug in slugs):
                remote = "hybrid"
            else:
                remote = "onsite"
        application = _text(meta.get("_application"))
        apply_url = link
        raw_meta = dict(meta)
        if application and application.startswith(("http://", "https://")):
            apply_url = _url(application, required=True)
        elif application:
            # Email or free-text application route: apply via the job page
            # and never persist the address anywhere, including raw.
            raw_meta.pop("_application", None)
        raw = dict(item)
        raw["meta"] = raw_meta
        return WpJobManagerPosting(
            external_id=f"{host}:{item_id}",
            title=title,
            source_url=link,
            apply_urls=(apply_url,),
            description_html=description,
            location_raw=_text(meta.get("_job_location")),
            posted_at_raw=_text(item.get("date_gmt")),
            updated_at_raw=_text(item.get("modified_gmt")),
            company_raw=_text(meta.get("_company_name")),
            employment_type_raw="; ".join(names) or None,
            remote_raw=remote,
            raw=raw,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        if cursor is None:
            await self._probe(host)
            page, total, pages, size, excluded = 1, None, None, None, 0
        else:
            match = _CURSOR.fullmatch(cursor)
            if not match:
                raise ValueError("Invalid WP Job Manager pagination cursor")
            page, total, pages, size, excluded = (int(g) for g in match.groups())
        try:
            response = await self.context.get(
                f"https://{host}/wp-json/wp/v2/job-listings?per_page={_PER_PAGE}&page={page}",
                operation="wpjobmanager.list",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise NotApiTenantError(
                    "WP Job Manager route not found; not an API tenant"
                ) from exc
            raise
        seen_total = _header_int(response.headers, "X-WP-Total")
        seen_pages = _header_int(response.headers, "X-WP-TotalPages")
        data = parse_json_bounded(response.content)
        if not isinstance(data, list):
            raise ConnectorParseError("Expected a WP Job Manager job list")
        if total is None:
            total, pages, size = seen_total, seen_pages, len(data)
            if total > 0 and (size == 0 or pages != -(-total // size)):
                raise ConnectorParseError("WP Job Manager totals headers do not reconcile")
        elif (seen_total, seen_pages) != (total, pages):
            raise ConnectorParseError("WP Job Manager totals changed mid-pagination")
        assert pages is not None and size is not None
        if total == 0:
            if data:
                raise ConnectorParseError("WP Job Manager total 0 with non-empty page")
            return ListingPage((), is_last=True, total_expected=0, http_status=response.status_code)
        expected = size if page < pages else total - size * (pages - 1)
        if len(data) != expected or page > pages:
            raise ConnectorParseError("WP Job Manager page size does not reconcile with total")
        terms = await self._job_types(host)
        postings: list[WpJobManagerPosting] = []
        page_ids: set[int] = set()
        for item in data:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid WP Job Manager job")
            item_id = item.get("id")
            if type(item_id) is int:
                if item_id in page_ids:
                    raise ConnectorParseError("Duplicate WP Job Manager id within page")
                page_ids.add(item_id)
            posting = self._posting(item, host, terms)
            if posting is None:
                excluded += 1
            else:
                postings.append(posting)
        is_last = page >= pages
        return ListingPage(
            tuple(postings),
            next_cursor=None if is_last else f"{page + 1}:{total}:{pages}:{size}:{excluded}",
            is_last=is_last,
            total_expected=total - excluded,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> WpJobManagerPosting:
        host = self._host(tenant)
        prefix = f"{host}:"
        if (
            not isinstance(posting, WpJobManagerPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.startswith(prefix)
            or not posting.external_id[len(prefix) :].isdigit()
        ):
            raise ValueError("WP Job Manager detail requires a post belonging to this source")
        item_id = posting.external_id[len(prefix) :]
        try:
            response = await self.context.get(
                f"https://{host}/wp-json/wp/v2/job-listings/{item_id}",
                operation="wpjobmanager.detail",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                try:
                    body = parse_json_bounded(exc.response.content)
                except ValueError:
                    body = None
                if isinstance(body, dict) and body.get("code") == "rest_no_route":
                    raise NotApiTenantError(
                        "WP Job Manager route not found; not an API tenant"
                    ) from exc
            raise
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a WP Job Manager job object")
        terms = await self._job_types(host)
        detailed = self._posting(data, host, terms)
        if detailed is None or detailed.external_id != posting.external_id:
            raise ConnectorParseError("WP Job Manager detail does not match the listing post")
        return detailed
