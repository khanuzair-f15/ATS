"""Public Lever Postings API. Network access is restricted to the fixed API origins.

Completeness (spec §3/§4): the listing is fetched as a ``limit``/``skip``
loop (``PAGE`` = 100) that ends only on a short page; that termination is
the exhaustion proof behind ``Completeness.FULL``, because the API exposes
no total field and a single unpaginated fetch cannot rule out a future
silent cap. Pages are cursor-driven (cursor = skip offset) so generic
ingestion persists progress per page; the connector keeps loop-scoped
dedupe state (external_id -> raw digest) so identical cross-page
duplicates collapse and conflicting duplicates fail the run. A loop
resumed in a fresh connector instance has no dedupe state, so its
``total_expected`` undercounts and ingestion reconciliation marks the
run incomplete — a half-finished loop is never closure evidence (spec
§7); the next fresh run re-proves completeness.

Region (spec §1/§2): ``global`` boards live on ``api.lever.co`` /
``jobs.lever.co``; EU boards on ``api.eu.lever.co`` / ``jobs.eu.lever.co``.
Region comes from tenant config (``region``) or the entry-URL host; a
config/host mismatch is a hard error and the region never switches
mid-run. Descriptions compose ``description`` + ``lists`` +
``additional`` (spec §5), appending parts whose text is not already in
``description``, then sanitize to inert HTML. The detail endpoint is
used only to repair a posting whose listing description is empty
(spec §9).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from typing import Any
from urllib.parse import urlsplit

from lxml import etree, html

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import check_tree_bounds, parse_json_bounded
from jobindex.db.enums import TransportClass


def _bounded_fragment(content: str, create_parent: str = "div") -> html.HtmlElement:
    """Parse an HTML fragment under the shared A22 tree bounds."""
    tree = html.fragment_fromstring(content, create_parent=create_parent)
    check_tree_bounds(tree)
    return tree


def _bounded_document(content: bytes) -> html.HtmlElement:
    """Parse an HTML document under the shared A22 tree bounds."""
    tree = html.fromstring(content)
    check_tree_bounds(tree)
    return tree


PLATFORM = "leverco"
PAGE = 100
MAX_PAGES = 1000
_HOSTS = {
    "global": ("api.lever.co", "jobs.lever.co"),
    "eu": ("api.eu.lever.co", "jobs.eu.lever.co"),
}
_INTERVALS = {
    "per-year-salary": "per year",
    "per-month-salary": "per month",
    "per-hour-salary": "per hour",
    "per-week-salary": "per week",
}
_SITE_SLUG_PATTERN = r"[a-z0-9][a-z0-9_-]{0,127}"
_SITE = re.compile(
    r"https://(?P<host>jobs(?:\.eu)?\.lever\.co)/"
    rf"(?P<site>{_SITE_SLUG_PATTERN})"
    r"(?:/[a-z0-9][a-z0-9-]{0,127}(?:/apply)?)?/?"
)
_CURSOR = re.compile(r"0|[1-9][0-9]*")


def discover_site(url: str) -> Tenant:
    """Canonical identity for supported hosted site and posting URLs."""
    match = _SITE.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Lever site URL")
    return Tenant(match["site"], f"https://{match['host']}/{match['site']}")


@dataclass(frozen=True, slots=True, kw_only=True)
class LeverPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Lever text field")
    return value.strip() or None


def _parse_html(content: str) -> Any:
    try:
        return _bounded_fragment(content, create_parent="div")
    except etree.ParserError as exc:
        raise ConnectorParseError("Invalid Lever description HTML") from exc


def _plain_text(content: str | None) -> str:
    """Whitespace-normalized, casefolded text of an HTML fragment."""
    if not content:
        return ""
    tree = _parse_html(content)
    for el in tree.xpath(".//script|.//style|.//template"):
        el.drop_tree()
    text = etree.tostring(tree, method="text", encoding="unicode")
    return " ".join(text.split()).casefold()


def _description(content: str | None) -> str:
    if not content:
        return ""
    # Emit inert HTML containing only escaped text and breaks, like Greenhouse.
    tree = _parse_html(content)
    for el in tree.xpath(".//script|.//style|.//template"):
        el.drop_tree()
    for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "tr"):
        el.tail = "\n" + (el.tail or "")
    lines = etree.tostring(tree, method="text", encoding="unicode").splitlines()
    return "<br>".join(escape(line.strip()) for line in lines if line.strip())


def _composed_description(data: dict[str, Any]) -> str:
    """``description`` plus ``lists``/``additional`` parts not already in it (spec §5)."""
    description = _text(data.get("description"))
    description_text = _plain_text(description)
    parts = [description] if description else []
    lists = data.get("lists")
    if lists is not None:
        if not isinstance(lists, list):
            raise ConnectorParseError("Invalid Lever lists")
        for item in lists:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid Lever lists")
            heading, content = _text(item.get("text")), _text(item.get("content"))
            probe = _plain_text(content) or (heading.casefold() if heading else "")
            if not probe or probe in description_text:
                continue
            if heading:
                parts.append(f"<h3>{escape(heading)}</h3>")
            if content:
                parts.append(content)
    additional = _text(data.get("additional"))
    if additional and _plain_text(additional) not in description_text:
        parts.append(additional)
    return _description("".join(parts) or None)


def _posting_url(
    value: object, site: str, external_id: str, suffix: str, host: str
) -> str | None:
    url = _text(value)
    if not url:
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Lever posting URL") from exc
    expected = f"/{site}/{external_id}{suffix}"
    if (
        parts.scheme != "https"
        or parts.hostname != host
        or parts.username is not None
        or parts.path not in {expected, expected + "/"}
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid Lever posting URL")
    return url


def _salary_bound(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ConnectorParseError("Invalid Lever salaryRange bound")
    if value < 0:
        raise ConnectorParseError("Invalid Lever salaryRange bound")
    return f"{value:g}"


def _salary_raw(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ConnectorParseError("Invalid Lever salaryRange")
    low, high = _salary_bound(value.get("min")), _salary_bound(value.get("max"))
    bounds = f"{low}-{high}" if low and high else low or high
    interval = _text(value.get("interval"))
    if interval:
        interval = _INTERVALS.get(interval.casefold(), interval)
    parts = [bounds, _text(value.get("currency")), interval]
    return " ".join(part for part in parts if part) or None


def _posted_at_raw(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConnectorParseError("Invalid Lever createdAt")
    try:
        posted = datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise ConnectorParseError("Invalid Lever createdAt") from exc
    return posted.isoformat().replace("+00:00", "Z")


def _location_raw(categories: dict[str, Any]) -> str | None:
    locations = categories.get("allLocations")
    if locations is not None:
        if not isinstance(locations, list):
            raise ConnectorParseError("Invalid Lever allLocations")
        entries = [entry for entry in (_text(item) for item in locations) if entry]
        if len(entries) > 1:
            return "; ".join(entries)
    return _text(categories.get("location"))


def _company_raw(tenant: Tenant) -> str | None:
    # The postings payload carries no company name; only tenant config may supply one.
    value = tenant.config.get("company_name")
    return value.strip() if isinstance(value, str) and value.strip() else None


def _raw_digest(raw: dict[str, object]) -> str:
    canonical = json.dumps(raw, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class LeverConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._seen: dict[str, str] = {}

    def _site_region(self, tenant: Tenant) -> tuple[str, str]:
        discovered = discover_site(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered.tenant_key != tenant.tenant_key
        ):
            raise ValueError("Lever source and site do not match")
        host_region = "eu" if urlsplit(tenant.entry_url).hostname == _HOSTS["eu"][1] else "global"
        configured = tenant.config.get("region")
        if configured is None:
            return discovered.tenant_key, host_region
        if not isinstance(configured, str) or configured.strip().casefold() not in _HOSTS:
            raise ValueError("Invalid Lever region config")
        region = configured.strip().casefold()
        if region != host_region:
            raise ValueError("Lever region config does not match entry URL host")
        return discovered.tenant_key, region

    def _posting(
        self, data: dict[str, Any], site: str, host: str, company: str | None
    ) -> LeverPosting:
        external_id = _text(data.get("id"))
        title = _text(data.get("text"))
        if not external_id or not title or any(c.isspace() for c in external_id):
            raise ConnectorParseError("Invalid Lever posting ID or title")
        source_url = _posting_url(data.get("hostedUrl"), site, external_id, "", host)
        if not source_url:
            raise ConnectorParseError("Missing Lever hostedUrl")
        apply_url = _posting_url(data.get("applyUrl"), site, external_id, "/apply", host)
        categories = data.get("categories")
        if categories is not None and not isinstance(categories, dict):
            raise ConnectorParseError("Invalid Lever categories")
        categories = categories or {}
        return LeverPosting(
            external_id=external_id,
            title=title,
            source_url=source_url,
            apply_urls=(apply_url,) if apply_url else (),
            description_html=_composed_description(data),
            location_raw=_location_raw(categories),
            salary_raw=_salary_raw(data.get("salaryRange")),
            posted_at_raw=_posted_at_raw(data.get("createdAt")),
            company_raw=company,
            employment_type_raw=_text(categories.get("commitment")),
            remote_raw=_text(data.get("workplaceType")),
            raw=data,
            tenant_key=site,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        site, region = self._site_region(tenant)
        api_host, jobs_host = _HOSTS[region]
        if cursor is None:
            offset = 0
        elif _CURSOR.fullmatch(cursor):
            offset = int(cursor)
        else:
            raise ValueError("Invalid Lever pagination cursor")
        if offset % PAGE or offset > PAGE * MAX_PAGES:
            raise ValueError("Invalid Lever pagination cursor")
        if offset == 0:
            self._seen = {}
        response = await self.context.get(
            f"https://{api_host}/v0/postings/{site}?mode=json&limit={PAGE}&skip={offset}",
            operation="leverco.list",
            public_read=True,
        )
        response.raise_for_status()
        try:
            data = parse_json_bounded(response.content)
        except ValueError as exc:
            raise ConnectorParseError("Invalid Lever JSON") from exc
        if not isinstance(data, list):
            raise ConnectorParseError("Expected a Lever JSON array")
        page_number = offset // PAGE + 1
        if len(data) >= PAGE and page_number > MAX_PAGES:
            raise ConnectorParseError("Lever pagination runaway guard tripped")
        company = _company_raw(tenant)
        postings: list[LeverPosting] = []
        for item in data:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid Lever posting")
            posting = self._posting(item, site, jobs_host, company)
            digest = _raw_digest(posting.raw)
            previous = self._seen.get(posting.external_id)
            if previous is not None:
                if previous != digest:
                    raise ConnectorParseError("Conflicting duplicate Lever posting")
                continue
            self._seen[posting.external_id] = digest
            postings.append(posting)
        is_last = len(data) < PAGE
        return ListingPage(
            tuple(postings),
            next_cursor=None if is_last else str(offset + PAGE),
            is_last=is_last,
            total_expected=len(self._seen) if is_last else None,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> LeverPosting:
        site, region = self._site_region(tenant)
        api_host, jobs_host = _HOSTS[region]
        if (
            not isinstance(posting, LeverPosting)
            or posting.tenant_key != site
            or posting.source_id != self.context.config.source_id
        ):
            raise ValueError("Lever detail requires a posting belonging to this source")
        # Listings carry the full description; the detail endpoint only
        # repairs a posting whose listing description came back empty.
        if posting.description_html:
            return posting
        response = await self.context.get(
            f"https://{api_host}/v0/postings/{site}/{posting.external_id}?mode=json",
            operation="leverco.detail",
            public_read=True,
        )
        response.raise_for_status()
        try:
            data = parse_json_bounded(response.content)
        except ValueError as exc:
            raise ConnectorParseError("Invalid Lever JSON") from exc
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Lever JSON object")
        detailed = self._posting(data, site, jobs_host, _company_raw(tenant))
        if detailed.external_id != posting.external_id:
            raise ConnectorParseError("Lever detail ID mismatch")
        return detailed
