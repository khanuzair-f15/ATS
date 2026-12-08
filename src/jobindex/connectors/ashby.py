"""Public Ashby job-board API. Network access is restricted to the fixed API origin.

``GET https://api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=true``
returns every currently published posting for the org in one JSON response
(``{"apiVersion": "1", "jobs": [...]}``); the endpoint has no pagination,
which is the completeness proof for ``Completeness.FULL``. Postings with
``isListed: false`` are direct-link-only and are not board listings, so they
are excluded from the enumeration and ``total_expected`` counts listed
postings only. The board response already carries the full
``descriptionHtml`` and the posting API exposes no per-job detail endpoint,
so ``fetch_detail`` returns the listing posting unchanged. The endpoint is
public and unauthenticated; ``ConnectorContext`` rate limiting and 429
handling apply as usual.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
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


PLATFORM = "ashby"
API = "https://api.ashbyhq.com/posting-api/job-board"
_ORG_SLUG_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}"
_BOARD = re.compile(
    r"https://jobs\.ashbyhq\.com/"
    rf"(?P<org>{_ORG_SLUG_PATTERN})"
    r"(?:/[A-Za-z0-9][A-Za-z0-9-]{0,127}(?:/application)?)?/?"
)


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported hosted board and job-post URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Ashby board URL")
    org = match["org"]
    return Tenant(org, f"https://jobs.ashbyhq.com/{org}")


@dataclass(frozen=True, slots=True, kw_only=True)
class AshbyPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Ashby text field")
    return value.strip() or None


def _description(content: str | None, plain: str | None) -> str:
    if content:
        # Emit inert HTML containing only escaped text and breaks, like Greenhouse.
        try:
            tree = _bounded_fragment(content, create_parent="div")
        except etree.ParserError as exc:
            raise ConnectorParseError("Invalid Ashby description HTML") from exc
        for el in tree.xpath(".//script|.//style|.//template"):
            el.drop_tree()
        for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "tr"):
            el.tail = "\n" + (el.tail or "")
        lines = etree.tostring(tree, method="text", encoding="unicode").splitlines()
        rendered = "<br>".join(escape(line.strip()) for line in lines if line.strip())
        if rendered:
            return rendered
    if plain:
        return "<br>".join(escape(line.strip()) for line in plain.splitlines() if line.strip())
    return ""


def _posting_url(value: object, org: str, external_id: str, suffix: str) -> str | None:
    url = _text(value)
    if not url:
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Ashby posting URL") from exc
    segments = [segment for segment in parts.path.split("/") if segment]
    expected = [org, external_id] + (["application"] if suffix else [])
    if (
        parts.scheme != "https"
        or parts.hostname != "jobs.ashbyhq.com"
        or parts.username is not None
        or len(segments) != len(expected)
        or segments[0].casefold() != org.casefold()
        or segments[1:] != expected[1:]
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid Ashby posting URL")
    return url


_INTERVAL_PERIODS = {
    "YEAR": "per year",
    "MONTH": "per month",
    "HOUR": "per hour",
    "WEEK": "per week",
    "DAY": "per day",
}


def _salary_bound(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ConnectorParseError("Invalid Ashby salary component bound")
    if value < 0:
        raise ConnectorParseError("Invalid Ashby salary component bound")
    return float(value)


def _structured_salary_raw(compensation: dict[str, Any]) -> str | None:
    """Structured tier salary (spec §5), preferred over the scrapeable summary.

    Exactly one ``Salary`` component across ``compensationTiers`` maps to
    a structured ``salary_raw`` string; zero or multiple Salary
    components (per-location tiers) leave the summary text as the
    fallback, with the tiers preserved verbatim in ``raw``.
    """
    tiers = compensation.get("compensationTiers")
    if tiers is None:
        return None
    if not isinstance(tiers, list):
        raise ConnectorParseError("Invalid Ashby compensation tiers")
    salaries: list[dict[str, Any]] = []
    for tier in tiers:
        if not isinstance(tier, dict):
            raise ConnectorParseError("Invalid Ashby compensation tiers")
        components = tier.get("components")
        if components is None:
            continue
        if not isinstance(components, list):
            raise ConnectorParseError("Invalid Ashby compensation components")
        for component in components:
            if not isinstance(component, dict):
                raise ConnectorParseError("Invalid Ashby compensation components")
            ctype = component.get("compensationType")
            if ctype is not None and not isinstance(ctype, str):
                raise ConnectorParseError("Invalid Ashby compensation components")
            if isinstance(ctype, str) and ctype.casefold() == "salary":
                salaries.append(component)
    if len(salaries) != 1:
        return None
    component = salaries[0]
    low = _salary_bound(component.get("minValue"))
    high = _salary_bound(component.get("maxValue"))
    if low is None and high is None:
        return None
    if low is not None and high is not None and low > high:
        low, high = high, low
    if low is not None and high is not None:
        bounds = f"{low:g}-{high:g}"
    elif low is not None:
        bounds = f"from {low:g}"
    else:
        assert high is not None
        bounds = f"up to {high:g}"
    interval = _text(component.get("interval"))
    period = (
        _INTERVAL_PERIODS.get(interval.upper().split()[-1])
        if interval and interval.split()
        else None
    )
    parts = [bounds, _text(component.get("currencyCode")), period]
    return " ".join(part for part in parts if part) or None


def _salary_raw(data: dict[str, Any]) -> str | None:
    compensation = data.get("compensation")
    if compensation is None:
        return None
    if not isinstance(compensation, dict):
        raise ConnectorParseError("Invalid Ashby compensation")
    display = data.get("shouldDisplayCompensationOnJobPostings")
    if display is not None and not isinstance(display, bool):
        raise ConnectorParseError("Invalid Ashby compensation display flag")
    if display is False:
        return None
    structured = _structured_salary_raw(compensation)
    if structured:
        return structured
    return _text(compensation.get("scrapeableCompensationSalarySummary"))


def _company_raw(tenant: Tenant) -> str | None:
    # The board payload carries no company name; only tenant config may supply one.
    value = tenant.config.get("company_name")
    return value.strip() if isinstance(value, str) and value.strip() else None


class AshbyConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _org(self, tenant: Tenant) -> str:
        org = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or org != tenant.tenant_key
        ):
            raise ValueError("Ashby source and board do not match")
        return org

    def _posting(self, data: dict[str, Any], org: str, company: str | None) -> AshbyPosting:
        external_id = _text(data.get("id"))
        title = _text(data.get("title"))
        if not external_id or not title or any(c.isspace() for c in external_id):
            raise ConnectorParseError("Invalid Ashby posting ID or title")
        source_url = _posting_url(data.get("jobUrl"), org, external_id, "")
        if not source_url:
            raise ConnectorParseError("Missing Ashby jobUrl")
        apply_url = _posting_url(data.get("applyUrl"), org, external_id, "/application")
        return AshbyPosting(
            external_id=external_id,
            title=title,
            source_url=source_url,
            apply_urls=(apply_url,) if apply_url else (),
            description_html=_description(
                _text(data.get("descriptionHtml")), _text(data.get("descriptionPlain"))
            ),
            location_raw=_text(data.get("location")),
            salary_raw=_salary_raw(data),
            posted_at_raw=_text(data.get("publishedAt")),
            company_raw=company,
            employment_type_raw=_text(data.get("employmentType")),
            remote_raw=_text(data.get("workplaceType")),
            raw=data,
            tenant_key=org,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        org = self._org(tenant)
        if cursor is not None:
            raise ValueError("Ashby board listings have no cursor")
        response = await self.context.get(
            f"{API}/{org}?includeCompensation=true", operation="ashby.list", public_read=True
        )
        response.raise_for_status()
        try:
            data = parse_json_bounded(response.content)
        except ValueError as exc:
            raise ConnectorParseError("Invalid Ashby JSON") from exc
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected an Ashby JSON object")
        jobs = data.get("jobs")
        if not isinstance(jobs, list):
            raise ConnectorParseError("Missing Ashby jobs list")
        company = _company_raw(tenant)
        posts: dict[str, AshbyPosting] = {}
        for item in jobs:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid Ashby posting")
            listed = item.get("isListed")
            if listed is not None and not isinstance(listed, bool):
                raise ConnectorParseError("Invalid Ashby isListed")
            if listed is False:
                continue
            posting = self._posting(item, org, company)
            previous = posts.setdefault(posting.external_id, posting)
            if previous.raw != posting.raw:
                raise ConnectorParseError("Conflicting duplicate Ashby posting")
        return ListingPage(
            tuple(posts.values()),
            is_last=True,
            total_expected=len(posts),
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> AshbyPosting:
        # The posting API has no per-job endpoint and board listings already
        # carry the full description, so the listing posting is the detail.
        org = self._org(tenant)
        if (
            not isinstance(posting, AshbyPosting)
            or posting.tenant_key != org
            or posting.source_id != self.context.config.source_id
        ):
            raise ValueError("Ashby detail requires a posting belonging to this source")
        return posting
