"""JOIN.com candidate GraphQL connector (undocumented; contract tests gate).

Protocol evidence (2026-12-07, ``specs/joincom.md`` + samples): the public
careers page itself reads listings from the unauthenticated candidate
endpoint ``POST https://join.com/candidate-api/graphql`` with operation
``publicJobs(input:{companyId, paginationPage:{page,pageSize}})``,
returning ``data.publicJobs{items, pageInfo{pageCount,rowCount}}``
(VERIFIED live: slug ``saxenhammer-co1`` → companyId 110109, rowCount 3).
The official v3 API is tenant-token only and is not used. The numeric
``companyId`` is not derivable from the slug: it is read from the company
page's embedded JSON, and the page's slug must match the requested slug
(join.com may serve another tenant's page for unknown slugs), so an
invalid slug is a parse failure, never an empty board.

Completeness is FULL by rowCount reconciliation: every returned row is
accounted for exactly once across pages (open posting, or skipped as a
null / non-ONLINE / closed row), pageCount and rowCount must stay
constant across pages, and the final page proves
``unique_open + skipped == rowCount == items_seen``. GraphQL ``errors``
(including partial ``data`` + ``errors``) is incomplete extraction and
closes nothing. Descriptions are not populated by the GraphQL selection,
so ``fetch_detail`` reads the job page's embedded JSON (operation
``join.detail``).

D8 probe corrections (measured live 2026-12-08, evidence
``remaining67-wave1b-2026-12-08/probe-join/PROBE_EVIDENCE.md``): the
input type is ``PublicJobsQueryInput!`` (``PublicJobsInput!`` is
rejected live); the company page carries JSON in
``script#island-page-data`` as ``pageData.company{id, domain, name}``
— there is no ``slug`` key, so tenant validation keys on
``company.domain == slug`` corroborated by the canonical link /
JSON-LD Organization URL; the job page's ``pageData.job`` carries
``description`` plus ``salaryAmountFrom``/``salaryAmountTo``/
``salaryFrequency``. GraphQL idParams are canonical (island idParams
can be stale and 301-redirect).

POST posture (WS-F review, binding): only the fixed ``query`` operation
below is ever sent; variables travel JSON-encoded in the request body,
never interpolated into the query document. The probe's deliberate
identical repeat returned a byte-identical body (read-only evidence
pass-grade). WS-F flip recorded by the coordinator 2026-12-08 after
Track B limiter-surface review and the confirmation re-probe: the
POST runs with ``post_read_only=True``; retries re-enter limiter
admission with a fresh reservation per attempt. No credentials ride
the POST:
client credential headers are stripped and the cookie jar cleared
before sending.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any

from lxml import html

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import check_tree_bounds, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "joincom"
GRAPHQL_URL = "https://join.com/candidate-api/graphql"
COMPANY_URL = "https://join.com/companies"
PAGE_SIZE = 100
# Runaway guard: at most 100k rows per board.
MAX_PAGES = 1000

# The one and only operation this connector sends. Contract tests pin the
# operation type (``query``) and the selected fields; variables are passed
# separately as JSON, never interpolated into this document.
QUERY = (
    # Input type renamed upstream: PublicJobsInput! is rejected live
    # (measured 2026-12-08, D8 Packet 3); PublicJobsQueryInput! is current.
    "query PublicJobs($input: PublicJobsQueryInput!) { "
    "publicJobs(input: $input) { "
    "items { id idParam title createdAt closedAt status workplaceType "
    "remoteType city { cityName countryName } country { name } } "
    "pageInfo { pageCount rowCount } } }"
)

_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_ID_PARAM = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
_CURSOR = re.compile(r"[1-9][0-9]*")
_BOARD = re.compile(
    rf"https://join\.com/companies/(?P<slug>{_SLUG_PATTERN})"
    rf"(?:/(?P<id_param>[A-Za-z0-9][A-Za-z0-9_-]{{0,127}}))?/?"
)


def discover_company(url: str) -> Tenant:
    """Canonical identity for supported JOIN company and job-page URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported JOIN company URL")
    slug = match["slug"]
    return Tenant(slug, f"{COMPANY_URL}/{slug}")


