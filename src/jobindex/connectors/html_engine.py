"""Shared HTML/JSON-LD enumeration + proof engine (Wave 3, D4 design).

One enumeration+proof core for the HTML connector family: four
enumeration adapters (sitemap, page/offset walk, embedded payload,
single-page link set) and three detail parsers (JSON-LD,
microdata/label-value HTML, embedded JSON) behind the existing
``Connector`` protocol. Platform connectors stay thin: tenant-key
rule, adapter choice, URL patterns, field mapping, completeness
declaration, DEP-C-16 declaration.

Engine invariants (binding, D4 §1):

- Every fetch goes through ``ConnectorContext`` (A21 byte caps,
  A23 redirect policy, A24 destination validation) and every parse
  through ``parsing.py`` bounded helpers. A22 disposition: the
  parsing helpers enforce caps *during* parsing (streaming pull
  parsers, JSON pre-scan) — measured 2026-12-09 in the current
  ``parsing.py``; Track F's formal A22 disposition remains the
  Step 6 acceptance gate, so HTML connectors still label A22
  partial until F records it.
- A per-host robots gate runs before any enumeration: disallowed
  routes are treated as absent (never fetched, never worked
  around); an unreadable robots state fails closed.
- Completeness proofs are identity-level: FULL requires set
  equality / stated-total equality / page-count exhaustion with
  cross-checks. Count equality alone never authorizes closures.
  Any mid-enumeration failure raises, so the run is incomplete
  and closes nothing.
- Two-pass platforms re-enumerate and require an identical ID set
  before claiming their label; disagreement is incomplete.

Seam note: this module builds only on the public helpers of
``parsing.py`` (``parse_html_bounded``, ``parse_json_bounded``,
``parse_xml_bounded``, ``check_tree_bounds``). The Step 6 A22
upgrade of ``parsing.py`` therefore flows through without engine
changes.
"""

from __future__ import annotations

import html as html_lib
import json
import re
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urljoin, urlsplit

import httpx

from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import (
    check_tree_bounds,
    parse_html_bounded,
    parse_json_bounded,
    parse_xml_bounded,
)

MAX_LD_BLOCKS = 16
MAX_SITEMAPS = 32
MAX_WALK_PAGES = 500
MAX_RSC_ROWS = 100_000

# ---------------------------------------------------------------------------
# Robots gate (M5): RFC 9309 longest-match for the ``*`` group.
# ---------------------------------------------------------------------------


def _robots_match(pattern: str, path: str) -> int | None:
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    regex = "^" + re.escape(body).replace(r"\*", ".*") + ("$" if anchored else "")
    return len(pattern) if re.match(regex, path) else None


def robots_allows(text: str, path: str) -> bool:
    """RFC 9309 longest-match evaluation for the ``*`` group (Allow wins ties)."""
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
        matched = _robots_match(value, path)
        if matched is None:
            continue
        if matched > best_len or (matched == best_len and field == "allow"):
            best_len = matched
            allowed = field == "allow"
    return allowed


def robots_crawl_delay(text: str) -> float | None:
    """``Crawl-delay`` of the ``*`` group, when published."""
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
        if field in {"allow", "disallow"} and value:
            group_has_rules = True
        if field == "crawl-delay" and (in_star_group or not seen_user_agent):
            try:
                return float(value)
            except ValueError:
                return None
    return None


class RobotsGate:
    """Per-host robots gate: fetch once, fail closed on unreadable state.

    ``paths`` names representative route paths the connector will
    fetch; every one must be allowed or enumeration never starts.
    A 404 means no restrictions are published (allowed); any other
    unreadable state raises, so the run fails closed.
    """

    def __init__(self, context: ConnectorContext, origin: str, operation: str) -> None:
        self._context = context
        self._origin = origin.rstrip("/")
        self._operation = operation
        self._checked = False
        self.crawl_delay_s: float | None = None

    async def check(self, paths: tuple[str, ...]) -> None:
        if self._checked:
            return
        try:
            response = await self._context.get(
                f"{self._origin}/robots.txt",
                operation=self._operation,
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                self._checked = True
                return
            raise ConnectorParseError("Robots state unreadable: routes fail closed") from exc
        if response.status_code != 200:
            raise ConnectorParseError("Robots state unreadable: routes fail closed")
        text = response.content.decode("utf-8", errors="replace")
        self.crawl_delay_s = robots_crawl_delay(text)
        for path in paths:
            if not robots_allows(text, path):
                raise ConnectorParseError(f"Route {path} is robots-disallowed")
        self._checked = True


# ---------------------------------------------------------------------------
# Fetch + parse seam
# ---------------------------------------------------------------------------


async def fetch_html(
    context: ConnectorContext, url: str, *, operation: str
) -> tuple[Any, int]:
    """GET an HTML page through the context and parse it under A22 bounds."""
    response = await context.get(url, operation=operation, public_read=True)
    response.raise_for_status()
    try:
        tree = parse_html_bounded(response.content)
    except ConnectorParseError:
        raise
    except Exception as exc:  # lxml raises several parse error types
        raise ConnectorParseError("Malformed HTML payload") from exc
    return tree, response.status_code


async def fetch_bytes(
    context: ConnectorContext, url: str, *, operation: str
) -> tuple[bytes, int]:
    response = await context.get(url, operation=operation, public_read=True)
    response.raise_for_status()
    return response.content, response.status_code


def _text_content(element: Any) -> str:
    """All text under an element (pull-parser trees lack text_content)."""
    return "".join(element.itertext())


def text_of(value: object, *, platform: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError(f"Expected {platform} text field")
    return value.strip() or None


def require_url(value: object, *, platform: str, host: str) -> str:
    """Validate an absolute https URL on the expected host (A23 hygiene)."""
    url = text_of(value, platform=platform)
    if not url:
        raise ConnectorParseError(f"Missing {platform} URL")
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError(f"Invalid {platform} URL") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != host
        or parts.username is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError(f"Invalid {platform} URL")
    return url


# ---------------------------------------------------------------------------
# Proof scaffolding
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ProofResult:
    """Outcome of a completeness proof; ``complete`` gates FULL claims."""

    complete: bool
    total_expected: int | None
    reason: str


def reconcile_sets(
    collected: set[str], oracle: set[str], *, label: str
) -> ProofResult:
    """Identity-level set equality: the only FULL proof this engine trusts."""
    if collected == oracle:
        return ProofResult(True, len(oracle), f"{label}: identity sets equal")
    missing = len(oracle - collected)
    extra = len(collected - oracle)
    return ProofResult(
        False,
        len(oracle),
        f"{label}: identity mismatch (missing={missing} extra={extra})",
    )


def require_proof(proof: ProofResult, *, platform: str) -> int:
    """Return the proven total, or raise so the run closes nothing."""
    if not proof.complete or proof.total_expected is None:
        raise ConnectorParseError(f"{platform} completeness proof failed: {proof.reason}")
    return proof.total_expected


# ---------------------------------------------------------------------------
# Enumeration adapters
# ---------------------------------------------------------------------------


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


class SitemapEnumerator:
    """Sitemap / sitemap-index enumeration (bounded, DTD-rejecting parse)."""

    def __init__(self, context: ConnectorContext, *, operation: str) -> None:
        self._context = context
        self._operation = operation

    async def locs(self, sitemap_url: str) -> list[str]:
        """All ``<loc>`` values, following one sitemap-index level (bounded)."""
        found: list[str] = []
        queue = [sitemap_url]
        seen: set[str] = set()
        while queue:
            if len(seen) >= MAX_SITEMAPS:
                raise ConnectorParseError("Sitemap index exceeds bound")
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            content, _status = await fetch_bytes(
                self._context, url, operation=self._operation
            )
            root = parse_xml_bounded(content)
            kind = _local(root.tag)
            if kind == "urlset":
                for url_el in root:
                    if _local(url_el.tag) != "url":
                        continue
                    for child in url_el:
                        if _local(child.tag) == "loc" and child.text:
                            found.append(child.text.strip())
            elif kind == "sitemapindex":
                for sm_el in root:
                    if _local(sm_el.tag) != "sitemap":
                        continue
                    for child in sm_el:
                        if _local(child.tag) == "loc" and child.text:
                            queue.append(child.text.strip())
            else:
                raise ConnectorParseError("Unexpected sitemap root element")
        return found


@dataclass(frozen=True, slots=True)
class LinkHit:
    external_id: str
    href: str
    attrs: dict[str, str]


class LinkSetEnumerator:
    """Single-page anchor enumeration, deduped by external ID."""

    @staticmethod
    def collect(tree: Any, pattern: re.Pattern[str], *, base_url: str) -> list[LinkHit]:
        check_tree_bounds(tree)
        hits: dict[str, LinkHit] = {}
        for anchor in tree.xpath("//a[@href]"):
            href = anchor.get("href")
            if not isinstance(href, str):
                continue
            absolute = urljoin(base_url, href)
            match = pattern.fullmatch(urlsplit(absolute).path)
            if not match:
                continue
            external_id = match["id"]
            attrs = {
                str(k): str(v)
                for k, v in anchor.attrib.items()
                if isinstance(k, str) and isinstance(v, str)
            }
            prior = hits.get(external_id)
            if prior is not None and prior.href != absolute:
                raise ConnectorParseError("Conflicting listing links for one job id")
            hits[external_id] = LinkHit(external_id, absolute, attrs)
        return list(hits.values())


class WalkPage(Protocol):
    """One fetched walk page: its new IDs plus termination signals."""

    ids: tuple[str, ...]
    stated_total: int | None
    stated_pages: int | None


@dataclass(frozen=True, slots=True)
class WalkResult:
    ids: tuple[str, ...]
    proof: ProofResult
    pages: int


async def page_walk(
    fetch_page: Any,
    *,
    label: str,
    max_pages: int = MAX_WALK_PAGES,
) -> WalkResult:
    """Page/offset walk with three termination proofs (D4 §1.1).

    ``fetch_page(n)`` (1-based) returns a ``WalkPage``. Termination:
    stated page count reached, stated-total match, or a zero-new-IDs
    page. FULL requires a stated oracle (pages or total) to match
    the collected identity set; a bare zero-new-IDs termination is
    WINDOWED-grade (proof incomplete). Any fetch failure propagates
    (incomplete run, closes nothing).
    """
    collected: dict[str, None] = {}
    stated_total: int | None = None
    stated_pages: int | None = None
    page_no = 0
    while page_no < max_pages:
        page_no += 1
        page = await fetch_page(page_no)
        if page.stated_total is not None:
            if stated_total is not None and page.stated_total != stated_total:
                return WalkResult(
                    tuple(collected),
                    ProofResult(False, stated_total, f"{label}: stated total drifted"),
                    page_no,
                )
            stated_total = page.stated_total
        if page.stated_pages is not None:
            stated_pages = page.stated_pages
        new = [i for i in page.ids if i not in collected]
        for i in new:
            collected[i] = None
        if stated_pages is not None and page_no >= stated_pages:
            if stated_total is not None and len(collected) != stated_total:
                return WalkResult(
                    tuple(collected),
                    ProofResult(
                        False,
                        stated_total,
                        f"{label}: pages exhausted but total mismatch",
                    ),
                    page_no,
                )
            return WalkResult(
                tuple(collected),
                ProofResult(True, len(collected), f"{label}: stated pages exhausted"),
                page_no,
            )
        if stated_total is not None and len(collected) >= stated_total:
            if len(collected) == stated_total:
                return WalkResult(
                    tuple(collected),
                    ProofResult(True, stated_total, f"{label}: stated total matched"),
                    page_no,
                )
            return WalkResult(
                tuple(collected),
                ProofResult(False, stated_total, f"{label}: collected exceeds total"),
                page_no,
            )
        if not new:
            return WalkResult(
                tuple(collected),
                ProofResult(
                    False, stated_total, f"{label}: zero-new-IDs termination (no oracle)"
                ),
                page_no,
            )
    return WalkResult(
        tuple(collected),
        ProofResult(False, stated_total, f"{label}: page cap reached"),
        page_no,
    )


# ---------------------------------------------------------------------------
# Embedded payloads (RSC flight + script JSON)
# ---------------------------------------------------------------------------

_RSC_PUSH = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)')
_RSC_ROW = re.compile(rb"([0-9a-f]*):")
_RSC_TROW = re.compile(rb"T([0-9a-f]+),")


def decode_rsc_flight(content: bytes) -> dict[str, str]:
    """Decode a Next.js RSC flight payload into its row map.

    Rows are ``<hexid>:<value>`` lines; ``T`` rows are
    byte-length-prefixed raw text (descriptions live there and are
    referenced as ``$<hexid>``). Hint rows carry an empty id and
    are skipped. Any structural drift raises ConnectorParseError —
    the A15 contract surface for embedded-payload platforms.
    """
    text = content.decode("utf-8", errors="strict")
    chunks = _RSC_PUSH.findall(text)
    if not chunks:
        raise ConnectorParseError("No RSC flight payload found")
    try:
        # Bounded parse (A22): depth/node pre-scan applies to the
        # unescape input as to any other JSON document.
        flight = "".join(parse_json_bounded(f'"{c}"') for c in chunks)
    except (ConnectorParseError, UnicodeDecodeError) as exc:
        raise ConnectorParseError("Malformed RSC flight chunk") from exc
    data = flight.encode("utf-8")
    rows: dict[str, str] = {}
    pos = 0
    while pos < len(data):
        match = _RSC_ROW.match(data, pos)
        if not match:
            raise ConnectorParseError("Malformed RSC flight row")
        row_id = match.group(1).decode()
        pos = match.end()
        if data[pos : pos + 1] == b"T":
            tmatch = _RSC_TROW.match(data, pos)
            if not tmatch:
                raise ConnectorParseError("Malformed RSC text row")
            length = int(tmatch.group(1), 16)
            pos = tmatch.end()
            raw = data[pos : pos + length]
            if len(raw) != length:
                raise ConnectorParseError("Truncated RSC text row")
            if row_id:
                rows[row_id] = raw.decode("utf-8", errors="strict")
            pos += length
            if data[pos : pos + 1] == b"\n":
                pos += 1
        else:
            newline = data.find(b"\n", pos)
            if newline == -1:
                newline = len(data)
            if row_id:
                rows[row_id] = data[pos:newline].decode("utf-8", errors="strict")
            pos = newline + 1
        if len(rows) > MAX_RSC_ROWS:
            raise ConnectorParseError("RSC flight row count exceeds bound")
    return rows


def _json_value_end(text: str, start: int) -> int | None:
    """End index (exclusive) of the JSON value at ``start``, or None.

    String-aware bracket scan only — locates the slice without
    materializing the value, so parser caps bind in the bounded
    parse that follows (A22). ``start`` must point at ``[`` or ``{``.
    """
    depth = 0
    in_string = False
    escaped = False
    for pos in range(start, len(text)):
        ch = text[pos]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
            if depth == 0:
                return pos + 1
            if depth < 0:
                return None
    return None


def rsc_json_array(rows: dict[str, str], key: str) -> list[Any]:
    """Extract the JSON array stored under ``key`` in some RSC row."""
    needle = f'"{key}"'
    for value in rows.values():
        idx = value.find(needle)
        if idx == -1:
            continue
        start = value.find("[", idx)
        if start == -1:
            continue
        # Locate the array end with a string-aware bracket scan (no
        # materializing probe parse — A22), then parse the exact
        # slice through the bounded parser (caps bind).
        end = _json_value_end(value, start)
        if end is None:
            raise ConnectorParseError(f"Malformed RSC {key} array")
        parsed = parse_json_bounded(value[start:end])
        if isinstance(parsed, list):
            return parsed
        raise ConnectorParseError(f"RSC key {key} is not an array")
    raise ConnectorParseError(f"RSC payload has no {key} array")


def resolve_rsc_ref(rows: dict[str, str], ref: object, *, platform: str) -> str:
    """Resolve a ``$<hexid>`` RSC text reference to its row content."""
    if not isinstance(ref, str) or not ref.startswith("$"):
        raise ConnectorParseError(f"Invalid {platform} RSC text reference")
    row = rows.get(ref[1:])
    if row is None:
        raise ConnectorParseError(f"Missing {platform} RSC text row")
    return row


def script_json(tree: Any, *, script_id: str | None = None) -> Any:
    """Parse an embedded JSON script block (``__NEXT_DATA__`` family)."""
    if script_id:
        blocks = tree.xpath(f'//script[@id="{script_id}"]')
    else:
        blocks = tree.xpath('//script[@type="application/json"]')
    if not isinstance(blocks, list) or not blocks:
        raise ConnectorParseError("Embedded JSON script not found")
    text = _text_content(blocks[0])
    if not isinstance(text, str) or not text.strip():
        raise ConnectorParseError("Embedded JSON script is empty")
    return parse_json_bounded(text)


# ---------------------------------------------------------------------------
# Detail parsers
# ---------------------------------------------------------------------------


def jsonld_blocks(tree: Any) -> list[dict[str, Any]]:
    """All JSON-LD objects on the page (bounded count, @graph flattened)."""
    blocks = tree.xpath('//script[@type="application/ld+json"]')
    if not isinstance(blocks, list):
        raise ConnectorParseError("Invalid HTML payload")
    if len(blocks) > MAX_LD_BLOCKS:
        raise ConnectorParseError("Page exceeds JSON-LD block bound")
    objects: list[dict[str, Any]] = []
    for block in blocks:
        text = _text_content(block)
        if not isinstance(text, str) or not text.strip():
            continue
        value = parse_json_bounded(text)
        candidates: list[Any] = [value]
        if isinstance(value, dict) and isinstance(value.get("@graph"), list):
            candidates.extend(value["@graph"])
        objects.extend(c for c in candidates if isinstance(c, dict))
    return objects


def find_jobposting(tree: Any, *, platform: str) -> dict[str, Any]:
    for candidate in jsonld_blocks(tree):
        if candidate.get("@type") == "JobPosting":
            return candidate
    raise ConnectorParseError(f"{platform} page has no JobPosting JSON-LD")


def ld_text(ld: dict[str, Any], key: str, *, platform: str) -> str | None:
    return text_of(ld.get(key), platform=platform)


def ld_description(ld: dict[str, Any], *, platform: str) -> str:
    """JobPosting description; entity-encoded HTML is unescaped once."""
    description = ld.get("description")
    if not isinstance(description, str) or not description.strip():
        raise ConnectorParseError(f"Invalid {platform} JSON-LD description")
    if "&lt;" in description and "<p" not in description[:512] and "<div" not in description[:512]:
        description = html_lib.unescape(description)
    return description


def ld_employment(ld: dict[str, Any], *, platform: str) -> str | None:
    employment = ld.get("employmentType")
    if employment is None:
        return None
    if isinstance(employment, str):
        return text_of(employment, platform=platform)
    if isinstance(employment, list) and employment:
        return text_of(employment[0], platform=platform)
    raise ConnectorParseError(f"Invalid {platform} employmentType")


def ld_identifier(ld: dict[str, Any]) -> str | None:
    identifier = ld.get("identifier")
    if isinstance(identifier, dict):
        value = identifier.get("value")
        return value if isinstance(value, str) else None
    return identifier if isinstance(identifier, str) else None


def ld_org_name(ld: dict[str, Any], *, platform: str) -> str | None:
    org = ld.get("hiringOrganization")
    if isinstance(org, dict):
        return text_of(org.get("name"), platform=platform)
    return None


def ld_location_parts(ld: dict[str, Any]) -> dict[str, str | None]:
    """Verbatim PostalAddress parts (no city/state correction here)."""
    parts: dict[str, str | None] = {
        "street": None,
        "locality": None,
        "region": None,
        "postal": None,
        "country": None,
    }
    location = ld.get("jobLocation")
    if isinstance(location, list) and location:
        location = location[0]
    if isinstance(location, dict):
        address = location.get("address")
        if isinstance(address, dict):
            mapping = {
                "street": "streetAddress",
                "locality": "addressLocality",
                "region": "addressRegion",
                "postal": "postalCode",
                "country": "addressCountry",
            }
            for out_key, in_key in mapping.items():
                value = address.get(in_key)
                if isinstance(value, dict):
                    value = value.get("name")
                parts[out_key] = value.strip() if isinstance(value, str) and value.strip() else None
    return parts


def ld_salary_raw(ld: dict[str, Any]) -> str | None:
    """baseSalary as verbatim compact JSON text (never parsed into pay)."""
    salary = ld.get("baseSalary")
    if salary is None:
        return None
    if isinstance(salary, (dict, list)):
        return json.dumps(salary, separators=(",", ":"), sort_keys=True)
    return str(salary)


def microdata_fields(tree: Any, *, itemtype_suffix: str = "JobPosting") -> dict[str, str]:
    """schema.org microdata: itemprop → text within the JobPosting itemscope."""
    check_tree_bounds(tree)
    scopes = tree.xpath(
        f'//*[@itemscope and contains(@itemtype, "{itemtype_suffix}")]'
    )
    if not isinstance(scopes, list) or not scopes:
        raise ConnectorParseError("No JobPosting microdata scope")
    fields: dict[str, str] = {}
    for element in scopes[0].xpath(".//*[@itemprop]"):
        prop = element.get("itemprop")
        if not isinstance(prop, str) or prop in fields:
            continue
        value = element.get("content") or _text_content(element)
        if isinstance(value, str) and value.strip():
            fields[prop] = value.strip()
    return fields


def label_value_fields(tree: Any, labels: tuple[str, ...]) -> dict[str, str]:
    """Label/value detail extraction: ``<dt>``/``<th>`` label → sibling value."""
    check_tree_bounds(tree)
    wanted = {label.lower(): label for label in labels}
    fields: dict[str, str] = {}
    for term in tree.xpath("//dt|//th"):
        label = _text_content(term).strip().rstrip(":").lower()
        if label not in wanted or wanted[label] in fields:
            continue
        siblings = term.xpath("following-sibling::*[1]")
        if siblings:
            value = _text_content(siblings[0]).strip()
            if value:
                fields[wanted[label]] = value
    return fields


__all__ = [
    "LinkHit",
    "LinkSetEnumerator",
    "ProofResult",
    "RobotsGate",
    "SitemapEnumerator",
    "WalkResult",
    "decode_rsc_flight",
    "fetch_bytes",
    "fetch_html",
    "find_jobposting",
    "jsonld_blocks",
    "label_value_fields",
    "ld_description",
    "ld_employment",
    "ld_identifier",
    "ld_location_parts",
    "ld_org_name",
    "ld_salary_raw",
    "ld_text",
    "microdata_fields",
    "page_walk",
    "reconcile_sets",
    "require_proof",
    "require_url",
    "resolve_rsc_ref",
    "robots_allows",
    "robots_crawl_delay",
    "rsc_json_array",
    "script_json",
    "text_of",
]
