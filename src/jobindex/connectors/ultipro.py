"""UltiPro (UKG) public board search JSON — DOCUMENTED, robots-gated.

Protocol evidence (2026-12-07, ``specs/ultipro.md`` + samples): the public
board's own search request ``POST /{companyCode}/JobBoard/{boardId}/
JobBoardView/LoadSearchResults`` with a Skip/Top ``opportunitySearch``
envelope answers ``{opportunities, totalCount}`` (VERIFIED live for tenant
NIP1000NIDP: totalCount 16), and ``GET .../OpportunityDetail?
opportunityId={Id}`` embeds the full job object as
``new US.Opportunity.CandidateOpportunityDetail({...})`` (VERIFIED marker;
inner detail field names follow the spec mapping and are pinned by the
A15 contract tests). No cookies, token or prior page load are needed.

Robots gate (U-D3, deferred 2026-12-08): the shard hosts' robots.txt
disallows ``*/JobBoardView`` — the search path. Live verification is
therefore DEFERRED and this connector is DOCUMENTED: it evaluates the
host robots.txt before any board fetch and fails closed while the search
path is disallowed, so no live search request is issued until Uzair
records a U-D3 route approval and the coordinator's M10 bounded
verification passes. Fixture tests exercise the full protocol against a
permissive robots fixture; that proves parsing, not permission.

Completeness: the totalCount oracle is encoded exactly (Skip/Top walk
until unique Ids == totalCount, totalCount stable across pages, short
pages and duplicates are incomplete), but closures stay disabled —
``completeness`` is WINDOWED, never FULL, until route approval +
live verification flip it by recorded coordinator decision (D08-07:
count equality alone must not authorize closures). ``JobLocationType``
is NOT a reliable remote flag (measured mismatch in discovery): it is
type-checked for drift and otherwise ignored; ``remote_raw`` stays None
so normalization derives remote status from title/location/description
text only. The search POST is single-attempt (``post_read_only=False``):
read-only semantics are spec-documented but not live-verified under the
U-D3 deferral, and no automatic retry is permitted until verification is
recorded (D08-03). A22 remains partial (D08-04): JSON depth is bounded
pre-parse by ``parse_json_bounded``; HTML tree bounds are post-parse.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from typing import Any

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "ultipro"
HOSTS = ("recruiting.ultipro.com", "recruiting2.ultipro.com", "recruiting.ultipro.ca")
PAGE_SIZE = 50
# Runaway guard: at most 100k postings per board.
MAX_PAGES = 2000
_DETAIL_MARKER = "new US.Opportunity.CandidateOpportunityDetail("

_GUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_JOB_ID = re.compile(_GUID)
_COMPANY_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{2,63}")
_CURSOR = re.compile(r"[0-9]+")
_BOARD = re.compile(
    r"https://(?P<host>recruiting2?\.ultipro\.com|recruiting\.ultipro\.ca)"
    r"/(?P<company>[A-Za-z0-9][A-Za-z0-9_-]{2,63})"
    rf"/JobBoard/(?P<board>{_GUID})"
    rf"(?:/OpportunityDetail\?opportunityId=(?P<job>{_GUID}))?/?"
)


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported UltiPro board and job URLs.

    Legacy WebForms boards (``SearchJobs.aspx``, no board GUID) are out of
    scope for this connector generation and are rejected, never guessed.
    """
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported UltiPro board URL")
    host, company, board = match["host"], match["company"], match["board"].lower()
    key = f"{host}/{company}/{board}"
    return Tenant(key, f"https://{host}/{company}/JobBoard/{board}/")


@dataclass(frozen=True, slots=True, kw_only=True)
class UltiProPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected UltiPro text field")
    return value.strip() or None


def _pattern_regex(pattern: str) -> re.Pattern[str]:
    parts = []
    for char in pattern:
        if char == "*":
            parts.append(".*")
        elif char == "$":
            parts.append("$")
        else:
            parts.append(re.escape(char))
    return re.compile("".join(parts))


def _robots_decision(text: str, path: str) -> tuple[bool, float | None]:
    """RFC 9309 subset: longest matching rule wins, Allow wins ties.

    Groups for ``*`` and for this client's honest UA token apply. Returns
    (allowed, crawl_delay_seconds or None).
    """
    rules: list[tuple[bool, str]] = []
    crawl_delay: float | None = None
    agents: list[str] = []
    group_rules: list[tuple[bool, str]] = []
    group_delay: float | None = None

    def flush() -> None:
        nonlocal crawl_delay
        if any(a == "*" or a.lower() in "jobindex" for a in agents):
            rules.extend(group_rules)
            if group_delay is not None:
                crawl_delay = group_delay

    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field, value = (part.strip() for part in line.split(":", 1))
        field = field.lower()
        if field == "user-agent":
            if group_rules or group_delay is not None:
                flush()
                agents, group_rules, group_delay = [], [], None
            agents.append(value)
        elif field in {"allow", "disallow"}:
            if value:
                group_rules.append((field == "allow", value))
        elif field == "crawl-delay":
            try:
                group_delay = float(value)
            except ValueError:
                group_delay = None
    flush()
    best_len = -1
    allowed = True
    for is_allow, pattern in rules:
        if _pattern_regex(pattern).match(path):
            if len(pattern) > best_len or (len(pattern) == best_len and is_allow):
                best_len = len(pattern)
                allowed = is_allow
    return allowed, crawl_delay


def _location(locations: object) -> str | None:
    """First usable location; ``Locations`` may be ``[null]`` on some boards."""
    if locations is None:
        return None
    if not isinstance(locations, list):
        raise ConnectorParseError("Invalid UltiPro Locations")
    fallback: str | None = None
    for entry in locations:
        if entry is None:
            continue
        if not isinstance(entry, dict):
            raise ConnectorParseError("Invalid UltiPro location entry")
        if fallback is None:
            fallback = _text(entry.get("LocalizedDescription"))
        address = entry.get("Address")
        if address is None:
            continue
        if not isinstance(address, dict):
            raise ConnectorParseError("Invalid UltiPro Address")
        city = _text(address.get("City"))
        if not city:
            continue
        state = address.get("State")
        country = address.get("Country")
        if state is not None and not isinstance(state, dict):
            raise ConnectorParseError("Invalid UltiPro State")
        if country is not None and not isinstance(country, dict):
            raise ConnectorParseError("Invalid UltiPro Country")
        parts = [
            city,
            _text(state.get("Name")) if state else None,
            _text(country.get("Name")) if country else None,
        ]
        return ", ".join(part for part in parts if part)
    return fallback


