"""Public Oracle Recruiting CE REST (sites + findReqs listing + detail).

Protocol evidence (discovery 2026-12-07, spec ``oraclerecruiting``;
facet/filter/detail behaviour re-probed 2026-12-08, see Wave 1b slice-2
evidence): ``GET {origin}/hcmRestApi/resources/latest/recruitingCESites``
enumerates a host's Candidate Experience sites;
``GET .../recruitingCEJobRequisitions?finder=findReqs;siteNumber=...``
lists requisitions with an authoritative ``TotalJobsCount`` (verified on
Marriott ``ejwl.fa.us2.oraclecloud.com`` / ``CX``, 12,392 jobs). One
query window caps at 10,000 records, so boards at the cap enumerate by
facet partition (see ``facets.py``): freeze ``TotalJobsCount``, walk an
exclusive/exhaustive facet (``facetsList=CATEGORIES;LOCATIONS;
ORGANIZATIONS;WORKPLACE_TYPES`` returns per-value ``TotalCount`` lists;
filters are ``selected{Facet}Facet={Id}``), recurse once when a bucket
reaches 10,000, reconcile bucket counts + collected rows + a second
partitioning facet, and re-read the total at the end (D08-07: count
equality alone never authorizes closures).

The wrong-site trap is the acceptance gate: an unknown ``siteNumber``
returns 200 with a default site's jobs (live-confirmed 2026-12-08:
``ZZ_INVALID_1`` returned 12,582 jobs echoing the requested site), so
the configured site is validated against ``recruitingCESites`` before
any listing is trusted (T1); an empty board is FULL only on a validated
site (T2); first-page rows must cohere with the facet payload (T3).

Descriptions are detail-only (list ``ShortDescriptionStr`` verified
empty): ``GET .../recruitingCEJobRequisitionDetails?finder=ById;...``
returns the three ``External*Str`` HTML fields. The detail resource
connection-reset from discovery egress (2026-12-07) and again from
implementation egress (2026-12-08 probe); listing and detail therefore
carry separate evidence verdicts, and detail failures degrade to
``description_missing`` without touching listing completeness.
Detail-required: descriptions converge through the 20/run enrichment
budget at one detail fetch per posting (per-fetch accounting).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import quote, urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.facets import (
    Bucket,
    Facet,
    FacetProofError,
    FacetValue,
    PartitionWalk,
    choose_partition,
    is_partition,
    needs_recursion,
    plan_buckets,
    plan_sub_buckets,
)
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "oraclerecruiting"
# Server caps finder limit at 200 rows (verified 2026-12-08: limit=500
# returned 200 rows); 200 halves walk length vs 100, reducing drift
# exposure on large boards.
PAGE_SIZE = 200
CAP = 10_000
MAX_TOTAL = 250_000
MAX_FACET_VALUES = 1_000
MAX_BUCKETS = 500
MAX_SITES_PAGES = 10
# Facet name -> (response field, finder filter variable). Preference
# order follows D6 §1 (category first); a facet whose counts do not sum
# to the frozen total is rejected by the proof, never corrected.
FACETS: dict[str, tuple[str, str]] = {
    "CATEGORIES": ("categoriesFacet", "selectedCategoriesFacet"),
    "ORGANIZATIONS": ("organizationsFacet", "selectedOrganizationsFacet"),
    "WORKPLACE_TYPES": ("workplaceTypesFacet", "selectedWorkplaceTypesFacet"),
    "LOCATIONS": ("locationsFacet", "selectedLocationsFacet"),
}
FACET_PREFERENCE = tuple(FACETS)
FACETS_LIST = ";".join(FACETS)

# Frozen extraction contract v1 declaration (DEP-C-16, D08-05).
# rate_domain reconciled to Track B's Gate 1B/B8 contract: source + host
# + platform domains admit every request (sites, listing, detail;
# redirect hops re-attributed per actual host); Oracle CE is not a
# self-hosted platform, so the platform domain applies; no shared-core
# domain (single-vendor tenants; multi-site hosts share the host domain
# by attribution, which is the correct shared surface); strict spacing
# at the 0.5 rps initial default; no vendor crawl-delay published and
# robots.txt 404 on the verified host (per-host robots read at
# onboarding may only tighten); GET retries re-reserve per attempt.
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html",
    "detail_fetch_route": "recruitingCEJobRequisitionDetails",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; no shared core; "
        "strict spacing 0.5 rps initial)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent; 403/401/429 -> blocked/rate-limited "
        "(run stops); 5xx/network/reset -> transient; detail fields "
        "absent -> permanent for that posting; parse/schema drift -> "
        "permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (detail text as posted)",
    "description_stability": (
        "sha256 of ExternalDescriptionStr + ExternalResponsibilitiesStr "
        "+ ExternalQualificationsStr concatenation"
    ),
    "permission_basis": (
        "M23 class pending Track F acknowledgement "
        "(0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "facet-partition proof (frozen TotalJobsCount, bucket "
        "reconciliation, second partitioning facet, end re-read) or flat "
        "count walk below cap; FULL only on exact reconciliation; "
        "listing and detail verdicts reported separately"
    ),
}

_HOST = re.compile(
    r"(?P<label>[a-z0-9][a-z0-9-]{0,62})\.fa\.(?P<pod>[a-z0-9]{2,12})\.oraclecloud\.com"
)
_SITE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_LOCALE = re.compile(r"[a-z]{2}(?:-[A-Za-z]{2})?")
_REQ_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_FACET_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def discover_careers(url: str) -> Tenant:
    """Canonical identity for supported Oracle CE career-site URLs.

    Accepts ``https://{label}.fa.{pod}.oraclecloud.com/hcmUI/
    CandidateExperience/{locale}/sites/{siteNumber}/...``; host and
    site come from the URL itself, never guessed from a company name.
    """
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Oracle Recruiting careers URL") from exc
    if (
        parts.scheme != "https"
        or not _HOST.fullmatch(parts.hostname or "")
        or parts.netloc != parts.hostname  # rejects case/port/userinfo variants
        or parts.port is not None
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or "\\" in url
    ):
        raise ValueError("Unsupported Oracle Recruiting careers URL")
    host = parts.hostname or ""
    segments = [s for s in parts.path.split("/") if s]
    if (
        len(segments) < 5
        or segments[0] != "hcmUI"
        or segments[1] != "CandidateExperience"
        or not _LOCALE.fullmatch(segments[2])
        or segments[3] != "sites"
        or not _SITE.fullmatch(segments[4])
    ):
        raise ValueError("Unsupported Oracle Recruiting careers URL")
    site = segments[4]
    entry = f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}"
    return Tenant(host, entry, config={"site": site})


@dataclass(frozen=True, slots=True, kw_only=True)
class OraclePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    site: str
    listing_raw: dict[str, object] | None = None


def _id_hash(external_id: str) -> int:
    return int.from_bytes(hashlib.sha256(external_id.encode()).digest()[:8], "big")


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Oracle text field")
    return value.strip() or None


def _check_total(value: object) -> int:
    if type(value) is not int or not 0 <= value <= MAX_TOTAL:
        raise ConnectorParseError("Invalid Oracle TotalJobsCount")
    return value


def _parse_facets(item: dict[str, Any]) -> tuple[Facet, ...]:
    """Parse the per-facet ``{Id, Name, TotalCount}`` value lists."""
    facets: list[Facet] = []
    for name, (field_name, _var) in FACETS.items():
        raw = item.get(field_name)
        if raw is None:
            continue
        if not isinstance(raw, list) or len(raw) > MAX_FACET_VALUES:
            raise ConnectorParseError(f"Invalid Oracle {field_name}")
        values: list[FacetValue] = []
        for entry in raw:
            if not isinstance(entry, dict):
                raise ConnectorParseError(f"Invalid Oracle {field_name} value")
            raw_id = entry.get("Id")
            if type(raw_id) is int:
                value_id = str(raw_id)
            elif isinstance(raw_id, str):
                value_id = raw_id
            else:
                raise ConnectorParseError(f"Invalid Oracle {field_name} value id")
            if not _FACET_ID.fullmatch(value_id):
                raise ConnectorParseError(f"Invalid Oracle {field_name} value id")
            count = entry.get("TotalCount")
            if type(count) is not int or not 0 <= count <= MAX_TOTAL:
                raise ConnectorParseError(f"Invalid Oracle {field_name} count")
            values.append(FacetValue(value_id=value_id, count=count))
        if values:
            facets.append(Facet(name=name, values=tuple(values)))
    return tuple(facets)


def _second_facet_total(facets: tuple[Facet, ...], chosen: Facet, frozen: int) -> int:
    """Total of an independent facet that also partitions ``frozen``.

    Prefers a corroborating facet with at least two values; a
    single-value facet corroborates the total only. Returns -1 when no
    second facet partitions, which fails the proof (D08-07).
    """
    fallback = -1
    for facet in facets:
        if facet.name == chosen.name or not is_partition(facet, frozen):
            continue
        if len(facet.values) >= 2:
            return facet.total
        fallback = facet.total
    return fallback


@dataclass(slots=True)
class _State:
    """Cursor state for one listing walk (JSON-encoded, strictly checked)."""

    walk: int
    mode: str  # "flat" | "facet"
    frozen: int
    offset: int = 0  # flat mode offset
    facet_name: str = ""
    second_total: int = -1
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
            "second": self.second_total,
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
        return "or1:" + json.dumps(payload, separators=(",", ":"), sort_keys=True)


def _decode_cursor(cursor: str) -> _State:
    if not cursor.startswith("or1:"):
        raise ValueError("Invalid Oracle pagination cursor")
    try:
        payload = parse_json_bounded(cursor[4:])
    except (ValueError, TypeError, ConnectorParseError) as exc:
        raise ValueError("Invalid Oracle pagination cursor") from exc
    if not isinstance(payload, dict) or payload.get("v") != 1:
        raise ValueError("Invalid Oracle pagination cursor")

    def _int(key: str, lo: int, hi: int) -> int:
        value = payload.get(key)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError("Invalid Oracle pagination cursor")
        return value

    mode = payload.get("mode")
    if mode not in {"flat", "facet"}:
        raise ValueError("Invalid Oracle pagination cursor")
    raw_buckets = payload.get("buckets")
    if not isinstance(raw_buckets, list) or len(raw_buckets) > MAX_BUCKETS:
        raise ValueError("Invalid Oracle pagination cursor")
    buckets: list[Bucket] = []
    for item in raw_buckets:
        if (
            not isinstance(item, list)
            or len(item) != 5
            or not isinstance(item[0], str)
            or item[0] not in FACETS
            or not isinstance(item[1], str)
            or type(item[2]) is not int
            or not 0 <= item[2] <= MAX_TOTAL
            or not (item[3] is None or item[3] in FACETS)
            or not (item[4] is None or isinstance(item[4], str))
        ):
            raise ValueError("Invalid Oracle pagination cursor")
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
            raise ValueError("Invalid Oracle pagination cursor")
        out: dict[str, int] = {}
        for map_key, value in mapping.items():
            if (
                not isinstance(map_key, str)
                or type(value) is not int
                or not 0 <= value <= MAX_TOTAL
            ):
                raise ValueError("Invalid Oracle pagination cursor")
            out[map_key] = value
        return out

    facet_name = payload.get("facet")
    lpd = payload.get("lpd")
    if not isinstance(facet_name, str) or not isinstance(lpd, str):
        raise ValueError("Invalid Oracle pagination cursor")
    state = _State(
        walk=_int("walk", 1, 2),
        mode=mode,
        frozen=_int("frozen", 0, MAX_TOTAL),
        offset=_int("offset", 0, MAX_TOTAL),
        facet_name=facet_name,
        second_total=_int("second", -1, MAX_TOTAL),
        buckets=tuple(buckets),
        bucket_index=_int("bi", 0, MAX_BUCKETS),
        bucket_offset=_int("boff", 0, MAX_TOTAL),
        collected=_int_map("collected"),
        observed=_int_map("observed"),
        drifted=payload.get("drifted") is True,
        n=_int("n", 0, MAX_TOTAL * 2),
        xor=_int("xor", 0, 2**64 - 1),
        ssum=_int("ssum", 0, 2**64 - 1),
        last_page_digest=lpd,
    )
    if state.mode == "facet" and (not state.buckets or state.bucket_index > len(state.buckets)):
        raise ValueError("Invalid Oracle pagination cursor")
    return state


class OracleConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        # Exact in-instance identity tracking (Workday/JOIN precedent):
        # catches cross-bucket overlap and conflicting payloads early.
        # The proof does not depend on it — counts plus ingestion's
        # distinct-id reconciliation remain authoritative across resumes.
        self._seen: dict[str, str] = {}
        self._site_validated = False

    # -- tenant identity -------------------------------------------------

    def _identity(self, tenant: Tenant) -> tuple[str, str]:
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
            raise ValueError("Oracle source, host and site do not match")
        return host, site

    # -- HTTP ------------------------------------------------------------

    async def _get_json(self, url: str, operation: str) -> tuple[dict[str, Any], int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected an Oracle CE JSON object")
        return data, response.status_code

    async def _validate_site(self, host: str, site: str) -> None:
        """T1 gate: the configured site must exist on this host.

        An unknown siteNumber silently serves a default site's jobs, so
        listing data is trusted only after ``recruitingCESites``
        confirms the site (active, not replaced). Absence is an
        onboarding error, never an empty board.
        """
        if self._site_validated:
            return
        offset = 0
        for _ in range(MAX_SITES_PAGES):
            data, _status = await self._get_json(
                f"https://{host}/hcmRestApi/resources/latest/recruitingCESites"
                f"?onlyData=true&limit=200&offset={offset}",
                "oracle.sites",
            )
            items = data.get("items")
            if not isinstance(items, list):
                raise ConnectorParseError("Invalid Oracle recruitingCESites payload")
            for item in items:
                if not isinstance(item, dict):
                    raise ConnectorParseError("Invalid Oracle site entry")
                if item.get("SiteNumber") != site:
                    continue
                if item.get("ReplacementSiteNumber") is not None:
                    raise ValueError(
                        "Oracle site has been replaced; registry site must be updated"
                    )
                if item.get("StatusCode") != "ORA_ACTIVE":
                    raise ValueError("Oracle site is not active")
                self._site_validated = True
                return
            count = data.get("count")
            if data.get("hasMore") is not True or type(count) is not int or count <= 0:
                break
            offset += count
        raise ValueError(
            "Oracle siteNumber not found on host (wrong-site trap guard)"
        )

    async def _listing(
        self, host: str, site: str, offset: int, bucket: Bucket | None, with_facets: bool
    ) -> tuple[dict[str, Any], int]:
        finder = (
            f"findReqs;siteNumber={site},limit={PAGE_SIZE},offset={offset},"
            "sortBy=POSTING_DATES_DESC"
        )
        if bucket is not None:
            finder += f",{FACETS[bucket.facet_name][1]}={bucket.value_id}"
            if bucket.sub_facet_name is not None and bucket.sub_value_id is not None:
                finder += f",{FACETS[bucket.sub_facet_name][1]}={bucket.sub_value_id}"
        if with_facets:
            finder += f",facetsList={FACETS_LIST}"
        url = (
            f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
            f"?onlyData=true&expand=requisitionList.secondaryLocations"
            f"&finder={quote(finder, safe=';,=')}"
        )
        return await self._get_json(url, "oracle.list")

    # -- parsing ---------------------------------------------------------

    def _check_envelope(
        self, data: dict[str, Any]
    ) -> tuple[int, list[dict[str, Any]], tuple[Facet, ...]]:
        items = data.get("items")
        if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
            raise ConnectorParseError("Invalid Oracle listing envelope")
        item = items[0]
        total = _check_total(item.get("TotalJobsCount"))
        rows = item.get("requisitionList")
        if not isinstance(rows, list) or len(rows) > PAGE_SIZE:
            raise ConnectorParseError("Invalid Oracle requisitionList page")
        checked: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ConnectorParseError("Invalid Oracle requisition row")
            checked.append(row)
        return total, checked, _parse_facets(item)

    def _posting(self, row: dict[str, Any], host: str, site: str) -> OraclePosting:
        title = _text(row.get("Title"))
        raw_id = row.get("Id")
        if type(raw_id) is int:
            external_id = str(raw_id)
        elif isinstance(raw_id, str):
            external_id = raw_id
        else:
            raise ConnectorParseError("Invalid Oracle requisition Id")
        if not title or not _REQ_ID.fullmatch(external_id):
            raise ConnectorParseError("Invalid Oracle requisition identity")
        posted = _text(row.get("PostedDate"))
        if posted is not None and not _DATE.fullmatch(posted):
            raise ConnectorParseError("Invalid Oracle PostedDate")
        location = _text(row.get("PrimaryLocation"))
        secondary = row.get("secondaryLocations")
        if secondary is not None:
            if not isinstance(secondary, list):
                raise ConnectorParseError("Invalid Oracle secondaryLocations")
            extras: list[str] = []
            for entry in secondary:
                if isinstance(entry, str):
                    text = entry.strip()
                elif isinstance(entry, dict):
                    text = (
                        _text(entry.get("LocationName"))
                        or _text(entry.get("Name"))
                        or _text(entry.get("Location"))
                        or ""
                    )
                else:
                    raise ConnectorParseError("Invalid Oracle secondaryLocation entry")
                if text:
                    extras.append(text)
            if extras:
                location = "; ".join([location, *extras]) if location else "; ".join(extras)
        employment = None
        for key in ("JobSchedule", "WorkerType", "ContractType", "JobType"):
            value = _text(row.get(key))
            if value is not None and value != "None":
                employment = value
                break
        workplace = _text(row.get("WorkplaceType"))
        source_url = (
            f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{external_id}"
        )
        return OraclePosting(
            external_id=external_id,
            title=title,
            source_url=source_url,
            apply_urls=(source_url,),
            location_raw=location,
            posted_at_raw=posted,
            company_raw=_text(row.get("LegalEmployer")) or _text(row.get("Organization")),
            employment_type_raw=employment,
            # Explicit workplace signal only; absence never implies onsite.
            remote_raw=workplace.lower() if workplace else None,
            raw=row,
            tenant_key=host,
            source_id=self.context.config.source_id,
            site=site,
        )

    def _page_postings(
        self, rows: list[dict[str, Any]], host: str, site: str, state: _State, bucket_key: str
    ) -> list[OraclePosting]:
        postings: list[OraclePosting] = []
        page_ids: set[str] = set()
        for row in rows:
            posting = self._posting(row, host, site)
            if posting.external_id in page_ids:
                raise ConnectorParseError("Duplicate Oracle requisition id in page")
            page_ids.add(posting.external_id)
            fingerprint = f"{posting.title}|{posting.posted_at_raw or ''}"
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
        page_digest = hashlib.sha256(",".join(sorted(page_ids)).encode()).hexdigest()[:16]
        if postings and page_digest == state.last_page_digest:
            state.drifted = True  # wrap-around page repeat
        state.last_page_digest = page_digest
        return postings

    # -- walk drivers ----------------------------------------------------

    def _finish_or_rewalk(
        self, state: _State, postings: list[OraclePosting], status: int, complete: bool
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
        self, host: str, site: str, state: _State,
        first: tuple[dict[str, Any], int] | None,
    ) -> ListingPage:
        if first is not None:
            data, status = first
        else:
            data, status = await self._listing(host, site, state.offset, None, False)
        total, rows, _facets = self._check_envelope(data)
        if total != state.frozen:
            state.drifted = True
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
        self, host: str, site: str, state: _State
    ) -> ListingPage:
        bucket = state.buckets[state.bucket_index]
        data, status = await self._listing(
            host, site, state.bucket_offset, bucket, state.bucket_offset == 0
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
                return await self._facet_page(host, site, state)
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
            advanced = replace(state, bucket_index=state.bucket_index + 1, bucket_offset=0)
            return ListingPage(
                tuple(postings), next_cursor=advanced.encode(), is_last=False,
                total_expected=state.frozen, http_status=status,
            )
        walk = PartitionWalk(
            frozen_total=state.frozen,
            second_facet_total=state.second_total,
            buckets=state.buckets,
            observed_totals=dict(state.observed),
            collected=dict(state.collected),
            drifted=state.drifted,
        )
        complete = walk.is_complete()
        if complete:
            # End re-read: the frozen total and the partition sum must
            # still hold after the walk (stable enumeration, D08-07).
            data2, status = await self._listing(host, site, 0, None, True)
            total2, _rows2, facets2 = self._check_envelope(data2)
            partition_ok = any(
                f.name == state.facet_name and is_partition(f, state.frozen) for f in facets2
            )
            complete = total2 == state.frozen and partition_ok
        return self._finish_or_rewalk(state, postings, status, complete)

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host, site = self._identity(tenant)
        if cursor is not None:
            state = _decode_cursor(cursor)
            if state.walk == 2 and state.offset == 0 and state.bucket_index == 0 and state.n == 0:
                self._seen = {}
                return await self._start(host, site, walk=2)
            await self._validate_site(host, site)
            if state.mode == "flat":
                return await self._flat_page(host, site, state, first=None)
            return await self._facet_page(host, site, state)
        self._seen = {}
        return await self._start(host, site, walk=1)

    async def _start(self, host: str, site: str, walk: int) -> ListingPage:
        await self._validate_site(host, site)
        data, status = await self._listing(host, site, 0, None, True)
        total, rows, facets = self._check_envelope(data)
        if total == 0:
            if rows:
                raise ConnectorParseError("Oracle rows returned for a zero total")
            # Site-validated empty board (T2): FULL empty.
            return ListingPage(
                (), next_cursor=None, is_last=True, total_expected=0, http_status=status
            )
        # T3 plausibility: first-page rows must cohere with the facet
        # payload. Enforced only when the organizations facet partitions
        # the total (its value set is then provably exhaustive; a
        # truncated facet list must not reject valid rows).
        org_facet = next((f for f in facets if f.name == "ORGANIZATIONS"), None)
        org_ids = (
            {v.value_id for v in org_facet.values}
            if org_facet is not None and is_partition(org_facet, total)
            else set()
        )
        if org_ids:
            for row in rows:
                org = row.get("OrganizationId")
                if org is not None and str(org) not in org_ids:
                    raise ConnectorParseError(
                        "Oracle first-page row incoherent with facet payload"
                    )
        if total < CAP:
            state = _State(walk=walk, mode="flat", frozen=total)
            return await self._flat_page(host, site, state, first=(data, status))
        try:
            partition = choose_partition(facets, total, FACET_PREFERENCE)
        except FacetProofError:
            state = _State(walk=walk, mode="facet", frozen=total)
            return self._finish_or_rewalk(state, [], status, complete=False)
        buckets = plan_buckets(partition)
        if len(buckets) > MAX_BUCKETS:
            state = _State(walk=walk, mode="facet", frozen=total)
            return self._finish_or_rewalk(state, [], status, complete=False)
        state = _State(
            walk=walk, mode="facet", frozen=total,
            facet_name=partition.name,
            second_total=_second_facet_total(facets, partition, total),
            buckets=buckets,
        )
        return await self._facet_page(host, site, state)

    # -- detail ----------------------------------------------------------

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> OraclePosting:
        host, site = self._identity(tenant)
        if (
            not isinstance(posting, OraclePosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or posting.site != site
        ):
            raise ValueError("Oracle detail requires a posting of this source")
        finder = f'ById;Id="{posting.external_id}",siteNumber={site}'
        url = (
            f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
            f"?expand=all&onlyData=true&finder={quote(finder, safe=';,=\"')}"
        )
        data, _status = await self._get_json(url, "oracle.detail")
        items = data.get("items")
        if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
            raise ConnectorParseError("Invalid Oracle detail envelope")
        item = items[0]
        raw_id = item.get("Id")
        detail_id = str(raw_id) if type(raw_id) is int else raw_id
        if detail_id != posting.external_id:
            raise ConnectorParseError("Oracle detail requisition id mismatch")
        if not _text(item.get("Title")):
            raise ConnectorParseError("Invalid Oracle detail title")
        sections: list[str] = []
        for key in (
            "ExternalDescriptionStr",
            "ExternalResponsibilitiesStr",
            "ExternalQualificationsStr",
        ):
            value = item.get(key)
            if value is None:
                continue
            if not isinstance(value, str):
                raise ConnectorParseError(f"Invalid Oracle detail {key}")
            if value.strip():
                sections.append(value)
        if not sections:
            raise ConnectorParseError("Oracle detail has no description fields")
        posted = _text(item.get("PostedDate")) or posting.posted_at_raw
        if posted is not None and not _DATE.fullmatch(posted):
            raise ConnectorParseError("Invalid Oracle detail PostedDate")
        return replace(
            posting,
            description_html="\n".join(sections),
            posted_at_raw=posted,
            company_raw=(
                _text(item.get("LegalEmployer"))
                or _text(item.get("Organization"))
                or posting.company_raw
            ),
            location_raw=_text(item.get("PrimaryLocation")) or posting.location_raw,
            raw=data,
            listing_raw=posting.raw,
        )


__all__ = ["DEP_C_16", "PLATFORM", "OracleConnector", "OraclePosting", "discover_careers"]
