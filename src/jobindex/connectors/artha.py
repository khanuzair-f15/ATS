"""Public Artha job-board sitemap enumeration on board hosts.

Protocol evidence (discovery 2026-12-07 spec; re-proved at build
2026-12-09 on demo + medskil boards): the root sitemap index lists
``/jd/{n}/sitemap.xml`` shards; each shard enumerates
``/job-detail/{slug}(-{numeric_id})`` URLs; shard exhaustion is
proven by an empty-urlset shard (or 404) past the last listed
shard. Slugs without a numeric suffix keep the full slug as the
external id.

Detail pages sit behind bot protection that returns 403 to the
honest research user-agent (verified 2026-12-07 and re-confirmed
2026-12-09). That 403 is a stop, never circumvented: the connector
raises it as blocked, enumeration runs as WINDOWED (closures
forbidden while detail is blocked), and the platform is DOCUMENTED
with a fetch-pending ceiling until a compliant fetch arrangement
exists (error register ERR-D-2026-028). The detail parser is
JSON-LD-first with a defensive HTML fallback built from the
discovery browser-extracted sample; it is fixture-verified only
while the route stays blocked.

Detail-required; every detail fetch consumes the shared 20/run
enrichment budget once the route unblocks.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
from lxml import etree

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded, parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "artha"

# Frozen extraction contract v1 declaration (DEP-C-16).
# rate_domain reconciled to Track B's Gate 1B contract: self-hosted
# boards admit on source + host domains (no shared platform host);
# strict spacing 0.5 rps initial default, per-instance crawl-delay
# admission-side; redirect hops re-attribute per actual host with
# credential stripping; retries re-reserve per attempt. GET-only
# surface. Enumeration is WINDOWED while the detail route is
# bot-blocked: content claims and closures are forbidden.
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required (route blocked: 403 to honest UA)",
    "description_format": "html (detail page; JSON-LD preferred when present)",
    "detail_fetch_route": "GET https://{board}/job-detail/{slug}(-{id})",
    "detail_budget_class": (
        "detail-required; every detail fetch consumes the shared "
        "20/run enrichment budget (inert while the route is blocked)"
    ),
    "rate_domain": (
        "source+host (Gate 1B multi-domain; self-hosted board host; "
        "strict spacing 0.5 rps initial, per-instance crawl-delay "
        "admission-side)"
    ),
    "extraction_state_mapping": (
        "root sitemap without /jd/ shards -> not-this-engine (run "
        "fails); shard fetch failure before exhaustion -> incomplete "
        "(closes nothing); detail 403 -> blocked/external-restriction "
        "(run stops; never circumvented); detail 404 -> expired "
        "candidate only after the route unblocks inside FULL runs; "
        "parse drift -> permanent-for-run"
    ),
    "description_languages": "per-tenant (detail text as posted)",
    "description_stability": "sha256 of (external_id, title, description text)",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "WINDOWED while detail is blocked: enumeration completeness "
        "only (shard exhaustion + union), closures forbidden. FULL "
        "requires shard exhaustion AND >=99% detail success after a "
        "compliant fetch arrangement lands"
    ),
}

_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_SLUG = r"[a-z0-9][a-z0-9\-]*"
_JOB_PATH = re.compile(rf"/job-detail/({_SLUG})/?")
# The >=6-digit slug suffix is a shared template/batch id, not a
# per-job id (measured 2026-12-09: suffix 1831205 spans 8 distinct
# jobs on the demo board; 13 duplicated suffixes on medskil). The
# full slug is the unique job identity; the suffix is kept in raw.
_NUMERIC_SUFFIX = re.compile(r"-([0-9]{6,})$")
_SHARD_PATH = re.compile(r"/jd/([1-9][0-9]*)/sitemap\.xml")
_BOARD_PATH = re.compile(rf"(?:/|/job-detail/{_SLUG}/?)?")
_MAX_SHARDS = 100
_MAX_IDS = 20000
_MAX_LD_BLOCKS = 20
_INR_RANGE = re.compile(
    r"(?:₹|Rs\.?|INR)\s*[0-9][0-9,]*(?:\.[0-9]+)?\s*"
    r"(?:LPA|lakhs?|per annum|per year|annually)?\s*"
    r"(?:[-\u2013]|to)\s*(?:₹|Rs\.?|INR)?\s*[0-9][0-9,]*(?:\.[0-9]+)?\s*"
    r"(?:LPA|lakhs?|per annum|per year|annually)?",
    re.IGNORECASE,
)
_INR_SINGLE = re.compile(
    r"(?:₹|Rs\.?|INR)\s*[0-9][0-9,]*(?:\.[0-9]+)?\s*"
    r"(?:LPA|lakhs?|per annum|per year|annually|per month|monthly)",
    re.IGNORECASE,
)
_REMOTE_MARKERS = (
    ("work from anywhere", "remote"),
    ("work from home", "remote"),
    ("remote", "remote"),
    ("hybrid", "hybrid"),
    ("on-site", "onsite"),
    ("onsite", "onsite"),
    ("on site", "onsite"),
)


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def discover_board(url: str) -> Tenant:
    """Canonical identity for an Artha board or job URL on any host."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported Artha board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Artha board URL") from exc
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or not _valid_host(host)
        or not _BOARD_PATH.fullmatch(parts.path)
    ):
        raise ValueError("Unsupported Artha board URL")
    return Tenant(host, f"https://{host}/")


