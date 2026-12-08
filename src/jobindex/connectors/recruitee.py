"""Public Recruitee Careers Site API.

Network access is restricted to the tenant origin
``https://{company}.recruitee.com``; the only request issued is
``GET /api/offers/``, which returns every published offer for the company
in a single response, including the full description HTML. The endpoint
needs no authorization today (Recruitee documents a careers-site token
requirement from 2027-02-10; see the fixture README). Rate limits for the
public careers-site surface are undocumented; the shared ConnectorContext
rate limiter and Retry-After handling apply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from html import escape
from typing import Any
from urllib.parse import urlsplit

from lxml import etree, html

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import AccessRestricted, ConnectorContext, ConnectorParseError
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


PLATFORM = "recruitee"
_COMPANY = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_RESERVED = {"www", "api", "app", "docs", "apidocs", "help", "support", "mail", "ftp", "recruitee"}
_SITE = re.compile(rf"https://(?P<company>{_COMPANY})\.recruitee\.com(?:/o/[a-z0-9][a-z0-9-]*)?/?")
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*")
_UTC_SPACE = re.compile(r"(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) UTC")
_AMOUNT = re.compile(r"\d+(?:[.,]\d+)?")
_CURRENCY_SYMBOL = {"€", "£", "$", "¥", "₹", "₽", "₩"}


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported Recruitee careers-site and offer URLs."""
    match = _SITE.fullmatch(url)
    if not match or match["company"] in _RESERVED:
        raise ValueError("Unsupported Recruitee careers-site URL")
    company = match["company"]
    return Tenant(company, f"https://{company}.recruitee.com")


@dataclass(frozen=True, slots=True, kw_only=True)
class RecruiteePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    slug: str | None = None


def _text(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError(f"Expected Recruitee text field: {field}")
    return value.strip() or None


def _bool(value: object, field: str) -> bool | None:
    if value is None:
        return None
    if type(value) is not bool:
        raise ConnectorParseError(f"Expected Recruitee boolean field: {field}")
    return value


def _timestamp(value: object, field: str) -> str | None:
    text = _text(value, field)
    if text is None:
        return None
    # Recruitee emits "2026-12-02 10:49:23 UTC"; rewrite that one explicit
    # UTC form to ISO 8601 so normalization can parse the instant. The
    # verbatim string stays in `raw`.
    match = _UTC_SPACE.fullmatch(text)
    return f"{match[1]}T{match[2]}+00:00" if match else text


def _url(value: object, field: str) -> str | None:
    url = _text(value, field)
    if url is None:
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError(f"Invalid Recruitee URL: {field}") from exc
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError(f"Invalid Recruitee URL: {field}")
    return url


def _description(content: str | None) -> str:
    if not content:
        return ""
    # Emit inert HTML containing only escaped text and breaks, as Greenhouse does.
    try:
        tree = _bounded_fragment(content, create_parent="div")
    except etree.ParserError as exc:
        raise ConnectorParseError("Invalid Recruitee description HTML") from exc
    for el in tree.xpath(".//script|.//style|.//template"):
        el.drop_tree()
    for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "h4", "tr"):
        el.tail = "\n" + (el.tail or "")
    lines = etree.tostring(tree, method="text", encoding="unicode").splitlines()
    return "<br>".join(escape(line.strip()) for line in lines if line.strip())


def _compose(*parts: str | None) -> str | None:
    joined = ", ".join(part for part in parts if part)
    return joined or None


def _location(fields: dict[str, Any]) -> str | None:
    location = _text(fields.get("location"), "location")
    if location:
        return location
    composed = _compose(
        _text(fields.get("city"), "city"),
        _text(fields.get("state_name"), "state_name")
        or _text(fields.get("state_code"), "state_code"),
        _text(fields.get("country"), "country")
        or _text(fields.get("country_code"), "country_code"),
    )
    if composed:
        return composed
    locations = fields.get("locations")
    if locations is None:
        return None
    if not isinstance(locations, list) or not all(isinstance(x, dict) for x in locations):
        raise ConnectorParseError("Invalid Recruitee locations")
    if not locations:
        return None
    first = locations[0]
    return _compose(
        _text(first.get("city"), "locations.city"),
        _text(first.get("state"), "locations.state")
        or _text(first.get("state_code"), "locations.state_code"),
        _text(first.get("country"), "locations.country")
        or _text(first.get("country_code"), "locations.country_code"),
    )


def _remote_raw(fields: dict[str, Any]) -> str | None:
    # Explicit work-mode booleans only; no true flag -> None so normalization
    # may still use location/title markers. Conflicting true flags are kept
    # joined so normalization resolves them to UNKNOWN instead of guessing.
    tokens = [
        token
        for token, field in (("remote", "remote"), ("hybrid", "hybrid"), ("onsite", "on_site"))
        if _bool(fields.get(field), field)
    ]
    return " ".join(tokens) or None


def _amount(value: object, field: str) -> Decimal | None:
    if value is None:
        return None
    if type(value) is bool or not isinstance(value, (int, float, str)):
        raise ConnectorParseError(f"Invalid Recruitee salary amount: {field}")
    text = str(value).strip()
    if not _AMOUNT.fullmatch(text):
        raise ConnectorParseError(f"Invalid Recruitee salary amount: {field}")
    try:
        amount = Decimal(text.replace(",", "."))
    except InvalidOperation as exc:
        raise ConnectorParseError(f"Invalid Recruitee salary amount: {field}") from exc
    # A non-positive bound carries no usable amount evidence.
    return amount if amount > 0 else None


def _format_amount(amount: Decimal) -> str:
    return format(amount.normalize(), "f")


def _salary_raw(fields: dict[str, Any]) -> str | None:
    salary = fields.get("salary")
    if salary is None:
        return None
    if not isinstance(salary, dict):
        raise ConnectorParseError("Invalid Recruitee salary")
    low = _amount(salary.get("min"), "salary.min")
    high = _amount(salary.get("max"), "salary.max")
    if low is None and high is None:
        return None
    currency = _text(salary.get("currency"), "salary.currency")
    if currency is not None:
        if re.fullmatch(r"[A-Za-z]{3}", currency):
            currency = currency.upper()
        elif currency not in _CURRENCY_SYMBOL:
            raise ConnectorParseError("Invalid Recruitee salary currency")
    period = _text(salary.get("period"), "salary.period")
    if period is not None:
        if not re.fullmatch(r"[A-Za-z][A-Za-z ]*", period):
            raise ConnectorParseError("Invalid Recruitee salary period")
        period = period.casefold().replace("_", " ")
        period = period[4:] if period.startswith("per ") else period
    cur = f"{currency} " if currency else ""
    per = f" per {period}" if period else ""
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


class RecruiteeConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _company(self, tenant: Tenant) -> str:
        company = discover_tenant(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or company != tenant.tenant_key
        ):
            raise ValueError("Recruitee source and careers site do not match")
        return company

    async def _read(self, url: str, operation: str) -> tuple[dict[str, Any], int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Recruitee JSON object")
        if self.context.config.detect_access_challenges and "offers" not in data:
            restriction = " ".join(
                str(data.get(k, ""))[:512].casefold()
                for k in ("error", "message", "status", "challenge", "code")
            )
            if data.get("captcha_required") or any(
                marker in restriction
                for marker in (
                    "captcha",
                    "access denied",
                    "access_denied",
                    "forbidden",
                    "unauthorized",
                    "authentication required",
                    "login required",
                )
            ):
                raise AccessRestricted("Public careers-site access restricted")
        return data, response.status_code

    def _posting(self, data: dict[str, Any], company: str) -> RecruiteePosting:
        offer_id = data.get("id")
        title = _text(data.get("title"), "title")
        if type(offer_id) is not int or offer_id <= 0 or not title:
            raise ConnectorParseError("Invalid Recruitee offer ID or title")
        slug = _text(data.get("slug"), "slug")
        if slug is not None and not _SLUG.fullmatch(slug):
            raise ConnectorParseError("Invalid Recruitee offer slug")
        source_url = _url(data.get("careers_url"), "careers_url")
        # Custom-domain careers URLs stay in raw; the canonical source URL
        # is the tenant's recruitee.com posting page (URL-policy host).
        if slug is not None and (
            source_url is None
            or not (urlsplit(source_url).hostname or "").endswith(".recruitee.com")
        ):
            source_url = f"https://{company}.recruitee.com/o/{slug}"
        if source_url is None:
            raise ConnectorParseError("Recruitee offer has no careers URL or slug")
        apply_url = _url(data.get("careers_apply_url"), "careers_apply_url")
        _text(data.get("requirements"), "requirements")  # validated; kept in raw only
        return RecruiteePosting(
            external_id=str(offer_id),
            title=title,
            source_url=source_url,
            apply_urls=(apply_url,) if apply_url else (),
            description_html=_description(_text(data.get("description"), "description")),
            location_raw=_location(data),
            salary_raw=_salary_raw(data),
            posted_at_raw=_timestamp(data.get("published_at"), "published_at")
            or _timestamp(data.get("created_at"), "created_at"),
            company_raw=_text(data.get("company_name"), "company_name"),
            employment_type_raw=_text(data.get("employment_type_code"), "employment_type_code"),
            remote_raw=_remote_raw(data),
            updated_at_raw=_timestamp(data.get("updated_at"), "updated_at"),
            raw=data,
            tenant_key=company,
            source_id=self.context.config.source_id,
            slug=slug,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        company = self._company(tenant)
        if cursor is not None:
            raise ValueError("Recruitee offer listings have no cursor")
        data, status = await self._read(
            f"https://{company}.recruitee.com/api/offers/", "recruitee.list"
        )
        offers = data.get("offers")
        if not isinstance(offers, list):
            raise ConnectorParseError("Missing Recruitee offers list")
        posts: dict[str, RecruiteePosting] = {}
        for offer in offers:
            if not isinstance(offer, dict):
                raise ConnectorParseError("Invalid Recruitee offer")
            posting = self._posting(offer, company)
            previous = posts.setdefault(posting.external_id, posting)
            if previous.raw != posting.raw:
                raise ConnectorParseError("Conflicting duplicate Recruitee offer")
        return ListingPage(
            tuple(posts.values()),
            is_last=True,
            total_expected=len(posts),
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> RecruiteePosting:
        """Return the posting as-is.

        The offers listing already carries the full description and
        requirements, and the per-offer endpoint returns the same record,
        so a second request would add load without new evidence.
        """
        company = self._company(tenant)
        if (
            not isinstance(posting, RecruiteePosting)
            or posting.tenant_key != company
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(r"[1-9][0-9]*", posting.external_id)
        ):
            raise ValueError("Recruitee detail requires a post belonging to this source")
        return posting
