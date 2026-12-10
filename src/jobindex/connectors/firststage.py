"""Public FirstStage board HTML + job-page JobPosting JSON-LD.

Protocol evidence (discovery 2026-12-07, spec ``firststage``):
``GET https://{tenant}.firststage.co/jobs`` returns Next.js
server-rendered HTML with ``/jobs/{shortId}/view`` links and an
"N jobs open" count (verified on tenants firststage, solveai).
Detail: ``GET /jobs/{shortId}/view`` embeds JobPosting JSON-LD.
No public jobs API exists (the vendor guide specifies an inbound
API customer ATSs expose to First, not board reads).

Completeness: FULL only when the unique collected job links equal
the parsed "N jobs open" count on the same enumeration (N=0 with
zero links is a valid empty board). On mismatch, ``?page=2…`` is
probed for further ids (large-board pagination is unobserved; the
count check is the guard); if the union still cannot reconcile
exactly, the run raises and closes nothing. A page without the
count element is not a FirstStage board (unknown-tenant trap) and
never reads as an empty board.

employment_type / remote_class exist only as visible page chips
(INFERRED provenance, recorded in ``raw``); absent chips leave the
fields null — never guessed. Detail-required: listings carry no
description, converging through the 20/run enrichment budget at
one fetch per posting (per-fetch accounting). A22: parsing uses
the bounded streaming helpers; F's final disposition is a Step 6
gate. robots.txt is 404 (no published restrictions); honest UA
and 0.5 rps still apply.
"""

from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "firststage"
MAX_PAGES = 50
MAX_LD_BLOCKS = 20

DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (JSON-LD description)",
    "detail_fetch_route": "job-page-jsonld (/jobs/{id}/view)",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; tenant host "
        "{tenant}.firststage.co; strict spacing 0.5 rps initial; "
        "robots.txt 404 — no published restrictions)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent; JSON-LD absent/identity "
        "mismatch -> permanent-for-run (A15); count mismatch after "
        "pagination probe -> incomplete run (closes nothing); "
        "403/401/429 -> blocked/rate-limited; 5xx/network -> transient"
    ),
    "description_languages": "en (observed)",
    "description_stability": "sha256 of JSON-LD description",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "unique job links == parsed 'N jobs open' count (identity "
        "reconciliation against the page's own stated total); FULL "
        "only on exact equality"
    ),
}

_TENANT = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_JOB_PATH = re.compile(r"/jobs/([A-Za-z0-9]{4,32})/view/?")
_COUNT = re.compile(r"([0-9][0-9,]*)\s+jobs?\s+open", re.IGNORECASE)
_EMPLOYMENT_CHIPS = {
    "full time": "Full-time",
    "part time": "Part-time",
    "contractor": "Contractor",
    "contract": "Contract",
    "internship": "Internship",
    "intern": "Internship",
}
_REMOTE_CHIPS = {
    "remote": "remote",
    "hybrid": "hybrid",
    "on-site": "onsite",
    "onsite": "onsite",
    "on site": "onsite",
}


def discover_board(url: str) -> Tenant:
    """Canonical identity for a FirstStage board or job URL."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported FirstStage board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported FirstStage board URL") from exc
    host = parts.hostname or ""
    tenant = host[: -len(".firststage.co")] if host.endswith(".firststage.co") else ""
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.fragment
        or not _TENANT.fullmatch(tenant)
        or not (parts.path in {"", "/", "/jobs", "/jobs/"} or _JOB_PATH.fullmatch(parts.path))
    ):
        raise ValueError("Unsupported FirstStage board URL")
    return Tenant(tenant, f"https://{host}/jobs")


@dataclass(frozen=True, slots=True, kw_only=True)
class FirstStagePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected FirstStage text field")
    return value.strip() or None


def _ld_posting(content: bytes) -> dict[str, Any]:
    tree = parse_html_bounded(content)
    blocks = tree.xpath('//script[@type="application/ld+json"]')
    if len(blocks) > MAX_LD_BLOCKS:
        raise ConnectorParseError("FirstStage JSON-LD block count exceeds bound")
    for block in blocks:
        raw = "".join(block.itertext())
        if not raw.strip():
            continue
        data = parse_json_bounded(raw)
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            graph = candidate.get("@graph")
            items = graph if isinstance(graph, list) else [candidate]
            for item in items:
                if isinstance(item, dict) and item.get("@type") == "JobPosting":
                    return item
    raise ConnectorParseError("FirstStage detail page has no JobPosting JSON-LD")


def _salary(ld: dict[str, Any]) -> str | None:
    salary = ld.get("baseSalary")
    if not isinstance(salary, dict):
        return None
    value = salary.get("value")
    if not isinstance(value, dict):
        return None
    parts = [
        str(value[k])
        for k in ("minValue", "maxValue")
        if isinstance(value.get(k), (int, float)) and not isinstance(value.get(k), bool)
    ]
    if not parts:
        single = value.get("value")
        if isinstance(single, (int, float)) and not isinstance(single, bool):
            parts = [str(single)]
    if not parts:
        return None
    currency = _text(salary.get("currency")) or _text(ld.get("salaryCurrency"))
    unit = _text(value.get("unitText"))
    return " ".join([*([currency] if currency else []), "-".join(parts), *([unit] if unit else [])])


def _location(ld: dict[str, Any]) -> str | None:
    location = ld.get("jobLocation")
    if isinstance(location, list):
        location = location[0] if location else None
    if isinstance(location, str):
        return location.strip() or None
    if isinstance(location, dict):
        address = location.get("address")
        if isinstance(address, str):
            return address.strip() or None
        if isinstance(address, dict):
            parts = [
                _text(address.get(k))
                for k in ("addressLocality", "addressRegion", "postalCode", "addressCountry")
            ]
            joined = ", ".join(p for p in parts if p)
            return joined or None
    return None


def _chips(content: bytes) -> tuple[str | None, str | None]:
    """INFERRED employment/remote from visible chip text; null if absent."""
    tree = parse_html_bounded(content)
    employment: str | None = None
    remote: str | None = None
    for element in tree.iter():
        if not isinstance(element.tag, str):
            continue  # comments / processing instructions have no itertext
        text = " ".join("".join(element.itertext()).split()).lower()
        if not text or len(text) > 40:
            continue
        if employment is None and text in _EMPLOYMENT_CHIPS:
            employment = _EMPLOYMENT_CHIPS[text]
        if remote is None and text in _REMOTE_CHIPS:
            remote = _REMOTE_CHIPS[text]
    return employment, remote


class FirstStageConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _strip_client_credentials(self) -> None:
        """Public-read posture without public_read's JSON Accept pin.

        HTML boards content-negotiate (CareerPlug answers 406 to
        ``Accept: application/json``; CSOD precedent), so drop every
        client header except User-Agent/Accept and clear cookies.
        """
        client = self.context.client
        for name in list(client.headers):
            if name.lower() not in {"user-agent", "accept"}:
                client.headers.pop(name, None)
        client.cookies.clear()

    def _tenant(self, tenant: Tenant) -> str:
        key = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or key != tenant.tenant_key
        ):
            raise ValueError("FirstStage source and board do not match")
        return key

    def _links(self, content: bytes, host: str) -> tuple[dict[str, str | None], int | None]:
        tree = parse_html_bounded(content)
        links: dict[str, str | None] = {}
        for anchor in tree.xpath("//a[@href]"):
            href = anchor.get("href") or ""
            parts = urlsplit(urljoin(f"https://{host}/jobs", href))
            match = _JOB_PATH.fullmatch(parts.path)
            if not match or parts.hostname != host:
                continue
            title = " ".join("".join(anchor.itertext()).split()) or None
            job_id = match.group(1)
            if job_id in links and links[job_id] and title and links[job_id] != title:
                raise ConnectorParseError("Conflicting FirstStage listing rows")
            links.setdefault(job_id, title)
            if title and not links[job_id]:
                links[job_id] = title
        body_text = " ".join("".join(tree.itertext()).split())
        count_match = _COUNT.search(body_text)
        count = int(count_match.group(1).replace(",", "")) if count_match else None
        return links, count

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        key = self._tenant(tenant)
        if cursor is not None:
            raise ValueError("FirstStage listings enumerate in one call; no cursor")
        host = f"{key}.firststage.co"
        self._strip_client_credentials()
        response = await self.context.get(
            f"https://{host}/jobs",
            operation="firststage.list",
            headers={"Accept": "text/html,application/xhtml+xml"},
            follow_redirects=False,
        )
        links, count = self._links(response.content, host)
        if count is None:
            raise ConnectorParseError(
                "FirstStage board has no 'N jobs open' count; not a validated tenant"
            )
        page = 2
        while len(links) < count:
            if page > MAX_PAGES:
                raise ConnectorParseError("FirstStage pagination probe exceeded bound")
            probe = await self.context.get(
                f"https://{host}/jobs?page={page}",
                operation="firststage.list",
                headers={"Accept": "text/html,application/xhtml+xml"},
                follow_redirects=False,
            )
            more, _ = self._links(probe.content, host)
            new = {job_id: t for job_id, t in more.items() if job_id not in links}
            if not new:
                break
            links.update(new)
            page += 1
        if len(links) != count:
            raise ConnectorParseError(
                "FirstStage link count does not reconcile with stated open count"
            )
        postings = []
        for job_id in sorted(links):
            title = links[job_id]
            if not title:
                raise ConnectorParseError("FirstStage listing row has no title")
            url = f"https://{host}/jobs/{job_id}/view"
            postings.append(
                FirstStagePosting(
                    external_id=job_id,
                    title=title,
                    source_url=url,
                    apply_urls=(url,),
                    raw={"listing": {"title": title}},
                    tenant_key=key,
                    source_id=self.context.config.source_id,
                )
            )
        return ListingPage(
            tuple(postings),
            is_last=True,
            total_expected=count,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> FirstStagePosting:
        key = self._tenant(tenant)
        if (
            not isinstance(posting, FirstStagePosting)
            or posting.tenant_key != key
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(r"[A-Za-z0-9]{4,32}", posting.external_id)
        ):
            raise ValueError("FirstStage detail requires a post belonging to this source")
        host = f"{key}.firststage.co"
        self._strip_client_credentials()
        response = await self.context.get(
            f"https://{host}/jobs/{posting.external_id}/view",
            operation="firststage.detail",
            headers={"Accept": "text/html,application/xhtml+xml"},
            follow_redirects=False,
        )
        ld = _ld_posting(response.content)
        ident = ld.get("identifier")
        if isinstance(ident, dict):
            ident = ident.get("value")
        if ident is not None and str(ident) != posting.external_id:
            raise ConnectorParseError("FirstStage detail does not match the listing post")
        description = ld.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid FirstStage description")
        org = ld.get("hiringOrganization")
        company = _text(org.get("name")) if isinstance(org, dict) else None
        employment, remote = _chips(response.content)
        if ld.get("jobLocationType") == "TELECOMMUTE":
            remote = "remote"
        return FirstStagePosting(
            external_id=posting.external_id,
            title=_text(ld.get("title")) or posting.title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=html_lib.unescape(description) if description else "",
            location_raw=_location(ld),
            salary_raw=_salary(ld),
            posted_at_raw=_text(ld.get("datePosted")),
            company_raw=company,
            employment_type_raw=employment,
            remote_raw=remote,
            raw={"jsonld": ld, "chips_inferred": True},
            tenant_key=key,
            source_id=self.context.config.source_id,
        )