@dataclass(frozen=True, slots=True, kw_only=True)
class ArthaPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _localname(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child_text(element: Any, name: str) -> str | None:
    for child in element:
        if _localname(child.tag) == name:
            return (child.text or "").strip() or None
    return None


def _external_id(slug: str) -> str:
    return slug


def _numeric_suffix(slug: str) -> str | None:
    match = _NUMERIC_SUFFIX.search(slug)
    return match.group(1) if match else None


def _slug_title(slug: str) -> str:
    base = slug[: match.start()] if (match := _NUMERIC_SUFFIX.search(slug)) else slug
    return " ".join(base.split("-")).strip() or slug


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Artha text field")
    return value.strip() or None


def _clean_text(element: Any) -> str:
    if not isinstance(element, etree._Element):
        return ""
    return " ".join("".join(str(t) for t in element.itertext()).split())


class ArthaConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    # WINDOWED while the detail route is bot-blocked: enumeration may
    # be complete, but content claims and closures stay forbidden
    # until a compliant fetch arrangement lands and FULL is re-proved.
    completeness = Completeness.WINDOWED

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _host(self, tenant: Tenant) -> str:
        host = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or host != tenant.tenant_key
        ):
            raise ValueError("Artha source and board do not match")
        return host

    async def _shard_jobs(self, host: str, shard: int) -> dict[str, tuple[str, str | None]] | None:
        """Job id -> (url, lastmod); None when the shard is exhausted."""
        url = f"https://{host}/jd/{shard}/sitemap.xml"
        try:
            response = await self.context.get(url, operation="artha.sitemap", public_read=True)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None
            raise
        root = parse_xml_bounded(response.content)
        if _localname(root.tag) != "urlset":
            raise ConnectorParseError("Artha shard is not a urlset")
        jobs: dict[str, tuple[str, str | None]] = {}
        for entry in root:
            if _localname(entry.tag) != "url":
                continue
            loc = _child_text(entry, "loc")
            if not loc:
                continue
            parts = urlsplit(loc)
            match = _JOB_PATH.fullmatch(parts.path)
            if not match:
                continue
            if parts.scheme != "https" or parts.hostname != host:
                raise ConnectorParseError("Artha shard job URL leaves the tenant host")
            job_id = _external_id(match.group(1))
            if job_id in jobs and jobs[job_id][0] != loc:
                raise ConnectorParseError("Conflicting Artha job URL for id")
            jobs[job_id] = (loc, _child_text(entry, "lastmod"))
        return jobs or None

    async def _enumerate(self, host: str) -> dict[str, tuple[str, str | None]]:
        response = await self.context.get(
            f"https://{host}/sitemap.xml", operation="artha.sitemap", public_read=True
        )
        root = parse_xml_bounded(response.content)
        if _localname(root.tag) != "sitemapindex":
            raise ConnectorParseError("Artha root sitemap is not an index")
        listed: list[int] = []
        for entry in root:
            if _localname(entry.tag) != "sitemap":
                continue
            loc = _child_text(entry, "loc")
            if not loc:
                continue
            parts = urlsplit(loc)
            match = _SHARD_PATH.fullmatch(parts.path)
            if match:
                if parts.scheme != "https" or parts.hostname != host:
                    raise ConnectorParseError("Artha shard URL leaves the tenant host")
                listed.append(int(match.group(1)))
        if not listed:
            raise ConnectorParseError("Root sitemap carries no Artha job shards")
        jobs: dict[str, tuple[str, str | None]] = {}
        shard = min(listed)
        while True:
            if shard > _MAX_SHARDS:
                raise ConnectorParseError("Artha shard count exceeds bound")
            shard_jobs = await self._shard_jobs(host, shard)
            if shard_jobs is None:
                if shard <= max(listed):
                    raise ConnectorParseError(
                        "Artha shard exhausted before the last listed shard; enumeration incomplete"
                    )
                break
            for job_id, value in shard_jobs.items():
                if job_id in jobs and jobs[job_id][0] != value[0]:
                    raise ConnectorParseError("Conflicting Artha job URL for id")
                jobs[job_id] = value
            if len(jobs) > _MAX_IDS:
                raise ConnectorParseError("Artha board exceeds enumeration bound")
            shard += 1
        return jobs

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        if cursor is not None:
            raise ValueError("Artha enumeration is single-shot")
        jobs = await self._enumerate(host)
        postings = tuple(
            ArthaPosting(
                external_id=job_id,
                title=_slug_title(url.rsplit("/", 1)[-1]),
                source_url=url,
                apply_urls=(url,),
                raw={
                    "title_source": "slug",
                    "sitemap_lastmod": lastmod,
                    "numeric_suffix": _numeric_suffix(job_id),
                },
                tenant_key=host,
                source_id=self.context.config.source_id,
            )
            for job_id, (url, lastmod) in sorted(jobs.items())
        )
        return ListingPage(
            postings,
            is_last=True,
            total_expected=len(jobs),
            http_status=200,
        )

    def _jobposting_jsonld(self, tree: Any) -> dict[str, Any] | None:
        blocks = tree.xpath('//script[@type="application/ld+json"]')
        if not isinstance(blocks, list):
            raise ConnectorParseError("Invalid Artha job-page HTML")
        if len(blocks) > _MAX_LD_BLOCKS:
            raise ConnectorParseError("Artha job page exceeds JSON-LD block bound")
        for block in blocks:
            text = (
                "".join(str(t) for t in block.itertext())
                if isinstance(block, etree._Element)
                else ""
            )
            if not text or not text.strip():
                continue
            value = parse_json_bounded(text)
            candidates: list[Any] = [value]
            if isinstance(value, dict) and isinstance(value.get("@graph"), list):
                candidates.extend(value["@graph"])
            for candidate in candidates:
                if isinstance(candidate, dict) and candidate.get("@type") == "JobPosting":
                    return candidate
        return None

    def _from_jsonld(self, ld: dict[str, Any], posting: ArthaPosting, host: str) -> ArthaPosting:
        identifier = ld.get("identifier")
        ident_value: object = (
            identifier.get("value") if isinstance(identifier, dict) else identifier
        )
        if ident_value is not None and str(ident_value) != posting.external_id:
            raise ConnectorParseError("Artha JSON-LD identifier mismatch")
        title = _text(ld.get("title"))
        if not title:
            raise ConnectorParseError("Invalid Artha JSON-LD title")
        description = ld.get("description")
        if not isinstance(description, str) or not description.strip():
            raise ConnectorParseError("Invalid Artha JSON-LD description")
        org = ld.get("hiringOrganization")
        company = _text(org.get("name")) if isinstance(org, dict) else None
        employment = ld.get("employmentType")
        employment_raw = _text(employment) if isinstance(employment, str) else None
        if employment is not None and employment_raw is None:
            raise ConnectorParseError("Invalid Artha employmentType")
        location_type = _text(ld.get("jobLocationType"))
        remote = "remote" if location_type and location_type.upper() == "TELECOMMUTE" else None
        return ArthaPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=(posting.source_url,),
            description_html=description,
            posted_at_raw=_text(ld.get("datePosted")),
            raw={"detail_source": "json-ld"},
            company_raw=company,
            employment_type_raw=employment_raw,
            remote_raw=remote,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    def _from_html(self, tree: Any, posting: ArthaPosting, host: str) -> ArthaPosting:
        headings = tree.xpath("//h1")
        title = _clean_text(headings[0]) if isinstance(headings, list) and headings else ""
        if not title:
            raise ConnectorParseError("Artha detail has no title heading")
        body = tree.xpath("//body")
        text = _clean_text(body[0]) if isinstance(body, list) and body else ""
        if not text:
            raise ConnectorParseError("Artha detail body is empty")
        salary_match = _INR_RANGE.search(text) or _INR_SINGLE.search(text)
        salary_raw = " ".join(salary_match.group(0).split()) if salary_match else None
        lowered = text.casefold()
        remote: str | None = None
        for marker, value in _REMOTE_MARKERS:
            if marker in lowered:
                remote = value
                break
        published = tree.xpath('//meta[@property="article:published_time"]/@content')
        posted_raw = str(published[0]) if isinstance(published, list) and published else None
        return ArthaPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=(posting.source_url,),
            description_html=text,
            salary_raw=salary_raw,
            posted_at_raw=posted_raw,
            raw={"detail_source": "html", "posted_estimated": posted_raw is None},
            remote_raw=remote,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> ArthaPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, ArthaPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
        ):
            raise ValueError("Artha detail requires a posting of this source")
        # The detail route currently answers 403 (bot protection) to
        # the honest user-agent; context.get raises it as blocked.
        # That stop is never circumvented here.
        response = await self.context.get(
            posting.source_url, operation="artha.detail", public_read=True
        )
        tree = parse_html_bounded(response.content)
        canonicals = tree.xpath('//link[@rel="canonical"]/@href')
        if isinstance(canonicals, list) and canonicals:
            match = _JOB_PATH.fullmatch(urlsplit(str(canonicals[0])).path)
            if not match or _external_id(match.group(1)) != posting.external_id:
                raise ConnectorParseError("Artha canonical URL does not match the listing post")
        ld = self._jobposting_jsonld(tree)
        if ld is not None:
            return self._from_jsonld(ld, posting, host)
        return self._from_html(tree, posting, host)
