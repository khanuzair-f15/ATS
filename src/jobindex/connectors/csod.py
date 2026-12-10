"""Public Cornerstone OnDemand (CSOD) careers search JSON.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/csod.md``; JI-PROMPT-2026-12-08-08
Slice 1): the careersite home page embeds a ``csod.context`` JSON object
carrying an anonymous JWT (``sub=-101``), the regional cloud base
(``endpoints.cloud``, e.g. ``us-galaxy``/``eu-fra``) and the culture. The
listing route is ``POST {cloud}/rec-job-search/external/jobs`` with that
Bearer token; the response ``{status: "Success", data: {totalCount,
requisitions: [...]}}`` carries ``externalDescription`` inline, so CSOD is
the Wave 1b listing-inline outlier with a zero detail budget. The search
POST is a verified pure query (token scope ``rec-job-search/external``),
so it is recorded ``post_read_only=True`` per W1B-M4; a 401 triggers
exactly one re-bootstrap and one retry of the same page. The JWT is held
in memory only, never logged or persisted (A24), and the
bootstrap-supplied cloud base is validated against the regional
``*.api.csod.com`` pattern before use — a bootstrap URL is never trusted
blindly (A23/A24). ``robots.txt`` on csod.com hosts declares
``Crawl-delay: 10`` (VERIFIED on both discovery tenants): the limiter
floor for CSOD domains is 0.1 rps, encoded admission-side by Track B
(``crawl_delay_s``); this connector declares it and never assumes a
faster rate. Large tenants are slow by design (~7 min per 1,000 jobs at
25/page, estimated) — deadline/deferral counters carry the proof.

Completeness is FULL only by total-oracle reconciliation: pages of 25 are
walked through an opaque cursor (page, target, id-multiset digest) until
the distinct ``requisitionId`` count equals a ``totalCount`` that stayed
stable across the whole walk, on a bootstrap-validated site (corp match,
token present, cloud pattern). Count equality alone never authorizes
closures (D08-07): generic ingestion still reconciles ``total_expected``
against distinct discovered ids. Any drift, shortfall, duplicate id, or
missing bootstrap token raises :class:`ConnectorParseError` — an
unvalidated zero is indeterminate, never an empty board (W1B-M3).
``postingExpirationDate`` is an expiry, never an update time; salary,
employment type and remote class are absent from the verified payload
and stay ``None``. The documented ``jobDetails`` detail endpoint is used
only when ``externalDescription`` is missing or empty.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "csod"
PAGE_SIZE = 25
# Runaway guards: the largest verified board is small; enterprise boards
# can be large, but an unbounded walk must still fail closed.
MAX_TOTAL = 200_000
MAX_PAGES = MAX_TOTAL // PAGE_SIZE + 2
# Robots Crawl-delay: 10 on csod.com hosts (VERIFIED). Declared for the
# limiter contract (Track B encodes the admission-side floor); the
# connector itself never sleeps faster than the limiter admits.
CRAWL_DELAY_S = 10.0

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_TENANT = re.compile(_LABEL)
_SITE_ID = re.compile(r"[0-9]{1,10}")
_REQ_ID = re.compile(r"[0-9]{1,19}")
_CLOUD = re.compile(rf"https://{_LABEL}\.api\.csod\.com/?")
_CULTURE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")
_HOME = re.compile(
    rf"https://(?P<tenant>{_LABEL})\.csod\.com/ux/ats/careersite/"
    rf"(?P<site>[0-9]{{1,10}})/home"
    rf"(?:/requisition/(?P<req>[0-9]{{1,19}}))?"
)
_RESERVED = {"api", "www"}


def _canonical_home(tenant: str, site_id: str, corp: str) -> str:
    return f"https://{tenant}.csod.com/ux/ats/careersite/{site_id}/home?c={corp}"


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for supported CSOD careersite URLs."""
    parts = urlsplit(url)
    if parts.fragment or parts.username is not None or parts.password is not None:
        raise ValueError("Unsupported CSOD careersite URL")
    match = _HOME.fullmatch(f"{parts.scheme}://{parts.netloc}{parts.path}")
    if not match or match["tenant"] in _RESERVED:
        raise ValueError("Unsupported CSOD careersite URL")
    query = parse_qs(parts.query)
    corp_values = query.get("c") or []
    if len(corp_values) != 1 or not _TENANT.fullmatch(corp_values[0]):
        raise ValueError("CSOD careersite URL requires exactly one corp parameter")
    tenant, site_id, corp = match["tenant"], match["site"], corp_values[0]
    return Tenant(f"{tenant}:{site_id}:{corp}", _canonical_home(tenant, site_id, corp))


