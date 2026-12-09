"""Public CareerPlug board HTML + job-page JobPosting JSON-LD.

Protocol evidence (discovery 2026-12-07, spec ``careerplug``):
``GET https://{tenant}-careers.careerplug.com/jobs?page={N}`` returns
server-rendered HTML (~30 rows/page, verified on fastsigns-careers,
surface-experts-careers, prosource-careers) with ``/jobs/{numericId}``
links. Detail: ``GET /jobs/{id}`` answers 302 to
``/jobs/{id}/apps/new``, whose page embeds schema.org JobPosting
JSON-LD. The documented REST API is OAuth-gated per employer and the
``/jobs.js`` widget feed is robots-disallowed; neither is used.

Completeness is PARTIAL-capped (D4): no authoritative total exists.
The walk ends on a page with zero new ids and is confirmed by a
page-1 re-fetch showing the identical first-page id set; any
mid-walk failure or confirmation mismatch raises, so the run is
incomplete and closes nothing. Because large boards additionally
need a two-run rule the connector cannot prove inside one run, the
declared completeness is WINDOWED (never closure-eligible).

Detail fetches request ``/jobs/{id}`` and follow the site's own
single redirect hop after validating it stays on the tenant host at
the canonical application path; ``/apps/`` paths are never requested
directly and no form is ever submitted. Detail-required: listings
carry no description, so descriptions converge through the 20/run
enrichment budget at one fetch per posting (per-fetch accounting).
A22: HTML/JSON-LD parsing uses the bounded streaming helpers in
``parsing.py``; F's final A22 disposition remains a Step 6 gate.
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

PLATFORM = "careerplug"
MAX_PAGES = 200
MAX_LD_BLOCKS = 20

# Frozen extraction contract v1 declaration (DEP-C-16).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (JSON-LD description, entity-unescaped)",
    "detail_fetch_route": "job-page-jsonld (via /jobs/{id} redirect)",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; tenant host "
        "{tenant}-careers.careerplug.com; strict spacing 0.5 rps "
        "initial; robots disallows /apps/ /j/ /jobs.js — never fetched "
        "directly)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent (job closed mid-run; kept open "
        "until next complete walk); JSON-LD absent/identity mismatch "
        "-> permanent-for-run (A15); 403/401/429 -> blocked/"
        "rate-limited (run stops); 5xx/network -> transient"
    ),
    "description_languages": "en (observed)",
    "description_stability": "sha256 of JSON-LD description",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "procedural walk proof only (empty-page termination + page-1 "
        "confirmation); no authoritative total — WINDOWED, closures "
        "never authorized from a single run (D4 PARTIAL ceiling)"
    ),
}

_TENANT = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?-careers")
_JOB_PATH = re.compile(r"/jobs/([1-9][0-9]*)/?")
_DATE = re.compile(r"[0-9]{2}-[0-9]{2}-[0-9]{2}")


def discover_board(url: str) -> Tenant:
    """Canonical identity for a CareerPlug board or job URL."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported CareerPlug board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported CareerPlug board URL") from exc
    host = parts.hostname or ""
    tenant = host[: -len(".careerplug.com")] if host.endswith(".careerplug.com") else ""
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or not _TENANT.fullmatch(tenant)
        or not (parts.path in {"", "/", "/jobs", "/jobs/"} or _JOB_PATH.fullmatch(parts.path))
    ):
        raise ValueError("Unsupported CareerPlug board URL")
    return Tenant(tenant, f"https://{host}/jobs")


@dataclass(frozen=True, slots=True, kw_only=True)
class CareerPlugPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected CareerPlug text field")
    return value.strip() or None


def _ld_posting(content: bytes) -> dict[str, Any] | None:
    """The JobPosting JSON-LD object from a detail page (bounded)."""
    tree = parse_html_bounded(content)
    blocks = tree.xpath('//script[@type="application/ld+json"]')
    if len(blocks) > MAX_LD_BLOCKS:
        raise ConnectorParseError("CareerPlug JSON-LD block count exceeds bound")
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
    currency = _text(salary.get("currency"))
    unit = _text(value.get("unitText"))
    joined = [currency] if currency else []
    joined.append("-".join(parts))
    if unit:
        joined.append(unit)
    return " ".join(joined)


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


