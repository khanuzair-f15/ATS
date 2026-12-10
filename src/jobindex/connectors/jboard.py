"""Public JBoard boards: numbered jobs sitemaps + JobPosting JSON-LD detail.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/jboardio.md``; D5 prep
``BOARD_FAMILY_PREP.md`` §3.1): JBoard boards live on arbitrary
board hosts (sampled: employny.com — sitemap index listing
``sitemap-jobs-1.xml`` with 151 job URLs, detail 200 with JobPosting
JSON-LD). ``GET /sitemap.xml`` is an index whose locs include
``sitemap-jobs-{n}.xml`` shards; detail URLs are
``/jobs/{numeric_id}-{slug}``. The RSS route ``/rss/jobs`` exists
but is robots-disallowed on the sampled board and is never fetched
by this connector. The keyed ``app.jboard.io/api/jobs`` route is
board-owner Bearer-gated and is not used.

Completeness is FULL-conditional: a run is closure-eligible only
when every jobs sitemap was consumed and every enumerated job's
detail resolved. Enumeration is index-driven: the index must list
at least one ``sitemap-jobs-{n}.xml`` (absence is
``NotThisEngineError``, never an empty board); listed shards are
fetched in order and the next unlisted number is probed once — a
404 or empty shard terminates enumeration, a populated shard means
the index lagged and probing continues. ``list_page`` then fetches
details in cursor pages of 20 (the shared detail budget class) with
``total_expected`` set to the enumerated identity count, so any
shortfall or mid-walk churn records incomplete and closes nothing.
An index whose jobs shards are all empty is a valid empty board.
A detail 404 skips that job while ``total_expected`` keeps the
enumerated count (run incomplete, closes nothing); other detail
failures fail the run closed (ConnectorParseError).

Field honesty: ``external_id`` is the numeric URL id namespaced by
host. Remote is ``remote`` only for
``jobLocationType: TELECOMMUTE``, else ``None``. Salary is composed
only from structured ``baseSalary`` values. ``apply_url`` is the
external apply CTA href when present, else the job URL (JBoard
internal apply); JSON-LD ``url`` is never used as the apply URL.
``updated_at`` is the sitemap ``lastmod``.

DEP-C-16 v1 declaration: ``description_availability``
detail-required; ``description_format`` HTML (JSON-LD
``description``); ``detail_fetch_route``
``GET https://{host}/jobs/{id}-{slug}``; ``detail_budget_class``
detail-required, per-fetch accounting against the shared 20/run
budget (cursor pages of 20); ``rate_domain`` self-hosted board:
source + host domains (per-instance robots crawl-delay wins when
stricter — sampled board declares 1 s; platform aggregate domain
is a Track B surface); ``extraction_state_mapping`` JSON-LD fields
as above; ``description_languages`` not measured;
``description_stability`` JSON-LD description content hash,
re-fetch on new id or sitemap lastmod advance;
``permission_basis`` M23 — 0 classes acknowledged, derivation not
permitted; ``coverage_claim_basis`` FULL-conditional
index-enumeration proof, 1 tenant verified 2026-12-07, bounded
live verification per M10.

Robots: per-instance; the connector fails closed unless the
board's robots.txt allows the sitemap and job routes (404 = no
restrictions published). All routes are GET; no POST surface
exists. A22: parsing routes through the bounded streaming helpers
in ``parsing.py``; final A22 disposition remains Track F's Step 6
decision.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded, parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "jboardio"
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_SLUG = r"(?:[a-z0-9\-]|%[0-9A-Fa-f]{2})+"
_PATH = re.compile(rf"(?:/|/jobs/[1-9][0-9]*-{_SLUG}/?)?")
_JOB_PATH = re.compile(rf"/jobs/([1-9][0-9]*)-{_SLUG}/?")
_JOBS_SITEMAP = re.compile(r"/sitemap-jobs-([1-9][0-9]*)\.xml")
_PAGE_SIZE = 20
_MAX_SHARDS = 100
_MAX_JOBS = 50_000


class NotThisEngineError(ConnectorParseError):
    """The host does not run this board engine (never an empty board)."""


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def discover_board(url: str) -> Tenant:
    """Canonical identity for a JBoard board or job URL on any host."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported JBoard board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported JBoard board URL") from exc
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or not _valid_host(host)
        or not _PATH.fullmatch(parts.path)
    ):
        raise ValueError("Unsupported JBoard board URL")
    return Tenant(host, f"https://{host}/")


@dataclass(frozen=True, slots=True, kw_only=True)
class JBoardPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected JBoard text field")
    return value.strip() or None


def _localname(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child_text(element: Any, name: str) -> str | None:
    for child in element:
        if _localname(child.tag) == name:
            return (child.text or "").strip() or None
    return None


def _robots_allows(text: str, path: str) -> bool:
    """RFC 9309 longest-match evaluation for the ``*`` group."""
    best_len = -1
    allowed = True
    in_star_group = False
    seen_user_agent = False  # pre-group rules bind as * rules (ERR-D-2026-153)
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            seen_user_agent = True
            in_star_group = value == "*"
            continue
        if (not in_star_group and seen_user_agent) or key not in {"allow", "disallow"} or not value:
            continue
        pattern = value
        anchored = pattern.endswith("$")
        if anchored:
            pattern = pattern[:-1]
        regex = "^" + re.escape(pattern).replace(r"\*", ".*") + ("$" if anchored else "")
        if re.match(regex, path) and len(value) >= best_len:
            best_len = len(value)
            allowed = key == "allow"
    return allowed


def _find_jobposting(data: Any) -> dict[str, Any] | None:
    if isinstance(data, dict):
        types = data.get("@type")
        if types == "JobPosting" or (isinstance(types, list) and "JobPosting" in types):
            return data
        graph = data.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                found = _find_jobposting(item)
                if found is not None:
                    return found
    elif isinstance(data, list):
        for item in data:
            found = _find_jobposting(item)
            if found is not None:
                return found
    return None


def _jobposting_ld(root: Any) -> dict[str, Any] | None:
    for element in root.iter():
        if _localname(element.tag) != "script":
            continue
        if (element.get("type") or "").strip().lower() != "application/ld+json":
            continue
        text = "".join(element.itertext()).strip()
        if not text:
            continue
        try:
            data = parse_json_bounded(text)
        except ConnectorParseError:
            continue
        found = _find_jobposting(data)
        if found is not None:
            return found
    return None


def _apply_url(root: Any, host: str, job_url: str) -> str:
    for element in root.iter():
        if _localname(element.tag) != "a":
            continue
        href = (element.get("href") or "").strip()
        if not href:
            continue
        try:
            parts = urlsplit(href)
        except ValueError:
            continue
        if parts.scheme not in {"https", "http"} or not parts.hostname:
            continue
        if parts.hostname == host:
            continue
        label = "".join(element.itertext()).strip().lower()
        if "apply" in label or "apply" in parts.path.lower():
            return href
    return job_url


def _location_raw(ld: dict[str, Any]) -> str | None:
    location = ld.get("jobLocation")
    places = location if isinstance(location, list) else [location]
    rendered: list[str] = []
    for place in places:
        if not isinstance(place, dict):
            continue
        address = place.get("address")
        if isinstance(address, str) and address.strip():
            rendered.append(address.strip())
            continue
        if isinstance(address, dict):
            parts = [
                _text(address.get(key))
                for key in ("addressLocality", "addressRegion", "addressCountry")
            ]
            joined = ", ".join(part for part in parts if part)
            if joined:
                rendered.append(joined)
    if rendered:
        return "; ".join(rendered)
    requirements = ld.get("applicantLocationRequirements")
    if isinstance(requirements, dict):
        return _text(requirements.get("name"))
    if isinstance(requirements, list):
        names = [
            _text(item.get("name")) for item in requirements if isinstance(item, dict)
        ]
        joined = ", ".join(name for name in names if name)
        return joined or None
    return None


def _salary_raw(ld: dict[str, Any]) -> str | None:
    salary = ld.get("baseSalary")
    if not isinstance(salary, dict):
        return None
    value = salary.get("value")
    if isinstance(value, dict):
        low = value.get("minValue")
        high = value.get("maxValue")
        single = value.get("value")
        unit = _text(value.get("unitText"))
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        low = high = None
        single = value
        unit = None
    else:
        return None
    currency = _text(salary.get("currency"))

    def _num(item: object) -> str | None:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        return str(int(item)) if float(item).is_integer() else str(item)

    low_s, high_s, single_s = _num(low), _num(high), _num(single)
    if low_s and high_s:
        amount = f"{low_s}-{high_s}"
    elif single_s:
        amount = single_s
    elif low_s or high_s:
        amount = low_s or high_s or ""
    else:
        return None
    return " ".join(part for part in (amount, currency, unit) if part)


def _employment_raw(ld: dict[str, Any]) -> str | None:
    value = ld.get("employmentType")
    if isinstance(value, list):
        parts = [_text(item) for item in value]
        joined = ", ".join(part for part in parts if part)
        return joined or None
    return _text(value)


class JBoardConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._robots_checked = False

    def _host(self, tenant: Tenant) -> str:
        host = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or host != tenant.tenant_key
        ):
            raise ValueError("JBoard source and board do not match")
        return host

    async def _robots_gate(self, host: str) -> None:
        if self._robots_checked:
            return
        try:
            response = await self.context.get(
                f"https://{host}/robots.txt",
                operation="jboard.robots",
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                self._robots_checked = True
                return
            raise ConnectorParseError(
                "JBoard robots state unreadable: routes fail closed"
            ) from exc
        if response.status_code != 200:
            raise ConnectorParseError("JBoard robots state unreadable: routes fail closed")
        text = response.content.decode("utf-8", errors="replace")
        for path in ("/sitemap.xml", "/sitemap-jobs-1.xml", "/jobs/1-x"):
            if not _robots_allows(text, path):
                raise ConnectorParseError(f"JBoard route {path} is robots-disallowed")
        self._robots_checked = True

    def _parse_shard(
        self, content: bytes, host: str, found: dict[str, tuple[str, str | None]]
    ) -> int:
        root = parse_xml_bounded(content)
        if _localname(root.tag) != "urlset":
            raise ConnectorParseError("JBoard jobs sitemap is not a urlset")
        added = 0
        for entry in root:
            if _localname(entry.tag) != "url":
                continue
            loc = _child_text(entry, "loc")
            if not loc:
                continue
            parts = urlsplit(loc)
            match = _JOB_PATH.fullmatch(parts.path)
            if not match:
                continue
            if parts.scheme != "https" or parts.hostname != host:
                raise ConnectorParseError("JBoard sitemap job URL leaves the tenant host")
            job_id = match.group(1)
            if job_id in found:
                raise ConnectorParseError("Duplicate JBoard job id in sitemap")
            found[job_id] = (loc, _child_text(entry, "lastmod"))
            added += 1
            if len(found) > _MAX_JOBS:
                raise ConnectorParseError("JBoard sitemap exceeds job bound")
        return added

    async def _enumerate(self, host: str) -> dict[str, tuple[str, str | None]]:
        await self._robots_gate(host)
        try:
            response = await self.context.get(
                f"https://{host}/sitemap.xml",
                operation="jboard.sitemap_index",
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise NotThisEngineError("JBoard sitemap index absent") from exc
            raise
        root = parse_xml_bounded(response.content)
        if _localname(root.tag) != "sitemapindex":
            raise NotThisEngineError("JBoard sitemap is not an index")
        listed: list[int] = []
        for entry in root:
            if _localname(entry.tag) != "sitemap":
                continue
            loc = _child_text(entry, "loc")
            if not loc:
                continue
            parts = urlsplit(loc)
            match = _JOBS_SITEMAP.fullmatch(parts.path)
            if not match:
                continue
            if parts.scheme != "https" or parts.hostname != host:
                raise ConnectorParseError("JBoard sitemap index leaves the tenant host")
            listed.append(int(match.group(1)))
        if not listed:
            raise NotThisEngineError("JBoard index lists no jobs sitemap")
        found: dict[str, tuple[str, str | None]] = {}
        number = 1
        highest_listed = max(listed)
        while True:
            if number > _MAX_SHARDS:
                raise ConnectorParseError("JBoard jobs sitemap shards exceed bound")
            try:
                shard = await self.context.get(
                    f"https://{host}/sitemap-jobs-{number}.xml",
                    operation="jboard.sitemap_jobs",
                    )
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404 and number > highest_listed:
                    break  # terminating probe: no further shards
                raise ConnectorParseError(
                    "JBoard listed jobs sitemap could not be fetched"
                ) from exc
            added = self._parse_shard(shard.content, host, found)
            if added == 0 and number > highest_listed:
                break  # empty terminating shard beyond the index
            if added == 0 and not found:
                break  # empty jobs-1 with a valid index: valid empty board
            if added == 0:
                raise ConnectorParseError("JBoard listed jobs sitemap is empty")
            number += 1
        return found

    def _posting(
        self,
        root: Any,
        host: str,
        job_id: str,
        source_url: str,
        lastmod: str | None,
    ) -> JBoardPosting:
        ld = _jobposting_ld(root)
        if ld is None:
            raise ConnectorParseError("JBoard detail has no JobPosting JSON-LD")
        ld_url = _text(ld.get("url"))
        if ld_url:
            match = _JOB_PATH.fullmatch(urlsplit(ld_url).path)
            if match and match.group(1) != job_id:
                raise ConnectorParseError("JBoard detail does not match the sitemap job")
        title = _text(ld.get("title"))
        if not title:
            raise ConnectorParseError("Missing JBoard title")
        organization = ld.get("hiringOrganization")
        company = _text(organization.get("name")) if isinstance(organization, dict) else None
        description = ld.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid JBoard description")
        remote = "remote" if _text(ld.get("jobLocationType")) == "TELECOMMUTE" else None
        return JBoardPosting(
            external_id=job_id,
            title=title,
            source_url=source_url,
            apply_urls=(_apply_url(root, host, source_url),),
            description_html=description or "",
            location_raw=_location_raw(ld),
            salary_raw=_salary_raw(ld),
            posted_at_raw=_text(ld.get("datePosted")),
            updated_at_raw=lastmod,
            company_raw=company,
            employment_type_raw=_employment_raw(ld),
            remote_raw=remote,
            raw={"json_ld": ld},
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    async def _fetch_posting(
        self, host: str, job_id: str, source_url: str, lastmod: str | None
    ) -> JBoardPosting | None:
        try:
            response = await self.context.get(
                source_url, operation="jboard.detail"
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None  # expired job still in sitemap; run stays incomplete
            raise
        root = parse_html_bounded(response.content)
        return self._posting(root, host, job_id, source_url, lastmod)

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        offset = 0
        if cursor is not None:
            if not cursor.isdigit():
                raise ValueError("Invalid JBoard pagination cursor")
            offset = int(cursor)
        jobs = await self._enumerate(host)
        ordered = sorted(jobs, key=int)
        if offset > len(ordered):
            raise ValueError("Invalid JBoard pagination cursor")
        page_ids = ordered[offset : offset + _PAGE_SIZE]
        fetched = [
            await self._fetch_posting(host, job_id, *jobs[job_id]) for job_id in page_ids
        ]
        postings = tuple(posting for posting in fetched if posting is not None)
        next_offset = offset + len(page_ids)
        is_last = next_offset >= len(ordered)
        return ListingPage(
            postings,
            next_cursor=None if is_last else str(next_offset),
            is_last=is_last,
            total_expected=len(ordered),
            http_status=200,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> JBoardPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, JBoardPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("JBoard detail requires a post belonging to this source")
        match = _JOB_PATH.fullmatch(urlsplit(posting.source_url).path)
        if not match or match.group(1) != posting.external_id:
            raise ValueError("JBoard detail requires a post belonging to this source")
        fetched = await self._fetch_posting(
            host, posting.external_id, posting.source_url, posting.updated_at_raw
        )
        if fetched is None:
            raise ConnectorParseError("JBoard detail job no longer exists (404)")
        return fetched
