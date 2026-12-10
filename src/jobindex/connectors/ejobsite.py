"""Public eJobSite search API on self-hosted board instances.

Protocol evidence (verified 2026-12-07, discovery batch 7): eJobSite
boards expose a documented, unauthenticated search endpoint
``POST https://{board}/app/search/`` (form fields ``act=search``,
``start_index``) answering XML with ``<status>success</status>``,
``<total>``, ``<start>``, ``<end>`` and one ``<job>`` per posting
including the full description (verified live on the vendor demo
tenant ``ejobsitesoftware.com/jobboard_demo``: total 18, start 1,
end 18 for ``start_index=0``). The POST is a pure query — the vendor
documentation lists search with no auth and no state change — so it
is sent through ``ConnectorContext`` with ``post_read_only=True``
(read-only semantics verified per the WS-F POST-path policy: spec
evidence plus the bounded live probe). No credentials are ever sent;
the auth-gated endpoints (apply_job, logins) are out of scope and
application submission is never performed.

Self-hosted variance probe: the first search response must be XML
with root ``<jobs>`` and ``<status>success</status>``; a 404 means
the board base is wrong (not an eJobSite tenant), and a 200 non-XML
or non-success response is a parse failure — neither is an empty
board. Completeness is FULL only when the paging loop terminates
with collected distinct job IDs equal to ``<total>`` and a final
probe at ``start_index=end`` returns zero new IDs; any mismatch,
total change, or premature empty page is incomplete and closes
nothing. A board with ``<total>0</total>`` and no jobs is a valid
complete empty listing.

Terminating-window shape (measured live 2026-12-08, D8 Packet 4,
defect D8-E1): the live empty terminating window omits ``<start>``
and ``<end>`` entirely (173-byte response: status + total only).
An empty window with absent start/end is accepted as an empty
window when status is success and ``<total>`` is valid; the loop
treats it as terminating-probe-satisfied only when
``total == len(collected)`` and keeps the premature-empty error
otherwise. FULL-capable status requires this proof on a real board
(D08-02); demo-only evidence caps at DOCUMENTED.

Field honesty: the search payload carries no employment type, no
remote marker, and no updated-at, so those stay null. ``salary`` is
a bare value with no currency or period evidence, so it is kept as
verbatim ``salary_raw`` text only. ``apply_urls`` and ``source_url``
are the job page ``<url>``; the tokenized ``<apply_url>`` is never
persisted. ``inserted`` is kept verbatim as ``posted_at_raw`` (demo
data carries placeholder 1999 timestamps; date sanity is a
normalization concern, recorded in the evidence pack).

Tenant key is the board host; the entry URL preserves an optional
single-segment path prefix (the demo's ``/jobboard_demo``).
Per-instance robots.txt is checked by the coordinator at live
verification.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import (
    ConnectorContext,
    ConnectorParseError,
)
from jobindex.connectors.parsing import parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "ejobsitesoftwarecom"
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")
_PREFIX = r"(?!(?:app|mobile)(?:/|$))[a-z0-9][a-z0-9\-_]*"
_SLUG = r"(?:[A-Za-z0-9\-_]|%[0-9A-Fa-f]{2})+"
_PATH = re.compile(
    rf"(?:/(?P<prefix>{_PREFIX}))?"
    rf"(?:/|/app/?|/app/search/?|/mobile/[1-9][0-9]*/{_SLUG}\.html)?"
)
_MAX_PAGES = 1000
_RAW_FIELDS = (
    "jobID",
    "title",
    "company",
    "reference",
    "country",
    "state",
    "location",
    "salary",
    "industry",
    "description",
    "experience",
    "inserted",
    "expired",
    "featured",
    "url",
)


def _valid_host(host: str) -> bool:
    if len(host) > 253 or not _HOST.fullmatch(host):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False  # IP literals (private or public) are not board hosts


def discover_board(url: str) -> Tenant:
    """Canonical identity for an eJobSite board, app, or job URL."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported eJobSite board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported eJobSite board URL") from exc
    host = parts.hostname or ""
    match = _PATH.fullmatch(parts.path)
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or not _valid_host(host)
        or not match
    ):
        raise ValueError("Unsupported eJobSite board URL")
    prefix = match.group("prefix")
    entry = f"https://{host}/{prefix}/app/" if prefix else f"https://{host}/app/"
    return Tenant(host, entry)


@dataclass(frozen=True, slots=True, kw_only=True)
class EJobSitePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _localname(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _fields(element: Any) -> dict[str, str]:
    """First text per child element name (the payload repeats <industry>)."""
    found: dict[str, str] = {}
    for child in element:
        name = _localname(child.tag)
        if name and name not in found:
            found[name] = (child.text or "").strip()
    return found


def _int_field(fields: dict[str, str], name: str) -> int:
    raw = fields.get(name)
    if raw is None or not raw.isdigit():
        raise ConnectorParseError(f"Invalid eJobSite {name}")
    return int(raw)


class EJobSiteConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _base(self, tenant: Tenant) -> tuple[str, str]:
        canonical = discover_board(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or canonical != tenant
        ):
            raise ValueError("eJobSite source and board do not match")
        return tenant.tenant_key, tenant.entry_url

    def _posting(self, fields: dict[str, str], host: str) -> EJobSitePosting:
        job_id = fields.get("jobID", "")
        if not job_id.isdigit() or int(job_id) <= 0:
            raise ConnectorParseError("Invalid eJobSite jobID")
        title = fields.get("title", "")
        if not title:
            raise ConnectorParseError("Missing eJobSite title")
        url = fields.get("url", "")
        try:
            parts = urlsplit(url)
            _ = parts.port
        except ValueError as exc:
            raise ConnectorParseError("Invalid eJobSite job URL") from exc
        if (
            parts.scheme != "https"
            or parts.hostname != host
            or parts.username is not None
            or "\\" in url
            or any(ord(c) <= 32 or ord(c) == 127 for c in url)
        ):
            raise ConnectorParseError("Invalid eJobSite job URL")
        places: list[str] = []
        for name in ("location", "state", "country"):
            value = fields.get(name, "")
            if value and value not in places:
                places.append(value)
        raw: dict[str, object] = {name: fields[name] for name in _RAW_FIELDS if name in fields}
        return EJobSitePosting(
            external_id=job_id,
            title=title,
            source_url=url,
            apply_urls=(url,),
            description_html=fields.get("description", ""),
            location_raw=", ".join(places) or None,
            salary_raw=fields.get("salary") or None,
            posted_at_raw=fields.get("inserted") or None,
            company_raw=fields.get("company") or None,
            raw=raw,
            tenant_key=host,
            source_id=self.context.config.source_id,
        )

    async def _search_page(
        self, base: str, start_index: int
    ) -> tuple[int, int, int, list[dict[str, str]], int]:
        # POST 429/5xx retry through the shared context policy
        # (post_read_only=True: documented no-auth pure query).
        response = await self.context.post(
            f"{base}search/",
            data={"act": "search", "start_index": str(start_index)},
            operation="ejobsite.list",
            post_read_only=True,
        )
        if response.status_code != 200:
            response.raise_for_status()
        root = parse_xml_bounded(response.content)
        if _localname(root.tag) != "jobs":
            raise ConnectorParseError("eJobSite search response is not a jobs document")
        head = _fields(root)
        if head.get("status") != "success":
            raise ConnectorParseError("eJobSite search did not report success")
        total = _int_field(head, "total")
        jobs = [_fields(child) for child in root if _localname(child.tag) == "job"]
        if not jobs and "start" not in head and "end" not in head:
            # Live terminating window (D8-E1, measured 2026-12-08): the
            # server omits <start>/<end> on an empty window. Accept it
            # as an empty window (sentinel 0/0); <total> stays required.
            return total, 0, 0, jobs, response.status_code
        start = _int_field(head, "start")
        end = _int_field(head, "end")
        if jobs and not (1 <= start <= end and len(jobs) == end - start + 1):
            raise ConnectorParseError("eJobSite paging window does not match its jobs")
        return total, start, end, jobs, response.status_code

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        host, base = self._base(tenant)
        if cursor is not None:
            raise ValueError("eJobSite board listings have no cursor")
        collected: dict[str, EJobSitePosting] = {}
        total: int | None = None
        start_index = 0
        http_status: int | None = None
        for _ in range(_MAX_PAGES):
            page_total, _start, end, jobs, http_status = await self._search_page(base, start_index)
            if total is None:
                total = page_total
            elif page_total != total:
                raise ConnectorParseError("eJobSite total changed mid-pagination")
            new_ids = 0
            for fields in jobs:
                posting = self._posting(fields, host)
                if posting.external_id not in collected:
                    collected[posting.external_id] = posting
                    new_ids += 1
            if len(collected) > total:
                raise ConnectorParseError("eJobSite collected more jobs than the total")
            if not jobs:
                if total == len(collected):
                    break  # terminating probe satisfied (incl. total=0 boards)
                raise ConnectorParseError(
                    "eJobSite returned an empty page before the total was collected"
                )
            if end >= total:
                if new_ids == 0:
                    break  # terminating probe at start=end returned zero new ids
                start_index = end  # probe once more at start=end
                continue
            if end <= start_index:
                raise ConnectorParseError("eJobSite paging window did not advance")
            start_index = end
        else:
            raise ConnectorParseError("eJobSite pagination exceeds bound")
        assert total is not None
        if len(collected) != total:
            raise ConnectorParseError("eJobSite collected count does not equal the total")
        return ListingPage(
            tuple(collected.values()),
            is_last=True,
            total_expected=total,
            http_status=http_status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> EJobSitePosting:
        host, _base = self._base(tenant)
        if (
            not isinstance(posting, EJobSitePosting)
            or posting.tenant_key != host
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
        ):
            raise ValueError("eJobSite detail requires a post belonging to this source")
        # The search response already carries the full description and
        # there is no dedicated public detail endpoint.
        return posting
