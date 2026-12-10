"""Public JobBoardHQ board HTML on ``{board}.jobboardhq.com`` or custom domains.

Protocol evidence (verified 2026-12-07, discovery batch 7; D5 prep
§3.9): ``GET /search`` returns server-rendered job cards linking
``/job/{code}/{slug}/{city}/{state}`` (``{code}`` is the external
id); detail pages carry a JobPosting JSON-LD (baseSalary USD annual
verified). The search surface shows only the top 500 matches
(verified warning text) and pages through ASP.NET postbacks;
``/employerjoblist/{employer_code}/{id}`` lists one employer's jobs.
Atom/sitemap routes return HTML shells and are unusable.

Completeness is NOT provable on this platform: the 500 cap defeats
search-based proof and employer-directory exhaustion is unproven
(the employer-enumeration proof would need its own authorization and
is not run here). This connector is therefore extraction-only
WINDOWED with closures permanently disabled: postings are extracted
and presented, ``total_expected`` is never set, and no run may be
recorded ``listing_complete``. Postback paging is a POST surface
that must pass the WS-F POST review pattern before use, so
enumeration uses GET surfaces only: the ``/search`` first page plus
employer lists linked from it (breadth only — still PARTIAL).

Many boards wrap federal postings whose real apply flow is external
(e.g. USAJobs); the detail HTML apply target is captured when an
explicit external apply link is present, otherwise ``apply_urls``
defaults to the detail URL. Remote is never inferred from
description text.

Tenant key is the board host. Per-instance robots.txt is checked by
the coordinator at live verification (empty on the sampled board);
this connector only makes public-read GETs.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "jobboardhq"
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_CODE = r"[a-z0-9]{4,12}"
_JOB_PATH = re.compile(rf"/job/({_CODE})/[a-z0-9()\-]+/[a-z0-9()\-]+/[a-z]{{2}}/?")
_EMPLOYER_PATH = re.compile(r"/employerjoblist/([A-Za-z0-9\-]+)/([0-9]+)/?")
_MAX_EMPLOYERS = 100
# Search-page markers proving the fetched page is a JobBoardHQ search
# surface (T1: a wrong host's 200 shell must never read as empty).
_SEARCH_MARKERS = ("lvJob", "__doPostBack", "employerjoblist", "/atom.xml")

# Frozen extraction contract v1 declaration (DEP-C-16).
# rate_domain: self-hosted board engine — source + host domains admit
# every request; strict spacing at the 0.5 rps initial default;
# per-board robots read at onboarding may only tighten (sampled
# board: empty robots). GET-only enumeration (postback POST surface
# gated on WS-F review). Detail fetches admit through the same
# domains (B enrichment contract v1, no separate quota).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (JSON-LD description)",
    "detail_fetch_route": "job-page-jsonld",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host (self-hosted board engine; no platform aggregate; "
        "strict spacing 0.5 rps default; GET-only until WS-F postback review)"
    ),
    "extraction_state_mapping": (
        "listing: code identity + card title/employer/location/date; "
        "detail JSON-LD: title, baseSalary, datePosted, description; "
        "employmentType/hiringOrganization/jobLocation expected-but-"
        "unverified beyond sample truncation; remote never from text"
    ),
    "description_languages": "board locale (en on sampled board)",
    "description_stability": "JSON-LD description hash; re-fetch on new code or datePosted change",
    "permission_basis": "public HTML, unauthenticated; robots honored per board",
    "coverage_claim_basis": (
        "extraction-only PARTIAL (500-result search cap; employer "
        "enumeration unproven); WINDOWED — closures permanently disabled"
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
    """Canonical identity for a JobBoardHQ board or job URL on any host."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported JobBoardHQ board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported JobBoardHQ board URL") from exc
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
        raise ValueError("Unsupported JobBoardHQ board URL")
    return Tenant(host, f"https://{host}/search")


@dataclass(frozen=True, slots=True, kw_only=True)
class JobBoardHqPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected JobBoardHQ text field")
    return value.strip() or None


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
    raise ConnectorParseError("JobBoardHQ job page has no JobPosting JSON-LD")


def _salary_raw(ld: dict[str, Any]) -> str | None:
    salary = ld.get("baseSalary")
    if not isinstance(salary, dict):
        return None
    value = salary.get("value")
    if not isinstance(value, dict):
        return None
    currency = _text(salary.get("currency"))
    unit = _text(value.get("unitText"))
    low, high = value.get("minValue"), value.get("maxValue")
    amounts = [str(v) for v in (low, high) if isinstance(v, (int, float, str)) and str(v)]
    if not amounts:
        single = value.get("value")
        if isinstance(single, (int, float, str)) and str(single):
            amounts = [str(single)]
    if not amounts:
        return None
    parts = [currency, "-".join(amounts), unit]
    return " ".join(p for p in parts if p) or None


class JobBoardHqConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    # NOT closure-eligible (D5 §3.9): the 500-result search cap and
    # unproven employer enumeration make completeness unprovable.
    # WINDOWED is permanent unless an employer-enumeration proof is
    # separately authorized and measured.
    completeness = Completeness.WINDOWED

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
            raise ValueError("JobBoardHQ source and board do not match")
        return discovered.tenant_key

    def _cards(self, tree: Any, host: str) -> dict[str, JobBoardHqPosting]:
        found: dict[str, JobBoardHqPosting] = {}
        for link in tree.xpath("//a[@href]"):
            href = link.get("href") or ""
            path = urlsplit(href).path if "://" in href else href
            match = _JOB_PATH.fullmatch(path)
            if not match:
                continue
            if "://" in href and urlsplit(href).hostname != host:
                raise ConnectorParseError("JobBoardHQ job link leaves the tenant host")
            code = match.group(1)
            if code in found:
                continue
            title = " ".join(link.itertext()).strip()
            url = f"https://{host}{path}"
            found[code] = JobBoardHqPosting(
                external_id=code,
                title=title or code,
                source_url=url,
                apply_urls=(url,),
                raw={"code": code, "title_source": "card" if title else "code"},
                tenant_key=host,
                source_id=self.context.config.source_id,
            )
        return found

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        if cursor is not None:
            raise ValueError("JobBoardHQ board listings have no cursor")
        response = await self.context.get(
            f"https://{host}/search", operation="jobboardhq.list", public_read=True
        )
        body = response.content.decode("utf-8", "replace")
        if not any(marker in body for marker in _SEARCH_MARKERS):
            raise ConnectorParseError("JobBoardHQ search page lacks platform markers")
        tree = parse_html_bounded(response.content)
        collected = self._cards(tree, host)
        # Breadth only: employer lists linked from the search page.
        # Their union is still PARTIAL — employer-directory exhaustion
        # is unproven, so closures stay disabled regardless.
        employers: list[str] = []
        for link in tree.xpath("//a[@href]"):
            href = link.get("href") or ""
            path = urlsplit(href).path if "://" in href else href
            if _EMPLOYER_PATH.fullmatch(path) and path not in employers:
                employers.append(path)
        if len(employers) > _MAX_EMPLOYERS:
            raise ConnectorParseError("JobBoardHQ employer set exceeds bound")
        for path in employers:
            page = await self.context.get(
                f"https://{host}{path}",
                operation="jobboardhq.employer_list",
                public_read=True,
            )
            for code, posting in self._cards(parse_html_bounded(page.content), host).items():
                collected.setdefault(code, posting)
        postings = tuple(collected[code] for code in sorted(collected))
        return ListingPage(
            postings,
            is_last=True,
            total_expected=None,  # completeness unprovable: never claim a total
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> JobBoardHqPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, JobBoardHqPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(_CODE, posting.external_id)
        ):
            raise ValueError("JobBoardHQ detail requires a post belonging to this source")
        response = await self.context.get(
            posting.source_url, operation="jobboardhq.detail", public_read=True
        )
        ld = _jobposting_jsonld(response.content)
        title = _text(ld.get("title"))
        if not title:
            raise ConnectorParseError("Missing JobBoardHQ title")
        description = ld.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid JobBoardHQ description")
        org = ld.get("hiringOrganization")
        company = _text(org.get("name")) if isinstance(org, dict) else None
        # External apply target (wrapped federal postings): an explicit
        # off-host apply anchor in the detail HTML wins over the
        # detail URL default; share/social links never qualify.
        apply_url = posting.source_url
        tree = parse_html_bounded(response.content)
        for link in tree.xpath("//a[@href]"):
            href = link.get("href") or ""
            label = " ".join(link.itertext()).strip().lower()
            if "apply" not in label or "://" not in href:
                continue
            parts = urlsplit(href)
            if parts.scheme in {"https", "http"} and parts.hostname not in (None, host):
                apply_url = href
                break
        return JobBoardHqPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=(apply_url,),
            description_html=description or "",
            location_raw=None,  # jobLocation beyond sample truncation: unverified
            salary_raw=_salary_raw(ld),
            posted_at_raw=_text(ld.get("datePosted")),
            company_raw=company,
            employment_type_raw=_text(ld.get("employmentType")),
            remote_raw=None,  # text-only mentions are never mapped
            raw=dict(posting.raw),
            tenant_key=host,
            source_id=self.context.config.source_id,
        )
