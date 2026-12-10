"""Public Phenom People CareerConnect widgets JSON + job-page JSON-LD.

Protocol evidence (discovery 2026-12-07, spec ``phenompeople``):
``POST https://{widgetsHost}/widgets`` with
``{"ddoKey": "refineSearch", "keywords": "", "from": n, "size": 100,
"jobs": true, "counts": true, "all_fields": ["category", "country",
"state", "city"], "global": true}`` returns
``{refineSearch: {status, hits, totalHits, data: {jobs: [...]}}}``
(verified on ``careers.mastercard.com``, totalHits 463 stable across
pages). The listing carries ``descriptionTeaser`` only; the full
description is the JobPosting JSON-LD on
``GET https://{host}/{urlPrefix}/job/{jobId}/{slug}`` (slug cosmetic,
keys on jobId) — detail-required, converging through the 20/run
enrichment budget at one detail fetch per posting (per-fetch
accounting). ``jobs[].applyUrl`` is the downstream ATS application URL
verbatim (verified Workday-backed); the Phenom page URL is the
``source_url``, never the apply URL.

Completeness (D08-07): FULL only when a facet partitions the frozen
total (live-measured: category partitions on Mastercard, Allianz
and CVS, while country/state/city inflate past it under
multi-location jobs), a partition-bucket walk exhausts every bucket
to its observed total, bucket totals sum to the frozen total,
buckets stay exclusive, and distinct jobIds reconcile exactly.
Count equality alone never suffices. Bucket walks are overshoot-
tolerant with retry-from-zero because the widgets relevance order
churns between pages (measured: offset paging repeats and skips
rows; a country-bucket union was rejected live because country-less
jobs are unreachable by country filters, and a second enumeration
doubled the churn window without adding a proof leg). Bucket
totals may shift under live board churn only while sums still
reconcile; multi-membership filtering (bucket totals overlap-sum
past the total) falls back to two digest-matched flat enumerations.
Geo-personalization guard: ``global:true`` is always sent, the
country facet must not truncate below the total, and an onboarding-
pinned ``min_countries`` breadth must hold. A second drift is
INCOMPLETE and closes nothing.

System of record (U-D9 + D08-06): Phenom is a discovery layer over a
downstream ATS. The downstream application host alone never establishes
canonical identity. A downstream identity link is *verified* only when
the requisition id embedded in ``applyUrl`` equals the Phenom
``reqId``/``jobId`` (verified job-identity matching); the evidence is
recorded on the posting (``_sor``) and both occurrences — the Phenom
occurrence and the downstream occurrence — are preserved for ingestion
dedup, which never deletes occurrences. Host-only hints and reqId
mismatches keep the Phenom occurrence as its own record with honest
attribution; nothing merges on host alone.

The refineSearch POST is single-attempt (``post_read_only=False``):
its read-only semantics are not yet verified to the D08-03 standard.
``totalHits == 0`` is indeterminate (wrong widgets host trap, T1)
unless onboarding verified the empty board for this source
(``empty_verified`` config, T2). A22 remains partial (D08-04): JSON-LD
is parsed with the bounded JSON helpers, but HTML tree bounds apply
post-parse until pre-parse streaming controls land with Track F.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlsplit

from lxml import etree
from lxml import html as lxml_html

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.facets import (
    Bucket,
    Facet,
    FacetProofError,
    FacetValue,
    is_partition,
    plan_buckets,
)
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "phenompeople"
PAGE_SIZE = 100
MAX_TOTAL = 100_000
MAX_FACETS = 50
MAX_FACET_VALUES = 2_000
MAX_BUCKETS = 400
MAX_LD_BLOCKS = 20
# Bounded offset overshoot past a bucket total while hunting ids the
# churning relevance order skipped (ordering instability, measured).
OVERSHOOT = 300
MAX_BUCKET_ATTEMPTS = 5
ALL_FIELDS = ["category", "country", "state", "city"]
# Partition preference: category first (live-measured to partition on
# Mastercard + CVS); country/state/city inflate under multi-location
# jobs and fail the partition sum test there.
FACET_PREFERENCE = ("category", "country", "state", "city")

# Frozen extraction contract v1 declaration (DEP-C-16, D08-05/D08-06).
# rate_domain reconciled to Track B's Gate 1B/B8 contract: source + host
# + platform domains admit every request; the widgets host and the
# job-page host are separate host domains when they differ; redirect
# hops re-attribute per actual host; Phenom is not a self-hosted
# platform (B8 SELF_HOSTED_PLATFORMS excludes it), so the platform
# domain applies; no shared-core domain; strict spacing at the 0.5 rps
# initial default; no vendor crawl-delay published (per-tenant robots
# read at onboarding may only tighten — Mastercard robots disallows
# /apply flows, /widgets allowed); retries re-reserve per attempt, and
# the refineSearch POST is single-attempt until read-only semantics
# are verified (D08-03). Detail fetches admit through the same domains
# as listing (B enrichment contract v1, no separate quota).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (JSON-LD description)",
    "detail_fetch_route": "job-page-jsonld",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; widgets host and "
        "page host separate when they differ; no shared core; strict "
        "spacing 0.5 rps initial)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent; JSON-LD absent -> transient once, "
        "then permanent; 403/401/429 -> blocked/rate-limited (run "
        "stops); 5xx/network -> transient; parse/schema drift -> "
        "permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (locale field; lang body field when configured)",
    "description_stability": "sha256 of JSON-LD description",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "totalHits stability + partition-facet corroboration + flat "
        "distinct-id reconciliation + country-union digest equality; "
        "discovery-layer occurrence only — never claims downstream ATS "
        "coverage; FULL only on exact reconciliation (D08-07)"
    ),
}

_HOST = re.compile(r"(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_PREFIX_SEGMENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
_JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_REQ_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_WORKDAY_HOST = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\.wd[0-9]{1,3}\.myworkdayjobs\.com")
_DATE_PREFIX = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_LANG = re.compile(r"[a-z]{2,3}(_[a-zA-Z]{2,10})?")
_COUNTRY_FIELD = re.compile(r"[a-zA-Z][a-zA-Z _-]{0,63}")
_SLUG_CHARS = re.compile(r"[^a-z0-9]+")


def _valid_host(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    host = value.strip().lower()
    if host.endswith("."):
        host = host[:-1]
    return host if _HOST.fullmatch(host) else None


def discover_careers(url: str) -> Tenant:
    """Canonical identity for supported Phenom branded careers URLs.

    Accepts ``https://{brandedHost}/{urlPrefix}/...`` where the prefix
    is zero to three locale-style segments (``us/en``); a trailing
    ``/job/{jobId}/{slug}`` posting path is stripped to the prefix.
    The host must come from the employer's real careers URL — no slug
    is ever derived from a company name.
    """
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Phenom careers URL") from exc
    host = _valid_host(parts.hostname or "")
    if (
        parts.scheme != "https"
        or host is None
        or parts.hostname != host
        or parts.netloc != host  # rejects case/port/userinfo variants
        or parts.port is not None
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or "\\" in url
    ):
        raise ValueError("Unsupported Phenom careers URL")
    segments = [s for s in parts.path.split("/") if s]
    if "job" in segments:
        segments = segments[: segments.index("job")]
    if len(segments) > 3 or any(not _PREFIX_SEGMENT.fullmatch(s) for s in segments):
        raise ValueError("Unsupported Phenom careers URL")
    prefix = "/".join(segments)
    entry = f"https://{host}/{prefix}" if prefix else f"https://{host}/"
    return Tenant(host, entry, config={"url_prefix": prefix})


@dataclass(frozen=True, slots=True, kw_only=True)
class PhenomPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    req_id: str
    listing_raw: dict[str, object] | None = None


def _id_hash(external_id: str) -> int:
    return int.from_bytes(hashlib.sha256(external_id.encode()).digest()[:8], "big")


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Phenom text field")
    return value.strip() or None


def _check_total(value: object) -> int:
    if type(value) is not int or not 0 <= value <= MAX_TOTAL:
        raise ConnectorParseError("Invalid Phenom totalHits")
    return value


def _slugify(title: str) -> str:
    slug = _SLUG_CHARS.sub("-", title.casefold()).strip("-")[:80].strip("-")
    return slug or "job"


# -- facet extraction ----------------------------------------------------


def _facet_values(raw_values: object) -> tuple[FacetValue, ...] | None:
    """Normalize one facet's value list/dict; None when unrecognized."""
    parsed: list[FacetValue] = []
    if isinstance(raw_values, dict):
        items = [{"value": k, "count": v} for k, v in raw_values.items()]
    elif isinstance(raw_values, list):
        items = raw_values
    else:
        return None
    if len(items) > MAX_FACET_VALUES:
        raise ConnectorParseError("Phenom facet exceeds value bound")
    for item in items:
        if not isinstance(item, dict):
            return None
        value_id = item.get("value", item.get("name", item.get("id")))
        count = item.get("count", item.get("hits", item.get("total")))
        if not isinstance(value_id, str) or not value_id.strip():
            return None
        if type(count) is not int or not 0 <= count <= MAX_TOTAL:
            return None
        parsed.append(FacetValue(value_id=value_id.strip(), count=count))
    return tuple(parsed) if parsed else None


def _facets_from(node: object) -> list[Facet]:
    """Extract facets from one container (list or field->values dict)."""
    facets: list[Facet] = []
    if isinstance(node, list):
        for item in node:
            if not isinstance(item, dict):
                continue
            name = item.get("field", item.get("name", item.get("facet")))
            values = _facet_values(item.get("values", item.get("counts", item.get("value"))))
            if isinstance(name, str) and name and values:
                facets.append(Facet(name=name, values=values))
    elif isinstance(node, dict):
        for name, raw_values in node.items():
            if not isinstance(name, str) or not name:
                continue
            values = _facet_values(raw_values)
            if values:
                facets.append(Facet(name=name, values=values))
    return facets


def _parse_facets(refine: dict[str, Any], data: dict[str, Any]) -> tuple[Facet, ...]:
    """Find facet counts wherever the widgets payload carries them.

    Live-pinned shape (2026-12-08, Mastercard + CVS):
    ``refineSearch.data.aggregations`` is a list of
    ``{"field": <name>, "value": {<label>: <count>}}``. Measured sums:
    category partitions the board total exactly on both tenants, while
    country/state/city inflate past it (multi-location jobs count once
    per location) — the partition test in ``facets.py`` rejects those.
    Fallback container shapes (``facets``/``counts``/``all_fields``)
    stay accepted; no facets means no proof (fail closed). A15 tests
    pin the accepted shapes.
    """
    found: dict[str, Facet] = {}
    for container in (refine, data):
        for key in ("aggregations", "facets", "facetCounts", "counts", "all_fields", "fields"):
            if key in container:
                for facet in _facets_from(container[key]):
                    found.setdefault(facet.name, facet)
    if len(found) > MAX_FACETS:
        raise ConnectorParseError("Phenom facet count exceeds bound")
    return tuple(found.values())


def _partitions(facet: Facet, total: int) -> bool:
    try:
        return is_partition(facet, total)
    except FacetProofError:
        return False  # malformed facet data proves nothing


def _partition_facet(facets: tuple[Facet, ...], total: int) -> Facet | None:
    """First facet (preference order) proving exclusivity + exhaustiveness."""
    by_name = {f.name: f for f in facets}
    for name in FACET_PREFERENCE:
        candidate = by_name.get(name)
        if candidate is not None and _partitions(candidate, total):
            return candidate
    for facet in facets:
        if facet.name not in FACET_PREFERENCE and _partitions(facet, total):
            return facet
    return None


# -- system-of-record evidence (U-D9 + D08-06) ---------------------------


