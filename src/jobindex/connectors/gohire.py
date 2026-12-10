"""Public GoHire boards: sitemap.txt enumeration + JSON-LD detail.

Protocol evidence (discovery 2026-12-07, spec ``gohire``; verified
on GoHire's own board ``careers.gohire.io``):
``GET https://{host}/sitemap.txt`` lists every job URL
(``/{slug}-{jobId}/``) and is the authoritative enumeration set.
Detail: ``GET /{slug}-{jobId}/`` embeds rich JobPosting JSON-LD
(primary). The undocumented widget endpoint
``POST https://api.gohire.io/getJobId`` (form ``jobId``) returns
structured JSON and is used only as a supplement when JSON-LD is
absent; its POST is single-attempt (read-only semantics not
verified to the D08-03 standard). ``daysAgo`` is relative and is
never used as ``posted_at``.

Completeness: FULL only when the sitemap set is fully accounted —
every sitemap id is presented and the listing page shows no job id
outside the sitemap set (cross-check against sitemap staleness).
A sitemap fetch failure raises (incomplete; closes nothing); the
spec's POST-form fallback walk is not implemented, so no fallback
run can claim completeness. Empty board: sitemap 200 with zero
job URLs AND listing with zero job links. Tenant host pattern
beyond ``careers.gohire.io`` is INFERRED — onboarding must confirm
the host from the employer's real careers link, and the sitemap
job-URL pattern validates the tenant (unknown hosts never read as
empty boards).

Detail-required: listings carry titles only, converging through
the 20/run enrichment budget at one fetch per posting (per-fetch
accounting). A22: parsing uses the bounded streaming helpers;
F's final disposition is a Step 6 gate.
"""

from __future__ import annotations

import html as html_lib
import ipaddress
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "gohire"
API_HOST = "api.gohire.io"
MAX_SITEMAP_URLS = 20_000
MAX_LD_BLOCKS = 20

DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (JSON-LD description; getJobId jobDescr fallback)",
    "detail_fetch_route": "job-page-jsonld (getJobId POST supplement only when JSON-LD absent)",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; board host + "
        "api.gohire.io as separate host domain; strict spacing 0.5 "
        "rps initial; robots Allow: / on sampled board)"
    ),
    "extraction_state_mapping": (
        "detail 404 for a sitemap id -> incomplete for that job "
        "(kept open, retried next run); JSON-LD absent + getJobId "
        "failure -> permanent-for-run (A15); getJobId POST "
        "single-attempt (D08-03); 403/401/429 -> blocked/"
        "rate-limited; 5xx/network -> transient"
    ),
    "description_languages": "en (observed)",
    "description_stability": "sha256 of JSON-LD description",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "sitemap.txt job-URL set fully accounted + listing ids "
        "subset of sitemap set; FULL only on exact accounting"
    ),
}

