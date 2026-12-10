"""Public Dover board feed with sitemap set-equality completeness proof.

Protocol evidence (verified 2026-12-07, spec
``platform-api-discovery-2026-12-07/specs/dover.md``): the undocumented
keyless feed ``GET https://jobs.dover.com/feed/v1/boards/{slug}/jobs``
answers one JSON object ``{"jobs": [...]}`` carrying the whole board with
full HTML content inline (5 jobs for the verified ``dover`` tenant). The
documented external API is Bearer-key + ATS-Premium gated and is not
used; the SPA's internal ``/api/`` routes are robots-disallowed and are
never touched. Discovery and completeness come from the platform
sitemaps declared in robots.txt: ``/feed/careers_sitemap`` lists every
tenant slug and ``/feed/jobs_sitemap`` lists every job URL
``/{slug}/{uuid}``.

Completeness is FULL by set equality (W2-M3): a run is closure-eligible
only when the feed id set exactly equals the ``jobs_sitemap`` id set for
the slug. The equality is encoded through ``total_expected`` as
``|feed union sitemap| + |feed minus sitemap|`` so that *any* set mismatch —
including equal counts with different identities, which count equality
alone would falsely pass — reconciles as incomplete in ingestion:
postings still upsert, nothing closes. Exact equality on the next run
is therefore the two-consecutive-agreeing-runs rule the spec requires
for sitemap lag. Large-board feed pagination is not measured in
discovery evidence; the equality proof is what catches silent
truncation, and a truncation-shaped response (``count``/``next``/
``previous`` keys) is a parse error until re-verified.

Tenant identity is the slug in ``https://jobs.dover.com/{slug}``,
validated every run against ``careers_sitemap``: a slug absent there
is an invalid tenant (onboarding rejection), never an empty board.
A valid empty board requires slug present + feed ``[]`` + sitemap
count 0. Dover feed disablement is not evidenced; a feed 404/403 for a
listed slug fails the run closed (closes nothing) rather than reading
as empty.

Field contract (strict, A15 — the feed is undocumented): each job must
carry ``id`` (UUID), ``title``, ``absolute_url`` of the form
``https://jobs.dover.com/{display-slug}/{id}`` with only the ``?rs=``
tracking parameter (stripped; any other query is a parse error), and
string ``content``. The display slug in ``absolute_url`` may differ
from the feed slug (measured 2026-12-09: board ``xperteez`` serves
``xperteez-technology`` URLs, board ``about`` serves
``ediffy-consultancy-services`` URLs, while both sitemaps key on the
feed slug) — identity and the set-equality proof therefore key on
UUIDs under the feed slug, the stripped ``absolute_url`` is the
canonical job URL, and a feed mixing display slugs is a parse error.
The ``remote`` enum measured live 2026-12-09 is
``only``/``yes``/``no``, mapped to remote/hybrid/onsite (semantics
estimated against the documented API's REMOTE/HYBRID/IN_OFFICE
model; raw value preserved); absence maps to ``None`` and any other
value is a parse error until explicitly mapped — never a silent
onsite. Employment type and salary are absent from the feed and stay
``None``. Descriptions are listing-inline and
``fetch_detail`` is a no-op (DEP-C-16: ``description_availability``
listing-inline, ``description_format`` HTML, ``detail_fetch_route``
none, ``detail_budget_class`` none, ``rate_domain`` jobs.dover.com
platform host shared by all tenants with sitemaps platform-level,
``extraction_state_mapping`` enriched at listing,
``description_languages`` per-tenant detect at build,
``description_stability`` ``updated_at`` + content hash,
``permission_basis`` public feed, robots snapshot on file, F
acknowledgement state per register at build time,
``coverage_claim_basis`` set-equality arithmetic).

Robots: the connector fails closed unless ``jobs.dover.com/robots.txt``
allows the ``/feed/`` routes (404 = no restrictions published). Dover
publishes no feed rate limit; ``ConnectorContext`` classifies 429 and
honours ``Retry-After``. All routes are GET; no POST surface exists
(W2-M8). A22 remains partial (W2-M6): sitemap XML goes through
``parse_xml_bounded`` (DTD entities rejected, post-parse tree bounds)
pending Track F's bounded-streaming disposition.

The two platform sitemaps are identical for every tenant, so they
are fetched once per process per TTL window through the shared
document cache (ERR-D-2026-044): one admission charge for the one
actual request, conditional revalidation on expiry, failures never
cached. The per-tenant feed is always fetched fresh, and a stale
sitemap can only reconcile incomplete against it (closes nothing).
Hosted production fit remains not measured.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded, parse_xml_bounded
from jobindex.connectors.sitemap_engine import SHARED_SITEMAP_CACHE, SharedDocumentCache
from jobindex.db.enums import TransportClass

PLATFORM = "dover"
_HOST = "jobs.dover.com"
_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_SLUG = re.compile(_SLUG_PATTERN)
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_BOARD = re.compile(
    rf"https://{_HOST}/(?P<token>{_SLUG_PATTERN})(?:/(?P<job_id>[0-9a-fA-F-]{{36}}))?/?"
)
_APP_BOARD = re.compile(rf"https://app\.dover\.com/jobs/(?P<token>{_SLUG_PATTERN})/?")
# Truncation signals: their appearance means the single-response contract
# changed and completeness must be re-verified before trusting the feed.
_TRUNCATION_KEYS = frozenset({"count", "next", "previous", "total", "has_more"})
_REMOTE = {"only": "remote", "yes": "hybrid", "no": "onsite"}


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported hosted board and job-post URLs."""
    match = _BOARD.fullmatch(url) or _APP_BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Dover board URL")
    token = match["token"]
    return Tenant(token, f"https://{_HOST}/{token}")