def _employment(ld: dict[str, Any]) -> str | None:
    value = ld.get("employmentType")
    if isinstance(value, list):
        texts = [_text(v) for v in value]
        joined = ", ".join(t for t in texts if t)
        return joined or None
    return _text(value)


def _identifier(ld: dict[str, Any]) -> str | None:
    ident = ld.get("identifier")
    if isinstance(ident, dict):
        value = ident.get("value")
        return str(value) if value is not None else None
    if ident is not None:
        return str(ident)
    return None


class CareerPlugConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.WINDOWED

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
            raise ValueError("CareerPlug source and board do not match")
        return key

    def _rows(self, content: bytes, host: str) -> dict[str, dict[str, object]]:
        tree = parse_html_bounded(content)
        rows: dict[str, dict[str, object]] = {}
        for anchor in tree.xpath("//a[@href]"):
            href = anchor.get("href") or ""
            parts = urlsplit(urljoin(f"https://{host}/jobs", href))
            match = _JOB_PATH.fullmatch(parts.path)
            if not match or parts.hostname != host:
                continue
            job_id = match.group(1)
            title_nodes = anchor.xpath(
                './/*[contains(concat(" ", normalize-space(@class), " "), " job-title ")]'
            )
            if title_nodes:
                title = " ".join("".join(title_nodes[0].itertext()).split()) or None
            else:
                title = " ".join("".join(anchor.itertext()).split()) or None
            row: dict[str, object] = {"href": f"https://{host}/jobs/{job_id}"}
            if title:
                row["title"] = title
            if job_id in rows and rows[job_id].get("title") and title:
                if rows[job_id]["title"] != title:
                    raise ConnectorParseError("Conflicting CareerPlug listing rows")
            rows.setdefault(job_id, row)
            if title and "title" not in rows[job_id]:
                rows[job_id]["title"] = title
        return rows

    async def _page(self, host: str, page: int) -> tuple[dict[str, dict[str, object]], int]:
        response = await self.context.get(
            f"https://{host}/jobs?page={page}",
            operation="careerplug.list",
            headers={"Accept": "text/html,application/xhtml+xml"},
            follow_redirects=False,
        )
        if response.status_code != 200:
            # Unknown tenants answer 302 (measured live); a redirect or
            # error on the listing is an invalid tenant, never an
            # empty board (T1).
            raise ConnectorParseError(
                f"CareerPlug listing answered {response.status_code}; invalid tenant"
            )
        return self._rows(response.content, host), response.status_code

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        key = self._tenant(tenant)
        if cursor is not None:
            raise ValueError("CareerPlug listings walk in one call; no cursor")
        host = f"{key}.careerplug.com"
        self._strip_client_credentials()
        seen: dict[str, dict[str, object]] = {}
        first_page_ids: set[str] | None = None
        status = 200
        for page in range(1, MAX_PAGES + 1):
            rows, status = await self._page(host, page)
            if page == 1:
                first_page_ids = set(rows)
            new = {job_id: row for job_id, row in rows.items() if job_id not in seen}
            seen.update(rows)
            if not new:
                break
        else:
            raise ConnectorParseError("CareerPlug walk exceeded page bound; listing incomplete")
        confirm, _ = await self._page(host, 1)
        if set(confirm) != first_page_ids:
            raise ConnectorParseError("CareerPlug page-1 confirmation mismatch; listing incomplete")
        postings = []
        for job_id in sorted(seen, key=int):
            row = seen[job_id]
            title = row.get("title")
            if not isinstance(title, str) or not title:
                raise ConnectorParseError("CareerPlug listing row has no title")
            postings.append(
                CareerPlugPosting(
                    external_id=job_id,
                    title=title,
                    source_url=f"https://{host}/jobs/{job_id}",
                    apply_urls=(f"https://{host}/jobs/{job_id}",),
                    raw={"listing": row},
                    tenant_key=key,
                    source_id=self.context.config.source_id,
                )
            )
        return ListingPage(
            tuple(postings),
            is_last=True,
            total_expected=len(seen),
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> CareerPlugPosting:
        key = self._tenant(tenant)
        if (
            not isinstance(posting, CareerPlugPosting)
            or posting.tenant_key != key
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("CareerPlug detail requires a post belonging to this source")
        host = f"{key}.careerplug.com"
        self._strip_client_credentials()
        url = f"https://{host}/jobs/{posting.external_id}"
        response = await self.context.get(
            url,
            operation="careerplug.detail",
            headers={"Accept": "text/html,application/xhtml+xml"},
            follow_redirects=False,
        )
        if 300 <= response.status_code < 400:
            location = response.headers.get("Location", "")
            target = urljoin(url, location)
            parts = urlsplit(target)
            if (
                parts.scheme != "https"
                or parts.hostname != host
                or parts.path != f"/jobs/{posting.external_id}/apps/new"
            ):
                raise ConnectorParseError("CareerPlug detail redirect leaves the canonical path")
            response = await self.context.get(
                target,
                operation="careerplug.detail",
                headers={"Accept": "text/html,application/xhtml+xml"},
                follow_redirects=False,
            )
        ld = _ld_posting(response.content)
        if ld is None:
            # Measured live (fastsigns): some detail pages carry no
            # JSON-LD. Fall back to the DOM; identity rests on the
            # validated redirect URL. Employment/company INFERRED.
            return self._detail_from_dom(response.content, posting, key)
        ident = _identifier(ld)
        if ident is not None and ident != posting.external_id:
            raise ConnectorParseError("CareerPlug detail does not match the listing post")
        title = _text(ld.get("title")) or posting.title
        description = ld.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid CareerPlug description")
        org = ld.get("hiringOrganization")
        company = _text(org.get("name")) if isinstance(org, dict) else None
        return CareerPlugPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=html_lib.unescape(description) if description else "",
            location_raw=_location(ld),
            salary_raw=_salary(ld),
            posted_at_raw=_text(ld.get("datePosted")),
            company_raw=company,
            employment_type_raw=_employment(ld),
            remote_raw="remote" if ld.get("jobLocationType") == "TELECOMMUTE" else None,
            raw={"jsonld": ld},
            tenant_key=key,
            source_id=self.context.config.source_id,
        )

    def _detail_from_dom(
        self, content: bytes, posting: CareerPlugPosting, key: str
    ) -> CareerPlugPosting:
        tree = parse_html_bounded(content)
        h1 = tree.xpath("//h1")
        title = " ".join("".join(h1[0].itertext()).split()) if h1 else ""
        title = re.sub(r"^Future Opening:\s*", "", title) or posting.title
        desc_nodes = tree.xpath(
            '//*[contains(concat(" ", normalize-space(@class), " "),'
            ' " job-description-container ")]'
        )
        description = " ".join("".join(desc_nodes[0].itertext()).split()) if desc_nodes else ""
        if not description:
            raise ConnectorParseError(
                "CareerPlug detail page has neither JSON-LD nor a description container"
            )
        loc_nodes = tree.xpath(
            '//*[contains(concat(" ", normalize-space(@class), " "), " job-location ")]'
        )
        location = " ".join("".join(loc_nodes[0].itertext()).split()) or None if loc_nodes else None
        page_text = " ".join("".join(tree.itertext()).split()).lower()
        employment = None
        if "full time" in page_text or "full-time" in page_text:
            employment = "FULL_TIME"
        elif "part time" in page_text or "part-time" in page_text:
            employment = "PART_TIME"
        title_nodes = tree.xpath("//title")
        page_title = " ".join("".join(title_nodes[0].itertext()).split()) if title_nodes else ""
        company = page_title.rsplit("|", 1)[-1].strip() if "|" in page_title else None
        return CareerPlugPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=description,
            location_raw=location,
            salary_raw=None,
            posted_at_raw=None,
            company_raw=company or None,
            employment_type_raw=employment,
            remote_raw=None,
            raw={
                "dom_fallback": True,
                "provenance": {
                    "employment_type_raw": "INFERRED",
                    "company_raw": "INFERRED",
                },
            },
            tenant_key=key,
            source_id=self.context.config.source_id,
        )
