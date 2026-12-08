"""Public Greenhouse Job Board API. Network access is restricted to the fixed API origin.

Pay enrichment (spec §5/§6): the ``content=true`` listing carries no
structured pay, so a posting that still lacks salary after the metadata
fallback is enriched through ``fetch_detail`` with
``pay_transparency=true``; ``pay_input_ranges`` map onto ``salary_raw``
as a structured string (cents/100, currency, period from the range
title). Dedicated Greenhouse ingestion bounds those detail calls per
run; detail failures keep the listing posting.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from html import escape, unescape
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


PLATFORM = "greenhouse"
API = "https://boards-api.greenhouse.io/v1/boards"
_BOARD_SLUG_PATTERN = r"[a-z0-9][a-z0-9_-]{0,127}"
_BOARD = re.compile(
    r"https://(?:boards|job-boards)\.greenhouse\.io/"
    rf"(?P<token>{_BOARD_SLUG_PATTERN})(?:/jobs/[1-9][0-9]*)?/?"
)


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported hosted board and job-post URLs."""
    match = _BOARD.fullmatch(url)
    if not match or match["token"] in {"embed", "jobs", "v1"}:
        raise ValueError("Unsupported Greenhouse board URL")
    token = match["token"]
    return Tenant(token, f"https://job-boards.greenhouse.io/{token}")


@dataclass(frozen=True, slots=True, kw_only=True)
class GreenhousePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    internal_job_id: int | None
    company_name: str | None
    updated_at_raw: str | None
    departments: tuple[str, ...]
    offices: tuple[str, ...]
    listing_raw: dict[str, object] | None = None


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Greenhouse text field")
    return value.strip() or None


def _names(items: object) -> tuple[str, ...]:
    if items is None:
        return ()
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise ConnectorParseError("Invalid Greenhouse organizational units")
    return tuple(name for item in items if (name := _text(item.get("name"))))


def _metadata_value(metadata: object, keywords: tuple[str, ...]) -> str | None:
    """First metadata entry whose name matches, as verbatim text (WS2 D5).

    Greenhouse custom fields arrive as ``[{"name": ..., "value": ...}]``.
    Malformed metadata yields None rather than rejecting the posting: the
    verbatim payload stays in ``raw`` either way.
    """
    if not isinstance(metadata, list):
        return None
    for item in metadata:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not any(k in name.casefold() for k in keywords):
            continue
        value = item.get("value")
        if isinstance(value, str):
            return value.strip() or None
        if isinstance(value, bool):
            return None
        if isinstance(value, int | float):
            return str(value)
        if isinstance(value, list):
            parts = [v.strip() for v in value if isinstance(v, str) and v.strip()]
            return ", ".join(parts) or None
        return None
    return None


def _description(content: str | None) -> str:
    if not content:
        return ""
    # Greenhouse entity-encodes rich text. Emit inert HTML containing only escaped text and breaks.
    tree = _bounded_fragment(unescape(content), create_parent="div")
    for el in tree.xpath(".//script|.//style|.//template"):
        el.drop_tree()
    for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "tr"):
        el.tail = "\n" + (el.tail or "")
    lines = etree.tostring(tree, method="text", encoding="unicode").splitlines()
    return "<br>".join(escape(line.strip()) for line in lines if line.strip())


