"""Public SmartRecruiters Posting API. Network access is restricted to the fixed API origin.

Protocol evidence (verified 2026-12-07 against developers.smartrecruiters.com
/docs/endpoints and a live unauthenticated capture of the ``smartrecruiters``
company board):

- ``GET /v1/companies/{companyIdentifier}/postings?limit=&offset=`` returns a
  ListResult ``{offset, limit, totalFound, content: [Posting]}``. ``limit``
  is capped at 100 server-side; page with ``offset`` until
  ``offset + len(content) >= totalFound``. No credentials are required for
  public postings (an OAuth scope is needed only for INTERNAL destinations).
  An unknown company identifier answers 200 with ``totalFound: 0``, not 404.
- ``GET /v1/companies/{companyIdentifier}/postings/{postingId}`` returns a
  PostingDetails object adding ``postingUrl``, ``applyUrl`` and
  ``jobAd.sections`` (``jobDescription``, ``qualifications``, ...).

Completeness is FULL by total reconciliation: every page carries
``totalFound`` and the connector proves exhaustion page by page
(``is_last`` exactly when ``offset + len(content) == totalFound``);
generic ingestion reconciles discovered postings against ``total_expected``
before a listing may be called complete.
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


PLATFORM = "smartrecruiters"
API = "https://api.smartrecruiters.com/v1/companies"
PAGE_SIZE = 100
# Runaway guard: at most 100k postings per board (largest live boards are ~5k).
MAX_PAGES = 1000
MAX_OFFSET = PAGE_SIZE * MAX_PAGES

_COMPANY_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}"
_COMPANY = re.compile(
    r"https://(?:careers|jobs)\.smartrecruiters\.com/"
    rf"(?P<company>{_COMPANY_PATTERN})(?:/[^\s?#]*)?/?"
)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,127}")
_CURSOR = re.compile(r"0|[1-9][0-9]*")


def discover_company(url: str) -> Tenant:
    """Canonical identity for supported SmartRecruiters career-site URLs."""
    match = _COMPANY.fullmatch(url)
    if not match:
        raise ValueError("Unsupported SmartRecruiters company URL")
    company = match["company"]
    return Tenant(company, f"https://careers.smartrecruiters.com/{company}")


@dataclass(frozen=True, slots=True, kw_only=True)
class SmartRecruitersPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    listing_raw: dict[str, object] | None = None


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected SmartRecruiters text field")
    return value.strip() or None


def _label(value: object) -> str | None:
    """``{id, label}`` classification object -> its label, when present."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ConnectorParseError("Invalid SmartRecruiters classification")
    return _text(value.get("label"))


def _external_id(value: object) -> str:
    if type(value) is int and value > 0:
        return str(value)
    if isinstance(value, str) and _ID.fullmatch(value.strip()):
        return value.strip()
    raise ConnectorParseError("Invalid SmartRecruiters posting ID")


def _location(value: object) -> tuple[str | None, str | None]:
    """Compose ``location_raw`` and derive ``remote_raw`` from a location object."""
    if value is None:
        return None, None
    if not isinstance(value, dict):
        raise ConnectorParseError("Invalid SmartRecruiters location")
    parts = [_text(value.get(k)) for k in ("city", "region", "country")]
    location_raw = ", ".join(p for p in parts if p) or None
    remote, hybrid = value.get("remote"), value.get("hybrid")
    for flag in (remote, hybrid):
        if flag is not None and type(flag) is not bool:
            raise ConnectorParseError("Invalid SmartRecruiters remote flag")
    if remote is True:
        remote_raw: str | None = "remote"
    elif hybrid is True:
        remote_raw = "hybrid"
    elif remote is False:
        # Not-remote does not prove onsite; the normalizer reads "false" as UNKNOWN.
        remote_raw = "false"
    else:
        remote_raw = None
    return location_raw, remote_raw


def _company_name(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ConnectorParseError("Invalid SmartRecruiters company")
    return _text(value.get("name"))


def _url(value: object) -> str | None:
    url = _text(value)
    if not url:
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid SmartRecruiters URL") from exc
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid SmartRecruiters URL")
    return url


def _description(*fragments: str | None) -> str:
    """Inert HTML from job-ad section fragments: escaped text lines only."""
    lines: list[str] = []
    for fragment in fragments:
        if not fragment:
            continue
        tree = _bounded_fragment(fragment, create_parent="div")
        for el in tree.xpath(".//script|.//style|.//template"):
            el.drop_tree()
        for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "tr"):
            el.tail = "\n" + (el.tail or "")
        text = etree.tostring(tree, method="text", encoding="unicode")
        lines.extend(line.strip() for line in text.splitlines() if line.strip())
    return "<br>".join(escape(line) for line in lines)


class SmartRecruitersConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _company(self, tenant: Tenant) -> str:
        company = discover_company(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or company != tenant.tenant_key
        ):
            raise ValueError("SmartRecruiters source and company do not match")
        return company

    async def _read(self, url: str, operation: str) -> tuple[dict[str, Any], int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        try:
            data = parse_json_bounded(response.content)
        except ValueError as exc:
            raise ConnectorParseError("Invalid SmartRecruiters JSON") from exc
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a SmartRecruiters JSON object")
        return data, response.status_code

    def _posting(
        self, data: dict[str, Any], company: str, listing: dict[str, object] | None = None
    ) -> SmartRecruitersPosting:
        fields = {**(listing or {}), **data}
        external_id = _external_id(fields.get("id"))
        title = _text(fields.get("name"))
        if not title:
            raise ConnectorParseError("Invalid SmartRecruiters posting title")
        # Wrong-identifier trap (ERR-D-2026-022): a posting whose
        # company identifier is not this tenant's must never be
        # attributed to the tenant, however plausible its shape.
        company_obj = fields.get("company")
        if company_obj is not None:
            if not isinstance(company_obj, dict):
                raise ConnectorParseError("Invalid SmartRecruiters company")
            identifier = company_obj.get("identifier")
            if identifier is not None and identifier != company:
                raise ConnectorParseError(
                    "SmartRecruiters posting belongs to another company"
                )
        location_raw, remote_raw = _location(fields.get("location"))
        return SmartRecruitersPosting(
            external_id=external_id,
            title=title,
            source_url=f"https://jobs.smartrecruiters.com/{company}/{external_id}",
            apply_urls=(),
            location_raw=location_raw,
            posted_at_raw=_text(fields.get("releasedDate")),
            company_raw=_company_name(fields.get("company")),
            employment_type_raw=_label(fields.get("typeOfEmployment")),
            remote_raw=remote_raw,
            raw=data,
            listing_raw=listing,
            tenant_key=company,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        company = self._company(tenant)
        if cursor is None:
            offset = 0
        elif _CURSOR.fullmatch(cursor):
            offset = int(cursor)
        else:
            raise ValueError("Invalid SmartRecruiters pagination cursor")
        if offset > MAX_OFFSET:
            raise ValueError("SmartRecruiters pagination bound exceeded")
        url = (
            f"{API}/{quote(company, safe='')}/postings"
            f"?limit={PAGE_SIZE}&offset={offset}"
        )
        data, status = await self._read(url, "smartrecruiters.list")
        content, total = data.get("content"), data.get("totalFound")
        if not isinstance(content, list) or type(total) is not int or total < 0:
            raise ConnectorParseError("Missing SmartRecruiters listing or total")
        if total > MAX_OFFSET:
            raise ConnectorParseError("SmartRecruiters listing exceeds pagination bound")
        echo_offset, echo_limit = data.get("offset"), data.get("limit")
        if echo_offset is not None and echo_offset != offset:
            raise ConnectorParseError("SmartRecruiters offset echo mismatch")
        if echo_limit is not None and (type(echo_limit) is not int or echo_limit <= 0):
            raise ConnectorParseError("Invalid SmartRecruiters limit echo")
        if offset + len(content) > total:
            raise ConnectorParseError("SmartRecruiters page overruns totalFound")
        if not content and offset < total:
            raise ConnectorParseError("Empty SmartRecruiters page before totalFound")
        postings: list[SmartRecruitersPosting] = []
        seen: set[str] = set()
        for item in content:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid SmartRecruiters posting")
            posting = self._posting(item, company)
            if posting.external_id in seen:
                raise ConnectorParseError("Duplicate SmartRecruiters posting ID in page")
            seen.add(posting.external_id)
            postings.append(posting)
        next_offset = offset + len(content)
        is_last = next_offset >= total
        return ListingPage(
            tuple(postings),
            next_cursor=None if is_last else str(next_offset),
            is_last=is_last,
            total_expected=total,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> SmartRecruitersPosting:
        company = self._company(tenant)
        if (
            not isinstance(posting, SmartRecruitersPosting)
            or posting.tenant_key != company
            or posting.source_id != self.context.config.source_id
            or not _ID.fullmatch(posting.external_id)
        ):
            raise ValueError("SmartRecruiters detail requires a posting of this source")
        url = (
            f"{API}/{quote(company, safe='')}/postings/"
            f"{quote(posting.external_id, safe='')}"
        )
        data, _status = await self._read(url, "smartrecruiters.detail")
        if _external_id(data.get("id")) != posting.external_id:
            raise ConnectorParseError("SmartRecruiters detail ID mismatch")
        merged = self._posting(data, company, posting.listing_raw or posting.raw)
        job_ad = data.get("jobAd")
        sections: dict[str, Any] = {}
        if job_ad is not None:
            if not isinstance(job_ad, dict):
                raise ConnectorParseError("Invalid SmartRecruiters jobAd")
            raw_sections = job_ad.get("sections")
            if raw_sections is not None:
                if not isinstance(raw_sections, dict):
                    raise ConnectorParseError("Invalid SmartRecruiters jobAd sections")
                sections = raw_sections

        def section_text(name: str) -> str | None:
            section = sections.get(name)
            if section is None:
                return None
            if not isinstance(section, dict):
                raise ConnectorParseError("Invalid SmartRecruiters jobAd section")
            return _text(section.get("text"))

        apply_url = _url(data.get("applyUrl"))
        posting_url = _url(data.get("postingUrl"))
        return SmartRecruitersPosting(
            external_id=merged.external_id,
            title=merged.title,
            source_url=posting_url or merged.source_url,
            apply_urls=(apply_url,) if apply_url else (),
            description_html=_description(
                section_text("jobDescription"), section_text("qualifications")
            ),
            location_raw=merged.location_raw,
            posted_at_raw=merged.posted_at_raw,
            company_raw=merged.company_raw,
            employment_type_raw=merged.employment_type_raw,
            remote_raw=merged.remote_raw,
            raw=data,
            listing_raw=posting.listing_raw or posting.raw,
            tenant_key=company,
            source_id=self.context.config.source_id,
        )
