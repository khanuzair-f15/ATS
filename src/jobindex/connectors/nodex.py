"""Public Nodex (Fabricruitment) board HTML on arbitrary client hosts.

Protocol evidence (verified 2026-12-07, discovery batch 7; D5 prep):
Nodex client sites serve SSR HTML at ``GET /search`` with explicit
totals ("N jobs", "Page X of Y") and JobPosting JSON-LD on detail
pages ``/job/{slug}/{numeric_id}``. robots.txt on the verified
tenant disallows query-string search (``/search?*``), so ``?page=N``
pagination must never be crawled: enumeration is sitemap-driven
(``/sitemap.xml`` job-URL set) cross-checked against the clean
``/search`` total and first-page cards. FULL only when the sitemap
job-ID set equals the collected set AND the search total (when
readable) equals the collected count; any mismatch yields an
incomplete listing that closes nothing.

Listing rows are thin by design: the sitemap owns identity
(numeric URL id) and canonical URL; titles come from search cards
when the job appears on page 1 and from the slug otherwise
(recorded in ``raw``), with the JSON-LD detail fetch supplying the
verbatim title and description under the per-fetch detail budget.
The JSON-LD ``identifier.value`` differs from the URL id in the
verified sample; the URL id is the external_id and the identifier
is kept as a secondary ref in ``raw``. Textual salaries ("Competitive
salary") pass through verbatim and are never parsed into amounts.

Tenant key is the site host. Per-instance robots.txt is checked by
the coordinator at live verification; this connector only makes
public-read GETs on robots-allowed clean paths.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded, parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "nodex"
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_JOB_PATH = re.compile(rf"/job/({_SLUG})/([1-9][0-9]*)/?")
_TOTAL = re.compile(r"([0-9][0-9,]*)\s+jobs?\b", re.IGNORECASE)
_MAX_SITEMAPS = 20

# Frozen extraction contract v1 declaration (DEP-C-16).
# rate_domain: self-hosted board engine — source + host domains admit
# every request; strict spacing at the 0.5 rps initial default;
# per-site robots read at onboarding may only tighten (verified
# tenant disallows /search?* — enumeration is sitemap + clean paths
# only). Detail fetches admit through the same domains (B enrichment
# contract v1, no separate quota).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (JSON-LD description)",
    "detail_fetch_route": "job-page-jsonld",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host (self-hosted board engine; no platform aggregate; "
        "strict spacing 0.5 rps default; robots query-search disallow honored)"
    ),
    "extraction_state_mapping": (
        "listing: sitemap URL-id identity + search-card title when on "
        "page 1 (slug-derived otherwise, marked in raw); detail JSON-LD: "
        "title, identifier, url, baseSalary (textual passes verbatim), "
        "jobLocation, employmentType, datePosted, validThrough, description"
    ),
    "description_languages": "site locale (en-GB on sampled tenant)",
    "description_stability": (
        "JSON-LD description hash; re-fetch on new URL id or datePosted change"
    ),
    "permission_basis": "public HTML, unauthenticated; robots honored per site",
    "coverage_claim_basis": (
        "FULL-conditional: sitemap job-ID set == collected set AND "
        "search total == collected count, demonstrated per run"
    ),
}


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def discover_board(url: str) -> Tenant:
    """Canonical identity for a Nodex site or job URL on any host."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported Nodex board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Nodex board URL") from exc
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or not _valid_host(host)
        or not (parts.path in {"", "/", "/search"} or _JOB_PATH.fullmatch(parts.path))
    ):
        raise ValueError("Unsupported Nodex board URL")
    return Tenant(host, f"https://{host}/search")


@dataclass(frozen=True, slots=True, kw_only=True)
class NodexPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Nodex text field")
    return value.strip() or None


