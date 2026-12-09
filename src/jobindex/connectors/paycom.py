"""Paycom public career-portal JSON-LD behind a robots-allowed sitemap.

Protocol evidence (probed live 2026-12-09, spec
``platform-api-discovery-2026-12-07/specs/paycom.md``; JI-PROMPT-2026-12-09-03
Team D-B): ``robots.txt`` on www.paycomonline.net is ``Disallow: /`` with
an explicit allow list — ``/v4/ats/sitemap.php``, ``/v4/ats/web.php/portal/``
and ``/api/ats/job-postings/`` among them (measured verbatim). The board
search path (``/v4/ats/web.php/jobs``) is NOT allowed and is never fetched.
Detail pages ``/v4/ats/web.php/portal/{clientkey}/jobs/{id}`` are
robots-allowed and SSR a schema.org ``JobPosting`` JSON-LD block
(``id="google-job-json-ld"``; measured: title, identifier
``J0UQ1{id}``, datePosted, description, hiringOrganization, jobLocation,
employmentType ``OTHER``). Enumeration candidates were probed within the
robots allow list: ``sitemap.php?clientkey=`` answered 404 with an empty
body on the sample tenant, and every ``/api/ats/job-postings/`` shape
tried answered the generic 404 disruption page — enumeration is therefore
UNPROVEN live and this connector is DOCUMENTED until a tenant sitemap
verifies (D4 gate). The connector implements the sitemap route
fail-closed: a sitemap that is missing, empty-bodied, or not a urlset is
an incomplete run that closes nothing, never an empty board. A wrong
clientkey answers 200 with a "Job board does not exist" body (measured)
— tenant validation keys on that marker plus JSON-LD identity, never on
status alone. A nonexistent job id answers 200 with a full page carrying
no JobPosting JSON-LD (measured) — detail absence is a parse-level
not-found, never a fabricated posting.

Completeness is FULL-conditional on the sitemap proof: the urlset must
parse under bounded XML rules, every job URL must carry this tenant's
clientkey, ids must be unique, and the walk must exhaust the sitemap set
with per-job JSON-LD identity reconciliation (``identifier`` suffix and
``url`` job id both equal the sitemap id). ``total_expected`` is the
sitemap job count so generic ingestion reconciles discovered == expected
before any ``listing_complete``; count equality alone never authorizes
closures (D08-07). Listing pages stream the sitemap id set in bounded
pages, resolving each job's JSON-LD detail inside the page (Taleo
sitemap-resolution pattern; per-fetch accounting against the 20/run
claim-time budget). Any detail failure mid-walk makes the listing
incomplete. Field honesty: ``employmentType`` ``OTHER`` maps to null
(verbatim value stays in ``raw``); salary stays ``None`` unless the
JSON-LD carries a structured ``baseSalary`` (not present on the sample);
``datePosted`` is the posted stamp. A22: payloads parse only via the
bounded helpers (streaming bounds in ``parsing.py``; F disposition
pending — partial label retained until Step 6).
"""

from __future__ import annotations

import hashlib
import html as html_lib
import re
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded, parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "paycom"
HOST = "www.paycomonline.net"
PAGE_SIZE = 10
MAX_TOTAL = 200_000
MAX_LD_BLOCKS = 8
_NOT_EXIST = "Job board does not exist"

# Frozen extraction contract v1 declaration (DEP-C-16, D08-05).
# rate_domain reconciled to Track B's Gate 1B/B8 contract: source + host
# + platform domains admit every request (single fixed host; no shared
# core; not self-hosted, so the platform domain applies); redirect hops
# re-attribute per actual host; strict spacing at the 0.5 rps initial
# default; robots is Disallow:/ with an allow list — only allow-listed
# paths are ever fetched (sitemap.php, portal/); no crawl-delay
# published; retries re-reserve per attempt (GET-only connector).
# Detail fetches admit through the same domains as listing (B
# enrichment contract v1).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "text/html (JSON-LD description)",
    "detail_fetch_route": "portal-detail-jsonld",
    "detail_budget_class": (
        "high (sitemap ids resolve via detail fetches inside listing "
        "pages; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; single fixed host "
        "www.paycomonline.net; no shared core; strict spacing 0.5 rps "
        "initial; robots allow-list paths only)"
    ),
    "extraction_state_mapping": (
        "sitemap missing/empty/non-urlset -> incomplete (closes "
        "nothing); board-not-exist marker -> invalid tenant "
        "(permanent); detail without JobPosting JSON-LD -> permanent "
        "for that job; 403/401/429 -> blocked/rate-limited (run "
        "stops); 5xx/network -> transient; parse/schema drift -> "
        "permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (portal locale)",
    "description_stability": "sha256 of JSON-LD description",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "sitemap urlset set + per-job JSON-LD identity reconciliation; "
        "FULL only on exact exhaustion (D08-07); enumeration unproven "
        "live until a tenant sitemap verifies — DOCUMENTED until then"
    ),
}

