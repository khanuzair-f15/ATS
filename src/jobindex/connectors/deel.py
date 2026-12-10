"""Public Deel job-board extraction (SSR HTML + RSC flight payload).

Protocol evidence (discovery 2026-12-07, re-measured live 2026-12-09,
tenant ``klarna``, 85 postings): ``GET https://jobs.deel.com/{slug}``
returns server-rendered HTML whose Next.js RSC flight payload
(``self.__next_f`` chunks) embeds a ``jobPostings`` array carrying
the whole board in one request — title, timestamps, employment
types, locations, compensation and full description bodies
(referenced ``$<hexid>`` text rows). ``robots.txt`` disallows
``/api/`` (never used) and the ``/application`` subpath (never
fetched); the board, ``/{slug}/sitemap.xml`` and
``/job-details/{uuid}/overview`` routes are allowed.

Completeness is FULL only under identity-level proof: the parsed
posting-ID set must equal the sitemap job-URL ID set exactly
(measured equal, 85 == 85). Any mismatch, parse failure or missing
sitemap fails the run (incomplete closes nothing). An unknown
tenant returns HTTP 200 with a "Job Board Not Found" shell — no
Organization JSON-LD, no ``jobPostings`` payload, no canonical —
and is classified invalid, never as an empty board. A legitimate
empty board requires the canonical board identity plus an empty
``jobPostings`` array plus a sitemap with zero job URLs.

Measured field facts (2026-12-09): the sitemap/job-details UUID is
the posting ``id`` (not ``jobId``); ``workArrangementEnum`` ∈
{ON_SITE, HYBRID, absent} on this board (REMOTE not observed — an
unmapped enum value is a parse error, never a guess);
``currentCompensation.periodSlug`` IS present live
(annually/monthly), superseding the discovery note — compensation
is carried verbatim as ``salary_raw`` JSON and never parsed into
structured pay; descriptions are listing-inline via RSC text rows.
The detail page carries JobPosting JSON-LD whose
``identifier.value`` equals the posting id; ``fetch_detail``
verifies identity against it (detail route exists for enrichment
verification; listing-inline bodies make it optional).

DEP-C-16 v1: description_availability=listing-inline;
description_format=RSC-embedded HTML text; detail_fetch_route=
/{slug}/job-details/{uuid}/overview JSON-LD (verification);
detail_budget_class=none required (0 listing fetches; detail
verification fetches count per-fetch against the shared 20/run
budget when used); rate_domain=source+host jobs.deel.com at 0.5
rps initial (Gate 1B; no vendor cap published);
extraction_state_mapping=detail success→enriched, 5xx/timeout→
transient, 404/gone→permanent; description_languages=en observed;
description_stability=content hash over normalized description;
permission_basis=M23 unassigned, 0 classes permitted, derivation
fail-closed; coverage_claim_basis=sitemap identity-set equality.
A22: bounded streaming parse via parsing.py; formal disposition
with Track F remains the Step 6 gate (labelled partial).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.html_engine import (
    RobotsGate,
    SitemapEnumerator,
    decode_rsc_flight,
    fetch_bytes,
    fetch_html,
    find_jobposting,
    jsonld_blocks,
    ld_description,
    ld_identifier,
    ld_text,
    reconcile_sets,
    require_proof,
    resolve_rsc_ref,
    rsc_json_array,
    text_of,
)
from jobindex.connectors.parsing import parse_html_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "deel"
_HOST = "jobs.deel.com"
_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_UUID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_BOARD = re.compile(
    rf"https://{_HOST}/(?P<token>{_SLUG_PATTERN})"
    rf"(?:/job-details/(?P<job_id>[0-9a-fA-F-]{{36}})/overview)?/?"
)
_SITEMAP_JOB = re.compile(
    rf"/(?P<slug>{_SLUG_PATTERN})/job-details/(?P<id>[0-9a-fA-F-]{{36}})/overview"
)
_WORK = {"REMOTE": "remote", "HYBRID": "hybrid", "ON_SITE": "onsite"}


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported board and job-post URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Deel board URL")
    token = match["token"]
    return Tenant(token, f"https://{_HOST}/{token}")


@dataclass(frozen=True, slots=True, kw_only=True)
class DeelPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _uuid(value: object) -> str:
    text = text_of(value, platform="Deel")
    if not text or not _UUID.fullmatch(text):
        raise ConnectorParseError("Invalid Deel posting id")
    return text


def _org_name(tree: Any) -> str | None:
    for candidate in jsonld_blocks(tree):
        if candidate.get("@type") == "Organization":
            return text_of(candidate.get("name"), platform="Deel")
    return None


def _locations(job: dict[str, Any]) -> str | None:
    entries = job.get("jobLocations")
    if entries is None:
        return None
    if not isinstance(entries, list):
        raise ConnectorParseError("Invalid Deel jobLocations")
    names: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ConnectorParseError("Invalid Deel jobLocation")
        location = entry.get("location")
        if not isinstance(location, dict):
            raise ConnectorParseError("Invalid Deel jobLocation")
        name = text_of(location.get("name"), platform="Deel")
        country = location.get("country")
        country_name = (
            text_of(country.get("name"), platform="Deel")
            if isinstance(country, dict)
            else None
        )
        label = ", ".join(part for part in (name, country_name) if part)
        if label:
            names.append(label)
    return "; ".join(names) or None


def _employment(job: dict[str, Any]) -> str | None:
    entries = job.get("jobEmploymentTypes")
    if entries is None:
        return None
    if not isinstance(entries, list):
        raise ConnectorParseError("Invalid Deel jobEmploymentTypes")
    names: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ConnectorParseError("Invalid Deel jobEmploymentType")
        employment = entry.get("employmentType")
        if not isinstance(employment, dict):
            raise ConnectorParseError("Invalid Deel jobEmploymentType")
        name = text_of(employment.get("name"), platform="Deel")
        if name:
            names.append(name)
    return ", ".join(names) or None


def _remote(job: dict[str, Any]) -> str | None:
    value = job.get("workArrangementEnum")
    if value is None:
        return None
    if not isinstance(value, str) or value not in _WORK:
        raise ConnectorParseError("Invalid Deel workArrangementEnum")
    return _WORK[value]


def _salary(posting: dict[str, Any], job: dict[str, Any]) -> str | None:
    compensation = job.get("currentCompensation")
    if compensation is None:
        return None
    if not isinstance(compensation, dict):
        raise ConnectorParseError("Invalid Deel currentCompensation")
    if posting.get("isCompensationVisible") is not True:
        return None
    # Verbatim payload subset; never parsed into structured pay.
    return json.dumps(compensation, separators=(",", ":"), sort_keys=True)


def _published_at(entry: dict[str, Any]) -> str | None:
    """Publication timestamp from jobPostingPublications, else None.

    Record creation (entry ``createdAt``) is never relabelled as the
    posted time; without a publication state the posted time is
    honestly unknown until detail enrichment supplies datePosted.
    """
    publications = entry.get("jobPostingPublications")
    if not isinstance(publications, list):
        return None
    for publication in publications:
        if not isinstance(publication, dict):
            continue
        state = publication.get("currentState")
        if isinstance(state, dict):
            published = text_of(state.get("createdAt"), platform="Deel")
            if published:
                return published
    return None


class DeelConnector:
    platform_key = PLATFORM
    transport = TransportClass.EMBEDDED_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._robots = RobotsGate(context, f"https://{_HOST}", "deel.robots")
        self._sitemaps = SitemapEnumerator(context, operation="deel.sitemap")

    def _slug(self, tenant: Tenant) -> str:
        token = discover_tenant(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or token != tenant.tenant_key
            or not _SLUG.fullmatch(token)
        ):
            raise ValueError("Deel source and tenant do not match")
        return token

    def _posting(
        self, entry: Any, rows: dict[str, str], slug: str, org: str | None
    ) -> DeelPosting:
        if not isinstance(entry, dict):
            raise ConnectorParseError("Invalid Deel jobPosting entry")
        posting_id = _uuid(entry.get("id"))
        title = text_of(entry.get("title"), platform="Deel")
        if not title:
            raise ConnectorParseError("Missing Deel job title")
        job = entry.get("job")
        if not isinstance(job, dict):
            raise ConnectorParseError("Invalid Deel job object")
        overview = f"https://{_HOST}/{slug}/job-details/{posting_id}/overview"
        return DeelPosting(
            external_id=posting_id,
            title=title,
            source_url=overview,
            apply_urls=(overview,),
            description_html=resolve_rsc_ref(
                rows, entry.get("richtextDescription"), platform="Deel"
            ),
            location_raw=_locations(job),
            salary_raw=_salary(entry, job),
            # Authoritative posted time is the publication timestamp:
            # detail JSON-LD datePosted equals
            # jobPostingPublications[].currentState.createdAt in the
            # captured payloads, while entry createdAt is the earlier
            # record-creation time. Using the publication time keeps
            # listing and detail in agreement (ERR-D-2026-115).
            posted_at_raw=_published_at(entry),
            updated_at_raw=text_of(entry.get("updatedAt"), platform="Deel"),
            company_raw=org,
            employment_type_raw=_employment(job),
            remote_raw=_remote(job),
            raw=entry,
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._slug(tenant)
        if cursor is not None:
            raise ValueError("Deel listings have no cursor")
        await self._robots.check(
            (f"/{slug}", f"/{slug}/sitemap.xml", f"/{slug}/job-details/x/overview")
        )
        content, status = await fetch_bytes(
            self.context, f"https://{_HOST}/{slug}", operation="deel.list"
        )
        try:
            tree = parse_html_bounded(content)
        except ConnectorParseError:
            raise
        except Exception as exc:  # lxml raises several parse error types
            raise ConnectorParseError("Malformed Deel board HTML") from exc
        titles = tree.xpath("//title")
        title_text = "".join(titles[0].itertext()).strip() if titles else ""
        if title_text == "Job Board Not Found":
            raise ConnectorParseError("Deel board not found: invalid tenant")
        org = _org_name(tree)
        rows = decode_rsc_flight(content)
        entries = rsc_json_array(rows, "jobPostings")
        postings: dict[str, DeelPosting] = {}
        for entry in entries:
            posting = self._posting(entry, rows, slug, org)
            if posting.external_id in postings:
                raise ConnectorParseError("Duplicate Deel posting id")
            postings[posting.external_id] = posting
        locs = await self._sitemaps.locs(f"https://{_HOST}/{slug}/sitemap.xml")
        sitemap_ids: set[str] = set()
        for loc in locs:
            match = _SITEMAP_JOB.fullmatch(urlsplit(loc).path)
            if match and match["slug"] == slug:
                sitemap_ids.add(match["id"].lower())
        proof = reconcile_sets(
            {pid.lower() for pid in postings}, sitemap_ids, label="Deel sitemap"
        )
        total = require_proof(proof, platform="Deel")
        return ListingPage(
            tuple(postings.values()),
            is_last=True,
            total_expected=total,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> DeelPosting:
        slug = self._slug(tenant)
        if (
            not isinstance(posting, DeelPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _UUID.fullmatch(posting.external_id)
        ):
            raise ValueError("Deel detail requires a posting belonging to this source")
        await self._robots.check((f"/{slug}/job-details/x/overview",))
        tree, _status = await fetch_html(
            self.context, posting.source_url, operation="deel.detail"
        )
        ld = find_jobposting(tree, platform="Deel")
        if ld_identifier(ld) != posting.external_id:
            raise ConnectorParseError("Deel JSON-LD identifier mismatch")
        title = ld_text(ld, "title", platform="Deel")
        if title != posting.title:
            raise ConnectorParseError("Deel JSON-LD title mismatch")
        return DeelPosting(
            external_id=posting.external_id,
            title=posting.title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=ld_description(ld, platform="Deel"),
            location_raw=posting.location_raw,
            salary_raw=posting.salary_raw,
            posted_at_raw=ld_text(ld, "datePosted", platform="Deel")
            or posting.posted_at_raw,
            updated_at_raw=posting.updated_at_raw,
            company_raw=posting.company_raw,
            employment_type_raw=posting.employment_type_raw,
            remote_raw=posting.remote_raw,
            raw=posting.raw,
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )
