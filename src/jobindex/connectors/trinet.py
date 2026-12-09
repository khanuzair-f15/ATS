"""Public TriNet Hire board HTML listing + detail HTML.

Protocol evidence (discovery 2026-12-07, spec ``trinet``):
``GET https://app.trinethire.com/companies/{companyId}-{slug}/jobs``
returns server-rendered HTML listing the tenant's open jobs; detail
pages at ``/companies/{id}-{slug}/jobs/{jobId}-{job-slug}`` carry
the title and full description in the HTML body (no JobPosting
JSON-LD in the verified sample). TriNet PEO HR APIs are HR-data
only and are never used.

Employer attribution (PEO multi-employer care): the tenant key is
the numeric company id; every posting carries ``tenant_key`` =
company id and ``company_raw`` from the board's own branding
("Careers at {name}" title) verbatim. Occurrences are never merged
across employers: identity is ``(companyId, jobId)`` and a detail
page whose company segment differs from the tenant's is rejected.
Location, employment type and salary exist only as description
prose on the verified route — they are never promoted to
structured fields from prose; the prose itself is preserved in
``description_html``.

Completeness is provisional by platform design (D4): pagination
behaviour for large tenants was NOT VERIFIED in discovery. The
connector follows listing pagination links when present (``?page=``
and ``rel=next``-shaped anchors), ends on a page with zero new job
ids, and confirms with a page-1 re-fetch showing the identical
first-page id set. Declared completeness is WINDOWED: FULL would
require per-tenant-size pagination validation plus a two-run rule
the connector cannot prove inside one run. Tenant validation (T1):
the listing page must brand as the tenant company (title/canonical
company segment); an unknown company id must never read as a valid
empty board.

Detail-required: listings carry no description; descriptions
converge through the 20/run enrichment budget at one fetch per
posting (per-fetch accounting). A22: parsing uses the bounded
streaming helpers in ``parsing.py``; Track F's final A22
disposition remains a Step 6 gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urljoin, urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "trinet"
HOST = "app.trinethire.com"
MAX_PAGES = 200

# Frozen extraction contract v1 declaration (DEP-C-16).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (detail page body)",
    "detail_fetch_route": "job-page-html (/companies/{id}-{slug}/jobs/{jobId}-{slug})",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; single platform "
        "host app.trinethire.com; strict spacing 0.5 rps initial; no "
        "published quota)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent (job closed mid-run; kept open "
        "until next complete walk); company-segment mismatch -> "
        "permanent-for-run (A15, attribution guard); 403/401/429 -> "
        "blocked/rate-limited (run stops); 5xx/network -> transient"
    ),
    "description_languages": "en (observed)",
    "description_stability": "sha256 of detail description HTML",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "procedural walk proof only (pagination-link following + "
        "page-1 confirmation); large-tenant pagination not verified "
        "— WINDOWED, closures never authorized from a single run; "
        "employer attribution preserved per company id, occurrences "
        "never merged across employers"
    ),
}

_COMPANY_PATH = re.compile(r"/companies/([1-9][0-9]*)-([a-z0-9][a-z0-9-]*)/jobs/?")
_JOB_PATH = re.compile(r"/companies/([1-9][0-9]*)-([a-z0-9][a-z0-9-]*)/jobs/([1-9][0-9]*)-[^/]+/?")
_BRAND_TITLE = re.compile(r"Careers at (.+)", re.IGNORECASE)


def discover_board(url: str) -> Tenant:
    """Canonical identity for a TriNet Hire board or job URL."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported TriNet board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported TriNet board URL") from exc
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or parts.hostname != HOST
    ):
        raise ValueError("Unsupported TriNet board URL")
    match = _JOB_PATH.fullmatch(parts.path) or _COMPANY_PATH.fullmatch(parts.path)
    if not match:
        raise ValueError("Unsupported TriNet board URL")
    company_id, slug = match.group(1), match.group(2)
    return Tenant(company_id, f"https://{HOST}/companies/{company_id}-{slug}/jobs")


@dataclass(frozen=True, slots=True, kw_only=True)
class TriNetPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    company_slug: str


def _element_text(element: object) -> str:
    itertext = getattr(element, "itertext", None)
    raw = "".join(itertext()) if callable(itertext) else ""
    return " ".join(str(raw).split())


class TriNetConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.WINDOWED

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _tenant(self, tenant: Tenant) -> tuple[str, str]:
        discovered = discover_board(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered.tenant_key != tenant.tenant_key
        ):
            raise ValueError("TriNet source and board do not match")
        match = _COMPANY_PATH.fullmatch(urlsplit(discovered.entry_url).path)
        if not match:  # pragma: no cover - discover_board guarantees it
            raise ValueError("TriNet source and board do not match")
        return match.group(1), match.group(2)

    def _brand(self, content: bytes, company_id: str) -> str:
        """T1 + attribution: board branding must name this company."""
        tree = parse_html_bounded(content)
        for link in tree.xpath('//link[@rel="canonical"]'):
            parts = urlsplit(urljoin(f"https://{HOST}/", link.get("href") or ""))
            match = _COMPANY_PATH.fullmatch(parts.path) or _JOB_PATH.fullmatch(parts.path)
            if match and match.group(1) == company_id:
                break
        else:
            titles = tree.xpath("//title")
            brand = _BRAND_TITLE.search(_element_text(titles[0])) if titles else None
            if not brand:
                raise ConnectorParseError(
                    "TriNet listing does not identify as the tenant company"
                )
            return brand.group(1).strip()
        titles = tree.xpath("//title")
        brand = _BRAND_TITLE.search(_element_text(titles[0])) if titles else None
        return brand.group(1).strip() if brand else ""

    def _rows(
        self, content: bytes, company_id: str, slug: str
    ) -> tuple[dict[str, dict[str, object]], int | None]:
        tree = parse_html_bounded(content)
        rows: dict[str, dict[str, object]] = {}
        next_page: int | None = None
        for anchor in tree.xpath("//a[@href]"):
            href = anchor.get("href") or ""
            parts = urlsplit(urljoin(f"https://{HOST}/", href))
            if parts.hostname != HOST:
                continue
            match = _JOB_PATH.fullmatch(parts.path)
            if match:
                if match.group(1) != company_id or match.group(2) != slug:
                    raise ConnectorParseError(
                        "TriNet listing links outside the tenant company"
                    )
                job_id = match.group(3)
                title = _element_text(anchor) or None
                row: dict[str, object] = {
                    "href": f"https://{HOST}{parts.path}",
                }
                if title:
                    row["title"] = title
                if job_id in rows and rows[job_id].get("title") and title:
                    if rows[job_id]["title"] != title:
                        raise ConnectorParseError("Conflicting TriNet listing rows")
                rows.setdefault(job_id, row)
                if title and "title" not in rows[job_id]:
                    rows[job_id]["title"] = title
                continue
            listing = _COMPANY_PATH.fullmatch(parts.path)
            if listing and listing.group(1) == company_id:
                pages = parse_qs(parts.query).get("page", [])
                if pages and pages[0].isdigit():
                    candidate = int(pages[0])
                    if next_page is None or candidate > next_page:
                        next_page = candidate
        return rows, next_page

    async def _page(
        self, company_id: str, slug: str, page: int
    ) -> tuple[dict[str, dict[str, object]], int | None, int]:
        url = f"https://{HOST}/companies/{company_id}-{slug}/jobs"
        if page > 1:
            url = f"{url}?page={page}"
        response = await self.context.get(url, operation="trinet.list", public_read=True)
        rows, next_page = self._rows(response.content, company_id, slug)
        return rows, next_page, response.status_code

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        company_id, slug = self._tenant(tenant)
        if cursor is not None:
            raise ValueError("TriNet listings walk in one call; no cursor")
        first = await self.context.get(
            f"https://{HOST}/companies/{company_id}-{slug}/jobs",
            operation="trinet.list",
            public_read=True,
        )
        company = self._brand(first.content, company_id)
        seen, next_page = self._rows(first.content, company_id, slug)
        status = first.status_code
        first_page_ids = set(seen)
        page = 1
        while next_page is not None and next_page > page:
            page += 1
            if page > MAX_PAGES:
                raise ConnectorParseError("TriNet walk exceeded page bound; listing incomplete")
            rows, next_page, status = await self._page(company_id, slug, page)
            new = {job_id: row for job_id, row in rows.items() if job_id not in seen}
            seen.update(rows)
            if not new:
                break
        confirm, _, _ = await self._page(company_id, slug, 1)
        if set(confirm) != first_page_ids:
            raise ConnectorParseError("TriNet page-1 confirmation mismatch; listing incomplete")
        postings = []
        for job_id in sorted(seen, key=int):
            row = seen[job_id]
            title = row.get("title")
            href = row.get("href")
            if not isinstance(title, str) or not title:
                raise ConnectorParseError("TriNet listing row has no title")
            if not isinstance(href, str):
                raise ConnectorParseError("TriNet listing row has no URL")
            postings.append(
                TriNetPosting(
                    external_id=job_id,
                    title=title,
                    source_url=href,
                    apply_urls=(href,),
                    company_raw=company or None,
                    raw={"listing": row, "company_id": company_id},
                    tenant_key=company_id,
                    source_id=self.context.config.source_id,
                    company_slug=slug,
                )
            )
        return ListingPage(
            tuple(postings),
            is_last=True,
            total_expected=None,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> TriNetPosting:
        company_id, slug = self._tenant(tenant)
        if (
            not isinstance(posting, TriNetPosting)
            or posting.tenant_key != company_id
            or posting.company_slug != slug
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("TriNet detail requires a post belonging to this source")
        parts = urlsplit(posting.source_url)
        match = _JOB_PATH.fullmatch(parts.path)
        if not match or match.group(1) != company_id or match.group(3) != posting.external_id:
            raise ValueError("TriNet detail requires a post belonging to this source")
        response = await self.context.get(
            posting.source_url, operation="trinet.detail", public_read=True
        )
        tree = parse_html_bounded(response.content)
        # Measured live 2026-12-09: title in .job-name, description
        # in .job-descr; <h1>/<title> are fallbacks only.
        named = tree.xpath('//*[contains(@class,"job-name")]')
        title = _element_text(named[0]) if named else ""
        if not title:
            headings = tree.xpath("//h1")
            title = _element_text(headings[0]) if headings else ""
        if not title:
            titles = tree.xpath("//title")
            title = _element_text(titles[0]) if titles else ""
        if not title:
            raise ConnectorParseError("TriNet detail page has no title")
        description = ""
        for container in tree.xpath(
            '//*[contains(@class,"job-descr") or contains(@class,"description")'
            ' or contains(@id,"description")]'
        ):
            text = _element_text(container)
            if len(text) > len(description):
                description = text
        if not description:
            bodies = tree.xpath("//body")
            description = _element_text(bodies[0]) if bodies else ""
        if not description:
            raise ConnectorParseError("TriNet detail page has no description body")
        return TriNetPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=description,
            company_raw=posting.company_raw,
            raw={"listing": posting.raw.get("listing"), "company_id": company_id},
            tenant_key=company_id,
            source_id=self.context.config.source_id,
            company_slug=slug,
        )
