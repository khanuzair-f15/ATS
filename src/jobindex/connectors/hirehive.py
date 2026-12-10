"""Public HireHive website-integration Jobs API.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/hirehive.md``): the documented,
unauthenticated endpoint ``GET https://{tenant}.hirehive.com/api/v2/jobs``
with ``page``/``page_size`` (1-100) returns
``{meta: {page_size, page, total_items, total_pages, has_next_page,
has_previous_page}, links, items: [...]}``. Live captures: vendor testing
tenant ``hirehive-testing-account`` (``total_items`` 11, ``total_pages`` 3 at
``page_size`` 5; page 2 distinct) and real tenant ``haworth-international``
(``total_items`` 37). ``GET /api/v2/jobs/{jobId}`` returns the same job
object the listing inlines, including ``description.html``/``description.text``.
An unknown tenant answers HTTP 404 ``{"message": "Company not found"}``
(verified on ``teamwork.hirehive.com``) — an invalid tenant, never an empty
board. The authenticated ``api.hirehive.com/v1.0`` Bearer API is a different
surface and is not used; no tokens are involved anywhere here.

Completeness is FULL by oracle reconciliation: every page carries
``meta.total_items`` and the connector proves the walk page by page (echoed
``page``/``page_size``, full non-final pages, exact final-page arithmetic
``(page-1)*page_size + len(items) == total_items`` when ``has_next_page`` is
false); generic ingestion reconciles discovered postings against
``total_expected`` before a listing may be called complete. A legitimately
empty board is only ``total_items == 0`` with a valid envelope. Any count
mismatch raises, so the run is incomplete and closes nothing.

Field honesty: ``published_date`` has last-published semantics (it moves on
re-publish), so ``posted_at_raw`` records it verbatim and is never labelled
first-published; when ``published_date`` is null (never published) the
``created_date`` is the first-seen anchor. ``updated_at_raw`` is the
``published_date`` only when it differs from ``created_date`` (a re-publish
is the only update signal; there is no separate updated field). The payload
has no remote flag and no company display name, so ``remote_raw`` and
``company_raw`` stay ``None`` — nothing is inferred from location text.
Salary comes from ``compensation_tiers`` when populated (often null/empty),
else the ``salary`` string verbatim, else ``None``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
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


PLATFORM = "hirehive"
PAGE_SIZE = 100
# Runaway guard: at most 100k postings per board (largest verified board: 37).
MAX_PAGES = 1000
MAX_TOTAL = PAGE_SIZE * MAX_PAGES
_TENANT_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_TENANT = re.compile(_TENANT_PATTERN)
_SITE = re.compile(
    rf"https://(?P<tenant>{_TENANT_PATTERN})\.hirehive\.com"
    rf"(?:/[A-Za-z0-9][A-Za-z0-9-]*)?/?"
)
_RESERVED = {"www", "api", "app", "help", "support", "mail", "hirehive"}
_JOB_ID = re.compile(r"job_[A-Za-z0-9]{1,32}")
_CURSOR = re.compile(r"[1-9][0-9]*")
_AMOUNT = re.compile(r"\d+(?:[.,]\d+)?")
_INTERVAL = re.compile(r"[A-Za-z][A-Za-z ]*")


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported HireHive career-site and job URLs."""
    match = _SITE.fullmatch(url)
    if not match or match["tenant"] in _RESERVED:
        raise ValueError("Unsupported HireHive career-site URL")
    tenant = match["tenant"]
    return Tenant(tenant, f"https://{tenant}.hirehive.com")


@dataclass(frozen=True, slots=True, kw_only=True)
class HireHivePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError(f"Expected HireHive text field: {field}")
    return value.strip() or None


def _description(content: str | None, plain: str | None) -> str:
    if content:
        # Emit inert HTML containing only escaped text and breaks, as Greenhouse does.
        try:
            tree = _bounded_fragment(content, create_parent="div")
        except (etree.ParserError, ConnectorParseError) as exc:
            raise ConnectorParseError("Invalid HireHive description HTML") from exc
        for el in tree.xpath(".//script|.//style|.//template"):
            el.drop_tree()
        for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "h4", "tr"):
            el.tail = "\n" + (el.tail or "")
        lines = etree.tostring(tree, method="text", encoding="unicode").splitlines()
        rendered = "<br>".join(escape(line.strip()) for line in lines if line.strip())
        if rendered:
            return rendered
    if plain:
        return "<br>".join(escape(line.strip()) for line in plain.splitlines() if line.strip())
    return ""


def _compose(*parts: str | None) -> str | None:
    joined = ", ".join(part for part in parts if part)
    return joined or None


def _location(item: dict[str, Any]) -> str | None:
    country = item.get("country")
    country_name: str | None = None
    if country is not None:
        if not isinstance(country, dict):
            raise ConnectorParseError("Invalid HireHive country")
        country_name = _text(country.get("name"), "country.name") or _text(
            country.get("code"), "country.code"
        )
    return _compose(
        _text(item.get("location"), "location"),
        _text(item.get("state_code"), "state_code"),
        country_name,
    )


def _employment_type(item: dict[str, Any]) -> str | None:
    kind = item.get("type")
    if kind is None:
        return None
    if not isinstance(kind, dict):
        raise ConnectorParseError("Invalid HireHive type")
    return _text(kind.get("name"), "type.name") or _text(kind.get("type"), "type.type")


def _amount(value: object, field: str) -> Decimal | None:
    if value is None:
        return None
    if type(value) is bool or not isinstance(value, (int, float, str)):
        raise ConnectorParseError(f"Invalid HireHive salary amount: {field}")
    text = str(value).strip()
    if not _AMOUNT.fullmatch(text):
        raise ConnectorParseError(f"Invalid HireHive salary amount: {field}")
    try:
        amount = Decimal(text.replace(",", "."))
    except InvalidOperation as exc:
        raise ConnectorParseError(f"Invalid HireHive salary amount: {field}") from exc
    # A non-positive bound carries no usable amount evidence.
    return amount if amount > 0 else None


def _format_amount(amount: Decimal) -> str:
    return format(amount.normalize(), "f")


def _salary_raw(item: dict[str, Any]) -> str | None:
    tiers = item.get("compensation_tiers")
    if tiers is not None:
        if not isinstance(tiers, list) or not all(isinstance(t, dict) for t in tiers):
            raise ConnectorParseError("Invalid HireHive compensation_tiers")
        for tier in tiers:
            low = _amount(tier.get("min_value"), "compensation_tiers.min_value")
            high = _amount(tier.get("max_value"), "compensation_tiers.max_value")
            currency = _text(tier.get("currency_code"), "compensation_tiers.currency_code")
            if currency is not None:
                if not re.fullmatch(r"[A-Za-z]{3}", currency):
                    raise ConnectorParseError("Invalid HireHive salary currency")
                currency = currency.upper()
            interval = _text(tier.get("interval"), "compensation_tiers.interval")
            if interval is not None:
                if not _INTERVAL.fullmatch(interval):
                    raise ConnectorParseError("Invalid HireHive salary interval")
                interval = interval.casefold().replace("_", " ")
                interval = interval[4:] if interval.startswith("per ") else interval
            if low is None and high is None:
                continue
            cur = f"{currency} " if currency else ""
            per = f" per {interval}" if interval else ""
            if low is not None and high is not None:
                lo, hi = min(low, high), max(low, high)
                if lo == hi:
                    return f"{cur}{_format_amount(lo)}{per}"
                # Repeat the currency so both amounts carry currency evidence.
                return f"{cur}{_format_amount(lo)} - {cur}{_format_amount(hi)}{per}"
            if low is not None:
                return f"from {cur}{_format_amount(low)}{per}"
            assert high is not None
            return f"up to {cur}{_format_amount(high)}{per}"
    salary = item.get("salary")
    if salary is None:
        return None
    if not isinstance(salary, str):
        raise ConnectorParseError("Invalid HireHive salary")
    return salary.strip() or None


def _hosted_url(item: dict[str, Any], tenant: str, external_id: str) -> str:
    url = _text(item.get("hosted_url"), "hosted_url")
    if not url:
        raise ConnectorParseError("Missing HireHive hosted_url")
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid HireHive hosted_url") from exc
    suffix = external_id.removeprefix("job_")
    if (
        parts.scheme != "https"
        or parts.hostname != f"{tenant}.hirehive.com"
        or parts.username is not None
        or parts.query
        or parts.fragment
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
        or not re.fullmatch(rf"/[a-z0-9][a-z0-9-]*-{re.escape(suffix)}", parts.path)
    ):
        raise ConnectorParseError("Invalid HireHive hosted_url")
    return url


class HireHiveConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _tenant(self, tenant: Tenant) -> str:
        token = discover_tenant(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or token != tenant.tenant_key
            or not _TENANT.fullmatch(token)
        ):
            raise ValueError("HireHive source and career site do not match")
        return token

    async def _read(self, url: str, operation: str) -> tuple[dict[str, Any], int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        # An unknown tenant answers 404 "Company not found"; raise_for_status
        # surfaces it as not_found, never as an empty board.
        response.raise_for_status()
        try:
            data = parse_json_bounded(response.content)
        except ValueError as exc:
            raise ConnectorParseError("Invalid HireHive JSON") from exc
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a HireHive JSON object")
        return data, response.status_code

    def _posting(self, item: dict[str, Any], tenant: str) -> HireHivePosting:
        external_id = _text(item.get("id"), "id")
        title = _text(item.get("title"), "title")
        if not external_id or not _JOB_ID.fullmatch(external_id) or not title:
            raise ConnectorParseError("Invalid HireHive job ID or title")
        description = item.get("description")
        if description is not None and not isinstance(description, dict):
            raise ConnectorParseError("Invalid HireHive description")
        description = description or {}
        published = _text(item.get("published_date"), "published_date")
        created = _text(item.get("created_date"), "created_date")
        hosted = _hosted_url(item, tenant, external_id)
        return HireHivePosting(
            external_id=external_id,
            title=title,
            source_url=hosted,
            apply_urls=(hosted,),
            description_html=_description(
                _text(description.get("html"), "description.html"),
                _text(description.get("text"), "description.text"),
            ),
            location_raw=_location(item),
            salary_raw=_salary_raw(item),
            # Last-published semantics: published_date verbatim; created_date
            # only anchors a never-published job (published_date null).
            posted_at_raw=published or created,
            company_raw=None,
            employment_type_raw=_employment_type(item),
            remote_raw=None,
            updated_at_raw=published if published and created and published != created else None,
            raw=item,
            tenant_key=tenant,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        token = self._tenant(tenant)
        if cursor is None:
            page = 1
        elif _CURSOR.fullmatch(cursor):
            page = int(cursor)
        else:
            raise ValueError("Invalid HireHive pagination cursor")
        if page > MAX_PAGES:
            raise ValueError("HireHive pagination bound exceeded")
        url = f"https://{token}.hirehive.com/api/v2/jobs?page={page}&page_size={PAGE_SIZE}"
        data, status = await self._read(url, "hirehive.list")
        meta, items = data.get("meta"), data.get("items")
        if not isinstance(meta, dict) or not isinstance(items, list):
            raise ConnectorParseError("Missing HireHive listing or meta")
        total = meta.get("total_items")
        total_pages = meta.get("total_pages")
        page_size = meta.get("page_size")
        has_next = meta.get("has_next_page")
        has_previous = meta.get("has_previous_page")
        if (
            type(total) is not int
            or total < 0
            or type(total_pages) is not int
            or total_pages < 0
            or type(page_size) is not int
            or not 1 <= page_size <= PAGE_SIZE
            or type(has_next) is not bool
            or type(has_previous) is not bool
            or meta.get("page") != page
            or has_previous != (page > 1)
        ):
            raise ConnectorParseError("Invalid HireHive pagination meta")
        if total > MAX_TOTAL:
            raise ConnectorParseError("HireHive listing exceeds pagination bound")
        if total > 0 and total_pages != -(-total // page_size):
            raise ConnectorParseError("HireHive total_pages does not match total_items")
        if len(items) > page_size:
            raise ConnectorParseError("HireHive page overruns page_size")
        if has_next:
            if page >= total_pages or len(items) != page_size:
                raise ConnectorParseError("HireHive page inconsistent with has_next_page")
        else:
            if (page - 1) * page_size + len(items) != total:
                raise ConnectorParseError("HireHive final page does not reconcile total_items")
            if total > 0 and page != total_pages:
                raise ConnectorParseError("HireHive final page is not total_pages")
        postings: list[HireHivePosting] = []
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid HireHive job")
            posting = self._posting(item, token)
            if posting.external_id in seen:
                raise ConnectorParseError("Duplicate HireHive job ID in page")
            seen.add(posting.external_id)
            postings.append(posting)
        return ListingPage(
            tuple(postings),
            next_cursor=str(page + 1) if has_next else None,
            is_last=not has_next,
            total_expected=total,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> HireHivePosting:
        token = self._tenant(tenant)
        if (
            not isinstance(posting, HireHivePosting)
            or posting.tenant_key != token
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("HireHive detail requires a posting of this source")
        url = f"https://{token}.hirehive.com/api/v2/jobs/{quote(posting.external_id, safe='')}"
        data, _status = await self._read(url, "hirehive.detail")
        detail = self._posting(data, token)
        if detail.external_id != posting.external_id:
            raise ConnectorParseError("HireHive detail ID mismatch")
        return detail
