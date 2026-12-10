"""Public Workday CXS career-site JSON (POST listing + GET detail).

Protocol evidence (discovery 2026-12-07, spec ``workday``; CXS is
undocumented by the vendor, so the A15 contract tests are the gate):
``POST https://{tenant}.{wdN}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs``
with ``{"appliedFacets": {}, "limit": 20, "offset": n, "searchText": ""}``
returns ``{total, jobPostings, facets, userAuthenticated}`` (verified on
``nvidia.wd5.myworkdayjobs.com`` / ``NVIDIAExternalCareerSite``). The
unfiltered ``total`` caps at 2,000 while facet sums measured 2,667, so
boards at the cap enumerate by facet partition (see ``facets.py``):
freeze ``S`` from two corroborating facet sums, walk each bucket of an
exclusive/exhaustive facet, recurse once when a bucket itself reaches
2,000, and reconcile bucket counts, collected rows, and the second facet
sum. ``total`` is only trustworthy at offset 0 (a verified page-2
response carried ``total: 0`` with 20 rows); later totals are ignored.
``GET .../wday/cxs/{tenant}/{site}{externalPath}`` returns
``jobPostingInfo`` with the HTML description, ``startDate`` and
``timeType`` — detail-required, so descriptions converge through the
20/run enrichment budget at one detail fetch per posting (per-fetch
accounting, D08-01). Listing ``postedOn`` is relative text and is never
parsed as a date; ``bulletFields[0]`` is the stable requisition id.

The CXS search POST is single-attempt (``post_read_only=False``): its
read-only semantics are not yet verified to the D08-03 standard, so no
automatic retry is permitted until the coordinator records that
verification. Wrong site ids fail closed (404/403), never as an empty
board. Completeness is FULL only when the facet proof (or the flat
count walk below the cap) reconciles exactly; anything else leaves
``total_expected`` unmet so ingestion closes nothing.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.facets import (
    Bucket,
    Facet,
    FacetProofError,
    FacetValue,
    PartitionWalk,
    choose_partition,
    frozen_total_from_facets,
    needs_recursion,
    plan_buckets,
    plan_sub_buckets,
)
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "workday"
PAGE_SIZE = 20
CAP = 2_000
MAX_TOTAL = 100_000
MAX_FACETS = 50
MAX_FACET_VALUES = 500
MAX_BUCKETS = 400
# Partition preference (D6 §1): category first; location facets are
# usually non-exclusive (multi-location inflation) and fail the sum
# test, so they are only reached when they genuinely partition.
FACET_PREFERENCE = ("jobFamilyGroup", "workerSubType", "timeType", "jobFamily")

# Frozen extraction contract v1 declaration (DEP-C-16, D08-01/D08-05).
# rate_domain reconciled to Track B's Gate 1B/B8 contract: source + host
# + platform domains admit every request (listing POST, detail GET,
# redirect hops re-attributed per actual host); Workday is not a
# self-hosted platform, so the platform domain applies; no shared-core
# domain (single-vendor tenants); strict spacing at the 0.5 rps initial
# default; no vendor crawl-delay published (per-tenant robots read at
# onboarding may only tighten); retries re-reserve per attempt, and the
# CXS POST is single-attempt until read-only semantics are verified.
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html",
    "detail_fetch_route": "cxs-get-detail",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; no shared core; "
        "strict spacing 0.5 rps initial)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent; 403/401/429 -> blocked/rate-limited "
        "(run stops); 5xx/network -> transient; parse/schema drift -> "
        "permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (detail text as posted)",
    "description_stability": "sha256 of jobDescription HTML",
    "permission_basis": (
        "M23 class pending Track F acknowledgement "
        "(0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "facet-partition proof (frozen S from >=2 facet sums, bucket "
        "reconciliation) or flat count walk below cap; FULL only on exact "
        "reconciliation"
    ),
}

_HOST = re.compile(r"(?P<tenant>[a-z0-9][a-z0-9-]{0,62})\.wd[0-9]{1,3}\.myworkdayjobs\.com")
_SITE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_LOCALE = re.compile(r"[a-z]{2}(?:-[A-Za-z]{2})?")
_EXTERNAL_PATH = re.compile(r"/job/[^/\s]{1,200}/[^/\s]{1,300}")
_REQ_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_FACET_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def discover_careers(url: str) -> Tenant:
    """Canonical identity for supported Workday career-site URLs.

    Accepts ``https://{tenant}.{wdN}.myworkdayjobs.com/{site}/...`` and
    locale-prefixed posting URLs; all three unknowns (tenant, shard,
    site) come from the URL itself, never guessed from a company name.
    """
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Workday careers URL") from exc
    host_match = _HOST.fullmatch(parts.hostname or "")
    if (
        parts.scheme != "https"
        or not host_match
        or parts.netloc != parts.hostname  # rejects case/port/userinfo variants
        or parts.port is not None
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or "\\" in url
    ):
        raise ValueError("Unsupported Workday careers URL")
    host = parts.hostname or ""
    segments = [s for s in parts.path.split("/") if s]
    if segments and _LOCALE.fullmatch(segments[0]):
        segments = segments[1:]
    if not segments or not _SITE.fullmatch(segments[0]):
        raise ValueError("Unsupported Workday careers URL")
    site = segments[0]
    return Tenant(host, f"https://{host}/{site}", config={"site": site})


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkdayPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    site: str
    external_path: str
    listing_raw: dict[str, object] | None = None


def _id_hash(external_id: str) -> int:
    return int.from_bytes(hashlib.sha256(external_id.encode()).digest()[:8], "big")


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Workday text field")
    return value.strip() or None


def _check_total(value: object) -> int:
    if type(value) is not int or not 0 <= value <= MAX_TOTAL:
        raise ConnectorParseError("Invalid Workday total")
    return value


def _parse_facets(value: object) -> tuple[Facet, ...]:
    """Parse the CXS facet list, flattening one grouping level.

    Grouping facets (e.g. ``locationMainGroup``) carry nested facet
    objects as values; their children are the countable facets.
    """
    if value is None:
        return ()
    if not isinstance(value, list) or len(value) > MAX_FACETS:
        raise ConnectorParseError("Invalid Workday facets")
    facets: list[Facet] = []

    def add(node: dict[str, Any]) -> None:
        name = node.get("facetParameter")
        values = node.get("values")
        if not isinstance(name, str) or not name or not isinstance(values, list):
            raise ConnectorParseError("Invalid Workday facet")
        if len(values) > MAX_FACET_VALUES:
            raise ConnectorParseError("Workday facet exceeds value bound")
        parsed: list[FacetValue] = []
        for item in values:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid Workday facet value")
            if "facetParameter" in item:  # grouping child
                add(item)
                continue
            value_id = item.get("id")
            count = item.get("count")
            if not isinstance(value_id, str) or not _FACET_ID.fullmatch(value_id):
                raise ConnectorParseError("Invalid Workday facet value id")
            if type(count) is not int or not 0 <= count <= MAX_TOTAL:
                raise ConnectorParseError("Invalid Workday facet count")
            parsed.append(FacetValue(value_id=value_id, count=count))
        if parsed:
            facets.append(Facet(name=name, values=tuple(parsed)))

    for node in value:
        if not isinstance(node, dict):
            raise ConnectorParseError("Invalid Workday facet")
        add(node)
    if len(facets) > MAX_FACETS:
        raise ConnectorParseError("Workday facet count exceeds bound")
    return tuple(facets)


@dataclass(slots=True)
class _State:
    """Cursor state for one listing walk (JSON-encoded, strictly checked)."""

    walk: int
    mode: str  # "flat" | "facet"
    frozen: int
    offset: int = 0  # flat mode offset
    facet_name: str = ""
    buckets: tuple[Bucket, ...] = ()
    bucket_index: int = 0
    bucket_offset: int = 0
    collected: dict[str, int] = field(default_factory=dict)
    observed: dict[str, int] = field(default_factory=dict)
    drifted: bool = False
    n: int = 0
    xor: int = 0
    ssum: int = 0
    last_page_digest: str = ""

    def encode(self) -> str:
        payload = {
            "v": 1,
            "walk": self.walk,
            "mode": self.mode,
            "frozen": self.frozen,
            "offset": self.offset,
            "facet": self.facet_name,
            "buckets": [
                [b.facet_name, b.value_id, b.expected, b.sub_facet_name, b.sub_value_id]
                for b in self.buckets
            ],
            "bi": self.bucket_index,
            "boff": self.bucket_offset,
            "collected": self.collected,
            "observed": self.observed,
            "drifted": self.drifted,
            "n": self.n,
            "xor": self.xor,
            "ssum": self.ssum,
            "lpd": self.last_page_digest,
        }
        return "wd1:" + json.dumps(payload, separators=(",", ":"), sort_keys=True)


def _decode_cursor(cursor: str) -> _State:
    if not cursor.startswith("wd1:"):
        raise ValueError("Invalid Workday pagination cursor")
    try:
        payload = parse_json_bounded(cursor[4:])
    except (ValueError, TypeError, ConnectorParseError) as exc:
        raise ValueError("Invalid Workday pagination cursor") from exc
    if not isinstance(payload, dict) or payload.get("v") != 1:
        raise ValueError("Invalid Workday pagination cursor")

    def _int(key: str, lo: int, hi: int) -> int:
        value = payload.get(key)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError("Invalid Workday pagination cursor")
        return value

    mode = payload.get("mode")
    if mode not in {"flat", "facet"}:
        raise ValueError("Invalid Workday pagination cursor")
    raw_buckets = payload.get("buckets")
    if not isinstance(raw_buckets, list) or len(raw_buckets) > MAX_BUCKETS:
        raise ValueError("Invalid Workday pagination cursor")
    buckets: list[Bucket] = []
    for item in raw_buckets:
        if (
            not isinstance(item, list)
            or len(item) != 5
            or not isinstance(item[0], str)
            or not isinstance(item[1], str)
            or type(item[2]) is not int
            or not 0 <= item[2] <= MAX_TOTAL
            or not (item[3] is None or isinstance(item[3], str))
            or not (item[4] is None or isinstance(item[4], str))
        ):
            raise ValueError("Invalid Workday pagination cursor")
        buckets.append(
            Bucket(
                facet_name=item[0],
                value_id=item[1],
                expected=item[2],
                sub_facet_name=item[3],
                sub_value_id=item[4],
            )
        )
    def _int_map(key: str) -> dict[str, int]:
        mapping = payload.get(key)
        if not isinstance(mapping, dict) or len(mapping) > MAX_BUCKETS:
            raise ValueError("Invalid Workday pagination cursor")
        out: dict[str, int] = {}
        for map_key, value in mapping.items():
            if (
                not isinstance(map_key, str)
                or type(value) is not int
                or not 0 <= value <= MAX_TOTAL
            ):
                raise ValueError("Invalid Workday pagination cursor")
            out[map_key] = value
        return out

    collected = _int_map("collected")
    observed = _int_map("observed")
    facet_name = payload.get("facet")
    lpd = payload.get("lpd")
    if not isinstance(facet_name, str) or not isinstance(lpd, str):
        raise ValueError("Invalid Workday pagination cursor")
    state = _State(
        walk=_int("walk", 1, 2),
        mode=mode,
        frozen=_int("frozen", 0, MAX_TOTAL),
        offset=_int("offset", 0, MAX_TOTAL),
        facet_name=facet_name,
        buckets=tuple(buckets),
        bucket_index=_int("bi", 0, MAX_BUCKETS),
        bucket_offset=_int("boff", 0, MAX_TOTAL),
        collected=collected,
        observed=observed,
        drifted=payload.get("drifted") is True,
        n=_int("n", 0, MAX_TOTAL * 2),
        xor=_int("xor", 0, 2**64 - 1),
        ssum=_int("ssum", 0, 2**64 - 1),
        last_page_digest=lpd,
    )
    if state.mode == "facet" and (not state.buckets or state.bucket_index > len(state.buckets)):
        raise ValueError("Invalid Workday pagination cursor")
    return state


class WorkdayConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        # Exact in-instance identity tracking (JOIN precedent): catches
        # cross-bucket overlap and conflicting payloads early. The proof
        # does not depend on it — counts plus ingestion's distinct-id
        # reconciliation remain authoritative across instance resumes.
        self._seen: dict[str, str] = {}

    # -- tenant identity -------------------------------------------------

    def _identity(self, tenant: Tenant) -> tuple[str, str, str]:
        discovered = discover_careers(tenant.entry_url)
        host = discovered.tenant_key
        site = str(discovered.config["site"])
        config = self.context.config
        configured_site = tenant.config.get("site")
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or host != tenant.tenant_key
            or (configured_site is not None and configured_site != site)
        ):
            raise ValueError("Workday source, host and site do not match")
        match = _HOST.fullmatch(host)
        assert match is not None  # discover_careers validated the shape
        return host, match["tenant"], site

    # -- HTTP ------------------------------------------------------------

    def _strip_client_credentials(self) -> None:
        """Public-read posture for the POST (no credentials, WS-F)."""
        client = self.context.client
        for name in list(client.headers):
            if name.lower() not in {"user-agent", "accept"}:
                client.headers.pop(name, None)
        client.cookies.clear()

    async def _post_jobs(
        self, host: str, tenant_label: str, site: str, offset: int,
        applied: dict[str, list[str]],
    ) -> tuple[dict[str, Any], int]:
        self._strip_client_credentials()
        response = await self.context.post(
            f"https://{host}/wday/cxs/{tenant_label}/{site}/jobs",
            operation="workday.list",
            post_read_only=False,  # D08-03: single attempt, no auto-retry
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Origin": f"https://{host}",
                "Referer": f"https://{host}/{site}/",
            },
            json={
                "appliedFacets": applied,
                "limit": PAGE_SIZE,
                "offset": offset,
                "searchText": "",
            },
        )
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Workday CXS JSON object")
        return data, response.status_code

    # -- parsing ---------------------------------------------------------

    def _check_envelope(
        self, data: dict[str, Any]
    ) -> tuple[int, list[dict[str, Any]], tuple[Facet, ...]]:
        if data.get("userAuthenticated") is not False:
            raise ConnectorParseError("Workday CXS session is not public")
        total = _check_total(data.get("total"))
        rows = data.get("jobPostings")
        if not isinstance(rows, list) or len(rows) > PAGE_SIZE:
            raise ConnectorParseError("Invalid Workday jobPostings page")
        checked: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ConnectorParseError("Invalid Workday job posting row")
            checked.append(row)
        return total, checked, _parse_facets(data.get("facets"))

    def _posting(self, row: dict[str, Any], host: str, site: str) -> WorkdayPosting:
        title = _text(row.get("title"))
        external_path = row.get("externalPath")
        bullets = row.get("bulletFields")
        if not title:
            raise ConnectorParseError("Invalid Workday title")
        if not isinstance(external_path, str) or not _EXTERNAL_PATH.fullmatch(external_path):
            raise ConnectorParseError("Invalid Workday externalPath")
        if (
            not isinstance(bullets, list)
            or not bullets
            or not isinstance(bullets[0], str)
            or not _REQ_ID.fullmatch(bullets[0])
        ):
            raise ConnectorParseError("Invalid Workday bulletFields requisition id")
        locations = _text(row.get("locationsText"))
        source_url = f"https://{host}/{site}{external_path}"
        return WorkdayPosting(
            external_id=bullets[0],
            title=title,
            source_url=source_url,
            apply_urls=(source_url,),
            location_raw=locations,
            # Explicit text signal only; absence never implies onsite.
            remote_raw="remote" if locations and "remote" in locations.lower() else None,
            raw=row,
            tenant_key=host,
            source_id=self.context.config.source_id,
            site=site,
            external_path=external_path,
        )

    def _page_postings(
        self, rows: list[dict[str, Any]], host: str, site: str, state: _State, bucket_key: str
    ) -> list[WorkdayPosting]:
        postings: list[WorkdayPosting] = []
        page_ids: set[str] = set()
        for row in rows:
            posting = self._posting(row, host, site)
            if posting.external_id in page_ids:
                raise ConnectorParseError("Duplicate Workday requisition id in page")
            page_ids.add(posting.external_id)
            fingerprint = f"{posting.title}|{posting.external_path}"
            prior = self._seen.get(posting.external_id)
            if prior is not None and prior != f"{bucket_key}|{fingerprint}":
                # Same id in another bucket, or conflicting payload:
                # the partition is not exclusive — proof fails.
                state.drifted = True
            self._seen[posting.external_id] = f"{bucket_key}|{fingerprint}"
            digest = _id_hash(posting.external_id)
            state.n += 1
            state.xor ^= digest
            state.ssum = (state.ssum + digest) % 2**64
            postings.append(posting)
        page_digest = hashlib.sha256(
            ",".join(sorted(page_ids)).encode()
        ).hexdigest()[:16]
        if postings and page_digest == state.last_page_digest:
            state.drifted = True  # wrap-around page repeat
        state.last_page_digest = page_digest
        return postings

    # -- walk drivers ----------------------------------------------------

    def _finish_or_rewalk(
        self, state: _State, postings: list[WorkdayPosting], status: int, complete: bool
    ) -> ListingPage:
        if complete:
            return ListingPage(
                tuple(postings), next_cursor=None, is_last=True,
                total_expected=state.frozen, http_status=status,
            )
        if state.walk == 1:
            # Fresh re-walk marker: mode/plan are re-derived at _start.
            rewalk = _State(walk=2, mode="flat", frozen=state.frozen)
            return ListingPage(
                tuple(postings), next_cursor=rewalk.encode(), is_last=False,
                total_expected=state.frozen, http_status=status,
            )
        # Second failure: leave total_expected unmet; ingestion closes nothing.
        return ListingPage(
            tuple(postings), next_cursor=None, is_last=True,
            total_expected=state.frozen, http_status=status,
        )

    async def _flat_page(
        self, host: str, tenant_label: str, site: str, state: _State,
        first: tuple[dict[str, Any], int] | None,
    ) -> ListingPage:
        if first is not None:
            data, status = first
        else:
            data, status = await self._post_jobs(host, tenant_label, site, state.offset, {})
        _total, rows, _facets = self._check_envelope(data)
        postings = self._page_postings(rows, host, site, state, "flat")
        collected = state.offset + len(postings)
        if collected > state.frozen:
            state.drifted = True
        done = collected >= state.frozen or not postings
        if not done:
            advanced = replace(state, offset=collected)
            return ListingPage(
                tuple(postings), next_cursor=advanced.encode(), is_last=False,
                total_expected=state.frozen, http_status=status,
            )
        complete = collected == state.frozen and not state.drifted
        return self._finish_or_rewalk(state, postings, status, complete)

    async def _facet_page(
        self, host: str, tenant_label: str, site: str, state: _State
    ) -> ListingPage:
        bucket = state.buckets[state.bucket_index]
        applied: dict[str, list[str]] = {bucket.facet_name: [bucket.value_id]}
        if bucket.sub_facet_name is not None and bucket.sub_value_id is not None:
            applied[bucket.sub_facet_name] = [bucket.sub_value_id]
        data, status = await self._post_jobs(
            host, tenant_label, site, state.bucket_offset, applied
        )
        total, rows, facets = self._check_envelope(data)
        if state.bucket_offset == 0:
            state.observed[bucket.key] = total
            if total != bucket.expected:
                state.drifted = True
            if needs_recursion(bucket.expected, CAP) and bucket.sub_facet_name is None:
                # Bucket at the cap: sub-partition before walking it.
                try:
                    sub_facet = choose_partition(facets, bucket.expected, FACET_PREFERENCE)
                    subs = plan_sub_buckets(bucket, sub_facet)
                except FacetProofError:
                    state.drifted = True
                    return self._finish_or_rewalk(state, [], status, complete=False)
                buckets = (
                    state.buckets[: state.bucket_index]
                    + subs
                    + state.buckets[state.bucket_index + 1 :]
                )
                if len(buckets) > MAX_BUCKETS:
                    state.drifted = True
                    return self._finish_or_rewalk(state, [], status, complete=False)
                state.buckets = buckets
                state.bucket_offset = 0
                return await self._facet_page(host, tenant_label, site, state)
        postings = self._page_postings(rows, host, site, state, bucket.key)
        bucket_collected = state.collected.get(bucket.key, 0) + len(postings)
        state.collected[bucket.key] = bucket_collected
        if bucket_collected > bucket.expected:
            state.drifted = True
        bucket_done = bucket_collected >= bucket.expected or not postings
        if not bucket_done:
            advanced = replace(state, bucket_offset=state.bucket_offset + PAGE_SIZE)
            return ListingPage(
                tuple(postings), next_cursor=advanced.encode(), is_last=False,
                total_expected=state.frozen, http_status=status,
            )
        if state.bucket_index + 1 < len(state.buckets):
            advanced = replace(
                state, bucket_index=state.bucket_index + 1, bucket_offset=0
            )
            return ListingPage(
                tuple(postings), next_cursor=advanced.encode(), is_last=False,
                total_expected=state.frozen, http_status=status,
            )
        walk = PartitionWalk(
            frozen_total=state.frozen,
            second_facet_total=state.frozen,
            buckets=state.buckets,
            observed_totals=dict(state.observed),
            collected=dict(state.collected),
            drifted=state.drifted,
        )
        return self._finish_or_rewalk(state, postings, status, walk.is_complete())

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host, tenant_label, site = self._identity(tenant)
        if cursor is not None:
            state = _decode_cursor(cursor)
            if state.walk == 2 and state.offset == 0 and state.bucket_index == 0 and state.n == 0:
                self._seen = {}
                return await self._start(host, tenant_label, site, walk=2)
            if state.mode == "flat":
                return await self._flat_page(host, tenant_label, site, state, first=None)
            return await self._facet_page(host, tenant_label, site, state)
        self._seen = {}
        return await self._start(host, tenant_label, site, walk=1)

    async def _start(self, host: str, tenant_label: str, site: str, walk: int) -> ListingPage:
        data, status = await self._post_jobs(host, tenant_label, site, 0, {})
        total, rows, facets = self._check_envelope(data)
        if total == 0:
            if rows:
                raise ConnectorParseError("Workday rows returned for a zero total")
            # Verified tenant/site with an empty board (T2): FULL empty.
            return ListingPage(
                (), next_cursor=None, is_last=True, total_expected=0, http_status=status
            )
        if total < CAP:
            state = _State(walk=walk, mode="flat", frozen=total)
            return await self._flat_page(host, tenant_label, site, state, first=(data, status))
        # At/over the cap: the frozen total comes from corroborated facets.
        try:
            frozen = frozen_total_from_facets(facets)
            partition = choose_partition(facets, frozen, FACET_PREFERENCE)
        except FacetProofError:
            state = _State(walk=walk, mode="facet", frozen=total)
            return self._finish_or_rewalk(state, [], status, complete=False)
        buckets = plan_buckets(partition)
        if len(buckets) > MAX_BUCKETS:
            state = _State(walk=walk, mode="facet", frozen=frozen)
            return self._finish_or_rewalk(state, [], status, complete=False)
        state = _State(
            walk=walk, mode="facet", frozen=frozen,
            facet_name=partition.name, buckets=buckets,
        )
        return await self._facet_page(host, tenant_label, site, state)

    # -- detail ----------------------------------------------------------

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> WorkdayPosting:
        host, tenant_label, site = self._identity(tenant)
        if (
            not isinstance(posting, WorkdayPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or posting.site != site
        ):
            raise ValueError("Workday detail requires a posting of this source")
        response = await self.context.get(
            f"https://{host}/wday/cxs/{tenant_label}/{site}{posting.external_path}",
            operation="workday.detail",
            public_read=True,
        )
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Workday detail JSON object")
        if data.get("userAuthenticated") is not False:
            raise ConnectorParseError("Workday CXS session is not public")
        info = data.get("jobPostingInfo")
        org = data.get("hiringOrganization")
        if not isinstance(info, dict) or not isinstance(org, dict):
            raise ConnectorParseError("Missing Workday detail sections")
        if _text(info.get("jobReqId")) != posting.external_id:
            raise ConnectorParseError("Workday detail requisition id mismatch")
        if _text(info.get("jobPostingSiteId")) != site:
            raise ConnectorParseError("Workday detail site mismatch")
        if not _text(info.get("title")):
            raise ConnectorParseError("Invalid Workday detail title")
        description = info.get("jobDescription")
        if not isinstance(description, str):
            raise ConnectorParseError("Invalid Workday jobDescription")
        start_date = _text(info.get("startDate"))
        if start_date is not None and not _DATE.fullmatch(start_date):
            raise ConnectorParseError("Invalid Workday startDate")
        external_url = _text(info.get("externalUrl"))
        if external_url is not None:
            try:
                parts = urlsplit(external_url)
            except ValueError as exc:
                raise ConnectorParseError("Invalid Workday externalUrl") from exc
            if (
                parts.scheme != "https"
                or parts.hostname != host
                or parts.path != f"/{site}{posting.external_path}"
            ):
                raise ConnectorParseError("Workday externalUrl does not match posting")
        location = _text(info.get("location")) or posting.location_raw
        additional = info.get("additionalLocations")
        if additional is not None:
            if not isinstance(additional, list):
                raise ConnectorParseError("Invalid Workday additionalLocations")
            extras = [_text(item) for item in additional]
            joined = "; ".join(e for e in extras if e)
            if joined:
                location = f"{location}; {joined}" if location else joined
        return replace(
            posting,
            description_html=description,
            posted_at_raw=start_date,
            employment_type_raw=_text(info.get("timeType")),
            company_raw=_text(org.get("name")),
            location_raw=location,
            remote_raw=(
                "remote" if location and "remote" in location.lower() else posting.remote_raw
            ),
            raw=data,
            listing_raw=posting.raw,
        )


__all__ = ["DEP_C_16", "PLATFORM", "WorkdayConnector", "WorkdayPosting", "discover_careers"]
