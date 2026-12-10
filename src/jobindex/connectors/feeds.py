"""Shared feed-family template (Wave 2, JI-PROMPT-2026-12-09-02; D3 §1).

One helper module for the nine feed platforms. The template owns what
repeats — bounded fetch+parse entry points, generation-stamp capture,
proof-shape scaffolding (identity reconciliation, terminating
conditions, rebuild-lag gate hooks), and the tenant-eligibility state
machine. A platform module owns only its route, item mapping, oracle
arithmetic and eligibility rule.

Completeness discipline (W2-M3, D08-07): the default label is
WINDOWED. FULL requires the platform's proof shape to pass in code
with identity-level reconciliation — count equality alone never
authorizes closures. A run that cannot produce its oracle arithmetic
stays WINDOWED (``total_expected=None``).

A22 seam (W2-M6): XML bodies parse through ``parse_xml_bounded``,
whose node/depth caps currently bind post-parse. The streaming
``iterparse`` upgrade (element/depth caps enforced during parse,
DTD rejected pre-materialization) is the parallel Step 6 A22 item
coordinated with Track F; until it lands A22 is reported **partial**
for this family. The seam is this module's ``fetch_feed_xml`` — the
upgrade replaces that one call site family-wide.

All fetches go through :class:`ConnectorContext` public reads
(A21 caps, A23 redirect policy, A24 destination validation and
redaction, limiter admission). Feed routes are GET-only (W2-M8);
any POST introduced later runs single-attempt until a WS-F flip is
recorded.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum
from html import escape
from typing import Any

import httpx
from lxml import etree

from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import (
    parse_html_fragment_bounded,
    parse_json_bounded,
    parse_xml_bounded,
)

__all__ = [
    "CADENCE_DAILY",
    "CADENCE_STANDARD",
    "ChainWalk",
    "Eligibility",
    "FeedDisabledError",
    "FeedGeneration",
    "InvalidTenantError",
    "RebuildLagGate",
    "classify_feed_status",
    "fetch_feed_json",
    "fetch_feed_response",
    "fetch_feed_xml",
    "generation_of",
    "inert_html_text",
    "reconcile_identities",
]

# Poll-cadence classes (D3 §1.1, W2-M7): template parameters enforced
# admission-side by Track B's limiter contract, declared per platform.
CADENCE_STANDARD = "standard"
CADENCE_DAILY = "daily"


class FeedDisabledError(ConnectorParseError):
    """The tenant's feed is disabled while its board is alive (W2-M5).

    An eligibility state, never an empty board: the run fails closed
    (closes nothing) and the tenant is recorded ``disabled`` for
    onboarding disposition (DOCUMENTED under U-D11 feed-only scope).
    """


class InvalidTenantError(ConnectorParseError):
    """The tenant identity does not resolve to a live board (W2-M5).

    Distinct from an empty board and from a disabled feed: onboarding
    rejection, recorded as ``invalid_tenant``.
    """


class Eligibility(StrEnum):
    """Per-tenant feed eligibility (D3 §1.5): learned, never guessed."""

    UNKNOWN = "unknown"
    ENABLED = "enabled"
    DISABLED = "disabled"
    INVALID_TENANT = "invalid_tenant"


def classify_feed_status(status: int, *, board_alive: bool | None) -> Eligibility:
    """Map a feed response status to an eligibility state (W2-M5).

    200 (well-formed body checked by the caller) → ``enabled``.
    404/403 with a live board → ``disabled`` (never empty).
    404/403 with a dead board → ``invalid_tenant``. Any other status
    is indeterminate and raises — the caller must not guess.
    """
    if status == 200:
        return Eligibility.ENABLED
    if status in (403, 404):
        if board_alive is None:
            raise ConnectorParseError(
                "Feed eligibility indeterminate: board liveness not probed"
            )
        return Eligibility.DISABLED if board_alive else Eligibility.INVALID_TENANT
    raise ConnectorParseError(f"Feed eligibility indeterminate on HTTP {status}")


@dataclass(frozen=True, slots=True)
class FeedGeneration:
    """Generation evidence captured per feed fetch (D3 §1.1).

    ``stamp`` is the strongest available generation marker
    (``lastBuildDate``-class value supplied by the platform parser,
    else response ``Last-Modified``/``ETag``); ``item_set_hash`` is
    the sha256 of the sorted external-id set and is always present.
    """

    stamp: str | None
    item_set_hash: str


def generation_of(
    response: httpx.Response,
    external_ids: Any,
    *,
    stamp: str | None = None,
) -> FeedGeneration:
    """Capture generation evidence for one feed response."""
    digest = hashlib.sha256()
    for external_id in sorted(str(e) for e in external_ids):
        digest.update(external_id.encode("utf-8"))
        digest.update(b"\0")
    if stamp is None:
        stamp = response.headers.get("last-modified") or response.headers.get("etag")
    return FeedGeneration(stamp=stamp, item_set_hash=digest.hexdigest())


async def fetch_feed_json(
    context: ConnectorContext, url: str, *, operation: str
) -> tuple[Any, httpx.Response]:
    """GET a JSON feed through the bounded public-read path.

    Returns the bounded-parsed payload and the response (for
    generation capture). HTTP error statuses raise via
    ``raise_for_status`` after the caller has had the chance to
    classify eligibility — callers that need status-based
    classification use :func:`fetch_feed_response` instead.
    """
    response = await context.get(url, operation=operation, public_read=True)
    response.raise_for_status()
    return parse_json_bounded(response.content), response


async def fetch_feed_xml(
    context: ConnectorContext, url: str, *, operation: str
) -> tuple[Any, httpx.Response]:
    """GET an XML feed through the bounded public-read path.

    A22 seam: parsing delegates to ``parse_xml_bounded`` (post-parse
    tree bounds today — A22 **partial** until the Step 6 streaming
    upgrade lands; see module docstring). Truncated bodies fail
    well-formedness here, which is the family's baseline
    completeness signal: incomplete run, closes nothing (W2-M3).
    """
    response = await context.get(url, operation=operation, public_read=True)
    response.raise_for_status()
    return parse_xml_bounded(response.content), response


async def fetch_feed_response(
    context: ConnectorContext, url: str, *, operation: str
) -> httpx.Response:
    """GET without raising on status, for eligibility classification."""
    return await context.get(url, operation=operation, public_read=True)


@dataclass(slots=True)
class ChainWalk:
    """Chain-exhaustion proof scaffolding (Teamtailor shape, W2-M3).

    Tracks visited page URLs (cycle guard), items seen, unique ids
    and rejected items. ``exhausted`` is true only when a page
    arrives with no successor link; ``reconcile`` then requires
    ``items_seen == unique + duplicates + rejected`` with every
    duplicate accounted — identity reconciliation, never count
    equality alone.
    """

    max_pages: int
    visited: set[str] | None = None
    pages: int = 0
    items_seen: int = 0
    duplicates: int = 0
    rejected: int = 0
    exhausted: bool = False

    def __post_init__(self) -> None:
        if self.visited is None:
            self.visited = set()

    def visit(self, url: str) -> None:
        """Register a page fetch; a repeated URL is a cycle → incomplete."""
        assert self.visited is not None
        if url in self.visited:
            raise ConnectorParseError("Feed chain cycle detected")
        if self.pages >= self.max_pages:
            raise ConnectorParseError("Feed chain exceeds page bound")
        self.visited.add(url)
        self.pages += 1

    def observe(self, *, items: int, duplicates: int, rejected: int) -> None:
        self.items_seen += items
        self.duplicates += duplicates
        self.rejected += rejected

    def exhaust(self) -> None:
        self.exhausted = True

    def reconcile(self, unique_ids: int) -> int:
        """Return the reconciled total, or raise if arithmetic fails."""
        if not self.exhausted:
            raise ConnectorParseError("Feed chain not exhausted")
        accounted = unique_ids + self.duplicates + self.rejected
        if accounted != self.items_seen:
            raise ConnectorParseError(
                "Feed chain identity reconciliation failed: "
                f"seen={self.items_seen} unique={unique_ids} "
                f"duplicates={self.duplicates} rejected={self.rejected}"
            )
        return unique_ids


def reconcile_identities(
    *,
    seen: int,
    unique_ids: int,
    duplicates: int,
    rejected: int,
    expected: int | None = None,
) -> int:
    """Identity reconciliation for single-response proof shapes.

    Requires every seen item accounted (unique + duplicates +
    rejected == seen) and, when an oracle ``expected`` exists, exact
    equality with the unique count. Returns the reconciled total.
    """
    if unique_ids + duplicates + rejected != seen:
        raise ConnectorParseError(
            "Feed identity reconciliation failed: "
            f"seen={seen} unique={unique_ids} duplicates={duplicates} "
            f"rejected={rejected}"
        )
    if expected is not None and unique_ids != expected:
        raise ConnectorParseError(
            f"Feed oracle mismatch: unique={unique_ids} expected={expected}"
        )
    return unique_ids


@dataclass(frozen=True, slots=True)
class RebuildLagGate:
    """Rebuild-lag closure gate hooks (HireBridge/JazzHR, W2-M4).

    Closures are eligible only when the run's generation stamp
    advanced past the generation in which the job was last seen, or
    a second source confirms absence. Same-generation re-polls
    upsert only. Platforms with no rebuild lag pass
    ``lag_applies=False`` and closures follow the proof shape alone.
    """

    lag_applies: bool

    def closures_eligible(
        self,
        *,
        run_generation: FeedGeneration,
        last_seen_generation: FeedGeneration | None,
        second_source_confirms_absence: bool = False,
    ) -> bool:
        if not self.lag_applies:
            return True
        if second_source_confirms_absence:
            return True
        if last_seen_generation is None:
            return False
        if run_generation.stamp is not None and last_seen_generation.stamp is not None:
            return run_generation.stamp != last_seen_generation.stamp
        return run_generation.item_set_hash != last_seen_generation.item_set_hash


def inert_html_text(content: str) -> str:
    """Reduce feed HTML to inert text HTML (escaped text + breaks).

    Feed descriptions are untrusted markup: scripts/styles/templates
    are dropped under the shared A22 tree bounds and only text lines
    survive, re-emitted escaped (the Personio/Greenhouse pattern).
    """
    if not content.strip():
        return ""
    try:
        tree = parse_html_fragment_bounded(content, create_parent="div")
    except (etree.ParserError, ConnectorParseError):
        return "<br>".join(escape(line.strip()) for line in content.splitlines() if line.strip())
    for el in tree.xpath(".//script|.//style|.//template"):
        el.drop_tree()
    for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "tr"):
        el.tail = "\n" + (el.tail or "")
    text = etree.tostring(tree, method="text", encoding="unicode")
    return "<br>".join(escape(line.strip()) for line in text.splitlines() if line.strip())
