"""Public HireBridge JSON job feed (Wave 2 Slice 2, JI-PROMPT-2026-12-09-02).

Protocol evidence (discovery 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/hirebridge.md``): every
employer career center publishes a keyless JSON feed at
``GET https://rss.hirebridge.com/{cid}.json`` (``.xml``/``.rss``
equivalents verified; the JSON variant is the one parser path) holding
the whole board with full descriptions inline (Sovos ``cid=6875``:
112 jobs, 3.69 MB). The HTML career center at
``recruit.hirebridge.com/v3/Jobs/list.aspx?cid={cid}`` is strictly
poorer (no dates, salary, or structured fields on detail pages), so
HireBridge is listing-inline with a zero detail budget. The feed
rebuilds ~daily; ``source.lastBuildDate`` is the generation stamp.

Tenant identity is the numeric ``cid`` resolved at onboarding from
employer careers links (no directory exists — never guessed at
runtime, W2-M5). Identity is pinned every run: every feed job URL
must carry ``cid`` == the tenant cid, and when onboarding recorded
``tenant.config["publisher"]`` the feed ``source.publisher`` must
match it (T1: a wrong cid can never parse as this tenant's board).

Completeness is a complete-snapshot proof with PARTIAL closures
(W2-M3/W2-M4): a run reconciles only when the feed is 200 +
well-formed + ``lastBuildDate`` present AND the HTML list's job-id
set is a subset of the feed id set (the feed is the authoritative
published set; HTML not-subset feed means feed staleness or parser drift →
incomplete, closes nothing). The subset proof is encoded through
``total_expected`` as ``|feed union html| + |html - feed|`` (the Dover
pattern), so any violation upserts but never closes. Closures lag
feed regeneration ≤24 h (**estimated** from the documented rebuild
cadence): a job absent from the feed has necessarily crossed a
rebuild boundary since it was last seen, and the HTML second source
confirms absence in the same run, so the W2-M4 gate holds without
run-to-run state. Same-generation re-polls see an identical set and
close nothing. A valid empty board is a 200 feed with
``lastBuildDate`` and zero jobs plus an HTML list with zero job
links (T2). Feed 404/403 with a live career center is a disabled
feed (eligibility state, U-D11: DOCUMENTED, never empty); a dead
career center is an invalid tenant.

Descriptions may embed full HTML documents; they are reduced to
inert text HTML through the shared feed template. Dates are
day-granular GMT strings carried verbatim (``posted_at_raw`` /
``updated_at_raw``) after a shape check — times are never fabricated.

Rate posture (W2-M7): ``rss.hirebridge.com`` is a platform-shared
feed host (source + host + platform domains admit every request);
``recruit.hirebridge.com`` cross-checks attribute to their own host;
cadence class ``daily`` (documented ~daily regeneration — polling
faster buys nothing); strict spacing at the 0.5 rps initial default;
redirect hops re-attribute with credential stripping. GET-only
route; no POST surface (W2-M8). ``rss.hirebridge.com/robots.txt``
answers 404 (no restrictions published); ``recruit.hirebridge.com``
disallows apply/jobseeker paths the connector never fetches.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx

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
)
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "hirebridge"
CADENCE_CLASS = CADENCE_DAILY
MAX_POLLS_PER_DAY = 1

# Frozen extraction contract v1 declaration (DEP-C-16, W2-M7/W2-M9).
DEP_C_16: dict[str, str] = {
    "description_availability": "listing-inline",
    "description_format": "HTML (possibly document-wrapped; reduced to inert text HTML)",
    "detail_fetch_route": "none (HTML detail is poorer than the feed)",
    "detail_budget_class": "zero (descriptions inline; no detail fetches)",
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; rss.hirebridge.com "
        "platform-shared feed host, recruit.hirebridge.com cross-check "
        "host; strict spacing 0.5 rps initial; cadence daily, "
        "<=1 poll/day/tenant admission-side)"
    ),
    "extraction_state_mapping": (
        "all jobs enriched at listing; feed 404/403 + career center "
        "alive -> disabled (eligibility, run fails); career center "
        "dead -> invalid_tenant; 429 -> rate-limited (run stops); "
        "5xx/network -> transient; parse/schema drift -> "
        "permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (feed text as posted)",
    "description_stability": "modifydate + sha256 of (id, title, description)",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "complete-snapshot proof (200 + well-formed + lastBuildDate) "
        "with HTML-subset sanity encoded in total_expected; closures "
        "PARTIAL permanently — lag feed regeneration <=24h "
        "(estimated); empty only with HTML zero confirmation"
    ),
}

_CID = re.compile(r"[0-9]{1,10}")
_JOB_ID = re.compile(r"[0-9]{1,12}")
_DATE = re.compile(
    r"[A-Z][a-z]{2}, [0-9]{1,2} [A-Z][a-z]{2} [0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT"
)
_LIST = re.compile(r"https://recruit\.hirebridge\.com/v3/Jobs/list\.aspx\?cid=(?P<cid>[0-9]{1,10})")
_DETAILS = re.compile(
    r"https://recruit\.hirebridge\.com/v3/Jobs/JobDetails\.aspx"
    r"\?cid=(?P<cid>[0-9]{1,10})&jid=(?P<jid>[0-9]{1,12})(?:&bid=[0-9]{1,10})?"
)
_FEED_URL = re.compile(r"https://rss\.hirebridge\.com/(?P<cid>[0-9]{1,10})\.(?:json|xml|rss)")
_FEED_HOST = "rss.hirebridge.com"
_BOARD_HOST = "recruit.hirebridge.com"
# Salary persists only when it carries an explicit currency signal and
# digits (A7 honesty); anything else stays verbatim in ``raw``.
_SALARY_SIGNAL = re.compile(r"(\$|€|£|\b(?:USD|EUR|GBP|CAD|AUD)\b)", re.IGNORECASE)
_REMOTE = re.compile(r"\b(remote|hybrid)\b", re.IGNORECASE)


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported HireBridge career-center URLs.

    Accepts the HTML list URL, a JobDetails URL, and the feed URL;
    the numeric ``cid`` is the tenant key. Onboarding may additionally
    record ``tenant.config["publisher"]`` for the T1 publisher check.
    """
    for pattern in (_LIST, _DETAILS, _FEED_URL):
        match = pattern.fullmatch(url)
        if match:
            cid = match["cid"]
            return Tenant(cid, f"https://{_BOARD_HOST}/v3/Jobs/list.aspx?cid={cid}")
    raise ValueError("Unsupported HireBridge board URL")


