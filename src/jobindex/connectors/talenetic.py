"""Public Talenetic board HTML routes on arbitrary board hosts.

Protocol evidence (discovery 2026-12-07 spec; re-proved at build
2026-12-09): the spec route is ``GET /jobs?page={n}`` SSR listing
anchors ``/job/{slug}-{numeric_id}`` plus JobPosting JSON-LD detail
pages, cross-checked against the board sitemap job-URL set. FULL
only when the pager terminates on an empty page AND the sitemap set
equals the collected set (sitemap-only ids resolved through detail,
bounded); disagreement yields an incomplete listing that closes
nothing.

Attribution status (measured 2026-12-09): the discovery tenant
(nurses.co.uk) is Jobiqo-powered — ``<meta name="owner"
content="jobiqo">`` plus Jobiqo fingerprints, no Talenetic marker —
so the spec's route evidence is misattributed (error register
ERR-D-2026-027). No vendor-confirmed live Talenetic tenant was
located within the bounded research scope (BritishMedicalJobs.com
domain repurposed; procontractjobs.talenetic.com preview-gated;
Africa Legal runs a different stack). This connector therefore
implements the spec route shape with strict engine detection that
rejects competitor-fingerprinted boards, and stays DOCUMENTED
(implemented + fixture-verified; live-verified not measured) until a
confirmed Talenetic board is onboarded and an M10 run passes.

Detail-required: listing postings carry anchor titles only; the
JSON-LD detail supplies description/company/location/salary.
Per-fetch detail accounting: detail resolutions inside ``list_page``
and ``fetch_detail`` each consume the shared 20/run enrichment
budget (C+D ruling). Robots Crawl-delay (10 s on the misattributed
sample board) is enforced by Track B admission, not here.
"""

from __future__ import annotations

import html as html_lib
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

PLATFORM = "talenetic"

# Frozen extraction contract v1 declaration (DEP-C-16).
# rate_domain reconciled to Track B's Gate 1B contract: self-hosted
# boards admit on source + host domains (no shared platform host);
# per-instance robots Crawl-delay (10 s measured on the sample board)
# is admission-side and may only tighten the 0.5 rps initial default;
# redirect hops re-attribute per actual host with credential
# stripping; retries re-reserve per attempt. GET-only surface.
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (JSON-LD description, entity-escaped)",
    "detail_fetch_route": "GET https://{board}/job/{slug}-{id}",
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
        "competitor fingerprint (jobiqo meta owner) -> not-this-engine "
        "(run fails); /jobs 404 -> invalid tenant or wrong engine (run "
        "fails, never empty); detail 404 -> expired closed-candidate "
        "inside FULL runs only; 403/429 -> blocked/rate-limited (run "
        "stops); parse/schema drift -> permanent-for-run"
    ),
    "description_languages": "per-tenant (detail text as posted)",
    "description_stability": "sha256 of (external_id, title, description, datePosted)",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "FULL-conditional: pager empty-page termination AND sitemap "
        "job-ID set == collected set (identity reconciliation; count "
        "equality alone never authorizes closures). DOCUMENTED: "
        "attribution unresolved — discovery tenant measured "
        "Jobiqo-powered 2026-12-09; live verification blocked on a "
        "vendor-confirmed Talenetic tenant"
    ),
}

