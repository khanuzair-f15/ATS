"""Public Polymer (hire.polymer.co) Public API.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/polymer.md``): the documented,
unauthenticated endpoint
``GET https://api.polymer.co/v1/hire/organizations/{slug}/jobs`` returns
``{items: [...], meta: {total, is_last, is_first, page, next_page, count,
organization_name}}`` (live capture: ``fleet-robotics``, ``total`` 1).
``GET .../jobs/{id}`` returns the job with ``description`` (HTML),
``department``, ``questions`` and ``job_application_description_url``; the
listing items carry no description, so ``fetch_detail`` is the description
route (one detail GET per posting). The separate Bearer-token Customer API
(beta) is a different surface and is not used; no tokens are involved.

Completeness is FULL by oracle reconciliation: every page carries
``meta.total`` plus ``is_last``/``next_page``, and the connector proves the
walk page by page (echoed ``page``, ``count == len(items)``,
``next_page == page + 1`` exactly when not ``is_last``, no empty non-final
page); generic ingestion reconciles discovered postings against
``total_expected`` before a listing may be called complete. A legitimately
empty board is only ``total == 0`` with ``is_last`` true and the
organization identified by a non-empty ``meta.organization_name`` — the
organization identity the verified payload always carries — so a synthetic
empty answer for an unknown slug cannot pass as an empty board; HTTP
failures (e.g. 404) surface as errors, never as empty boards. Any page
failure or count mismatch leaves the run incomplete and closes nothing.

Field honesty: ``salary_pretty`` is free text and is recorded verbatim as
``salary_raw`` (never parsed into amounts here); ``remoteness_pretty`` is
recorded verbatim as ``remote_raw`` and the ``remote_restriction_*``
constraint fields are kept in ``raw`` only — restrictions never manufacture
a remote class. There is no ``updated_at`` in the verified payload, so
``updated_at_raw`` stays ``None``. Slug discovery is the named cost of this
platform: there is no organization enumeration endpoint, so slugs come
from employer board URLs (``jobs.polymer.co/{slug}``); this connector does
not automate discovery.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape
from typing import Any
from urllib.parse import quote, urlsplit

from lxml import etree, html

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import (
    parse_html_fragment_bounded,
    parse_json_bounded,
)
from jobindex.db.enums import TransportClass


def _bounded_fragment(content: str, create_parent: str = "div") -> html.HtmlElement:
    """Parse an HTML fragment under the shared A22 streaming bounds."""
    return parse_html_fragment_bounded(content, create_parent=create_parent)


PLATFORM = "polymer"
API = "https://api.polymer.co/v1/hire/organizations"
# Runaway guards: page size is server-chosen; bound pages and total alike.
MAX_PAGES = 1000
MAX_TOTAL = 100_000
_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_BOARD = re.compile(rf"https://jobs\.polymer\.co/(?P<slug>{_SLUG_PATTERN})(?:/[0-9]+)?/?")
_RESERVED = {"www", "api", "jobs", "hire", "login", "signup"}
_CURSOR = re.compile(r"[1-9][0-9]*")


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported Polymer board and job-post URLs."""
    match = _BOARD.fullmatch(url)
    if not match or match["slug"] in _RESERVED:
        raise ValueError("Unsupported Polymer board URL")
    slug = match["slug"]
    return Tenant(slug, f"https://jobs.polymer.co/{slug}")


@dataclass(frozen=True, slots=True, kw_only=True)
class PolymerPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    listing_raw: dict[str, object] | None = None


def _text(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError(f"Expected Polymer text field: {field}")
    return value.strip() or None


def _description(content: str | None) -> str:
    if not content:
        return ""
    # Emit inert HTML containing only escaped text and breaks, as Greenhouse does.
    try:
        tree = _bounded_fragment(content, create_parent="div")
    except (etree.ParserError, ConnectorParseError) as exc:
        raise ConnectorParseError("Invalid Polymer description HTML") from exc
    for el in tree.xpath(".//script|.//style|.//template"):
        el.drop_tree()
    for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "h4", "tr"):
        el.tail = "\n" + (el.tail or "")
    lines = etree.tostring(tree, method="text", encoding="unicode").splitlines()
    return "<br>".join(escape(line.strip()) for line in lines if line.strip())


def _compose(*parts: str | None) -> str | None:
    joined = ", ".join(part for part in parts if part)
    return joined or None


def _job_id(fields: dict[str, Any]) -> str:
    job_id = fields.get("id")
    if type(job_id) is not int or job_id <= 0:
        raise ConnectorParseError("Invalid Polymer job ID")
    alias = fields.get("job_id")
    if alias is not None and alias != job_id:
        raise ConnectorParseError("Polymer job_id does not match id")
    _text(fields.get("hash_id"), "hash_id")  # validated; kept in raw only
    return str(job_id)


def _post_url(fields: dict[str, Any], slug: str, external_id: str) -> str:
    url = _text(fields.get("job_post_url"), "job_post_url")
    if not url:
        raise ConnectorParseError("Missing Polymer job_post_url")
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Polymer job_post_url") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != "jobs.polymer.co"
        or parts.username is not None
        or parts.query
        or parts.fragment
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
        or parts.path != f"/{slug}/{external_id}"
    ):
        raise ConnectorParseError("Invalid Polymer job_post_url")
    return url


