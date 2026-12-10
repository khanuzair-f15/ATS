"""Public HiringThing RSS job feed (Wave 2 Slice 2, JI-PROMPT-2026-12-09-02).

Protocol evidence (discovery 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/hiringthing.md``): every
tenant board publishes a keyless RSS 2.0 feed at
``GET https://{tenant}.hiringthing.com/api/rss.xml`` (tenant ``epd``:
8 items, 69,751 B). The full description rides in
``<media:description>`` (Yahoo Media namespace); the plain
``<description>`` is truncated to ~200 chars with an ellipsis and
must never be used as the body (the family's defining trap, pinned
by contract test). The feed publishes no dates and no structured
type/remote/salary fields — those stay null (A7 honesty);
``posted_at`` is first-seen downstream, labelled estimated there,
never fabricated here.

Completeness is PARTIAL permanently until the sitemap upgrade is
proven (W2-M3): the feed has no count oracle, so a well-formed feed
to the closing ``</channel>`` with every ``<item>`` accounted
(identity reconciliation: seen == unique + duplicates + rejected)
proves only that the snapshot parsed whole — it cannot prove the
board has no other jobs. The connector therefore declares
``Completeness.WINDOWED`` and never emits ``total_expected``:
absence from one run never closes a job. The recorded upgrade path
(W2-O1, deferred to the coordinator-owned sitemap engine, U-D13):
tenant sitemap job-URL set equality with the feed id set, proven
per tenant, would promote the proof shape to FULL-conditional.

Tenant identity is the ``hiringthing.com`` subdomain; job ids are
tenant-local numerics in ``/job/{id}/{slug}`` (dedup identity is
source-scoped downstream). Identity is pinned every run: the
channel ``<link>`` and every item ``<link>`` must sit on the tenant
host (T1). An empty channel with matching channel identity is a
valid empty board (T2) — still WINDOWED, so it closes nothing.
Invalid-tenant behaviour (403, INFERRED at discovery) is re-proved
at build: feed 403/404 triggers a board-root probe — board dead →
:class:`InvalidTenantError`; board alive → :class:`FeedDisabledError`
(eligibility state, U-D11: DOCUMENTED, never empty).

Rate posture (W2-M7): tenant-host domain attribution
(``{tenant}.hiringthing.com`` per board), cadence class
``standard``, strict spacing at the 0.5 rps initial default;
redirect hops re-attribute with credential stripping. GET-only
route; no POST surface (W2-M8). The token-gated documented API
(``api.hiringthing.com/v1/jobs``) is not used.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from lxml import etree

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.feeds import (
    CADENCE_STANDARD,
    FeedDisabledError,
    InvalidTenantError,
    classify_feed_status,
    fetch_feed_response,
    inert_html_text,
    reconcile_identities,
)
from jobindex.connectors.parsing import parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "hiringthing"
CADENCE_CLASS = CADENCE_STANDARD

# Frozen extraction contract v1 declaration (DEP-C-16, W2-M7/W2-M9).
DEP_C_16: dict[str, str] = {
    "description_availability": "listing-inline",
    "description_format": "HTML (media:description; reduced to inert text HTML)",
    "detail_fetch_route": "none",
    "detail_budget_class": "zero (descriptions inline; no detail fetches)",
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; tenant host "
        "{tenant}.hiringthing.com; strict spacing 0.5 rps initial; "
        "cadence standard)"
    ),
    "extraction_state_mapping": (
        "all items enriched at listing; posted_at first-seen "
        "estimated downstream (feed publishes no date); feed "
        "403/404 + board alive -> disabled (eligibility, run "
        "fails); board dead -> invalid_tenant; 429 -> "
        "rate-limited (run stops); 5xx/network -> transient; "
        "parse/schema drift -> permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (feed text as posted)",
    "description_stability": "sha256 of (id, title, media:description) (no dates in feed)",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "PARTIAL basis stated: well-formedness to </channel> + item "
        "accounting only (no count oracle); WINDOWED — absence "
        "never closes; sitemap set-equality is the recorded FULL "
        "upgrade path (W2-O1, coordinator sitemap engine)"
    ),
}

_TENANT = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_JOB_PATH = re.compile(r"/job/(?P<id>[0-9]{1,12})(?:/[a-z0-9][a-z0-9-]*)?/?")
_BOARD = re.compile(
    r"https://(?P<tenant>[a-z0-9][a-z0-9-]{0,62})\.hiringthing\.com"
    r"(?:/job/[0-9]{1,12}(?:/[a-z0-9][a-z0-9-]*)?)?/?"
)
_MEDIA_NS = "http://search.yahoo.com/mrss/"
_HOST_SUFFIX = ".hiringthing.com"


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported HiringThing board and job URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported HiringThing board URL")
    tenant = match["tenant"]
    return Tenant(tenant, f"https://{tenant}{_HOST_SUFFIX}")


@dataclass(frozen=True, slots=True, kw_only=True)
class HiringThingPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _local(tag: object) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _namespace(tag: object) -> str:
    return etree.QName(tag).namespace or "" if isinstance(tag, str) else ""


def _text_of(element: etree._Element) -> str | None:
    return "".join(t for t in element.itertext() if isinstance(t, str)).strip() or None


def _check_host_url(url_text: str | None, tenant: str, kind: str) -> str:
    if url_text is None:
        raise ConnectorParseError(f"HiringThing {kind} missing link")
    try:
        parts = urlsplit(url_text)
        port = parts.port
    except ValueError as exc:
        raise ConnectorParseError(f"Invalid HiringThing {kind} link") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != f"{tenant}{_HOST_SUFFIX}"
        or port is not None
        or parts.username is not None
        or parts.query
        or parts.fragment
    ):
        raise ConnectorParseError(f"HiringThing {kind} link identity mismatch")
    return url_text


class HiringThingConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    # PARTIAL (no count oracle): WINDOWED — absence never closes.
    completeness = Completeness.WINDOWED

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _tenant(self, tenant: Tenant) -> str:
        match = _BOARD.fullmatch(tenant.entry_url)
        config = self.context.config
        if (
            not match
            or config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or match["tenant"] != tenant.tenant_key
        ):
            raise ValueError("HiringThing source or board identity do not match")
        return match["tenant"]

    def _posting(
        self, item: etree._Element, tenant: str, company: str | None
    ) -> HiringThingPosting:
        title: str | None = None
        link: str | None = None
        location: str | None = None
        media_description: str | None = None
        raw: dict[str, object] = {}
        for child in item:
            name = _local(child.tag)
            if not name:
                continue
            text = _text_of(child)
            if name == "description" and _namespace(child.tag) == _MEDIA_NS:
                media_description = text
                raw.setdefault("media:description", text)
                continue
            raw.setdefault(name, text)
            if name == "title":
                title = text
            elif name == "link":
                link = text
            elif name == "location":
                location = text
            # category and other scalars are carried in raw only
        if not title:
            raise ConnectorParseError("HiringThing item missing title")
        link = _check_host_url(link, tenant, "item")
        match = _JOB_PATH.fullmatch(urlsplit(link).path)
        if not match:
            raise ConnectorParseError("HiringThing item link is not a job URL")
        if media_description is None:
            # The plain <description> is truncated (~200 chars); using
            # it would silently ship partial bodies. Absence of the
            # media body is schema drift (A15 strict, W2-M11).
            raise ConnectorParseError("HiringThing item missing media:description")
        return HiringThingPosting(
            external_id=match["id"],
            title=title,
            source_url=link,
            apply_urls=(link,),
            description_html=inert_html_text(media_description),
            location_raw=location,
            raw=raw,
            company_raw=company,
            tenant_key=tenant,
            source_id=self.context.config.source_id,
        )

    def _parse_feed(self, content: bytes, tenant: str) -> tuple[HiringThingPosting, ...]:
        root = parse_xml_bounded(content)
        if _local(root.tag) != "rss":
            raise ConnectorParseError("Unexpected HiringThing feed root element")
        channels = [c for c in root if isinstance(c.tag, str) and _local(c.tag) == "channel"]
        if len(channels) != 1:
            raise ConnectorParseError("HiringThing feed must carry exactly one channel")
        channel = channels[0]
        channel_title: str | None = None
        channel_link: str | None = None
        items: list[etree._Element] = []
        for child in channel:
            if not isinstance(child.tag, str):
                continue
            name = _local(child.tag)
            if name == "title":
                channel_title = _text_of(child)
            elif name == "link":
                channel_link = _text_of(child)
            elif name == "item":
                items.append(child)
        if not channel_title:
            raise ConnectorParseError("HiringThing channel missing title")
        _check_host_url(channel_link, tenant, "channel")
        company = channel_title
        if company.endswith(" Jobs"):
            company = company[: -len(" Jobs")].strip() or company
        postings: dict[str, HiringThingPosting] = {}
        duplicates = 0
        for item in items:
            posting = self._posting(item, tenant, company)
            previous = postings.get(posting.external_id)
            if previous is None:
                postings[posting.external_id] = posting
            elif (
                previous.raw == posting.raw
                and previous.description_html == posting.description_html
            ):
                duplicates += 1
            else:
                raise ConnectorParseError("Conflicting duplicate HiringThing item")
        reconcile_identities(
            seen=len(items),
            unique_ids=len(postings),
            duplicates=duplicates,
            rejected=0,
        )
        return tuple(postings.values())

    async def _board_alive(self, tenant: str) -> bool:
        """Board-root probe splitting invalid tenant from disabled feed.

        Measured live 2026-12-09: a nonexistent tenant answers 302 to
        a 403 page, so a redirect counts as alive only when it stays
        on the tenant host; a connect failure (no such host) is dead.
        """
        try:
            response = await self.context.get(
                f"https://{tenant}{_HOST_SUFFIX}/",
                operation="hiringthing.board_check",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            response = exc.response
        except httpx.ConnectError:
            return False
        if response.status_code in (403, 404, 410):
            return False
        if 300 <= response.status_code < 400:
            location = response.headers.get("location", "")
            host: str | None = urlsplit(location).hostname
            return host == f"{tenant}{_HOST_SUFFIX}"
        response.raise_for_status()
        return True

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        tenant_key = self._tenant(tenant)
        if cursor is not None:
            raise ValueError("HiringThing feed listings have no cursor")
        try:
            response = await fetch_feed_response(
                self.context,
                f"https://{tenant_key}{_HOST_SUFFIX}/api/rss.xml",
                operation="hiringthing.list",
            )
            status = response.status_code
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (403, 404) and not (
                300 <= exc.response.status_code < 400
            ):
                raise
            response = exc.response
            status = exc.response.status_code
        if status in (403, 404) or 300 <= status < 400:
            try:
                alive = await self._board_alive(tenant_key)
            except httpx.HTTPError:
                raise ConnectorParseError(
                    "HiringThing feed eligibility indeterminate: board probe failed"
                ) from None
            if 300 <= status < 400:
                # Redirecting feed (measured: nonexistent tenant 302s
                # to a 403 page): dead board means invalid tenant; a
                # live board behind a redirect is drift, not proof of
                # a disabled feed.
                if not alive:
                    raise InvalidTenantError(
                        "HiringThing tenant invalid: feed redirects and board is dead"
                    )
                raise ConnectorParseError(
                    "HiringThing feed redirected unexpectedly for a live board"
                )
            state = classify_feed_status(response.status_code, board_alive=alive)
            if state.value == "invalid_tenant":
                raise InvalidTenantError("HiringThing tenant invalid: feed and board both dead")
            raise FeedDisabledError(
                "HiringThing feed restricted for tenant (board alive; eligibility: disabled)"
            )
        response.raise_for_status()
        postings = self._parse_feed(response.content, tenant_key)
        return ListingPage(
            postings,
            is_last=True,
            total_expected=None,  # PARTIAL: no oracle, never closure-eligible
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> HiringThingPosting:
        tenant_key = self._tenant(tenant)
        if (
            not isinstance(posting, HiringThingPosting)
            or posting.tenant_key != tenant_key
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("HiringThing detail requires a post belonging to this source")
        return posting  # listing-inline: media:description carries the full body