@dataclass(frozen=True, slots=True, kw_only=True)
class HireBridgePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _check_date(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        raise ConnectorParseError(f"Unexpected HireBridge {field} format")
    try:
        datetime.strptime(value, "%a, %d %b %Y %H:%M:%S %Z")
    except ValueError as exc:
        raise ConnectorParseError(f"Invalid HireBridge {field} value") from exc
    return value


def _check_job_url(url_text: Any, cid: str, job_id: str, kind: str) -> str | None:
    """Identity guard: feed URLs must name this tenant and this job.

    Returns the validated locvalue (location occurrence key) or None.
    """
    if url_text is None:
        return None
    if not isinstance(url_text, str):
        raise ConnectorParseError(f"Invalid HireBridge {kind} URL")
    try:
        parts = urlsplit(url_text)
        port = parts.port
    except ValueError as exc:
        raise ConnectorParseError(f"Invalid HireBridge {kind} URL") from exc
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    if (
        parts.scheme not in {"http", "https"}
        or parts.hostname != _BOARD_HOST
        or port not in (None, 80, 443)
        or parts.username is not None
        or parts.fragment
        or "\\" in url_text
        or any(ord(c) <= 32 or ord(c) == 127 for c in url_text)
        or query.get("cid") != cid
        or query.get("jid") != job_id
    ):
        raise ConnectorParseError(f"HireBridge {kind} URL identity mismatch")
    locvalue = query.get("locvalue")
    if locvalue is not None and not _JOB_ID.fullmatch(locvalue):
        raise ConnectorParseError(f"Invalid HireBridge {kind} locvalue")
    return locvalue


def _salary_raw(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if _SALARY_SIGNAL.search(text) and any(c.isdigit() for c in text):
        return text
    return None


def _remote_raw(location: str | None) -> str | None:
    if location and _REMOTE.search(location):
        return location
    return None


class HireBridgeConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    # Complete-snapshot proof with the W2-M4 rebuild-lag gate encoded
    # in-run (generation semantics + HTML second source); closures
    # remain PARTIAL-labelled in DEP-C-16 because they lag the daily
    # rebuild. See module docstring.
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self.last_generation: FeedGeneration | None = None

    def _cid(self, tenant: Tenant) -> str:
        match = _LIST.fullmatch(tenant.entry_url)
        config = self.context.config
        if (
            not match
            or config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or match["cid"] != tenant.tenant_key
        ):
            raise ValueError("HireBridge source or career-center identity do not match")
        return match["cid"]

    def _posting(self, job: Any, cid: str, publisher: str | None, stamp: str) -> HireBridgePosting:
        if not isinstance(job, dict):
            raise ConnectorParseError("HireBridge feed job is not an object")
        raw: dict[str, object] = {}
        for key, value in job.items():
            if isinstance(key, str) and (
                value is None or isinstance(value, (str, int, float, bool))
            ):
                raw.setdefault(key, value)
        job_id = job.get("referencenumber")
        title = job.get("title")
        if not isinstance(job_id, str) or not _JOB_ID.fullmatch(job_id):
            raise ConnectorParseError("Invalid HireBridge job ID")
        if not isinstance(title, str) or not title.strip():
            raise ConnectorParseError("Invalid HireBridge job title")
        if "jobdesc" not in job and "description" not in job:
            raise ConnectorParseError("HireBridge job missing description field")
        description = job.get("jobdesc")
        if not isinstance(description, str):
            description = job.get("description")
        if not isinstance(description, str):
            raise ConnectorParseError("HireBridge job description is not text")
        locvalue = _check_job_url(job.get("url"), cid, job_id, "job")
        _check_job_url(job.get("ApplicationURL"), cid, job_id, "application")
        location = job.get("location")
        if location is not None and not isinstance(location, str):
            raise ConnectorParseError("HireBridge job location is not text")
        employment = job.get("hiretype") or job.get("jobtype")
        if employment is not None and not isinstance(employment, str):
            employment = None
        company = job.get("company")
        if not isinstance(company, str) or not company.strip():
            company = publisher
        # Occurrence identity (measured live 2026-12-09): one jid is
        # repeated per location, distinguished by locvalue. Occurrences
        # are distinct postings; identical rows dedup, conflicting
        # rows for one occurrence fail.
        external_id = f"{job_id}:{locvalue}" if locvalue else job_id
        source_url = f"https://{_BOARD_HOST}/v3/Jobs/JobDetails.aspx?cid={cid}&jid={job_id}"
        if locvalue:
            source_url += f"&locvalue={locvalue}"
        return HireBridgePosting(
            external_id=external_id,
            title=title.strip(),
            source_url=source_url,
            apply_urls=(source_url,),
            description_html=inert_html_text(description),
            location_raw=location.strip()
            if isinstance(location, str) and location.strip()
            else None,
            salary_raw=_salary_raw(job.get("salary")),
            posted_at_raw=_check_date(job.get("date"), "date"),
            raw={**raw, "feed_lastBuildDate": stamp},
            company_raw=company.strip() if isinstance(company, str) and company.strip() else None,
            employment_type_raw=employment.strip()
            if isinstance(employment, str) and employment.strip()
            else None,
            remote_raw=_remote_raw(location if isinstance(location, str) else None),
            updated_at_raw=_check_date(job.get("modifydate"), "modifydate"),
            tenant_key=cid,
            source_id=self.context.config.source_id,
        )

    def _parse_feed(
        self, content: bytes, cid: str, expected_publisher: str | None
    ) -> tuple[tuple[HireBridgePosting, ...], str]:
        payload = parse_json_bounded(content)
        if not isinstance(payload, dict):
            raise ConnectorParseError("Unexpected HireBridge feed envelope")
        source = payload.get("source")
        if not isinstance(source, dict):
            raise ConnectorParseError("HireBridge feed missing source object")
        stamp = source.get("lastBuildDate")
        if not isinstance(stamp, str) or not stamp.strip():
            raise ConnectorParseError("HireBridge feed missing lastBuildDate")
        _check_date(stamp, "lastBuildDate")
        publisher = source.get("publisher")
        if publisher is not None and not isinstance(publisher, str):
            raise ConnectorParseError("HireBridge feed publisher is not text")
        if expected_publisher is not None:
            if not isinstance(publisher, str) or (
                publisher.strip().casefold() != expected_publisher.strip().casefold()
            ):
                raise InvalidTenantError(
                    "HireBridge feed publisher does not match onboarded employer"
                )
        if "job" not in source:
            raise ConnectorParseError("HireBridge feed missing job field")
        jobs = source["job"]
        if isinstance(jobs, dict):
            jobs = [jobs]  # single-object normalization (spec-pinned)
        if not isinstance(jobs, list):
            raise ConnectorParseError("HireBridge feed job field is not a list")
        postings: dict[str, HireBridgePosting] = {}
        for job in jobs:
            posting = self._posting(job, cid, publisher, stamp)
            previous = postings.setdefault(posting.external_id, posting)
            if previous.raw != posting.raw or previous.description_html != posting.description_html:
                raise ConnectorParseError("Conflicting duplicate HireBridge job")
        return tuple(postings.values()), stamp

    async def _html_job_ids(self, cid: str) -> set[str]:
        """HTML second source: JobDetails ids on the career-center list.

        Raises InvalidTenantError when the career center itself is
        dead (404); other HTTP/transport failures propagate (run
        incomplete, closes nothing).
        """
        try:
            response = await self.context.get(
                f"https://{_BOARD_HOST}/v3/Jobs/list.aspx?cid={cid}",
                operation="hirebridge.html_check",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise InvalidTenantError(
                    "HireBridge tenant invalid: career center not found"
                ) from exc
            raise
        response.raise_for_status()
        tree = parse_html_bounded(response.content)
        ids: set[str] = set()
        for anchor in tree.iter("a"):
            href = anchor.get("href") or ""
            parts = urlsplit(href)
            if parts.path.casefold().endswith("/jobdetails.aspx"):
                query = dict(parse_qsl(parts.query, keep_blank_values=True))
                if query.get("cid") == cid and _JOB_ID.fullmatch(query.get("jid") or ""):
                    ids.add(query["jid"])
        return ids

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        cid = self._cid(tenant)
        if cursor is not None:
            raise ValueError("HireBridge feed listings have no cursor")
        expected_publisher = tenant.config.get("publisher")
        if expected_publisher is not None and not isinstance(expected_publisher, str):
            raise ValueError("HireBridge publisher mapping is not text")
        try:
            response = await fetch_feed_response(
                self.context,
                f"https://{_FEED_HOST}/{cid}.json",
                operation="hirebridge.list",
            )
            status = response.status_code
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (403, 404):
                raise
            response = exc.response
            status = exc.response.status_code
        if status in (403, 404):
            # Eligibility (W2-M5): probe the career center to split
            # disabled feed from invalid tenant; neither reads as empty.
            try:
                await self._html_job_ids(cid)
            except InvalidTenantError:
                raise
            except httpx.HTTPError:
                raise ConnectorParseError(
                    "HireBridge feed eligibility indeterminate: career center probe failed"
                ) from None
            classify_feed_status(response.status_code, board_alive=True)
            raise FeedDisabledError(
                "HireBridge feed disabled for tenant (career center alive; eligibility: disabled)"
            )
        response.raise_for_status()
        postings, stamp = self._parse_feed(response.content, cid, expected_publisher)
        html_ids = await self._html_job_ids(cid)
        feed_ids = {posting.external_id for posting in postings}
        feed_jids = {external_id.split(":", 1)[0] for external_id in feed_ids}
        self.last_generation = generation_of(response, feed_ids, stamp=stamp)
        # Superset sanity encoded for ingestion reconciliation (Dover
        # pattern), at jid level (HTML links are per job, feed rows
        # per location occurrence): reconciles iff html_ids is a
        # subset of feed jids; any HTML-only jid (feed staleness or
        # drift) upserts but closes nothing.
        total_expected = len(postings) + len(html_ids - feed_jids)
        return ListingPage(
            postings,
            is_last=True,
            total_expected=total_expected,
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> HireBridgePosting:
        cid = self._cid(tenant)
        if (
            not isinstance(posting, HireBridgePosting)
            or posting.tenant_key != cid
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(r"[0-9]{1,12}(:[0-9]{1,12})?", posting.external_id)
        ):
            raise ValueError("HireBridge detail requires a post belonging to this source")
        return posting  # listing-inline: the feed carries full descriptions