_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_JOB_PATH = re.compile(r"/([a-z0-9][a-z0-9-]*)-([1-9][0-9]*)/?")
_MAX_SITEMAP_BYTES = 8 * 1024 * 1024


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def discover_board(url: str) -> Tenant:
    """Canonical identity for a GoHire board or job URL on any host."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported GoHire board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported GoHire board URL") from exc
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or not _valid_host(host)
        or not (parts.path in {"", "/"} or _JOB_PATH.fullmatch(parts.path))
    ):
        raise ValueError("Unsupported GoHire board URL")
    return Tenant(host, f"https://{host}/")


@dataclass(frozen=True, slots=True, kw_only=True)
class GoHirePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    slug: str = ""


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected GoHire text field")
    return value.strip() or None


def _ld_posting(content: bytes) -> dict[str, Any] | None:
    tree = parse_html_bounded(content)
    blocks = tree.xpath('//script[@type="application/ld+json"]')
    if len(blocks) > MAX_LD_BLOCKS:
        raise ConnectorParseError("GoHire JSON-LD block count exceeds bound")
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
    return None


def _salary_ld(ld: dict[str, Any]) -> str | None:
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
    currency = _text(salary.get("currency"))
    unit = _text(value.get("unitText"))
    return " ".join([*([currency] if currency else []), "-".join(parts), *([unit] if unit else [])])


def _location_ld(ld: dict[str, Any]) -> str | None:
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


def _employment_ld(ld: dict[str, Any]) -> str | None:
    value = ld.get("employmentType")
    if isinstance(value, list):
        texts = [_text(v) for v in value]
        joined = ", ".join(t for t in texts if t)
        return joined or None
    return _text(value)


class GoHireConnector:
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

    def _host(self, tenant: Tenant) -> str:
        host = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or host != tenant.tenant_key
        ):
            raise ValueError("GoHire source and board do not match")
        return host

    def _sitemap_ids(self, content: bytes, host: str) -> dict[str, str]:
        if len(content) > _MAX_SITEMAP_BYTES:
            raise ConnectorParseError("GoHire sitemap exceeds size bound")
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConnectorParseError("GoHire sitemap is not UTF-8 text") from exc
        found: dict[str, str] = {}
        for line in text.splitlines():
            url = line.strip()
            if not url:
                continue
            parts = urlsplit(url)
            match = _JOB_PATH.fullmatch(parts.path)
            if not match:
                continue  # non-job URL (board home etc.)
            if parts.scheme not in {"https", "http"} or parts.hostname != host:
                raise ConnectorParseError("GoHire sitemap job URL leaves the tenant host")
            slug, job_id = match.group(1), match.group(2)
            if job_id in found and found[job_id] != slug:
                raise ConnectorParseError("Duplicate GoHire job id in sitemap")
            found[job_id] = slug
            if len(found) > MAX_SITEMAP_URLS:
                raise ConnectorParseError("GoHire sitemap exceeds URL bound")
        return found

    def _listing_titles(self, content: bytes, host: str) -> dict[str, str | None]:
        tree = parse_html_bounded(content)
        titles: dict[str, str | None] = {}
        for anchor in tree.xpath("//a[@href]"):
            href = anchor.get("href") or ""
            parts = urlsplit(urljoin(f"https://{host}/", href))
            match = _JOB_PATH.fullmatch(parts.path)
            if not match or parts.hostname != host:
                continue
            title = " ".join("".join(anchor.itertext()).split()) or None
            job_id = match.group(2)
            titles.setdefault(job_id, title)
            if title and not titles[job_id]:
                titles[job_id] = title
        return titles

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        self._strip_client_credentials()
        if cursor is not None:
            raise ValueError("GoHire listings enumerate in one call; no cursor")
        sitemap_response = await self.context.get(
            f"https://{host}/sitemap.txt",
            operation="gohire.sitemap",
            headers={"Accept": "text/plain"},
            follow_redirects=False,
        )
        sitemap = self._sitemap_ids(sitemap_response.content, host)
        listing_response = await self.context.get(
            f"https://{host}/",
            operation="gohire.list",
            headers={"Accept": "text/html,application/xhtml+xml"},
            follow_redirects=False,
        )
        titles = self._listing_titles(listing_response.content, host)
        extra = sorted(set(titles) - set(sitemap), key=int)
        if extra:
            raise ConnectorParseError(
                "GoHire listing shows jobs outside the sitemap set; enumeration incomplete"
            )
        postings = []
        for job_id in sorted(sitemap, key=int):
            slug = sitemap[job_id]
            url = f"https://{host}/{slug}-{job_id}/"
            title = titles.get(job_id) or slug.replace("-", " ")
            postings.append(
                GoHirePosting(
                    external_id=job_id,
                    title=title,
                    source_url=url,
                    apply_urls=(url,),
                    raw={"sitemap_slug": slug, "title_from_listing": job_id in titles},
                    tenant_key=host,
                    source_id=self.context.config.source_id,
                    slug=slug,
                )
            )
        return ListingPage(
            tuple(postings),
            is_last=True,
            total_expected=len(sitemap),
            http_status=sitemap_response.status_code,
        )

    async def _getjobid(self, job_id: str) -> dict[str, Any]:
        response = await self.context.post(
            f"https://{API_HOST}/getJobId",
            operation="gohire.detail",
            data={"jobId": job_id},
        )
        data = parse_json_bounded(response.content)
        if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
            raise ConnectorParseError("Invalid GoHire getJobId response")
        return data[0]

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> GoHirePosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, GoHirePosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("GoHire detail requires a post belonging to this source")
        self._strip_client_credentials()
        response = await self.context.get(
            posting.source_url,
            operation="gohire.detail",
            headers={"Accept": "text/html,application/xhtml+xml"},
            follow_redirects=False,
        )
        ld = _ld_posting(response.content)
        if ld is not None:
            ident = ld.get("identifier")
            if isinstance(ident, dict):
                ident = ident.get("value")
            if ident is not None and str(ident) != posting.external_id:
                raise ConnectorParseError("GoHire detail does not match the listing post")
            description = ld.get("description")
            if description is not None and not isinstance(description, str):
                raise ConnectorParseError("Invalid GoHire description")
            org = ld.get("hiringOrganization")
            return GoHirePosting(
                external_id=posting.external_id,
                title=_text(ld.get("title")) or posting.title,
                source_url=posting.source_url,
                apply_urls=posting.apply_urls,
                description_html=html_lib.unescape(description) if description else "",
                location_raw=_location_ld(ld),
                salary_raw=_salary_ld(ld),
                posted_at_raw=_text(ld.get("datePosted")),
                updated_at_raw=_text(ld.get("validThrough")),
                company_raw=_text(org.get("name")) if isinstance(org, dict) else None,
                employment_type_raw=_employment_ld(ld),
                remote_raw="remote" if ld.get("jobLocationType") == "TELECOMMUTE" else None,
                raw={"jsonld": ld},
                tenant_key=host,
                source_id=self.context.config.source_id,
                slug=posting.slug,
            )
        # JSON-LD absent: undocumented widget supplement (single-attempt POST).
        job = await self._getjobid(posting.external_id)
        returned_id = job.get("jobId", job.get("id"))
        if returned_id is not None and str(returned_id) != posting.external_id:
            raise ConnectorParseError("GoHire getJobId does not match the listing post")
        description = job.get("jobDescr")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid GoHire jobDescr")
        salary_parts = [
            str(job[k])
            for k in ("fromSalary", "toSalary")
            if isinstance(job.get(k), (int, float)) and not isinstance(job.get(k), bool)
        ]
        salary_raw = None
        if salary_parts:
            pieces: list[str] = []
            symbol = _text(job.get("currencySymbol"))
            if symbol:
                pieces.append(symbol)
            pieces.append("-".join(salary_parts))
            unit = _text(job.get("salaryUnit"))
            if unit:
                pieces.append(unit)
            salary_raw = " ".join(pieces)
        created = job.get("jobCreatedOn")
        posted = None
        if isinstance(created, (int, str)) and str(created).isdigit():
            posted = str(created)
        location_parts = [_text(job.get("jobCounty")), _text(job.get("countryName"))]
        return GoHirePosting(
            external_id=posting.external_id,
            title=_text(job.get("jobTitle")) or posting.title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=description or "",
            location_raw=", ".join(p for p in location_parts if p) or None,
            salary_raw=salary_raw,
            posted_at_raw=posted,
            company_raw=_text(job.get("companyName")),
            employment_type_raw=_text(job.get("jobType")),
            raw={"getjobid": job, "jsonld_absent": True},
            tenant_key=host,
            source_id=self.context.config.source_id,
            slug=posting.slug,
        )
