"""Public SAP SuccessFactors career sites (RMK tiles + CSB JSON).

Protocol evidence (discovery 2026-12-07, spec ``sapsuccessfactors``;
live shape re-measured 2026-12-09 on ``uoguelph.jobs.hr.cloud.sap``):
two public listing routes, selected per tenant by ``robots.txt``.
(A) RMK tiles: ``GET {origin}/tile-search-results/?startrow={N}``
returns an HTML fragment of ``li.job-tile[data-url]`` tiles linking
``/job/{slug}/{id}/`` (VERIFIED 200); ``GET {origin}/search/`` states
the board total ("Showing 1 to 20 of 52 Jobs", live-measured) and
carries the locale switcher. (B) CSB JSON:
``POST {origin}/services/recruiting/v1/jobs`` with
``{"locale", "pageNumber", "keywords", "location", "facetFilters"}``
returns ``{totalJobs, jobSearchResult}`` per locale (DOCUMENTED only;
robots-disallowed on the verified tenant, so the shape is pinned by
contract tests, not live measurement). Detail:
``GET {origin}/job/{slug}/{id}/`` (RMK) or ``/job/{urlTitle}/{id}-{locale}/``
(CSB) carries schema.org JobPosting microdata (VERIFIED).

Completeness is FULL only with proof per run: the RMK walk must reach
a terminal empty fragment with distinct collected ids exactly equal
to the stated ``/search/`` total; the CSB walk must exhaust every
locale to its ``totalJobs`` with no cross-locale duplicates. A
terminal RMK walk with no stated total is INDETERMINATE and raises
(closes nothing). One re-walk absorbs a single drift/mismatch; a
second mismatch leaves ``total_expected`` unmet so ingestion records
an incomplete listing. The CSB POST is single-attempt
(``post_read_only=False``, D08-03); credentials are stripped before
it (Phenom precedent). ``/talentcommunity/apply/`` is never fetched
(robots-disallowed class); the detail URL is the apply URL.

SuccessFactors is a Phenom downstream (D08-06): each posting records
``_sor`` evidence keyed on the requisition id (``customfield2`` /
``career_job_req_id``). The evidence is recorded only; host alone
never establishes identity and nothing merges here.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import urlsplit

import httpx
from lxml import etree

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "sapsuccessfactors"
MAX_PAGES = 400
MAX_JOBS = 100_000
MAX_LOCALES = 20
# B4 research: conditional platform cap of 25 requests/minute. The
# limiter takes the min of this cap and the 0.5 rps source default,
# so the cap binds at ~0.42 rps; declared honestly in DEP_C_16.
PLATFORM_RATE_CAP_PER_MIN = 25

# Frozen extraction contract v1 declaration (DEP-C-16, D08-05/D08-06).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (JobPosting microdata)",
    "detail_fetch_route": "job-page-microdata",
    "detail_budget_class": "high (1+N; 20/run claim-time, per-fetch)",
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; no shared core; "
        "platform conditional cap 25 requests/minute (B4 research) "
        "binds below the 0.5 rps source default at ~0.42 rps; strict "
        "spacing; per-tenant robots route selection mandatory)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent; JobPosting microdata absent -> "
        "transient once, then permanent; 403/401/429 -> blocked/"
        "rate-limited (run stops); 5xx/network -> transient; parse/"
        "schema drift -> permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant locales (search switcher / onboarding config)",
    "description_stability": "sha256 of microdata description",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "RMK stated-total identity reconciliation or CSB per-locale "
        "totalJobs exhaustion; indeterminate (no stated total) never "
        "closes; downstream occurrence only — never claims Phenom "
        "discovery-layer coverage"
    ),
}

_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_SLUG = r"[A-Za-z0-9][A-Za-z0-9\-_%]*"
_JOB_PATH = re.compile(rf"/job/{_SLUG}/([0-9]{{1,20}})(?:-[a-z]{{2}}_[A-Z]{{2}})?/?")
_LOCALE = re.compile(r"[a-z]{2}_[A-Z]{2}")
_LOCALE_IN_TEXT = re.compile(r"locale=([a-z]{2}_[A-Z]{2})")
# Stated-total patterns over visible search text, most specific first.
# Live-measured shape (uoguelph 2026-12-09): "Showing 1 to 20 of 52 Jobs".
_TOTAL_PATTERNS = (
    re.compile(r"Showing\s+\d[\d,]*\s+to\s+\d[\d,]*\s+of\s+(\d[\d,]*)", re.I),
    re.compile(r"\b\d[\d,]*\s*[-\u2013]\s*\d[\d,]*\s+of\s+(\d[\d,]*)\b", re.I),
    re.compile(r"\bof\s+(\d[\d,]*)\s+(?:jobs?|results?|openings?)\b", re.I),
    re.compile(r"\b(\d[\d,]*)\s+(?:jobs?|results?|openings?)\b", re.I),
)
_ZERO_PATTERN = re.compile(r"\bno\s+(?:jobs?|results?|openings?)\b", re.I)
_SF_MARKERS = ("tile-search-results", "jobposting", "j2w", "successfactors")


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False  # IP literals are not career-site hosts


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for a SuccessFactors career-site URL.

    The tenant key is the career-site origin host; ``/search/`` and
    ``/job/{slug}/{id}/`` suffixes strip to the origin. The host
    alone does not prove SuccessFactors — listing validates SF
    markers (T1) before any posting is trusted.
    """
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported SAP SuccessFactors career URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported SAP SuccessFactors career URL") from exc
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or parts.netloc != host  # rejects case/port/userinfo variants
        or not _valid_host(host)
        or not (parts.path in {"", "/", "/search", "/search/"} or _JOB_PATH.fullmatch(parts.path))
    ):
        raise ValueError("Unsupported SAP SuccessFactors career URL")
    return Tenant(host, f"https://{host}/")


@dataclass(frozen=True, slots=True, kw_only=True)
class SapSuccessFactorsPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _robots_allows(text: str, path: str) -> bool:
    """RFC 9309 longest-match evaluation for the ``*`` group.

    Copied from the Zoho evaluator (zohorecruit._robots_allows): the
    stdlib parser orphans rules after a blank line, which would read
    a disallowed route as allowed; this evaluator collects every
    rule under a ``User-agent: *`` group regardless of blank lines
    and lets the longest matching pattern decide (Allow wins ties).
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


def _sor(req: str | None) -> dict[str, object]:
    """Downstream-occurrence evidence (D08-06); record only, never merge."""
    return {
        "platform": PLATFORM,
        "requisition_id": req,
        "career_job_req_id": req,
        "identity_basis": "requisition-id" if req else "none",
        "sor": "downstream-occurrence",
    }


def _id_hash(external_id: str) -> int:
    return int.from_bytes(hashlib.sha256(external_id.encode()).digest()[:8], "big")


def _collapse(text: str) -> str:
    return " ".join(text.split())


def _elem_text(elem: Any) -> str:
    return _collapse("".join(elem.itertext()))


def _visible_text(tree: Any) -> str:
    parts = tree.xpath("//text()[not(ancestor::script) and not(ancestor::style)]")
    return _collapse(" ".join(str(p) for p in parts))


def _inner_html(elem: Any) -> str:
    chunks = [elem.text or ""]
    for child in elem:
        chunks.append(etree.tostring(child, encoding="unicode"))
    return "".join(chunks).strip()


def _parse_stated_total(text: str) -> int | None:
    for pattern in _TOTAL_PATTERNS:
        for match in pattern.finditer(text):
            value = int(match.group(1).replace(",", ""))
            if value <= MAX_JOBS:
                return value
    if _ZERO_PATTERN.search(text):
        return 0
    return None


def _parse_locales(html_text: str) -> list[str]:
    locales: list[str] = []
    for match in _LOCALE_IN_TEXT.finditer(html_text):
        locale = match.group(1)
        if locale not in locales:
            locales.append(locale)
            if len(locales) >= MAX_LOCALES:
                break
    return locales


def _job_id_from_path(path: str) -> str | None:
    match = _JOB_PATH.fullmatch(path)
    return match.group(1) if match else None


# -- cursor state --------------------------------------------------------


@dataclass(slots=True)
class _State:
    """Cursor state for one listing walk (JSON-encoded, strictly checked)."""

    route: str  # "rmk" | "csb"
    walk: int = 1
    # RMK fields
    startrow: int = 0
    stated_total: int | None = None
    # CSB fields
    locales: list[str] = field(default_factory=list)
    locale_index: int = 0
    page: int = 0
    locale_walk: int = 1
    totals: dict[str, int] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    # Per-locale global-digest contributions, so a locale re-walk can
    # subtract exactly what that locale added to n/xor/ssum.
    lxor: dict[str, int] = field(default_factory=dict)
    lssum: dict[str, int] = field(default_factory=dict)
    gcounts: dict[str, int] = field(default_factory=dict)
    # Walk-1 identity digest carried into an RMK re-walk: two walks
    # reconciling to the same digest prove the set even when a
    # wrap-around repeat marked the walk drifted.
    pdigest: list[int] = field(default_factory=list)
    # Shared identity digest + drift accounting
    n: int = 0
    xor: int = 0
    ssum: int = 0
    last_digest: str = ""
    drifted: bool = False
    pages: int = 0

    def encode(self) -> str:
        payload = {
            "v": 1,
            "route": self.route,
            "walk": self.walk,
            "startrow": self.startrow,
            "stated_total": self.stated_total,
            "locales": self.locales,
            "locale_index": self.locale_index,
            "page": self.page,
            "locale_walk": self.locale_walk,
            "totals": self.totals,
            "counts": self.counts,
            "lxor": self.lxor,
            "lssum": self.lssum,
            "gcounts": self.gcounts,
            "pdigest": self.pdigest,
            "n": self.n,
            "xor": self.xor,
            "ssum": self.ssum,
            "last_digest": self.last_digest,
            "drifted": self.drifted,
            "pages": self.pages,
        }
        return "sf1:" + json.dumps(payload, separators=(",", ":"), sort_keys=True)


def _decode_cursor(cursor: str) -> _State:
    if not cursor.startswith("sf1:"):
        raise ValueError("Invalid SAP SuccessFactors pagination cursor")
    try:
        payload = parse_json_bounded(cursor[4:])
    except (ValueError, TypeError, ConnectorParseError) as exc:
        raise ValueError("Invalid SAP SuccessFactors pagination cursor") from exc
    if not isinstance(payload, dict) or payload.get("v") != 1:
        raise ValueError("Invalid SAP SuccessFactors pagination cursor")

    def _int(key: str, lo: int, hi: int) -> int:
        value = payload.get(key)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError("Invalid SAP SuccessFactors pagination cursor")
        return value

    def _int_map(key: str, hi: int = MAX_JOBS) -> dict[str, int]:
        mapping = payload.get(key)
        if not isinstance(mapping, dict) or len(mapping) > MAX_LOCALES:
            raise ValueError("Invalid SAP SuccessFactors pagination cursor")
        out: dict[str, int] = {}
        for map_key, value in mapping.items():
            if (
                not isinstance(map_key, str)
                or not _LOCALE.fullmatch(map_key)
                or type(value) is not int
                or not 0 <= value <= hi
            ):
                raise ValueError("Invalid SAP SuccessFactors pagination cursor")
            out[map_key] = value
        return out

    route = payload.get("route")
    if route not in {"rmk", "csb"}:
        raise ValueError("Invalid SAP SuccessFactors pagination cursor")
    stated = payload.get("stated_total")
    if stated is not None and (type(stated) is not int or not 0 <= stated <= MAX_JOBS):
        raise ValueError("Invalid SAP SuccessFactors pagination cursor")
    locales = payload.get("locales")
    if (
        not isinstance(locales, list)
        or len(locales) > MAX_LOCALES
        or any(not isinstance(loc, str) or not _LOCALE.fullmatch(loc) for loc in locales)
        or len(set(locales)) != len(locales)
    ):
        raise ValueError("Invalid SAP SuccessFactors pagination cursor")
    last_digest = payload.get("last_digest")
    if not isinstance(last_digest, str) or len(last_digest) > 64:
        raise ValueError("Invalid SAP SuccessFactors pagination cursor")
    pdigest = payload.get("pdigest")
    if (
        not isinstance(pdigest, list)
        or len(pdigest) not in {0, 3}
        or any(type(v) is not int or not 0 <= v <= 2**64 - 1 for v in pdigest)
    ):
        raise ValueError("Invalid SAP SuccessFactors pagination cursor")
    state = _State(
        route=route,
        walk=_int("walk", 1, 2),
        startrow=_int("startrow", 0, MAX_JOBS),
        stated_total=stated,
        locales=list(locales),
        locale_index=_int("locale_index", 0, MAX_LOCALES),
        page=_int("page", 0, MAX_PAGES),
        locale_walk=_int("locale_walk", 1, 2),
        totals=_int_map("totals"),
        counts=_int_map("counts"),
        lxor=_int_map("lxor", 2**64 - 1),
        lssum=_int_map("lssum", 2**64 - 1),
        gcounts=_int_map("gcounts"),
        pdigest=list(pdigest),
        n=_int("n", 0, MAX_JOBS),
        xor=_int("xor", 0, 2**64 - 1),
        ssum=_int("ssum", 0, 2**64 - 1),
        last_digest=last_digest,
        drifted=payload.get("drifted") is True,
        pages=_int("pages", 0, MAX_PAGES),
    )
    if state.route == "csb" and (not state.locales or state.locale_index > len(state.locales)):
        raise ValueError("Invalid SAP SuccessFactors pagination cursor")
    return state


class SapSuccessFactorsConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._robots_cache: dict[str, str] = {}
        # Exact in-instance identity tracking (Workday precedent):
        # catches duplicate ids within a walk early. The proof does
        # not depend on it — counts plus ingestion's distinct-id
        # reconciliation remain authoritative across resumes.
        self._seen: dict[str, str] = {}

    # -- tenant identity -------------------------------------------------

    def _host(self, tenant: Tenant) -> str:
        host = discover_tenant(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or host != tenant.tenant_key
        ):
            raise ValueError("SAP SuccessFactors source and tenant do not match")
        locales = tenant.config.get("locales")
        if locales is not None and (
            not isinstance(locales, list)
            or len(locales) > MAX_LOCALES
            or any(not isinstance(loc, str) or not _LOCALE.fullmatch(loc) for loc in locales)
        ):
            raise ValueError("SAP SuccessFactors locales config is invalid")
        empty_verified = tenant.config.get("empty_verified")
        if empty_verified is not None and not isinstance(empty_verified, bool):
            raise ValueError("SAP SuccessFactors empty_verified config is invalid")
        return host

    def _config_locales(self, tenant: Tenant) -> list[str]:
        locales = tenant.config.get("locales")
        if not isinstance(locales, list):
            return []
        out: list[str] = []
        for loc in locales:
            if isinstance(loc, str) and loc not in out:
                out.append(loc)
        return out

    # -- robots ----------------------------------------------------------

    async def _robots_text(self, host: str) -> str:
        """Robots body for the host ("" when 404); fail closed otherwise."""
        if host in self._robots_cache:
            return self._robots_cache[host]
        try:
            response = await self.context.get(
                f"https://{host}/robots.txt",
                operation="sapsuccessfactors.robots",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                self._robots_cache[host] = ""
                return ""
            raise ConnectorParseError(
                "SAP SuccessFactors robots state unreadable: routes fail closed"
            ) from exc
        except httpx.HTTPError as exc:
            raise ConnectorParseError(
                "SAP SuccessFactors robots state unreadable: routes fail closed"
            ) from exc
        if response.status_code != 200:
            raise ConnectorParseError(
                "SAP SuccessFactors robots state unreadable: routes fail closed"
            )
        text = response.content.decode("utf-8", errors="replace")
        self._robots_cache[host] = text
        return text

    async def _routes(self, host: str) -> tuple[bool, bool, bool, bool]:
        """(tiles_allowed, csb_allowed, search_allowed, job_allowed)."""
        text = await self._robots_text(host)
        return (
            _robots_allows(text, "/tile-search-results/"),
            _robots_allows(text, "/services/recruiting/v1/jobs"),
            _robots_allows(text, "/search/"),
            _robots_allows(text, "/job/"),
        )

    # -- search page -----------------------------------------------------

    async def _search_page(self, host: str) -> tuple[int | None, list[str], bool, int]:
        """(stated_total, switcher locales, SF markers present, status)."""
        try:
            response = await self.context.get(
                f"https://{host}/search/",
                operation="sapsuccessfactors.search",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None, [], False, 404
            raise
        tree = parse_html_bounded(response.content)
        html_text = response.content.decode("utf-8", errors="replace")
        markers = any(marker in html_text.lower() for marker in _SF_MARKERS)
        return (
            _parse_stated_total(_visible_text(tree)),
            _parse_locales(html_text),
            markers,
            response.status_code,
        )

    # -- RMK tiles -------------------------------------------------------

    def _tile_field(self, tile: Any, suffix: str) -> str | None:
        elems = tile.xpath(f'.//*[contains(@id, "{suffix}")]')
        if not isinstance(elems, list) or not elems:
            return None
        desktop = [e for e in elems if "-desktop-" in (e.get("id") or "")]
        chosen = desktop[0] if desktop else elems[0]
        return _elem_text(chosen) or None

    def _tile_posting(
        self, tile: Any, host: str, href: str, job_id: str
    ) -> SapSuccessFactorsPosting:
        anchors = tile.xpath('.//a[contains(@class, "jobTitle-link")]')
        title = _elem_text(anchors[0]) if isinstance(anchors, list) and anchors else ""
        if not title:
            raise ConnectorParseError("SAP SuccessFactors tile has no title")
        path = urlsplit(href).path
        source_url = f"https://{host}{path}"
        location = self._tile_field(tile, "-section-location-value")
        req = self._tile_field(tile, "-section-customfield2-value")
        raw: dict[str, object] = {}
        if req:
            raw["requisition_id"] = req
            raw["_sor"] = _sor(req)
        return SapSuccessFactorsPosting(
            external_id=job_id,
            title=title,
            source_url=source_url,
            apply_urls=(source_url,),
            location_raw=location,
            raw=raw,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    def _parse_tiles(self, content: bytes, host: str) -> list[SapSuccessFactorsPosting]:
        """Parse one tile fragment; T3 on tiles without /job/ links."""
        # CSB-shell tenants return a doctype-only fragment body
        # (live talenteam shape: 16 bytes, "<!DOCTYPE html>"): zero
        # tiles, not malformed HTML.
        if not re.sub(rb"<!DOCTYPE[^>]*>", b"", content, flags=re.I).strip():
            return []
        tree = parse_html_bounded(content)
        tiles = tree.xpath('//li[contains(@class, "job-tile")]')
        if not isinstance(tiles, list):
            raise ConnectorParseError("Invalid SAP SuccessFactors tile fragment")
        postings: list[SapSuccessFactorsPosting] = []
        if tiles:
            for tile in tiles:
                href = tile.get("data-url")
                if not href:
                    raise ConnectorParseError("SAP SuccessFactors tile missing data-url")
                parts = urlsplit(href)
                if parts.hostname is not None and parts.hostname != host:
                    raise ConnectorParseError("SAP SuccessFactors tile leaves the tenant host")
                job_id = _job_id_from_path(parts.path)
                if job_id is None:
                    raise ConnectorParseError(
                        "SAP SuccessFactors tiles carry no parseable /job/ links"
                    )
                postings.append(self._tile_posting(tile, host, href, job_id))
            return postings
        anchors = tree.xpath('//a[contains(@class, "jobTitle-link")]')
        if isinstance(anchors, list):
            for anchor in anchors:
                href = anchor.get("href") or ""
                parts = urlsplit(href)
                if parts.hostname is not None and parts.hostname != host:
                    continue
                job_id = _job_id_from_path(parts.path)
                if job_id is None:
                    continue
                postings.append(self._tile_posting(anchor, host, href, job_id))
        return postings

    async def _fetch_tiles(
        self, host: str, startrow: int
    ) -> tuple[list[SapSuccessFactorsPosting], int]:
        response = await self.context.get(
            f"https://{host}/tile-search-results/?startrow={startrow}",
            operation="sapsuccessfactors.tiles",
            public_read=True,
        )
        return self._parse_tiles(response.content, host), response.status_code

    def _absorb(
        self,
        state: _State,
        postings: list[SapSuccessFactorsPosting],
        bucket: str,
        *,
        beyond_end: bool = False,
    ) -> tuple[int, int]:
        """Fold a page into the walk digest.

        Returns (global-new ids, bucket-new ids). A bucket-new id is
        new to this bucket (CSB locale) even when another bucket saw
        it first; the global digest counts each id once. Any repeat
        is drift, never double-counted globally — except on a
        beyond-end RMK probe (startrow >= stated total), where the
        live server wraps to the first tiles instead of returning an
        empty fragment (measured uoguelph 2026-12-09): repeats there
        confirm the terminal, they are not board churn.
        """
        new_ids = 0
        bucket_new = 0
        page_ids: list[str] = []
        locale = bucket.removeprefix("csb:") if bucket.startswith("csb:") else None
        for posting in postings:
            page_ids.append(posting.external_id)
            fingerprint = f"{bucket}|{posting.title}|{posting.source_url}"
            prior = self._seen.get(posting.external_id)
            if prior is not None:
                # Duplicate id within the walk (or cross-locale on
                # CSB): drift, never double-counted globally.
                if not beyond_end:
                    state.drifted = True
                if not prior.startswith(f"{bucket}|"):
                    bucket_new += 1
                continue
            self._seen[posting.external_id] = fingerprint
            digest = _id_hash(posting.external_id)
            state.n += 1
            state.xor ^= digest
            state.ssum = (state.ssum + digest) % 2**64
            if locale is not None:
                state.lxor[locale] = state.lxor.get(locale, 0) ^ digest
                state.lssum[locale] = (state.lssum.get(locale, 0) + digest) % 2**64
                state.gcounts[locale] = state.gcounts.get(locale, 0) + 1
            new_ids += 1
            bucket_new += 1
        if state.n > MAX_JOBS:
            raise ConnectorParseError("SAP SuccessFactors listing exceeds job bound")
        page_digest = hashlib.sha256(",".join(sorted(page_ids)).encode()).hexdigest()[:16]
        if postings and page_digest == state.last_digest and not beyond_end:
            state.drifted = True  # wrap-around page repeat
        state.last_digest = page_digest
        return new_ids, bucket_new

    def _rmk_finish(
        self, state: _State, postings: list[SapSuccessFactorsPosting], status: int
    ) -> ListingPage:
        """Terminal RMK page: proof, one re-walk, or incomplete final."""
        if state.stated_total is None:
            raise ConnectorParseError(
                "SAP SuccessFactors listing indeterminate: no stated total"
            )
        digest = [state.n, state.xor, state.ssum]
        complete = state.n == state.stated_total and (
            not state.drifted or digest == state.pdigest
        )
        if complete:
            return ListingPage(
                tuple(postings), is_last=True,
                total_expected=state.stated_total, http_status=status,
            )
        if state.walk == 1:
            self._seen = {}
            rewalk = _State(
                route="rmk", walk=2, stated_total=state.stated_total, pdigest=digest
            )
            return ListingPage(
                tuple(postings), next_cursor=rewalk.encode(), is_last=False,
                total_expected=state.stated_total, http_status=status,
            )
        return ListingPage(
            tuple(postings), is_last=True,
            total_expected=state.stated_total, http_status=status,
        )

    def _rmk_process(
        self, state: _State, postings: list[SapSuccessFactorsPosting], status: int
    ) -> ListingPage:
        state.pages += 1
        if state.pages > MAX_PAGES:
            raise ConnectorParseError("SAP SuccessFactors tile walk exceeds page bound")
        if not postings:
            return self._rmk_finish(state, [], status)
        beyond_end = (
            state.stated_total is not None and state.startrow >= state.stated_total
        )
        prior_digest = state.last_digest
        new_ids, _bucket_new = self._absorb(state, postings, "rmk", beyond_end=beyond_end)
        repeated = state.last_digest == prior_digest and prior_digest != ""
        if new_ids == 0 or repeated:
            # No progress: terminal (empty page, wrap repeat, or a
            # beyond-end probe that only repeats seen ids).
            return self._rmk_finish(state, postings, status)
        if beyond_end:
            # New ids past the stated total: the board grew mid-walk.
            state.drifted = True
            return self._rmk_finish(state, postings, status)
        advanced = replace(state, startrow=state.startrow + len(postings))
        return ListingPage(
            tuple(postings), next_cursor=advanced.encode(), is_last=False,
            total_expected=state.stated_total, http_status=status,
        )

    async def _rmk_page(self, host: str, state: _State) -> ListingPage:
        postings, status = await self._fetch_tiles(host, state.startrow)
        return self._rmk_process(state, postings, status)

    # -- CSB JSON (DOCUMENTED shape) -------------------------------------

    def _strip_client_credentials(self) -> None:
        """Public-read posture for the POST (no credentials, WS-F)."""
        client = self.context.client
        for name in list(client.headers):
            if name.lower() not in {"user-agent", "accept"}:
                client.headers.pop(name, None)
        client.cookies.clear()

    def _csb_posting(
        self, job: dict[str, Any], host: str, locale: str
    ) -> SapSuccessFactorsPosting:
        raw_id = job.get("id")
        if type(raw_id) is int:
            if raw_id <= 0:
                raise ConnectorParseError("Invalid SAP SuccessFactors CSB id")
            job_id = str(raw_id)
        elif isinstance(raw_id, str) and re.fullmatch(r"[0-9]{1,20}", raw_id):
            job_id = raw_id
        else:
            raise ConnectorParseError("Invalid SAP SuccessFactors CSB id")
        title = job.get("unifiedStandardTitle")
        if not isinstance(title, str) or not title.strip():
            raise ConnectorParseError("Missing SAP SuccessFactors CSB title")
        url_title = job.get("urlTitle") or job.get("unifiedUrlTitle")
        if not isinstance(url_title, str) or not re.fullmatch(_SLUG, url_title):
            raise ConnectorParseError("Missing SAP SuccessFactors CSB urlTitle")
        location_value = job.get("jobLocationShort")
        location: str | None = None
        if isinstance(location_value, list):
            parts = [p.strip() for p in location_value if isinstance(p, str) and p.strip()]
            if len(parts) != len(location_value):
                raise ConnectorParseError("Invalid SAP SuccessFactors CSB location")
            location = ", ".join(parts) or None
        elif isinstance(location_value, str):
            location = location_value.strip() or None
        elif location_value is not None:
            raise ConnectorParseError("Invalid SAP SuccessFactors CSB location")
        start = job.get("unifiedStandardStart")
        posted = start.strip() if isinstance(start, str) and start.strip() else None
        if start is not None and not isinstance(start, str):
            raise ConnectorParseError("Invalid SAP SuccessFactors CSB start date")
        source_url = f"https://{host}/job/{url_title}/{job_id}-{locale}/"
        return SapSuccessFactorsPosting(
            external_id=job_id,
            title=title.strip(),
            source_url=source_url,
            apply_urls=(source_url,),
            location_raw=location,
            posted_at_raw=posted,
            raw=job,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    async def _csb_page(self, host: str, state: _State) -> ListingPage:
        if state.locale_index >= len(state.locales):
            return self._csb_finish(state, [], 200)
        locale = state.locales[state.locale_index]
        state.pages += 1
        if state.pages > MAX_PAGES:
            raise ConnectorParseError("SAP SuccessFactors CSB walk exceeds page bound")
        self._strip_client_credentials()
        response = await self.context.post(
            f"https://{host}/services/recruiting/v1/jobs",
            operation="sapsuccessfactors.csb",
            post_read_only=False,  # D08-03: single attempt, no auto-retry
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Origin": f"https://{host}",
                "Referer": f"https://{host}/search/",
            },
            json={
                "locale": locale,
                "pageNumber": state.page,
                "keywords": "",
                "location": "",
                "facetFilters": {},
            },
        )
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a SAP SuccessFactors CSB JSON object")
        total = data.get("totalJobs")
        if type(total) is not int or not 0 <= total <= MAX_JOBS:
            raise ConnectorParseError("SAP SuccessFactors CSB response has no totalJobs")
        rows = data.get("jobSearchResult")
        if not isinstance(rows, list):
            raise ConnectorParseError("SAP SuccessFactors CSB response has no jobSearchResult")
        postings: list[SapSuccessFactorsPosting] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ConnectorParseError("Invalid SAP SuccessFactors CSB job row")
            postings.append(self._csb_posting(row, host, locale))

        known_total = state.totals.get(locale)
        if known_total is not None and total != known_total:
            # totalJobs moved mid-locale: re-walk this locale once.
            if state.locale_walk == 1:
                self._seen = {
                    key: value
                    for key, value in self._seen.items()
                    if not value.startswith(f"csb:{locale}|")
                }
                retry = replace(
                    state, page=0, locale_walk=2,
                    totals={**state.totals, locale: total},
                    counts={**state.counts, locale: 0},
                    n=state.n - state.gcounts.get(locale, 0),
                    xor=state.xor ^ state.lxor.get(locale, 0),
                    ssum=(state.ssum - state.lssum.get(locale, 0)) % 2**64,
                    lxor={**state.lxor, locale: 0},
                    lssum={**state.lssum, locale: 0},
                    gcounts={**state.gcounts, locale: 0},
                )
                return ListingPage(
                    tuple(postings), next_cursor=retry.encode(), is_last=False,
                    total_expected=sum(retry.totals.values()),
                    http_status=response.status_code,
                )
            state.drifted = True
        # totals[] freezes the first-observed totalJobs of this locale
        # attempt; total_expected reconciles against the frozen sum.
        if known_total is None:
            state.totals[locale] = total
        before = state.counts.get(locale, 0)
        _new_ids, bucket_new = self._absorb(state, postings, f"csb:{locale}")
        locale_count = before + bucket_new
        state.counts[locale] = locale_count
        locale_done = locale_count >= total or not postings
        if not locale_done:
            advanced = replace(state, page=state.page + 1)
            return ListingPage(
                tuple(postings), next_cursor=advanced.encode(), is_last=False,
                total_expected=sum(state.totals.values()),
                http_status=response.status_code,
            )
        if locale_count != state.totals[locale]:
            state.drifted = True
        if state.locale_index + 1 < len(state.locales):
            advanced = replace(
                state, locale_index=state.locale_index + 1, page=0, locale_walk=1
            )
            return ListingPage(
                tuple(postings), next_cursor=advanced.encode(), is_last=False,
                total_expected=sum(state.totals.values()),
                http_status=response.status_code,
            )
        return self._csb_finish(state, postings, response.status_code)

    def _csb_finish(
        self, state: _State, postings: list[SapSuccessFactorsPosting], status: int
    ) -> ListingPage:
        # total_expected is the sum of per-locale totals; any drift or
        # shortfall leaves it unmet, so ingestion closes nothing.
        return ListingPage(
            tuple(postings), is_last=True,
            total_expected=sum(state.totals.values()), http_status=status,
        )

    # -- listing driver ----------------------------------------------------

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        if cursor is not None:
            state = _decode_cursor(cursor)
            if state.route == "rmk":
                return await self._rmk_page(host, state)
            return await self._csb_page(host, state)

        tiles_allowed, csb_allowed, search_allowed, job_allowed = await self._routes(host)
        if not job_allowed:
            raise ConnectorParseError(
                "SAP SuccessFactors detail route is robots-disallowed: fail closed"
            )
        stated_total: int | None = None
        switcher_locales: list[str] = []
        markers = False
        search_status = 200
        if search_allowed:
            stated_total, switcher_locales, markers, search_status = await self._search_page(host)

        if tiles_allowed:
            postings, status = await self._fetch_tiles(host, 0)
            if postings:
                state = _State(route="rmk", stated_total=stated_total)
                return self._rmk_process(state, postings, status)
            # Zero tiles on the first probe.
            if search_allowed and search_status == 200 and not markers:
                raise ConnectorParseError(
                    "SAP SuccessFactors tenant invalid: no tiles and no SF markers"
                )
            if stated_total == 0:
                return ListingPage((), is_last=True, total_expected=0, http_status=status)
            if stated_total is not None and stated_total > 0:
                state = _State(route="rmk", stated_total=stated_total)
                return self._rmk_process(state, [], status)
            if csb_allowed:
                return await self._start_csb(host, tenant, switcher_locales)
            if tenant.config.get("empty_verified") is True and markers:
                return ListingPage((), is_last=True, total_expected=0, http_status=status)
            raise ConnectorParseError(
                "SAP SuccessFactors listing indeterminate: no stated total"
            )
        if csb_allowed:
            return await self._start_csb(host, tenant, switcher_locales)
        raise ConnectorParseError(
            "SAP SuccessFactors listing routes are robots-disallowed: fail closed"
        )

    async def _start_csb(
        self, host: str, tenant: Tenant, switcher_locales: list[str]
    ) -> ListingPage:
        locales = self._config_locales(tenant) or switcher_locales
        if not locales:
            raise ConnectorParseError(
                "SAP SuccessFactors listing indeterminate: CSB locale set unknown"
            )
        state = _State(route="csb", locales=locales[:MAX_LOCALES])
        return await self._csb_page(host, state)

    # -- detail ------------------------------------------------------------

    async def fetch_detail(
        self, tenant: Tenant, posting: RawPosting
    ) -> SapSuccessFactorsPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, SapSuccessFactorsPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(r"[0-9]{1,20}", posting.external_id)
        ):
            raise ValueError("SAP SuccessFactors detail requires a posting of this source")
        parts = urlsplit(posting.source_url)
        url_id = _job_id_from_path(parts.path) if parts.hostname == host else None
        if url_id != posting.external_id:
            raise ValueError("SAP SuccessFactors detail URL does not name this posting")
        if not _robots_allows(await self._robots_text(host), "/job/"):
            raise ConnectorParseError(
                "SAP SuccessFactors detail route is robots-disallowed: fail closed"
            )
        response = await self.context.get(
            posting.source_url,
            operation="sapsuccessfactors.detail",
            public_read=True,
        )
        tree = parse_html_bounded(response.content)
        scopes = tree.xpath('//*[@itemscope and contains(@itemtype, "JobPosting")]')
        if not isinstance(scopes, list) or not scopes:
            raise ConnectorParseError("SAP SuccessFactors detail has no JobPosting microdata")
        scope = scopes[0]

        titles = scope.xpath('.//*[@itemprop="title"]')
        title = _elem_text(titles[0]) if isinstance(titles, list) and titles else ""
        if not title:
            raise ConnectorParseError("SAP SuccessFactors detail has no microdata title")

        description = ""
        descs = scope.xpath('.//*[@itemprop="description"]')
        if isinstance(descs, list) and descs:
            description = _inner_html(descs[0]) or _elem_text(descs[0])
        if not _collapse(re.sub(r"<[^>]+>", " ", description)):
            blocks = scope.xpath('.//*[contains(@class, "jobDisplay")]')
            if isinstance(blocks, list) and blocks:
                description = _inner_html(blocks[0])
        if not _collapse(re.sub(r"<[^>]+>", " ", description)):
            raise ConnectorParseError("SAP SuccessFactors detail has no description")

        def _meta(prop: str) -> str | None:
            elems = scope.xpath(f'.//meta[@itemprop="{prop}"]')
            if isinstance(elems, list) and elems:
                content = elems[0].get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
            return None

        company = _meta("hiringOrganization")
        if company is None:
            orgs = scope.xpath('.//*[@itemprop="hiringOrganization"]//*[@itemprop="name"]')
            if isinstance(orgs, list) and orgs:
                company = _elem_text(orgs[0]) or None
        address_parts = [
            _meta("addressLocality"),
            _meta("addressRegion"),
            _meta("addressCountry"),
            _meta("postalCode"),
        ]
        location = ", ".join(p for p in address_parts if p) or None
        if location is None:
            loc_elems = scope.xpath('.//*[@id="job-location"]')
            if isinstance(loc_elems, list) and loc_elems:
                location = _elem_text(loc_elems[0]) or None
        req_elems = scope.xpath('.//*[@data-careersite-propertyid="customfield2"]')
        req = _elem_text(req_elems[0]) if isinstance(req_elems, list) and req_elems else None
        posted = _meta("datePosted")

        raw: dict[str, object] = dict(posting.raw)
        if req:
            raw["requisition_id"] = req
        raw["_sor"] = _sor(req)
        if posted:
            raw["datePosted"] = posted
        if company:
            raw["hiringOrganization"] = company
        return replace(
            posting,
            title=title,
            description_html=description,
            posted_at_raw=posted if posted is not None else posting.posted_at_raw,
            company_raw=company,
            location_raw=location if location is not None else posting.location_raw,
            apply_urls=(posting.source_url,),
            raw=raw,
        )


__all__ = [
    "DEP_C_16",
    "MAX_JOBS",
    "MAX_LOCALES",
    "MAX_PAGES",
    "PLATFORM",
    "PLATFORM_RATE_CAP_PER_MIN",
    "SapSuccessFactorsConnector",
    "SapSuccessFactorsPosting",
    "discover_tenant",
]
