"""Public Trakstar Hire (formerly Recruiterbox) frontend JSON API.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/trakstar.md``): the unauthenticated
frontend endpoint ``GET https://jsapi.recruiterbox.com/v1/openings`` with
``client_name`` (required), ``offset`` and ``limit`` returns
``{meta: {offset, limit, total}, objects: [...]}`` (live capture:
``demoaccount``, ``total`` 365). ``GET /v1/openings/{id}/?client_name=``
returns one opening; the listing already inlines the full description, so
the detail call is a confirmation route, not a description route. The
authenticated per-tenant-key Openings API is a different surface and is not
used; no keys are involved.

Completeness is FULL by oracle reconciliation: every page carries
``meta.total`` and the connector proves the walk page by page (echoed
``offset``, ``offset + len(objects) <= total``, no empty page before the
total, ``is_last`` exactly when ``offset + len(objects) == total``);
generic ingestion reconciles discovered postings against ``total_expected``
before a listing may be called complete. A legitimately empty board is only
``total == 0``. Every object must carry ``client_name`` equal to the tenant
slug — another tenant's openings can never pass as this tenant's evidence.
The unknown-``client_name`` response shape was not captured in the
2026-12-07 samples; HTTP failures surface as errors, and onboarding
validation of the slug (tenant-key rule) is the guard against a synthetic
empty answer. Any page failure or count mismatch leaves the run incomplete
and closes nothing.

Field honesty: the payload has no posted-at and no updated-at field (only
``close_date``), so ``posted_at_raw`` and ``updated_at_raw`` are always
``None`` — first-seen labelling is pipeline-side and is never back-filled
here. There is no salary field (``salary_raw`` stays ``None``) and no
company display name (``company_raw`` stays ``None``; ``client_name`` is a
slug, not a name). ``allows_remote`` true records ``remote``; false records
``None`` — remote is never inferred from a negative (the spec's binary
reading is recorded in the evidence pack; the acceptance rule governs).
``location`` arrives in three shapes (dict of city/state/country/zipcode,
plain string, null) and is normalized defensively; ``close_date`` is kept
in ``raw`` only — a past ``close_date`` never drops a listed opening here,
because dropping would break oracle reconciliation; closure stays a
pipeline decision.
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


PLATFORM = "trakstar"
API = "https://jsapi.recruiterbox.com/v1/openings"
PAGE_SIZE = 100

# Conditional vendor cap (B4 quota research): 100 requests per 300 s
# per egress IP. Applicability of that cap to this jsapi frontend
# route is unconfirmed (the researched surface may be a different
# API); it is declared conservatively as an activation-time limiter
# ceiling and only ever tightens the 0.5 rps default (100/300 < 0.5).
# Track B encodes the same ceiling (B57 rate_rps=100/300); the Gate 5
# §7 cross-check on the integrated candidate is the closure evidence
# (ERR-D-2026-188).
CAP_REQUESTS_PER_WINDOW = 100
CAP_WINDOW_S = 300

# Frozen extraction contract v1 declaration (DEP-C-16).
DEP_C_16: dict[str, str] = {
    "description_availability": "listing-inline (detail is a confirmation route)",
    "description_format": "html (inert escaped text and breaks emitted)",
    "detail_fetch_route": "GET /v1/openings/{id}/?client_name= (confirmation only)",
    "detail_budget_class": (
        "zero for descriptions (inline); confirmation fetches share "
        "the 20/run detail budget"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; "
        "jsapi.recruiterbox.com platform-shared API host; strict "
        "spacing 0.5 rps initial; conditional cap 100 requests/300 s "
        "per egress IP — jsapi applicability unconfirmed, encoded "
        "conservatively as an activation-time ceiling that only "
        "tightens)"
    ),
    "extraction_state_mapping": (
        "HTTP failure -> run error (incomplete, closes nothing); "
        "page/total mismatch -> incomplete; unknown client_name "
        "shape uncaptured — onboarding slug validation guards "
        "against a synthetic empty answer; 429 -> rate-limited "
        "(run stops); 5xx/network -> transient"
    ),
    "description_languages": "per-tenant (description text as posted)",
    "description_stability": (
        "sha256 of (id, title, description); no posted/updated "
        "field exists upstream"
    ),
    "permission_basis": (
        "M23 class pending Track F acknowledgement "
        "(0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "meta.total oracle reconciliation proven page by page "
        "(echoed offset, bounds, no empty page before total); "
        "empty board only on total == 0"
    ),
}
# Runaway guard: at most 100k postings per board (largest verified board: 365).
MAX_PAGES = 1000
MAX_OFFSET = PAGE_SIZE * MAX_PAGES
_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_SITE = re.compile(
    rf"https://(?P<slug>{_SLUG_PATTERN})\.(?:hire\.trakstar|recruiterbox)\.com"
    rf"(?:/jobs/[A-Za-z0-9][A-Za-z0-9_-]*)?/?"
)
_RESERVED = {"www", "api", "app", "hire", "help", "support", "jsapi"}
_OPENING_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_CURSOR = re.compile(r"0|[1-9][0-9]*")


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported Trakstar Hire / Recruiterbox board URLs."""
    match = _SITE.fullmatch(url)
    if not match or match["slug"] in _RESERVED:
        raise ValueError("Unsupported Trakstar board URL")
    slug = match["slug"]
    return Tenant(slug, f"https://{slug}.hire.trakstar.com")