@dataclass(frozen=True, slots=True, kw_only=True)
class DoverPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _robots_allows(text: str, path: str) -> bool:
    """RFC 9309 longest-match evaluation for the ``*`` group.

    Mirrors the Taleo/Zoho evaluator: rules are collected under a
    ``User-agent: *`` group regardless of blank lines and the longest
    matching pattern decides (Allow wins ties).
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
        pattern = value
        matched = _robots_match(pattern, path)
        if matched is None:
            continue
        if matched > best_len or (matched == best_len and field == "allow"):
            best_len = matched
            allowed = field == "allow"
    return allowed


def _robots_match(pattern: str, path: str) -> int | None:
    """Return the matched pattern length, or None when it does not match."""
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    regex = "^" + re.escape(body).replace(r"\*", ".*") + ("$" if anchored else "")
    if re.match(regex, path):
        return len(pattern)
    return None


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _sitemap_locs(content: bytes) -> list[str]:
    root = parse_xml_bounded(content)
    if _local(root.tag) != "urlset":
        raise ConnectorParseError("Unexpected Dover sitemap root element")
    locs: list[str] = []
    for url_el in root:
        if _local(url_el.tag) != "url":
            raise ConnectorParseError("Unexpected Dover sitemap element")
        loc: str | None = None
        for child in url_el:
            if _local(child.tag) == "loc":
                loc = child.text.strip() if isinstance(child.text, str) else None
        if not loc:
            raise ConnectorParseError("Dover sitemap entry without loc")
        locs.append(loc)
    return locs


def _careers_slugs(content: bytes) -> set[str]:
    slugs: set[str] = set()
    for loc in _sitemap_locs(content):
        match = re.fullmatch(rf"https://{_HOST}/({_SLUG_PATTERN})", loc)
        if match:
            slugs.add(match.group(1))
    return slugs


def _jobs_ids(locs: list[str], slug: str) -> set[str]:
    ids: set[str] = set()
    prefix = f"https://{_HOST}/{slug}/"
    for loc in locs:
        if not loc.startswith(prefix):
            continue
        job_id = loc[len(prefix) :]
        if not _UUID.fullmatch(job_id):
            raise ConnectorParseError("Malformed Dover jobs_sitemap entry for tenant")
        ids.add(job_id.lower())
    return ids


def _str_field(job: dict[str, Any], name: str) -> str | None:
    value = job.get(name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError(f"Invalid Dover feed field {name}")
    return value


def _location_raw(job: dict[str, Any]) -> str | None:
    places: list[str] = []
    location = job.get("location")
    if location is not None:
        if not isinstance(location, dict):
            raise ConnectorParseError("Invalid Dover feed location")
        name = _str_field(location, "name")
        if name:
            places.append(name)
    offices = job.get("offices")
    if offices is not None:
        if not isinstance(offices, list):
            raise ConnectorParseError("Invalid Dover feed offices")
        for office in offices:
            if isinstance(office, str):
                places.append(office)
            elif isinstance(office, dict):
                name = _str_field(office, "name")
                if name:
                    places.append(name)
            else:
                raise ConnectorParseError("Invalid Dover feed office entry")
    return "; ".join(dict.fromkeys(places)) or None


def _canonical_url(job: dict[str, Any], external_id: str) -> tuple[str, str]:
    """Return (canonical URL, display slug) for one feed job.

    The display slug may differ from the feed slug (measured live);
    the job UUID in the path must equal the feed ``id``.
    """
    absolute = _str_field(job, "absolute_url")
    if not absolute:
        raise ConnectorParseError("Dover feed job without absolute_url")
    try:
        parts = urlsplit(absolute)
        port = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Dover absolute_url") from exc
    match = re.fullmatch(rf"/({_SLUG_PATTERN})/([0-9a-fA-F-]{{36}})", parts.path)
    if (
        parts.scheme != "https"
        or parts.hostname != _HOST
        or port not in (None, 443)
        or parts.username is not None
        or parts.fragment
        or "\\" in absolute
        or any(ord(c) <= 32 or ord(c) == 127 for c in absolute)
        or not match
        or match.group(2).lower() != external_id
    ):
        raise ConnectorParseError("Unexpected Dover absolute_url")
    if parts.query and not re.fullmatch(r"rs=[0-9]+", parts.query):
        raise ConnectorParseError("Unexpected Dover absolute_url query")
    display_slug = match.group(1)
    return f"https://{_HOST}/{display_slug}/{external_id}", display_slug


class DoverConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(
        self,
        context: ConnectorContext,
        sitemap_cache: SharedDocumentCache | None = None,
    ):
        self.context = context
        self._robots_checked = False
        # Platform sitemaps are identical for every Dover tenant:
        # one fetch per process per TTL window serves all tenants
        # (ERR-D-2026-044). Admission is charged once, for the one
        # actual request; the per-tenant feed is always fresh.
        self._sitemap_cache = sitemap_cache if sitemap_cache is not None else SHARED_SITEMAP_CACHE

    def _slug(self, tenant: Tenant) -> str:
        match = _BOARD.fullmatch(tenant.entry_url)
        config = self.context.config
        if (
            not match
            or config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or match["token"] != tenant.tenant_key
        ):
            raise ValueError("Dover source and board do not match")
        return match["token"]

    async def _robots_gate(self) -> None:
        """Fail closed unless robots allows the feed routes."""
        if self._robots_checked:
            return
        try:
            response = await self.context.get(
                f"https://{_HOST}/robots.txt",
                operation="dover.robots",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                self._robots_checked = True
                return  # No robots restrictions are published.
            raise ConnectorParseError("Dover robots state unreadable: routes fail closed") from exc
        if response.status_code != 200:
            raise ConnectorParseError("Dover robots state unreadable: routes fail closed")
        text = response.content.decode("utf-8", errors="replace")
        for path in ("/feed/v1/boards/x/jobs", "/feed/careers_sitemap", "/feed/jobs_sitemap"):
            if not _robots_allows(text, path):
                raise ConnectorParseError(f"Dover route {path} is robots-disallowed")
        self._robots_checked = True

    async def _get(self, url: str, operation: str) -> httpx.Response:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        return response

    def _posting(self, job: Any, slug: str) -> DoverPosting:
        if not isinstance(job, dict):
            raise ConnectorParseError("Invalid Dover feed job entry")
        job_id = _str_field(job, "id")
        title = _str_field(job, "title")
        content = _str_field(job, "content")
        if not job_id or not _UUID.fullmatch(job_id) or not title or content is None:
            raise ConnectorParseError("Invalid Dover feed job ID, title or content")
        external_id = job_id.lower()
        remote_value = _str_field(job, "remote")
        if remote_value is None:
            remote_raw = None
        elif remote_value in _REMOTE:
            remote_raw = _REMOTE[remote_value]
        else:
            raise ConnectorParseError("Unmapped Dover remote value: explicit mapping required")
        url, display_slug = _canonical_url(job, external_id)
        raw: dict[str, object] = {}
        for name in (
            "id",
            "internal_job_id",
            "requisition_id",
            "title",
            "company_name",
            "absolute_url",
            "remote",
            "first_published",
            "updated_at",
        ):
            value = _str_field(job, name)
            if value is not None:
                raw[name] = value
        raw["location"] = job.get("location")
        raw["offices"] = job.get("offices")
        raw["display_slug"] = display_slug
        return DoverPosting(
            external_id=external_id,
            title=title,
            source_url=url,
            apply_urls=(url,),
            description_html=content,
            location_raw=_location_raw(job),
            salary_raw=None,
            posted_at_raw=_str_field(job, "first_published"),
            raw=raw,
            company_raw=_str_field(job, "company_name") or slug,
            employment_type_raw=None,
            remote_raw=remote_raw,
            updated_at_raw=_str_field(job, "updated_at"),
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )

    def _parse_feed(self, content: bytes, slug: str) -> tuple[DoverPosting, ...]:
        data = parse_json_bounded(content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Unexpected Dover feed root")
        if _TRUNCATION_KEYS.intersection(data):
            raise ConnectorParseError(
                "Dover feed truncation signal present: completeness re-verification required"
            )
        jobs = data.get("jobs")
        if not isinstance(jobs, list):
            raise ConnectorParseError("Dover feed without jobs array")
        postings: dict[str, DoverPosting] = {}
        display_slugs: set[str] = set()
        for job in jobs:
            posting = self._posting(job, slug)
            display_slugs.add(str(posting.raw["display_slug"]))
            previous = postings.setdefault(posting.external_id, posting)
            if previous.raw != posting.raw or previous.description_html != posting.description_html:
                raise ConnectorParseError("Conflicting duplicate Dover feed job")
        if len(display_slugs) > 1:
            raise ConnectorParseError("Dover feed mixes display slugs")
        return tuple(postings.values())

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._slug(tenant)
        if cursor is not None:
            raise ValueError("Dover feed listings have no cursor")
        await self._robots_gate()
        careers_slugs = await self._sitemap_cache.get_parsed(
            self.context,
            f"https://{_HOST}/feed/careers_sitemap",
            operation="dover.careers",
            parse=_careers_slugs,
        )
        if slug not in careers_slugs:
            raise ConnectorParseError("Dover slug absent from careers_sitemap: invalid tenant")
        jobs_locs = await self._sitemap_cache.get_parsed(
            self.context,
            f"https://{_HOST}/feed/jobs_sitemap",
            operation="dover.sitemap",
            parse=_sitemap_locs,
        )
        sitemap_ids = _jobs_ids(jobs_locs, slug)
        feed = await self._get(f"https://{_HOST}/feed/v1/boards/{slug}/jobs", "dover.list")
        postings = self._parse_feed(feed.content, slug)
        feed_ids = {posting.external_id for posting in postings}
        # Set-equality proof encoded for ingestion reconciliation: exact
        # equality reconciles; any mismatch (either direction, including
        # equal counts with different identities) exceeds the discovered
        # count, so the run upserts but closes nothing.
        total_expected = len(feed_ids | sitemap_ids) + len(feed_ids - sitemap_ids)
        return ListingPage(
            postings,
            is_last=True,
            total_expected=total_expected,
            http_status=feed.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> DoverPosting:
        slug = self._slug(tenant)
        if (
            not isinstance(posting, DoverPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _UUID.fullmatch(posting.external_id)
        ):
            raise ValueError("Dover detail requires a post belonging to this source")
        return posting  # the feed already carries full descriptions
