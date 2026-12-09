"""Public Freshteam careers-page extraction (HTML link set + JSON-LD).

Protocol evidence (discovery 2026-12-07, re-measured live 2026-12-09,
tenant ``cashkaro``, 46 postings): ``GET https://{tenant}.freshteam.com/jobs``
server-renders the whole board as job-card anchors
(``/jobs/{id}/{slug}`` with ``data-portal-location`` /
``data-portal-remote-location`` attributes); each detail page
carries schema.org JobPosting JSON-LD (title, entity-encoded HTML
description, datePosted, employmentType, remote flag,
hiringOrganization, jobLocation). ``robots.txt`` allows ``/jobs``
(longest-match over the blanket ``Disallow: /``).

Completeness is PARTIAL/WINDOWED: no total-count oracle exists.
The connector enumerates the link set twice (confirming fetch)
and requires identical ID sets before returning a page; any
disagreement, parse failure or structural drift fails the run
(incomplete closes nothing). Absence from a listing therefore
never closes a job. An unknown tenant returns HTTP 200 with an
``invalid-domain-wrapper`` page — classified invalid, never as an
empty board. A legitimate empty board requires the ``jobs_list``
container with zero anchors on both fetches.

Measured field facts (2026-12-09): the JSON-LD PostalAddress
swaps city and state (``addressRegion`` carries the city
"Gurugram", ``addressLocality`` the state "Haryana") — the
listing card's ``data-portal-location`` text ("Gurugram, India")
is the honest location source and is captured at listing time;
the verbatim JSON-LD address stays in ``raw``. Descriptions are
entity-encoded HTML and are unescaped once. ``remote`` is the
string ``'true'``/``'false'`` (hybrid not distinguished — never
inferred). No salary is published.

Rate limits: the official API is plan-capped (Trial 10/min,
Growth/Pro 50/min, Enterprise 100/min — documented); this
connector uses only the public HTML route, for which no limit is
published. Limiter declaration: source+host
``{tenant}.freshteam.com`` at the 0.5 rps Gate 1B initial default
with the Trial 10/min conditional cap recorded for Track B
encoding (activation-time conditional; the 20/run detail budget
keeps steady-state detail spend bounded).

DEP-C-16 v1: description_availability=detail-required;
description_format=JSON-LD JobPosting (entity-encoded HTML);
detail_fetch_route=/jobs/{id}/{slug}; detail_budget_class=1 per
new/changed job, per-fetch accounting against the shared 20/run
budget; rate_domain=source+host {tenant}.freshteam.com, 0.5 rps
initial, Trial 10/min conditional cap noted;
extraction_state_mapping=detail success→enriched, 5xx/timeout→
transient, 404/gone→permanent; description_languages=en observed;
description_stability=content hash over normalized description;
permission_basis=M23 unassigned, 0 classes permitted, derivation
fail-closed; coverage_claim_basis=link set + confirming fetch
(PARTIAL, closures forbidden). A22: bounded streaming parse via
parsing.py; formal disposition with Track F remains the Step 6
gate (labelled partial).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.html_engine import (
    LinkHit,
    LinkSetEnumerator,
    RobotsGate,
    fetch_html,
    find_jobposting,
    ld_description,
    ld_employment,
    ld_location_parts,
    ld_org_name,
    ld_text,
    require_url,
)
from jobindex.db.enums import TransportClass

PLATFORM = "freshteam"
_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_JOB_ID = re.compile(r"[A-Za-z0-9_-]{6,32}")
_BOARD = re.compile(
    rf"https://(?P<token>{_SLUG_PATTERN})\.freshteam\.com/jobs"
    rf"(?:/(?P<job_id>[A-Za-z0-9_-]{{6,32}})(?:/[^/?#]*)?)?/?"
)
_LINK = re.compile(r"/jobs/(?P<id>[A-Za-z0-9_-]{6,32})/[^/]+")
_REMOTE = {"true": "remote", "false": "onsite"}


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported board and job-post URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Freshteam board URL")
    token = match["token"]
    return Tenant(token, f"https://{token}.freshteam.com/jobs")


@dataclass(frozen=True, slots=True, kw_only=True)
class FreshteamPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


class FreshteamConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.WINDOWED

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._robots: RobotsGate | None = None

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
            raise ValueError("Freshteam source and tenant do not match")
        return token

    def _gate(self, slug: str) -> RobotsGate:
        if self._robots is None:
            self._robots = RobotsGate(
                self.context, f"https://{slug}.freshteam.com", "freshteam.robots"
            )
        return self._robots

    async def _enumerate(self, slug: str) -> tuple[list[LinkHit], int]:
        tree, status = await fetch_html(
            self.context,
            f"https://{slug}.freshteam.com/jobs",
            operation="freshteam.list",
        )
        if tree.xpath('//*[contains(@class, "invalid-domain-wrapper")]'):
            raise ConnectorParseError("Freshteam board not found: invalid tenant")
        if not tree.xpath('//*[@data-portal-id="jobs_list"]'):
            raise ConnectorParseError("Freshteam listing structure drifted")
        hits = LinkSetEnumerator.collect(
            tree, _LINK, base_url=f"https://{slug}.freshteam.com/jobs"
        )
        return hits, status

    def _posting(self, hit: LinkHit, slug: str) -> FreshteamPosting:
        host = f"{slug}.freshteam.com"
        url = require_url(hit.href, platform="Freshteam", host=host)
        title = hit.attrs.get("data-portal-title")
        location = hit.attrs.get("data-portal-location")
        remote_attr = hit.attrs.get("data-portal-remote-location")
        return FreshteamPosting(
            external_id=hit.external_id,
            # Listing title is a slug-form attribute; the JSON-LD title
            # replaces it at detail time. Never invent a display title.
            title=title or hit.external_id,
            source_url=url,
            apply_urls=(url,),
            location_raw=location.strip() if location and location.strip() else None,
            remote_raw=_REMOTE.get(remote_attr.strip().lower())
            if remote_attr
            else None,
            raw={"listing_attrs": hit.attrs},
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._slug(tenant)
        if cursor is not None:
            raise ValueError("Freshteam listings have no cursor")
        await self._gate(slug).check(("/jobs", "/jobs/x/y"))
        first, status = await self._enumerate(slug)
        # PARTIAL proof path: a second confirming enumeration must
        # reproduce the identical ID set (truncation guard).
        second, _status = await self._enumerate(slug)
        if {h.external_id for h in first} != {h.external_id for h in second}:
            raise ConnectorParseError(
                "Freshteam confirming enumeration disagreed: incomplete run"
            )
        postings = tuple(self._posting(hit, slug) for hit in first)
        return ListingPage(
            postings,
            is_last=True,
            # No total oracle exists; WINDOWED listings never claim one.
            total_expected=None,
            http_status=status,
        )

    async def fetch_detail(
        self, tenant: Tenant, posting: RawPosting
    ) -> FreshteamPosting:
        slug = self._slug(tenant)
        if (
            not isinstance(posting, FreshteamPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("Freshteam detail requires a posting of this source")
        await self._gate(slug).check(("/jobs/x/y",))
        tree, _status = await fetch_html(
            self.context, posting.source_url, operation="freshteam.detail"
        )
        ld = find_jobposting(tree, platform="Freshteam")
        ld_url = ld_text(ld, "url", platform="Freshteam")
        if ld_url is None or f"/jobs/{posting.external_id}/" not in ld_url:
            raise ConnectorParseError("Freshteam JSON-LD identity mismatch")
        title = ld_text(ld, "title", platform="Freshteam")
        if not title:
            raise ConnectorParseError("Invalid Freshteam JSON-LD title")
        remote_value = ld.get("remote")
        remote_raw = posting.remote_raw
        if remote_value is not None:
            if not isinstance(remote_value, str) or remote_value.strip().lower() not in _REMOTE:
                raise ConnectorParseError("Invalid Freshteam remote flag")
            remote_raw = _REMOTE[remote_value.strip().lower()]
        raw: dict[str, Any] = dict(posting.raw)
        raw["jsonld"] = ld
        raw["jsonld_location_parts"] = ld_location_parts(ld)
        return FreshteamPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=ld_description(ld, platform="Freshteam"),
            # Listing card location is the honest source; the JSON-LD
            # PostalAddress swaps city/state (measured 2026-12-09) and
            # stays verbatim in raw.
            location_raw=posting.location_raw,
            posted_at_raw=ld_text(ld, "datePosted", platform="Freshteam"),
            company_raw=ld_org_name(ld, platform="Freshteam"),
            employment_type_raw=ld_employment(ld, platform="Freshteam"),
            remote_raw=remote_raw,
            raw=raw,
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )
