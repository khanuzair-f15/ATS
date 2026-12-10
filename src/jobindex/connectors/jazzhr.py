"""Public JazzHR XML job feed + JSON-LD enrichment (Wave 2 Slice 2).

Protocol evidence (discovery 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/jazzhr.md``): every tenant
publishes a documented keyless XML feed at
``GET https://app.jazz.co/feeds/export/jobs/{company}`` holding every
job with its full description inline (tenant ``ilsos``: 24 jobs,
411 KB, all ``Open``). The keyed REST API needs a per-employer key
and is not used. The feed carries no dates, salary, or remote fields;
the detail page at ``{company}.applytojob.com/apply/{token}/{slug}``
embeds a schema.org ``JobPosting`` JSON-LD with ``datePosted``,
``employmentType`` and intermittent ``baseSalary`` — enrichment only,
hash-gated by the pipeline and charged per fetch against the shared
20/run detail budget (W2-M9).

Tenant identity is the ``applytojob.com`` subdomain string, which is
also the feed path segment. Identity is pinned every run: every job
``url`` must sit on ``https://{company}.applytojob.com/apply/…``, so
another tenant's feed can never parse as this tenant's board (T1).

Completeness is FULL-enumeration (W2-M3): a 200 feed well-formed to
the closing ``</jobs>`` root whose every ``<job>`` is accounted —
``Open`` jobs map to postings, non-Open jobs are excluded but
counted in the identity reconciliation, conflicting duplicates fail
the run. Closures inherit the feed's ≤24 h regeneration lag
(**estimated** from the documented once-daily generation; W2-M4):
a job absent from a complete enumeration has crossed a regeneration
boundary since it was last seen, and ingestion's stale-confirmation
requires a later complete run before closing, so same-generation
re-polls (identical sets) close nothing. A zero-``<job>`` feed is a
valid empty board only when the board HTML also lists zero jobs
(T2). Feed 404/403 is the documented per-account disablement signal:
board alive → :class:`FeedDisabledError` (eligibility state, U-D11
feed-only scope: DOCUMENTED disposition, never an empty board, no
HTML fallback in Wave 2); board dead → :class:`InvalidTenantError`.

Rate posture (W2-M7, route-aware split per Track B B4): the feed
host ``app.jazz.co`` is platform-shared (source + host + platform
domains), cadence class ``daily`` (documented once-daily generation
under heavy rate limiting — poll ≤1/day/tenant); detail enrichment
fetches attribute to the tenant board host domain
``{company}.applytojob.com``; strict spacing at the 0.5 rps initial
default; redirect hops re-attribute with credential stripping.
GET-only routes; no POST surface (W2-M8).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

import httpx
from lxml import etree

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.feeds import (
    CADENCE_DAILY,
    FeedDisabledError,
    FeedGeneration,
    InvalidTenantError,
    classify_feed_status,
    fetch_feed_response,
    generation_of,
    inert_html_text,
    reconcile_identities,
)
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded, parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "jazzhr"
CADENCE_CLASS = CADENCE_DAILY
MAX_POLLS_PER_DAY = 1

# Frozen extraction contract v1 declaration (DEP-C-16, W2-M7/W2-M9).
DEP_C_16: dict[str, str] = {
    "description_availability": "listing-inline",
    "description_format": "HTML (CDATA in feed; reduced to inert text HTML)",
    "detail_fetch_route": "detail page JobPosting JSON-LD (enrichment only)",
    "detail_budget_class": (
        "enrichment (datePosted/baseSalary/employmentType; hash-gated "
        "new/changed only; per-fetch accounting within shared 20/run)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain, route-aware: "
        "app.jazz.co platform-shared feed host with cadence daily "
        "<=1 poll/day/tenant; {company}.applytojob.com tenant host "
        "for board checks and enrichment; strict spacing 0.5 rps initial)"
    ),
    "extraction_state_mapping": (
        "description enriched at listing; date/salary needs_detail "
        "until JSON-LD enrichment; feed 404/403 + board alive -> "
        "disabled (eligibility, run fails); board dead -> "
        "invalid_tenant; 429 -> rate-limited (run stops); "
        "5xx/network -> transient; parse/schema drift -> "
        "permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (feed text as posted)",
    "description_stability": (
        "sha256 of (id, title, description, type); generation=feed lastBuildDate"
    ),
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "well-formedness to </jobs> + status accounting (every job "
        "mapped or counted non-Open; identity reconciliation); "
        "closures lag feed regeneration <=24h (estimated); empty "
        "only with board-HTML zero confirmation"
    ),
}

_COMPANY = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_JOB_ID = re.compile(r"job_[0-9]{14}_[A-Za-z0-9]{4,32}")
_BOARD = re.compile(
    r"https://(?P<company>[a-z0-9][a-z0-9-]{0,62})\.applytojob\.com/apply"
    r"(?:/[A-Za-z0-9_-]{4,64}(?:/[A-Za-z0-9_-]*)?)?/?"
)
_DETAIL_PATH = re.compile(r"/apply/[A-Za-z0-9_-]{4,64}(?:/[A-Za-z0-9_-]*)?/?")
_DATE_POSTED = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9:.+-]+Z?)?")
_CURRENCY = re.compile(r"[A-Z]{3}")
_FEED_HOST = "app.jazz.co"
_BOARD_SUFFIX = ".applytojob.com"
_SCALARS = frozenset(
    {
        "id",
        "internalcode",
        "status",
        "title",
        "department",
        "url",
        "city",
        "state",
        "country",
        "postalcode",
        "description",
        "type",
    }
)


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported JazzHR board and job URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported JazzHR board URL")
    company = match["company"]
    return Tenant(company, f"https://{company}{_BOARD_SUFFIX}/apply")


@dataclass(frozen=True, slots=True, kw_only=True)
class JazzHRPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _local(tag: object) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _text_of(element: etree._Element) -> str | None:
    return "".join(t for t in element.itertext() if isinstance(t, str)).strip() or None


def _check_job_url(url_text: str | None, company: str) -> str:
    """Identity guard: job URLs must sit on this tenant's board host."""
    if url_text is None:
        raise ConnectorParseError("JazzHR job missing url")
    try:
        parts = urlsplit(url_text)
        port = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid JazzHR job URL") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != f"{company}{_BOARD_SUFFIX}"
        or port is not None
        or parts.username is not None
        or parts.query
        or parts.fragment
        or not _DETAIL_PATH.fullmatch(parts.path)
    ):
        raise ConnectorParseError("JazzHR job URL identity mismatch")
    return url_text


def _amount(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return str(value) if amount > 0 else None


def _salary_raw(base_salary: Any) -> str | None:
    """Compose salary only from a currency-coded JSON-LD baseSalary."""
    if not isinstance(base_salary, dict):
        return None
    currency = base_salary.get("currency")
    if not isinstance(currency, str) or not _CURRENCY.fullmatch(currency):
        return None
    value = base_salary.get("value")
    if not isinstance(value, dict):
        return None
    low, high = _amount(value.get("minValue")), _amount(value.get("maxValue"))
    if low is None and high is None:
        single = _amount(value.get("value"))
        if single is None:
            return None
        low = high = single
    unit = value.get("unitText")
    period = {
        "YEAR": "yearly",
        "HOUR": "hourly",
        "MONTH": "monthly",
        "WEEK": "weekly",
        "DAY": "daily",
    }.get(unit.strip().upper() if isinstance(unit, str) else "", "")
    if low is not None and high is not None and low != high:
        text = f"{currency} {low} - {high}"
    elif low is not None:
        text = f"{currency} {low}" if low == high else f"from {currency} {low}"
    else:
        text = f"up to {currency} {high}"
    return f"{text} {period}".strip()


class JazzHRConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self.last_generation: FeedGeneration | None = None
        self.last_status_accounting: dict[str, int] = {}

    def _company(self, tenant: Tenant) -> str:
        match = _BOARD.fullmatch(tenant.entry_url)
        config = self.context.config
        if (
            not match
            or config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or match["company"] != tenant.tenant_key
        ):
            raise ValueError("JazzHR source or board identity do not match")
        return match["company"]

    def _posting(
        self, scalars: dict[str, str | None], raw: dict[str, object], company: str, stamp: str
    ) -> JazzHRPosting:
        job_id = scalars.get("id")
        title = scalars.get("title")
        if not job_id or not _JOB_ID.fullmatch(job_id) or not title:
            raise ConnectorParseError("Invalid JazzHR job ID or title")
        if "description" not in scalars:
            raise ConnectorParseError("JazzHR job missing description element")
        source_url = _check_job_url(scalars.get("url"), company)
        location_parts = [
            value
            for name in ("city", "state", "country")
            if (value := scalars.get(name)) is not None
        ]
        feed_company = raw.get("feed_company")
        return JazzHRPosting(
            external_id=job_id,
            title=title,
            source_url=source_url,
            apply_urls=(source_url,),
            description_html=inert_html_text(scalars.get("description") or ""),
            location_raw=", ".join(location_parts) if location_parts else None,
            raw={**raw, "feed_lastBuildDate": stamp},
            company_raw=feed_company if isinstance(feed_company, str) else None,
            employment_type_raw=scalars.get("type"),
            tenant_key=company,
            source_id=self.context.config.source_id,
        )

    def _parse_feed(
        self, content: bytes, company: str
    ) -> tuple[tuple[JazzHRPosting, ...], str, int]:
        root = parse_xml_bounded(content)
        if _local(root.tag) != "jobs":
            raise ConnectorParseError("Unexpected JazzHR feed root element")
        stamp: str | None = None
        feed_company: str | None = None
        postings: dict[str, JazzHRPosting] = {}
        seen = 0
        duplicates = 0
        excluded = 0
        accounting: dict[str, int] = {}
        for child in root:
            if not isinstance(child.tag, str):
                continue
            name = _local(child.tag)
            if name == "lastBuildDate":
                stamp = _text_of(child)
                continue
            if name == "company":
                feed_company = _text_of(child)
                continue
            if name in {"publisher", "publisherurl"}:
                continue
            if name != "job":
                raise ConnectorParseError("Unexpected JazzHR feed element")
            seen += 1
            scalars: dict[str, str | None] = {}
            raw: dict[str, object] = {}
            for field in child:
                fname = _local(field.tag)
                if not fname:
                    continue
                text = _text_of(field)
                if fname in _SCALARS:
                    scalars.setdefault(fname, text)
                    raw.setdefault(fname, text)
                else:
                    raw.setdefault(fname, text)  # additions tolerated, kept verbatim
            status = scalars.get("status")
            if status is None:
                raise ConnectorParseError("JazzHR job missing status element")
            accounting[status] = accounting.get(status, 0) + 1
            if status != "Open":
                excluded += 1
                continue
            raw["feed_company"] = feed_company
            posting = self._posting(scalars, raw, company, stamp or "")
            previous = postings.get(posting.external_id)
            if previous is None:
                postings[posting.external_id] = posting
            elif (
                previous.raw == posting.raw
                and previous.description_html == posting.description_html
            ):
                duplicates += 1
            else:
                raise ConnectorParseError("Conflicting duplicate JazzHR job")
        if not stamp:
            raise ConnectorParseError("JazzHR feed missing lastBuildDate")
        if feed_company is None:
            raise ConnectorParseError("JazzHR feed missing company element")
        self.last_status_accounting = accounting
        total = reconcile_identities(
            seen=seen,
            unique_ids=len(postings),
            duplicates=duplicates,
            rejected=excluded,
        )
        return tuple(postings.values()), stamp, total

    async def _board_job_count(self, company: str) -> int:
        """Board cross-check: count job links on the public board page."""
        try:
            response = await self.context.get(
                f"https://{company}{_BOARD_SUFFIX}/apply",
                operation="jazzhr.board_check",
                public_read=True,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise InvalidTenantError("JazzHR tenant invalid: board not found") from exc
            if 300 <= exc.response.status_code < 400:
                # Measured live 2026-12-09: a nonexistent company
                # board 302s off-host (info.jazzhr.com). An off-host
                # redirect is a dead tenant; a same-host redirect is
                # drift and stays indeterminate.
                location = exc.response.headers.get("location", "")
                if urlsplit(location).hostname != f"{company}{_BOARD_SUFFIX}":
                    raise InvalidTenantError(
                        "JazzHR tenant invalid: board redirects off-host"
                    ) from exc
            raise
        tree = parse_html_bounded(response.content)
        pattern = re.compile(r"/apply/[A-Za-z0-9_-]{4,64}/")
        tokens = {
            match.group(0)
            for anchor in tree.iter("a")
            for match in [pattern.search(anchor.get("href") or "")]
            if match
        }
        return len(tokens)

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        company = self._company(tenant)
        if cursor is not None:
            raise ValueError("JazzHR feed listings have no cursor")
        try:
            response = await fetch_feed_response(
                self.context,
                f"https://{_FEED_HOST}/feeds/export/jobs/{company}",
                operation="jazzhr.list",
            )
            status = response.status_code
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (403, 404):
                raise
            response = exc.response
            status = exc.response.status_code
        if status in (403, 404):
            try:
                await self._board_job_count(company)
            except InvalidTenantError:
                raise
            except httpx.ConnectError:
                # Feed 403/404 plus an unresolvable/unreachable board
                # host is an invalid tenant, not an indeterminate
                # probe (measured live 2026-12-09).
                raise InvalidTenantError(
                    "JazzHR tenant invalid: feed missing and board host unreachable"
                ) from None
            except httpx.HTTPError:
                raise ConnectorParseError(
                    "JazzHR feed eligibility indeterminate: board probe failed"
                ) from None
            classify_feed_status(response.status_code, board_alive=True)
            raise FeedDisabledError(
                "JazzHR feed disabled for tenant (board alive; eligibility: disabled)"
            )
        response.raise_for_status()
        postings, stamp, total = self._parse_feed(response.content, company)
        self.last_generation = generation_of(
            response, [p.external_id for p in postings], stamp=stamp
        )
        if not postings:
            if await self._board_job_count(company) != 0:
                raise ConnectorParseError("JazzHR feed empty but board lists jobs (incomplete)")
            return ListingPage((), is_last=True, total_expected=0, http_status=response.status_code)
        return ListingPage(
            postings,
            is_last=True,
            total_expected=total,
            http_status=response.status_code,
        )

    def _jobposting_ld(self, content: bytes, external_id: str) -> dict[str, Any] | None:
        tree = parse_html_bounded(content)
        for block in tree.xpath('//script[@type="application/ld+json"]'):
            text = "".join(t for t in block.itertext() if isinstance(t, str)).strip()
            if not text:
                continue
            try:
                payload = parse_json_bounded(text)
            except ConnectorParseError:
                continue  # a malformed non-JobPosting block never drops the job
            candidates: list[Any] = []
            if isinstance(payload, dict):
                candidates.append(payload)
                graph = payload.get("@graph")
                if isinstance(graph, list):
                    candidates.extend(graph)
            elif isinstance(payload, list):
                candidates.extend(payload)
            for candidate in candidates:
                if not isinstance(candidate, dict) or candidate.get("@type") != "JobPosting":
                    continue
                identifier = candidate.get("identifier")
                if isinstance(identifier, dict):
                    identifier = identifier.get("value")
                if identifier is None:
                    identifier = candidate.get("uniqueJobCode")
                if identifier is not None and str(identifier) != external_id:
                    raise ConnectorParseError("JazzHR JSON-LD identifier mismatch")
                return candidate
        return None

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> JazzHRPosting:
        company = self._company(tenant)
        if (
            not isinstance(posting, JazzHRPosting)
            or posting.tenant_key != company
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("JazzHR detail requires a post belonging to this source")
        _check_job_url(posting.source_url, company)
        response = await self.context.get(
            posting.source_url,
            operation="jazzhr.detail",
            public_read=True,
        )
        response.raise_for_status()
        ld = self._jobposting_ld(response.content, posting.external_id)
        if ld is None:
            return posting  # enrichment absent: job retained, fields stay null
        date_posted = ld.get("datePosted")
        if date_posted is not None and (
            not isinstance(date_posted, str) or not _DATE_POSTED.fullmatch(date_posted)
        ):
            raise ConnectorParseError("Unexpected JazzHR datePosted format")
        employment = ld.get("employmentType")
        if isinstance(employment, list):
            employment = employment[0] if employment else None
        if employment is not None and not isinstance(employment, str):
            employment = None
        return replace(
            posting,
            posted_at_raw=date_posted if isinstance(date_posted, str) else posting.posted_at_raw,
            salary_raw=_salary_raw(ld.get("baseSalary")) or posting.salary_raw,
            employment_type_raw=employment or posting.employment_type_raw,
            raw={
                **posting.raw,
                "jsonld_datePosted": date_posted,
                "jsonld_employmentType": ld.get("employmentType"),
                "jsonld_baseSalary": ld.get("baseSalary"),
            },
        )
