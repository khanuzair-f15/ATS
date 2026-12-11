"""Public Avature career-portal HTML (SearchJobs + JobDetail).

Protocol evidence (discovery 2026-12-07, spec ``avature``; live
re-verified 2026-12-09 on ``bloomberg.avature.net/careers``): listing
is server-rendered HTML at
``GET https://{host}/{basePath}/SearchJobs?jobOffset={n}`` (12 jobs
per page on the verified tenant; page size is per-tenant). Job links
are anchors whose href path matches
``/{basePath}/JobDetail/{slug}/{numericId}`` — extracted by href
pattern, never by CSS class, because themes vary per tenant. Each
job carries two anchors on the verified tenant (title link, then an
"Apply" link), so links are deduplicated by id within the page and
``jobOffset`` advances by the distinct-id count (the tenant's own
pagination links step 0/12/24, confirming distinct-count stepping).
The displayed total prints as "1-12 of 299 results" on the verified
tenant. Detail is ``GET /{basePath}/JobDetail/{slug}/{id}``:
label/value field pairs (``…__field__label`` / ``…__field__value``
divs on the verified tenant) plus a "Description & Requirements"
block; no JSON-LD on the verified tenant, sparse/complete
JobPosting JSON-LD documented on others — JSON-LD is preferred when
a tenant emits it, label/value fills gaps. No public JSON API exists
(customer REST APIs are per-customer configured and charged).

Completeness (proof-gated per run; D4 PARTIAL-capped proof shapes):
FULL only when the offset walk reaches a terminal page (0 new ids)
cleanly AND either the displayed total is parseable and the distinct
count equals it, or no total is parseable and a second (confirm)
enumeration produces an identical distinct-id digest. A 406 at any
offset (documented deep-offset behaviour on some tenants), a total
mismatch, a digest mismatch, or a page/offset cap hit yields an
incomplete listing (unmet ``total_expected``) that closes nothing.
Tenant validation (T1): a SearchJobs response with no Avature
markers (portal/wizard meta, JobDetail links, SearchJobs form) is an
invalid tenant, never an empty board; a 404 likewise. Robots is
read per run and evaluated RFC 9309-style for the SearchJobs and
JobDetail paths; the verified tenant allows ``/careers`` and
disallows ``*qtvc=*`` tracking URLs — this connector never appends
``qtvc`` or any tracking parameter.

Field honesty: the listing anchor text is the title (a slug-derived
placeholder, labelled ``title_basis="slug"``, only when every anchor
for the id is empty or a generic call-to-action; detail fetch
overwrites it from the detail heading). ``posted_at`` comes only
from JSON-LD ``datePosted`` or a labelled date field. A description
taken from the longest-text-block fallback is labelled
``description_basis="longest-text-block-inferred"``. The numeric id
in the JobDetail URL is the external id; a "Ref #" label is recorded
in ``raw`` only and never overrides it.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import ipaddress
import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from lxml import etree

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "avature"
MAX_OFFSET = 200_000
MAX_PAGES = 2000
MAX_JOBS = 100_000
MAX_PAGE_LINKS = 1000
MAX_LD_BLOCKS = 20
MAX_LABEL_PAIRS = 200

# Frozen extraction contract v1 declaration (DEP-C-16).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (label/value) or JSON-LD when tenant emits",
    "detail_fetch_route": "jobdetail-page",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (vanity domains are separate host domains; "
        "no shared core; strict spacing 0.5 rps initial; robots qtvc "
        "disallow honored by never sending tracking params)"
    ),
    "extraction_state_mapping": (
        "406 -> incomplete-transient (never terminal proof); detail "
        "404/410 -> permanent; 403/401/429 -> blocked/rate-limited "
        "(run stops); 5xx/network -> transient; parse/schema drift "
        "-> permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (basePath locale segment when present)",
    "description_stability": "sha256 of description block",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "terminal-page identity reconciliation + displayed-total match "
        "or two identical enumerations; PARTIAL-capped per D4 when "
        "neither proof leg holds"
    ),
}

_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._~-]{0,63}")
_JOB_ID = re.compile(r"[0-9]{1,20}")
_DATE_PREFIX = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TOTAL_PATTERNS = (
    re.compile(r"of\s+(\d[\d,]*)\s+(?:jobs?|results?|openings?|positions?)\b", re.I),
    re.compile(r"(\d[\d,]*)\s+(?:jobs?|results?|openings?|positions?)\b", re.I),
)
_CTA_TEXTS = {"apply", "apply now", "view", "view job", "details", "view details", "save"}
_REF_LABELS = {"ref #", "ref", "reference", "reference #", "requisition", "job id", "req id"}
_EMPLOYMENT_LABELS = {"employment type", "job type", "employment", "contract type", "type"}
_DATE_LABELS = {"date posted", "posted", "posted date", "posting date", "date"}


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False  # IP literals are not portal hosts


def discover_tenant(url: str) -> Tenant:
    """Canonical identity for an Avature portal, SearchJobs or JobDetail URL.

    The tenant key is ``{host}/{basePath}`` with the basePath copied
    case-sensitively from the employer's careers link (1-3 segments,
    e.g. ``careers`` or ``en_US/careers``). A trailing ``SearchJobs``
    or ``JobDetail/{slug}/{id}`` suffix is stripped; anything that
    does not reduce to a basePath is rejected. No slug is ever
    derived from a company name.
    """
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported Avature portal URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Avature portal URL") from exc
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or not _valid_host(host)
    ):
        raise ValueError("Unsupported Avature portal URL")
    segments = [s for s in parts.path.split("/") if s]
    if segments and segments[-1] == "SearchJobs":
        segments.pop()
    elif (
        len(segments) >= 3
        and segments[-3] == "JobDetail"
        and segments[-2]
        and _JOB_ID.fullmatch(segments[-1])
    ):
        segments = segments[:-3]
    if (
        not 1 <= len(segments) <= 3
        or any(not _SEGMENT.fullmatch(s) for s in segments)
        or "SearchJobs" in segments
        or "JobDetail" in segments
    ):
        raise ValueError("Unsupported Avature portal URL")
    base_path = "/".join(segments)
    return Tenant(
        tenant_key=f"{host}/{base_path}",
        entry_url=f"https://{host}/{base_path}/SearchJobs",
        config={"base_path": base_path},
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class AvaturePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _robots_allows(text: str, path: str) -> bool:
    """RFC 9309 longest-match evaluation for the ``*`` group.

    Copied logic from the Zoho Recruit connector: collects every rule
    under a ``User-agent: *`` group regardless of blank lines and
    lets the longest matching pattern decide (Allow wins ties). The
    path evaluated here never carries a query string, so the
    verified tenant's ``Disallow: /careers/*qtvc=`` tracking rule
    cannot match a connector URL (which never sends ``qtvc``).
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
        field_name, _, value = line.partition(":")
        field_name = field_name.strip().lower()
        value = value.strip()
        if field_name == "user-agent":
            seen_user_agent = True
            if group_has_rules:
                in_star_group = value == "*"
                group_has_rules = False
            else:
                in_star_group = in_star_group or value == "*"
            continue
        if field_name not in {"allow", "disallow"} or not value:
            continue
        group_has_rules = True
        if not in_star_group and seen_user_agent:
            continue
        pattern = re.escape(value).replace(r"\*", ".*")
        if pattern.endswith(r"\$"):
            pattern = pattern[:-2] + "$"
        if re.match(pattern, path) and len(value) >= best_len:
            if len(value) > best_len or field_name == "allow":
                allowed = field_name == "allow"
            best_len = len(value)
    return allowed


# -- cursor state --------------------------------------------------------


@dataclass(slots=True)
class _State:
    """Cursor state for one listing walk (JSON-encoded, strictly checked).

    ``main`` enumerates by offset until a terminal page; when no
    displayed total was parseable, ``confirm`` re-enumerates and the
    two distinct-id digests must match for FULL. The digest is over
    distinct numeric ids (``xor ^= id``, ``ssum += id`` — exact for
    numeric ids). ``main_digest`` freezes the main enumeration's
    digest at the phase transition.
    """

    phase: str  # "main" | "confirm"
    offset: int = 0
    total: int | None = None
    n: int = 0
    xor: int = 0
    ssum: int = 0
    main_digest: tuple[int, int, int] | None = None
    page_size: int = 0
    pages: int = 0
    last_page_digest: str = ""

    def encode(self) -> str:
        payload = {
            "v": 1,
            "phase": self.phase,
            "offset": self.offset,
            "total": self.total,
            "n": self.n,
            "xor": self.xor,
            "ssum": self.ssum,
            "md": list(self.main_digest) if self.main_digest is not None else None,
            "ps": self.page_size,
            "pages": self.pages,
            "lpd": self.last_page_digest,
        }
        return "av1:" + json.dumps(payload, separators=(",", ":"), sort_keys=True)

    def distinct(self) -> int:
        """Distinct ids streamed to ingestion (the main enumeration)."""
        if self.phase == "confirm" and self.main_digest is not None:
            return self.main_digest[0]
        return self.n


def _decode_cursor(cursor: str) -> _State:
    if not cursor.startswith("av1:"):
        raise ValueError("Invalid Avature pagination cursor")
    try:
        payload = parse_json_bounded(cursor[4:])
    except (ValueError, TypeError, ConnectorParseError) as exc:
        raise ValueError("Invalid Avature pagination cursor") from exc
    if not isinstance(payload, dict) or payload.get("v") != 1:
        raise ValueError("Invalid Avature pagination cursor")

    def _int(key: str, lo: int, hi: int) -> int:
        value = payload.get(key)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError("Invalid Avature pagination cursor")
        return value

    phase = payload.get("phase")
    if phase not in {"main", "confirm"}:
        raise ValueError("Invalid Avature pagination cursor")
    total_raw = payload.get("total")
    if total_raw is not None and (type(total_raw) is not int or not 0 <= total_raw <= MAX_JOBS):
        raise ValueError("Invalid Avature pagination cursor")
    md_raw = payload.get("md")
    main_digest: tuple[int, int, int] | None = None
    if md_raw is not None:
        if (
            not isinstance(md_raw, list)
            or len(md_raw) != 3
            or any(type(v) is not int for v in md_raw)
            or not 0 <= md_raw[0] <= MAX_JOBS
            or not 0 <= md_raw[1] <= 2**67
            or not 0 <= md_raw[2] <= MAX_JOBS * 10**20
        ):
            raise ValueError("Invalid Avature pagination cursor")
        main_digest = (md_raw[0], md_raw[1], md_raw[2])
    if phase == "confirm" and main_digest is None:
        raise ValueError("Invalid Avature pagination cursor")
    lpd = payload.get("lpd")
    if not isinstance(lpd, str):
        raise ValueError("Invalid Avature pagination cursor")
    return _State(
        phase=phase,
        offset=_int("offset", 0, MAX_OFFSET),
        total=total_raw,
        n=_int("n", 0, MAX_JOBS),
        xor=_int("xor", 0, 2**67),
        ssum=_int("ssum", 0, MAX_JOBS * 10**20),
        main_digest=main_digest,
        page_size=_int("ps", 0, MAX_PAGE_LINKS),
        pages=_int("pages", 0, MAX_PAGES),
        last_page_digest=lpd,
    )


# -- HTML helpers ----------------------------------------------------------


def _clean_text(element: Any) -> str:
    return " ".join("".join(element.itertext()).split())


def _inner_html(element: Any) -> str:
    parts = [element.text or ""]
    for child in element:
        parts.append(etree.tostring(child, encoding="unicode", method="html"))
    return "".join(parts).strip()


def _meta(tree: Any, name: str) -> str | None:
    for meta in tree.iter("meta"):
        if meta.get("name") == name:
            content = meta.get("content")
            return content.strip() if isinstance(content, str) and content.strip() else None
    return None


def _og_meta(tree: Any, prop: str) -> str | None:
    for meta in tree.iter("meta"):
        if meta.get("property") == prop:
            content = meta.get("content")
            return content.strip() if isinstance(content, str) and content.strip() else None
    return None


