"""Public Breezy HR careers feed. Network access is restricted to the tenant's breezy.hr host.

Protocol (verified 2026-12-07 against a live public board and Breezy's developer docs):
``GET https://{tenant}.breezy.hr/json`` returns a JSON array of published positions
(``id``, ``friendly_id``, ``name``, ``url``, ``published_date``, ``type``, ``location``,
``department``, ``salary``, ``company``, ``locations``) in a single response. The
listing carries no description; ``GET https://{tenant}.breezy.hr/p/{friendly_id}``
returns the position page whose schema.org ``JobPosting`` JSON-LD (fallback: the
``div.description`` block) carries the full description. Both endpoints are
unauthenticated public reads. Breezy's authenticated v3 API (``api.breezy.hr``,
PAT/signin token, 100 requests/minute/token) is not used. A subdomain with no board
answers 403, which surfaces as a blocked HTTP error, never as an empty listing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from html import escape
from typing import Any
from urllib.parse import urlsplit

from lxml import etree, html

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import (
    parse_html_bounded,
    parse_html_fragment_bounded,
    parse_json_bounded,
)
from jobindex.db.enums import TransportClass


def _bounded_fragment(content: str, create_parent: str = "div") -> html.HtmlElement:
    """Parse an HTML fragment under the shared A22 streaming bounds."""
    return parse_html_fragment_bounded(content, create_parent=create_parent)


def _bounded_document(content: bytes) -> html.HtmlElement:
    """Parse an HTML document under the shared A22 streaming bounds."""
    return parse_html_bounded(content)


PLATFORM = "breezyhr"
_TENANT_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_RESERVED_TENANTS = {"api", "app", "blog", "developer", "help", "mail", "status", "support", "www"}
_BOARD = re.compile(
    rf"https://(?P<tenant>{_TENANT_PATTERN})\.breezy\.hr"
    r"(?:/p/(?P<friendly>[a-z0-9][a-z0-9-]{0,255}))?/?"
)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
_FRIENDLY_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,255}")
_POSITION_PATH = re.compile(r"/p/(?P<friendly>[a-z0-9][a-z0-9-]{0,255})/?")
_MAX_DETAIL_BYTES = 5_000_000


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported hosted board and position URLs."""
    match = _BOARD.fullmatch(url)
    if not match or match["tenant"] in _RESERVED_TENANTS:
        raise ValueError("Unsupported Breezy HR board URL")
    tenant = match["tenant"]
    return Tenant(tenant, f"https://{tenant}.breezy.hr/")


@dataclass(frozen=True, slots=True, kw_only=True)
class BreezyPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    friendly_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Breezy text field")
    return value.strip() or None


def _id_text(value: object, pattern: re.Pattern[str], label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError(f"Invalid Breezy {label}")
    text = value.strip()
    if not text:
        return None
    if not pattern.fullmatch(text):
        raise ConnectorParseError(f"Invalid Breezy {label}")
    return text


def _named(value: object) -> str | None:
    """Display name from a string or a ``{name, id}`` object."""
    if value is None or isinstance(value, str):
        return _text(value)
    if isinstance(value, dict):
        return _text(value.get("name")) or _text(value.get("id"))
    raise ConnectorParseError("Invalid Breezy named field")


def _location(item: dict[str, Any]) -> tuple[str | None, str | None]:
    loc = item.get("location")
    if loc is None and item.get("locations") is not None:
        locations = item["locations"]
        if not isinstance(locations, list) or not all(
            isinstance(entry, dict) for entry in locations
        ):
            raise ConnectorParseError("Invalid Breezy locations")
        loc = next(
            (entry for entry in locations if entry.get("primary") is True),
            locations[0] if locations else None,
        )
    if loc is None:
        return None, None
    if isinstance(loc, str):
        return _text(loc), None
    if not isinstance(loc, dict):
        raise ConnectorParseError("Invalid Breezy location")
    composed = ", ".join(
        part
        for part in (_named(loc.get("city")), _named(loc.get("state")), _named(loc.get("country")))
        if part
    )
    is_remote = loc.get("is_remote")
    if is_remote is not None and not isinstance(is_remote, bool):
        raise ConnectorParseError("Invalid Breezy remote flag")
    remote_raw = None
    if is_remote is True:
        details = loc.get("remote_details")
        label = None
        if isinstance(details, dict):
            label = _text(details.get("label")) or _text(details.get("value"))
        elif details is not None:
            label = _text(details)
        remote_raw = label or "Remote"
    return _text(loc.get("name")) or composed or None, remote_raw


def _position_url(
    value: object, tenant: str, friendly_id: str | None, external_id: str
) -> tuple[str, str]:
    """Validate the payload URL against this tenant and rebuild it canonically."""
    url = _text(value)
    if url is None:
        if friendly_id is None:
            raise ConnectorParseError("Missing Breezy position URL")
        return f"https://{tenant}.breezy.hr/p/{friendly_id}", friendly_id
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Breezy position URL") from exc
    match = _POSITION_PATH.fullmatch(parts.path)
    if (
        parts.scheme != "https"
        or parts.hostname != f"{tenant}.breezy.hr"
        or port is not None
        or parts.username is not None
        or parts.password is not None
        or parts.fragment
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
        or not match
    ):
        raise ConnectorParseError("Invalid Breezy position URL")
    found = match["friendly"]
    if friendly_id is not None and found != friendly_id:
        raise ConnectorParseError("Breezy position URL does not match friendly_id")
    if found != external_id and not found.startswith(external_id + "-"):
        raise ConnectorParseError("Breezy position URL does not match position ID")
    return f"https://{tenant}.breezy.hr/p/{found}", found


def _description(content: str | None) -> str:
    if not content:
        return ""
    # Emit inert HTML containing only escaped text and breaks.
    try:
        tree = _bounded_fragment(content, create_parent="div")
    except (etree.ParserError, ConnectorParseError, ValueError) as exc:
        raise ConnectorParseError("Invalid Breezy description HTML") from exc
    for el in tree.xpath(".//script|.//style|.//template"):
        el.drop_tree()
    for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "tr"):
        el.tail = "\n" + (el.tail or "")
    lines = etree.tostring(tree, method="text", encoding="unicode").splitlines()
    return "<br>".join(escape(line.strip()) for line in lines if line.strip())


def _job_posting(data: object) -> dict[str, Any] | None:
    if isinstance(data, dict):
        if data.get("@type") == "JobPosting":
            return data
        graph = data.get("@graph")
        if isinstance(graph, list):
            for entry in graph:
                if (found := _job_posting(entry)) is not None:
                    return found
    elif isinstance(data, list):
        for entry in data:
            if (found := _job_posting(entry)) is not None:
                return found
    return None


def _check_detail_identity(ld: dict[str, Any], tenant: str, posting: BreezyPosting) -> None:
    value = ld.get("url")
    if value is None:
        return
    if not isinstance(value, str):
        raise ConnectorParseError("Invalid Breezy detail URL")
    try:
        parts = urlsplit(value.strip())
    except ValueError as exc:
        raise ConnectorParseError("Invalid Breezy detail URL") from exc
    match = _POSITION_PATH.fullmatch(parts.path)
    if parts.hostname != f"{tenant}.breezy.hr" or not match:
        raise ConnectorParseError("Breezy detail ID mismatch")
    found = match["friendly"]
    if found != posting.friendly_id and not found.startswith(posting.external_id + "-"):
        raise ConnectorParseError("Breezy detail ID mismatch")


def _detail(content: bytes, tenant: str, posting: BreezyPosting) -> tuple[dict[str, Any], str]:
    """Extract the description (and JSON-LD, when present) from a position page.

    A JSON body variant is accepted defensively; the documented page is HTML
    carrying a ``JobPosting`` JSON-LD block and a ``div.description`` block.
    """
    stripped = content.strip()
    if stripped.startswith(b"{"):
        try:
            data = parse_json_bounded(stripped)
        except ValueError:
            data = None
        if isinstance(data, dict) and isinstance(data.get("description"), str):
            raw_id = _id_text(data.get("id"), _ID, "position ID")
            raw_friendly = _id_text(data.get("friendly_id"), _FRIENDLY_ID, "friendly_id")
            if raw_id is not None and raw_id != posting.external_id:
                raise ConnectorParseError("Breezy detail ID mismatch")
            if raw_friendly is not None and raw_friendly != posting.friendly_id:
                raise ConnectorParseError("Breezy detail ID mismatch")
            return {}, data["description"]
    try:
        tree = _bounded_document(content)
    except (etree.ParserError, ConnectorParseError, ValueError) as exc:
        raise ConnectorParseError("Invalid Breezy position page") from exc
    ld: dict[str, Any] | None = None
    for script in tree.iter("script"):
        if script.get("type") != "application/ld+json":
            continue
        try:
            ld = _job_posting(
                parse_json_bounded("".join(t for t in script.itertext() if isinstance(t, str)))
            )
        except ValueError:
            continue
        if ld is not None:
            break
    if ld is not None:
        _check_detail_identity(ld, tenant, posting)
        description = ld.get("description")
        if isinstance(description, str) and description.strip():
            return ld, description
    for node in tree.iter("div"):
        if "description" in (node.get("class") or "").split():
            return ld or {}, etree.tostring(node, encoding="unicode")
    raise ConnectorParseError("Breezy position page carries no description")


def _ld_text(ld: dict[str, Any], key: str) -> str | None:
    value = ld.get(key)
    return value.strip() or None if isinstance(value, str) else None