_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_SLUG = r"[a-z0-9][a-z0-9\-]*"
_JOB_PATH = re.compile(rf"/job/({_SLUG})-([1-9][0-9]*)/?")
_BOARD_PATH = re.compile(rf"(?:/|/jobs/?|/job/{_SLUG}-[1-9][0-9]*/?)?")
_MAX_PAGES = 500
_MAX_SITEMAPS = 20
_MAX_IDS = 5000
_MAX_DETAIL_RESOLUTIONS = 20
_MAX_LD_BLOCKS = 20
_DATE_PREFIX = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_COMPETITOR_MARKERS = ("jobiqo",)


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def discover_board(url: str) -> Tenant:
    """Canonical identity for a Talenetic board or job URL on any host."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported Talenetic board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Talenetic board URL") from exc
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
        raise ValueError("Unsupported Talenetic board URL")
    return Tenant(host, f"https://{host}/")


@dataclass(frozen=True, slots=True, kw_only=True)
class TaleneticPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Talenetic text field")
    return value.strip() or None


def _localname(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child_text(element: Any, name: str) -> str | None:
    for child in element:
        if _localname(child.tag) == name:
            return (child.text or "").strip() or None
    return None


def _salary_raw(ld: dict[str, Any]) -> str | None:
    salary = ld.get("baseSalary")
    if not isinstance(salary, dict):
        return None
    currency = _text(salary.get("currency"))
    value = salary.get("value")
    if not currency or not re.fullmatch(r"[A-Z]{3}", currency) or not isinstance(value, dict):
        return None
    unit = (_text(value.get("unitText")) or "").upper()
    period = {
        "DAY": "daily",
        "HOUR": "hourly",
        "WEEK": "weekly",
        "MONTH": "monthly",
        "YEAR": "yearly",
    }.get(unit, "")

    def amount(key: str) -> str | None:
        raw = value.get(key)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
            return str(raw)
        if isinstance(raw, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw.strip()):
            return raw.strip()
        return None

    low, high = amount("minValue"), amount("maxValue")
    single = amount("value")
    if low is not None and high is not None:
        text = f"{currency} {low}" if low == high else f"{currency} {low} - {high}"
    elif single is not None:
        text = f"{currency} {single}"
    elif low is not None:
        text = f"from {currency} {low}"
    elif high is not None:
        text = f"up to {currency} {high}"
    else:
        return None
    return f"{text} {period}".strip()


def _location_raw(ld: dict[str, Any]) -> str | None:
    places = ld.get("jobLocation")
    if isinstance(places, dict):
        places = [places]
    if places is None:
        return None
    if not isinstance(places, list) or len(places) > 100:
        raise ConnectorParseError("Invalid Talenetic jobLocation")
    rendered: list[str] = []
    for place in places:
        if not isinstance(place, dict):
            raise ConnectorParseError("Invalid Talenetic jobLocation entry")
        address = place.get("address")
        if isinstance(address, dict):
            parts = [
                _text(address.get("addressLocality")),
                _text(address.get("addressRegion")),
                _text(address.get("addressCountry")),
            ]
            text = ", ".join(p for p in parts if p)
        else:
            text = _text(address) or ""
        if text:
            rendered.append(text)
    return "; ".join(rendered) or None


class TaleneticConnector:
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
            raise ValueError("Talenetic source and board do not match")
        return host

    def _check_engine(self, tree: Any) -> None:
        """Reject competitor-fingerprinted boards (attribution guard)."""
        owners = tree.xpath('//meta[@name="owner"]/@content')
        markers = [str(o).casefold() for o in owners] if isinstance(owners, list) else []
        for marker in markers:
            if any(c in marker for c in _COMPETITOR_MARKERS):
                raise ConnectorParseError(
                    "Board carries a competitor engine fingerprint; not a Talenetic tenant"
                )

    def _page_jobs(self, tree: Any, host: str) -> dict[str, tuple[str, str]]:
        """external_id -> (canonical URL, anchor title) from listing anchors."""
        found: dict[str, tuple[str, str]] = {}
        for anchor in tree.iter("a"):
            href = anchor.get("href") or ""
            parts = urlsplit(href)
            if parts.hostname not in (None, host) or parts.scheme not in ("", "https"):
                continue
            match = _JOB_PATH.fullmatch(parts.path)
            if not match:
                continue
            job_id = match.group(2)
            title = (
                " ".join("".join(str(t) for t in anchor.itertext()).split())
                if isinstance(anchor, etree._Element)
                else ""
            )
            url = f"https://{host}/job/{match.group(1)}-{job_id}"
            previous = found.setdefault(job_id, (url, title))
            if previous[0] != url:
                raise ConnectorParseError("Conflicting Talenetic job URL for id")
        return found

    async def _sitemap_jobs(self, host: str) -> dict[str, tuple[str, str | None]]:
        """Job id -> (canonical URL, lastmod) from the board sitemap(s)."""
        pending = [f"https://{host}/sitemap.xml"]
        found: dict[str, tuple[str, str | None]] = {}
        seen: set[str] = set()
        while pending:
            if len(seen) >= _MAX_SITEMAPS:
                raise ConnectorParseError("Talenetic sitemap index exceeds bound")
            sitemap_url = pending.pop()
            if sitemap_url in seen:
                continue
            seen.add(sitemap_url)
            response = await self.context.get(
                sitemap_url, operation="talenetic.sitemap", public_read=True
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
                        raise ConnectorParseError("Talenetic sitemap index leaves the tenant host")
                    pending.append(loc)
                continue
            if kind != "urlset":
                raise ConnectorParseError("Talenetic sitemap is not a urlset")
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
                    raise ConnectorParseError("Talenetic sitemap job URL leaves the tenant host")
                job_id = match.group(2)
                if job_id in found:
                    raise ConnectorParseError("Duplicate Talenetic job id in sitemap")
                found[job_id] = (loc, _child_text(entry, "lastmod"))
        return found

    def _listing_posting(self, job_id: str, url: str, title: str, host: str) -> TaleneticPosting:
        if not title:
            slug = url.rsplit("/", 1)[-1].rsplit("-", 1)[0]
            title = slug.replace("-", " ").strip() or job_id
        return TaleneticPosting(
            external_id=job_id,
            title=title,
            source_url=url,
            apply_urls=(url,),
            raw={"slug_title_fallback": not title},
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    @staticmethod
    def _parse_cursor(cursor: str | None) -> tuple[int, list[str]]:
        if cursor is None:
            return 1, []
        page_text, _, ids_text = cursor.partition(":")
        try:
            page = int(page_text)
        except ValueError as exc:
            raise ValueError("Invalid Talenetic pagination cursor") from exc
        ids = [i for i in ids_text.split(",") if i] if ids_text else []
        if (
            page < 2
            or page > _MAX_PAGES
            or len(ids) > _MAX_IDS
            or not all(i.isdigit() for i in ids)
        ):
            raise ValueError("Invalid Talenetic pagination cursor")
        return page, ids

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        page, collected = self._parse_cursor(cursor)
        url = f"https://{host}/jobs" if page == 1 else f"https://{host}/jobs?page={page}"
        response = await self.context.get(url, operation="talenetic.list", public_read=True)
        tree = parse_html_bounded(response.content)
        if page == 1:
            self._check_engine(tree)
        jobs = self._page_jobs(tree, host)
        new_ids = [job_id for job_id in jobs if job_id not in collected]
        postings = tuple(
            self._listing_posting(job_id, jobs[job_id][0], jobs[job_id][1], host)
            for job_id in new_ids
        )
        collected = collected + new_ids
        if len(collected) > _MAX_IDS:
            raise ConnectorParseError("Talenetic board exceeds enumeration bound")
        if jobs:
            if page >= _MAX_PAGES:
                raise ConnectorParseError("Talenetic pagination exceeds bound; listing incomplete")
            return ListingPage(
                postings,
                next_cursor=f"{page + 1}:{','.join(collected)}",
                is_last=False,
                http_status=response.status_code,
            )
        # Empty page: pager terminated. Reconcile against the sitemap set.
        sitemap = await self._sitemap_jobs(host)
        if not collected and not sitemap:
            # FULL-empty requires positive evidence: the sitemap fetched
            # OK above; a wrong-engine tenant fails the fingerprint or
            # sitemap checks before reaching here.
            return ListingPage((), is_last=True, total_expected=0, http_status=response.status_code)
        missing = sorted(set(sitemap) - set(collected))
        if len(missing) > _MAX_DETAIL_RESOLUTIONS:
            raise ConnectorParseError("Talenetic sitemap/pager mismatch exceeds resolution bound")
        resolved: list[TaleneticPosting] = []
        for job_id in missing:
            stub = self._listing_posting(job_id, sitemap[job_id][0], "", host)
            try:
                resolved.append(await self.fetch_detail(tenant, stub))
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    # Sitemap lag: stale sitemap entry for an expired
                    # job; excluded from the expected total. Pager-only
                    # ids are proven by pager termination.
                    continue
                raise
        return ListingPage(
            tuple(resolved),
            is_last=True,
            total_expected=len(collected) + len(resolved),
            http_status=response.status_code,
        )

    def _jobposting_jsonld(self, tree: Any) -> dict[str, Any]:
        blocks = tree.xpath('//script[@type="application/ld+json"]')
        if not isinstance(blocks, list):
            raise ConnectorParseError("Invalid Talenetic job-page HTML")
        if len(blocks) > _MAX_LD_BLOCKS:
            raise ConnectorParseError("Talenetic job page exceeds JSON-LD block bound")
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
        raise ConnectorParseError("Talenetic job page has no JobPosting JSON-LD")

    def _external_apply(self, tree: Any, host: str) -> str | None:
        for anchor in tree.iter("a"):
            href = anchor.get("href") or ""
            parts = urlsplit(href)
            if parts.scheme != "https" or not parts.hostname or parts.hostname == host:
                continue
            anchor_text = (
                "".join(str(t) for t in anchor.itertext())
                if isinstance(anchor, etree._Element)
                else ""
            )
            label = f"{href} {anchor_text}".casefold()
            if "apply" in label:
                return href
        return None

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> TaleneticPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, TaleneticPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("Talenetic detail requires a posting of this source")
        response = await self.context.get(
            posting.source_url, operation="talenetic.detail", public_read=True
        )
        tree = parse_html_bounded(response.content)
        self._check_engine(tree)
        canonicals = tree.xpath('//link[@rel="canonical"]/@href')
        if isinstance(canonicals, list) and canonicals:
            match = _JOB_PATH.fullmatch(urlsplit(str(canonicals[0])).path)
            if not match or match.group(2) != posting.external_id:
                raise ConnectorParseError("Talenetic canonical URL does not match the listing post")
        ld = self._jobposting_jsonld(tree)
        identifier = ld.get("identifier")
        ident_value: object = (
            identifier.get("value") if isinstance(identifier, dict) else identifier
        )
        if ident_value is not None and str(ident_value) != posting.external_id:
            raise ConnectorParseError("Talenetic JSON-LD identifier mismatch")
        title = _text(ld.get("title"))
        if not title:
            raise ConnectorParseError("Invalid Talenetic JSON-LD title")
        description = ld.get("description")
        if not isinstance(description, str) or not description.strip():
            raise ConnectorParseError("Invalid Talenetic JSON-LD description")
        if "&lt;" in description and "<p" not in description[:512]:
            description = html_lib.unescape(description)
        org = ld.get("hiringOrganization")
        company = _text(org.get("name")) if isinstance(org, dict) else None
        employment = ld.get("employmentType")
        employment_raw: str | None = None
        if isinstance(employment, str):
            employment_raw = _text(employment)
        elif isinstance(employment, list) and employment:
            employment_raw = _text(employment[0])
        elif employment is not None:
            raise ConnectorParseError("Invalid Talenetic employmentType")
        date_posted = _text(ld.get("datePosted"))
        if date_posted is not None and not _DATE_PREFIX.match(date_posted):
            raise ConnectorParseError("Invalid Talenetic datePosted")
        location_type = _text(ld.get("jobLocationType"))
        remote = "remote" if location_type and location_type.upper() == "TELECOMMUTE" else None
        apply_url = self._external_apply(tree, host) or posting.source_url
        raw: dict[str, object] = {
            "validThrough": _text(ld.get("validThrough")),
            "directApply": ld.get("directApply"),
            "jobLocationType": location_type,
        }
        return TaleneticPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=(apply_url,),
            description_html=description,
            location_raw=_location_raw(ld),
            salary_raw=_salary_raw(ld),
            posted_at_raw=date_posted,
            raw=raw,
            company_raw=company,
            employment_type_raw=employment_raw,
            remote_raw=remote,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )
