"""Public Jobiqo boards: sitemap-plus-pager dual-oracle + JobPosting JSON-LD detail.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/jobiqo.md``; D5 prep
``BOARD_FAMILY_PREP.md`` §3.3): Jobiqo boards live on arbitrary board
hosts (sampled: nursingtimesjobs.com — ``/jobs`` listing 200, detail
``/job/{slug}`` 200 with JobPosting JSON-LD, robots
``Crawl-delay: 10``). Enumeration is dual-route: sitemap job URLs
union the ``/jobs`` pager next-links walked to termination (max 200
pages, stop on a repeated URL set). The partner XML export feed is
module/partner-gated with an undiscoverable URL and is not a route.

Completeness is FULL-conditional on the dual oracle: a run is
closure-eligible only when the pager terminated cleanly, the
sitemap fetched OK, the two identity sets agree exactly, and every
enumerated job's detail resolved. Agreement is encoded through
``total_expected = |union| + |symmetric difference|`` so any
disagreement — including equal counts with different identities —
reconciles as incomplete in ingestion and closes nothing.
``list_page`` fetches details in cursor pages of 20 (the shared
detail budget class); at a 10 s crawl-delay the run budget binds
first and convergence spans runs, with mid-convergence churn kept
incomplete by the same arithmetic. The dual-oracle enumeration is
paid once per run (ERR-D-2026-144): pages slice one cached
generation pinned by a hash-carrying cursor, a new run enumerates
fresh, and a generation change mid-run fails closed instead of
composing pages across generations. A detail 404 skips that job while the dual-oracle
``total_expected`` keeps the run incomplete; other detail
failures fail the run closed (ConnectorParseError). ``/jobs`` with zero job links plus a
sitemap without job URLs is a valid empty board only with positive
engine evidence (``Powered by JOBIQO`` marker or Drupal
``/sites/all/`` assets on the listing page); otherwise the host is
not this engine (``NotThisEngineError``), never an empty board.

Field honesty: ``external_id`` is the URL slug namespaced by host.
``employmentType`` ``OTHER`` maps to ``None`` with the raw value
kept in ``raw``. Remote is ``remote`` only for
``jobLocationType: TELECOMMUTE``, else ``None``. Salary is composed
only from structured ``baseSalary`` values. ``validThrough`` is
kept in ``raw`` as an expiry hint; it never closes a job outside a
FULL run. ``apply_url`` is the external apply CTA href when
present, else the job URL. ``updated_at`` is the sitemap
``lastmod``.

DEP-C-16 v1 declaration: ``description_availability``
detail-required; ``description_format`` HTML (JSON-LD
``description``); ``detail_fetch_route``
``GET https://{host}/job/{slug}``; ``detail_budget_class``
detail-required, per-fetch accounting against the shared 20/run
budget (cursor pages of 20; at crawl-delay 10 the run budget binds
first); ``rate_domain`` self-hosted board: source + host domains,
per-instance robots crawl-delay is a hard floor where declared
(sampled board: 10 s; platform aggregate domain is a Track B
surface); ``extraction_state_mapping`` JSON-LD fields as above;
``description_languages`` not measured;
``description_stability`` JSON-LD description content hash,
re-fetch on new slug or sitemap lastmod advance;
``permission_basis`` M23 — 0 classes acknowledged, derivation not
permitted; ``coverage_claim_basis`` FULL-conditional dual-oracle
proof, 1 tenant verified 2026-12-07, bounded live verification per
M10 (crawl-delay variance across boards not measured).

Robots: per-instance; the connector fails closed unless the
board's robots.txt allows the sitemap, listing and job routes
(404 = no restrictions published). All routes are GET; no POST
surface exists. A22: parsing routes through the bounded streaming
helpers in ``parsing.py``; final A22 disposition remains Track F's
Step 6 decision.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded, parse_xml_bounded
from jobindex.connectors.sitemap_engine import (
    EnumerationCache,
    decode_page_cursor,
    encode_page_cursor,
)
from jobindex.db.enums import TransportClass

PLATFORM = "jobiqo"
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_SLUG = r"(?:[a-z0-9\-]|%[0-9A-Fa-f]{2})+"
_PATH = re.compile(rf"(?:/|/jobs/?|/job/{_SLUG}/?)?")
_JOB_PATH = re.compile(rf"/job/({_SLUG})/?")
_PAGE_SIZE = 20
_MAX_PAGES = 200
_MAX_SITEMAPS = 20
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
    """Canonical identity for a Jobiqo board or job URL on any host."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported Jobiqo board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Jobiqo board URL") from exc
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
        raise ValueError("Unsupported Jobiqo board URL")
    return Tenant(host, f"https://{host}/")


@dataclass(frozen=True, slots=True, kw_only=True)
class JobiqoPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Jobiqo text field")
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
        kept = [part for part in parts if part and part.upper() != "OTHER"]
        return ", ".join(kept) or None
    text = _text(value)
    if text is None or text.upper() == "OTHER":
        return None
    return text


class JobiqoConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._robots_checked = False
        # Per-run enumeration cache (ERR-D-2026-144): one dual-oracle
        # generation per run; cursor pages slice it instead of
        # re-walking sitemap+pager per page.
        self._enum_cache: EnumerationCache[tuple[dict[str, tuple[str, str | None]], int, str]] = (
            EnumerationCache()
        )

    def _host(self, tenant: Tenant) -> str:
        host = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or host != tenant.tenant_key
        ):
            raise ValueError("Jobiqo source and board do not match")
        return host

    async def _robots_gate(self, host: str) -> None:
        if self._robots_checked:
            return
        try:
            response = await self.context.get(
                f"https://{host}/robots.txt",
                operation="jobiqo.robots",
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                self._robots_checked = True
                return
            raise ConnectorParseError(
                "Jobiqo robots state unreadable: routes fail closed"
            ) from exc
        if response.status_code != 200:
            raise ConnectorParseError("Jobiqo robots state unreadable: routes fail closed")
        text = response.content.decode("utf-8", errors="replace")
        for path in ("/sitemap.xml", "/jobs", "/job/x"):
            if not _robots_allows(text, path):
                raise ConnectorParseError(f"Jobiqo route {path} is robots-disallowed")
        self._robots_checked = True

    async def _sitemap_jobs(self, host: str) -> dict[str, tuple[str, str | None]]:
        pending = [f"https://{host}/sitemap.xml"]
        found: dict[str, tuple[str, str | None]] = {}
        seen: set[str] = set()
        while pending:
            if len(seen) >= _MAX_SITEMAPS:
                raise ConnectorParseError("Jobiqo sitemap index exceeds bound")
            url = pending.pop()
            if url in seen:
                continue
            seen.add(url)
            try:
                response = await self.context.get(
                    url, operation="jobiqo.sitemap"
                )
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404 and url.endswith("/sitemap.xml"):
                    raise NotThisEngineError("Jobiqo sitemap absent") from exc
                raise
            root = parse_xml_bounded(response.content)
            kind = _localname(root.tag)
            if kind == "sitemapindex":
                for entry in root:
                    if _localname(entry.tag) != "sitemap":
                        continue
                    loc = _child_text(entry, "loc")
                    if not loc:
                        continue
                    parts = urlsplit(loc)
                    if parts.scheme != "https" or parts.hostname != host:
                        raise ConnectorParseError("Jobiqo sitemap index leaves the tenant host")
                    pending.append(loc)
                continue
            if kind != "urlset":
                raise NotThisEngineError("Jobiqo sitemap is not a urlset")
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
                    raise ConnectorParseError("Jobiqo sitemap job URL leaves the tenant host")
                slug = match.group(1)
                if slug in found:
                    raise ConnectorParseError("Duplicate Jobiqo job slug in sitemap")
                found[slug] = (loc, _child_text(entry, "lastmod"))
                if len(found) > _MAX_JOBS:
                    raise ConnectorParseError("Jobiqo sitemap exceeds job bound")
        return found

    def _page_links(self, root: Any, host: str) -> tuple[set[str], str | None]:
        """Job slugs and the pager next URL from one listing page."""
        slugs: set[str] = set()
        next_url: str | None = None
        for element in root.iter():
            name = _localname(element.tag)
            if name == "a":
                href = (element.get("href") or "").strip()
                if not href:
                    continue
                absolute = href if href.startswith("http") else f"https://{host}{href}"
                parts = urlsplit(absolute)
                if parts.hostname != host:
                    continue
                match = _JOB_PATH.fullmatch(parts.path)
                if match:
                    slugs.add(match.group(1))
                    continue
                rel = (element.get("rel") or "").lower()
                classes = (element.get("class") or "").lower()
                label = "".join(element.itertext()).strip().lower()
                if (
                    "next" in rel.split()
                    or "pager-next" in classes
                    or "next" in classes.split()
                    or label.startswith("next")
                ) and parts.path.rstrip("/") == "/jobs":
                    next_url = absolute
            elif name == "link":
                rel = (element.get("rel") or "").lower()
                href = (element.get("href") or "").strip()
                if "next" in rel.split() and href:
                    absolute = href if href.startswith("http") else f"https://{host}{href}"
                    if urlsplit(absolute).hostname == host:
                        next_url = absolute
        return slugs, next_url

    async def _pager_jobs(self, host: str) -> tuple[set[str], bool]:
        """Pager slug set and whether the engine fingerprint was seen."""
        slugs: set[str] = set()
        fingerprint = False
        url: str | None = f"https://{host}/jobs"
        seen_pages: set[str] = set()
        pages = 0
        while url is not None:
            if pages >= _MAX_PAGES:
                raise ConnectorParseError("Jobiqo pager exceeds page bound")
            if url in seen_pages:
                break  # repeated page URL: pager loop guard
            seen_pages.add(url)
            pages += 1
            response = await self.context.get(
                url, operation="jobiqo.listing"
            )
            body = response.content.decode("utf-8", errors="replace")
            if "powered by jobiqo" in body.lower() or "/sites/all/" in body:
                fingerprint = True
            root = parse_html_bounded(response.content)
            page_slugs, next_url = self._page_links(root, host)
            new = page_slugs - slugs
            slugs |= page_slugs
            if len(slugs) > _MAX_JOBS:
                raise ConnectorParseError("Jobiqo pager exceeds job bound")
            if not new and next_url is not None and next_url in seen_pages:
                break
            if not page_slugs:
                break  # empty page terminates the pager
            url = next_url
        return slugs, fingerprint

    async def _enumerate(
        self, host: str
    ) -> tuple[dict[str, tuple[str, str | None]], int, str]:
        """Union identity map, dual-oracle total, and generation hash.

        The hash pins the enumeration generation (slug + lastmod
        pairs): cursors minted against it can never slice a
        different generation, so pages from two generations cannot
        compose into a false FULL.
        """
        await self._robots_gate(host)
        sitemap = await self._sitemap_jobs(host)
        pager, fingerprint = await self._pager_jobs(host)
        if not sitemap and not pager and not fingerprint:
            raise NotThisEngineError("Jobiqo engine fingerprint absent")
        union = dict(sitemap)
        for slug in pager:
            union.setdefault(slug, (f"https://{host}/job/{slug}", None))
        disagreement = len(set(sitemap) ^ pager)
        digest = hashlib.sha256()
        for slug in sorted(union):
            digest.update(slug.encode("utf-8"))
            digest.update(b"\0")
            digest.update((union[slug][1] or "").encode("utf-8"))
            digest.update(b"\0")
        return union, len(union) + disagreement, digest.hexdigest()

    async def _enumeration(
        self, host: str, *, want_hash: str | None, new_run: bool
    ) -> tuple[dict[str, tuple[str, str | None]], int, str]:
        """The run's enumeration generation, from cache when valid.

        A new run (``cursor=None``) always enumerates fresh. A
        resumed page reuses the cached generation when its hash
        matches the cursor's; on a miss it re-enumerates and fails
        closed if the fresh generation differs from the cursor's —
        the run closes nothing and ingestion preserves the cursor.
        The cache never authorizes closures: ``total_expected``
        arithmetic is the enumeration's own, unchanged.
        """
        if not new_run:
            cached = self._enum_cache.get(host, want_hash)
            if cached is not None:
                return cached
        enumeration = await self._enumerate(host)
        if want_hash is not None and enumeration[2] != want_hash:
            raise ConnectorParseError(
                "Jobiqo enumeration changed mid-run; run incomplete"
            )
        self._enum_cache.put(host, enumeration[2], enumeration)
        return enumeration

    def _posting(
        self,
        root: Any,
        host: str,
        slug: str,
        source_url: str,
        lastmod: str | None,
    ) -> JobiqoPosting:
        ld = _jobposting_ld(root)
        if ld is None:
            raise ConnectorParseError("Jobiqo detail has no JobPosting JSON-LD")
        ld_url = _text(ld.get("url"))
        if ld_url:
            match = _JOB_PATH.fullmatch(urlsplit(ld_url).path)
            if match and match.group(1) != slug:
                raise ConnectorParseError("Jobiqo detail does not match the enumerated job")
        title = _text(ld.get("title"))
        if not title:
            raise ConnectorParseError("Missing Jobiqo title")
        organization = ld.get("hiringOrganization")
        company = _text(organization.get("name")) if isinstance(organization, dict) else None
        description = ld.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid Jobiqo description")
        remote = "remote" if _text(ld.get("jobLocationType")) == "TELECOMMUTE" else None
        return JobiqoPosting(
            external_id=slug,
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
        self, host: str, slug: str, source_url: str, lastmod: str | None
    ) -> JobiqoPosting | None:
        try:
            response = await self.context.get(
                source_url, operation="jobiqo.detail"
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None  # expired job still enumerated; run stays incomplete
            raise
        root = parse_html_bounded(response.content)
        return self._posting(root, host, slug, source_url, lastmod)

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        # Cursors pin (offset, generation hash) via the shared
        # sitemap-engine codec. A legacy bare-offset cursor (minted
        # before ERR-D-2026-144) carries no hash: it slices the
        # fresh enumeration at its offset, exactly the pre-cache
        # semantics, and the next cursor is hash-pinned.
        new_run = cursor is None
        want_hash: str | None = None
        if new_run:
            offset = 0
        elif cursor is not None and cursor.isdigit():
            offset = int(cursor)
        else:
            offset, want_hash = decode_page_cursor(cursor or "")
        jobs, total_expected, set_hash = await self._enumeration(
            host, want_hash=want_hash, new_run=new_run
        )
        ordered = sorted(jobs)
        if offset > len(ordered):
            raise ValueError("Invalid Jobiqo pagination cursor")
        page_slugs = ordered[offset : offset + _PAGE_SIZE]
        fetched = [
            await self._fetch_posting(host, slug, *jobs[slug]) for slug in page_slugs
        ]
        postings = tuple(posting for posting in fetched if posting is not None)
        next_offset = offset + len(page_slugs)
        is_last = next_offset >= len(ordered)
        return ListingPage(
            postings,
            next_cursor=None if is_last else encode_page_cursor(next_offset, set_hash),
            is_last=is_last,
            total_expected=total_expected,
            http_status=200,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> JobiqoPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, JobiqoPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(_SLUG, posting.external_id)
        ):
            raise ValueError("Jobiqo detail requires a post belonging to this source")
        match = _JOB_PATH.fullmatch(urlsplit(posting.source_url).path)
        if not match or match.group(1) != posting.external_id:
            raise ValueError("Jobiqo detail requires a post belonging to this source")
        fetched = await self._fetch_posting(
            host, posting.external_id, posting.source_url, posting.updated_at_raw
        )
        if fetched is None:
            raise ConnectorParseError("Jobiqo detail job no longer exists (404)")
        return fetched