def _localname(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child_text(element: Any, name: str) -> str | None:
    for child in element:
        if _localname(child.tag) == name:
            return (child.text or "").strip() or None
    return None


def _jobposting_jsonld(content: bytes) -> dict[str, Any]:
    """Extract the JobPosting JSON-LD under A22 bounds (partial)."""
    tree = parse_html_bounded(content)
    for block in tree.xpath('//script[@type="application/ld+json"]'):
        text = "".join(block.itertext()).strip()
        if not text:
            continue
        data = parse_json_bounded(text)
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if isinstance(candidate, dict) and candidate.get("@type") == "JobPosting":
                return candidate
    raise ConnectorParseError("Nodex job page has no JobPosting JSON-LD")


def _location_text(ld: dict[str, Any]) -> str | None:
    location = ld.get("jobLocation")
    places = location if isinstance(location, list) else [location]
    parts: list[str] = []
    for place in places:
        if not isinstance(place, dict):
            continue
        address = place.get("address")
        if not isinstance(address, dict):
            continue
        for key in ("addressLocality", "addressRegion", "addressCountry"):
            value = _text(address.get(key))
            if value:
                parts.append(value)
    return ", ".join(parts) or None


def _salary_raw(ld: dict[str, Any]) -> str | None:
    salary = ld.get("baseSalary")
    if not isinstance(salary, dict):
        return None
    currency = _text(salary.get("currency"))
    value = salary.get("value")
    if isinstance(value, dict):
        unit = _text(value.get("unitText"))
        low, high = value.get("minValue"), value.get("maxValue")
        amounts = [str(v) for v in (low, high) if isinstance(v, (int, float, str)) and str(v)]
        if not amounts:
            single = value.get("value")
            if isinstance(single, (int, float, str)) and str(single):
                amounts = [str(single)]
        if amounts:
            return " ".join(p for p in (currency, "-".join(amounts), unit) if p) or None
        return None
    if isinstance(value, (int, float, str)) and str(value):
        return " ".join(p for p in (currency, str(value)) if p) or None
    return None


class NodexConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _host(self, tenant: Tenant) -> str:
        discovered = discover_board(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered.tenant_key != tenant.tenant_key
        ):
            raise ValueError("Nodex source and board do not match")
        return discovered.tenant_key

    async def _sitemap_jobs(self, host: str) -> dict[int, tuple[str, str, str | None]]:
        """Job id -> (canonical URL, slug, lastmod) from the site sitemap."""
        pending = [f"https://{host}/sitemap.xml"]
        found: dict[int, tuple[str, str, str | None]] = {}
        seen: set[str] = set()
        while pending:
            if len(seen) >= _MAX_SITEMAPS:
                raise ConnectorParseError("Nodex sitemap index exceeds bound")
            sitemap_url = pending.pop()
            if sitemap_url in seen:
                continue
            seen.add(sitemap_url)
            response = await self.context.get(
                sitemap_url, operation="nodex.sitemap", public_read=True
            )
            root = parse_xml_bounded(response.content)
            kind = _localname(root.tag)
            if kind == "sitemapindex":
                for entry in root:
                    if _localname(entry.tag) != "sitemap":
                        continue
                    loc = _child_text(entry, "loc")
                    if not loc:
                        continue
                    parts = urlsplit(loc)
                    if parts.scheme != "https" or parts.hostname != host:
                        raise ConnectorParseError("Nodex sitemap index leaves the tenant host")
                    pending.append(loc)
                continue
            if kind != "urlset":
                raise ConnectorParseError("Nodex sitemap is not a urlset")
            for entry in root:
                if _localname(entry.tag) != "url":
                    continue
                loc = _child_text(entry, "loc")
                if not loc:
                    continue
                parts = urlsplit(loc)
                match = _JOB_PATH.fullmatch(parts.path)
                if not match:
                    continue  # non-job page (home, search, docs, ...)
                if parts.scheme != "https" or parts.hostname != host:
                    raise ConnectorParseError("Nodex sitemap job URL leaves the tenant host")
                job_id = int(match.group(2))
                if job_id in found:
                    raise ConnectorParseError("Duplicate Nodex job id in sitemap")
                found[job_id] = (loc, match.group(1), _child_text(entry, "lastmod"))
        return found

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        if cursor is not None:
            raise ValueError("Nodex board listings have no cursor")
        sitemap = await self._sitemap_jobs(host)
        # Clean /search only: query pagination is robots-disallowed.
        response = await self.context.get(
            f"https://{host}/search", operation="nodex.list", public_read=True
        )
        body = response.content.decode("utf-8", "replace")
        total_match = _TOTAL.search(body)
        search_total = int(total_match.group(1).replace(",", "")) if total_match else None
        tree = parse_html_bounded(response.content)
        card_titles: dict[int, str] = {}
        for link in tree.xpath("//a[@href]"):
            href = link.get("href") or ""
            path = urlsplit(href).path if "://" in href else href
            match = _JOB_PATH.fullmatch(path)
            if not match:
                continue
            if "://" in href and urlsplit(href).hostname != host:
                raise ConnectorParseError("Nodex job link leaves the tenant host")
            card_title = " ".join(link.itertext()).strip()
            if card_title:
                card_titles.setdefault(int(match.group(2)), card_title)
        if not sitemap and search_total not in (0, None):
            raise ConnectorParseError("Nodex sitemap empty but search reports jobs")
        if not sitemap and not card_titles and search_total is None:
            raise ConnectorParseError("Nodex board shows no sitemap jobs and no search total")
        postings: list[NodexPosting] = []
        for job_id in sorted(sitemap):
            url, slug, lastmod = sitemap[job_id]
            title = card_titles.get(job_id)
            postings.append(
                NodexPosting(
                    external_id=str(job_id),
                    title=title or slug.replace("-", " "),
                    source_url=url,
                    apply_urls=(url,),
                    updated_at_raw=lastmod,
                    raw={
                        "slug": slug,
                        "title_source": "card" if title else "slug",
                    },
                    tenant_key=host,
                    source_id=self.context.config.source_id,
                )
            )
        # FULL only when the search total (when readable) reconciles
        # with the sitemap set; a mismatch makes discovered !=
        # total_expected, which ingestion records as incomplete.
        total_expected = search_total if search_total is not None else len(sitemap)
        return ListingPage(
            tuple(postings),
            is_last=True,
            total_expected=total_expected,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> NodexPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, NodexPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("Nodex detail requires a post belonging to this source")
        response = await self.context.get(
            posting.source_url, operation="nodex.detail", public_read=True
        )
        ld = _jobposting_jsonld(response.content)
        ld_url = _text(ld.get("url"))
        if ld_url is not None:
            parts = urlsplit(ld_url)
            if parts.hostname != host or not parts.path.rstrip("/").endswith(
                f"/{posting.external_id}"
            ):
                raise ConnectorParseError("Nodex detail does not match the listing post")
        title = _text(ld.get("title"))
        if not title:
            raise ConnectorParseError("Missing Nodex title")
        description = ld.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid Nodex description")
        org = ld.get("hiringOrganization")
        company = _text(org.get("name")) if isinstance(org, dict) else None
        identifier = ld.get("identifier")
        if isinstance(identifier, dict):
            identifier = identifier.get("value")
        remote = _text(ld.get("jobLocationType"))
        raw = dict(posting.raw)
        raw.update(
            {
                "identifier": identifier if isinstance(identifier, (str, int)) else None,
                "valid_through": _text(ld.get("validThrough")),
            }
        )
        return NodexPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=(ld_url or posting.source_url,),
            description_html=description or "",
            location_raw=_location_text(ld),
            salary_raw=_salary_raw(ld),
            posted_at_raw=_text(ld.get("datePosted")),
            updated_at_raw=posting.updated_at_raw,
            company_raw=company,
            employment_type_raw=_text(ld.get("employmentType")),
            remote_raw=remote.lower() if remote and remote.lower() == "telecommute" else None,
            raw=raw,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )
