"""Reusable sitemap enumeration engine (Wave 2 Slice 3, W2-R3).

Built once in Wave 2 for the sitemap-engine platforms (WeRecruit,
Niceboard, SmartJobBoard) and reused by Wave 3 board connectors
under coordinator ownership (U-D13). The engine owns what repeats —
bounded sitemap fetch+parse, index/range enumeration, identity
accounting, the stable-set union proof, cursor paging over an
enumeration, tenant-URL validation, and the JobPosting JSON-LD
detail components. A platform module owns only its URL shapes,
tenant rule, field mapping and eligibility rule.

Completeness discipline (W2-M3, D08-07): a sitemap enumeration is
FULL only when (a) every sitemap document in the walk fetched 200
and parsed well-formed, (b) identity accounting reconciles
(seen == unique + duplicates + rejected, duplicates never silently
dropped), and (c) the stable-set proof passes — the enumeration is
re-fetched on the terminal page and the id set is identical, so a
sitemap that changed mid-walk fails closed instead of authorizing
closures on a moving target. Count equality alone never authorizes
closures. Detail success across the convergence window is tracked
by enrichment state (B contract v1); a sitemap URL whose detail
404s fails enrichment permanently and never publishes (deny-by-
default), which bounds the stale-sitemap phantom risk.

All fetches go through :class:`ConnectorContext` public reads (A21
caps, A23 redirect policy, A24 destination validation/redaction,
limiter admission). XML parses through ``parse_xml_bounded`` (A22
streaming caps enforced during parse). GET-only family (W2-M8).

Two bounded caches live here (JI-PROMPT-2026-12-10-02):
``EnumerationCache`` (ERR-D-2026-144) keeps one enumeration
generation per connector instance for the pages of a run, and
``SharedDocumentCache`` (ERR-D-2026-044) shares one platform
sitemap fetch across the consumers of a process. Neither cache
authorizes closures: closure eligibility still derives from each
enumeration's own proof arithmetic and the terminal fresh
re-enumeration, which always bypasses the enumeration cache.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, TypeVar, overload
from urllib.parse import urlsplit

import httpx
from lxml import etree

from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import (
    iter_xml_subtrees,
    parse_html_bounded,
    parse_json_bounded,
    parse_xml_bounded,
)

__all__ = [
    "SHARED_SITEMAP_CACHE",
    "Enumeration",
    "EnumerationCache",
    "SharedDocumentCache",
    "SitemapEntry",
    "SitemapFetch",
    "SitemapValidators",
    "SitemapWalk",
    "decode_page_cursor",
    "encode_page_cursor",
    "extract_jobposting",
    "fetch_sitemap_document",
    "iter_sitemap_entries",
    "ld_employment_type",
    "ld_location_raw",
    "ld_remote_raw",
    "ld_salary_raw",
    "ld_text",
    "localname",
    "page_slice",
    "parse_rss_items",
    "parse_sitemap_document",
    "require_stable_set",
    "slug_title",
    "validate_host_url",
]

MAX_SITEMAPS = 64
MAX_ENTRIES = 100_000
PAGE_SIZE = 200

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
HOST_RE = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")


def localname(tag: object) -> str:
    """XML local name without namespace (sitemaps vary in prefixing)."""
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def validate_host_url(url: object, host: str, *, what: str) -> str:
    """Require an https URL naming exactly the tenant host (T1 pin)."""
    if not isinstance(url, str) or not url.strip():
        raise ConnectorParseError(f"Missing {what}")
    text = url.strip()
    try:
        parts = urlsplit(text)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError(f"Invalid {what}") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != host
        or parts.netloc != host
        or parts.port is not None
        or parts.username is not None
        or parts.fragment
        or "\\" in text
        or any(ord(c) <= 32 or ord(c) == 127 for c in text)
    ):
        raise ConnectorParseError(f"{what} does not name the tenant host")
    return text


def slug_title(slug: str) -> str:
    """Provisional listing title from a URL slug (detail replaces it).

    Sitemap URLs carry the platform-generated title slug; the words
    are the platform's own, de-slugified verbatim. Marked provisional
    in ``raw`` by callers; ``fetch_detail`` installs the
    authoritative title before publication.
    """
    title = " ".join(slug.replace("-", " ").split())
    return title or slug


@dataclass(frozen=True, slots=True)
class SitemapEntry:
    url: str
    lastmod: str | None = None


def _child_text(entry: Any, name: str) -> str | None:
    for child in entry:
        if localname(child.tag) == name:
            text = "".join(t for t in child.itertext() if isinstance(t, str)).strip()
            return text or None
    return None


def iter_sitemap_entries(content: bytes) -> Any:
    """Stream one sitemap document as (kind, entry) pairs.

    ``kind`` (``"urlset"`` or ``"sitemapindex"``) is yielded with the
    first entry and repeated on every pair; a document with no
    entries yields one ``(kind, None)`` pair so the kind is never
    lost. Entries without a ``<loc>`` are skipped, matching
    :func:`parse_sitemap_document`. Parsing is bounded and streaming
    (``iter_xml_subtrees``): peak memory is one entry subtree, so a
    consumer that filters during iteration (per-board enumeration)
    never materializes the whole document. Yields are provisional
    until the iterator completes — malformed XML raises mid-stream
    and the partial enumeration must be discarded.
    """
    kind: str | None = None
    child_name = ""
    seen = 0
    for event, value in iter_xml_subtrees(content, frozenset({"url", "sitemap"})):
        if event == "root":
            kind = value
            if kind not in ("urlset", "sitemapindex"):
                raise ConnectorParseError("Sitemap document is neither urlset nor sitemapindex")
            child_name = "url" if kind == "urlset" else "sitemap"
            continue
        if localname(value.tag) != child_name:
            continue
        loc = _child_text(value, "loc")
        if loc is None:
            continue
        seen += 1
        if seen > MAX_ENTRIES:
            raise ConnectorParseError("Sitemap exceeds entry bound")
        yield kind, SitemapEntry(url=loc, lastmod=_child_text(value, "lastmod"))
    if kind is None:  # pragma: no cover - iter_xml_subtrees raises first
        raise ConnectorParseError("Malformed XML payload")
    if seen == 0:
        yield kind, None


def parse_sitemap_document(content: bytes) -> tuple[str, list[SitemapEntry]]:
    """Parse one sitemap document into (kind, entries).

    ``kind`` is ``"urlset"`` (job/page URLs) or ``"sitemapindex"``
    (child sitemap URLs). Entries without a ``<loc>`` are skipped
    (counted by the walk as rejected when the caller accounts);
    malformed XML raises via the bounded parser — a truncated
    sitemap is an incomplete run, never a short enumeration.
    """
    entries: list[SitemapEntry] = []
    doc_kind = ""
    for entry_kind, entry in iter_sitemap_entries(content):
        doc_kind = entry_kind
        if entry is not None:
            entries.append(entry)
    return doc_kind, entries


@dataclass(frozen=True, slots=True)
class SitemapValidators:
    """HTTP cache validators captured from one sitemap response.

    Only a *strong* ETag is proof-grade: a 304 answer to
    ``If-None-Match`` with a strong tag asserts byte-identity of the
    representation. Weak tags and Last-Modified (one-second
    granularity) are recorded for completeness but never accepted as
    stable-set proof.
    """

    etag: str | None = None
    last_modified: str | None = None

    @property
    def strong_etag(self) -> str | None:
        if self.etag and not self.etag.startswith("W/"):
            return self.etag
        return None


@dataclass(frozen=True, slots=True)
class SitemapFetch:
    """One sitemap GET outcome.

    ``not_modified`` is True only on a 304 answer to a conditional
    request carrying a strong ETag; ``entries`` is then empty and the
    caller reuses its prior copy of the document (byte-identical by
    strong-ETag semantics). ``content`` carries the raw body on a
    200 so streaming consumers can parse without a second fetch.
    """

    kind: str
    entries: list[SitemapEntry]
    status: int
    validators: SitemapValidators
    not_modified: bool = False
    content: bytes = b""


def _validators_of(response: httpx.Response) -> SitemapValidators:
    return SitemapValidators(
        etag=response.headers.get("ETag"),
        last_modified=response.headers.get("Last-Modified"),
    )


@overload
async def fetch_sitemap_document(
    context: ConnectorContext,
    url: str,
    *,
    operation: str,
    validators: None = None,
    stream: Literal[False] = False,
) -> tuple[str, list[SitemapEntry], int]: ...


@overload
async def fetch_sitemap_document(
    context: ConnectorContext,
    url: str,
    *,
    operation: str,
    validators: SitemapValidators | None = None,
    stream: Literal[True],
) -> SitemapFetch: ...


@overload
async def fetch_sitemap_document(
    context: ConnectorContext,
    url: str,
    *,
    operation: str,
    validators: SitemapValidators,
    stream: bool = False,
) -> tuple[str, list[SitemapEntry], int] | SitemapFetch: ...


async def fetch_sitemap_document(
    context: ConnectorContext,
    url: str,
    *,
    operation: str,
    validators: SitemapValidators | None = None,
    stream: bool = False,
) -> tuple[str, list[SitemapEntry], int] | SitemapFetch:
    """GET + bounded-parse one sitemap document; HTTP errors raise.

    With ``validators`` carrying a strong ETag the GET is conditional
    (``If-None-Match``, plus ``If-Modified-Since`` when known) and a
    304 returns a :class:`SitemapFetch` with ``not_modified=True``.
    With ``stream=True`` the parsed entries are still returned (the
    parse is the streaming iterator), and the raw ``content`` rides
    along for consumers that filter during their own iteration.
    The legacy 3-tuple is returned only when neither option is used.
    """
    # Conditional headers are sent only with a strong ETag: an
    # If-Modified-Since-only 304 (1-second granularity) is never
    # proof-grade, and a 304 to it would leave no body to parse.
    conditional = validators is not None and validators.strong_etag is not None
    if_none_match = validators.strong_etag if conditional and validators else None
    if_modified_since = validators.last_modified if conditional and validators else None
    response = await context.get(
        url,
        operation=operation,
        public_read=True,
        if_none_match=if_none_match,
        if_modified_since=if_modified_since,
    )
    captured = _validators_of(response)
    if conditional and response.status_code == 304:
        return SitemapFetch(
            kind="",
            entries=[],
            status=304,
            validators=captured,
            not_modified=True,
        )
    response.raise_for_status()
    if stream:
        # Caller iterates ``content`` itself (filtering during parse);
        # kind/entries are established by that iteration.
        return SitemapFetch(
            kind="",
            entries=[],
            status=response.status_code,
            validators=captured,
            content=response.content,
        )
    kind, entries = parse_sitemap_document(response.content)
    if conditional:
        return SitemapFetch(
            kind=kind,
            entries=entries,
            status=response.status_code,
            validators=captured,
            content=response.content,
        )
    return kind, entries, response.status_code


@dataclass(slots=True)
class SitemapWalk:
    """Identity accounting for one enumeration walk (W2-M3).

    ``reconcile`` requires every seen job entry accounted:
    seen == unique + duplicates + rejected. Conflicting duplicates
    (same id, different URL) raise at observe time — a sitemap that
    disagrees with itself cannot prove completeness.
    """

    sitemaps_fetched: int = 0
    entries_seen: int = 0
    duplicates: int = 0
    rejected: int = 0
    _by_id: dict[str, SitemapEntry] = field(default_factory=dict)

    def observe(self, external_id: str, entry: SitemapEntry) -> bool:
        """Record one job entry; returns False for an exact duplicate."""
        self.entries_seen += 1
        previous = self._by_id.get(external_id)
        if previous is not None:
            if previous.url != entry.url:
                raise ConnectorParseError("Conflicting duplicate sitemap entry for one id")
            self.duplicates += 1
            return False
        if len(self._by_id) >= MAX_ENTRIES:
            raise ConnectorParseError("Sitemap enumeration exceeds bound")
        self._by_id[external_id] = entry
        return True

    def reject(self) -> None:
        self.entries_seen += 1
        self.rejected += 1

    def reconcile(self) -> int:
        unique = len(self._by_id)
        if unique + self.duplicates + self.rejected != self.entries_seen:
            raise ConnectorParseError(
                "Sitemap identity reconciliation failed: "
                f"seen={self.entries_seen} unique={unique} "
                f"duplicates={self.duplicates} rejected={self.rejected}"
            )
        return unique

    @property
    def ids(self) -> set[str]:
        return set(self._by_id)

    @property
    def sorted_entries(self) -> tuple[tuple[str, SitemapEntry], ...]:
        return tuple(sorted(self._by_id.items()))


@dataclass(frozen=True, slots=True)
class Enumeration:
    """One completed sitemap enumeration: sorted ids + proof inputs."""

    entries: tuple[tuple[str, SitemapEntry], ...]  # (external_id, entry), sorted by id
    walk: SitemapWalk
    http_status: int

    @property
    def ids(self) -> set[str]:
        return {external_id for external_id, _ in self.entries}

    @property
    def set_hash(self) -> str:
        digest = hashlib.sha256()
        for external_id, _ in self.entries:
            digest.update(external_id.encode("utf-8"))
            digest.update(b"\0")
        return digest.hexdigest()


def require_stable_set(first: set[str], second: set[str], *, platform: str) -> None:
    """Stable-set union proof: a mid-walk sitemap change fails closed."""
    if first != second:
        raise ConnectorParseError(
            f"{platform} sitemap set changed during enumeration "
            f"(first={len(first)} second={len(second)}); run incomplete"
        )


T = TypeVar("T")


class EnumerationCache[T]:
    """Per-run enumeration cache (ERR-D-2026-144).

    Holds one enumeration generation per connector instance: every
    page of a run slices the same generation, so pages from two
    sitemap generations can never compose into a false FULL, and
    the sitemap+pager walk is paid once per run instead of once
    per cursor page. The cache never authorizes closures — closure
    eligibility still derives from the enumeration's own proof
    arithmetic plus the terminal fresh re-enumeration (stable-set
    proof), which always bypasses this cache; a mid-run sitemap
    change is therefore still caught, at the terminal proof.

    Entries expire after ``ttl_s`` (monotonic clock) so a
    long-lived instance cannot serve a stale generation to a later
    run. ``get`` with a ``set_hash`` returns the entry only when
    the generation matches; a mismatch is a miss, and the caller
    re-enumerates and fails closed if the fresh generation still
    differs from the cursor's. Bounded: exactly one entry, whose
    size the enumeration bounds (``MAX_ENTRIES``) already cap.
    """

    def __init__(self, ttl_s: float = 900.0, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl_s = ttl_s
        self._clock = clock
        self._entry: tuple[str, str, T, float] | None = None

    def get(self, key: str, set_hash: str | None = None) -> T | None:
        entry = self._entry
        if entry is None:
            return None
        entry_key, entry_hash, value, stored_at = entry
        if entry_key != key or self._clock() - stored_at > self._ttl_s:
            return None
        if set_hash is not None and entry_hash != set_hash:
            return None
        return value

    def put(self, key: str, set_hash: str, value: T) -> None:
        self._entry = (key, set_hash, value, self._clock())

    def invalidate(self) -> None:
        self._entry = None


@dataclass(slots=True)
class _SharedEntry:
    value: Any
    validators: SitemapValidators
    stored_at: float


class SharedDocumentCache:
    """Process-wide shared sitemap document cache (ERR-D-2026-044).

    One fetch serves every consumer of the same sitemap URL within
    the TTL window: admission is charged exactly once — by the
    fetching consumer's context, for the one actual request — and
    cache hits dispatch nothing and charge nothing, so consumers
    are never double-charged. Concurrent consumers single-flight
    on a per-URL lock. Only successful (HTTP 200 and parsed)
    documents are cached: a fetch or parse failure is never
    cached, so one consumer's failure cannot poison others —
    waiters retry as the next fetcher. On TTL expiry an entry
    revalidates conditionally when a strong ETag is known (a 304
    is byte-identical proof and refreshes the window without body
    transfer or re-parse); otherwise it refetches in full.

    Freshness bound: a consumer may act on a sitemap up to
    ``ttl_s`` old. For set-equality proofs that staleness can only
    delay truncation detection by the same bound — the per-tenant
    feed is always fetched fresh, and a stale sitemap that
    disagrees with it reconciles incomplete (closes nothing).

    Bounded: at most ``max_entries`` URLs (oldest evicted first);
    each parsed value is bounded by the response and parser caps
    upstream. Per-process only: cross-process sharing needs a
    coordinator/Track B shared-state decision and is not invented
    here.
    """

    def __init__(
        self,
        ttl_s: float = 300.0,
        max_entries: int = 16,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_s = ttl_s
        self._max_entries = max_entries
        self._clock = clock
        self._entries: dict[str, _SharedEntry] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _fresh(self, url: str) -> _SharedEntry | None:
        entry = self._entries.get(url)
        if entry is not None and self._clock() - entry.stored_at <= self._ttl_s:
            return entry
        return None

    async def get_parsed(
        self,
        context: ConnectorContext,
        url: str,
        *,
        operation: str,
        parse: Callable[[bytes], T],
    ) -> T:
        """Return the parsed document for ``url``, fetching at most once.

        The first consumer to miss fetches through its own context
        (one admission charge for the one actual request); every
        other consumer inside the TTL window reuses the parsed
        value. Failures propagate to the fetching consumer only and
        are never cached.
        """
        entry = self._fresh(url)
        if entry is not None:
            return entry.value  # type: ignore[no-any-return]
        lock = self._locks.setdefault(url, asyncio.Lock())
        async with lock:
            entry = self._fresh(url)
            if entry is not None:
                return entry.value  # type: ignore[no-any-return]
            stale = self._entries.get(url)
            validators = stale.validators if stale is not None else None
            conditional = validators is not None and validators.strong_etag is not None
            response = await context.get(
                url,
                operation=operation,
                public_read=True,
                if_none_match=validators.strong_etag if conditional and validators else None,
                if_modified_since=validators.last_modified if conditional and validators else None,
            )
            if conditional and response.status_code == 304 and stale is not None:
                stale.stored_at = self._clock()
                stale.validators = _validators_of(response)
                return stale.value  # type: ignore[no-any-return]
            response.raise_for_status()
            value = parse(response.content)
            self._entries[url] = _SharedEntry(
                value=value,
                validators=_validators_of(response),
                stored_at=self._clock(),
            )
            while len(self._entries) > self._max_entries:
                oldest = min(self._entries, key=lambda u: self._entries[u].stored_at)
                del self._entries[oldest]
            return value

    def clear(self) -> None:
        self._entries.clear()
        self._locks.clear()


#: The process-wide instance platform connectors share by default.
SHARED_SITEMAP_CACHE = SharedDocumentCache()


def encode_page_cursor(offset: int, set_hash: str) -> str:
    return json.dumps({"offset": offset, "set_hash": set_hash}, separators=(",", ":"))


def decode_page_cursor(cursor: str) -> tuple[int, str]:
    try:
        data = parse_json_bounded(cursor)
        offset = int(data["offset"])
        set_hash = str(data["set_hash"])
    except (ValueError, KeyError, TypeError, ConnectorParseError) as exc:
        raise ValueError("Invalid sitemap page cursor") from exc
    if offset < 0 or not re.fullmatch(r"[0-9a-f]{64}", set_hash):
        raise ValueError("Invalid sitemap page cursor")
    return offset, set_hash


def page_slice(
    enumeration: Enumeration, cursor: str | None
) -> tuple[tuple[tuple[str, SitemapEntry], ...], str | None, bool]:
    """One bounded page of an enumeration + next cursor + terminal flag.

    The cursor pins the enumeration set hash: a cursor minted
    against a different sitemap generation is rejected, so pages
    from two generations can never compose into a false FULL.
    """
    if cursor is None:
        offset = 0
    else:
        offset, set_hash = decode_page_cursor(cursor)
        if set_hash != enumeration.set_hash:
            raise ConnectorParseError("Sitemap page cursor belongs to a different enumeration")
    total = len(enumeration.entries)
    if offset > total:
        raise ValueError("Sitemap page cursor beyond enumeration")
    page = enumeration.entries[offset : offset + PAGE_SIZE]
    next_offset = offset + len(page)
    is_last = next_offset >= total
    next_cursor = None if is_last else encode_page_cursor(next_offset, enumeration.set_hash)
    return page, next_cursor, is_last


# --- RSS (incremental signal only; never a completeness basis) --------


@dataclass(frozen=True, slots=True)
class RssItem:
    link: str
    title: str | None
    pub_date: str | None


def parse_rss_items(content: bytes) -> tuple[str | None, list[RssItem]]:
    """Parse an RSS 2.0 channel into (generator, items), bounded."""
    root = parse_xml_bounded(content)
    if localname(root.tag) != "rss":
        raise ConnectorParseError("RSS document root is not rss")
    channel = None
    for child in root:
        if localname(child.tag) == "channel":
            channel = child
            break
    if channel is None:
        raise ConnectorParseError("RSS document has no channel")
    generator = _child_text(channel, "generator")
    items: list[RssItem] = []
    for item in channel:
        if localname(item.tag) != "item":
            continue
        link = _child_text(item, "link")
        if link is None:
            raise ConnectorParseError("RSS item missing link")
        items.append(
            RssItem(
                link=link,
                title=_child_text(item, "title"),
                pub_date=_child_text(item, "pubDate"),
            )
        )
        if len(items) > MAX_ENTRIES:
            raise ConnectorParseError("RSS exceeds item bound")
    return generator, items


# --- JobPosting JSON-LD detail components (Wave 3 reuse) --------------


def _job_posting(data: object) -> dict[str, Any] | None:
    if isinstance(data, dict):
        if data.get("@type") == "JobPosting":
            return data
        graph = data.get("@graph")
        if isinstance(graph, list):
            for entry in graph:
                if (found := _job_posting(entry)) is not None:
                    return found
    elif isinstance(data, list):
        for entry in data:
            if (found := _job_posting(entry)) is not None:
                return found
    return None


def extract_jobposting(content: bytes) -> tuple[dict[str, Any], Any]:
    """Bounded-parse a detail page; return (JobPosting JSON-LD, tree).

    Raises when no JobPosting block parses — a detail page without
    its contract block is drift (A15), never a silent empty detail.
    """
    try:
        tree = parse_html_bounded(content)
    except (etree.ParserError, ConnectorParseError, ValueError) as exc:
        raise ConnectorParseError("Invalid detail page HTML") from exc
    for script in tree.iter("script"):
        if script.get("type") != "application/ld+json":
            continue
        try:
            data = parse_json_bounded("".join(t for t in script.itertext() if isinstance(t, str)))
        except ValueError:
            continue
        if (ld := _job_posting(data)) is not None:
            return ld, tree
    raise ConnectorParseError("Detail page carries no JobPosting JSON-LD")


def ld_text(ld: dict[str, Any], key: str) -> str | None:
    value = ld.get(key)
    return value.strip() or None if isinstance(value, str) else None


def _ld_part(value: object) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        return _ld_part(value.get("name"))
    return None


def ld_location_raw(job_location: object) -> str | None:
    places: list[str] = []
    locations = job_location if isinstance(job_location, list) else [job_location]
    for location in locations:
        if not isinstance(location, dict):
            continue
        address = location.get("address")
        if not isinstance(address, dict):
            continue
        parts = [
            part
            for part in (
                _ld_part(address.get("addressLocality")),
                _ld_part(address.get("addressRegion")),
                _ld_part(address.get("addressCountry")),
            )
            if part
        ]
        if parts:
            places.append(", ".join(parts))
    return "; ".join(dict.fromkeys(places)) or None


def ld_employment_type(value: object) -> str | None:
    if isinstance(value, list):
        joined = ", ".join(t for item in value if (t := _ld_part(item)))
        return joined or None
    return _ld_part(value)


def ld_remote_raw(ld: dict[str, Any]) -> str | None:
    """TELECOMMUTE → remote; anything else stays unknown (never guessed)."""
    return "remote" if ld_text(ld, "jobLocationType") == "TELECOMMUTE" else None


def _amount(value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        Decimal(str(value))
    except InvalidOperation:
        return None
    return str(value)


def ld_salary_raw(base_salary: object) -> str | None:
    """Compose salary_raw only with currency evidence (A7 honesty)."""
    if not isinstance(base_salary, dict):
        return None
    currency = ld_text(base_salary, "currency")
    if not currency or not re.fullmatch(r"[A-Za-z]{3}", currency):
        return None
    value = base_salary.get("value")
    low = high = None
    period = ""
    if isinstance(value, dict):
        low, high = _amount(value.get("minValue")), _amount(value.get("maxValue"))
        if low is None and high is None:
            low = high = _amount(value.get("value"))
        unit = (ld_text(value, "unitText") or "").casefold()
        period = unit if unit in {"year", "month", "week", "day", "hour"} else ""
    else:
        low = high = _amount(value)
    if low is None and high is None:
        return None
    if low is not None and high is not None and low != high:
        text = f"{currency.upper()} {low} - {high}"
    else:
        text = f"{currency.upper()} {low if low is not None else high}"
    return f"{text} {period}".strip()


async def fetch_detail_page(
    context: ConnectorContext, url: str, *, operation: str
) -> httpx.Response:
    """GET a detail page through the bounded public-read path."""
    response = await context.get(url, operation=operation, public_read=True)
    response.raise_for_status()
    return response