def _number(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConnectorParseError("Expected UltiPro numeric field")
    return float(value)


def _salary(detail: dict[str, Any]) -> str | None:
    """Detail compensation → salary_raw text (period labels per spec).

    Annual/Hourly Min/Max are spec-named; a lone ``CompensationAmount``
    has an ambiguous period judged by magnitude (INFERRED in the spec).
    """
    currency = _text(detail.get("CompensationCurrency"))
    amount = detail.get("CompensationAmount")
    if currency is None and isinstance(amount, dict):
        currency = _text(amount.get("Code")) or _text(amount.get("CurrencyCode"))
    for period, low_key, high_key in (
        ("year", "CompensationAnnualMin", "CompensationAnnualMax"),
        ("hour", "CompensationHourlyMin", "CompensationHourlyMax"),
    ):
        low, high = _number(detail.get(low_key)), _number(detail.get(high_key))
        if low is None and high is None:
            continue
        figures = " - ".join(f"{v:,.0f}" for v in (low, high) if v is not None)
        return f"{currency} {figures} / {period}" if currency else f"{figures} / {period}"
    single = _number(amount.get("Amount") if isinstance(amount, dict) else amount)
    if single is None:
        return None
    period = "year" if single >= 1000 else "hour"
    figure = f"{single:,.0f}"
    return f"{currency} {figure} / {period}" if currency else f"{figure} / {period}"


class UltiProConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    # FULL-capable oracle, closures gated: WINDOWED until U-D3 route
    # approval + M10 live verification (recorded coordinator decision).
    completeness = Completeness.WINDOWED

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._seen: set[str] = set()
        self._total_count: int | None = None
        self._robots: dict[str, tuple[bool, float | None]] = {}
        # Last robots Crawl-delay observed (B encodes admission-side
        # floors from source config; recorded here for verification).
        self.crawl_delay_s: float | None = None

    def _parts(self, tenant: Tenant) -> tuple[str, str, str]:
        canonical = discover_tenant(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or canonical.tenant_key != tenant.tenant_key
        ):
            raise ValueError("UltiPro source and tenant do not match")
        host, company, board = tenant.tenant_key.split("/")
        if host not in HOSTS or not _COMPANY_CODE.fullmatch(company):
            raise ValueError("UltiPro source and tenant do not match")
        return host, company, board

    async def _robots_allows(self, host: str, path: str) -> bool:
        """Fail-closed robots gate (U-D3): no board fetch while disallowed."""
        cached = self._robots.get(host)
        if cached is None:
            try:
                response = await self.context.get(
                    f"https://{host}/robots.txt",
                    operation="ultipro.robots",
                    public_read=True,
                )
                response.raise_for_status()
                text = response.content.decode("utf-8")
            except httpx.HTTPStatusError as exc:
                if not 400 <= exc.response.status_code < 500:
                    raise ConnectorParseError(
                        "UltiPro robots.txt unavailable; failing closed"
                    ) from exc
                text = ""  # 4xx: no robots restrictions published (RFC 9309).
            except (UnicodeDecodeError, httpx.HTTPError) as exc:
                raise ConnectorParseError("UltiPro robots.txt unavailable; failing closed") from exc
            cached = _robots_decision(text, path)
            self._robots[host] = cached
            self.crawl_delay_s = cached[1]
        return cached[0]

    async def _require_route(self, host: str, company: str, board: str) -> None:
        search_path = f"/{company}/JobBoard/{board}/JobBoardView/LoadSearchResults"
        if not await self._robots_allows(host, search_path):
            raise ConnectorParseError(
                "UltiPro search path is robots-disallowed; DOCUMENTED until "
                "U-D3 route approval (live verification deferred)"
            )

    def _strip_client_credentials(self) -> None:
        """Public-read posture for the POST: no credentials ride the search."""
        client = self.context.client
        for name in list(client.headers):
            if name.lower() not in {"user-agent", "accept"}:
                client.headers.pop(name, None)
        client.cookies.clear()

    def _posting(self, item: dict[str, Any], host: str, company: str, board: str) -> UltiProPosting:
        job_id = _text(item.get("Id"))
        if not job_id or not _JOB_ID.fullmatch(job_id):
            raise ConnectorParseError("Invalid UltiPro opportunity Id")
        title = _text(item.get("Title"))
        if not title:
            raise ConnectorParseError("Missing UltiPro Title")
        full_time = item.get("FullTime")
        if full_time is not None and not isinstance(full_time, bool):
            raise ConnectorParseError("Invalid UltiPro FullTime")
        # JobLocationType: drift-checked, never trusted as a remote flag.
        location_type = item.get("JobLocationType")
        if location_type is not None and (
            isinstance(location_type, bool) or not isinstance(location_type, int)
        ):
            raise ConnectorParseError("Invalid UltiPro JobLocationType")
        url = f"https://{host}/{company}/JobBoard/{board}/OpportunityDetail?opportunityId={job_id}"
        return UltiProPosting(
            external_id=job_id,
            title=title,
            source_url=url,
            apply_urls=(url,),
            # BriefDescription is a summary only; the full Description is
            # detail-required (20/run per-fetch budget via enrichment).
            description_html="",
            location_raw=_location(item.get("Locations")),
            posted_at_raw=_text(item.get("PostedDate")),
            company_raw=None,
            employment_type_raw=(
                None if full_time is None else ("Full-Time" if full_time else "Part-Time")
            ),
            remote_raw=None,
            raw=item,
            tenant_key=self.context.config.tenant.tenant_key,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host, company, board = self._parts(tenant)
        if cursor is None:
            skip = 0
            self._seen = set()
            self._total_count = None
        elif _CURSOR.fullmatch(cursor):
            skip = int(cursor)
            if skip == 0 or skip % PAGE_SIZE or skip > PAGE_SIZE * MAX_PAGES:
                raise ValueError("Invalid UltiPro pagination cursor")
        else:
            raise ValueError("Invalid UltiPro pagination cursor")
        await self._require_route(host, company, board)
        self._strip_client_credentials()
        response = await self.context.post(
            f"https://{host}/{company}/JobBoard/{board}/JobBoardView/LoadSearchResults",
            operation="ultipro.list",
            # Read-only semantics spec-documented, not live-verified
            # (U-D3 deferral): single-attempt, no automatic retry.
            post_read_only=False,
            follow_redirects=False,
            headers={
                "Content-Type": "application/json; charset=UTF-8",
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json",
            },
            json={
                "opportunitySearch": {
                    "Top": PAGE_SIZE,
                    "Skip": skip,
                    "QueryString": "",
                    "OrderBy": [
                        {
                            "Value": "postedDateDesc",
                            "PropertyName": "PostedDate",
                            "Ascending": False,
                        }
                    ],
                }
            },
        )
        if 300 <= response.status_code < 400:
            # Redirect-to-marketing/login is an invalid-tenant signal,
            # never an empty board (T1).
            raise ConnectorParseError("UltiPro search redirected: invalid tenant response")
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected an UltiPro JSON object")
        opportunities = data.get("opportunities")
        total = data.get("totalCount")
        if not isinstance(opportunities, list) or type(total) is not int or total < 0:
            raise ConnectorParseError("Missing UltiPro opportunities or totalCount")
        if total > PAGE_SIZE * MAX_PAGES:
            raise ConnectorParseError("UltiPro listing exceeds pagination bound")
        if self._total_count is None:
            self._total_count = total
        elif total != self._total_count:
            raise ConnectorParseError("UltiPro totalCount changed across pages")
        postings: list[UltiProPosting] = []
        for item in opportunities:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid UltiPro opportunity")
            posting = self._posting(item, host, company, board)
            if posting.external_id in self._seen:
                raise ConnectorParseError("Duplicate UltiPro opportunity Id")
            self._seen.add(posting.external_id)
            postings.append(posting)
        if len(self._seen) > total:
            raise ConnectorParseError("UltiPro opportunities overrun totalCount")
        is_last = len(self._seen) == total
        if not is_last and len(opportunities) < PAGE_SIZE:
            raise ConnectorParseError("UltiPro page exhausted before totalCount reconciled")
        return ListingPage(
            tuple(postings),
            next_cursor=None if is_last else str(skip + PAGE_SIZE),
            is_last=is_last,
            total_expected=total if is_last else None,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> UltiProPosting:
        host, company, board = self._parts(tenant)
        if (
            not isinstance(posting, UltiProPosting)
            or posting.tenant_key != tenant.tenant_key
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("UltiPro detail requires a posting belonging to this source")
        await self._require_route(host, company, board)
        response = await self.context.get(
            f"https://{host}/{company}/JobBoard/{board}"
            f"/OpportunityDetail?opportunityId={posting.external_id}",
            operation="ultipro.detail",
            public_read=True,
        )
        if 300 <= response.status_code < 400:
            raise ConnectorParseError("UltiPro detail redirected: invalid tenant response")
        response.raise_for_status()
        try:
            text = response.content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConnectorParseError("UltiPro detail page is not UTF-8 HTML") from exc
        marker_at = text.find(_DETAIL_MARKER)
        if marker_at < 0:
            # Closed jobs return 200 without the embedded object (INFERRED):
            # incomplete detail, never board incompleteness.
            raise ConnectorParseError("UltiPro detail page carries no embedded job object")
        try:
            detail, _ = json.JSONDecoder().raw_decode(text[marker_at + len(_DETAIL_MARKER) :])
        except (json.JSONDecodeError, RecursionError) as exc:
            raise ConnectorParseError("UltiPro embedded job object is not parseable") from exc
        if not isinstance(detail, dict):
            raise ConnectorParseError("UltiPro embedded job object is not an object")
        # Re-run the shared bounded parser over the extracted object so
        # depth/node caps bind the detail payload too (A21/A22 partial).
        parse_json_bounded(json.dumps(detail))
        detail_id = _text(detail.get("Id"))
        if detail_id is not None and detail_id.lower() != posting.external_id.lower():
            raise ConnectorParseError("UltiPro detail Id does not name this posting")
        description = detail.get("Description")
        if not isinstance(description, str) or not description.strip():
            raise ConnectorParseError("UltiPro detail carries no Description")
        location = _location(detail.get("Locations")) or posting.location_raw
        return replace(
            posting,
            description_html=description,
            location_raw=location,
            salary_raw=_salary(detail),
            updated_at_raw=_text(detail.get("UpdatedDate")),
            raw={**posting.raw, **detail},
        )