@dataclass(frozen=True, slots=True, kw_only=True)
class TrakstarPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError(f"Expected Trakstar text field: {field}")
    return value.strip() or None


def _description(content: str | None) -> str:
    if not content:
        return ""
    # Emit inert HTML containing only escaped text and breaks, as Greenhouse does.
    try:
        tree = _bounded_fragment(content, create_parent="div")
    except (etree.ParserError, ConnectorParseError) as exc:
        raise ConnectorParseError("Invalid Trakstar description HTML") from exc
    for el in tree.xpath(".//script|.//style|.//template"):
        el.drop_tree()
    for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "h4", "tr"):
        el.tail = "\n" + (el.tail or "")
    lines = etree.tostring(tree, method="text", encoding="unicode").splitlines()
    return "<br>".join(escape(line.strip()) for line in lines if line.strip())


def _compose(*parts: str | None) -> str | None:
    joined = ", ".join(part for part in parts if part)
    return joined or None


def _location(opening: dict[str, Any]) -> str | None:
    location = opening.get("location")
    if location is None:
        return None
    if isinstance(location, str):
        return location.strip() or None
    if not isinstance(location, dict):
        raise ConnectorParseError("Invalid Trakstar location")
    _text(location.get("zipcode"), "location.zipcode")  # validated; kept in raw only
    return _compose(
        _text(location.get("city"), "location.city"),
        _text(location.get("state"), "location.state"),
        _text(location.get("country"), "location.country"),
    )


def _remote_raw(opening: dict[str, Any]) -> str | None:
    flag = opening.get("allows_remote")
    if flag is None:
        return None
    if type(flag) is not bool:
        raise ConnectorParseError("Invalid Trakstar allows_remote")
    # False means only "remote not allowed" as a bare negative; never infer onsite.
    return "remote" if flag else None


def _hosted_url(opening: dict[str, Any], slug: str, external_id: str) -> str:
    url = _text(opening.get("hosted_url"), "hosted_url")
    if not url:
        raise ConnectorParseError("Missing Trakstar hosted_url")
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Trakstar hosted_url") from exc
    if (
        parts.scheme != "https"
        or parts.hostname not in {f"{slug}.hire.trakstar.com", f"{slug}.recruiterbox.com"}
        or parts.username is not None
        or parts.query
        or parts.fragment
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
        or parts.path not in {f"/jobs/{external_id}", f"/jobs/{external_id}/"}
    ):
        raise ConnectorParseError("Invalid Trakstar hosted_url")
    return url


class TrakstarConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _slug(self, tenant: Tenant) -> str:
        slug = discover_tenant(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or slug != tenant.tenant_key
            or not _SLUG.fullmatch(slug)
        ):
            raise ValueError("Trakstar source and board do not match")
        return slug

    async def _read(self, url: str, operation: str) -> tuple[dict[str, Any], int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        try:
            data = parse_json_bounded(response.content)
        except ValueError as exc:
            raise ConnectorParseError("Invalid Trakstar JSON") from exc
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Trakstar JSON object")
        return data, response.status_code

    def _posting(self, opening: dict[str, Any], slug: str) -> TrakstarPosting:
        external_id = _text(opening.get("id"), "id")
        title = _text(opening.get("title"), "title")
        if not external_id or not _OPENING_ID.fullmatch(external_id) or not title:
            raise ConnectorParseError("Invalid Trakstar opening ID or title")
        if _text(opening.get("client_name"), "client_name") != slug:
            raise ConnectorParseError("Trakstar opening belongs to another client_name")
        _text(opening.get("close_date"), "close_date")  # validated; kept in raw only
        hosted = _hosted_url(opening, slug, external_id)
        return TrakstarPosting(
            external_id=external_id,
            title=title,
            source_url=hosted,
            apply_urls=(hosted,),
            description_html=_description(_text(opening.get("description"), "description")),
            location_raw=_location(opening),
            salary_raw=None,
            # No posted-at field exists upstream; first-seen labelling is pipeline-side.
            posted_at_raw=None,
            company_raw=None,
            employment_type_raw=_text(opening.get("position_type"), "position_type"),
            remote_raw=_remote_raw(opening),
            updated_at_raw=None,
            raw=opening,
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._slug(tenant)
        if cursor is None:
            offset = 0
        elif _CURSOR.fullmatch(cursor):
            offset = int(cursor)
        else:
            raise ValueError("Invalid Trakstar pagination cursor")
        if offset > MAX_OFFSET:
            raise ValueError("Trakstar pagination bound exceeded")
        url = f"{API}?client_name={quote(slug, safe='')}&offset={offset}&limit={PAGE_SIZE}"
        data, status = await self._read(url, "trakstar.list")
        meta, objects = data.get("meta"), data.get("objects")
        if not isinstance(meta, dict) or not isinstance(objects, list):
            raise ConnectorParseError("Missing Trakstar listing or meta")
        total = meta.get("total")
        limit = meta.get("limit")
        if (
            type(total) is not int
            or total < 0
            or type(limit) is not int
            or limit <= 0
            or meta.get("offset") != offset
        ):
            raise ConnectorParseError("Invalid Trakstar pagination meta")
        if total > MAX_OFFSET:
            raise ConnectorParseError("Trakstar listing exceeds pagination bound")
        if len(objects) > limit:
            raise ConnectorParseError("Trakstar page overruns limit")
        if offset + len(objects) > total:
            raise ConnectorParseError("Trakstar page overruns total")
        if not objects and offset < total:
            raise ConnectorParseError("Empty Trakstar page before total")
        postings: list[TrakstarPosting] = []
        seen: set[str] = set()
        for opening in objects:
            if not isinstance(opening, dict):
                raise ConnectorParseError("Invalid Trakstar opening")
            posting = self._posting(opening, slug)
            if posting.external_id in seen:
                raise ConnectorParseError("Duplicate Trakstar opening ID in page")
            seen.add(posting.external_id)
            postings.append(posting)
        next_offset = offset + len(objects)
        is_last = next_offset >= total
        return ListingPage(
            tuple(postings),
            next_cursor=None if is_last else str(next_offset),
            is_last=is_last,
            total_expected=total,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> TrakstarPosting:
        slug = self._slug(tenant)
        if (
            not isinstance(posting, TrakstarPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _OPENING_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("Trakstar detail requires a posting of this source")
        url = f"{API}/{quote(posting.external_id, safe='')}/?client_name={quote(slug, safe='')}"
        data, _status = await self._read(url, "trakstar.detail")
        detail = self._posting(data, slug)
        if detail.external_id != posting.external_id:
            raise ConnectorParseError("Trakstar detail ID mismatch")
        return detail