@dataclass(frozen=True, slots=True, kw_only=True)
class JoinPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected JOIN text field")
    return value.strip() or None


def _url_slug(value: object) -> str | None:
    """Tenant slug named by a JOIN company/job URL, else None."""
    if not isinstance(value, str):
        return None
    try:
        return discover_company(value).tenant_key
    except ValueError:
        return None


def _canonical_slug(content: bytes) -> str | None:
    """Slug named by the page's canonical link, else None."""
    try:
        tree = html.fromstring(content)
    except Exception:  # lxml raises several parse error types
        return None
    check_tree_bounds(tree)
    for link in tree.iter("link"):
        if "canonical" in (link.get("rel") or "").lower().split():
            return _url_slug(link.get("href"))
    return None


def _salary_raw(job: dict[str, Any]) -> str | None:
    """Measured salary mapping: salaryAmountFrom/To + salaryFrequency.

    Amounts were null on the probed job (2026-12-08), so the populated
    shape is pinned defensively: numeric, non-negative, from <= to;
    anything else is schema drift, never a guessed salary.
    """

    def amount(name: str) -> float | None:
        value = job.get(name)
        if value is None:
            return None
        if type(value) not in (int, float) or value < 0:
            raise ConnectorParseError(f"Invalid JOIN {name}")
        return float(value)

    low = amount("salaryAmountFrom")
    high = amount("salaryAmountTo")
    if low is None and high is None:
        return None
    if low is not None and high is not None and low > high:
        raise ConnectorParseError("Invalid JOIN salary range")
    frequency = _text(job.get("salaryFrequency"))

    def fmt(value: float) -> str:
        return str(int(value)) if value.is_integer() else str(value)

    if low is not None and high is not None and low != high:
        text = f"{fmt(low)}-{fmt(high)}"
    else:
        single = low if low is not None else high
        assert single is not None  # both-None returned above
        text = fmt(single)
    return f"{text} {frequency}" if frequency else text


def _embedded_dicts(content: bytes) -> list[dict[str, Any]]:
    """Every dict inside the page's JSON script blocks (bounded parse)."""
    try:
        tree = html.fromstring(content)
    except Exception as exc:  # lxml raises several parse error types
        raise ConnectorParseError("JOIN page is not parseable HTML") from exc
    check_tree_bounds(tree)
    dicts: list[dict[str, Any]] = []
    for script in tree.iter("script"):
        kind = (script.get("type") or "").lower()
        if "json" not in kind and script.get("id") != "__NEXT_DATA__":
            continue
        text = "".join(str(part) for part in script.itertext()).strip()
        if not text:
            continue
        value = parse_json_bounded(text)
        stack = [value]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                dicts.append(item)
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
    return dicts


class JoinConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._companies: dict[str, tuple[int, str | None]] = {}
        self._seen: set[str] = set()
        self._items_seen = 0
        self._skipped = 0
        self._row_count: int | None = None
        self._page_count: int | None = None

    def _slug(self, tenant: Tenant) -> str:
        slug = discover_company(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or slug != tenant.tenant_key
            or not _SLUG.fullmatch(slug)
        ):
            raise ValueError("JOIN source and company do not match")
        return slug

    async def _company(self, slug: str) -> tuple[int, str | None]:
        """Resolve + validate the numeric companyId for ``slug`` (cached).

        Measured live 2026-12-08 (D8 Packet 3): the company page's
        ``pageData.company`` carries ``domain == slug`` and no ``slug``
        key. Accept the company by domain (``slug`` kept as an alternate
        key), require exactly one candidate, and corroborate the slug
        against the page's canonical link or JSON-LD Organization URL.
        """
        cached = self._companies.get(slug)
        if cached is not None:
            return cached
        response = await self.context.get(
            f"{COMPANY_URL}/{slug}", operation="join.company", public_read=True
        )
        response.raise_for_status()
        dicts = _embedded_dicts(response.content)
        candidates: dict[int, str | None] = {}
        for node in dicts:
            if node.get("domain") != slug and node.get("slug") != slug:
                continue
            company_id = node.get("companyId", node.get("id"))
            if type(company_id) is int and company_id > 0:
                candidates[company_id] = _text(node.get("name"))
        corroborated = _canonical_slug(response.content) == slug or any(
            node.get("@type") == "Organization" and _url_slug(node.get("url")) == slug
            for node in dicts
        )
        if len(candidates) != 1 or not corroborated:
            # Unknown slug, another tenant's page, or drifted page shape:
            # never an empty board.
            raise ConnectorParseError("JOIN company page did not validate tenant slug")
        resolved = next(iter(candidates.items()))
        self._companies[slug] = resolved
        return resolved

    def _strip_client_credentials(self) -> None:
        """Public-read posture for the POST (WS-F: no credentials).

        ``context.post`` has no public-read mode, so drop every client
        header except User-Agent/Accept (secret injection, custom secret
        headers) and clear cookies a prior page fetch may have set. The
        context is per-source and this connector never needs credentials.
        """
        client = self.context.client
        for name in list(client.headers):
            if name.lower() not in {"user-agent", "accept"}:
                client.headers.pop(name, None)
        client.cookies.clear()

    def _posting(self, item: dict[str, Any], slug: str, company: str | None) -> JoinPosting:
        id_param = _text(item.get("idParam"))
        title = _text(item.get("title"))
        numeric_id = item.get("id")
        if (
            not id_param
            or not _ID_PARAM.fullmatch(id_param)
            or not title
            or type(numeric_id) is not int
        ):
            raise ConnectorParseError("Invalid JOIN idParam, id or title")
        city = item.get("city")
        country = item.get("country")
        if city is not None and not isinstance(city, dict):
            raise ConnectorParseError("Invalid JOIN city")
        if country is not None and not isinstance(country, dict):
            raise ConnectorParseError("Invalid JOIN country")
        city_name = _text(city.get("cityName")) if city else None
        country_name = (_text(country.get("name")) if country else None) or (
            _text(city.get("countryName")) if city else None
        )
        location = ", ".join(part for part in (city_name, country_name) if part) or None
        url = f"{COMPANY_URL}/{slug}/{id_param}"
        return JoinPosting(
            external_id=id_param,
            title=title,
            source_url=url,
            apply_urls=(url,),
            # GraphQL does not populate the description; fetch_detail
            # reads it from the job page (detail-required).
            description_html="",
            location_raw=location,
            posted_at_raw=_text(item.get("createdAt")),
            company_raw=company,
            remote_raw=_text(item.get("remoteType")) or _text(item.get("workplaceType")),
            raw=item,
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._slug(tenant)
        if cursor is None:
            page = 1
            self._seen = set()
            self._items_seen = 0
            self._skipped = 0
            self._row_count = None
            self._page_count = None
        elif _CURSOR.fullmatch(cursor):
            page = int(cursor)
            if page < 2 or page > MAX_PAGES:
                raise ValueError("Invalid JOIN pagination cursor")
        else:
            raise ValueError("Invalid JOIN pagination cursor")
        company_id, company = await self._company(slug)
        self._strip_client_credentials()
        response = await self.context.post(
            GRAPHQL_URL,
            operation="join.list",
            post_read_only=True,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            json={
                "query": QUERY,
                "variables": {
                    "input": {
                        "companyId": company_id,
                        "paginationPage": {"page": page, "pageSize": PAGE_SIZE},
                    }
                },
            },
        )
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a JOIN GraphQL JSON object")
        if data.get("errors"):
            # Includes partial data + errors: incomplete, closes nothing.
            raise ConnectorParseError("JOIN GraphQL response carries errors")
        payload = data.get("data")
        if not isinstance(payload, dict):
            raise ConnectorParseError("Missing JOIN GraphQL data")
        public_jobs = payload.get("publicJobs")
        if not isinstance(public_jobs, dict):
            raise ConnectorParseError("Missing JOIN publicJobs")
        items = public_jobs.get("items")
        page_info = public_jobs.get("pageInfo")
        if not isinstance(items, list) or not isinstance(page_info, dict):
            raise ConnectorParseError("Missing JOIN items or pageInfo")
        row_count = page_info.get("rowCount")
        page_count = page_info.get("pageCount")
        if (
            type(row_count) is not int
            or type(page_count) is not int
            or row_count < 0
            or page_count < 0
        ):
            raise ConnectorParseError("Invalid JOIN pageInfo counts")
        if page_count > MAX_PAGES or row_count > PAGE_SIZE * MAX_PAGES:
            raise ConnectorParseError("JOIN listing exceeds pagination bound")
        if self._row_count is None:
            self._row_count, self._page_count = row_count, page_count
        elif row_count != self._row_count or page_count != self._page_count:
            raise ConnectorParseError("JOIN pageInfo changed across pages")
        last_page = max(page_count, 1)
        if page > last_page:
            raise ConnectorParseError("JOIN page beyond pageCount")
        self._items_seen += len(items)
        if self._items_seen > row_count:
            raise ConnectorParseError("JOIN items overrun rowCount")
        postings: list[JoinPosting] = []
        for item in items:
            if item is None:
                self._skipped += 1
                continue
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid JOIN job item")
            status = item.get("status")
            closed_at = item.get("closedAt")
            if not isinstance(status, str) or (
                closed_at is not None and not isinstance(closed_at, str)
            ):
                raise ConnectorParseError("Invalid JOIN job status")
            if status != "ONLINE" or closed_at is not None:
                self._skipped += 1
                continue
            posting = self._posting(item, slug, company)
            if posting.external_id in self._seen:
                raise ConnectorParseError("Duplicate JOIN idParam across pages")
            self._seen.add(posting.external_id)
            postings.append(posting)
        is_last = page == last_page
        if is_last and (
            self._items_seen != row_count or len(self._seen) + self._skipped != row_count
        ):
            raise ConnectorParseError("JOIN rowCount did not reconcile")
        return ListingPage(
            tuple(postings),
            next_cursor=None if is_last else str(page + 1),
            is_last=is_last,
            total_expected=len(self._seen) if is_last else None,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> JoinPosting:
        slug = self._slug(tenant)
        if (
            not isinstance(posting, JoinPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _ID_PARAM.fullmatch(posting.external_id)
        ):
            raise ValueError("JOIN detail requires a posting belonging to this source")
        response = await self.context.get(
            f"{COMPANY_URL}/{slug}/{posting.external_id}",
            operation="join.detail",
            public_read=True,
        )
        response.raise_for_status()
        job: dict[str, Any] | None = None
        for node in _embedded_dicts(response.content):
            if node.get("idParam") != posting.external_id:
                continue
            listing_id = posting.raw.get("id")
            if listing_id is not None and node.get("id") is not None and node["id"] != listing_id:
                raise ConnectorParseError("JOIN detail id mismatch")
            job = node
            break
        if job is None:
            raise ConnectorParseError("JOIN detail page carries no matching job")
        description = job.get("descriptionHtml", job.get("description"))
        if not isinstance(description, str) or not description.strip():
            raise ConnectorParseError("JOIN detail page carries no description")
        return replace(
            posting,
            description_html=description,
            salary_raw=_salary_raw(job),
            raw={**posting.raw, **job},
        )
