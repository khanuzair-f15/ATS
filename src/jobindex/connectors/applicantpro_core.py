"""Shared ``/core/jobs/{domainId}`` engine for ApplicantPro and iSolvedHire.

Protocol evidence (discovery captures 2026-12-07, specs
``platform-api-discovery-2026-12-07/specs/applicantpro.md`` and
``isolvedhire.md``): both platforms run the same undocumented, unauthenticated
career-site JSON API. ``GET https://{tenant}.{domain}/core/jobs/{domainId}``
with the required ``getParams={}`` query returns one JSON object
``{"success", "message", "data": {"jobs": [...], "jobCount": N, ...}}``
enumerating the whole board in a single response; without ``getParams`` the
same URL answers 200 with an HTML PHP error, which the bounded JSON parser
rejects loudly. ``GET .../core/jobs/{domainId}/{jobId}/job-details`` returns
the per-job description HTML; the detail payload lacks the listing's
workplace/employment/salary fields, so detail merges into the listing
posting. The numeric ``domainId`` is resolved per tenant from the board page
(``courierCurrentRouteData.domain_id`` in the captured HTML; the spec's
``componentData.domainId`` shape is accepted as a fallback and must agree
when both appear). The page-embedded client ``api_key`` is never read.

Completeness is FULL only when the count oracle reconciles in code:
``success`` true, distinct job ids, and ``len(jobs) == jobCount``.
ApplicantPro additionally cross-checks the tenant sitemap on every run
(every sitemap job id must be in the listing or detail-confirmed removed);
iSolvedHire fetches its tenant sitemap only as the shortfall fallback. When
``len(jobs) < jobCount`` both platforms fall back to sitemap enumeration plus
per-job details and require the reconciled count to equal ``jobCount``.
Any mismatch, drift, or transport failure raises, so an incomplete listing
can never close jobs. A legitimately empty board requires ``jobCount == 0``
with a well-formed empty list and a board page that resolves the tenant;
an unknown tenant (board 404, redirect, or missing domainId) is an error,
never an empty board.

The endpoints are undocumented, so every consumed field is pinned by the
schema-drift contract in the platform test suites: a missing, renamed, or
re-typed consumed field raises :class:`ConnectorParseError`, never a silent
null. Fields the connector does not consume stay verbatim in ``raw`` only.
``orgTitle``/``parentTitle`` are upstream org-unit labels (e.g.
``"Development : Software Architecture"``), not the employer name, so
``company_raw`` stays ``None`` and the labels remain in ``raw``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded, parse_xml_bounded
from jobindex.db.enums import TransportClass

_SUBDOMAIN_PATTERN = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_RESERVED = {"api", "app", "feeds", "mail", "support", "www"}
_JOB_PATH = re.compile(r"/jobs/(?P<job>[0-9]{1,12})(?:\.html)?")
_ISO3 = re.compile(r"[A-Z]{3}")
_DIGITS = re.compile(r"[0-9]{1,10}")
_MAX_OBJECT_CHARS = 2_000_000


@dataclass(frozen=True, slots=True)
class PlatformSpec:
    """One parameterization of the shared core; acceptance stays per platform."""

    platform_key: str
    label: str
    domain: str
    sitemap_path: str
    sitemap_cross_check: bool


def _board_pattern(spec: PlatformSpec) -> re.Pattern[str]:
    return re.compile(
        rf"https://(?P<sub>{_SUBDOMAIN_PATTERN})\.{re.escape(spec.domain)}"
        r"(?:/jobs(?:/[0-9]{1,12}(?:\.html)?)?)?/?"
    )


def discover_tenant_for(spec: PlatformSpec, url: str) -> Tenant:
    """Canonical identity for supported hosted board and job-post URLs."""
    match = _board_pattern(spec).fullmatch(url)
    if not match or match["sub"].casefold() in _RESERVED:
        raise ValueError(f"Unsupported {spec.label} board URL")
    sub = match["sub"].casefold()
    return Tenant(sub, f"https://{sub}.{spec.domain}/jobs/")


@dataclass(frozen=True, slots=True, kw_only=True)
class CorePosting(RawPosting):
    platform_key: str
    tenant_key: str
    source_id: str
    domain_id: int


def _balanced_object(text: str, start: int, label: str) -> str:
    """Return the brace-balanced object starting at ``text[start] == '{'``."""
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, min(len(text), start + _MAX_OBJECT_CHARS)):
        ch = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    raise ConnectorParseError(f"Unbalanced {label} board-page object")


def _domain_id_value(value: object, label: str) -> int:
    if type(value) is int:
        number = value
    elif isinstance(value, str) and _DIGITS.fullmatch(value.strip()):
        number = int(value.strip())
    else:
        raise ConnectorParseError(f"Invalid {label} domainId")
    if not 0 < number < 10_000_000_000:
        raise ConnectorParseError(f"Invalid {label} domainId")
    return number


def parse_domain_id(content: bytes, label: str) -> int:
    """Resolve ``domainId`` from a board page; never reads any ``api_key``."""
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ConnectorParseError(f"{label} board page is not UTF-8") from exc
    found: list[int] = []
    marker = text.find("courierCurrentRouteData")
    if marker >= 0:
        brace = text.find("{", marker)
        if brace < 0:
            raise ConnectorParseError(f"Missing {label} route data")
        route = parse_json_bounded(_balanced_object(text, brace, label))
        if not isinstance(route, dict) or "domain_id" not in route:
            raise ConnectorParseError(f"Missing {label} domain_id")
        found.append(_domain_id_value(route["domain_id"], label))
    component = re.search(r"componentData\s*:\s*\{", text)
    if component is not None:
        block = _balanced_object(text, component.end() - 1, label)
        inner = re.search(r"\bdomainId\s*:\s*([0-9]{1,10})\b", block)
        if inner is None:
            raise ConnectorParseError(f"Missing {label} componentData domainId")
        found.append(_domain_id_value(inner.group(1), label))
    if not found:
        raise ConnectorParseError(f"No {label} domainId on board page")
    if len(set(found)) != 1:
        raise ConnectorParseError(f"Conflicting {label} domainId values")
    return found[0]


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _loc_text(element: Any) -> str:
    return "".join(part for part in element.itertext() if isinstance(part, str)).strip()


def parse_sitemap(content: bytes, spec: PlatformSpec, tenant_key: str) -> dict[int, str | None]:
    """Tenant sitemap job ids with their raw ``lastmod`` text (change signal)."""
    root = parse_xml_bounded(content)
    if _local(root.tag) != "urlset":
        raise ConnectorParseError(f"Expected a {spec.label} sitemap urlset")
    jobs: dict[int, str | None] = {}
    for url in root.iter():
        if _local(url.tag) != "url":
            continue
        loc: str | None = None
        lastmod: str | None = None
        for child in url:
            if _local(child.tag) == "loc":
                loc = _loc_text(child)
            elif _local(child.tag) == "lastmod":
                lastmod = _loc_text(child) or None
        if loc is None:
            raise ConnectorParseError(f"Missing {spec.label} sitemap loc")
        try:
            parts = urlsplit(loc)
            port = parts.port
        except ValueError as exc:
            raise ConnectorParseError(f"Invalid {spec.label} sitemap loc") from exc
        if (
            parts.scheme != "https"
            or parts.hostname != f"{tenant_key}.{spec.domain}"
            or port is not None
            or parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
        ):
            raise ConnectorParseError(f"Invalid {spec.label} sitemap loc")
        if parts.path in {"/", "/jobs", "/jobs/"}:
            continue
        match = _JOB_PATH.fullmatch(parts.path)
        if not match:
            raise ConnectorParseError(f"Invalid {spec.label} sitemap job path")
        job_id = int(match["job"])
        if job_id in jobs:
            raise ConnectorParseError(f"Duplicate {spec.label} sitemap job id")
        jobs[job_id] = lastmod
    return jobs


def parse_feeds_index(content: bytes, spec: PlatformSpec) -> tuple[tuple[str, str], ...]:
    """Platform feeds sitemap index: (tenant, tenant-sitemap URL) pairs."""
    root = parse_xml_bounded(content)
    if _local(root.tag) != "sitemapindex":
        raise ConnectorParseError(f"Expected a {spec.label} feeds sitemap index")
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for sitemap in root.iter():
        if _local(sitemap.tag) != "sitemap":
            continue
        loc = next((_loc_text(c) for c in sitemap if _local(c.tag) == "loc"), None)
        if loc is None:
            raise ConnectorParseError(f"Missing {spec.label} feeds loc")
        match = re.fullmatch(
            rf"https://(?P<sub>{_SUBDOMAIN_PATTERN})\.{re.escape(spec.domain)}/job_site_map\.xml",
            loc,
        )
        if not match or match["sub"].casefold() in _RESERVED:
            raise ConnectorParseError(f"Invalid {spec.label} feeds loc")
        sub = match["sub"].casefold()
        if sub in seen:
            raise ConnectorParseError(f"Duplicate {spec.label} feeds tenant")
        seen.add(sub)
        pairs.append((sub, f"https://{sub}.{spec.domain}/job_site_map.xml"))
    return tuple(pairs)


def _require(job: dict[str, Any], key: str, label: str) -> Any:
    if key not in job:
        raise ConnectorParseError(f"Missing {label} field {key}")
    return job[key]


def _str_field(job: dict[str, Any], key: str, label: str) -> str:
    value = _require(job, key, label)
    if not isinstance(value, str):
        raise ConnectorParseError(f"Invalid {label} field {key}")
    return value


def _opt_str_field(job: dict[str, Any], key: str, label: str) -> str | None:
    value = _require(job, key, label)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError(f"Invalid {label} field {key}")
    return value.strip() or None


def _int_field(job: dict[str, Any], key: str, label: str) -> int:
    value = _require(job, key, label)
    if type(value) is not int:
        raise ConnectorParseError(f"Invalid {label} field {key}")
    return value


def _salary_field(job: dict[str, Any], key: str, label: str) -> str | None:
    value = _require(job, key, label)
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    if type(value) is int:
        return str(value)
    if type(value) is float:
        return str(value)
    raise ConnectorParseError(f"Invalid {label} field {key}")


def _salary_raw(job: dict[str, Any], label: str) -> str | None:
    low = _salary_field(job, "minSalary", label)
    high = _salary_field(job, "maxSalary", label)
    pay_type = _opt_str_field(job, "payType", label)
    frame = _opt_str_field(job, "payTypeFrame", label)
    details = _str_field(job, "payDetails", label).strip() or None
    rate = _salary_field(job, "payRate", label)
    suffix = " ".join(part for part in (pay_type, frame) if part)
    if low or high:
        core = f"{low} - {high}" if low and high and low != high else (low or high)
        return f"{core} {suffix}".strip()
    if details:
        return details
    if rate:
        return f"{rate} {suffix}".strip()
    return None


def _job_url(value: object, spec: PlatformSpec, tenant_key: str, job_id: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConnectorParseError(f"Missing {spec.label} jobUrl")
    url = value.strip()
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ConnectorParseError(f"Invalid {spec.label} jobUrl") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != f"{tenant_key}.{spec.domain}"
        or port is not None
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or parts.path != f"/jobs/{job_id}"
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError(f"Invalid {spec.label} jobUrl")
    return url


def _envelope(content: bytes, label: str) -> dict[str, Any]:
    data = parse_json_bounded(content)
    if not isinstance(data, dict):
        raise ConnectorParseError(f"Expected a {label} JSON object")
    success = _require(data, "success", label)
    if type(success) is not bool or not success:
        raise ConnectorParseError(f"{label} core payload did not succeed")
    if not isinstance(_require(data, "message", label), str):
        raise ConnectorParseError(f"Invalid {label} field message")
    payload = _require(data, "data", label)
    if not isinstance(payload, dict):
        raise ConnectorParseError(f"Invalid {label} field data")
    return payload


class CoreConnector:
    """One ``/core/jobs/{domainId}`` connector; subclasses bind a spec."""

    platform_key: str
    spec: PlatformSpec
    posting_cls: type[CorePosting]
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._domain_id: int | None = None
        self._board_proven = False

    def _tenant_key(self, tenant: Tenant) -> str:
        key = discover_tenant_for(self.spec, tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != self.spec.platform_key
            or not config.source_id
            or tenant != config.tenant
            or key != tenant.tenant_key
        ):
            raise ValueError(f"{self.spec.label} source and board do not match")
        return key

    def _config_domain_id(self, tenant: Tenant) -> int | None:
        value = tenant.config.get("domain_id")
        if value is None:
            return None
        if type(value) is int and 0 < value < 10_000_000_000:
            return value
        if isinstance(value, str) and _DIGITS.fullmatch(value.strip()):
            return int(value.strip())
        raise ValueError(f"Invalid {self.spec.label} tenant domain_id config")

    async def _resolve_domain_id(self, tenant: Tenant, *, force_board: bool = False) -> int:
        if self._domain_id is not None and not force_board:
            return self._domain_id
        cached = self._config_domain_id(tenant)
        if cached is not None and not force_board:
            self._domain_id = cached
            return cached
        response = await self.context.get(
            tenant.entry_url, operation=f"{self.spec.platform_key}.board", public_read=True
        )
        response.raise_for_status()
        if response.status_code != 200:
            raise ConnectorParseError(f"{self.spec.label} tenant board did not resolve")
        self._domain_id = parse_domain_id(response.content, self.spec.label)
        self._board_proven = True
        return self._domain_id

    def _posting(self, job: dict[str, Any], tenant_key: str, domain_id: int) -> CorePosting:
        label = self.spec.label
        job_id = _int_field(job, "id", label)
        if not 0 < job_id < 10**12:
            raise ConnectorParseError(f"Invalid {label} field id")
        title = _str_field(job, "title", label).strip()
        if not title:
            raise ConnectorParseError(f"Invalid {label} field title")
        if _str_field(job, "subdomain", label).casefold() != tenant_key:
            raise ConnectorParseError(f"{label} job subdomain does not match tenant")
        if _int_field(job, "siteId", label) != domain_id:
            raise ConnectorParseError(f"{label} job siteId does not match domainId")
        if _str_field(job, "domainName", label) != self.spec.domain:
            raise ConnectorParseError(f"{label} job domainName does not match platform")
        city = _str_field(job, "city", label).strip()
        state = _opt_str_field(job, "stateName", label)
        iso3 = _str_field(job, "iso3", label).strip()
        if iso3 and not _ISO3.fullmatch(iso3):
            raise ConnectorParseError(f"Invalid {label} field iso3")
        _opt_str_field(job, "orgTitle", label)
        _opt_str_field(job, "parentTitle", label)
        location = _str_field(job, "jobLocation", label).strip() or None
        if location is None:
            composed = ", ".join(part for part in (city, state, iso3) if part)
            location = composed or None
        url = _job_url(_require(job, "jobUrl", label), self.spec, tenant_key, job_id)
        return self.posting_cls(
            platform_key=self.spec.platform_key,
            external_id=str(job_id),
            title=title,
            source_url=url,
            apply_urls=(url,),
            description_html="",
            location_raw=location,
            salary_raw=_salary_raw(job, label),
            posted_at_raw=_str_field(job, "startDateRef", label).strip() or None,
            company_raw=None,
            employment_type_raw=_str_field(job, "employmentType", label).strip() or None,
            remote_raw=_str_field(job, "workplaceType", label).strip() or None,
            raw=job,
            tenant_key=tenant_key,
            source_id=self.context.config.source_id,
            domain_id=domain_id,
        )

    async def _fetch_listing(
        self, tenant_key: str, domain_id: int
    ) -> tuple[list[CorePosting], int, int]:
        url = f"https://{tenant_key}.{self.spec.domain}/core/jobs/{domain_id}?getParams=%7B%7D"
        response = await self.context.get(
            url, operation=f"{self.spec.platform_key}.list", public_read=True
        )
        response.raise_for_status()
        if response.status_code != 200:
            raise ConnectorParseError(f"{self.spec.label} listing did not resolve")
        payload = _envelope(response.content, self.spec.label)
        jobs = _require(payload, "jobs", self.spec.label)
        if not isinstance(jobs, list):
            raise ConnectorParseError(f"Invalid {self.spec.label} field jobs")
        job_count = _int_field(payload, "jobCount", self.spec.label)
        if job_count < 0:
            raise ConnectorParseError(f"Invalid {self.spec.label} field jobCount")
        postings: list[CorePosting] = []
        seen: set[str] = set()
        for job in jobs:
            if not isinstance(job, dict):
                raise ConnectorParseError(f"Invalid {self.spec.label} job")
            posting = self._posting(job, tenant_key, domain_id)
            if posting.external_id in seen:
                raise ConnectorParseError(f"Duplicate {self.spec.label} job id")
            seen.add(posting.external_id)
            postings.append(posting)
        if len(postings) > job_count:
            raise ConnectorParseError(f"{self.spec.label} listing exceeds jobCount")
        return postings, job_count, response.status_code

    async def _listing_with_resolution(
        self, tenant: Tenant, tenant_key: str
    ) -> tuple[list[CorePosting], int, int, int]:
        domain_id = await self._resolve_domain_id(tenant)
        try:
            postings, job_count, status = await self._fetch_listing(tenant_key, domain_id)
        except (ConnectorParseError, httpx.HTTPStatusError) as exc:
            # Re-resolve once when a stale cached domainId is the plausible
            # cause (drift/parse failure, or the domain is gone); transient
            # and rate-limit failures re-raise without a board fetch.
            stale = isinstance(exc, ConnectorParseError) or exc.response.status_code in (
                404,
                410,
            )
            if self._board_proven or not stale:
                raise
            fresh = await self._resolve_domain_id(tenant, force_board=True)
            if fresh == domain_id:
                raise
            domain_id = fresh
            postings, job_count, status = await self._fetch_listing(tenant_key, domain_id)
        if job_count == 0 and not self._board_proven:
            fresh = await self._resolve_domain_id(tenant, force_board=True)
            if fresh != domain_id:
                domain_id = fresh
                postings, job_count, status = await self._fetch_listing(tenant_key, domain_id)
        return postings, job_count, status, domain_id

    async def _fetch_sitemap(self, tenant_key: str) -> dict[int, str | None]:
        response = await self.context.get(
            f"https://{tenant_key}.{self.spec.domain}{self.spec.sitemap_path}",
            operation=f"{self.spec.platform_key}.sitemap",
            public_read=True,
        )
        response.raise_for_status()
        if response.status_code != 200:
            raise ConnectorParseError(f"{self.spec.label} sitemap did not resolve")
        return parse_sitemap(response.content, self.spec, tenant_key)

    async def _fetch_detail_data(
        self, tenant_key: str, domain_id: int, job_id: int
    ) -> dict[str, Any]:
        url = f"https://{tenant_key}.{self.spec.domain}/core/jobs/{domain_id}/{job_id}/job-details"
        response = await self.context.get(
            url, operation=f"{self.spec.platform_key}.detail", public_read=True
        )
        response.raise_for_status()
        if response.status_code != 200:
            raise ConnectorParseError(f"{self.spec.label} detail did not resolve")
        data = _envelope(response.content, self.spec.label)
        label = self.spec.label
        if _int_field(data, "id", label) != job_id:
            raise ConnectorParseError(f"{label} detail ID mismatch")
        if not _str_field(data, "title", label).strip():
            raise ConnectorParseError(f"Invalid {label} detail title")
        _str_field(data, "city", label)
        _opt_str_field(data, "benefits", label)
        _str_field(data, "description", label)
        return data

    async def _probe_detail(self, tenant_key: str, domain_id: int, job_id: int) -> bool:
        """True when the job exists, False when detail confirms it removed."""
        try:
            await self._fetch_detail_data(tenant_key, domain_id, job_id)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return False
            raise
        return True

    def _detail_posting(self, data: dict[str, Any], tenant_key: str, domain_id: int) -> CorePosting:
        job_id = _int_field(data, "id", self.spec.label)
        url = f"https://{tenant_key}.{self.spec.domain}/jobs/{job_id}"
        return self.posting_cls(
            platform_key=self.spec.platform_key,
            external_id=str(job_id),
            title=_str_field(data, "title", self.spec.label).strip(),
            source_url=url,
            apply_urls=(url,),
            description_html=_description_html(data, self.spec.label),
            location_raw=_str_field(data, "city", self.spec.label).strip() or None,
            raw=data,
            tenant_key=tenant_key,
            source_id=self.context.config.source_id,
            domain_id=domain_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        tenant_key = self._tenant_key(tenant)
        if cursor is not None:
            raise ValueError(f"{self.spec.label} listings have no cursor")
        postings, job_count, status, domain_id = await self._listing_with_resolution(
            tenant, tenant_key
        )
        if len(postings) == job_count:
            if self.spec.sitemap_cross_check:
                sitemap = await self._fetch_sitemap(tenant_key)
                listed = {int(p.external_id) for p in postings}
                for extra in sorted(set(sitemap) - listed):
                    if await self._probe_detail(tenant_key, domain_id, extra):
                        raise ConnectorParseError(
                            f"{self.spec.label} sitemap job absent from listing"
                        )
            return ListingPage(
                tuple(postings), is_last=True, total_expected=job_count, http_status=status
            )
        sitemap = await self._fetch_sitemap(tenant_key)
        listed = {int(p.external_id) for p in postings}
        merged = list(postings)
        for candidate in sorted(set(sitemap) - listed):
            try:
                data = await self._fetch_detail_data(tenant_key, domain_id, candidate)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    continue
                raise
            merged.append(self._detail_posting(data, tenant_key, domain_id))
        if len(merged) != job_count:
            raise ConnectorParseError(
                f"{self.spec.label} sitemap fallback did not reconcile with jobCount"
            )
        return ListingPage(
            tuple(merged), is_last=True, total_expected=job_count, http_status=status
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> CorePosting:
        tenant_key = self._tenant_key(tenant)
        if (
            not isinstance(posting, self.posting_cls)
            or posting.tenant_key != tenant_key
            or posting.source_id != self.context.config.source_id
            or posting.platform_key != self.spec.platform_key
        ):
            raise ValueError(f"{self.spec.label} detail requires a post from this source")
        domain_id = await self._resolve_domain_id(tenant)
        if posting.domain_id != domain_id:
            raise ValueError(f"{self.spec.label} detail domainId does not match source")
        data = await self._fetch_detail_data(tenant_key, domain_id, int(posting.external_id))
        city = _str_field(data, "city", self.spec.label).strip()
        return replace(
            posting,
            description_html=_description_html(data, self.spec.label),
            location_raw=posting.location_raw or (city or None),
        )


def _description_html(data: dict[str, Any], label: str) -> str:
    description = _str_field(data, "description", label)
    benefits = _opt_str_field(data, "benefits", label)
    if benefits:
        return f"{description}\n{benefits}" if description else benefits
    return description


__all__ = [
    "CoreConnector",
    "CorePosting",
    "PlatformSpec",
    "discover_tenant_for",
    "parse_domain_id",
    "parse_feeds_index",
    "parse_sitemap",
]