_CLIENTKEY = re.compile(r"[0-9A-Fa-f]{32}")
_JOB_ID = re.compile(r"[0-9]{1,19}")
_PORTAL_URL = re.compile(
    rf"https://{re.escape(HOST)}/v4/ats/web\.php/portal/"
    rf"(?P<ck>[0-9A-Fa-f]{{32}})(?:/jobs(?:/(?P<job>[0-9]{{1,19}}))?)?"
)
_DATE_PREFIX = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _portal_base(clientkey: str) -> str:
    return f"https://{HOST}/v4/ats/web.php/portal/{clientkey}"


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported Paycom portal URLs."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported Paycom portal URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Paycom portal URL") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != HOST
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.fragment
        or parts.query
    ):
        raise ValueError("Unsupported Paycom portal URL")
    match = _PORTAL_URL.fullmatch(f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}")
    if not match:
        raise ValueError("Unsupported Paycom portal URL")
    clientkey = match["ck"].upper()
    return Tenant(clientkey, f"{_portal_base(clientkey)}/jobs")


@dataclass(frozen=True, slots=True, kw_only=True)
class PaycomPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


@dataclass(frozen=True, slots=True)
class _Walk:
    offset: int
    target: int
    count: int = 0
    xor_digest: int = 0
    sum_digest: int = 0

    def encode(self) -> str:
        return f"v1.{self.offset}.{self.target}.{self.count}.{self.xor_digest}.{self.sum_digest}"

    @staticmethod
    def decode(cursor: str) -> _Walk:
        parts = cursor.split(".")
        if len(parts) != 6 or parts[0] != "v1":
            raise ValueError("Invalid Paycom cursor")
        try:
            offset, target, count, xor_digest, sum_digest = (int(p) for p in parts[1:])
        except ValueError as exc:
            raise ValueError("Invalid Paycom cursor") from exc
        if not (0 <= offset <= MAX_TOTAL and 0 <= target <= MAX_TOTAL and 0 <= count <= target):
            raise ValueError("Invalid Paycom cursor")
        return _Walk(offset, target, count, xor_digest, sum_digest)


def _id_hash(external_id: str) -> int:
    return int.from_bytes(hashlib.sha256(external_id.encode()).digest()[:8], "big")


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Paycom text field")
    return value.strip() or None


def _localname(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child_text(element: Any, name: str) -> str | None:
    for child in element:
        if _localname(child.tag) == name:
            return (child.text or "").strip() or None
    return None


def _detail_jobposting(content: bytes, clientkey: str) -> dict[str, Any]:
    """JobPosting from the portal detail payload.

    public_read pins ``Accept: application/json``; Paycom content-
    negotiates and returns a JSON envelope whose ``googleJobJson``
    string carries the JobPosting (measured 2026-12-09). The envelope
    also carries a sessionJWT — never read, stored, or logged. HTML
    JSON-LD remains the fallback when the payload is not JSON.
    """
    if _NOT_EXIST.encode() in content:
        raise ConnectorParseError("Paycom invalid tenant: job board does not exist")
    try:
        envelope = parse_json_bounded(content)
    except (ValueError, TypeError):
        return _jobposting_jsonld(content)
    if not isinstance(envelope, dict):
        return _jobposting_jsonld(content)
    echo = envelope.get("clientKey")
    if not isinstance(echo, str) or echo.upper() != clientkey:
        raise ConnectorParseError("Paycom detail clientKey mismatch")
    google = envelope.get("googleJobJson")
    if not isinstance(google, str) or not google.strip():
        raise ConnectorParseError("Paycom detail has no JobPosting JSON-LD")
    try:
        ld = parse_json_bounded(google.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise ConnectorParseError("Paycom googleJobJson is not valid JSON") from exc
    if not isinstance(ld, dict) or ld.get("@type") != "JobPosting":
        raise ConnectorParseError("Paycom detail has no JobPosting JSON-LD")
    return ld


def _jobposting_jsonld(content: bytes) -> dict[str, Any]:
    """Extract the JobPosting JSON-LD under A22 bounds (partial)."""
    if _NOT_EXIST.encode() in content:
        raise ConnectorParseError("Paycom board does not exist (invalid tenant)")
    tree = parse_html_bounded(content)
    blocks = tree.xpath('//script[@type="application/ld+json"]')
    if not isinstance(blocks, list):
        raise ConnectorParseError("Invalid Paycom detail HTML")
    if len(blocks) > MAX_LD_BLOCKS:
        raise ConnectorParseError("Paycom detail exceeds JSON-LD block bound")
    for block in blocks:
        text = "".join(block.itertext()) if hasattr(block, "itertext") else ""
        if not text or not text.strip():
            continue
        value = parse_json_bounded(text)
        candidates: list[Any] = [value]
        if isinstance(value, dict) and isinstance(value.get("@graph"), list):
            candidates.extend(value["@graph"])
        for candidate in candidates:
            if isinstance(candidate, dict) and candidate.get("@type") == "JobPosting":
                return candidate
    raise ConnectorParseError("Paycom detail has no JobPosting JSON-LD")


class PaycomConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._sitemap_ids: list[str] | None = None
        self._seen_ids: set[str] = set()

    def _clientkey(self, tenant: Tenant) -> str:
        discovered = discover_tenant(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered.tenant_key != tenant.tenant_key
        ):
            raise ValueError("Paycom source and tenant do not match")
        return tenant.tenant_key

    async def _sitemap(self, clientkey: str) -> list[str]:
        """Job ids from the robots-allowed sitemap; fail-closed on absence."""
        if self._sitemap_ids is not None:
            return self._sitemap_ids
        try:
            response = await self.context.get(
                f"https://{HOST}/v4/ats/sitemap.php?clientkey={clientkey}",
                operation="paycom.sitemap",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise ConnectorParseError(
                    "Paycom sitemap unavailable; enumeration unproven, listing incomplete"
                ) from exc
            raise
        if not response.content.strip():
            raise ConnectorParseError(
                "Paycom sitemap empty; enumeration unproven, listing incomplete"
            )
        root = parse_xml_bounded(response.content)
        if _localname(root.tag) != "urlset":
            raise ConnectorParseError("Paycom sitemap is not a urlset")
        ids: list[str] = []
        seen: set[str] = set()
        for entry in root:
            if _localname(entry.tag) != "url":
                continue
            loc = _child_text(entry, "loc")
            if not loc:
                continue
            match = _PORTAL_URL.fullmatch(loc.rstrip("/"))
            if not match or not match["job"]:
                continue  # non-job page (portal home, etc.)
            if match["ck"].upper() != clientkey:
                raise ConnectorParseError("Paycom sitemap job URL leaves the tenant")
            job_id = match["job"]
            if job_id in seen:
                raise ConnectorParseError("Duplicate Paycom job id in sitemap")
            seen.add(job_id)
            ids.append(job_id)
        if len(ids) > MAX_TOTAL:
            raise ConnectorParseError("Paycom sitemap exceeds bound")
        self._sitemap_ids = ids
        return ids

    def _posting(self, ld: dict[str, Any], clientkey: str, job_id: str) -> PaycomPosting:
        identifier = ld.get("identifier")
        ident_value: object = identifier
        if isinstance(identifier, dict):
            ident_value = identifier.get("value")
        if not isinstance(ident_value, str) or not ident_value.endswith(job_id):
            raise ConnectorParseError("Paycom JSON-LD identifier mismatch")
        url = _text(ld.get("url"))
        match = _PORTAL_URL.fullmatch(url.rstrip("/")) if url else None
        if not match or match["job"] != job_id or match["ck"].upper() != clientkey:
            raise ConnectorParseError("Paycom JSON-LD url mismatch")
        title = _text(ld.get("title"))
        if not title:
            raise ConnectorParseError("Missing Paycom JSON-LD title")
        description = ld.get("description")
        if not isinstance(description, str) or not description.strip():
            raise ConnectorParseError("Invalid Paycom JSON-LD description")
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
            raise ConnectorParseError("Invalid Paycom employmentType")
        if employment_raw is not None and employment_raw.upper() == "OTHER":
            employment_raw = None  # verbatim OTHER stays in raw only
        date_posted = _text(ld.get("datePosted"))
        if date_posted is not None and not _DATE_PREFIX.match(date_posted):
            raise ConnectorParseError("Invalid Paycom datePosted")
        locations: list[str] = []
        job_location = ld.get("jobLocation")
        if isinstance(job_location, dict):
            job_location = [job_location]
        if job_location is not None:
            if not isinstance(job_location, list) or len(job_location) > 100:
                raise ConnectorParseError("Invalid Paycom jobLocation")
            for place in job_location:
                if not isinstance(place, dict):
                    raise ConnectorParseError("Invalid Paycom jobLocation entry")
                address = place.get("address")
                if isinstance(address, dict):
                    parts = [
                        _text(address.get("addressLocality")),
                        _text(address.get("addressRegion")),
                        _text(address.get("addressCountry")),
                    ]
                    joined = ", ".join(p for p in parts if p)
                    if joined:
                        locations.append(joined)
        salary_raw = None
        base_salary = ld.get("baseSalary")
        if isinstance(base_salary, dict):
            value = base_salary.get("value")
            amount = value.get("value") if isinstance(value, dict) else None
            currency = _text(base_salary.get("currency"))
            if isinstance(amount, (int, float)) and not isinstance(amount, bool) and currency:
                salary_raw = f"{amount} {currency}"
        source_url = f"{_portal_base(clientkey)}/jobs/{job_id}"
        return PaycomPosting(
            external_id=job_id,
            title=title,
            source_url=source_url,
            apply_urls=(source_url,),
            description_html=description,
            location_raw="; ".join(locations) or None,
            salary_raw=salary_raw,
            posted_at_raw=date_posted,
            updated_at_raw=None,
            company_raw=company,
            employment_type_raw=employment_raw,
            remote_raw="remote" if ld.get("jobLocationType") == "TELECOMMUTE" else None,
            raw=ld,
            tenant_key=clientkey,
            source_id=self.context.config.source_id,
        )

    async def _detail(self, clientkey: str, job_id: str) -> PaycomPosting:
        response = await self.context.get(
            f"{_portal_base(clientkey)}/jobs/{job_id}",
            operation="paycom.detail",
            public_read=True,
        )
        response.raise_for_status()
        return self._posting(_detail_jobposting(response.content, clientkey), clientkey, job_id)

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        clientkey = self._clientkey(tenant)
        walk = _Walk.decode(cursor) if cursor is not None else None
        ids = await self._sitemap(clientkey)
        if walk is None:
            self._seen_ids = set()
            offset, target = 0, len(ids)
            count = xor_digest = sum_digest = 0
        else:
            offset, target = walk.offset, walk.target
            count, xor_digest, sum_digest = walk.count, walk.xor_digest, walk.sum_digest
            if target != len(ids):
                raise ConnectorParseError("Paycom sitemap drifted during walk")
        page_ids = ids[offset : offset + PAGE_SIZE]
        postings: list[PaycomPosting] = []
        for job_id in page_ids:
            if job_id in self._seen_ids:
                raise ConnectorParseError("Duplicate Paycom job id during walk")
            posting = await self._detail(clientkey, job_id)
            self._seen_ids.add(job_id)
            digest = _id_hash(job_id)
            xor_digest ^= digest
            sum_digest = (sum_digest + digest) % (1 << 64)
            count += 1
            postings.append(posting)
        is_last = offset + len(page_ids) >= target
        if is_last and count != target:
            raise ConnectorParseError("Paycom walk count does not reconcile")
        next_cursor = (
            None
            if is_last
            else _Walk(offset + len(page_ids), target, count, xor_digest, sum_digest).encode()
        )
        return ListingPage(
            tuple(postings),
            next_cursor=next_cursor,
            is_last=is_last,
            total_expected=target,
            http_status=200,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> PaycomPosting:
        clientkey = self._clientkey(tenant)
        if (
            not isinstance(posting, PaycomPosting)
            or posting.tenant_key != clientkey
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("Paycom detail requires a posting of this source")
        fresh = await self._detail(clientkey, posting.external_id)
        return replace(fresh, raw=fresh.raw)


__all__ = [
    "DEP_C_16",
    "PLATFORM",
    "PaycomConnector",
    "PaycomPosting",
    "discover_tenant",
]
