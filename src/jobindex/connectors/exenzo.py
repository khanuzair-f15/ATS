"""Public Exenzo (jobboardsoftware.com) board HTML on arbitrary board hosts.

Protocol evidence (verified 2026-12-07, discovery batch 7; D5 prep
§3.6): Exenzo boards are Nuxt SSR sites on custom domains (the
``exenzo-jobboard`` storage/CDN host in asset URLs is the platform
fingerprint). The listing lives at a board-specific locale-prefixed
route (``/{locale}/sustainable-jobs`` on greenjobs.nl) and paginates
with ``?page=N``; job cards link through ``<nuxt-link to="/{locale}/
job/{slug}">`` attributes (no ``href``). Detail pages carry a
JobPosting JSON-LD whose ``identifier`` is a UUID. There is no
sitemap (404 verified) and no displayed total, so completeness is
procedural only: pagination exhaustion (two consecutive empty pages)
plus a page-1 drift re-fetch. That oracle is weaker than
set-equality, so this connector is WINDOWED (PARTIAL oracle):
listings are extracted and presented, but absence never authorizes a
closure until a total or set-equality proof exists.

The listing route (locale + path segment) is part of the tenant
shape: ``entry_url`` is the board's listing URL, discovered per board
at onboarding, never assumed. Listing identity is the job slug (the
only identity the listing exposes); the JSON-LD UUID is recorded in
``raw`` at detail time and cross-checked against the slug's detail
URL. Salary/type snippets on cards are board-locale text and pass
through verbatim in ``salary_raw``/``employment_type_raw`` only when
the card carries them as discrete fields; currency is never assumed.

Tenant key is the board host. Per-instance robots.txt is checked by
the coordinator at live verification (the sampled board serves no
robots file); this connector only makes public-read GETs.
"""

from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "jobboardsoftwarecom"
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_LOCALE = r"[a-z]{2}(?:-[a-z]{2})?"
_SEGMENT = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_LISTING_PATH = re.compile(rf"/({_LOCALE})/({_SEGMENT})/?")
_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_MAX_PAGES = 200
# Listing-page markers proving the fetched page is an Exenzo listing
# (T1: a wrong host's 200 shell must never read as an empty board).
_LISTING_MARKERS = ("data-n-head-ssr", "exenzo-jobboard", "__NUXT__")

