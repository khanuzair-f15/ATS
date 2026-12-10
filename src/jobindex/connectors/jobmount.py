"""Public JobMount board HTML routes on arbitrary board hosts.

Protocol evidence (discovery 2026-12-07 spec; re-proved at build
2026-12-09 on minnesotajobs.com): jobs live at
``/career/{numeric_id}/{Slug}``; the board sitemap carries the
career-ID set; category/state surfaces (single-segment paths from
the sitemap, e.g. ``/accounting-auditing``) render result blocks
(``div.s-res``, 10 per page) under a displayed total ("Your search
generated N results") and paginate at ``/{surface}/{n}``. FULL only
when every surface's unique result IDs across its pages equal its
displayed total AND the union across surfaces equals the sitemap
career-ID set (sitemap-only ids resolved through detail, bounded).
Disagreement yields an incomplete listing that closes nothing.

Detail pages carry no JSON-LD (measured 2026-12-09); fields parse
from the ``table.job__fields`` ``vac_item_*`` rows, ``og:`` meta,
the ``td.job_desc_td`` description cell, and the wrapped-job
external apply target embedded in the apply script. Apply endpoints
(``/candidate/job_apply``) are robots-disallowed and never fetched.
Engine fingerprint: ``dcterms.rightsHolder`` meta ("JobMount Job
Board") plus the ``/career/`` route shape.

Detail-required; every detail fetch (including list_page sitemap
resolutions) consumes the shared 20/run enrichment budget.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
from lxml import etree
from lxml import html as lxml_html

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import (
    parse_html_bounded,
    parse_html_fragment_bounded,
    parse_xml_bounded,
)
from jobindex.db.enums import TransportClass

PLATFORM = "jobmount"

# Frozen extraction contract v1 declaration (DEP-C-16).
# rate_domain reconciled to Track B's Gate 1B contract: self-hosted
# boards admit on source + host domains (no shared platform host);
# strict spacing 0.5 rps initial default, per-instance crawl-delay
# admission-side; redirect hops re-attribute per actual host with
# credential stripping; retries re-reserve per attempt. GET-only
# surface (search POST forms are not used for enumeration).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (job_desc_td cell text)",
    "detail_fetch_route": "GET https://{board}/career/{id}/{slug}",
    "detail_budget_class": (
        "detail-required; every detail fetch (incl. list_page sitemap "
        "resolutions) consumes the shared 20/run enrichment budget"
    ),
    "rate_domain": (
        "source+host (Gate 1B multi-domain; self-hosted board host; "
        "strict spacing 0.5 rps initial, per-instance crawl-delay "
        "admission-side)"
    ),
    "extraction_state_mapping": (
        "sitemap without /career/ locs and no JobMount fingerprint -> "
        "not-this-engine (run fails); surface total != result IDs -> "
        "incomplete (closes nothing); detail 404 -> expired "
        "closed-candidate inside FULL runs only; 403/429 -> "
        "blocked/rate-limited (run stops); selector drift -> "
        "permanent-for-run (contract tests pin vac_item_* selectors)"
    ),
    "description_languages": "per-tenant (detail text as posted)",
    "description_stability": "sha256 of (external_id, title, description text)",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "FULL-conditional: every sitemap-listed surface's displayed "
        "total == its unique result IDs AND surface union == sitemap "
        "career-ID set (identity reconciliation; count equality "
        "alone never authorizes closures)"
    ),
}

_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_CAREER_PATH = re.compile(r"/career/([1-9][0-9]*)/([A-Za-z0-9][A-Za-z0-9\-]*)/?")
_BOARD_PATH = re.compile(
    r"(?:/|/career/[1-9][0-9]*/[A-Za-z0-9][A-Za-z0-9\-]*/?|/[a-z0-9][a-z0-9\-]*/?)?"
)
_SURFACE_PATH = re.compile(r"/([a-z0-9][a-z0-9\-]*)/?")
_RESERVED_SEGMENTS = frozenset(
    {
        "admin",
        "candidate",
        "career",
        "cm",
        "css",
        "employer",
        "images",
        "imglib",
        "js",
        "main",
        "static",
    }
)
_MAX_SURFACES = 100
_MAX_SURFACE_PAGES = 200
_MAX_IDS = 5000
_MAX_DETAIL_RESOLUTIONS = 20
_GENERATED = re.compile(r"generated\s*(\d+)\s*results?", re.IGNORECASE)
_SALARY = re.compile(
    r"\$\s*[0-9][0-9,]*\.?[0-9]*\s*(?:to|[-\u2013])\s*\$\s*[0-9][0-9,]*\.?[0-9]*\s*"
    r"(?:annually|yearly|per year|hourly|per hour|monthly|per month|weekly|per week)?",
    re.IGNORECASE,
)
_SALARY_SINGLE = re.compile(
    r"\$\s*[0-9][0-9,]*\.?[0-9]*\s*"
    r"(?:annually|yearly|per year|hourly|per hour|monthly|per month|weekly|per week)",
    re.IGNORECASE,
)
_AGE = re.compile(r"\b(\d+)\s+(hour|day|week|month)s?\s+ago\b", re.IGNORECASE)
_RURL = re.compile(r"var\s+rUrl\s*=\s*'([^']+)'")
_TELEWORK = re.compile(r"telework\s+eligible\s*:\s*(yes|no)", re.IGNORECASE)


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def discover_board(url: str) -> Tenant:
    """Canonical identity for a JobMount board or job URL on any host."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported JobMount board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported JobMount board URL") from exc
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
        raise ValueError("Unsupported JobMount board URL")
    return Tenant(host, f"https://{host}/")


@dataclass(frozen=True, slots=True, kw_only=True)
class JobMountPosting(RawPosting):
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


def _meta(tree: Any, key: str) -> str | None:
    values = tree.xpath(f'//meta[@property="{key}"]/@content | //meta[@name="{key}"]/@content')
    if isinstance(values, list) and values:
        return str(values[0]).strip() or None
    return None


def _clean_text(element: Any) -> str:
    if not isinstance(element, etree._Element):
        return ""
    return " ".join("".join(str(t) for t in element.itertext()).split())


class JobMountConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.FULL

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
            raise ValueError("JobMount source and board do not match")
        return host

    async def _sitemap(self, host: str) -> tuple[dict[str, str], list[str]]:
        """(career id -> canonical URL, surface paths) from the sitemap."""
        response = await self.context.get(
            f"https://{host}/sitemap.xml", operation="jobmount.sitemap", public_read=True
        )
        root = parse_xml_bounded(response.content)
        if _localname(root.tag) != "urlset":
            raise ConnectorParseError("JobMount sitemap is not a urlset")
        careers: dict[str, str] = {}
        surfaces: list[str] = []
        for entry in root:
            if _localname(entry.tag) != "url":
                continue
            loc = _child_text(entry, "loc")
            if not loc:
                continue
            parts = urlsplit(loc)
            if parts.scheme != "https" or parts.hostname != host:
                continue
            career = _CAREER_PATH.fullmatch(parts.path)
            if career:
                job_id = career.group(1)
                if job_id in careers and careers[job_id] != loc:
                    raise ConnectorParseError("Conflicting JobMount career URL for id")
                careers[job_id] = loc
                continue
            surface = _SURFACE_PATH.fullmatch(parts.path)
            if surface and surface.group(1) not in _RESERVED_SEGMENTS:
                surfaces.append(f"/{surface.group(1)}")
        surfaces = sorted(set(surfaces))
        if len(surfaces) > _MAX_SURFACES:
            raise ConnectorParseError("JobMount surface count exceeds bound")
        if len(careers) > _MAX_IDS:
            raise ConnectorParseError("JobMount board exceeds enumeration bound")
        return careers, surfaces

    def _surface_jobs(self, tree: Any, host: str) -> tuple[int, dict[str, tuple[str, str]]]:
        """(displayed total, id -> (url, title)) for one surface page."""
        body_text = _clean_text(tree)
        total_match = _GENERATED.search(body_text)
        if total_match is None:
            raise ConnectorParseError("JobMount surface has no displayed result total")
        total = int(total_match.group(1))
        jobs: dict[str, tuple[str, str]] = {}
        for block in tree.xpath(
            '//div[contains(concat(" ", normalize-space(@class), " "), " s-res ")]'
        ):
            if not isinstance(block, etree._Element):
                continue
            for anchor in block.iter("a"):
                href = anchor.get("href") or ""
                parts = urlsplit(href)
                if parts.hostname not in (None, host) or parts.scheme not in ("", "https"):
                    continue
                match = _CAREER_PATH.fullmatch(parts.path)
                if not match:
                    continue
                job_id = match.group(1)
                url = f"https://{host}/career/{job_id}/{match.group(2)}"
                previous = jobs.setdefault(job_id, (url, _clean_text(anchor)))
                if previous[0] != url:
                    raise ConnectorParseError("Conflicting JobMount career URL for id")
        return total, jobs

    def _listing_posting(self, job_id: str, url: str, title: str, host: str) -> JobMountPosting:
        fallback = not title
        if fallback:
            title = url.rsplit("/", 1)[-1].replace("-", " ").strip() or job_id
        return JobMountPosting(
            external_id=job_id,
            title=title,
            source_url=url,
            apply_urls=(url,),
            raw={"slug_title_fallback": fallback},
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    @staticmethod
    def _parse_cursor(
        cursor: str | None,
    ) -> tuple[int, int, int, list[str], list[str], list[str]] | None:
        """(surface index, surface page, surface total, surface ids,
        collected ids, surfaces). Surface page 0 is the bare surface
        path; page n>=1 is ``{surface}/{n}``."""
        if cursor is None:
            return None
        parts = cursor.split("|")
        if len(parts) != 6:
            raise ValueError("Invalid JobMount pagination cursor")
        index_text, page_text, stotal_text, sids_text, ids_text, surfaces_text = parts
        try:
            index, page, stotal = int(index_text), int(page_text), int(stotal_text)
        except ValueError as exc:
            raise ValueError("Invalid JobMount pagination cursor") from exc
        sids = [i for i in sids_text.split(",") if i] if sids_text else []
        ids = [i for i in ids_text.split(",") if i] if ids_text else []
        surfaces = [s for s in surfaces_text.split(",") if s] if surfaces_text else []
        if (
            index < 0
            or page < 0
            or page > _MAX_SURFACE_PAGES
            or stotal < -1
            or len(sids) > _MAX_IDS
            or len(ids) > _MAX_IDS
            or not all(i.isdigit() for i in sids + ids)
            or len(surfaces) > _MAX_SURFACES
            or not all(_SURFACE_PATH.fullmatch(s) for s in surfaces)
        ):
            raise ValueError("Invalid JobMount pagination cursor")
        return index, page, stotal, sids, ids, surfaces

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        parsed = self._parse_cursor(cursor)
        if parsed is None:
            careers, surfaces = await self._sitemap(host)
            if not careers and not surfaces:
                raise ConnectorParseError("Sitemap carries no JobMount career or surface URLs")
            index, page, stotal = 0, 0, -1
            sids: list[str] = []
            collected: list[str] = []
            if not surfaces:
                # No surfaces to walk: every sitemap id must resolve
                # through detail (bounded) for the proof to stand.
                return await self._finalize(tenant, host, careers, collected, 200)
        else:
            index, page, stotal, sids, collected, surfaces = parsed
            careers = None  # re-fetched at finalize for the identity proof
        surface = surfaces[index]
        path = surface if page == 0 else f"{surface}/{page}"
        response = await self.context.get(
            f"https://{host}{path}", operation="jobmount.list", public_read=True
        )
        tree = parse_html_bounded(response.content)
        total, jobs = self._surface_jobs(tree, host)
        if stotal == -1:
            stotal = total
        elif total != stotal:
            raise ConnectorParseError(
                "JobMount surface total changed mid-walk; listing incomplete"
            )
        new_sids = [job_id for job_id in jobs if job_id not in sids]
        if not new_sids and len(sids) < stotal:
            raise ConnectorParseError(
                "JobMount surface page added no results before its total; listing incomplete"
            )
        sids = sids + new_sids
        if len(sids) > stotal:
            raise ConnectorParseError(
                "JobMount surface results exceed its displayed total; listing incomplete"
            )
        new_ids = [job_id for job_id in new_sids if job_id not in collected]
        postings = tuple(
            self._listing_posting(job_id, jobs[job_id][0], jobs[job_id][1], host)
            for job_id in new_ids
        )
        collected = collected + new_ids
        if len(collected) > _MAX_IDS:
            raise ConnectorParseError("JobMount board exceeds enumeration bound")
        if len(sids) < stotal:
            if page >= _MAX_SURFACE_PAGES:
                raise ConnectorParseError(
                    "JobMount surface pagination exceeds bound; listing incomplete"
                )
            return ListingPage(
                postings,
                next_cursor=(
                    f"{index}|{page + 1}|{stotal}|{','.join(sids)}|"
                    f"{','.join(collected)}|{','.join(surfaces)}"
                ),
                is_last=False,
                http_status=response.status_code,
            )
        # Surface complete: unique result ids == displayed total.
        if index + 1 < len(surfaces):
            return ListingPage(
                postings,
                next_cursor=f"{index + 1}|0|-1||{','.join(collected)}|{','.join(surfaces)}",
                is_last=False,
                http_status=response.status_code,
            )
        if careers is None:
            careers, _ = await self._sitemap(host)
        final = await self._finalize(tenant, host, careers, collected, response.status_code)
        return ListingPage(
            postings + final.postings,
            is_last=True,
            total_expected=final.total_expected,
            http_status=response.status_code,
        )

    async def _finalize(
        self,
        tenant: Tenant,
        host: str,
        careers: dict[str, str],
        collected: list[str],
        http_status: int,
    ) -> ListingPage:
        missing = sorted(set(careers) - set(collected))
        if len(missing) > _MAX_DETAIL_RESOLUTIONS:
            raise ConnectorParseError("JobMount sitemap/surface mismatch exceeds resolution bound")
        resolved: list[JobMountPosting] = []
        stale = 0
        for job_id in missing:
            stub = self._listing_posting(job_id, careers[job_id], "", host)
            try:
                resolved.append(await self.fetch_detail(tenant, stub))
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    # Sitemap lag: the sitemap still lists an expired
                    # job. It is excluded from the expected total;
                    # surface-only ids (newer than the sitemap) are
                    # already proven by their surface totals.
                    stale += 1
                    continue
                raise
        return ListingPage(
            tuple(resolved),
            is_last=True,
            total_expected=len(collected) + len(resolved),
            http_status=http_status,
        )

    def _field(self, tree: Any, css_class: str) -> str | None:
        rows = tree.xpath(
            f'//td[contains(concat(" ", normalize-space(@class), " "), " {css_class} ")]'
            "/following-sibling::td[1]"
        )
        if isinstance(rows, list) and rows:
            return _clean_text(rows[0]) or None
        return None

    def _description_html(self, tree: Any) -> str:
        cells = tree.xpath(
            '//td[contains(concat(" ", normalize-space(@class), " "), " job_desc_td ")]'
        )
        if not isinstance(cells, list) or not cells or not isinstance(cells[0], etree._Element):
            raise ConnectorParseError("JobMount detail has no description cell")
        cell = cells[0]
        scripts = cell.xpath(".//script | .//style")
        if isinstance(scripts, list):
            for script in scripts:
                if isinstance(script, etree._Element):
                    parent = script.getparent()
                    if parent is not None:
                        parent.remove(script)
        fragment = parse_html_fragment_bounded(lxml_html.tostring(cell))
        text = _clean_text(fragment)
        if not text:
            raise ConnectorParseError("JobMount detail description is empty")
        return text

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> JobMountPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, JobMountPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("JobMount detail requires a posting of this source")
        response = await self.context.get(
            posting.source_url, operation="jobmount.detail", public_read=True
        )
        tree = parse_html_bounded(response.content)
        holder = _meta(tree, "dcterms.rightsHolder") or ""
        if "jobmount" not in holder.casefold():
            raise ConnectorParseError("JobMount detail lacks the engine fingerprint")
        canonical = _meta(tree, "og:url")
        if canonical:
            match = _CAREER_PATH.fullmatch(urlsplit(canonical).path)
            if not match or match.group(1) != posting.external_id:
                raise ConnectorParseError("JobMount canonical URL does not match the listing post")
        og_title = _meta(tree, "og:title") or ""
        title = og_title.split(" Job in ")[0].strip() or posting.title
        if not title:
            raise ConnectorParseError("JobMount detail has no title")
        description = self._description_html(tree)
        employer = self._field(tree, "vac_item_employer")
        job_type = self._field(tree, "vac_item_job_type")
        city = self._field(tree, "vac_item_city") or self._field(tree, "vac_item_location_section")
        region = self._field(tree, "vac_item_region")
        location = ", ".join(p for p in (city, region) if p) or None
        salary_match = _SALARY.search(description) or _SALARY_SINGLE.search(description)
        salary_raw = " ".join(salary_match.group(0).split()) if salary_match else None
        post_dates = tree.xpath(
            '//span[contains(concat(" ", normalize-space(@class), " "), " post_date ")]'
        )
        posted_raw = (
            _clean_text(post_dates[0]) if isinstance(post_dates, list) and post_dates else None
        )
        if posted_raw is not None and not _AGE.search(posted_raw):
            posted_raw = None
        if posted_raw is None:
            age = _AGE.search(_clean_text(tree))
            posted_raw = f"{age.group(1)} {age.group(2)}s ago" if age else None
        telework = _TELEWORK.search(_clean_text(tree))
        remote: str | None = None
        if telework and telework.group(1).casefold() == "yes":
            remote = "remote-eligible"
        elif location and "(hybrid)" in location.casefold():
            remote = "hybrid"
        apply_url = posting.source_url
        rurl = _RURL.search(response.text)
        if rurl:
            candidate = rurl.group(1).replace("&amp;", "&")
            parts = urlsplit(candidate)
            if parts.scheme == "https" and parts.hostname:
                apply_url = candidate
        raw: dict[str, object] = {
            "job_ref": self._field(tree, "vac_item_ref"),
            "post_code": self._field(tree, "vac_item_post_code"),
            "posted_estimated": posted_raw is not None,
            "salary_currency_inferred": salary_raw is not None,
            "wrapped_apply": apply_url != posting.source_url,
        }
        return JobMountPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=(apply_url,),
            description_html=description,
            location_raw=location,
            salary_raw=salary_raw,
            posted_at_raw=posted_raw,
            raw=raw,
            company_raw=employer,
            employment_type_raw=job_type,
            remote_raw=remote,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )
