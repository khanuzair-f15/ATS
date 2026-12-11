"""Public Oracle Taleo Enterprise (TEE) careersection search.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/taleo.md``; JI-PROMPT-2026-12-08-08
Slice 3): the public career section's own session-bound REST search.
``GET /careersection/{section}/jobsearch.ftl?lang=en`` sets session
cookies and carries the per-section ``portalNo`` in its page config;
``POST /careersection/rest/jobboard/searchjobs?lang=en&portal={portalNo}``
with that session and mandatory ``tz``/``tzname`` headers (missing ``tz``
→ HTTP 500, DOCUMENTED) returns pages of 25 rows
``{requisitionList: [{jobId, contestNo, column: [...], linkedColumn,
locationsColumns}], pagingData: {currentPageNo, pageSize, totalCount}}``.
Descriptions live only on the detail page
``GET /careersection/{section}/jobdetail.ftl?job={contestNo}&lang=en``,
URL-encoded HTML after the ``!*!`` separator of the hidden
``initialHistory`` input. The section sitemap
``GET /careersection/sitemap.jss?portalCode={section}&lang=en``
enumerates the section's job set (VERIFIED 2,157 locs on HDR).

Session containment (W1B-M7): the session is bootstrapped per run from
a credential-stripped client, cookies stay in the host-scoped client
jar for this tenant host only, redirects are never followed (a 3xx on
any Taleo surface is an identity failure, so no cookie or header can
cross origins — A23), destinations are validated/pinned by the shared
context on every hop (A24), and the jar is cleared when the listing
completes. Session cookies are never logged or persisted. The search
POST is single-attempt: read-only semantics are not yet verified and
recorded with coordinator approval (D08-03), so ``post_read_only`` is
deliberately not set; deliberate repeated measurements during live
verification are not automatic retries.

Completeness is the weakest oracle of Wave 1b and is labelled as such.
``totalCount`` is unreliable (search counts requisitions it never
serves; pages run short/empty before it) and is never an oracle. FULL
requires the sitemap-union proof end-to-end (D08-07): the sitemap is
fetched 200/well-formed at walk start *and* re-fetched at walk end
with an identical contestNo set (stable enumeration), the search walk
terminates on two consecutive pages yielding zero new contestNos past
the page implied by the largest observed ``totalCount`` (rows
reappearing across pages are DOCUMENTED Taleo behaviour — identical
repeats are deduplicated by identity and counted as overlaps, while a
repeat with conflicting fields is drift and fails the run), every
sitemap contestNo is present in the emitted set (sitemap-only ids are
detail-resolved inside the listing under a hard bound, JobKit-style),
and identities reconcile exactly (no cross-host locs). Count equality alone
never authorizes closures; generic ingestion still reconciles
``total_expected`` against distinct discovered ids. Any shortfall,
drift, unresolved sitemap id, or session/portal scrape failure raises
:class:`ConnectorParseError` — the run is INCOMPLETE and closes
nothing. An empty board is FULL only on a verified section (bootstrap
200 + portalNo + sitemap 0 locs + search 0); a wrong section
404s/redirects/fails the portal scrape and is indeterminate, never an
empty board (W1B-M3 traps T1-T3).

Column sets are tenant-configured per section and can vary by UA, so
the UA is the context's pinned honest UA and columns are profiled per
section at runtime: ``linkedColumn`` names the title column,
``locationsColumns`` the location columns (JSON-string arrays), and
the date column is the remaining column whose values match the
verified date shape; a tenant ``column_profile`` config may pin
indices explicitly (onboarding profile). Profiling is fail-closed: an
unidentifiable title column, a ``linkedColumn`` that drifts between
rows/pages, or a row width that changes mid-walk is a parse failure
(A15 contract tests pin the consumed shape). Employment type, salary
and remote class have no verified structured source and stay ``None``
unless a column profile maps an employment column. Taleo Business
Edition (``{slug}.tbe.taleo.net``) is a separate adapter, deferred by
Uzair 2026-12-08 — TBE hosts are rejected by discovery. Custom-domain
fronts are not discovered here; they onboard only with a verified
careersection URL via coordinator registry work.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import re
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import parse_qs, unquote_plus, urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded, parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "taleo"
PAGE_SIZE = 25
# Runaway guards: verified boards are ~2k postings; the walk must still
# fail closed rather than page forever on a hostile/broken tenant.
MAX_TOTAL = 100_000
MAX_PAGES = MAX_TOTAL // PAGE_SIZE + 5
# Sitemap-only ids are detail-resolved inside the listing (JobKit
# precedent); beyond this bound the union cannot be proven in-run.
MAX_SITEMAP_ONLY_RESOLUTIONS = 500
# Track B B4 conditional cap (activation-time encoding, D08-05):
# Taleo 25,000 requests/day. Declared here; the limiter encodes it.
DAILY_CAP = 25_000

# Frozen extraction contract v1 declaration (DEP-C-16, D08-05).
# rate_domain reconciled to Track B's Gate 1B/B8 contract: source +
# host + platform domains admit every request (bootstrap GET, search
# POST, sitemap GET, detail GET); Taleo is not a self-hosted platform,
# so the platform domain applies; no shared-core domain; strict
# spacing at the 0.5 rps initial default with the 25,000/day
# conditional cap encoded at activation; no vendor crawl-delay
# published (per-tenant robots read each run may only tighten);
# redirects are never followed (3xx = identity failure, no hop
# admitted); the search POST is single-attempt until read-only
# semantics are verified and coordinator-approved (D08-03), GET
# retries re-reserve per attempt.
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html",
    "detail_fetch_route": "jobdetail.ftl initialHistory decode",
    "detail_budget_class": (
        "high (every posting detail-required; sitemap-only ids "
        "detail-resolved in-listing under bound; 20/run claim-time "
        "budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; no shared core; "
        "strict spacing 0.5 rps initial; 25,000/day conditional cap "
        "at activation; POST single-attempt)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent; 403/401/429 -> blocked/rate-limited "
        "(run stops); 5xx/network -> transient; detail decode failure -> "
        "transient; sitemap id unresolvable -> permanent + run INCOMPLETE; "
        "parse/schema drift -> permanent-for-run (A15)"
    ),
    "description_languages": "lang query param (en verified; per-tenant section language)",
    "description_stability": (
        "sha256 of decoded initialHistory description HTML after "
        "session-token canonicalization (jsessionid stripped); "
        "downstream hashes normalized text"
    ),
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "sitemap-union proof (sitemap set stable across walk, search "
        "walk terminated, every sitemap id emitted); totalCount never "
        "an oracle; FULL only on exact identity reconciliation"
    ),
}

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"(?P<tenant>{_LABEL})\.taleo\.net")
_SECTION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_CONTEST_NO = re.compile(r"[0-9]{1,19}")
_PORTAL_NO = re.compile(r"portalNo:\s*'([0-9]{1,19})'")
_PORTAL_QS = re.compile(r"portal=([0-9]{1,19})")
_DATE_VALUE = re.compile(
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2}, \d{4}"
    r"|\d{4}-\d{2}-\d{2}"
)
_INITIAL_HISTORY = re.compile(
    r"<input[^>]*\bname=\"initialHistory\"[^>]*\bvalue=\"([^\"]*)\"", re.IGNORECASE
)
_TITLE_TAG = re.compile(r"<title[^>]*>([^<]{1,300})</title>", re.IGNORECASE)
_RESERVED = {"www", "api"}


def _canonical_entry(tenant: str, section: str) -> str:
    return f"https://{tenant}.taleo.net/careersection/{section}/jobsearch.ftl?lang=en"


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported Taleo Enterprise careersection URLs.

    Accepts ``https://{tenant}.taleo.net/careersection/{section}/...``
    (section root, ``jobsearch.ftl`` or ``jobdetail.ftl``). TBE hosts
    (``{slug}.tbe.taleo.net``) never match the single-label host rule —
    the TBE adapter is deferred. Section and tenant come from the URL
    itself, never guessed.
    """
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Taleo careersection URL") from exc
    host_match = _HOST.fullmatch(parts.hostname or "")
    segments = [s for s in parts.path.split("/") if s]
    if (
        parts.scheme != "https"
        or not host_match
        or host_match["tenant"] in _RESERVED
        or parts.netloc != parts.hostname
        or parts.port is not None
        or parts.username is not None
        or parts.password is not None
        or parts.fragment
        or "\\" in url
        or len(segments) not in (2, 3)
        or segments[0] != "careersection"
        or not _SECTION.fullmatch(segments[1])
        or (len(segments) == 3 and segments[2] not in ("jobsearch.ftl", "jobdetail.ftl"))
    ):
        raise ValueError("Unsupported Taleo careersection URL")
    query = parse_qs(parts.query)
    if set(query) - {"lang", "job"}:
        raise ValueError("Unsupported Taleo careersection URL")
    lang = query.get("lang") or []
    if lang and (len(lang) != 1 or lang[0] != "en"):
        raise ValueError("Unsupported Taleo careersection URL")
    job = query.get("job") or []
    if job and (len(job) != 1 or not _CONTEST_NO.fullmatch(job[0])):
        raise ValueError("Unsupported Taleo careersection URL")
    tenant_label, section = host_match["tenant"], segments[1]
    return Tenant(f"{tenant_label}:{section}", _canonical_entry(tenant_label, section))


@dataclass(frozen=True, slots=True, kw_only=True)
class TaleoPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


@dataclass(frozen=True, slots=True)
class _ColumnProfile:
    title_idx: int
    location_idxs: tuple[int, ...]
    date_idx: int | None
    employment_idx: int | None
    width: int


@dataclass(frozen=True, slots=True)
class _Walk:
    page: int
    stale_streak: int = 0
    max_total: int = 0
    count: int = 0
    overlaps: int = 0
    xor_digest: int = 0
    sum_digest: int = 0

    def encode(self) -> str:
        return (
            f"v2.{self.page}.{self.stale_streak}.{self.max_total}."
            f"{self.count}.{self.overlaps}.{self.xor_digest}.{self.sum_digest}"
        )

    @staticmethod
    def decode(cursor: str) -> _Walk:
        parts = cursor.split(".")
        if len(parts) != 8 or parts[0] != "v2":
            raise ValueError("Invalid Taleo cursor")
        try:
            page, stale_streak, max_total, count, overlaps, xor_digest, sum_digest = (
                int(p) for p in parts[1:]
            )
        except ValueError as exc:
            raise ValueError("Invalid Taleo cursor") from exc
        if not (
            1 <= page <= MAX_PAGES
            and 0 <= stale_streak <= 2
            and 0 <= max_total <= MAX_TOTAL
            and 0 <= count <= MAX_TOTAL
            and 0 <= overlaps <= MAX_TOTAL
        ):
            raise ValueError("Invalid Taleo cursor")
        return _Walk(page, stale_streak, max_total, count, overlaps, xor_digest, sum_digest)


def _id_hash(external_id: str) -> int:
    return int.from_bytes(hashlib.sha256(external_id.encode()).digest()[:8], "big")


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Taleo text field")
    return value.strip() or None


def _contest_no(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ConnectorParseError("Invalid Taleo contestNo")
    text = str(value).strip()
    if not _CONTEST_NO.fullmatch(text):
        raise ConnectorParseError("Invalid Taleo contestNo")
    return text


def _localname(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child_text(entry: Any, name: str) -> str | None:
    for child in entry:
        if _localname(child.tag) == name:
            text = child.text
            return text.strip() if isinstance(text, str) and text.strip() else None
    return None


def _robots_allows(text: str, path: str) -> bool:
    """RFC 9309 longest-match evaluation for the ``*`` group.

    Mirrors the Zoho evaluator: rules are collected under a
    ``User-agent: *`` group regardless of blank lines and the longest
    matching pattern decides (Allow wins ties).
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


def _cfg_int(value: object) -> int:
    if type(value) is not int:
        raise ConnectorParseError("Invalid Taleo column_profile config")
    return value


def _configured_profile(configured: dict[str, Any], width: int) -> _ColumnProfile:
    locations = configured.get("location_idxs")
    if not isinstance(locations, list):
        raise ConnectorParseError("Invalid Taleo column_profile config")
    date_value = configured.get("date_idx")
    employment_value = configured.get("employment_idx")
    return _ColumnProfile(
        title_idx=_cfg_int(configured.get("title_idx")),
        location_idxs=tuple(_cfg_int(i) for i in locations),
        date_idx=_cfg_int(date_value) if date_value is not None else None,
        employment_idx=_cfg_int(employment_value) if employment_value is not None else None,
        width=width,
    )


# Session-varying fragments measured live (Wave 1b slice 3): the same
# posting decoded to equal length but a different sha256 across
# sessions. Java-stack session ids ride in description links as
# ``;jsessionid=`` path params or ``jsessionid``/``sessionid`` query
# params; they are not job content, so canonicalization strips them
# before the description is hashed or stored.
_JSESSIONID_PATH = re.compile(r";jsessionid=[^\"'&?#<>\s]+", re.IGNORECASE)
_SESSION_QUERY_FIRST = re.compile(r"\?(?:jsessionid|sessionid)=[^\"'&<>\s]*&", re.IGNORECASE)
_SESSION_QUERY = re.compile(r"[?&](?:jsessionid|sessionid)=[^\"'&<>\s]*", re.IGNORECASE)


def _canonicalize_description(description: str) -> str:
    """Strip session-varying tokens so identical jobs hash identically."""
    description = _JSESSIONID_PATH.sub("", description)
    description = _SESSION_QUERY_FIRST.sub("?", description)
    return _SESSION_QUERY.sub("", description)


def _decode_initial_history(html_text: str) -> str:
    """Decode the description HTML from the hidden initialHistory input.

    The value is URL-encoded HTML after the ``!*!`` separator
    (DOCUMENTED; carrier VERIFIED 2026-12-07). Extraction is a regex
    over the A21 byte-bounded body — no HTML tree is materialized, so
    A22 tree bounds do not apply here; A22 remains partial overall
    (D08-04) and this path adds no unbounded parse. Decoding uses
    form semantics (``unquote_plus``): a conformant encoder never
    emits a raw ``+`` for a literal plus, so ``+`` is a space and
    ``%2B`` stays a plus. The decoded HTML is canonicalized to strip
    session-varying tokens (see ``_canonicalize_description``).
    """
    match = _INITIAL_HISTORY.search(html_text)
    if not match:
        raise ConnectorParseError("Taleo detail initialHistory missing")
    value = html_lib.unescape(match.group(1))
    separator = value.find("!*!")
    if separator < 0:
        raise ConnectorParseError("Taleo detail initialHistory separator missing")
    description = _canonicalize_description(unquote_plus(value[separator + 3 :])).strip()
    if not description:
        raise ConnectorParseError("Taleo detail description empty")
    return description


class TaleoConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._portal_no: str | None = None
        self._profile: _ColumnProfile | None = None
        self._sitemap_ids: set[str] | None = None
        self._seen_ids: set[str] = set()
        self._seen_postings: dict[str, TaleoPosting] = {}
        self._robots_checked = False

    # -- identity / session ---------------------------------------------

    def _identity(self, tenant: Tenant) -> tuple[str, str]:
        discovered = discover_tenant(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered.tenant_key != tenant.tenant_key
        ):
            raise ValueError("Taleo source and tenant do not match")
        tenant_label, section = tenant.tenant_key.split(":")
        return tenant_label, section

    def _strip_client_credentials(self) -> None:
        """Public-read posture: no source credentials enter the session.

        Drops every client header except User-Agent/Accept and clears
        cookies, so the only session state is the cookie jar Taleo
        itself sets for this tenant host during this run (W1B-M7).
        """
        client = self.context.client
        for name in list(client.headers):
            if name.lower() not in {"user-agent", "accept"}:
                client.headers.pop(name, None)
        client.cookies.clear()

    def _clear_session(self) -> None:
        self._portal_no = None
        try:
            self.context.client.cookies.clear()
        except RuntimeError:
            pass

    async def _robots_gate(self, tenant_label: str, section: str) -> None:
        """Fail closed unless robots allows the careersection paths."""
        if self._robots_checked:
            return
        try:
            response = await self.context.get(
                f"https://{tenant_label}.taleo.net/robots.txt",
                operation="taleo.robots",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                self._robots_checked = True
                return  # No robots restrictions are published.
            raise ConnectorParseError("Taleo robots state unreadable: routes fail closed") from exc
        if response.status_code != 200:
            raise ConnectorParseError("Taleo robots state unreadable: routes fail closed")
        text = response.content.decode("utf-8", errors="replace")
        for path in (
            f"/careersection/{section}/jobsearch.ftl",
            "/careersection/rest/jobboard/searchjobs",
            "/careersection/sitemap.jss",
            f"/careersection/{section}/jobdetail.ftl",
        ):
            if not _robots_allows(text, path):
                raise ConnectorParseError(f"Taleo route {path} is robots-disallowed")
        self._robots_checked = True

    async def _bootstrap_session(self, tenant: Tenant) -> str:
        """GET jobsearch.ftl: session cookies + portalNo scrape.

        A redirect, a non-200, or a missing portalNo means the
        section does not resolve as a Taleo board — indeterminate,
        never an empty board (T1).
        """
        tenant_label, section = self._identity(tenant)
        await self._robots_gate(tenant_label, section)
        self._strip_client_credentials()
        response = await self.context.get(
            _canonical_entry(tenant_label, section),
            operation="taleo.bootstrap",
            headers={"Accept": "text/html,application/xhtml+xml"},
            follow_redirects=False,
        )
        if 300 <= response.status_code < 400:
            raise ConnectorParseError("Taleo bootstrap redirect: invalid tenant/section")
        response.raise_for_status()
        try:
            page = response.content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConnectorParseError("Taleo bootstrap is not UTF-8 HTML") from exc
        match = _PORTAL_NO.search(page) or _PORTAL_QS.search(page)
        if not match:
            raise ConnectorParseError("Taleo portalNo scrape failed")
        self._portal_no = match.group(1)
        return self._portal_no

    # -- sitemap ----------------------------------------------------------

    async def _sitemap_ids_fetch(self, tenant_label: str, section: str) -> set[str]:
        """contestNo set from the section sitemap (completeness backbone)."""
        url = (
            f"https://{tenant_label}.taleo.net/careersection/sitemap.jss"
            f"?portalCode={section}&lang=en"
        )
        response = await self.context.get(url, operation="taleo.sitemap", public_read=True)
        root = parse_xml_bounded(response.content)
        if _localname(root.tag) != "urlset":
            raise ConnectorParseError("Taleo sitemap is not a urlset")
        found: set[str] = set()
        for entry in root:
            if _localname(entry.tag) != "url":
                continue
            loc = _child_text(entry, "loc")
            if not loc:
                continue
            parts = urlsplit(loc)
            if parts.scheme != "https" or parts.hostname != f"{tenant_label}.taleo.net":
                raise ConnectorParseError("Taleo sitemap loc leaves the tenant host")
            if parts.path != f"/careersection/{section}/jobdetail.ftl":
                continue  # non-job section page
            job = parse_qs(parts.query).get("job") or []
            if len(job) != 1 or not _CONTEST_NO.fullmatch(job[0]):
                raise ConnectorParseError("Taleo sitemap job loc lacks a contestNo")
            if job[0] in found:
                raise ConnectorParseError("Duplicate Taleo contestNo in sitemap")
            found.add(job[0])
            if len(found) > MAX_TOTAL:
                raise ConnectorParseError("Taleo sitemap exceeds bound")
        return found

    # -- search -----------------------------------------------------------

    def _profile_columns(self, tenant: Tenant, rows: list[dict[str, Any]]) -> _ColumnProfile:
        """Profile the section's column layout from the first page.

        ``linkedColumn`` names the title column and ``locationsColumns``
        the location columns (VERIFIED shape); the date column is the
        remaining column whose values match the verified date shape.
        A tenant ``column_profile`` config (onboarding profile) may pin
        indices explicitly. Fail-closed: an unidentifiable title column
        is a parse failure, never a guess.
        """
        configured = tenant.config.get("column_profile")
        first = rows[0]
        columns = first.get("column")
        if not isinstance(columns, list) or not columns:
            raise ConnectorParseError("Taleo row lacks columns")
        width = len(columns)
        if isinstance(configured, dict):
            profile = _configured_profile(configured, width)
        else:
            linked = first.get("linkedColumn")
            locations = first.get("locationsColumns")
            if type(linked) is not int or not (0 <= linked < width):
                raise ConnectorParseError("Taleo title column unidentifiable")
            if not isinstance(locations, list) or not all(
                type(i) is int and 0 <= i < width for i in locations
            ):
                raise ConnectorParseError("Taleo location columns unidentifiable")
            date_idx: int | None = None
            for idx in range(width):
                if idx == linked or idx in locations:
                    continue
                values = [
                    row["column"][idx]
                    for row in rows
                    if isinstance(row.get("column"), list) and len(row["column"]) == width
                ]
                if values and all(isinstance(v, str) and _DATE_VALUE.search(v) for v in values):
                    date_idx = idx
                    break
            profile = _ColumnProfile(
                title_idx=linked,
                location_idxs=tuple(locations),
                date_idx=date_idx,
                employment_idx=None,
                width=width,
            )
        if not (0 <= profile.title_idx < width):
            raise ConnectorParseError("Taleo title column out of range")
        optional_idxs: tuple[int | None, ...] = (
            *profile.location_idxs,
            profile.date_idx,
            profile.employment_idx,
        )
        for opt_idx in optional_idxs:
            if opt_idx is not None and not (0 <= opt_idx < width):
                raise ConnectorParseError("Taleo column profile out of range")
        return profile

    def _check_row_shape(self, row: dict[str, Any], profile: _ColumnProfile) -> list[Any]:
        columns = row.get("column")
        if not isinstance(columns, list) or len(columns) != profile.width:
            raise ConnectorParseError("Taleo row column width drifted")
        linked = row.get("linkedColumn")
        if linked is not None and linked != profile.title_idx:
            raise ConnectorParseError("Taleo linkedColumn drifted")
        return columns

    async def _search_page(
        self, tenant: Tenant, page_no: int
    ) -> tuple[list[dict[str, Any]], int, int]:
        """One search page; returns (rows, totalCount, http_status).

        Single-attempt POST (D08-03): ``post_read_only`` is not set,
        so the context caps this at one total attempt until read-only
        semantics are verified and coordinator-approved.
        """
        tenant_label, section = self._identity(tenant)
        portal_no = self._portal_no or await self._bootstrap_session(tenant)
        entry = _canonical_entry(tenant_label, section)
        response = await self.context.post(
            f"https://{tenant_label}.taleo.net/careersection/rest/jobboard/searchjobs"
            f"?lang=en&portal={portal_no}",
            operation="taleo.list",
            json={"multilineEnabled": False, "pageNo": page_no},
            headers={
                "tz": "GMT+00:00",
                "tzname": "GMT",
                "Origin": f"https://{tenant_label}.taleo.net",
                "Referer": entry,
            },
            follow_redirects=False,
        )
        if 300 <= response.status_code < 400:
            raise ConnectorParseError("Taleo search redirect: identity unproven")
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Taleo search object")
        paging = data.get("pagingData")
        rows_raw = data.get("requisitionList")
        if not isinstance(paging, dict) or not isinstance(rows_raw, list):
            raise ConnectorParseError("Missing Taleo search envelope")
        total = paging.get("totalCount")
        page_size = paging.get("pageSize")
        current = paging.get("currentPageNo")
        if type(total) is not int or not (0 <= total <= MAX_TOTAL):
            raise ConnectorParseError("Invalid Taleo totalCount")
        if page_size != PAGE_SIZE:
            raise ConnectorParseError("Taleo pageSize drifted from verified 25")
        if current != page_no:
            raise ConnectorParseError("Taleo search page echo mismatch")
        if len(rows_raw) > PAGE_SIZE:
            raise ConnectorParseError("Taleo search page exceeds pageSize")
        rows: list[dict[str, Any]] = []
        for row in rows_raw:
            if not isinstance(row, dict):
                raise ConnectorParseError("Invalid Taleo requisition row")
            rows.append(row)
        return rows, total, response.status_code

    def _posting(
        self, row: dict[str, Any], tenant: Tenant, profile: _ColumnProfile
    ) -> TaleoPosting:
        tenant_label, section = self._identity(tenant)
        columns = self._check_row_shape(row, profile)
        contest_no = _contest_no(row.get("contestNo"))
        title = _text(columns[profile.title_idx])
        if not title:
            raise ConnectorParseError("Missing Taleo job title")
        location_parts: list[str] = []
        for idx in profile.location_idxs:
            value = columns[idx]
            if value is None:
                continue
            if not isinstance(value, str):
                raise ConnectorParseError("Invalid Taleo location column")
            text = value.strip()
            if not text:
                continue
            if text.startswith("["):
                parsed = parse_json_bounded(text)
                if not isinstance(parsed, list) or not all(isinstance(v, str) for v in parsed):
                    raise ConnectorParseError("Invalid Taleo location array")
                location_parts.extend(v.strip() for v in parsed if v.strip())
            else:
                location_parts.append(text)
        posted = _text(columns[profile.date_idx]) if profile.date_idx is not None else None
        employment = (
            _text(columns[profile.employment_idx]) if profile.employment_idx is not None else None
        )
        detail_url = (
            f"https://{tenant_label}.taleo.net/careersection/{section}"
            f"/jobdetail.ftl?job={contest_no}&lang=en"
        )
        return TaleoPosting(
            external_id=contest_no,
            title=title,
            source_url=detail_url,
            apply_urls=(detail_url,),
            description_html="",
            location_raw="; ".join(location_parts) or None,
            posted_at_raw=posted,
            company_raw=None,
            employment_type_raw=employment,
            remote_raw=None,
            raw=row,
            tenant_key=tenant.tenant_key,
            source_id=self.context.config.source_id,
        )

    # -- detail -----------------------------------------------------------

    async def _fetch_detail_html(self, tenant: Tenant, contest_no: str) -> tuple[str, int]:
        tenant_label, section = self._identity(tenant)
        if self._portal_no is None:
            await self._bootstrap_session(tenant)
        response = await self.context.get(
            f"https://{tenant_label}.taleo.net/careersection/{section}"
            f"/jobdetail.ftl?job={contest_no}&lang=en",
            operation="taleo.detail",
            headers={"Accept": "text/html,application/xhtml+xml"},
            follow_redirects=False,
        )
        if 300 <= response.status_code < 400:
            raise ConnectorParseError("Taleo detail redirect: identity unproven")
        response.raise_for_status()
        try:
            page = response.content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConnectorParseError("Taleo detail is not UTF-8 HTML") from exc
        if contest_no not in page:
            raise ConnectorParseError("Taleo detail identity mismatch")
        return page, response.status_code

    async def _resolve_sitemap_only(self, tenant: Tenant, contest_no: str) -> TaleoPosting:
        """Detail-resolve a sitemap id the search walk never served."""
        tenant_label, section = self._identity(tenant)
        page, _status = await self._fetch_detail_html(tenant, contest_no)
        description = _decode_initial_history(page)
        title_match = _TITLE_TAG.search(page)
        title = html_lib.unescape(title_match.group(1)).strip() if title_match else ""
        if not title or title.lower() in {"job detail", "job search"}:
            raise ConnectorParseError(
                "Taleo sitemap-only job title unresolvable; listing incomplete"
            )
        detail_url = (
            f"https://{tenant_label}.taleo.net/careersection/{section}"
            f"/jobdetail.ftl?job={contest_no}&lang=en"
        )
        return TaleoPosting(
            external_id=contest_no,
            title=title,
            source_url=detail_url,
            apply_urls=(detail_url,),
            description_html=description,
            raw={"contestNo": contest_no, "sitemap_only": True},
            tenant_key=tenant.tenant_key,
            source_id=self.context.config.source_id,
        )

    # -- listing ----------------------------------------------------------

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        tenant_label, section = self._identity(tenant)
        if cursor is None:
            self._seen_ids = set()
            self._seen_postings = {}
            self._profile = None
            self._robots_checked = False
            self._clear_session()
            walk = _Walk(page=1)
            await self._robots_gate(tenant_label, section)
            self._sitemap_ids = await self._sitemap_ids_fetch(tenant_label, section)
        else:
            walk = _Walk.decode(cursor)
            if self._sitemap_ids is None:
                raise ConnectorParseError("Taleo walk state lost; listing incomplete")
        rows, total, status = await self._search_page(tenant, walk.page)
        max_total = max(walk.max_total, total)
        if rows and self._profile is None:
            self._profile = self._profile_columns(tenant, rows)
        postings: list[TaleoPosting] = []
        count, overlaps = walk.count, walk.overlaps
        xor_digest, sum_digest = walk.xor_digest, walk.sum_digest
        new_ids = 0
        for row in rows:
            assert self._profile is not None
            posting = self._posting(row, tenant, self._profile)
            prior = self._seen_postings.get(posting.external_id)
            if prior is not None:
                # Rows reappearing across pages are DOCUMENTED Taleo
                # behaviour: an identical repeat is overlap (dedup by
                # identity, D08-07); a conflicting repeat is drift.
                if (
                    prior.title != posting.title
                    or prior.location_raw != posting.location_raw
                    or prior.posted_at_raw != posting.posted_at_raw
                ):
                    raise ConnectorParseError("Taleo contestNo reappeared with conflicting fields")
                overlaps += 1
                continue
            self._seen_ids.add(posting.external_id)
            self._seen_postings[posting.external_id] = posting
            digest = _id_hash(posting.external_id)
            count += 1
            new_ids += 1
            xor_digest ^= digest
            sum_digest = (sum_digest + digest) % 2**64
            postings.append(posting)
        stale_streak = walk.stale_streak + 1 if new_ids == 0 else 0
        expected_pages = (max_total + PAGE_SIZE - 1) // PAGE_SIZE
        terminated = stale_streak >= 2 and walk.page > expected_pages
        if not terminated:
            if walk.page >= MAX_PAGES:
                raise ConnectorParseError("Taleo search walk exceeds page bound")
            advanced = _Walk(
                walk.page + 1,
                stale_streak,
                max_total,
                count,
                overlaps,
                xor_digest,
                sum_digest,
            )
            return ListingPage(
                tuple(postings),
                next_cursor=advanced.encode(),
                is_last=False,
                total_expected=None,
                http_status=status,
            )
        # Walk terminated: prove the sitemap-union or fail incomplete.
        sitemap_end = await self._sitemap_ids_fetch(tenant_label, section)
        if sitemap_end != self._sitemap_ids:
            raise ConnectorParseError("Taleo sitemap set drifted during walk; listing incomplete")
        missing = sorted(self._sitemap_ids - self._seen_ids)
        if len(missing) > MAX_SITEMAP_ONLY_RESOLUTIONS:
            raise ConnectorParseError("Taleo sitemap/search mismatch exceeds resolution bound")
        for contest_no in missing:
            resolved = await self._resolve_sitemap_only(tenant, contest_no)
            self._seen_ids.add(contest_no)
            postings.append(resolved)
        union = self._seen_ids | self._sitemap_ids
        if self._seen_ids != union or len(self._seen_ids) != len(union):
            raise ConnectorParseError("Taleo sitemap-union does not reconcile")
        self._clear_session()
        return ListingPage(
            tuple(postings),
            is_last=True,
            total_expected=len(union),
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> TaleoPosting:
        self._identity(tenant)
        if (
            not isinstance(posting, TaleoPosting)
            or posting.tenant_key != tenant.tenant_key
            or posting.source_id != self.context.config.source_id
            or not _CONTEST_NO.fullmatch(posting.external_id)
        ):
            raise ValueError("Taleo detail requires a posting belonging to this source")
        if posting.description_html.strip():
            return posting
        page, _status = await self._fetch_detail_html(tenant, posting.external_id)
        description = _decode_initial_history(page)
        return replace(
            posting,
            description_html=description,
            raw={**posting.raw, "detail": {"contestNo": posting.external_id}},
        )
