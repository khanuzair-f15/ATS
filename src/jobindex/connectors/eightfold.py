"""Public Eightfold career-site JSON APIs (dual-engine: v2 and PCSX).

Protocol evidence (discovery 2026-12-07, spec ``eightfoldai``; the vendor
does not document these endpoints, so the contract tests are the gate):
career sites answer unauthenticated JSON. The v2 engine serves
``GET https://{host}/api/apply/v2/jobs?start={n}&num=10`` as
``{positions, count, ...}`` (verified on ``netapp.eightfold.ai``,
``count=336``); the PCSX engine serves
``GET https://{host}/api/pcsx/search?domain={employer-domain}&query=&location=&start={n}&num=10``
as ``{status, error, data: {positions, count}}`` (verified on
``qualcomm.eightfold.ai``, ``count=2023``). The page size is hard-capped at
10 on both engines. On a PCSX tenant the v2 list answers HTTP 403
``{"message": "Not authorized for PCSX"}``, which is the engine detection
signal. ``GET https://{host}/api/apply/v2/jobs/{id}`` returns the full
``job_description`` and works on both engines (verified on the PCSX tenant
qualcomm, id 446715649182). ``robots.txt`` on both verified tenants
disallows ``/`` but explicitly allows ``/api/apply``, ``/api/pcsx`` and
``/careers``; the PCSX employer domain appears in its sitemap URL.

Completeness is FULL by count reconciliation: every page carries the
upstream ``count`` and ``list_page`` streams one page per call through an
opaque cursor (variant, walk, offset, target, and a multiset digest of the
ids seen), so listing work stays deadline-bounded by ``ConnectorContext``
instead of running one unbounded loop. The walk ends when the offset range
covers ``count`` or a page comes back empty. A shortfall against ``count``
triggers exactly one re-walk; a stable id multiset with a shortfall of at
most ``max(2, 0.5% of count)`` is accepted as a result-set shift during
paging (``total_expected`` reconciled to the walked row count, which
generic ingestion still checks against distinct discovered ids), and
anything else stays incomplete. ``remote_raw`` comes from the list-only
``work_location_option``/``workLocationOption`` enum; the detail returns it
null, so detail enrichment never overwrites it. ``t_update`` is
bulk-refresh-tainted and is never used as an update time. Neither engine
exposes salary or employment type, so both stay ``None``.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "eightfoldai"
PAGE_SIZE = 10
# Runaway guards: the largest verified board is ~2k postings (203 pages).
MAX_COUNT = 100_000
MAX_START = MAX_COUNT
_MAX_EPOCH = 4_102_444_800  # 2100-01-01 UTC

_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST_PATTERN = rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+"
_HOST = re.compile(_HOST_PATTERN)
_DOMAIN = re.compile(_HOST_PATTERN)
_CAREERS = re.compile(
    rf"https://(?P<host>{_HOST_PATTERN})/careers"
    rf"(?:/job/(?P<job_id>[0-9]{{1,19}}))?/?"
)
_JOB_PATH = re.compile(r"/careers/job/(?P<job_id>[0-9]{1,19})/?")
_CURSOR = re.compile(
    r"ef1:(?P<variant>v2|pcsx):(?P<walk>[12]):(?P<start>[0-9]+):(?P<target>[0-9]+)"
    r":(?P<w1n>[0-9]+):(?P<w1x>[0-9a-f]{16}):(?P<w1s>[0-9a-f]{16})"
    r":(?P<cn>[0-9]+):(?P<cx>[0-9a-f]{16}):(?P<cs>[0-9a-f]{16})"
)
_REMOTE_OPTIONS = {"onsite", "hybrid", "remote", "remote_local"}
_PCSX_403_MESSAGE = "Not authorized for PCSX"


def discover_careers(url: str) -> Tenant:
    """Canonical identity for supported Eightfold career-site URLs."""
    match = _CAREERS.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Eightfold careers URL")
    host = match["host"]
    if all(label.isdigit() for label in host.split(".")):
        raise ValueError("Unsupported Eightfold careers URL")
    return Tenant(host, f"https://{host}/careers")


@dataclass(frozen=True, slots=True, kw_only=True)
class EightfoldPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    variant: str
    listing_raw: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class _Walk:
    """Cursor state for one listing walk (see module docstring)."""

    variant: str
    walk: int
    start: int
    target: int
    w1n: int = 0
    w1x: int = 0
    w1s: int = 0
    cn: int = 0
    cx: int = 0
    cs: int = 0

    def encode(self) -> str:
        return (
            f"ef1:{self.variant}:{self.walk}:{self.start}:{self.target}"
            f":{self.w1n}:{self.w1x:016x}:{self.w1s:016x}"
            f":{self.cn}:{self.cx:016x}:{self.cs:016x}"
        )


def _decode_cursor(cursor: str) -> _Walk:
    match = _CURSOR.fullmatch(cursor)
    if not match:
        raise ValueError("Invalid Eightfold pagination cursor")
    walk = _Walk(
        variant=match["variant"],
        walk=int(match["walk"]),
        start=int(match["start"]),
        target=int(match["target"]),
        w1n=int(match["w1n"]),
        w1x=int(match["w1x"], 16),
        w1s=int(match["w1s"], 16),
        cn=int(match["cn"]),
        cx=int(match["cx"], 16),
        cs=int(match["cs"], 16),
    )
    if walk.start > MAX_START or walk.target > MAX_COUNT:
        raise ValueError("Eightfold pagination bound exceeded")
    return walk


def _id_hash(external_id: str) -> int:
    return int.from_bytes(hashlib.sha256(external_id.encode()).digest()[:8], "big")


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Eightfold text field")
    return value.strip() or None


def _job_id(value: object) -> int:
    if type(value) is not int or not 0 < value < 2**63:
        raise ConnectorParseError("Invalid Eightfold job id")
    return value


def _epoch(value: object) -> int:
    if type(value) is not int or not 0 < value < _MAX_EPOCH:
        raise ConnectorParseError("Invalid Eightfold timestamp")
    return value


def _locations(value: object) -> str | None:
    if not isinstance(value, list):
        raise ConnectorParseError("Invalid Eightfold locations")
    places: list[str] = []
    for item in value:
        place = _text(item)
        if place and place not in places:
            places.append(place)
    return "; ".join(places) or None


def _remote_raw(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or value not in _REMOTE_OPTIONS:
        raise ConnectorParseError("Invalid Eightfold work location option")
    # Explicit platform enum. remote_local is remote work restricted to a
    # locality (carried in location_raw); the normalizer reads "remote".
    return "remote" if value == "remote_local" else value


def _check_page(rows: object, count: object) -> tuple[list[dict[str, Any]], int]:
    if type(count) is not int or not 0 <= count <= MAX_COUNT:
        raise ConnectorParseError("Invalid Eightfold count")
    if not isinstance(rows, list) or len(rows) > PAGE_SIZE:
        raise ConnectorParseError("Invalid Eightfold positions page")
    if count == 0 and rows:
        raise ConnectorParseError("Eightfold rows returned for a zero count")
    checked: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ConnectorParseError("Invalid Eightfold position")
        checked.append(row)
    return checked, count


class EightfoldConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._domain_cache: dict[str, str] = {}

    def _host(self, tenant: Tenant) -> str:
        host = discover_careers(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or host != tenant.tenant_key
            or not _HOST.fullmatch(host)
        ):
            raise ValueError("Eightfold source and careers host do not match")
        return host

    def _config_variant(self, tenant: Tenant) -> str | None:
        variant = tenant.config.get("variant")
        if variant is None:
            return None
        if variant not in {"v2", "pcsx"}:
            raise ValueError("Invalid Eightfold variant in tenant config")
        return str(variant)

    async def _employer_domain(self, tenant: Tenant, host: str) -> str:
        configured = tenant.config.get("employer_domain")
        if configured is not None:
            if not isinstance(configured, str) or not _DOMAIN.fullmatch(configured):
                raise ValueError("Invalid Eightfold employer domain in tenant config")
            return configured
        cached = self._domain_cache.get(host)
        if cached is not None:
            return cached
        # The spec's derivation route: the robots-declared sitemap URL
        # carries ?domain={employer-domain}.
        response = await self.context.get(
            f"https://{host}/robots.txt", operation="eightfold.robots", public_read=True
        )
        response.raise_for_status()
        try:
            text = response.content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConnectorParseError("Invalid Eightfold robots.txt") from exc
        domains: set[str] = set()
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.lower().startswith("sitemap:"):
                query = urlsplit(stripped.split(":", 1)[1].strip()).query
                for value in parse_qs(query).get("domain", []):
                    if _DOMAIN.fullmatch(value):
                        domains.add(value)
        if len(domains) != 1:
            raise ValueError("Eightfold PCSX employer domain is not configured")
        domain = domains.pop()
        self._domain_cache[host] = domain
        return domain

    async def _get_json(self, url: str, operation: str) -> tuple[Any, int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        return parse_json_bounded(response.content), response.status_code

    def _v2_posting(self, row: dict[str, Any], host: str, company: str | None) -> EightfoldPosting:
        job_id = _job_id(row.get("id"))
        title = _text(row.get("name")) or _text(row.get("posting_name"))
        if not title:
            raise ConnectorParseError("Invalid Eightfold title")
        if "locations" not in row or "t_create" not in row:
            raise ConnectorParseError("Missing Eightfold v2 fields")
        if "work_location_option" not in row or "canonicalPositionUrl" not in row:
            raise ConnectorParseError("Missing Eightfold v2 fields")
        canonical = _text(row["canonicalPositionUrl"])
        if not canonical:
            raise ConnectorParseError("Missing Eightfold canonicalPositionUrl")
        try:
            parts = urlsplit(canonical)
            _ = parts.port
        except ValueError as exc:
            raise ConnectorParseError("Invalid Eightfold canonicalPositionUrl") from exc
        path = _JOB_PATH.fullmatch(parts.path)
        if (
            parts.scheme != "https"
            or parts.hostname != host
            or parts.username is not None
            or parts.fragment
            or "\\" in canonical
            or not path
            or int(path["job_id"]) != job_id
        ):
            raise ConnectorParseError("Invalid Eightfold canonicalPositionUrl")
        return EightfoldPosting(
            external_id=str(job_id),
            title=title,
            source_url=canonical,
            apply_urls=(canonical,),
            location_raw=_locations(row["locations"]),
            posted_at_raw=str(_epoch(row["t_create"])),
            company_raw=company,
            remote_raw=_remote_raw(row["work_location_option"]),
            raw=row,
            tenant_key=host,
            source_id=self.context.config.source_id,
            variant="v2",
        )

    def _pcsx_posting(self, row: dict[str, Any], host: str) -> EightfoldPosting:
        job_id = _job_id(row.get("id"))
        title = _text(row.get("name"))
        if not title:
            raise ConnectorParseError("Invalid Eightfold title")
        for field in ("locations", "creationTs", "workLocationOption", "positionUrl"):
            if field not in row:
                raise ConnectorParseError(f"Missing Eightfold PCSX field {field}")
        position_url = _text(row["positionUrl"])
        if not position_url:
            raise ConnectorParseError("Missing Eightfold positionUrl")
        try:
            parts = urlsplit(position_url)
        except ValueError as exc:
            raise ConnectorParseError("Invalid Eightfold positionUrl") from exc
        path = _JOB_PATH.fullmatch(parts.path)
        if (
            parts.scheme
            or parts.netloc
            or parts.fragment
            or "\\" in position_url
            or not path
            or int(path["job_id"]) != job_id
        ):
            raise ConnectorParseError("Invalid Eightfold positionUrl")
        source_url = f"https://{host}{position_url}"
        return EightfoldPosting(
            external_id=str(job_id),
            title=title,
            source_url=source_url,
            apply_urls=(source_url,),
            location_raw=_locations(row["locations"]),
            posted_at_raw=str(_epoch(row["creationTs"])),
            remote_raw=_remote_raw(row["workLocationOption"]),
            raw=row,
            tenant_key=host,
            source_id=self.context.config.source_id,
            variant="pcsx",
        )

    async def _fetch_page(
        self, tenant: Tenant, host: str, variant: str, start: int
    ) -> tuple[list[EightfoldPosting], int, int]:
        """Fetch and parse one engine page: (postings, count, http_status)."""
        if variant == "v2":
            data, status = await self._get_json(
                f"https://{host}/api/apply/v2/jobs?start={start}&num={PAGE_SIZE}",
                "eightfold.list",
            )
            if not isinstance(data, dict):
                raise ConnectorParseError("Expected an Eightfold v2 JSON object")
            rows, count = _check_page(data.get("positions"), data.get("count"))
            company = None
            branding = data.get("branding")
            if branding is not None:
                if not isinstance(branding, dict):
                    raise ConnectorParseError("Invalid Eightfold branding")
                company = _text(branding.get("companyName"))
            postings = [self._v2_posting(row, host, company) for row in rows]
        else:
            domain = await self._employer_domain(tenant, host)
            data, status = await self._get_json(
                f"https://{host}/api/pcsx/search?domain={quote(domain, safe='')}"
                f"&query=&location=&start={start}&num={PAGE_SIZE}",
                "eightfold.list",
            )
            if not isinstance(data, dict):
                raise ConnectorParseError("Expected an Eightfold PCSX JSON object")
            if data.get("status") != 200 or type(data.get("status")) is not int:
                raise ConnectorParseError("Invalid Eightfold PCSX status")
            error = data.get("error")
            if not isinstance(error, dict) or error.get("message") != "":
                raise ConnectorParseError("Invalid Eightfold PCSX error envelope")
            payload = data.get("data")
            if not isinstance(payload, dict):
                raise ConnectorParseError("Missing Eightfold PCSX data")
            rows, count = _check_page(payload.get("positions"), payload.get("count"))
            postings = [self._pcsx_posting(row, host) for row in rows]
        seen: set[str] = set()
        for posting in postings:
            if posting.external_id in seen:
                raise ConnectorParseError("Duplicate Eightfold job id in page")
            seen.add(posting.external_id)
        return postings, count, status

    async def _detect(
        self, tenant: Tenant, host: str
    ) -> tuple[str, list[EightfoldPosting], int, int]:
        """Detect the engine via the v2 list; a PCSX 403 selects PCSX."""
        try:
            postings, count, status = await self._fetch_page(tenant, host, "v2", 0)
            return "v2", postings, count, status
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 403:
                raise
            try:
                body = parse_json_bounded(exc.response.content)
            except ConnectorParseError:
                raise exc from None
            if not isinstance(body, dict) or body.get("message") != _PCSX_403_MESSAGE:
                raise
            postings, count, status = await self._fetch_page(tenant, host, "pcsx", 0)
            return "pcsx", postings, count, status

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host = self._host(tenant)
        if cursor is None:
            configured = self._config_variant(tenant)
            if configured is None:
                variant, postings, count, status = await self._detect(tenant, host)
            else:
                variant = configured
                postings, count, status = await self._fetch_page(tenant, host, variant, 0)
            state = _Walk(variant=variant, walk=1, start=0, target=count)
        else:
            state = _decode_cursor(cursor)
            postings, count, status = await self._fetch_page(
                tenant, host, state.variant, state.start
            )
        cn, cx, cs = state.cn, state.cx, state.cs
        for posting in postings:
            digest = _id_hash(posting.external_id)
            cn += 1
            cx ^= digest
            cs = (cs + digest) % 2**64
        target = count
        next_start = state.start + PAGE_SIZE
        walk_done = not postings or next_start >= target
        if not walk_done:
            advanced = replace(state, start=next_start, target=target, cn=cn, cx=cx, cs=cs)
            return ListingPage(
                tuple(postings),
                next_cursor=advanced.encode(),
                is_last=False,
                total_expected=target,
                http_status=status,
            )
        if state.walk == 1 and cn < target:
            # Shortfall against count: re-walk once before judging (the
            # result set can shift during offset paging).
            rewalk = _Walk(
                variant=state.variant, walk=2, start=0, target=target,
                w1n=cn, w1x=cx, w1s=cs,
            )
            return ListingPage(
                tuple(postings),
                next_cursor=rewalk.encode(),
                is_last=False,
                total_expected=target,
                http_status=status,
            )
        if state.walk == 2 and cn < target:
            stable = cn == state.w1n and cx == state.w1x and cs == state.w1s
            tolerance = max(2, math.ceil(0.005 * target))
            if stable and target - cn <= tolerance:
                # Reconciled shift: ingestion still verifies distinct ids.
                total_expected = cn
            else:
                total_expected = target
        else:
            total_expected = target
        return ListingPage(
            tuple(postings),
            next_cursor=None,
            is_last=True,
            total_expected=total_expected,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> EightfoldPosting:
        host = self._host(tenant)
        if (
            not isinstance(posting, EightfoldPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or posting.variant not in {"v2", "pcsx"}
            or not posting.external_id.isdigit()
        ):
            raise ValueError("Eightfold detail requires a posting of this source")
        # The v2 detail route serves both engines (verified on PCSX tenants).
        data, _status = await self._get_json(
            f"https://{host}/api/apply/v2/jobs/{posting.external_id}", "eightfold.detail"
        )
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected an Eightfold detail JSON object")
        if _job_id(data.get("id")) != int(posting.external_id):
            raise ConnectorParseError("Eightfold detail ID mismatch")
        if not _text(data.get("name")):
            raise ConnectorParseError("Invalid Eightfold detail title")
        description = data.get("job_description")
        if not isinstance(description, str):
            raise ConnectorParseError("Invalid Eightfold job_description")
        if "locations" in data:
            _locations(data["locations"])  # validate shape; listing stays authoritative
        return replace(
            posting,
            description_html=description,
            # remote_raw is a list-only signal (detail returns null): keep it.
            raw=data,
            listing_raw=posting.raw,
        )