def _apply_url(fields: dict[str, Any]) -> str | None:
    url = _text(fields.get("job_application_description_url"), "job_application_description_url")
    if url is None:
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Polymer apply URL") from exc
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid Polymer apply URL")
    return url


class PolymerConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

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
            raise ValueError("Polymer source and board do not match")
        return slug

    async def _read(self, url: str, operation: str) -> tuple[dict[str, Any], int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        try:
            data = parse_json_bounded(response.content)
        except ValueError as exc:
            raise ConnectorParseError("Invalid Polymer JSON") from exc
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Polymer JSON object")
        return data, response.status_code

    def _posting(
        self,
        fields: dict[str, Any],
        slug: str,
        organization: str,
        listing: dict[str, object] | None = None,
    ) -> PolymerPosting:
        external_id = _job_id(fields)
        title = _text(fields.get("title"), "title")
        if not title:
            raise ConnectorParseError("Invalid Polymer job title")
        item_org = _text(fields.get("organization_name"), "organization_name")
        if item_org is not None and item_org != organization:
            raise ConnectorParseError("Polymer item organization does not match board")
        source_url = _post_url(fields, slug, external_id)
        apply_url = _apply_url(fields)
        return PolymerPosting(
            external_id=external_id,
            title=title,
            source_url=source_url,
            apply_urls=(apply_url or source_url,),
            description_html=_description(_text(fields.get("description"), "description")),
            location_raw=_text(fields.get("display_location"), "display_location")
            or _compose(
                _text(fields.get("city"), "city"),
                _text(fields.get("state_region"), "state_region"),
                _text(fields.get("country"), "country"),
            ),
            # Free-text salary, recorded verbatim; never parsed into amounts here.
            salary_raw=_text(fields.get("salary_pretty"), "salary_pretty"),
            posted_at_raw=_text(fields.get("published_at"), "published_at"),
            company_raw=organization,
            employment_type_raw=_text(fields.get("kind_pretty"), "kind_pretty")
            or _text(fields.get("kind"), "kind"),
            remote_raw=_text(fields.get("remoteness_pretty"), "remoteness_pretty"),
            updated_at_raw=None,
            raw=fields,
            tenant_key=slug,
            source_id=self.context.config.source_id,
            listing_raw=listing,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._slug(tenant)
        if cursor is None:
            page = 1
        elif _CURSOR.fullmatch(cursor):
            page = int(cursor)
        else:
            raise ValueError("Invalid Polymer pagination cursor")
        if page > MAX_PAGES:
            raise ValueError("Polymer pagination bound exceeded")
        url = f"{API}/{quote(slug, safe='')}/jobs?page={page}"
        data, status = await self._read(url, "polymer.list")
        meta, items = data.get("meta"), data.get("items")
        if not isinstance(meta, dict) or not isinstance(items, list):
            raise ConnectorParseError("Missing Polymer listing or meta")
        total = meta.get("total")
        count = meta.get("count")
        is_last = meta.get("is_last")
        is_first = meta.get("is_first")
        next_page = meta.get("next_page")
        organization = _text(meta.get("organization_name"), "meta.organization_name")
        if (
            type(total) is not int
            or total < 0
            or type(count) is not int
            or count != len(items)
            or type(is_last) is not bool
            or type(is_first) is not bool
            or is_first != (page == 1)
            or meta.get("page") != page
            or organization is None
        ):
            raise ConnectorParseError("Invalid Polymer pagination meta")
        if total > MAX_TOTAL:
            raise ConnectorParseError("Polymer listing exceeds pagination bound")
        if is_last:
            if next_page is not None:
                raise ConnectorParseError("Polymer last page still carries next_page")
            if total == 0 and items:
                raise ConnectorParseError("Polymer zero total with items")
            if total > 0 and not items:
                raise ConnectorParseError("Empty Polymer page before total")
        else:
            if next_page != page + 1 or not items:
                raise ConnectorParseError("Polymer page inconsistent with next_page")
        if total == 0 and (page != 1 or not is_last or items):
            raise ConnectorParseError("Polymer zero total inconsistent with page")
        postings: list[PolymerPosting] = []
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid Polymer job")
            posting = self._posting(item, slug, organization)
            if posting.external_id in seen:
                raise ConnectorParseError("Duplicate Polymer job ID in page")
            seen.add(posting.external_id)
            postings.append(posting)
        return ListingPage(
            tuple(postings),
            next_cursor=None if is_last else str(page + 1),
            is_last=is_last,
            total_expected=total,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> PolymerPosting:
        slug = self._slug(tenant)
        if (
            not isinstance(posting, PolymerPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(r"[1-9][0-9]*", posting.external_id)
        ):
            raise ValueError("Polymer detail requires a posting of this source")
        url = f"{API}/{quote(slug, safe='')}/jobs/{quote(posting.external_id, safe='')}"
        data, _status = await self._read(url, "polymer.detail")
        if _job_id(data) != posting.external_id:
            raise ConnectorParseError("Polymer detail ID mismatch")
        organization = posting.company_raw or _text(
            data.get("organization_name"), "organization_name"
        )
        if organization is None:
            raise ConnectorParseError("Polymer detail has no organization")
        listing = posting.listing_raw if posting.listing_raw is not None else posting.raw
        fields = {**listing, **data}
        return self._posting(fields, slug, organization, listing=listing)