def _text_field(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Avature text field")
    return value.strip() or None


class AvatureConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        # Exact in-instance identity tracking (Workday/Phenom
        # precedent): new-id detection across pages of one walk. The
        # cursor digest plus ingestion's distinct-id reconciliation
        # remain authoritative for the proof.
        self._seen: dict[str, set[str]] = {"main": set(), "confirm": set()}
        self._robots_checked: set[str] = set()

    # -- tenant identity -------------------------------------------------

    def _identity(self, tenant: Tenant) -> tuple[str, str]:
        discovered = discover_tenant(tenant.entry_url)
        config = self.context.config
        base_path = tenant.config.get("base_path")
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered.tenant_key != tenant.tenant_key
            or not isinstance(base_path, str)
            or discovered.config.get("base_path") != base_path
        ):
            raise ValueError("Avature source, host and basePath do not match")
        host = discovered.entry_url.split("/")[2]
        return host, base_path

    # -- robots ------------------------------------------------------------

    async def _robots_gate(self, host: str, base_path: str) -> None:
        """Fail closed unless robots allows the SearchJobs/JobDetail paths."""
        if host in self._robots_checked:
            return
        try:
            response = await self.context.get(
                f"https://{host}/robots.txt",
                operation="avature.robots",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                self._robots_checked.add(host)
                return  # No robots restrictions are published.
            raise ConnectorParseError(
                "Avature robots state unreadable: portal fails closed"
            ) from exc
        if response.status_code != 200:
            raise ConnectorParseError("Avature robots state unreadable: portal fails closed")
        text = response.content.decode("utf-8", errors="replace")
        for path in (f"/{base_path}/SearchJobs", f"/{base_path}/JobDetail/"):
            if not _robots_allows(text, path):
                raise ConnectorParseError(f"Avature path {path} is robots-disallowed")
        self._robots_checked.add(host)

    # -- listing parsing ---------------------------------------------------

    def _parse_listing(
        self, content: bytes, host: str, base_path: str, page_url: str
    ) -> tuple[dict[str, tuple[str, str]], int | None]:
        """Return ({id: (slug, title)}, displayed total or None) for one page."""
        tree = parse_html_bounded(content)
        link_pattern = re.compile(rf"/{re.escape(base_path)}/JobDetail/([^/]+)/([0-9]{{1,20}})/?")
        prefix = f"/{base_path}/JobDetail/"
        anchors: dict[str, tuple[str, list[str]]] = {}
        raw_links = 0
        for anchor in tree.iter("a"):
            href = anchor.get("href")
            if not isinstance(href, str) or "JobDetail" not in href:
                continue
            resolved = urlsplit(urljoin(page_url, href))
            if resolved.hostname != host:
                continue  # external link, not this portal's job
            if not resolved.path.startswith(prefix):
                continue  # another portal/basePath on the same host
            raw_links += 1
            if raw_links > MAX_PAGE_LINKS:
                raise ConnectorParseError("Avature listing page exceeds link bound")
            match = link_pattern.fullmatch(resolved.path)
            if not match:
                raise ConnectorParseError("Avature JobDetail href drift: unparseable job link")
            slug, job_id = match.group(1), match.group(2)
            text = _clean_text(anchor)
            if job_id in anchors:
                anchors[job_id][1].append(text)
            else:
                anchors[job_id] = (slug, [text])
        # T1 tenant validation: an Avature SearchJobs page carries
        # portal/wizard meta, JobDetail links, or a SearchJobs form.
        has_marker = bool(anchors)
        if not has_marker:
            for meta in tree.iter("meta"):
                name = meta.get("name") or ""
                if name.startswith("avature.portal") or name.startswith("avature.wizard"):
                    has_marker = True
                    break
        if not has_marker:
            for form in tree.iter("form"):
                if "SearchJobs" in (form.get("action") or ""):
                    has_marker = True
                    break
        if not has_marker and "SearchJobs" in "".join(tree.itertext()):
            has_marker = True
        if not has_marker:
            raise ConnectorParseError(
                "Avature SearchJobs page has no portal markers: invalid tenant"
            )
        jobs: dict[str, tuple[str, str]] = {}
        for job_id, (slug, texts) in anchors.items():
            title = next((t for t in texts if t and t.casefold() not in _CTA_TEXTS), "")
            jobs[job_id] = (slug, title)
        visible = " ".join("".join(tree.itertext()).split())
        total: int | None = None
        for pattern in _TOTAL_PATTERNS:
            found = pattern.search(visible)
            if found:
                total = int(found.group(1).replace(",", ""))
                if total > MAX_JOBS:
                    raise ConnectorParseError("Avature displayed total exceeds bound")
                break
        return jobs, total

    def _posting(
        self, job_id: str, slug: str, anchor_title: str, host: str, base_path: str
    ) -> AvaturePosting:
        source_url = f"https://{host}/{base_path}/JobDetail/{slug}/{job_id}"
        if anchor_title:
            title, basis = anchor_title, "anchor"
        else:
            # Every anchor for this id was empty or a generic
            # call-to-action: a slug-derived placeholder, labelled as
            # such; fetch_detail overwrites it from the detail heading.
            title = " ".join(slug.replace("-", " ").replace("_", " ").split()) or slug
            basis = "slug"
        return AvaturePosting(
            external_id=job_id,
            title=title,
            source_url=source_url,
            apply_urls=(source_url,),
            raw={"slug": slug, "title_basis": basis},
            tenant_key=f"{host}/{base_path}",
            source_id=self.context.config.source_id,
        )

    def _incomplete(self, state: _State, status: int | None) -> ListingPage:
        """Final page whose total_expected stays unmet: closes nothing."""
        total_expected = state.total if state.total is not None else state.distinct() + 1
        return ListingPage(
            (),
            next_cursor=None,
            is_last=True,
            total_expected=total_expected,
            http_status=status,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host, base_path = self._identity(tenant)
        await self._robots_gate(host, base_path)
        if cursor is None:
            self._seen = {"main": set(), "confirm": set()}
            state = _State(phase="main")
        else:
            state = _decode_cursor(cursor)
        if state.offset > MAX_OFFSET or state.pages > MAX_PAGES:
            return self._incomplete(state, None)
        page_url = f"https://{host}/{base_path}/SearchJobs?jobOffset={state.offset}"
        try:
            response = await self.context.get(page_url, operation="avature.list", public_read=True)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 406:
                # Deep-offset 406: incomplete, never terminal proof.
                return self._incomplete(state, status)
            if status == 404:
                raise ConnectorParseError("Avature SearchJobs not found: invalid tenant") from exc
            raise
        jobs, total = self._parse_listing(response.content, host, base_path, page_url)
        if total is not None:
            state.total = total
        if state.pages == 0:
            state.page_size = len(jobs)
        state.pages += 1
        seen = self._seen[state.phase]
        page_digest = hashlib.sha256(",".join(sorted(jobs)).encode()).hexdigest()[:16]
        new_ids = [job_id for job_id in jobs if job_id not in seen]
        for job_id in new_ids:
            seen.add(job_id)
            numeric = int(job_id)
            state.n += 1
            state.xor ^= numeric
            state.ssum += numeric
        if state.n > MAX_JOBS:
            return self._incomplete(state, response.status_code)
        terminal = not new_ids or (
            bool(jobs) and page_digest == state.last_page_digest and state.pages > 1
        )
        state.last_page_digest = page_digest
        postings: tuple[AvaturePosting, ...] = ()
        if state.phase == "main":
            postings = tuple(
                self._posting(job_id, jobs[job_id][0], jobs[job_id][1], host, base_path)
                for job_id in new_ids
            )
        if not terminal:
            state.offset += len(jobs)
            if state.offset > MAX_OFFSET or state.pages > MAX_PAGES:
                return ListingPage(
                    postings,
                    next_cursor=None,
                    is_last=True,
                    total_expected=(
                        state.total if state.total is not None else state.distinct() + 1
                    ),
                    http_status=response.status_code,
                )
            return ListingPage(
                postings,
                next_cursor=state.encode(),
                is_last=False,
                total_expected=state.total,
                http_status=response.status_code,
            )
        # Terminal page reached cleanly.
        if state.phase == "main":
            if state.total is not None:
                return ListingPage(
                    postings,
                    next_cursor=None,
                    is_last=True,
                    total_expected=state.total,
                    http_status=response.status_code,
                )
            confirm = _State(
                phase="confirm",
                main_digest=(state.n, state.xor, state.ssum),
                page_size=state.page_size,
                pages=state.pages,
            )
            return ListingPage(
                postings,
                next_cursor=confirm.encode(),
                is_last=False,
                total_expected=None,
                http_status=response.status_code,
            )
        # Confirm terminal: FULL via total or via identical digests.
        main_digest = state.main_digest
        assert main_digest is not None  # enforced by cursor decode
        digests_equal = (state.n, state.xor, state.ssum) == main_digest
        if state.total is not None:
            if main_digest[0] == state.total and digests_equal:
                total_expected = state.total
            elif main_digest[0] != state.total:
                total_expected = state.total  # unmet: incomplete
            else:
                total_expected = main_digest[0] + 1  # sentinel: proof unmet
        else:
            total_expected = main_digest[0] if digests_equal else main_digest[0] + 1
        return ListingPage(
            (),
            next_cursor=None,
            is_last=True,
            total_expected=total_expected,
            http_status=response.status_code,
        )

    # -- detail parsing ------------------------------------------------------

    def _jobposting_jsonld(self, tree: Any) -> dict[str, Any] | None:
        scripts = [
            s for s in tree.iter("script") if (s.get("type") or "").strip() == "application/ld+json"
        ]
        if len(scripts) > MAX_LD_BLOCKS:
            raise ConnectorParseError("Avature JSON-LD block count exceeds bound")
        for script in scripts:
            text = script.text or ""
            if not text.strip():
                continue
            try:
                data = parse_json_bounded(text)
            except ConnectorParseError:
                if "JobPosting" in text:
                    raise ConnectorParseError("Malformed Avature JobPosting JSON-LD") from None
                continue  # unrelated broken block: not this connector's drift
            candidates: list[Any] = []
            if isinstance(data, dict):
                graph = data.get("@graph")
                candidates = graph if isinstance(graph, list) else [data]
            elif isinstance(data, list):
                candidates = data
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    continue
                types = candidate.get("@type")
                type_list = types if isinstance(types, list) else [types]
                if "JobPosting" in type_list:
                    return candidate
        return None

    def _label_pairs(self, tree: Any) -> dict[str, tuple[str, str]]:
        """label (normalized) -> (value text, value inner HTML)."""
        pairs: dict[str, tuple[str, str]] = {}

        def record(label: str, value_el: Any) -> None:
            key = " ".join(label.split()).rstrip(":").casefold()
            if key and key not in pairs and len(pairs) < MAX_LABEL_PAIRS:
                pairs[key] = (_clean_text(value_el), _inner_html(value_el))

        for dt in tree.iter("dt"):
            sibling = dt.getnext()
            while sibling is not None and sibling.tag != "dd":
                sibling = sibling.getnext()
            if sibling is not None:
                record(_clean_text(dt), sibling)
        for row in tree.iter("tr"):
            cells = [c for c in row if c.tag in {"td", "th"}]
            if len(cells) == 2:
                record(_clean_text(cells[0]), cells[1])
        for element in tree.iter():
            classes = (element.get("class") or "").casefold()
            if "label" not in classes:
                continue
            # Leaf labels only: a container whose class merely
            # mentions labels (live-measured wrapper noise) carries
            # descendant label elements and is not itself a label.
            if any(
                "label" in (desc.get("class") or "").casefold()
                for desc in element.iterdescendants()
            ):
                continue
            label = _clean_text(element)
            if not label or len(label) > 60:
                continue
            sibling = element.getnext()
            if sibling is not None:
                record(label, sibling)
        return pairs

    def _description_block(
        self, tree: Any, pairs: dict[str, tuple[str, str]]
    ) -> tuple[str, str] | None:
        """(description HTML, basis) from a labelled block, else None."""
        for key, (_text, inner) in pairs.items():
            if key.startswith("description") and inner.strip():
                return inner, "labelled"
        # Heading form (verified tenant): an h2 "Description &
        # Requirements" in a header container, content in the
        # header's following sibling block.
        for element in tree.iter():
            if element.tag not in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                continue
            if not _clean_text(element).casefold().startswith("description"):
                continue
            node: Any = element
            for _ in range(4):
                sibling = node.getnext()
                while sibling is not None:
                    if len(_clean_text(sibling)) >= 50:
                        return _inner_html(sibling), "labelled"
                    sibling = sibling.getnext()
                node = node.getparent()
                if node is None:
                    break
        return None

    def _longest_text_block(self, tree: Any) -> str | None:
        best: Any = None
        best_len = 49  # a description block must carry real text
        for element in tree.iter():
            if element.tag not in {"div", "section", "article", "main", "td"}:
                continue
            if element.xpath("ancestor::nav|ancestor::header|ancestor::footer"):
                continue
            if element.xpath(".//a[contains(@href,'JobDetail')]"):
                continue  # listing-ish block, not a description
            length = len(_clean_text(element))
            if length > best_len and not element.xpath("./div|./section|./article|./main"):
                best, best_len = element, length
        if best is None:
            # Fall back to the largest block overall (still labelled).
            for element in tree.iter():
                if element.tag not in {"div", "section", "article", "main"}:
                    continue
                if element.xpath("ancestor::nav|ancestor::header|ancestor::footer"):
                    continue
                length = len(_clean_text(element))
                if length > best_len:
                    best, best_len = element, length
        return _inner_html(best) if best is not None else None

    def _detail_title(self, tree: Any, external_id: str) -> str | None:
        # og:title carries the job title on the verified tenant,
        # whose h1 is the portal brand ("Bloomberg"); h1 is used
        # only when it is not the site name.
        og_title = _og_meta(tree, "og:title")
        if og_title:
            return og_title
        site_name = _og_meta(tree, "og:site_name")
        for h1 in tree.iter("h1"):
            text = _clean_text(h1)
            if text and text != site_name:
                return text
        for title_el in tree.iter("title"):
            text = _clean_text(title_el)
            marker = f"- {external_id}"
            if marker in text:
                prefix = text.split(marker, 1)[0].strip().rstrip("-").strip()
                if prefix:
                    return prefix
            if text:
                return text
        return None

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> AvaturePosting:
        host, base_path = self._identity(tenant)
        if (
            not isinstance(posting, AvaturePosting)
            or posting.tenant_key != f"{host}/{base_path}"
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("Avature detail requires a posting of this source")
        parts = urlsplit(posting.source_url)
        match = re.fullmatch(
            rf"/{re.escape(base_path)}/JobDetail/([^/]+)/([0-9]{{1,20}})/?", parts.path
        )
        if (
            parts.scheme != "https"
            or parts.hostname != host
            or parts.query
            or not match
            or match.group(2) != posting.external_id
        ):
            raise ValueError("Avature detail URL does not match the listing posting")
        slug = match.group(1)
        await self._robots_gate(host, base_path)
        response = await self.context.get(
            posting.source_url, operation="avature.detail", public_read=True
        )
        tree = parse_html_bounded(response.content)
        portal_page = _meta(tree, "avature.portal.page")
        if portal_page is not None and portal_page != "JobDetail":
            raise ConnectorParseError("Avature detail page identity mismatch")
        ld = self._jobposting_jsonld(tree)
        pairs = self._label_pairs(tree)

        title: str | None = None
        description: str | None = None
        basis: str | None = None
        location: str | None = None
        employment: str | None = None
        posted: str | None = None
        salary: str | None = None
        raw: dict[str, object] = {"slug": slug, "title_basis": "detail"}
        if portal_page is not None:
            raw["portal_page"] = portal_page
        portal_name = _meta(tree, "avature.portal.name")
        if portal_name is not None:
            raw["portal_name"] = portal_name

        if ld is not None:
            title = _text_field(ld.get("title"))
            ld_description = ld.get("description")
            if ld_description is not None:
                if not isinstance(ld_description, str):
                    raise ConnectorParseError("Invalid Avature JSON-LD description")
                if ld_description.strip():
                    description = ld_description.strip()
                    if "&lt;" in description and "<p" not in description[:512]:
                        description = html_lib.unescape(description)
                    basis = "jsonld"
            date_posted = _text_field(ld.get("datePosted"))
            if date_posted is not None:
                if not _DATE_PREFIX.match(date_posted):
                    raise ConnectorParseError("Invalid Avature JSON-LD datePosted")
                posted = date_posted
            employment_raw = ld.get("employmentType")
            if isinstance(employment_raw, str):
                employment = _text_field(employment_raw)
            elif isinstance(employment_raw, list) and employment_raw:
                parts_joined = [
                    _text_field(item) for item in employment_raw if isinstance(item, str)
                ]
                employment = ", ".join(p for p in parts_joined if p) or None
            elif employment_raw is not None:
                raise ConnectorParseError("Invalid Avature JSON-LD employmentType")
            job_location = ld.get("jobLocation")
            if isinstance(job_location, dict):
                job_location = [job_location]
            if job_location is not None:
                if not isinstance(job_location, list) or len(job_location) > 100:
                    raise ConnectorParseError("Invalid Avature JSON-LD jobLocation")
                locations: list[str] = []
                for place in job_location:
                    if not isinstance(place, dict):
                        raise ConnectorParseError("Invalid Avature JSON-LD jobLocation entry")
                    address = place.get("address")
                    if isinstance(address, dict):
                        country = address.get("addressCountry")
                        if isinstance(country, dict):
                            country = country.get("name")
                        joined = ", ".join(
                            p
                            for p in (
                                _text_field(address.get("addressLocality")),
                                _text_field(address.get("addressRegion")),
                                _text_field(country),
                            )
                            if p
                        )
                        if joined:
                            locations.append(joined)
                    elif isinstance(address, str) and address.strip():
                        locations.append(address.strip())
                if locations:
                    location = "; ".join(locations)
            identifier = ld.get("identifier")
            if identifier is not None:
                raw["identifier"] = identifier

        # Label/value fills gaps (and is the whole source when the
        # tenant emits no JSON-LD).
        labels_raw: dict[str, object] = {}
        for key, (value_text, _inner) in pairs.items():
            if value_text:
                labels_raw[key] = value_text
        if labels_raw:
            raw["labels"] = labels_raw
        for key, (value_text, _inner) in pairs.items():
            if not value_text:
                continue
            if key == "location" and location is None:
                location = value_text
            elif key in _REF_LABELS:
                raw.setdefault("ref", value_text)
            elif key in _EMPLOYMENT_LABELS and employment is None:
                employment = value_text
            elif key in _DATE_LABELS and posted is None:
                posted = value_text
            elif key == "salary" and salary is None:
                salary = value_text
            elif "remote" in key:
                raw.setdefault("remote_label", value_text)
        if title is None:
            title = self._detail_title(tree, posting.external_id)
        if description is None:
            labelled = self._description_block(tree, pairs)
            if labelled is not None:
                description, basis = labelled
        if description is None:
            inferred = self._longest_text_block(tree)
            if inferred is not None:
                description, basis = inferred, "longest-text-block-inferred"
        if not title:
            raise ConnectorParseError("Avature detail has no title")
        if not description or not description.strip():
            raise ConnectorParseError("Avature detail has no description block")
        raw["description_basis"] = basis
        raw["description_sha256"] = hashlib.sha256(description.encode()).hexdigest()
        remote_raw = None
        remote_label = raw.get("remote_label")
        if isinstance(remote_label, str) and remote_label.strip():
            remote_raw = remote_label.strip()
        return AvaturePosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=(posting.source_url,),
            description_html=description,
            location_raw=location,
            salary_raw=salary,
            posted_at_raw=posted,
            employment_type_raw=employment,
            remote_raw=remote_raw,
            raw=raw,
            tenant_key=posting.tenant_key,
            source_id=posting.source_id,
        )


__all__ = [
    "DEP_C_16",
    "MAX_JOBS",
    "MAX_OFFSET",
    "MAX_PAGES",
    "PLATFORM",
    "AvatureConnector",
    "AvaturePosting",
    "discover_tenant",
]
