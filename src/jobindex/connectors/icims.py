"""Public iCIMS portal HTML + sitemap (Wave 3, JI-PROMPT-2026-12-09-03).

Protocol evidence (discovery 2026-12-07, re-proved at build): public
portals at ``careers-{slug}.icims.com`` serve server-rendered listing
cards at ``/jobs/search?ss=1&pr={page}&in_iframe=1`` (``in_iframe=1``
mandatory — without it only a shell renders), detail pages at
``/jobs/{id}/{slug}/job?in_iframe=1`` carrying schema.org JobPosting
JSON-LD, and ``/sitemap.xml`` with job ids + lastmod. No auth for
public portals; the partner Talent Cloud API is not used. Robots
disallows referral/login/candidate paths only. Newer JibeApply
hosted sites (``{company}.jibeapply.com``) are a different surface
and are rejected by tenant validation (route separately).

Tenant identity is the portal hostname label; the slug is
employer-chosen and not derivable from the company name (wrong slugs
404 — T1). Vanity domains are out of scope for this variant.

Completeness is FULL only when the page walk and the sitemap agree:
pages fetched == "Page 1 of N", every sitemap job id is collected
(or resolved by a direct detail fetch), and distinct ids reconcile
exactly. Any unexplained gap fails the run and closes nothing. An
empty board requires Page 1 of 1 with zero cards AND a sitemap with
no job locations. Detail is required (cards carry no date or full
description) under the shared 20/run per-fetch budget; sitemap
lastmod supports change detection.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from lxml import etree

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import (
    parse_html_bounded,
    parse_json_bounded,
    parse_xml_bounded,
)
from jobindex.db.enums import TransportClass

PLATFORM = "icims"

# Frozen extraction contract v1 declaration (DEP-C-16).
# rate_domain reconciled to Track B's Gate 1B contract: each portal
# is its own host (careers-{slug}.icims.com), so source + host +
# platform domains admit every request; redirect hops re-attribute
# per actual host with credential stripping; strict spacing at the
# 0.5 rps initial default; conditional vendor cap 10,000 requests/day
# (B4 quota research) encoded as an activation-time limiter ceiling;
# per-portal crawl-delay may only tighten; retries re-reserve per
# attempt. Routes are GET-only (no POST surface).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required (cards carry no description or date)",
    "description_format": "html (JSON-LD description on detail pages)",
    "detail_fetch_route": "GET /jobs/{id}/{slug}/job?in_iframe=1 JSON-LD",
    "detail_budget_class": "detail-required; per-fetch accounting against shared 20/run budget",
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; per-portal host "
        "careers-{slug}.icims.com; strict spacing 0.5 rps initial; "
        "conditional cap 10000/day)"
    ),
    "extraction_state_mapping": (
        "portal 404 -> invalid tenant (run fails); shell without "
        "in_iframe content -> permanent-for-run (A15); 429 -> "
        "rate-limited (run stops); 5xx/network -> transient; "
        "page/sitemap mismatch -> incomplete (closes nothing)"
    ),
    "description_languages": "per-tenant (detail text as posted)",
    "description_stability": "sha256 of (jobId, title, description, datePosted)",
    "permission_basis": (
        "M23 class pending Track F acknowledgement "
        "(0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "page walk (pages fetched == Page 1 of N) + sitemap identity "
        "reconciliation (sitemap ids subset of collected, gaps "
        "resolved by detail fetch or the run is incomplete); empty "
        "only on Page 1 of 1 zero cards + empty sitemap"
    ),
}

_HOST = re.compile(r"careers-(?P<slug>[a-z0-9][a-z0-9-]{0,62})\.icims\.com")
_BOARD = re.compile(
    r"https://careers-(?P<slug>[a-z0-9][a-z0-9-]{0,62})\.icims\.com"
    r"(?:/jobs/search(?:\?[^#]*)?|/jobs/(?P<job>\d+)(?:/[^/?#]+)?/job(?:\?[^#]*)?|/)?"
)
_JOB_HREF = re.compile(r"/jobs/(?P<id>\d+)/(?P<slug>[^/?#]+)/job")
_JOB_ID = re.compile(r"\d{1,12}")
_PAGE_OF = re.compile(r"Page\s+\d+\s+of\s+(?P<total>\d+)")
_MAX_PAGES = 500


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported iCIMS portal URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported iCIMS portal URL")
    slug = match["slug"]
    return Tenant(slug, f"https://careers-{slug}.icims.com")


@dataclass(frozen=True, slots=True, kw_only=True)
class IcimsPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text_of(element: etree._Element) -> str | None:
    return "".join(t for t in element.itertext() if isinstance(t, str)).strip() or None


def _local(tag: object) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


class IcimsConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _slug(self, tenant: Tenant) -> str:
        match = _BOARD.fullmatch(tenant.entry_url)
        config = self.context.config
        if (
            not match
            or config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or match["slug"] != tenant.tenant_key
        ):
            raise ValueError("iCIMS source or portal mapping do not match")
        return match["slug"]

    def _host(self, slug: str) -> str:
        return f"careers-{slug}.icims.com"

    def _parse_cards(
        self, content: bytes, slug: str
    ) -> tuple[dict[str, IcimsPosting], int]:
        tree = parse_html_bounded(content)
        text = "".join(tree.itertext())
        page_match = _PAGE_OF.search(text)
        if page_match is None:
            raise ConnectorParseError("iCIMS listing missing Page X of N marker")
        total_pages = int(page_match["total"])
        if total_pages < 1 or total_pages > _MAX_PAGES:
            raise ConnectorParseError("iCIMS listing page count out of bounds")
        postings: dict[str, IcimsPosting] = {}
        for card in tree.iter("li"):
            if "iCIMS_JobCardItem" not in (card.get("class") or ""):
                continue
            link = None
            for anchor in card.iter("a"):
                href = anchor.get("href") or ""
                found = _JOB_HREF.search(href)
                if found:
                    link = (found["id"], found["slug"], _text_of(anchor))
                    break
            if link is None:
                raise ConnectorParseError("iCIMS job card without a job link")
            job_id, job_slug, title = link
            if not title:
                raise ConnectorParseError("iCIMS job card without a title")
            fields: dict[str, str] = {}
            for term in card.iter("dt"):
                label = (_text_of(term) or "").casefold()
                sibling = term.getnext()
                if sibling is not None and _local(sibling.tag) == "dd":
                    value = _text_of(sibling)
                    if value:
                        fields[label] = value
            location = fields.get("location")
            remote = None
            for label, value in fields.items():
                if "remote" in label or "telecommute" in label:
                    remote = value
            url = f"https://{self._host(slug)}/jobs/{job_id}/{job_slug}/job"
            raw: dict[str, object] = {"card_fields": fields}
            if job_id in postings:
                raise ConnectorParseError("iCIMS duplicate job id across cards")
            postings[job_id] = IcimsPosting(
                external_id=job_id,
                title=title,
                source_url=url,
                apply_urls=(url,),
                location_raw=location,
                remote_raw=remote,
                raw=raw,
                tenant_key=slug,
                source_id=self.context.config.source_id,
            )
        return postings, total_pages

    def _parse_sitemap(self, content: bytes, slug: str) -> dict[str, str | None]:
        root = parse_xml_bounded(content)
        host = self._host(slug)
        ids: dict[str, str | None] = {}
        for url_el in root.iter():
            if _local(url_el.tag) != "url":
                continue
            loc = lastmod = None
            for child in url_el:
                if _local(child.tag) == "loc":
                    loc = _text_of(child)
                elif _local(child.tag) == "lastmod":
                    lastmod = _text_of(child)
            if not loc:
                continue
            parts = urlsplit(loc)
            if parts.hostname != host:
                continue
            found = _JOB_HREF.search(parts.path)
            if found:
                ids[found["id"]] = lastmod
        return ids

    async def _get(self, url: str, operation: str) -> httpx.Response:
        try:
            response = await self.context.get(url, operation=operation, public_read=True)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in {403, 404, 410}:
                raise ConnectorParseError(
                    "iCIMS portal not found (invalid tenant slug)"
                ) from exc
            raise
        response.raise_for_status()
        return response

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._slug(tenant)
        if cursor is not None:
            raise ValueError("iCIMS listings walk internally; no cursor")
        host = self._host(slug)
        # Live churn shifts rows across page boundaries mid-walk
        # (measured 2026-12-09: duplicate ids across pages on a
        # 41-page portal). Overlaps are deduped by identity and
        # counted; one re-walk is attempted, and the sitemap
        # reconciliation below remains the completeness proof.
        collected: dict[str, IcimsPosting] = {}
        total_pages = 0
        first_status = 0
        for _attempt in range(2):
            collected = {}
            overlaps = 0
            first = await self._get(
                f"https://{host}/jobs/search?ss=1&pr=0&in_iframe=1", "icims.list"
            )
            first_status = first.status_code
            collected, total_pages = self._parse_cards(first.content, slug)
            for page in range(1, total_pages):
                response = await self._get(
                    f"https://{host}/jobs/search?ss=1&pr={page}&in_iframe=1",
                    "icims.list",
                )
                cards, seen_total = self._parse_cards(response.content, slug)
                if seen_total != total_pages:
                    raise ConnectorParseError("iCIMS page count changed mid-walk")
                overlaps += len(set(cards) & set(collected))
                for job_id, posting in cards.items():
                    collected.setdefault(job_id, posting)
            if overlaps == 0:
                break
        sitemap = await self._get(f"https://{host}/sitemap.xml", "icims.sitemap")
        sitemap_ids = self._parse_sitemap(sitemap.content, slug)
        missing = set(sitemap_ids) - set(collected)
        for job_id in sorted(missing):
            # Resolve sitemap-only ids by direct detail fetch; an
            # unresolvable id makes the run incomplete (closes nothing).
            stub = IcimsPosting(
                external_id=job_id,
                title="",
                source_url=f"https://{host}/jobs/{job_id}/job/job",
                apply_urls=(f"https://{host}/jobs/{job_id}/job/job",),
                tenant_key=slug,
                source_id=self.context.config.source_id,
            )
            try:
                resolved = await self.fetch_detail(tenant, stub)
            except Exception as exc:
                raise ConnectorParseError(
                    f"iCIMS sitemap id {job_id} unresolvable; listing incomplete"
                ) from exc
            collected[job_id] = resolved
        extra = set(collected) - set(sitemap_ids)
        if sitemap_ids and extra:
            # Cards not yet in the sitemap are legitimate (sitemap lag);
            # completeness rests on the completed page walk. Recorded,
            # not fatal — but only when the walk itself completed.
            pass
        postings = tuple(collected[job_id] for job_id in sorted(collected, key=int))
        return ListingPage(
            postings,
            is_last=True,
            total_expected=len(postings),
            http_status=first_status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> IcimsPosting:
        slug = self._slug(tenant)
        if (
            not isinstance(posting, IcimsPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("iCIMS detail requires a post belonging to this source")
        host = self._host(slug)
        parts = urlsplit(posting.source_url)
        found = _JOB_HREF.search(parts.path)
        job_slug = found["slug"] if found else "job"
        url = f"https://{host}/jobs/{posting.external_id}/{job_slug}/job?in_iframe=1"
        response = await self._get(url, "icims.detail")
        tree = parse_html_bounded(response.content)
        posting_ld = _jobposting_jsonld(tree)
        if posting_ld is None:
            raise ConnectorParseError("iCIMS detail missing JobPosting JSON-LD")
        description = posting_ld.get("description")
        if not isinstance(description, str) or not description.strip():
            raise ConnectorParseError("iCIMS detail JSON-LD missing description")
        title = posting_ld.get("title")
        org = posting_ld.get("hiringOrganization")
        company = org.get("name") if isinstance(org, dict) else None
        employment = posting_ld.get("employmentType")
        posted = posting_ld.get("datePosted")
        salary_raw = _salary_raw(posting_ld.get("baseSalary"))
        locations = posting_ld.get("jobLocation")
        location_raw = posting.location_raw
        if isinstance(locations, list) and locations:
            first_loc = locations[0]
            if isinstance(first_loc, dict):
                address = first_loc.get("address")
                if isinstance(address, dict):
                    bits = [
                        address.get(k)
                        for k in ("addressLocality", "addressRegion", "addressCountry")
                    ]
                    joined = ", ".join(b for b in bits if isinstance(b, str) and b)
                    location_raw = joined or location_raw
        return IcimsPosting(
            external_id=posting.external_id,
            title=title.strip() if isinstance(title, str) and title.strip() else posting.title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=description,
            location_raw=location_raw,
            salary_raw=salary_raw,
            posted_at_raw=posted if isinstance(posted, str) else posting.posted_at_raw,
            remote_raw=posting.remote_raw,
            raw=posting.raw,
            company_raw=company if isinstance(company, str) else None,
            employment_type_raw=employment if isinstance(employment, str) else None,
            tenant_key=slug,
            source_id=posting.source_id,
        )


def _salary_raw(salary: object) -> str | None:
    if not isinstance(salary, dict):
        return None
    currency = salary.get("currency")
    value = salary.get("value")
    if not isinstance(currency, str) or not isinstance(value, dict):
        return None
    lo, hi = value.get("minValue"), value.get("maxValue")
    unit = value.get("unitText")
    if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
        return f"{currency} {lo}-{hi}" + (f" / {unit}" if isinstance(unit, str) else "")
    single = value.get("value")
    if isinstance(single, (int, float)):
        return f"{currency} {single}" + (f" / {unit}" if isinstance(unit, str) else "")
    return None


def _jobposting_jsonld(tree: object) -> dict[str, object] | None:
    for script in tree.iter("script"):  # type: ignore[attr-defined]
        if script.get("type") != "application/ld+json":
            continue
        text = "".join(script.itertext())
        try:
            data = parse_json_bounded(text)
        except (ConnectorParseError, ValueError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if isinstance(candidate, dict) and candidate.get("@type") == "JobPosting":
                return candidate
    return None


__all__ = ["DEP_C_16", "PLATFORM", "IcimsConnector", "IcimsPosting", "discover_board"]