@dataclass(frozen=True, slots=True, kw_only=True)
class CSODPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


@dataclass(frozen=True, slots=True)
class _Bootstrap:
    token: str
    cloud_base: str
    culture_id: int
    culture_name: str


@dataclass(frozen=True, slots=True)
class _Walk:
    page: int
    target: int
    count: int = 0
    xor_digest: int = 0
    sum_digest: int = 0

    def encode(self) -> str:
        return f"v1.{self.page}.{self.target}.{self.count}.{self.xor_digest}.{self.sum_digest}"

    @staticmethod
    def decode(cursor: str) -> _Walk:
        parts = cursor.split(".")
        if len(parts) != 6 or parts[0] != "v1":
            raise ValueError("Invalid CSOD cursor")
        try:
            page, target, count, xor_digest, sum_digest = (int(p) for p in parts[1:])
        except ValueError as exc:
            raise ValueError("Invalid CSOD cursor") from exc
        if not (1 <= page <= MAX_PAGES and 0 <= target <= MAX_TOTAL and 0 <= count <= target):
            raise ValueError("Invalid CSOD cursor")
        return _Walk(page, target, count, xor_digest, sum_digest)


def _id_hash(external_id: str) -> int:
    return int.from_bytes(hashlib.sha256(external_id.encode()).digest()[:8], "big")


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected CSOD text field")
    return value.strip() or None


def _req_id(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ConnectorParseError("Invalid CSOD requisition id")
    text = str(value).strip()
    if not _REQ_ID.fullmatch(text):
        raise ConnectorParseError("Invalid CSOD requisition id")
    return text


def _extract_context(html: str) -> dict[str, Any]:
    """Extract the ``csod.context`` JSON object from the careersite home.

    The body is already A21 byte-bounded by the context; the object is
    located by marker, scanned with string-aware brace balancing, and
    parsed through the bounded JSON parser (depth prescan pre-parse;
    node bounds post-parse — A22 remains partial, D08-04).
    """
    marker = html.find("csod.context={")
    if marker < 0:
        raise ConnectorParseError("CSOD bootstrap context missing")
    start = marker + len("csod.context=")
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(html)):
        char = html[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                data = parse_json_bounded(html[start : index + 1])
                if not isinstance(data, dict):
                    raise ConnectorParseError("CSOD bootstrap context is not an object")
                return data
    raise ConnectorParseError("CSOD bootstrap context is truncated")


class CSODConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._bootstrap: _Bootstrap | None = None
        self._seen_ids: set[str] = set()

    def _identity(self, tenant: Tenant) -> tuple[str, str, str]:
        discovered = discover_tenant(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered.tenant_key != tenant.tenant_key
        ):
            raise ValueError("CSOD source and tenant do not match")
        tenant_label, site_id, corp = tenant.tenant_key.split(":")
        return tenant_label, site_id, corp

    def _strip_client_credentials(self) -> None:
        """Public-read posture for bootstrap + search (no source credentials).

        ``public_read`` cannot be used: it pins ``Accept: application/json``
        and CSOD content-negotiates the careersite home (HTTP 406). So drop
        every client header except User-Agent/Accept (secret injection,
        custom secret headers) and clear cookies. The context is per-source
        and this connector's only credential is the anonymous bootstrap JWT,
        sent explicitly per search request.
        """
        client = self.context.client
        for name in list(client.headers):
            if name.lower() not in {"user-agent", "accept"}:
                client.headers.pop(name, None)
        client.cookies.clear()

    async def _bootstrap_session(self, tenant: Tenant) -> _Bootstrap:
        tenant_label, site_id, corp = self._identity(tenant)
        home_url = _canonical_home(tenant_label, site_id, corp)
        self._strip_client_credentials()
        response = await self.context.get(
            home_url,
            operation="csod.bootstrap",
            headers={"Accept": "text/html,application/xhtml+xml"},
            follow_redirects=False,
        )
        if 300 <= response.status_code < 400:
            # Redirects are left unfollowed: a redirect off the
            # careersite means the tenant/site does not resolve as a
            # CSOD board, never an empty board.
            raise ConnectorParseError("CSOD bootstrap redirect: invalid tenant")
        response.raise_for_status()
        try:
            html = response.content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConnectorParseError("CSOD bootstrap is not UTF-8 HTML") from exc
        context = _extract_context(html)
        token = context.get("token")
        if not isinstance(token, str) or not token.strip():
            # Missing token = hard failure, never silent empty (W1B-M3).
            raise ConnectorParseError("CSOD bootstrap token missing")
        if context.get("corp") != corp:
            raise ConnectorParseError("CSOD bootstrap corp mismatch")
        endpoints = context.get("endpoints")
        cloud = endpoints.get("cloud") if isinstance(endpoints, dict) else None
        if not isinstance(cloud, str) or not _CLOUD.fullmatch(cloud):
            raise ConnectorParseError("CSOD bootstrap cloud base failed validation")
        culture_id = context.get("cultureID")
        culture_name = context.get("cultureName")
        if type(culture_id) is not int or culture_id < 0:
            raise ConnectorParseError("CSOD bootstrap cultureID invalid")
        if not isinstance(culture_name, str) or not _CULTURE.fullmatch(culture_name):
            raise ConnectorParseError("CSOD bootstrap cultureName invalid")
        self._bootstrap = _Bootstrap(
            token=token.strip(),
            cloud_base=cloud if cloud.endswith("/") else cloud + "/",
            culture_id=culture_id,
            culture_name=culture_name,
        )
        return self._bootstrap

    async def _search_page(
        self, tenant: Tenant, site_id: str, page: int
    ) -> tuple[list[dict[str, Any]], int, int]:
        """One search page; returns (requisitions, totalCount, http_status)."""
        bootstrap = self._bootstrap or await self._bootstrap_session(tenant)
        tenant_label, _, corp = self._identity(tenant)
        home_url = _canonical_home(tenant_label, site_id, corp)
        body = {
            "careerSiteId": int(site_id),
            "careerSitePageId": 1,
            "pageNumber": page,
            "pageSize": PAGE_SIZE,
            "cultureId": bootstrap.culture_id,
            "cultureName": bootstrap.culture_name,
            "searchText": "",
        }
        url = bootstrap.cloud_base + "rec-job-search/external/jobs"
        for attempt in (1, 2):
            try:
                response = await self.context.post(
                    url,
                    operation="csod.list",
                    json=body,
                    headers={
                        "Authorization": f"Bearer {bootstrap.token}",
                        "CSOD-Accept-Language": bootstrap.culture_name,
                        "Origin": f"https://{tenant_label}.csod.com",
                        "Referer": home_url,
                    },
                    # Verified pure search query (spec 2026-12-07; token
                    # scope rec-job-search/external): read-only semantics
                    # recorded per W1B-M4. The 401 re-bootstrap below is a
                    # deliberate single re-auth, not an automatic retry.
                    post_read_only=True,
                )
                break
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 401 and attempt == 1:
                    bootstrap = await self._bootstrap_session(tenant)
                    url = bootstrap.cloud_base + "rec-job-search/external/jobs"
                    continue
                raise
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict) or data.get("status") != "Success":
            raise ConnectorParseError("CSOD search did not report Success")
        payload = data.get("data")
        if not isinstance(payload, dict):
            raise ConnectorParseError("Missing CSOD search data envelope")
        total = payload.get("totalCount")
        requisitions = payload.get("requisitions")
        if type(total) is not int or not (0 <= total <= MAX_TOTAL):
            raise ConnectorParseError("Invalid CSOD totalCount")
        if not isinstance(requisitions, list):
            raise ConnectorParseError("Missing CSOD requisitions")
        rows: list[dict[str, Any]] = []
        for row in requisitions:
            if not isinstance(row, dict):
                raise ConnectorParseError("Invalid CSOD requisition")
            rows.append(row)
        return rows, total, response.status_code

    def _posting(self, row: dict[str, Any], tenant: Tenant) -> CSODPosting:
        tenant_label, site_id, corp = self._identity(tenant)
        req_id = _req_id(row.get("requisitionId"))
        title = _text(row.get("displayJobTitle"))
        if not title:
            raise ConnectorParseError("Missing CSOD job title")
        locations = row.get("locations")
        location_parts: list[str] = []
        if locations is not None:
            if not isinstance(locations, list):
                raise ConnectorParseError("Invalid CSOD locations")
            for entry in locations:
                if not isinstance(entry, dict):
                    raise ConnectorParseError("Invalid CSOD location")
                composed = ", ".join(
                    part
                    for part in (
                        _text(entry.get("city")),
                        _text(entry.get("state")),
                        _text(entry.get("country")),
                    )
                    if part
                )
                if composed:
                    location_parts.append(composed)
        description = row.get("externalDescription")
        if description is not None and not isinstance(description, str):
            raise ConnectorParseError("Invalid CSOD externalDescription")
        requisition_url = (
            f"https://{tenant_label}.csod.com/ux/ats/careersite/{site_id}"
            f"/home/requisition/{req_id}?c={corp}"
        )
        return CSODPosting(
            external_id=req_id,
            title=title,
            source_url=requisition_url,
            apply_urls=(requisition_url,),
            # Listing-inline verbatim (plain text, or HTML on some
            # tenants); absent stays empty for the optional detail path.
            description_html=description or "",
            location_raw="; ".join(location_parts) or None,
            posted_at_raw=_text(row.get("postingEffectiveDate")),
            company_raw=None,
            employment_type_raw=None,
            remote_raw=None,
            raw=row,
            tenant_key=tenant.tenant_key,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        _, site_id, _ = self._identity(tenant)
        if cursor is None:
            self._seen_ids = set()
            walk = _Walk(page=1, target=0)
        else:
            walk = _Walk.decode(cursor)
        rows, total, status = await self._search_page(tenant, site_id, walk.page)
        if walk.page == 1:
            walk = replace(walk, target=total)
        elif total != walk.target:
            # totalCount drift mid-walk: the enumeration is not stable,
            # so the listing is incomplete and closes nothing.
            raise ConnectorParseError("CSOD totalCount drifted during walk")
        postings: list[CSODPosting] = []
        count, xor_digest, sum_digest = walk.count, walk.xor_digest, walk.sum_digest
        for row in rows:
            posting = self._posting(row, tenant)
            if posting.external_id in self._seen_ids:
                raise ConnectorParseError("Duplicate CSOD requisition id")
            self._seen_ids.add(posting.external_id)
            digest = _id_hash(posting.external_id)
            count += 1
            xor_digest ^= digest
            sum_digest = (sum_digest + digest) % 2**64
            postings.append(posting)
        if count > walk.target:
            raise ConnectorParseError("CSOD walk exceeds totalCount")
        if count < walk.target:
            if not rows:
                raise ConnectorParseError("CSOD walk stalled before totalCount")
            advanced = _Walk(walk.page + 1, walk.target, count, xor_digest, sum_digest)
            return ListingPage(
                tuple(postings),
                next_cursor=advanced.encode(),
                is_last=False,
                total_expected=walk.target,
                http_status=status,
            )
        if len(self._seen_ids) != walk.target:
            raise ConnectorParseError("CSOD totalCount does not reconcile")
        return ListingPage(
            tuple(postings),
            is_last=True,
            total_expected=walk.target,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> CSODPosting:
        tenant_label, _site_id, _corp = self._identity(tenant)
        if (
            not isinstance(posting, CSODPosting)
            or posting.tenant_key != tenant.tenant_key
            or posting.source_id != self.context.config.source_id
            or not _REQ_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("CSOD detail requires a posting belonging to this source")
        if posting.description_html.strip():
            # Listing-inline: descriptions arrive with the search page,
            # so the detail budget for CSOD is zero.
            return posting
        bootstrap = self._bootstrap or await self._bootstrap_session(tenant)
        url = (
            f"https://{tenant_label}.csod.com/services/x/job-requisition/v2"
            f"/requisitions/{posting.external_id}/jobDetails"
            f"?cultureId={bootstrap.culture_id}"
        )
        response = await self.context.get(
            url,
            operation="csod.detail",
            headers={
                "Authorization": f"Bearer {bootstrap.token}",
                "CSOD-Accept-Language": bootstrap.culture_name,
            },
        )
        if 300 <= response.status_code < 400:
            raise ConnectorParseError("CSOD detail redirect: identity unproven")
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a CSOD detail object")
        # Verified live shape (2026-12-08): {status, timestamp, data:
        # {displayTitle, externalDescription, ref, ...}}.
        payload = data.get("data")
        if not isinstance(payload, dict):
            raise ConnectorParseError("Missing CSOD detail data envelope")
        ref = payload.get("ref")
        if ref is not None and (
            not isinstance(ref, str) or posting.external_id not in ref
        ):
            raise ConnectorParseError("CSOD detail identity mismatch")
        description = payload.get("externalDescription")
        if not isinstance(description, str) or not description.strip():
            raise ConnectorParseError("Missing CSOD detail description")
        return replace(
            posting,
            description_html=description,
            raw={**posting.raw, "detail": data},
        )
