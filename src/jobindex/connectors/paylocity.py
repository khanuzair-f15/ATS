"""Public Paylocity board pageData JSON (Wave 3, JI-PROMPT-2026-12-09-03).

Protocol evidence (discovery 2026-12-07, re-proved at build): the public
board ``GET https://recruiting.paylocity.com/recruiting/jobs/All/{guid}``
answers 200 HTML embedding ``window.pageData = {...}`` whose ``Jobs``
array carries every public posting (120 jobs for the sampled tenant);
no auth, no cookies, no pagination. ``recruiting.paylocity.com``
serves no robots.txt (404 HTML — no robots document published).
Detail pages ``/Recruiting/Jobs/Details/{jobId}`` carry schema.org
JobPosting JSON-LD with the full description. (The task brief named a
POST GetJobListings route; the discovery evidence verifies the GET
pageData route, which is what is implemented — see ERR-D-2026-12-09-DB1.)

Tenant identity is the company GUID in the board URL (trailing company
name cosmetic); the GUID is not derivable from a name and resolves at
onboarding. A wrong GUID must never read as an empty board (T1).

Completeness is FULL-enumeration with a facet cross-check: the
pageData JSON must decode cleanly, ``Jobs`` must be present, every
public (non-internal) job must map with a distinct JobId, and when
the ``Departments``/``Locations`` facet counts are present their sums
must reconcile with the public-job count. Any failure fails the run
and closes nothing. An empty ``Jobs`` array in a well-formed pageData
is a valid empty board. Descriptions in the listing are snippets
(often empty); detail is required and fetched per new/changed job
under the shared 20/run budget.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "paylocity"

# Frozen extraction contract v1 declaration (DEP-C-16).
# rate_domain reconciled to Track B's Gate 1B contract:
# recruiting.paylocity.com is a platform-shared host, so source + host
# + platform domains admit every request; redirect hops re-attribute
# per actual host with credential stripping; strict spacing at the
# 0.5 rps initial default (no published vendor cap; pages slow);
# per-board crawl-delay may only tighten; retries re-reserve per
# attempt. Routes are GET-only (no POST surface in the verified
# protocol; any future POST route stays single-attempt until a WS-F
# flip is recorded).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required (listing Description is a snippet, often empty)",
    "description_format": "html (JSON-LD description on detail pages)",
    "detail_fetch_route": "GET /Recruiting/Jobs/Details/{jobId} JSON-LD",
    "detail_budget_class": "detail-required; per-fetch accounting against shared 20/run budget",
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; "
        "recruiting.paylocity.com platform-shared host; strict "
        "spacing 0.5 rps initial)"
    ),
    "extraction_state_mapping": (
        "board 404/redirect-to-marketing -> invalid tenant (run "
        "fails); 429 -> rate-limited (run stops); 5xx/network -> "
        "transient; pageData missing/undecodable or facet mismatch "
        "-> permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (detail text as posted)",
    "description_stability": "sha256 of (jobId, title, description, publishedDate)",
    "permission_basis": (
        "M23 class pending Track F acknowledgement "
        "(0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "single-response pageData decode + Jobs presence + identity "
        "reconciliation (distinct JobIds == mapped public jobs) + "
        "Departments/Locations facet-sum cross-check when present; "
        "empty only on well-formed pageData with Jobs == []"
    ),
}

_HOST = "recruiting.paylocity.com"
_GUID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_BOARD = re.compile(
    r"https://recruiting\.paylocity\.com/recruiting/jobs/All/(?P<guid>"
    + _GUID.pattern
    + r")(?:/[^/?#]+)?/?"
)
_DETAILS = re.compile(
    r"https://recruiting\.paylocity\.com/Recruiting/Jobs/Details/(?P<job>\d+)"
)
_JOB_ID = re.compile(r"\d{1,12}")
_PAGEDATA = "window.pageData = "


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported Paylocity board URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Paylocity board URL")
    guid = match["guid"].lower()
    return Tenant(guid, f"https://{_HOST}/recruiting/jobs/All/{guid}")


@dataclass(frozen=True, slots=True, kw_only=True)
class PaylocityPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _facet_sum(facets: object) -> int | None:
    """Sum facet counts when the facet shape carries them; else None."""
    if not isinstance(facets, list) or not facets:
        return None
    total = 0
    for facet in facets:
        if not isinstance(facet, dict):
            return None
        count = facet.get("Count", facet.get("count", facet.get("JobCount")))
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            return None
        total += count
    return total


class PaylocityConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _guid(self, tenant: Tenant) -> str:
        match = _BOARD.fullmatch(tenant.entry_url)
        config = self.context.config
        if (
            not match
            or config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or match["guid"].lower() != tenant.tenant_key
        ):
            raise ValueError("Paylocity source or board mapping do not match")
        return match["guid"].lower()

    def _posting(self, job: dict[str, object], guid: str) -> PaylocityPosting:
        job_id = job.get("JobId")
        title = job.get("JobTitle")
        if (
            not isinstance(job_id, int)
            or isinstance(job_id, bool)
            or not isinstance(title, str)
            or not title.strip()
        ):
            raise ConnectorParseError("Paylocity job missing JobId or JobTitle")
        ext = str(job_id)
        location = job.get("JobLocation")
        city = state = country = None
        if isinstance(location, dict):
            city = location.get("City")
            state = location.get("State")
            country = location.get("Country")
        parts = [p for p in (city, state, country) if isinstance(p, str) and p]
        location_name = job.get("LocationName")
        location_raw: str | None = ", ".join(parts) or (
            location_name if isinstance(location_name, str) else None
        )
        remote = job.get("IsRemote")
        remote_raw = None
        if isinstance(remote, bool):
            remote_raw = "remote" if remote else "onsite"
        published = job.get("PublishedDate")
        snippet = job.get("Description")
        raw: dict[str, object] = {
            "hiring_department": job.get("HiringDepartment"),
            "indeed_remote_type": job.get("IndeedRemoteType"),
            "location_name": job.get("LocationName"),
        }
        return PaylocityPosting(
            external_id=ext,
            title=title.strip(),
            source_url=f"https://{_HOST}/Recruiting/Jobs/Details/{ext}",
            apply_urls=(f"https://{_HOST}/Recruiting/Jobs/Details/{ext}",),
            description_html=snippet if isinstance(snippet, str) else "",
            location_raw=location_raw,
            posted_at_raw=published if isinstance(published, str) else None,
            remote_raw=remote_raw,
            raw=raw,
            tenant_key=guid,
            source_id=self.context.config.source_id,
        )

    def _parse_board(
        self, content: bytes, guid: str
    ) -> tuple[PaylocityPosting, ...]:
        text = content.decode("utf-8", errors="replace")
        offset = text.find(_PAGEDATA)
        if offset < 0:
            raise ConnectorParseError("Paylocity board missing window.pageData")
        try:
            data, _end = json.JSONDecoder().raw_decode(text[offset + len(_PAGEDATA) :])
        except (json.JSONDecodeError, RecursionError) as exc:
            raise ConnectorParseError("Paylocity pageData is not valid JSON") from exc
        if not isinstance(data, dict) or not isinstance(data.get("Jobs"), list):
            raise ConnectorParseError("Paylocity pageData missing Jobs array")
        # Re-validate the decoded payload through the bounded JSON path
        # (A21/A22 accounting on the extracted document).
        parse_json_bounded(json.dumps(data).encode())
        postings: list[PaylocityPosting] = []
        seen: set[str] = set()
        for job in data["Jobs"]:
            if not isinstance(job, dict):
                raise ConnectorParseError("Paylocity Jobs entry is not an object")
            if job.get("IsInternal") is True:
                continue
            posting = self._posting(job, guid)
            if posting.external_id in seen:
                raise ConnectorParseError("Paylocity duplicate JobId in listing")
            seen.add(posting.external_id)
            postings.append(posting)
        for key in ("Departments", "Locations"):
            total = _facet_sum(data.get(key))
            if total is not None and total != len(postings):
                raise ConnectorParseError(
                    f"Paylocity {key} facet sum {total} != public jobs {len(postings)}"
                )
        return tuple(postings)

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        guid = self._guid(tenant)
        if cursor is not None:
            raise ValueError("Paylocity board listings have no cursor")
        try:
            response = await self.context.get(
                f"https://{_HOST}/recruiting/jobs/All/{guid}",
                operation="paylocity.list",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in {403, 404, 410}:
                raise ConnectorParseError(
                    "Paylocity board not found (invalid tenant GUID)"
                ) from exc
            raise
        if 300 <= response.status_code < 400:
            location = response.headers.get("location") or ""
            parts = urlsplit(location)
            if parts.hostname != _HOST or not _BOARD.fullmatch(
                f"https://{_HOST}{parts.path}"
            ):
                raise ConnectorParseError("Paylocity board redirect leaves the board route")
        response.raise_for_status()
        postings = self._parse_board(response.content, guid)
        return ListingPage(
            postings,
            is_last=True,
            total_expected=len(postings),
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> PaylocityPosting:
        guid = self._guid(tenant)
        if (
            not isinstance(posting, PaylocityPosting)
            or posting.tenant_key != guid
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("Paylocity detail requires a post belonging to this source")
        response = await self.context.get(
            posting.source_url,
            operation="paylocity.detail",
            public_read=True,
        )
        response.raise_for_status()
        tree = parse_html_bounded(response.content)
        posting_ld = _jobposting_jsonld(tree)
        if posting_ld is None:
            raise ConnectorParseError("Paylocity detail missing JobPosting JSON-LD")
        description = posting_ld.get("description")
        if not isinstance(description, str) or not description.strip():
            raise ConnectorParseError("Paylocity detail JSON-LD missing description")
        employment = posting_ld.get("employmentType")
        salary = posting_ld.get("baseSalary")
        salary_raw = None
        if isinstance(salary, dict):
            value = salary.get("value")
            currency = salary.get("currency")
            if isinstance(value, dict) and isinstance(currency, str):
                lo, hi = value.get("minValue"), value.get("maxValue")
                unit = value.get("unitText")
                if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
                    salary_raw = f"{currency} {lo}-{hi}" + (
                        f" / {unit}" if isinstance(unit, str) else ""
                    )
        return PaylocityPosting(
            external_id=posting.external_id,
            title=posting.title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=description,
            location_raw=posting.location_raw,
            salary_raw=salary_raw,
            posted_at_raw=posting.posted_at_raw,
            remote_raw=posting.remote_raw,
            raw=posting.raw,
            employment_type_raw=employment if isinstance(employment, str) else None,
            tenant_key=guid,
            source_id=posting.source_id,
        )


def _jobposting_jsonld(tree: object) -> dict[str, object] | None:
    for script in tree.iter("script"):  # type: ignore[attr-defined]
        if script.get("type") != "application/ld+json":
            continue
        text = "".join(script.itertext())
        try:
            data = parse_json_bounded(text)
        except (ConnectorParseError, ValueError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if isinstance(candidate, dict) and candidate.get("@type") == "JobPosting":
                return candidate
    return None


__all__ = ["DEP_C_16", "PLATFORM", "PaylocityConnector", "PaylocityPosting", "discover_board"]