# Frozen extraction contract v1 declaration (DEP-C-16).
# rate_domain: self-hosted board engine — source + host domains admit
# every request (B8 self-hosted exclusion: no platform aggregate);
# strict spacing at the 0.5 rps initial default; per-board robots
# read at onboarding may only tighten (sampled board: no robots
# file). Detail fetches admit through the same domains (B enrichment
# contract v1, no separate quota).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (JSON-LD description)",
    "detail_fetch_route": "job-page-jsonld",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host (self-hosted board engine; no platform aggregate; "
        "strict spacing 0.5 rps default; per-board robots may tighten)"
    ),
    "extraction_state_mapping": (
        "listing: slug identity + card title/company/location/salary/type "
        "snippets when discrete; detail JSON-LD: title, hiringOrganization, "
        "jobLocation, datePosted, validThrough, identifier UUID, url; "
        "remote only from explicit jobLocationType/facet values"
    ),
    "description_languages": "multi-locale platform; locale recorded per board at onboarding",
    "description_stability": "JSON-LD description hash; re-fetch on new slug or datePosted change",
    "permission_basis": "public HTML, unauthenticated; robots honored per board",
    "coverage_claim_basis": (
        "PARTIAL oracle (pagination exhaustion + page-1 drift check); "
        "WINDOWED — closures never authorized without a total/set proof"
    ),
}


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def discover_board(url: str) -> Tenant:
    """Canonical identity for an Exenzo listing URL on any board host."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported Exenzo board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Exenzo board URL") from exc
    host = parts.hostname or ""
    match = _LISTING_PATH.fullmatch(parts.path)
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or not _valid_host(host)
        or match is None
        or match.group(2) == "job"
    ):
        raise ValueError("Unsupported Exenzo board URL")
    locale, segment = match.group(1), match.group(2)
    return Tenant(host, f"https://{host}/{locale}/{segment}")


@dataclass(frozen=True, slots=True, kw_only=True)
class ExenzoPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Exenzo text field")
    return value.strip() or None


def _jobposting_jsonld(content: bytes) -> dict[str, Any]:
    """Extract the JobPosting JSON-LD under A22 bounds (partial)."""
    tree = parse_html_bounded(content)
    for block in tree.xpath('//script[@type="application/ld+json"]'):
        text = "".join(block.itertext()).strip()
        if not text:
            continue
        data = parse_json_bounded(text)
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if isinstance(candidate, dict) and candidate.get("@type") == "JobPosting":
                return candidate
    raise ConnectorParseError("Exenzo job page has no JobPosting JSON-LD")


def _location_text(ld: dict[str, Any]) -> str | None:
    location = ld.get("jobLocation")
    places = location if isinstance(location, list) else [location]
    parts: list[str] = []
    for place in places:
        if not isinstance(place, dict):
            continue
        address = place.get("address")
        if not isinstance(address, dict):
            continue
        for key in ("addressLocality", "addressRegion", "addressCountry"):
            value = _text(address.get(key))
            if value:
                parts.append(value)
    return ", ".join(parts) or None


@dataclass(frozen=True, slots=True)
class _WalkState:
    """Resumable Exenzo walk progress carried in the page cursor."""

    page: int
    streak: int
    slugs: tuple[str, ...]


_MAX_WALK_SLUGS = 100_000


def _encode_cursor(state: _WalkState) -> str:
    return json.dumps(
        {"v": 1, "page": state.page, "streak": state.streak, "slugs": list(state.slugs)},
        separators=(",", ":"),
    )


def _decode_cursor(cursor: str) -> _WalkState:
    try:
        data = parse_json_bounded(cursor)
        page = int(data["page"])
        streak = int(data["streak"])
        slugs = tuple(str(s) for s in data["slugs"])
    except (ValueError, KeyError, TypeError, ConnectorParseError) as exc:
        raise ValueError("Invalid Exenzo page cursor") from exc
    if (
        page < 2
        or page > _MAX_PAGES
        or streak not in (0, 1)
        or len(slugs) > _MAX_WALK_SLUGS
        or len(set(slugs)) != len(slugs)
        or any(not re.fullmatch(_SLUG, s) for s in slugs)
    ):
        raise ValueError("Invalid Exenzo page cursor")
    return _WalkState(page=page, streak=streak, slugs=slugs)


class ExenzoConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    # PARTIAL oracle (exhaustion + drift): never closure-eligible.
    completeness = Completeness.WINDOWED

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _tenant(self, tenant: Tenant) -> tuple[str, str, str]:
        discovered = discover_board(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered.tenant_key != tenant.tenant_key
        ):
            raise ValueError("Exenzo source and board do not match")
        match = _LISTING_PATH.fullmatch(urlsplit(discovered.entry_url).path)
        assert match is not None  # discover_board validated the shape
        return discovered.tenant_key, match.group(1), match.group(2)

    async def _listing_page(
        self, host: str, locale: str, segment: str, page: int
    ) -> tuple[dict[str, ExenzoPosting], int]:
        url = f"https://{host}/{locale}/{segment}?page={page}"
        response = await self.context.get(url, operation="exenzo.list", public_read=True)
        body = response.content.decode("utf-8", "replace")
        if not any(marker in body for marker in _LISTING_MARKERS):
            raise ConnectorParseError("Exenzo listing page lacks platform markers")
        tree = parse_html_bounded(response.content)
        job_path = re.compile(rf"/{re.escape(locale)}/job/({_SLUG})/?")
        found: dict[str, ExenzoPosting] = {}
        for link in tree.xpath("//nuxt-link[@to] | //a[@href]"):
            target = link.get("to") or link.get("href") or ""
            target_path = urlsplit(target).path if "://" in target else target
            match = job_path.fullmatch(target_path)
            if not match:
                continue
            if "://" in target and urlsplit(target).hostname != host:
                raise ConnectorParseError("Exenzo job link leaves the tenant host")
            slug = match.group(1)
            if slug in found:
                continue
            title = " ".join(link.itertext()).strip()
            found[slug] = ExenzoPosting(
                external_id=slug,
                title=title or slug.replace("-", " "),
                source_url=f"https://{host}/{locale}/job/{slug}",
                apply_urls=(f"https://{host}/{locale}/job/{slug}",),
                raw={"slug": slug, "title_source": "card" if title else "slug"},
                tenant_key=host,
                source_id=self.context.config.source_id,
            )
        return found, response.status_code

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host, locale, segment = self._tenant(tenant)
        # Cursor-paginated walk (D-O3): one upstream page per call;
        # the cursor carries the next page, the empty-page streak and
        # slugs collected so far. WINDOWED semantics unchanged: no
        # total ever exists and nothing closes on this listing.
        state = _decode_cursor(cursor) if cursor is not None else None
        page = state.page if state is not None else 1
        empty_streak = state.streak if state is not None else 0
        collected: set[str] = set(state.slugs) if state is not None else set()
        if page > _MAX_PAGES:
            raise ConnectorParseError("Exenzo pagination exceeds bound")
        found, status = await self._listing_page(host, locale, segment, page)
        fresh = tuple(found[slug] for slug in sorted(found) if slug not in collected)
        collected |= set(found)
        empty_streak = 0 if found else empty_streak + 1
        if empty_streak < 2:
            return ListingPage(
                fresh,
                next_cursor=_encode_cursor(
                    _WalkState(page=page + 1, streak=empty_streak, slugs=tuple(sorted(collected)))
                ),
                is_last=False,
                total_expected=None,  # PARTIAL oracle: no total exists
                http_status=status,
            )
        # Drift check: a page-1 re-fetch surfacing new slugs means the
        # walk raced board churn; the run stays WINDOWED either way,
        # but the drift is recorded and the new slugs join the slice.
        drift, _ = await self._listing_page(host, locale, segment, 1)
        drifted = tuple(drift[slug] for slug in sorted(set(drift) - collected))
        return ListingPage(
            fresh + drifted,
            is_last=True,
            total_expected=None,  # PARTIAL oracle: no total exists
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> ExenzoPosting:
        host, _locale, _segment = self._tenant(tenant)
        if (
            not isinstance(posting, ExenzoPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(_SLUG, posting.external_id)
        ):
            raise ValueError("Exenzo detail requires a post belonging to this source")
        response = await self.context.get(
            posting.source_url, operation="exenzo.detail", public_read=True
        )
        ld = _jobposting_jsonld(response.content)
        ld_url = _text(ld.get("url"))
        if ld_url is not None:
            parts = urlsplit(ld_url)
            if parts.hostname != host or not parts.path.rstrip("/").endswith(
                f"/job/{posting.external_id}"
            ):
                raise ConnectorParseError("Exenzo detail does not match the listing post")
        title = _text(ld.get("title")) or _text(ld.get("name"))
        if not title:
            raise ConnectorParseError("Missing Exenzo title")
        org = ld.get("hiringOrganization")
        company = _text(org.get("name")) if isinstance(org, dict) else None
        description = ld.get("description")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid Exenzo description")
        identifier = ld.get("identifier")
        if isinstance(identifier, dict):
            identifier = identifier.get("value")
        remote = _text(ld.get("jobLocationType"))
        raw = dict(posting.raw)
        raw.update(
            {
                "identifier": identifier if isinstance(identifier, str) else None,
                "valid_through": _text(ld.get("validThrough")),
            }
        )
        return ExenzoPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=description or "",
            location_raw=_location_text(ld),
            salary_raw=None,  # card salary text is locale-bound; never parsed here
            posted_at_raw=_text(ld.get("datePosted")),
            company_raw=company,
            employment_type_raw=_text(ld.get("employmentType")),
            remote_raw=remote.lower() if remote and remote.lower() == "telecommute" else None,
            raw=raw,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )
