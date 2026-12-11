"""Public Zoho Recruit careers JSON. Network access is restricted to the tenant host.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/zohorecruit.md``): the keyless
public endpoint ``GET https://{company}.zohorecruit.com/recruit/v2/public/Job_Openings?pagename={pagename}``
answers one JSON object ``{"code": "success", "data": [...], "info":
{"page_name": ..., "fields": [...], "facets": [...]}}`` carrying the whole
board in a single response (52 jobs, 145,023 bytes for the verified
sociowash/Careers tenant; no paging params are allowed — extras are
rejected). The detail ``GET .../Job_Openings/{id}?pagename={pagename}``
answers ``data[0]`` adding ``$appy_url`` (sic) and ``Zip_Code``. The
tenant key is two-part: subdomain plus the career-site ``pagename``,
which is not guessable and is derived from the careers URL
``/jobs/{pagename}/...``; the listing's ``info.page_name`` echo must
match it exactly.

DOCUMENTED gate (U-D3, decided 2026-12-08): the tenant ``robots.txt``
disallows the JSON path (``Disallow: /`` with an Allow list covering
``/jobs/*`` only), so live verification is deferred and this connector
ships implemented + fixture-verified with DOCUMENTED status. The route
is fail-closed in code: before any JSON fetch the connector reads the
tenant ``robots.txt`` and refuses the JSON path when robots disallows
it, unless the tenant config carries the recorded coordinator approval
``robots_route_approval="u-d3-json-route"`` (the U-D3 policy decision,
when taken). A robots 404 means no restrictions are published; any
other robots failure also fails closed. Per-instance robots state is
additionally checked by the coordinator at live verification.

Completeness is WINDOWED and PARTIAL permanently: no total-count oracle
exists for this endpoint, so absence from one response must never close
a job and ``total_expected`` is never claimed. A well-formed empty
``data`` array whose ``info.page_name`` matches is a valid empty listing
page, but it is not closure evidence. Wrong-identifier discipline: a
``page_name`` mismatch, a non-``success`` envelope, or a malformed job
is an indeterminate/parse failure — never an empty board.

Field honesty: ``Job_Description`` is present in the verified tenant's
listing payload, but the field set varies by tenant layout, so the
connector is declared detail-required — ``fetch_detail`` supplies the
apply URL (``$appy_url`` verbatim) and ``Zip_Code`` and is the
description authority when the listing omits the body; every detail
fetch consumes the shared 20/run enrichment budget (per-fetch
accounting). ``remote_raw`` is set only from a true ``Remote_Job``
boolean; city text such as "Remote Job" is never inferred into a remote
class. ``Publish``/``Is_Locked`` semantics are not measured; postings
are carried as listed (WINDOWED listings close nothing, so inclusion
cannot close a job). Salary is carried verbatim in ``salary_raw`` only
when a ``Salary`` field is present; it is never parsed into structured
pay. Zoho publishes no rate limit for the public endpoint (OAuth API
credits apply to the keyed API; the Free-plan 5,000 credits/day figure
is an activation-time conditional cap, not a public-route limit);
``ConnectorContext`` classifies HTTP 429 and honours ``Retry-After``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, overload
from urllib.parse import quote, urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "zohorecruit"
_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_PAGENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_JOB_ID = re.compile(r"[0-9]{1,32}")
_BOARD = re.compile(
    rf"https://(?P<company>{_SLUG_PATTERN})\.zohorecruit\.com/jobs/"
    rf"(?P<pagename>[A-Za-z0-9][A-Za-z0-9_-]{{0,63}})"
    rf"(?:/(?P<job_id>[0-9]{{1,32}})/(?P<slug>[^/?#%]+))?/?"
)
_ROBOTS_APPROVAL = "u-d3-json-route"


def _robots_allows(text: str, path: str) -> bool:
    """RFC 9309 longest-match evaluation for the ``*`` group.

    The stdlib parser orphans rules after a blank line (the captured
    Zoho file ends ``Allow: /privacy-policy`` + blank + ``Disallow: /``),
    which would read a disallowed route as allowed; this evaluator
    collects every rule under a ``User-agent: *`` group regardless of
    blank lines and lets the longest matching pattern decide (Allow
    wins ties).
    """
    best_len = -1
    allowed = True
    in_star_group = False
    seen_user_agent = False  # pre-group rules bind as * rules (ERR-D-2026-153)
    group_has_rules = False
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field, _, value = line.partition(":")
        field = field.strip().lower()
        value = value.strip()
        if field == "user-agent":
            seen_user_agent = True
            if group_has_rules:
                in_star_group = value == "*"
                group_has_rules = False
            else:
                in_star_group = in_star_group or value == "*"
            continue
        if field not in {"allow", "disallow"} or not value:
            continue
        group_has_rules = True
        if not in_star_group and seen_user_agent:
            continue
        pattern = re.escape(value).replace(r"\*", ".*")
        if pattern.endswith(r"\$"):
            pattern = pattern[:-2] + "$"
        if re.match(pattern, path) and len(value) >= best_len:
            if len(value) > best_len or field == "allow":
                allowed = field == "allow"
            best_len = len(value)
    return allowed


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported hosted board and job-post URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Zoho Recruit board URL")
    company = match["company"]
    pagename = match["pagename"]
    return Tenant(
        company,
        f"https://{company}.zohorecruit.com/jobs/{pagename}",
        config={"pagename": pagename},
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class ZohoRecruitPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Zoho Recruit text field")
    return value.strip() or None


@overload
def _url(value: object, *, required: Literal[True]) -> str: ...


@overload
def _url(value: object, *, required: Literal[False]) -> str | None: ...


def _url(value: object, *, required: bool) -> str | None:
    url = _text(value)
    if not url:
        if required:
            raise ConnectorParseError("Missing Zoho Recruit job URL")
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Zoho Recruit job URL") from exc
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid Zoho Recruit job URL")
    return url


def _job_id(value: object) -> str:
    text = _text(value)
    if not text or not _JOB_ID.fullmatch(text):
        raise ConnectorParseError("Invalid Zoho Recruit job id")
    return text


def _location(job: dict[str, Any], *, detail: bool) -> str | None:
    parts = [_text(job.get(key)) for key in ("City", "State", "Country")]
    if detail:
        parts.append(_text(job.get("Zip_Code")))
    present = [part for part in parts if part]
    return ", ".join(present) or None


def _remote_raw(job: dict[str, Any]) -> str | None:
    value = job.get("Remote_Job")
    if value is None:
        return None
    if not isinstance(value, bool):
        raise ConnectorParseError("Invalid Zoho Recruit Remote_Job")
    # Only a true boolean proves remote; false/absent stays unknown,
    # never onsite.
    return "remote" if value else None


class ZohoRecruitConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.WINDOWED

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _identity(self, tenant: Tenant) -> tuple[str, str]:
        discovered = discover_tenant(tenant.entry_url)
        config = self.context.config
        pagename = tenant.config.get("pagename")
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered.tenant_key != tenant.tenant_key
            or not _SLUG.fullmatch(tenant.tenant_key)
            or not isinstance(pagename, str)
            or not _PAGENAME.fullmatch(pagename)
            or discovered.config.get("pagename") != pagename
        ):
            raise ValueError("Zoho Recruit source and tenant do not match")
        return tenant.tenant_key, pagename

    async def _robots_gate(self, tenant: Tenant, company: str, json_url: str) -> None:
        """Fail closed unless robots allows the JSON path (U-D3 gate)."""
        if tenant.config.get("robots_route_approval") == _ROBOTS_APPROVAL:
            return
        try:
            response = await self.context.get(
                f"https://{company}.zohorecruit.com/robots.txt",
                operation="zohorecruit.robots",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return  # No robots restrictions are published.
            raise ConnectorParseError(
                "Zoho Recruit robots state unreadable: JSON route fails closed"
            ) from exc
        if response.status_code != 200:
            raise ConnectorParseError(
                "Zoho Recruit robots state unreadable: JSON route fails closed"
            )
        text = response.content.decode("utf-8", errors="replace")
        if not _robots_allows(text, urlsplit(json_url).path):
            raise ConnectorParseError("Zoho Recruit JSON route is robots-disallowed (U-D3 gate)")

    def _posting(
        self, job: dict[str, Any], company: str, pagename: str, *, detail: bool
    ) -> ZohoRecruitPosting:
        job_id = _job_id(job.get("id"))
        title = _text(job.get("Posting_Title")) or _text(job.get("Job_Opening_Name"))
        if not title:
            raise ConnectorParseError("Missing Zoho Recruit job title")
        host = f"{company}.zohorecruit.com"
        jobs_url = f"https://{host}/jobs/{pagename}/{job_id}"
        source_url = _url(job.get("$url"), required=False) or jobs_url
        parts = urlsplit(source_url)
        if parts.hostname != host or not parts.path.startswith(f"/jobs/{pagename}/{job_id}"):
            raise ConnectorParseError("Zoho Recruit job URL does not name this posting")
        apply_url = _url(job.get("$appy_url"), required=False) if detail else None
        if apply_url is not None:
            apply_parts = urlsplit(apply_url)
            if apply_parts.hostname != host or not apply_parts.path.startswith(
                f"/jobs/{pagename}/{job_id}"
            ):
                raise ConnectorParseError("Zoho Recruit apply URL does not name this posting")
        description = _text(job.get("Job_Description"))
        if detail and not description:
            raise ConnectorParseError("Missing Zoho Recruit job description")
        return ZohoRecruitPosting(
            external_id=job_id,
            title=title,
            source_url=source_url,
            # Spec rule: prefer the detail $appy_url verbatim; otherwise
            # the job page URL is the apply route.
            apply_urls=(apply_url or source_url,),
            description_html=description or "",
            location_raw=_location(job, detail=detail),
            salary_raw=_text(job.get("Salary")),
            posted_at_raw=_text(job.get("Date_Opened")),
            company_raw=None,
            employment_type_raw=_text(job.get("Job_Type")),
            remote_raw=_remote_raw(job),
            raw=job,
            tenant_key=company,
            source_id=self.context.config.source_id,
        )

    def _envelope(self, content: bytes, pagename: str) -> list[Any]:
        data = parse_json_bounded(content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Zoho Recruit JSON object")
        if data.get("code") != "success":
            raise ConnectorParseError("Zoho Recruit envelope is not a success response")
        info = data.get("info")
        if not isinstance(info, dict):
            raise ConnectorParseError("Missing Zoho Recruit info envelope")
        # Wrong-identifier guard (T1): a page_name echo that does not
        # match the tenant's pagename is indeterminate, never empty.
        if info.get("page_name") != pagename:
            raise ConnectorParseError("Zoho Recruit page_name does not match tenant")
        jobs = data.get("data")
        if not isinstance(jobs, list):
            raise ConnectorParseError("Missing Zoho Recruit data list")
        return jobs

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        company, pagename = self._identity(tenant)
        if cursor is not None:
            raise ValueError("Zoho Recruit listings have no cursor")
        url = (
            f"https://{company}.zohorecruit.com/recruit/v2/public/Job_Openings"
            f"?pagename={quote(pagename, safe='')}"
        )
        await self._robots_gate(tenant, company, url)
        response = await self.context.get(
            url,
            operation="zohorecruit.list",
            public_read=True,
        )
        if 300 <= response.status_code < 400:
            raise ConnectorParseError("Zoho Recruit redirect: unexpected tenant response")
        response.raise_for_status()
        jobs = self._envelope(response.content, pagename)
        postings: dict[str, ZohoRecruitPosting] = {}
        for job in jobs:
            if not isinstance(job, dict):
                raise ConnectorParseError("Invalid Zoho Recruit job")
            posting = self._posting(job, company, pagename, detail=False)
            if posting.external_id in postings:
                raise ConnectorParseError("Duplicate Zoho Recruit job id")
            postings[posting.external_id] = posting
        return ListingPage(
            tuple(postings.values()),
            is_last=True,
            # No count oracle exists for this endpoint; WINDOWED listings
            # never claim a reconciled total (PARTIAL permanently).
            total_expected=None,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> ZohoRecruitPosting:
        company, pagename = self._identity(tenant)
        if (
            not isinstance(posting, ZohoRecruitPosting)
            or posting.tenant_key != company
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("Zoho Recruit detail requires a posting belonging to this source")
        url = (
            f"https://{company}.zohorecruit.com/recruit/v2/public/Job_Openings"
            f"/{posting.external_id}?pagename={quote(pagename, safe='')}"
        )
        await self._robots_gate(tenant, company, url)
        response = await self.context.get(
            url,
            operation="zohorecruit.detail",
            public_read=True,
        )
        if 300 <= response.status_code < 400:
            raise ConnectorParseError("Zoho Recruit redirect: unexpected tenant response")
        response.raise_for_status()
        jobs = self._envelope(response.content, pagename)
        if len(jobs) != 1 or not isinstance(jobs[0], dict):
            raise ConnectorParseError("Zoho Recruit detail must carry exactly one job")
        detail = self._posting(jobs[0], company, pagename, detail=True)
        if detail.external_id != posting.external_id:
            raise ConnectorParseError("Zoho Recruit detail does not name this posting")
        return detail
