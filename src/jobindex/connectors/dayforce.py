"""Dayforce candidate-portal search JSON behind an anonymous CSRF flow.

Protocol evidence (probed live 2026-12-09, spec
``platform-api-discovery-2026-12-07/specs/dayforce.md``; JI-PROMPT-2026-12-09-03
Team D-B): board pages at ``jobs.dayforcehcm.com/{namespace}/{board}`` are
Next.js SSR shells whose ``__NEXT_DATA__`` dehydrated state carries only a
``site-info`` query (``clientNamespace``, ``jobBoardCode``, ``jobBoardId``,
``cultureCode``) — the job list itself loads client-side. The search route
the app uses is ``POST /api/geo/{namespace}/jobposting/search`` guarded by
an anonymous CSRF token from ``GET /api/auth/csrf`` (``X-CSRF-TOKEN``
header; session cookie in the host-scoped client jar, cleared at bootstrap
and at listing end, never logged or persisted — Taleo containment pattern).
No Cloudflare challenge was encountered on this route from the probe
egress (measured: CSRF 200, search 200); a challenge/403/429 stops the run
fail-closed and is never solved or circumvented. The search response
``{jobPostings, maxCount, offset, count}`` carries the full
``jobDescription`` text inline, so Dayforce is listing-inline with a
detail fallback: the SSR detail page ``/{namespace}/{board}/jobs/{id}``
dehydrates a ``jobs`` query with structured ``jobPostingContent`` HTML
(header/description/footer), used by ``fetch_detail`` when the inline
description is missing. The search POST stays single-attempt
(``post_read_only=False``) until read-only semantics are verified and the
coordinator records a WS-F flip (D08-03); a 401/403 triggers exactly one
CSRF re-bootstrap and one retry of the same page.

Completeness is FULL only by maxCount-oracle reconciliation: offsets are
walked (server-chosen page size, advance by ``count``) until the distinct
``jobPostingId`` count equals a ``maxCount`` that stayed stable across the
whole walk, on a site-info-validated board (namespace/board echo match).
Count equality alone never authorizes closures (D08-07): generic ingestion
still reconciles ``total_expected`` against distinct discovered ids. Any
drift, shortfall, duplicate id, offset/count inconsistency, or missing
site-info raises :class:`ConnectorParseError` — an unvalidated zero is
indeterminate, never an empty board. Wrong namespace/board answers 404
(measured) and is an invalid tenant, never an empty board. ``robots.txt``
on jobs.dayforcehcm.com carries content signals only, no path
disallowances (measured 2026-12-09); the limiter floor stays the 0.5 rps
initial default. Field honesty: ``postingType`` and ``locationType`` are
unverified integer enums and stay in ``raw`` only; ``hasVirtualLocation``
is an explicit virtual flag and maps to ``remote``; salary amounts are
absent from the verified payloads (``PayType`` attribute is not an amount)
and stay ``None``. A22: payloads parse only via the bounded helpers
(streaming bounds in ``parsing.py``; F disposition pending — partial
label retained until Step 6).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "dayforce"
HOST = "jobs.dayforcehcm.com"
# Runaway guards: enterprise boards can be large, but an unbounded walk
# must still fail closed.
MAX_TOTAL = 200_000
MAX_PAGES = 10_000

# Frozen extraction contract v1 declaration (DEP-C-16, D08-05).
# rate_domain reconciled to Track B's Gate 1B/B8 contract: source + host
# + platform domains admit every request (single fixed host; no shared
# core; not self-hosted, so the platform domain applies); redirect hops
# re-attribute per actual host; strict spacing at the 0.5 rps initial
# default; robots.txt carries content signals only (no crawl-delay);
# retries re-reserve per attempt, and the search POST is single-attempt
# until a WS-F flip is recorded (D08-03). Detail fetches admit through
# the same domains as listing (B enrichment contract v1).
DEP_C_16: dict[str, str] = {
    "description_availability": "listing-inline (detail fallback)",
    "description_format": "text (search jobDescription); html (detail jobPostingContent)",
    "detail_fetch_route": "ssr-detail-next-data",
    "detail_budget_class": (
        "zero for inline-complete postings; detail fallback fetches are "
        "per-fetch accounted against the 20/run claim-time budget"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; single fixed host "
        "jobs.dayforcehcm.com; no shared core; strict spacing 0.5 rps "
        "initial; robots content signals only)"
    ),
    "extraction_state_mapping": (
        "search 404 -> invalid tenant (permanent); detail 404 -> "
        "permanent; 401/403 -> one CSRF re-bootstrap then blocked; "
        "429 -> rate-limited (run stops); 5xx/network -> transient; "
        "parse/schema drift -> permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (site-info cultureCode)",
    "description_stability": "sha256 of jobDescription text / detail content HTML",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "maxCount stability + offset/count consistency + distinct-id "
        "reconciliation on a site-info-validated board; FULL only on "
        "exact reconciliation (D08-07)"
    ),
}

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_NAMESPACE = re.compile(_LABEL)
_BOARD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_JOB_ID = re.compile(r"[0-9]{1,19}")
_CULTURE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")
_BOARD_URL = re.compile(
    rf"https://{HOST}/(?P<ns>{_LABEL})/(?P<board>[A-Za-z0-9][A-Za-z0-9_-]{{0,63}})"
    rf"(?:/jobs/(?P<job>[0-9]{{1,19}}))?"
)
_CSRF_TOKEN = re.compile(r"[0-9a-f]{32,128}")


def _board_url(namespace: str, board: str) -> str:
    return f"https://{HOST}/{namespace}/{board}"


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported Dayforce board/detail URLs."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported Dayforce board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Dayforce board URL") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != HOST
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.fragment
        or parts.query
    ):
        raise ValueError("Unsupported Dayforce board URL")
    match = _BOARD_URL.fullmatch(f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}")
    if not match:
        raise ValueError("Unsupported Dayforce board URL")
    namespace, board = match["ns"], match["board"]
    return Tenant(f"{namespace}:{board}", _board_url(namespace, board))


@dataclass(frozen=True, slots=True, kw_only=True)
class DayforcePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


@dataclass(frozen=True, slots=True)
class _Site:
    job_board_id: int
    culture: str


@dataclass(frozen=True, slots=True)
class _Walk:
    offset: int
    target: int
    count: int = 0
    xor_digest: int = 0
    sum_digest: int = 0

    def encode(self) -> str:
        return f"v1.{self.offset}.{self.target}.{self.count}.{self.xor_digest}.{self.sum_digest}"

    @staticmethod
    def decode(cursor: str) -> _Walk:
        parts = cursor.split(".")
        if len(parts) != 6 or parts[0] != "v1":
            raise ValueError("Invalid Dayforce cursor")
        try:
            offset, target, count, xor_digest, sum_digest = (int(p) for p in parts[1:])
        except ValueError as exc:
            raise ValueError("Invalid Dayforce cursor") from exc
        if not (0 <= offset <= MAX_TOTAL and 0 <= target <= MAX_TOTAL and 0 <= count <= target):
            raise ValueError("Invalid Dayforce cursor")
        return _Walk(offset, target, count, xor_digest, sum_digest)


def _id_hash(external_id: str) -> int:
    return int.from_bytes(hashlib.sha256(external_id.encode()).digest()[:8], "big")


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Dayforce text field")
    return value.strip() or None


def _job_id(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ConnectorParseError("Invalid Dayforce job id")
    text = str(value).strip()
    if not _JOB_ID.fullmatch(text):
        raise ConnectorParseError("Invalid Dayforce job id")
    return text


def _next_data(content: bytes) -> dict[str, Any]:
    """Extract and bounded-parse the ``__NEXT_DATA__`` object."""
    tree = parse_html_bounded(content)
    blocks = tree.xpath('//script[@id="__NEXT_DATA__"]')
    if not isinstance(blocks, list) or len(blocks) != 1:
        raise ConnectorParseError("Dayforce page has no unique __NEXT_DATA__")
    text = "".join(blocks[0].itertext())
    if not text or not text.strip():
        raise ConnectorParseError("Dayforce __NEXT_DATA__ is empty")
    data = parse_json_bounded(text)
    if not isinstance(data, dict):
        raise ConnectorParseError("Dayforce __NEXT_DATA__ is not an object")
    return data


def _queries(data: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        queries = data["props"]["pageProps"]["dehydratedState"]["queries"]
    except (KeyError, TypeError) as exc:
        raise ConnectorParseError("Dayforce dehydrated state missing") from exc
    if not isinstance(queries, list) or not all(isinstance(q, dict) for q in queries):
        raise ConnectorParseError("Dayforce dehydrated queries malformed")
    return queries


def _query_data(queries: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    for query in queries:
        key = query.get("queryKey")
        if isinstance(key, list) and key and key[0] == name:
            state = query.get("state")
            data = state.get("data") if isinstance(state, dict) else None
            return data if isinstance(data, dict) else None
    return None


class DayforceConnector:
    platform_key = PLATFORM
    transport = TransportClass.EMBEDDED_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._site: _Site | None = None
        self._csrf: str | None = None
        self._seen_ids: set[str] = set()

    def _identity(self, tenant: Tenant) -> tuple[str, str]:
        discovered = discover_tenant(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered.tenant_key != tenant.tenant_key
        ):
            raise ValueError("Dayforce source and tenant do not match")
        namespace, board = tenant.tenant_key.split(":")
        return namespace, board

    def _clear_session(self) -> None:
        """Drop source credentials + cookies (CSOD pattern).

        public_read cannot carry the search POST, so strip every client
        header except User-Agent/Accept before bootstrap; the only
        credential Dayforce sees is its own CSRF token, sent explicitly.
        """
        self._csrf = None
        try:
            client = self.context.client
        except RuntimeError:
            return
        for name in list(client.headers):
            if name.lower() not in {"user-agent", "accept"}:
                client.headers.pop(name, None)
        client.cookies.clear()  # client not initialized yet; nothing to clear

    async def _bootstrap(self, namespace: str, board: str) -> _Site:
        """Site-info validation + anonymous CSRF token (session-contained)."""
        self._clear_session()
        response = await self.context.get(
            _board_url(namespace, board), operation="dayforce.board"
        )
        response.raise_for_status()
        site = _query_data(_queries(_next_data(response.content)), "site-info")
        if site is None:
            raise ConnectorParseError("Dayforce site-info missing")
        if _text(site.get("clientNamespace")) != namespace:
            raise ConnectorParseError("Dayforce site-info namespace mismatch")
        board_echo = _text(site.get("jobBoardCode"))
        if board_echo is None or board_echo.lower() != board.lower():
            raise ConnectorParseError("Dayforce site-info board mismatch")
        board_id = site.get("jobBoardId")
        if type(board_id) is not int or board_id <= 0:
            raise ConnectorParseError("Dayforce site-info board id invalid")
        culture = _text(site.get("cultureCode")) or "en-US"
        if not _CULTURE.fullmatch(culture):
            raise ConnectorParseError("Dayforce site-info culture invalid")
        csrf = await self.context.get(f"https://{HOST}/api/auth/csrf", operation="dayforce.csrf")
        csrf.raise_for_status()
        payload = parse_json_bounded(csrf.content)
        token = payload.get("csrfToken") if isinstance(payload, dict) else None
        if not isinstance(token, str) or not _CSRF_TOKEN.fullmatch(token):
            raise ConnectorParseError("Dayforce CSRF token missing")
        self._csrf = token
        self._site = _Site(job_board_id=board_id, culture=culture)
        return self._site

    async def _search(
        self, namespace: str, board: str, site: _Site, offset: int
    ) -> tuple[dict[str, Any], int]:
        """One search POST, single-attempt; one CSRF re-bootstrap on 401/403."""
        body = {
            "clientNamespace": namespace,
            "jobBoardCode": board,
            "cultureCode": site.culture,
            "paginationStart": offset,
            "distanceUnit": 1 if site.culture.lower() == "en-us" else 0,
            "exactLocationOnly": False,
        }
        url = f"https://{HOST}/api/geo/{namespace}/jobposting/search"
        for attempt in (1, 2):
            try:
                response = await self.context.post(
                    url,
                    operation="dayforce.search",
                    post_read_only=False,
                    json=body,
                    headers={"X-CSRF-TOKEN": self._csrf or ""},
                )
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    raise ConnectorParseError(
                        "Dayforce board not found (invalid tenant)"
                    ) from exc
                if exc.response.status_code in (401, 403) and attempt == 1:
                    site = await self._bootstrap(namespace, board)
                    continue
                raise
            data = parse_json_bounded(response.content)
            if not isinstance(data, dict):
                raise ConnectorParseError("Dayforce search response is not an object")
            return data, response.status_code
        raise ConnectorParseError("Dayforce search failed after CSRF re-bootstrap")

    def _posting(
        self, job: dict[str, Any], namespace: str, board: str, site: _Site
    ) -> DayforcePosting:
        job_id = _job_id(job.get("jobPostingId"))
        title = _text(job.get("jobTitle"))
        if not title:
            raise ConnectorParseError("Missing Dayforce job title")
        board_id = job.get("jobBoardId")
        if board_id is not None and board_id != site.job_board_id:
            raise ConnectorParseError("Dayforce posting board mismatch")
        description = job.get("jobDescription")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid Dayforce job description")
        locations = job.get("postingLocations")
        location_parts: list[str] = []
        if locations is not None:
            if not isinstance(locations, list) or len(locations) > 100:
                raise ConnectorParseError("Invalid Dayforce posting locations")
            for entry in locations:
                if not isinstance(entry, dict):
                    raise ConnectorParseError("Invalid Dayforce posting location")
                formatted = _text(entry.get("formattedAddress"))
                if formatted:
                    location_parts.append(formatted)
        virtual = job.get("hasVirtualLocation")
        if virtual is not None and not isinstance(virtual, bool):
            raise ConnectorParseError("Invalid Dayforce virtual-location flag")
        source_url = f"{_board_url(namespace, board)}/jobs/{job_id}"
        return DayforcePosting(
            external_id=job_id,
            title=title,
            source_url=source_url,
            apply_urls=(source_url,),
            description_html=description or "",
            location_raw="; ".join(location_parts) or None,
            salary_raw=None,
            posted_at_raw=_text(job.get("postingStartTimestampUTC")),
            updated_at_raw=None,
            company_raw=None,
            employment_type_raw=None,
            remote_raw="remote" if virtual else None,
            raw=job,
            tenant_key=f"{namespace}:{board}",
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        namespace, board = self._identity(tenant)
        walk = _Walk.decode(cursor) if cursor is not None else None
        if walk is None:
            self._seen_ids = set()
            site = await self._bootstrap(namespace, board)
            offset, target = 0, None
            count = xor_digest = sum_digest = 0
        else:
            site = self._site or await self._bootstrap(namespace, board)
            offset, target = walk.offset, walk.target
            count, xor_digest, sum_digest = walk.count, walk.xor_digest, walk.sum_digest
        data, status = await self._search(namespace, board, site, offset)
        max_count = data.get("maxCount")
        resp_offset = data.get("offset")
        resp_count = data.get("count")
        postings_raw = data.get("jobPostings")
        if (
            type(max_count) is not int
            or not (0 <= max_count <= MAX_TOTAL)
            or type(resp_offset) is not int
            or resp_offset != offset
            or type(resp_count) is not int
            or not isinstance(postings_raw, list)
            or resp_count != len(postings_raw)
        ):
            raise ConnectorParseError("Dayforce search envelope inconsistent")
        if target is None:
            target = max_count
        elif max_count != target:
            raise ConnectorParseError("Dayforce maxCount drifted during walk")
        postings: list[DayforcePosting] = []
        for job in postings_raw:
            if not isinstance(job, dict):
                raise ConnectorParseError("Invalid Dayforce posting")
            posting = self._posting(job, namespace, board, site)
            if posting.external_id in self._seen_ids:
                raise ConnectorParseError("Duplicate Dayforce job id during walk")
            self._seen_ids.add(posting.external_id)
            digest = _id_hash(posting.external_id)
            xor_digest ^= digest
            sum_digest = (sum_digest + digest) % (1 << 64)
            count += 1
            postings.append(posting)
        if count > target:
            raise ConnectorParseError("Dayforce walk exceeds maxCount")
        is_last = count == target
        if not is_last and resp_count == 0:
            raise ConnectorParseError("Dayforce walk stalled before maxCount")
        next_cursor = None
        if not is_last:
            if offset + resp_count > MAX_TOTAL:
                raise ConnectorParseError("Dayforce walk exceeds bound")
            next_cursor = _Walk(
                offset + resp_count, target, count, xor_digest, sum_digest
            ).encode()
        else:
            self._clear_session()
        return ListingPage(
            tuple(postings),
            next_cursor=next_cursor,
            is_last=is_last,
            total_expected=target,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> DayforcePosting:
        self._identity(tenant)
        if (
            not isinstance(posting, DayforcePosting)
            or posting.tenant_key != tenant.tenant_key
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("Dayforce detail requires a posting of this source")
        response = await self.context.get(posting.source_url, operation="dayforce.detail")
        response.raise_for_status()
        job = _query_data(_queries(_next_data(response.content)), "jobs")
        if job is None:
            raise ConnectorParseError("Dayforce detail jobs query missing")
        if _job_id(job.get("jobPostingId")) != posting.external_id:
            raise ConnectorParseError("Dayforce detail id mismatch")
        title = _text(job.get("jobTitle"))
        if not title:
            raise ConnectorParseError("Missing Dayforce detail title")
        content = job.get("jobPostingContent")
        if not isinstance(content, dict):
            raise ConnectorParseError("Dayforce detail content missing")
        parts = []
        for key in ("jobDescriptionHeader", "jobDescription", "jobDescriptionFooter"):
            value = content.get(key)
            if value is not None and not isinstance(value, str):
                raise ConnectorParseError("Invalid Dayforce detail content")
            if value and value.strip():
                parts.append(value)
        description = "\n".join(parts)
        if not description.strip():
            raise ConnectorParseError("Dayforce detail description empty")
        # jobPostingAttributes (JobFamily/JobFunction/PayType) stay in
        # raw only: PayType is a pay basis, not an employment type.
        return replace(
            posting,
            title=title,
            description_html=description,
            posted_at_raw=_text(job.get("postingStartTimestampUTC")) or posting.posted_at_raw,
            updated_at_raw=_text(job.get("lastModifiedTimestampUTC")),
            raw=job,
        )


__all__ = [
    "DEP_C_16",
    "PLATFORM",
    "DayforceConnector",
    "DayforcePosting",
    "discover_tenant",
]