def _ld_part(value: object) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        return _ld_part(value.get("name"))
    return None


def _ld_location(ld: dict[str, Any]) -> str | None:
    loc = ld.get("jobLocation")
    if isinstance(loc, list):
        loc = next((entry for entry in loc if isinstance(entry, dict)), None)
    if not isinstance(loc, dict):
        return None
    address = loc.get("address")
    if not isinstance(address, dict):
        return None
    parts = (
        _ld_part(address.get(key)) for key in ("addressLocality", "addressRegion", "addressCountry")
    )
    return ", ".join(part for part in parts if part) or None


class BreezyConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _tenant_key(self, tenant: Tenant) -> str:
        key = discover_tenant(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or key != tenant.tenant_key
        ):
            raise ValueError("Breezy source and board do not match")
        return key

    def _posting(self, item: dict[str, Any], tenant: str) -> BreezyPosting:
        friendly_id = _id_text(item.get("friendly_id"), _FRIENDLY_ID, "friendly_id")
        external_id = _id_text(item.get("id"), _ID, "position ID") or friendly_id
        if external_id is None:
            raise ConnectorParseError("Missing Breezy position ID")
        title = _text(item.get("name")) or _text(item.get("title"))
        if not title:
            raise ConnectorParseError("Invalid Breezy position title")
        source_url, friendly_id = _position_url(item.get("url"), tenant, friendly_id, external_id)
        location_raw, remote_raw = _location(item)
        salary = item.get("salary")
        if isinstance(salary, dict):
            salary_raw = None  # Structured salary stays verbatim in raw for normalization.
        elif salary is None or isinstance(salary, str):
            salary_raw = _text(salary)
        else:
            raise ConnectorParseError("Invalid Breezy salary")
        description = item.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid Breezy description")
        return BreezyPosting(
            external_id=external_id,
            title=title,
            source_url=source_url,
            # The hosted position page is Breezy's application entry; /json
            # documents no separate apply URL.
            apply_urls=(source_url,),
            description_html=_description(description),
            location_raw=location_raw,
            salary_raw=salary_raw,
            posted_at_raw=_text(item.get("published_date")),
            updated_at_raw=_text(item.get("updated_date")),
            company_raw=_named(item.get("company")),
            employment_type_raw=_named(item.get("type")),
            remote_raw=remote_raw,
            raw=item,
            tenant_key=tenant,
            source_id=self.context.config.source_id,
            friendly_id=friendly_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        tenant_key = self._tenant_key(tenant)
        if cursor is not None:
            raise ValueError("Breezy board listings have no cursor")
        response = await self.context.get(
            f"https://{tenant_key}.breezy.hr/json", operation="breezyhr.list", public_read=True
        )
        response.raise_for_status()
        try:
            data = parse_json_bounded(response.content)
        except ValueError as exc:
            raise ConnectorParseError("Invalid Breezy JSON listing") from exc
        if not isinstance(data, list):
            raise ConnectorParseError("Expected a Breezy JSON array")
        posts: dict[str, BreezyPosting] = {}
        for item in data:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid Breezy position")
            posting = self._posting(item, tenant_key)
            previous = posts.setdefault(posting.external_id, posting)
            if previous.raw != posting.raw:
                raise ConnectorParseError("Conflicting duplicate Breezy position")
        return ListingPage(
            tuple(posts.values()),
            is_last=True,
            total_expected=len(data),
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> BreezyPosting:
        tenant_key = self._tenant_key(tenant)
        if (
            not isinstance(posting, BreezyPosting)
            or posting.tenant_key != tenant_key
            or posting.source_id != self.context.config.source_id
            or not _FRIENDLY_ID.fullmatch(posting.friendly_id)
        ):
            raise ValueError("Breezy detail requires a position belonging to this source")
        # One bounded same-origin GET; the URL is built from the tenant and the
        # posting's own friendly_id, never taken from payload text.
        response = await self.context.get(
            f"https://{tenant_key}.breezy.hr/p/{posting.friendly_id}",
            operation="breezyhr.detail",
            public_read=True,
        )
        response.raise_for_status()
        if len(response.content) > _MAX_DETAIL_BYTES:
            raise ConnectorParseError("Breezy position page too large")
        ld, description = _detail(response.content, tenant_key, posting)
        return replace(
            posting,
            description_html=_description(description),
            posted_at_raw=posting.posted_at_raw or _ld_text(ld, "datePosted"),
            employment_type_raw=posting.employment_type_raw or _ld_text(ld, "employmentType"),
            company_raw=posting.company_raw or _ld_part(ld.get("hiringOrganization")),
            location_raw=posting.location_raw or _ld_location(ld),
            remote_raw=posting.remote_raw
            or ("Remote" if ld.get("jobLocationType") == "TELECOMMUTE" else None),
        )