def _pay_field(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Invalid Greenhouse pay_input_ranges")
    return value.strip() or None


def _cents(value: object) -> Decimal | None:
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ConnectorParseError("Invalid Greenhouse pay range bound")
    return Decimal(value) / 100


def _pay_period(title: str | None) -> str | None:
    if not title:
        return None
    folded = title.casefold()
    annual, hourly = "annual" in folded, "hourly" in folded
    if annual == hourly:
        return None
    return "per year" if annual else "per hour"


def _pay_text(
    low: Decimal | None, high: Decimal | None, currency: str | None, period: str | None
) -> str:
    def amount(value: Decimal) -> str:
        return f"{value.normalize():f}"

    if low is not None and high is not None:
        bounds = f"{amount(low)}-{amount(high)}"
    elif low is not None:
        bounds = f"from {amount(low)}"
    else:
        assert high is not None
        bounds = f"up to {amount(high)}"
    return " ".join(part for part in (bounds, currency, period) if part)


def _pay_salary_raw(value: object) -> str | None:
    """``pay_input_ranges`` -> structured ``salary_raw`` text (spec §5).

    Ranges stay verbatim in ``raw``. A single distinct
    (min, max, currency, period) mapping is unambiguous and composes one
    structured string; multiple distinct ranges compose one text entry
    per range, leaving normalization to honest-null conflicting
    currencies/periods rather than guessing a location's pay.
    """
    if value is None:
        return None
    if not isinstance(value, list):
        raise ConnectorParseError("Invalid Greenhouse pay_input_ranges")
    distinct: dict[tuple[Decimal | None, Decimal | None, str | None, str | None], None] = {}
    for item in value:
        if not isinstance(item, dict):
            raise ConnectorParseError("Invalid Greenhouse pay_input_ranges")
        low, high = _cents(item.get("min_cents")), _cents(item.get("max_cents"))
        if low is None and high is None:
            continue
        if low is not None and high is not None and low > high:
            low, high = high, low
        key = (
            low,
            high,
            _pay_field(item.get("currency_type")),
            _pay_period(_pay_field(item.get("title"))),
        )
        distinct[key] = None
    if not distinct:
        return None
    return "; ".join(_pay_text(*key) for key in distinct)


def _application_url(value: object) -> tuple[str, ...]:
    url = _text(value)
    if not url:
        return ()
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Greenhouse application URL") from exc
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid Greenhouse application URL")
    return (url,)


class InvalidListing(ConnectorParseError):
    """Whole listing was rejected; preserve observed counts for the attempt audit."""

    def __init__(self, message: str, discovered: int, rejected: int):
        super().__init__(message)
        self.discovered = discovered
        self.rejected = rejected


class GreenhouseConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _board(self, tenant: Tenant) -> str:
        token = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or token != tenant.tenant_key
        ):
            raise ValueError("Greenhouse source and board do not match")
        return token

    async def _read(self, url: str, operation: str) -> tuple[dict[str, Any], int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Greenhouse JSON object")
        if self.context.config.detect_access_challenges and "jobs" not in data:
            restriction = " ".join(str(data.get(k, ""))[:512].casefold()
                                   for k in ("error", "message", "status", "challenge", "code"))
            if data.get("captcha_required") or any(marker in restriction for marker in (
                "captcha", "access denied", "access_denied", "forbidden", "unauthorized",
                "authentication required", "login required",
            )):
                raise AccessRestricted("Public board access restricted")
        return data, response.status_code

    def _posting(
        self, data: dict[str, Any], board: str, listing: dict[str, object] | None = None
    ) -> GreenhousePosting:
        fields = {**(listing or {}), **data}
        post_id, internal = fields.get("id"), fields.get("internal_job_id")
        title = _text(fields.get("title"))
        if type(post_id) is not int or post_id <= 0 or not title:
            raise ConnectorParseError("Invalid Greenhouse job-post ID or title")
        if internal is not None and (type(internal) is not int or internal <= 0):
            raise ConnectorParseError("Invalid Greenhouse internal job ID")
        location = fields.get("location")
        if location is not None and not isinstance(location, dict):
            raise ConnectorParseError("Invalid Greenhouse location")
        metadata = fields.get("metadata")
        company_name = _text(fields.get("company_name"))
        return GreenhousePosting(
            external_id=str(post_id),
            title=title,
            source_url=f"https://job-boards.greenhouse.io/{board}/jobs/{post_id}",
            apply_urls=_application_url(fields.get("absolute_url")),
            description_html=_description(_text(fields.get("content"))),
            location_raw=_text((location or {}).get("name")),
            salary_raw=(
                _metadata_value(metadata, ("salary", "compensation", "pay"))
                or _pay_salary_raw(fields.get("pay_input_ranges"))
            ),
            posted_at_raw=_text(fields.get("first_published")),
            company_raw=company_name,
            employment_type_raw=_metadata_value(
                metadata, ("employment", "job type", "position type", "worker type")
            ),
            remote_raw=_metadata_value(
                metadata, ("remote", "workplace", "work location", "location type", "work type")
            ),
            updated_at_raw=_text(fields.get("updated_at")),
            internal_job_id=internal,
            company_name=company_name,
            departments=_names(fields.get("departments")),
            offices=_names(fields.get("offices")),
            raw=data,
            listing_raw=listing,
            tenant_key=board,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        board = self._board(tenant)
        if cursor is not None:
            raise ValueError("Greenhouse board listings have no cursor")
        data, status = await self._read(f"{API}/{board}/jobs?content=true", "greenhouse.list")
        jobs, meta = data.get("jobs"), data.get("meta")
        if (
            not isinstance(jobs, list)
            or not isinstance(meta, dict)
            or type(meta.get("total")) is not int
        ):
            raise ConnectorParseError("Missing Greenhouse listing or total")
        posts: dict[str, GreenhousePosting] = {}
        discovered = {
            job["id"]
            for job in jobs
            if isinstance(job, dict) and type(job.get("id")) is int and job["id"] > 0
        }
        rejected = 0
        for job in jobs:
            try:
                if not isinstance(job, dict):
                    raise ConnectorParseError("Invalid Greenhouse post")
                posting = self._posting(job, board)
                previous = posts.setdefault(posting.external_id, posting)
                if previous.raw != posting.raw:
                    rejected += 1
            except (ValueError, etree.ParserError):
                rejected += 1
        if rejected or len(posts) != meta["total"]:
            raise InvalidListing(
                "Invalid or incomplete Greenhouse listing", len(discovered), rejected
            )
        return ListingPage(
            tuple(posts.values()),
            is_last=True,
            total_expected=meta["total"],
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> GreenhousePosting:
        board = self._board(tenant)
        if (
            not isinstance(posting, GreenhousePosting)
            or posting.tenant_key != board
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(r"[1-9][0-9]*", posting.external_id)
        ):
            raise ValueError("Greenhouse detail requires a post belonging to this source")
        # Structured pay lives only on the pay-transparency detail view;
        # request it when the listing left the posting without salary.
        query = "?pay_transparency=true" if posting.salary_raw is None else ""
        data, _status = await self._read(
            f"{API}/{board}/jobs/{posting.external_id}{query}", "greenhouse.detail"
        )
        if type(data.get("id")) is not int or str(data["id"]) != posting.external_id:
            raise ConnectorParseError("Greenhouse detail ID mismatch")
        return self._posting(data, board, posting.listing_raw or posting.raw)