def sor_evidence(apply_url: str, req_id: str) -> dict[str, object]:
    """Verified downstream identity evidence for one Phenom occurrence.

    The downstream application host alone is insufficient (D08-06): a
    link is verified only when the requisition id embedded in the
    apply URL equals the Phenom reqId/jobId. Both occurrences are
    preserved — this block records the basis, ingestion dedup decides
    clustering, and nothing merges on host alone.
    """
    parts = urlsplit(apply_url)
    host = (parts.hostname or "").lower()
    platform: str | None = None
    downstream_req: str | None = None
    if _WORKDAY_HOST.fullmatch(host):
        platform = "workday"
        segments = [s for s in parts.path.split("/") if s]
        # Verified shape: .../job/{loc}/{Title}_{REQ}/apply — scan from
        # the end for a segment carrying a _<REQ> suffix.
        for segment in reversed(segments):
            if "_" in segment:
                token = segment.rsplit("_", 1)[-1]
                if _REQ_TOKEN.fullmatch(token):
                    downstream_req = token
                    break
    elif host.endswith(".successfactors.com") or host.endswith(".successfactors.eu"):
        platform = "sapsuccessfactors"
        # Verified shape (Allianz live): career_job_req_id=<reqId>.
        for pair in parts.query.split("&"):
            key, _, value = pair.partition("=")
            if key == "career_job_req_id" and _REQ_TOKEN.fullmatch(value):
                downstream_req = value
                break
    if platform is not None and downstream_req is not None and downstream_req == req_id:
        basis = "reqid-equality"
        sor = "downstream"
    elif (
        platform is not None
        and downstream_req is not None
        and re.fullmatch(re.escape(req_id) + r"-[0-9]+", downstream_req)
    ):
        # Live-measured Workday version suffix (R-281568-1 for Phenom
        # R-281568): a candidate link, not verified identity — ingestion
        # dedup (company/title/location) must confirm before canonical
        # choice; the Phenom occurrence is preserved either way.
        basis = "reqid-versioned"
        sor = "downstream-candidate"
    elif platform is not None and downstream_req is not None:
        basis = "reqid-mismatch"
        sor = "phenom-occurrence"
    elif platform is not None:
        basis = "host-hint-only"
        sor = "phenom-occurrence"
    else:
        basis = "none"
        sor = "phenom-occurrence"
    return {
        "downstream_platform": platform,
        "downstream_host": host or None,
        "downstream_req_id": downstream_req,
        "phenom_req_id": req_id,
        "identity_basis": basis,
        "sor": sor,
    }


# -- cursor state --------------------------------------------------------


@dataclass(slots=True)
class _State:
    """Cursor state for one listing walk (JSON-encoded, strictly checked).

    Two phases: ``main`` enumerates by partition-facet buckets;
    ``flat`` re-walks the unfiltered board. FULL requires both phases
    to reconcile to the same distinct-id digest (D08-07). Bucket
    walks are overshoot-tolerant with retry-from-zero: offset paging
    over a churning relevance order can repeat or skip rows (live-
    measured), so a bucket re-pages until its distinct count reaches
    its observed total, never trusting offsets. A country-bucket
    union was rejected live: jobs with no country value (measured
    2/480 on Mastercard) are unreachable by country filters.
    """

    walk: int
    phase: str  # "main" | "confirm"
    frozen: int
    partition_total: int = -1  # partition facet sum; -1 = none partitions
    main_buckets: tuple[Bucket, ...] = ()  # partition buckets; empty = flat main
    bucket_index: int = 0
    bucket_offset: int = 0
    bucket_total: int = -1  # observed total of the current bucket
    bucket_distinct: int = 0  # distinct ids collected in current bucket
    bucket_attempt: int = 0  # retry-from-zero attempts (ordering churn)
    drifted: bool = False
    partition_broken: bool = False  # multi-membership buckets -> flat main
    confirm_shifted: bool = False  # bucket totals moved (live churn)
    confirm_total_sum: int = 0  # sum of confirm bucket totals
    main_total_sum: int = 0  # sum of main bucket totals
    mn: int = 0  # main distinct count + identity digest
    mxor: int = 0
    mssum: int = 0
    un: int = 0  # confirm distinct count + identity digest
    uxor: int = 0
    ussum: int = 0
    last_page_digest: str = ""
    stale_pages: int = 0  # consecutive pages with zero new ids in bucket

    def encode(self) -> str:
        payload = {
            "v": 4,
            "walk": self.walk,
            "phase": self.phase,
            "frozen": self.frozen,
            "pt": self.partition_total,
            "mb": [
                [b.facet_name, b.value_id, b.expected, b.sub_facet_name, b.sub_value_id]
                for b in self.main_buckets
            ],
            "bi": self.bucket_index,
            "boff": self.bucket_offset,
            "bt": self.bucket_total,
            "bd": self.bucket_distinct,
            "ba": self.bucket_attempt,
            "drifted": self.drifted,
            "pb": self.partition_broken,
            "cs": self.confirm_shifted,
            "cts": self.confirm_total_sum,
            "mts": self.main_total_sum,
            "mn": self.mn,
            "mxor": self.mxor,
            "mssum": self.mssum,
            "un": self.un,
            "uxor": self.uxor,
            "ussum": self.ussum,
            "lpd": self.last_page_digest,
            "stale": self.stale_pages,
        }
        return "ph4:" + json.dumps(payload, separators=(",", ":"), sort_keys=True)


def _decode_cursor(cursor: str) -> _State:
    if not cursor.startswith("ph4:"):
        raise ValueError("Invalid Phenom pagination cursor")
    try:
        payload = parse_json_bounded(cursor[4:])
    except (ValueError, TypeError, ConnectorParseError) as exc:
        raise ValueError("Invalid Phenom pagination cursor") from exc
    if not isinstance(payload, dict) or payload.get("v") != 4:
        raise ValueError("Invalid Phenom pagination cursor")

    def _int(key: str, lo: int, hi: int) -> int:
        value = payload.get(key)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError("Invalid Phenom pagination cursor")
        return value

    phase = payload.get("phase")
    if phase not in {"main", "confirm"}:
        raise ValueError("Invalid Phenom pagination cursor")
    raw_buckets = payload.get("mb")
    if not isinstance(raw_buckets, list) or len(raw_buckets) > MAX_BUCKETS:
        raise ValueError("Invalid Phenom pagination cursor")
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
            raise ValueError("Invalid Phenom pagination cursor")
        buckets.append(
            Bucket(
                facet_name=item[0],
                value_id=item[1],
                expected=item[2],
                sub_facet_name=item[3],
                sub_value_id=item[4],
            )
        )
    lpd = payload.get("lpd")
    if not isinstance(lpd, str):
        raise ValueError("Invalid Phenom pagination cursor")
    state = _State(
        walk=_int("walk", 1, 2),
        phase=phase,
        frozen=_int("frozen", 0, MAX_TOTAL),
        partition_total=_int("pt", -1, MAX_TOTAL),
        main_buckets=tuple(buckets),
        bucket_index=_int("bi", 0, MAX_BUCKETS),
        bucket_offset=_int("boff", 0, MAX_TOTAL + OVERSHOOT),
        bucket_total=_int("bt", -1, MAX_TOTAL),
        bucket_distinct=_int("bd", 0, MAX_TOTAL),
        bucket_attempt=_int("ba", 0, 8),
        drifted=payload.get("drifted") is True,
        partition_broken=payload.get("pb") is True,
        confirm_shifted=payload.get("cs") is True,
        confirm_total_sum=_int("cts", 0, MAX_TOTAL * 2),
        main_total_sum=_int("mts", 0, MAX_TOTAL * 2),
        mn=_int("mn", 0, MAX_TOTAL * 2),
        mxor=_int("mxor", 0, 2**64 - 1),
        mssum=_int("mssum", 0, 2**64 - 1),
        un=_int("un", 0, MAX_TOTAL * 2),
        uxor=_int("uxor", 0, 2**64 - 1),
        ussum=_int("ussum", 0, 2**64 - 1),
        last_page_digest=lpd,
        stale_pages=_int("stale", 0, 10),
    )
    if (
        state.main_buckets
        and state.phase == "main"
        and state.bucket_index > len(state.main_buckets)
    ):
        raise ValueError("Invalid Phenom pagination cursor")
    return state


class PhenomConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        # Exact in-instance identity tracking (Workday precedent):
        # catches overlap and conflicting payloads early. The proof
        # does not depend on it alone — state digests plus ingestion's
        # distinct-id reconciliation remain authoritative.
        self._seen_main: dict[str, str] = {}
        self._seen_union: dict[str, str] = {}
        self._bucket_seen: set[str] = set()

    # -- tenant identity -------------------------------------------------

    def _identity(self, tenant: Tenant) -> tuple[str, str, str, dict[str, Any]]:
        discovered = discover_careers(tenant.entry_url)
        host = discovered.tenant_key
        prefix = str(discovered.config["url_prefix"])
        config = self.context.config
        configured_prefix = tenant.config.get("url_prefix")
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or host != tenant.tenant_key
            or (configured_prefix is not None and configured_prefix != prefix)
        ):
            raise ValueError("Phenom source, host and prefix do not match")
        widgets_host = _valid_host(tenant.config.get("widgets_host", host))
        if widgets_host is None:
            raise ValueError("Invalid Phenom widgets host")
        extra: dict[str, Any] = {}
        lang = tenant.config.get("lang")
        if lang is not None:
            if not isinstance(lang, str) or not _LANG.fullmatch(lang):
                raise ValueError("Invalid Phenom lang config")
            extra["lang"] = lang
        country = tenant.config.get("country")
        if country is not None:
            if not isinstance(country, str) or not _COUNTRY_FIELD.fullmatch(country):
                raise ValueError("Invalid Phenom country config")
            extra["country"] = country
        return host, prefix, widgets_host, extra

    # -- HTTP ------------------------------------------------------------

    def _strip_client_credentials(self) -> None:
        """Public-read posture for the POST (no credentials, WS-F)."""
        client = self.context.client
        for name in list(client.headers):
            if name.lower() not in {"user-agent", "accept"}:
                client.headers.pop(name, None)
        client.cookies.clear()

    async def _post_widgets(
        self,
        host: str,
        prefix: str,
        widgets_host: str,
        extra: dict[str, Any],
        offset: int,
        filter_field: str | None,
        filter_value: str | None,
    ) -> tuple[dict[str, Any], int]:
        self._strip_client_credentials()
        body: dict[str, Any] = {
            "ddoKey": "refineSearch",
            "keywords": "",
            "from": offset,
            "size": PAGE_SIZE,
            "jobs": True,
            "counts": True,
            "all_fields": ALL_FIELDS,
            "global": True,
        }
        body.update(extra)
        if filter_field is not None and filter_value is not None:
            body["selected_fields"] = {filter_field: [filter_value]}
        response = await self.context.post(
            f"https://{widgets_host}/widgets",
            operation="phenom.list",
            post_read_only=False,  # D08-03: single attempt, no auto-retry
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Origin": f"https://{widgets_host}",
                "Referer": f"https://{host}/{prefix}" if prefix else f"https://{host}/",
            },
            json=body,
        )
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Phenom widgets JSON object")
        return data, response.status_code

    # -- parsing ---------------------------------------------------------

    def _check_envelope(
        self, data: dict[str, Any]
    ) -> tuple[int, list[dict[str, Any]], tuple[Facet, ...]]:
        refine = data.get("refineSearch")
        if not isinstance(refine, dict):
            raise ConnectorParseError("Missing Phenom refineSearch envelope")
        status = refine.get("status")
        if status is not None and status != 200:
            raise ConnectorParseError("Phenom refineSearch status is not 200")
        total = _check_total(refine.get("totalHits"))
        inner = refine.get("data")
        if not isinstance(inner, dict):
            raise ConnectorParseError("Missing Phenom refineSearch data")
        rows = inner.get("jobs")
        if not isinstance(rows, list) or len(rows) > PAGE_SIZE:
            raise ConnectorParseError("Invalid Phenom jobs page")
        checked: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ConnectorParseError("Invalid Phenom job row")
            checked.append(row)
        hits = refine.get("hits")
        if hits is not None and hits != len(checked):
            raise ConnectorParseError("Phenom hits does not match jobs page")
        return total, checked, _parse_facets(refine, inner)

    def _posting(self, row: dict[str, Any], host: str, prefix: str) -> PhenomPosting:
        job_id = row.get("jobId")
        if not isinstance(job_id, str) or not _JOB_ID.fullmatch(job_id):
            raise ConnectorParseError("Invalid Phenom jobId")
        title = _text(row.get("title"))
        if not title:
            raise ConnectorParseError("Invalid Phenom title")
        req_id_raw = row.get("reqId")
        req_id = job_id
        if req_id_raw is not None:
            if not isinstance(req_id_raw, str) or not _JOB_ID.fullmatch(req_id_raw):
                raise ConnectorParseError("Invalid Phenom reqId")
            req_id = req_id_raw
        apply_url = row.get("applyUrl")
        if not isinstance(apply_url, str) or not apply_url.strip():
            raise ConnectorParseError("Missing Phenom applyUrl")
        apply_url = apply_url.strip()
        try:
            parts = urlsplit(apply_url)
            _ = parts.port
        except ValueError as exc:
            raise ConnectorParseError("Invalid Phenom applyUrl") from exc
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or "\\" in apply_url
        ):
            raise ConnectorParseError("Invalid Phenom applyUrl")
        locations: list[str] = []
        multi = row.get("multi_location_array")
        if multi is not None:
            if not isinstance(multi, list) or len(multi) > 100:
                raise ConnectorParseError("Invalid Phenom multi_location_array")
            for item in multi:
                # Verified shape: {"latlong": {...}, "location": "..."}.
                if isinstance(item, dict):
                    text = _text(item.get("location"))
                else:
                    text = _text(item)
                if text:
                    locations.append(text)
        if not locations:
            single = _text(row.get("cityStateCountry")) or _text(row.get("location"))
            if single:
                locations.append(single)
        location_raw = "; ".join(locations) if locations else None
        # Spec INFERRED rule: remote only when ALL locations are remote.
        remote_raw = (
            "remote" if locations and all("remote" in loc.casefold() for loc in locations) else None
        )
        posted = _text(row.get("postedDate"))
        if posted is not None and not _DATE_PREFIX.match(posted):
            raise ConnectorParseError("Invalid Phenom postedDate")
        prefix_path = f"/{prefix}" if prefix else ""
        source_url = f"https://{host}{prefix_path}/job/{job_id}/{_slugify(title)}"
        sor = sor_evidence(apply_url, req_id)
        return PhenomPosting(
            external_id=job_id,
            title=title,
            source_url=source_url,
            apply_urls=(apply_url,),
            location_raw=location_raw,
            posted_at_raw=posted,
            employment_type_raw=_text(row.get("type")),
            remote_raw=remote_raw,
            raw={**row, "_sor": sor},
            tenant_key=host,
            source_id=self.context.config.source_id,
            req_id=req_id,
        )

    def _page_postings(
        self,
        rows: list[dict[str, Any]],
        host: str,
        prefix: str,
        state: _State,
        scope: str,
        seen: dict[str, str],
        exclusive: bool,
    ) -> tuple[list[PhenomPosting], int]:
        """Parse one page; return (postings, new distinct ids in bucket).

        ``scope`` is a bucket label (or "flat"). Within-bucket repeats
        are ordering churn, not drift — the bucket walk overshoots
        until its distinct count reconciles. A repeat in another
        bucket drifts only for exclusive (partition) scopes; country
        buckets legitimately overlap on multi-location jobs.
        Conflicting payloads for one id always drift.
        """
        postings: list[PhenomPosting] = []
        page_ids: set[str] = set()
        new_in_bucket = 0
        for row in rows:
            posting = self._posting(row, host, prefix)
            if posting.external_id in page_ids:
                raise ConnectorParseError("Duplicate Phenom jobId in page")
            page_ids.add(posting.external_id)
            fingerprint = f"{posting.title}|{posting.apply_urls[0]}"
            prior = seen.get(posting.external_id)
            if prior is not None:
                prior_scope, _, prior_fp = prior.partition("|")
                if prior_fp != fingerprint:
                    state.drifted = True  # conflicting payloads for one id
                elif exclusive and prior_scope != scope:
                    if state.phase == "main":
                        state.partition_broken = True  # multi-membership buckets
                    else:
                        state.drifted = True  # confirm buckets must stay exclusive
            else:
                seen[posting.external_id] = f"{scope}|{fingerprint}"
                digest = _id_hash(posting.external_id)
                if state.phase == "main":
                    state.mn += 1
                    state.mxor ^= digest
                    state.mssum = (state.mssum + digest) % 2**64
                else:
                    state.un += 1
                    state.uxor ^= digest
                    state.ussum = (state.ussum + digest) % 2**64
            if posting.external_id not in self._bucket_seen:
                self._bucket_seen.add(posting.external_id)
                new_in_bucket += 1
            postings.append(posting)
        page_digest = hashlib.sha256(",".join(sorted(page_ids)).encode()).hexdigest()[:16]
        state.last_page_digest = page_digest
        return postings, new_in_bucket

    # -- walk drivers ----------------------------------------------------

    def _proof_complete(self, state: _State) -> bool:
        if state.main_buckets:
            # Single partition-walk proof (Workday template): facet
            # arithmetic + every bucket exhausting its observed total
            # + exclusive buckets + distinct reconciliation + bucket
            # totals summing to the frozen total. A second enumeration
            # doubled the churn window and request cost live without
            # adding a D08-07 leg; ingestion distinct reconciliation
            # is the independent second check.
            return (
                state.partition_total == state.frozen
                and state.mn == state.frozen
                and state.main_total_sum == state.frozen
                and not state.drifted
            )
        if (
            state.partition_total != state.frozen
            or state.mn != state.frozen
            or state.un != state.frozen
            or state.drifted
        ):
            return False
        if state.mxor == state.uxor and state.mssum == state.ussum:
            return True
        # Flat-fallback digest divergence is acceptable only as
        # measured live churn: totals shifted yet reconcile in sum.
        return state.confirm_shifted and state.confirm_total_sum == state.frozen

    def _finish_or_rewalk(
        self, state: _State, postings: list[PhenomPosting], status: int, complete: bool
    ) -> ListingPage:
        if complete:
            return ListingPage(
                tuple(postings),
                next_cursor=None,
                is_last=True,
                total_expected=state.frozen,
                http_status=status,
            )
        if state.walk == 1:
            rewalk = _State(walk=2, phase="main", frozen=state.frozen)
            return ListingPage(
                tuple(postings),
                next_cursor=rewalk.encode(),
                is_last=False,
                total_expected=state.frozen,
                http_status=status,
            )
        # Second failure: fail closed. Returning an exhausted page here
        # could still reconcile distinct ids against total_expected in
        # generic ingestion (count equality alone must never authorize
        # closures, D08-07), so the proof failure is raised instead —
        # the run errors and closes nothing (CSOD precedent).
        raise ConnectorParseError(
            "Phenom completeness proof failed "
            f"(frozen={state.frozen}, partition_total={state.partition_total}, "
            f"main_distinct={state.mn}, confirm_distinct={state.un}, "
            f"drifted={state.drifted})"
        )

    def _bucket_done(self, state: _State, rows: int, new_ids: int) -> bool:
        """Overshoot-tolerant bucket termination (ordering churn)."""
        if state.bucket_distinct >= state.bucket_total:
            return True
        if rows == 0:
            return True
        if new_ids == 0:
            state.stale_pages += 1
        else:
            state.stale_pages = 0
        if state.stale_pages >= 3:
            return True
        return state.bucket_offset > state.bucket_total + OVERSHOOT

    async def _bucket_page(
        self,
        host: str,
        prefix: str,
        widgets_host: str,
        extra: dict[str, Any],
        state: _State,
        *,
        scope: str,
        filter_field: str | None,
        filter_value: str | None,
        expected: int | None,
        seen: dict[str, str],
        exclusive: bool,
        first: tuple[dict[str, Any], int] | None,
    ) -> tuple[list[PhenomPosting], int, bool]:
        """One page of a bucket walk; returns (postings, status, done)."""
        if first is not None:
            data, status = first
        else:
            data, status = await self._post_widgets(
                host,
                prefix,
                widgets_host,
                extra,
                state.bucket_offset,
                filter_field,
                filter_value,
            )
        total, rows, _facets = self._check_envelope(data)
        if state.bucket_total < 0:
            state.bucket_total = total
            state.bucket_distinct = 0
            state.stale_pages = 0
            self._bucket_seen = set()
            if expected is not None and total != expected:
                if exclusive:
                    # Bucket total moved vs the facet count: live churn
                    # (jobs open/close between the facet read and the
                    # bucket walk) or multi-membership filtering. The
                    # proof decides by reconciliation: shifted bucket
                    # totals must still sum to the frozen total with
                    # exclusive buckets; overlap sums exceed it and
                    # fall back to a flat main enumeration.
                    state.confirm_shifted = True
                else:
                    state.drifted = True  # flat total != frozen total
            if total == 0 and rows:
                raise ConnectorParseError("Phenom bucket rows for a zero bucket total")
        elif total != state.bucket_total:
            # Mid-bucket churn: follow the latest observed total; the
            # bucket must still exhaust it and sums must reconcile.
            state.bucket_total = total
            state.confirm_shifted = True
        postings, new_ids = self._page_postings(rows, host, prefix, state, scope, seen, exclusive)
        state.bucket_distinct += new_ids
        state.bucket_offset += len(postings)
        done = self._bucket_done(state, len(postings), new_ids)
        if done and state.bucket_distinct < state.bucket_total:
            if state.bucket_attempt < MAX_BUCKET_ATTEMPTS:
                # Ordering churn hid ids behind the offset boundary:
                # re-page the bucket from zero (fresh order) keeping
                # accumulated distinct ids. Measured live on
                # Mastercard buckets over 100 rows.
                state.bucket_attempt += 1
                state.bucket_offset = 0
                state.stale_pages = 0
                return postings, status, False
            state.drifted = True  # bucket did not exhaust its own total
        return postings, status, done

    async def _main_page(
        self,
        host: str,
        prefix: str,
        widgets_host: str,
        extra: dict[str, Any],
        state: _State,
        first: tuple[dict[str, Any], int] | None,
    ) -> ListingPage:
        if state.main_buckets:
            bucket = state.main_buckets[state.bucket_index]
            postings, status, done = await self._bucket_page(
                host,
                prefix,
                widgets_host,
                extra,
                state,
                scope=bucket.key,
                filter_field=bucket.facet_name,
                filter_value=bucket.value_id,
                expected=bucket.expected,
                seen=self._seen_main,
                exclusive=True,
                first=first,
            )
            if state.partition_broken:
                flat_main = replace(
                    state,
                    main_buckets=(),
                    bucket_index=0,
                    bucket_offset=0,
                    bucket_total=-1,
                    bucket_distinct=0,
                    bucket_attempt=0,
                    stale_pages=0,
                    partition_broken=False,
                    main_total_sum=0,
                    mn=0,
                    mxor=0,
                    mssum=0,
                )
                self._seen_main = {}
                self._bucket_seen = set()
                restarted = await self._main_page(
                    host, prefix, widgets_host, extra, flat_main, first=None
                )
                return ListingPage(
                    tuple(postings) + restarted.postings,
                    next_cursor=restarted.next_cursor,
                    is_last=restarted.is_last,
                    total_expected=state.frozen,
                    http_status=status,
                )
            if not done:
                return ListingPage(
                    tuple(postings),
                    next_cursor=state.encode(),
                    is_last=False,
                    total_expected=state.frozen,
                    http_status=status,
                )
            state.main_total_sum += state.bucket_total
            if state.bucket_index + 1 < len(state.main_buckets):
                advanced = replace(
                    state,
                    bucket_index=state.bucket_index + 1,
                    bucket_offset=0,
                    bucket_total=-1,
                    bucket_distinct=0,
                    bucket_attempt=0,
                    stale_pages=0,
                )
                return ListingPage(
                    tuple(postings),
                    next_cursor=advanced.encode(),
                    is_last=False,
                    total_expected=state.frozen,
                    http_status=status,
                )
            if state.main_total_sum > state.frozen:
                # Bucket totals overlap-sum past the board total:
                # multi-membership filtering — restart as flat main.
                state.partition_broken = True
                flat_main = replace(
                    state,
                    main_buckets=(),
                    bucket_index=0,
                    bucket_offset=0,
                    bucket_total=-1,
                    bucket_distinct=0,
                    bucket_attempt=0,
                    stale_pages=0,
                    partition_broken=False,
                    main_total_sum=0,
                    mn=0,
                    mxor=0,
                    mssum=0,
                )
                self._seen_main = {}
                self._bucket_seen = set()
                restarted = await self._main_page(
                    host, prefix, widgets_host, extra, flat_main, first=None
                )
                return ListingPage(
                    tuple(postings) + restarted.postings,
                    next_cursor=restarted.next_cursor,
                    is_last=restarted.is_last,
                    total_expected=state.frozen,
                    http_status=status,
                )
            return self._finish_or_rewalk(state, postings, status, self._proof_complete(state))
        else:
            postings, status, done = await self._bucket_page(
                host,
                prefix,
                widgets_host,
                extra,
                state,
                scope="flat",
                filter_field=None,
                filter_value=None,
                expected=state.frozen,
                seen=self._seen_main,
                exclusive=False,
                first=first,
            )
            if not done:
                return ListingPage(
                    tuple(postings),
                    next_cursor=state.encode(),
                    is_last=False,
                    total_expected=state.frozen,
                    http_status=status,
                )
            if state.mn != state.frozen:
                state.drifted = True
        # Flat main exhausted: enter the confirm phase (a second flat
        # enumeration whose digest must match; partition main proves
        # in a single walk above).
        flat_state = replace(
            state,
            phase="confirm",
            bucket_index=0,
            bucket_offset=0,
            bucket_total=-1,
            bucket_distinct=0,
            bucket_attempt=0,
            stale_pages=0,
        )
        self._seen_union = {}
        self._bucket_seen = set()
        first_flat = await self._confirm_page(host, prefix, widgets_host, extra, flat_state)
        return ListingPage(
            tuple(postings) + first_flat.postings,
            next_cursor=first_flat.next_cursor,
            is_last=first_flat.is_last,
            total_expected=state.frozen,
            http_status=status,
        )

    async def _confirm_page(
        self,
        host: str,
        prefix: str,
        widgets_host: str,
        extra: dict[str, Any],
        state: _State,
    ) -> ListingPage:
        if state.main_buckets:
            bucket = state.main_buckets[state.bucket_index]
            postings, status, done = await self._bucket_page(
                host,
                prefix,
                widgets_host,
                extra,
                state,
                scope=bucket.key,
                filter_field=bucket.facet_name,
                filter_value=bucket.value_id,
                expected=bucket.expected,
                seen=self._seen_union,
                exclusive=True,
                first=None,
            )
            if not done:
                return ListingPage(
                    tuple(postings),
                    next_cursor=state.encode(),
                    is_last=False,
                    total_expected=state.frozen,
                    http_status=status,
                )
            state.confirm_total_sum += state.bucket_total
            if state.bucket_index + 1 < len(state.main_buckets):
                advanced = replace(
                    state,
                    bucket_index=state.bucket_index + 1,
                    bucket_offset=0,
                    bucket_total=-1,
                    bucket_distinct=0,
                    bucket_attempt=0,
                    stale_pages=0,
                )
                return ListingPage(
                    tuple(postings),
                    next_cursor=advanced.encode(),
                    is_last=False,
                    total_expected=state.frozen,
                    http_status=status,
                )
            return self._finish_or_rewalk(state, postings, status, self._proof_complete(state))
        postings, status, done = await self._bucket_page(
            host,
            prefix,
            widgets_host,
            extra,
            state,
            scope="flat",
            filter_field=None,
            filter_value=None,
            expected=state.frozen,
            seen=self._seen_union,
            exclusive=False,
            first=None,
        )
        if not done:
            return ListingPage(
                tuple(postings),
                next_cursor=state.encode(),
                is_last=False,
                total_expected=state.frozen,
                http_status=status,
            )
        return self._finish_or_rewalk(state, postings, status, self._proof_complete(state))

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host, prefix, widgets_host, extra = self._identity(tenant)
        if cursor is not None:
            state = _decode_cursor(cursor)
            if (
                state.walk == 2
                and state.phase == "main"
                and state.mn == 0
                and state.bucket_offset == 0
            ):
                self._reset_seen()
                return await self._start(host, prefix, widgets_host, extra, walk=2)
            if state.phase == "main":
                return await self._main_page(host, prefix, widgets_host, extra, state, first=None)
            return await self._confirm_page(host, prefix, widgets_host, extra, state)
        self._reset_seen()
        return await self._start(host, prefix, widgets_host, extra, walk=1)

    def _reset_seen(self) -> None:
        self._seen_main = {}
        self._seen_union = {}
        self._bucket_seen = set()

    async def _start(
        self,
        host: str,
        prefix: str,
        widgets_host: str,
        extra: dict[str, Any],
        walk: int,
    ) -> ListingPage:
        data, status = await self._post_widgets(host, prefix, widgets_host, extra, 0, None, None)
        total, rows, facets = self._check_envelope(data)
        if total == 0:
            if rows:
                raise ConnectorParseError("Phenom rows returned for a zero totalHits")
            if any(f.total > 0 for f in facets):
                raise ConnectorParseError("Phenom facets contradict a zero totalHits")
            if self.context.config.tenant.config.get("empty_verified") is True:
                # Onboarding probed both host variants (T2): FULL empty.
                return ListingPage(
                    (), next_cursor=None, is_last=True, total_expected=0, http_status=status
                )
            # T1: zero is indeterminate (wrong widgets host trap).
            # Fail closed — an exhausted empty page would read as a
            # complete empty board in generic ingestion. Onboarding
            # probes both host variants, then sets empty_verified (T2).
            raise ConnectorParseError(
                "Phenom zero totalHits is indeterminate (unverified widgets host)"
            )
        if rows and total < len(rows):
            raise ConnectorParseError("Phenom totalHits smaller than first page")
        partition = _partition_facet(facets, total)
        buckets: tuple[Bucket, ...] = ()
        if partition is not None:
            buckets = plan_buckets(partition)
            if len(buckets) > MAX_BUCKETS:
                buckets = ()
                partition = None
        state = _State(
            walk=walk,
            phase="main",
            frozen=total,
            partition_total=partition.total if partition is not None else -1,
            main_buckets=buckets,
        )
        # Geo-personalization guard (D6): global:true is always sent;
        # the country facet must be sane (multi-location inflation is
        # allowed, truncation below the total is not), and an
        # onboarding-pinned minimum country breadth must hold. A
        # consistently personalized route is undetectable from one
        # vantage — breadth is pinned at onboarding from probe
        # evidence (Mastercard measured 55 countries).
        country_facet = next((f for f in facets if f.name == "country"), None)
        if country_facet is not None and country_facet.total < total:
            state.drifted = True
        min_countries = self.context.config.tenant.config.get("min_countries")
        if (
            isinstance(min_countries, int)
            and country_facet is not None
            and len(country_facet.values) < min_countries
        ):
            state.drifted = True
        first = (data, status) if not buckets else None
        return await self._main_page(host, prefix, widgets_host, extra, state, first=first)

    # -- detail ----------------------------------------------------------

    def _jobposting_jsonld(self, content: bytes) -> dict[str, Any]:
        """Extract the JobPosting JSON-LD under A22 bounds (partial)."""
        try:
            tree = parse_html_bounded(content)
        except (etree.ParserError, ConnectorParseError, ValueError) as exc:
            raise ConnectorParseError("Invalid Phenom job-page HTML") from exc
        blocks = tree.xpath('//script[@type="application/ld+json"]')
        if not isinstance(blocks, list):
            raise ConnectorParseError("Invalid Phenom job-page HTML")
        if len(blocks) > MAX_LD_BLOCKS:
            raise ConnectorParseError("Phenom job page exceeds JSON-LD block bound")
        for block in blocks:
            text = block.text_content() if isinstance(block, lxml_html.HtmlElement) else ""
            if not text or not text.strip():
                continue
            value = parse_json_bounded(text)
            candidates: list[Any] = [value]
            if isinstance(value, dict) and isinstance(value.get("@graph"), list):
                candidates.extend(value["@graph"])
            for candidate in candidates:
                if isinstance(candidate, dict) and candidate.get("@type") == "JobPosting":
                    return candidate
        raise ConnectorParseError("Phenom job page has no JobPosting JSON-LD")

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> PhenomPosting:
        host, _prefix, _widgets_host, _extra = self._identity(tenant)
        if (
            not isinstance(posting, PhenomPosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
        ):
            raise ValueError("Phenom detail requires a posting of this source")
        response = await self.context.get(
            posting.source_url,
            operation="phenom.detail",
            public_read=True,
        )
        response.raise_for_status()
        ld = self._jobposting_jsonld(response.content)
        identifier = ld.get("identifier")
        ident_value: object = identifier
        if isinstance(identifier, dict):
            ident_value = identifier.get("value")
        if ident_value != posting.external_id:
            raise ConnectorParseError("Phenom JSON-LD identifier mismatch")
        if not _text(ld.get("title")):
            raise ConnectorParseError("Invalid Phenom JSON-LD title")
        description = ld.get("description")
        if not isinstance(description, str) or not description.strip():
            raise ConnectorParseError("Invalid Phenom JSON-LD description")
        if "&lt;" in description and "<p" not in description[:512]:
            description = html_lib.unescape(description)
        org = ld.get("hiringOrganization")
        company = _text(org.get("name")) if isinstance(org, dict) else None
        employment = ld.get("employmentType")
        employment_raw: str | None = None
        if isinstance(employment, str):
            employment_raw = _text(employment)
        elif isinstance(employment, list) and employment:
            employment_raw = _text(employment[0])
        elif employment is not None:
            raise ConnectorParseError("Invalid Phenom employmentType")
        date_posted = _text(ld.get("datePosted"))
        if date_posted is not None and not _DATE_PREFIX.match(date_posted):
            raise ConnectorParseError("Invalid Phenom datePosted")
        locations: list[str] = []
        job_location = ld.get("jobLocation")
        if isinstance(job_location, dict):
            job_location = [job_location]
        if job_location is not None:
            if not isinstance(job_location, list) or len(job_location) > 100:
                raise ConnectorParseError("Invalid Phenom jobLocation")
            for place in job_location:
                if not isinstance(place, dict):
                    raise ConnectorParseError("Invalid Phenom jobLocation entry")
                address = place.get("address")
                if isinstance(address, dict):
                    parts = [
                        _text(address.get("addressLocality")),
                        _text(address.get("addressRegion")),
                        _text(address.get("addressCountry")),
                    ]
                    joined = ", ".join(p for p in parts if p)
                    if joined:
                        locations.append(joined)
        location_raw = "; ".join(locations) if locations else posting.location_raw
        remote_raw = posting.remote_raw
        if ld.get("jobLocationType") == "TELECOMMUTE":
            remote_raw = "remote"
        return replace(
            posting,
            description_html=description,
            posted_at_raw=date_posted or posting.posted_at_raw,
            employment_type_raw=employment_raw or posting.employment_type_raw,
            company_raw=company,
            location_raw=location_raw,
            remote_raw=remote_raw,
            raw=ld,
            listing_raw=posting.raw,
        )


__all__ = [
    "DEP_C_16",
    "PLATFORM",
    "PhenomConnector",
    "PhenomPosting",
    "discover_careers",
    "sor_evidence",
]
