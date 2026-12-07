"""Public Pinpoint job postings JSON feed. Network access is restricted to the tenant host.

Protocol evidence (verified 2026-12-07 against Pinpoint's developer docs,
https://developers.pinpointhq.com/docs/jobs-json-endpoint, and a live
unauthenticated capture of https://workwithus.pinpointhq.com/postings.json):

- ``GET https://{company}.pinpointhq.com/postings.json`` returns every
  posting on the tenant's career site in one response:
  ``{"data": [posting, ...]}``. There is no pagination and no auth; the
  feed is fetched client-side by career sites. That single-response
  enumeration is the completeness proof for ``Completeness.FULL``.
- Each posting carries ``id`` (string), ``title``, ``url``/``path``
  (``/{locale}/postings/{uuid}``), HTML sections (``description``,
  ``key_responsibilities``, ``skills_knowledge_expertise``, ``benefits``
  plus ``*_header`` labels), ``employment_type``/``employment_type_text``,
  ``workplace_type``/``workplace_type_text``, ``compensation*`` (fields
  are null unless ``compensation_visible`` is true), ``deadline_at``,
  ``job`` (``id``, ``requisition_id``, ``department``) and ``location``
  (``id``, ``name``, ``city``, ``province``, ``postal_code``,
  ``street_address``). The feed has no posted/created date and no
  separate apply URL; the posting page is where candidates apply.
- ``external_id`` prefers the UUID in the posting URL, which stays with
  the posting; the numeric ``id`` is kept verbatim in ``raw``. Legacy
  ``/jobs/{id}`` URLs fall back to ``id``.
- The live payload carries no total. If a payload ever carries
  ``meta.total`` or a top-level ``total``, it is reconciled against the
  parsed postings before the listing is returned.
- The JSON feed has no posted date (spec §5): ``posted_at`` comes from
  ``GET https://{company}.pinpointhq.com/jobs.rss``, joined on
  ``job.id`` (RSS item link ``/jobs/{id}``, guid as fallback). RSS is
  fetched after the JSON listing reconciles; any RSS failure (HTTP,
  malformed or hostile XML) degrades dates to null and never affects
  listing completeness (spec §4). RSS XML is parsed XXE-safe, like
  Personio: entities unresolved, no network, no DTD loading, and
  documents declaring entities are rejected.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import UTC
from email.utils import parsedate_to_datetime
from html import escape
from typing import Any
from urllib.parse import urlsplit

from lxml import etree, html

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import AccessRestricted, ConnectorContext, ConnectorParseError
from jobindex.db.enums import TransportClass

PLATFORM = "pinpoint"
_HOST_SUFFIX = ".pinpointhq.com"
_SUBDOMAIN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_LOCALE = r"[a-z]{2}(?:-[A-Za-z]{2})?"
_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_BOARD = re.compile(
    rf"https://(?P<sub>{_SUBDOMAIN})\.pinpointhq\.com"
    rf"(?:/(?:{_LOCALE}/)?(?:postings\.json|postings/{_UUID}|jobs/[0-9]+))?/?"
)
_RESERVED_SUBDOMAINS = frozenset({
    "api", "app", "assets", "blog", "cdn", "developers", "help", "mail",
    "static", "status", "support", "www",
})
_POSTING_UUID = re.compile(rf"/postings/({_UUID})(?:/|$)")
_RSS_JOB = re.compile(r"/jobs/(\d+)(?:/|$|\?)")


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported Pinpoint career-site and posting URLs."""
    match = _BOARD.fullmatch(url)
    if not match or match["sub"] in _RESERVED_SUBDOMAINS:
        raise ValueError("Unsupported Pinpoint board URL")
    subdomain = match["sub"]
    return Tenant(subdomain, f"https://{subdomain}{_HOST_SUFFIX}")


@dataclass(frozen=True, slots=True, kw_only=True)
class PinpointPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str
    department_name: str | None = None
    requisition_id: str | None = None


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Pinpoint text field")
    return value.strip() or None


def _section_lines(content: str | None) -> list[str]:
    if not content:
        return []
    # Tenant HTML is untrusted: emit inert text lines only, like Greenhouse.
    try:
        tree = html.fragment_fromstring(content, create_parent="div")
    except (etree.ParserError, ValueError) as exc:
        raise ConnectorParseError("Invalid Pinpoint description HTML") from exc
    for el in tree.xpath(".//script|.//style|.//template"):
        el.drop_tree()
    for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "tr"):
        el.tail = "\n" + (el.tail or "")
    return [line.strip() for line in etree.tostring(
        tree, method="text", encoding="unicode"
    ).splitlines() if line.strip()]


def _description(fields: dict[str, Any]) -> str:
    lines: list[str] = []
    for header_key, body_key in (
        (None, "description"),
        ("key_responsibilities_header", "key_responsibilities"),
        ("skills_knowledge_expertise_header", "skills_knowledge_expertise"),
        ("benefits_header", "benefits"),
    ):
        body = _section_lines(_text(fields.get(body_key)))
        if not body:
            continue
        header = _text(fields.get(header_key)) if header_key else None
        if header:
            lines.append(header)
        lines.extend(body)
    return "<br>".join(escape(line) for line in lines)


def _posting_url(value: object, subdomain: str) -> str:
    url = _text(value)
    if not url:
        raise ConnectorParseError("Missing Pinpoint posting URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Pinpoint posting URL") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != f"{subdomain}{_HOST_SUFFIX}"
        or parts.username is not None
        or port is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Pinpoint posting URL is not on the tenant host")
    return url


def _location_raw(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ConnectorParseError("Invalid Pinpoint location")
    parts: list[str] = []
    for key in ("city", "province", "country", "name"):
        part = _text(value.get(key))
        if part and part not in parts:
            parts.append(part)
    return ", ".join(parts) or None


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _rss_date(value: str | None) -> str | None:
    """RFC-822 ``pubDate`` -> UTC ISO; unparseable dates degrade to None."""
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        # RFC-822 "-0000" (unknown zone): treat as UTC rather than dropping.
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_rss(content: bytes) -> dict[str, str]:
    """RSS items -> {job_id: posted_at}; raises on malformed/hostile XML."""
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, recover=False
    )
    try:
        root = etree.fromstring(content, parser)
    except etree.XMLSyntaxError as exc:
        raise ConnectorParseError("Malformed Pinpoint RSS feed") from exc
    docinfo = root.getroottree().docinfo
    # getattr: the lxml stubs lag the runtime DocInfo/DTD attributes.
    dtd = getattr(docinfo, "internalDTD", None)
    entities_fn = getattr(dtd, "entities", None) if dtd is not None else None
    if (
        getattr(docinfo, "system_url", None)
        or getattr(docinfo, "public_id", None)
        or (entities_fn is not None and list(entities_fn()))
        or "<!ENTITY" in (getattr(docinfo, "doctype", "") or "").upper()
    ):
        raise ConnectorParseError("Pinpoint RSS feed with DTD entities rejected")
    dates: dict[str, str] = {}
    for item in root.iter():
        if _local(item.tag) != "item":
            continue
        fields = {
            _local(child.tag): (child.text or "").strip()
            for child in item
            if isinstance(child.tag, str)
        }
        job_id = None
        for key in ("link", "guid"):
            match = _RSS_JOB.search(fields.get(key, ""))
            if match:
                job_id = match.group(1)
                break
        if job_id is None and fields.get("guid", "").isdigit():
            job_id = fields["guid"]
        posted = _rss_date(fields.get("pubDate"))
        if job_id and posted and job_id not in dates:
            dates[job_id] = posted
    return dates


def _job_id(raw: dict[str, object]) -> str | None:
    job = raw.get("job")
    if not isinstance(job, dict):
        return None
    value = job.get("id")
    if type(value) is int and value > 0:
        return str(value)
    if isinstance(value, str) and value.strip().isdigit():
        return value.strip()
    return None


def _job_fields(fields: dict[str, Any]) -> tuple[str | None, str | None]:
    job = fields.get("job")
    if job is not None and not isinstance(job, dict):
        raise ConnectorParseError("Invalid Pinpoint job object")
    department = (job or {}).get("department", fields.get("department"))
    if department is not None and not isinstance(department, dict):
        raise ConnectorParseError("Invalid Pinpoint department")
    department_name = _text((department or {}).get("name"))
    requisition_id = _text((job or {}).get("requisition_id")) or _text(
        fields.get("requisition_id")
    )
    return department_name, requisition_id


class PinpointConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _subdomain(self, tenant: Tenant) -> str:
        subdomain = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or subdomain != tenant.tenant_key
        ):
            raise ValueError("Pinpoint source and board do not match")
        return subdomain

    async def _read(self, url: str, operation: str) -> tuple[dict[str, Any], int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected a Pinpoint JSON object")
        if self.context.config.detect_access_challenges and "data" not in data:
            restriction = " ".join(str(data.get(k, ""))[:512].casefold()
                                   for k in ("error", "message", "status", "challenge", "code"))
            if data.get("captcha_required") or any(marker in restriction for marker in (
                "captcha", "access denied", "access_denied", "forbidden", "unauthorized",
                "authentication required", "login required",
            )):
                raise AccessRestricted("Public board access restricted")
        return data, response.status_code

    def _posting(self, data: dict[str, Any], subdomain: str) -> PinpointPosting:
        raw_id = data.get("id")
        if type(raw_id) is int and raw_id > 0:
            posting_id = str(raw_id)
        elif isinstance(raw_id, str) and raw_id.strip():
            posting_id = raw_id.strip()
        else:
            raise ConnectorParseError("Invalid Pinpoint posting ID")
        title = _text(data.get("title"))
        if not title:
            raise ConnectorParseError("Invalid Pinpoint posting title")
        url = _posting_url(data.get("url"), subdomain)
        uuid_match = _POSTING_UUID.search(urlsplit(url).path)
        external_id = uuid_match.group(1).lower() if uuid_match else posting_id
        visible = data.get("compensation_visible")
        if visible is not None and not isinstance(visible, bool):
            raise ConnectorParseError("Invalid Pinpoint compensation visibility")
        department_name, requisition_id = _job_fields(data)
        return PinpointPosting(
            external_id=external_id,
            title=title,
            source_url=url,
            apply_urls=(url,),
            description_html=_description(data),
            location_raw=_location_raw(data.get("location")),
            salary_raw=_text(data.get("compensation")) if visible is True else None,
            posted_at_raw=_text(data.get("created_at")) or _text(data.get("published_at")),
            employment_type_raw=(
                _text(data.get("employment_type")) or _text(data.get("employment_type_text"))
            ),
            remote_raw=(
                _text(data.get("workplace_type")) or _text(data.get("workplace_type_text"))
            ),
            department_name=department_name,
            requisition_id=requisition_id,
            raw=data,
            tenant_key=subdomain,
            source_id=self.context.config.source_id,
        )

    @staticmethod
    def _payload_total(data: dict[str, Any]) -> int | None:
        meta = data.get("meta")
        if isinstance(meta, dict) and "total" in meta:
            if type(meta["total"]) is not int or meta["total"] < 0:
                raise ConnectorParseError("Invalid Pinpoint listing total")
            return int(meta["total"])
        if "total" in data:
            if type(data["total"]) is not int or data["total"] < 0:
                raise ConnectorParseError("Invalid Pinpoint listing total")
            return int(data["total"])
        return None

    async def _rss_dates(self, subdomain: str) -> dict[str, str]:
        """Posting dates from ``jobs.rss``; any failure degrades to no dates."""
        try:
            response = await self.context.get(
                f"https://{subdomain}{_HOST_SUFFIX}/jobs.rss",
                operation="pinpoint.rss",
                public_read=True,
            )
            response.raise_for_status()
            return _parse_rss(response.content)
        except Exception:
            # RSS state never affects listing completeness (spec §4):
            # transport, HTTP and XML failures all leave dates null.
            return {}

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        subdomain = self._subdomain(tenant)
        if cursor is not None:
            raise ValueError("Pinpoint postings feed has no cursor")
        data, status = await self._read(
            f"https://{subdomain}{_HOST_SUFFIX}/postings.json", "pinpoint.list"
        )
        items = data.get("data")
        if not isinstance(items, list):
            raise ConnectorParseError("Missing Pinpoint postings list")
        posts: dict[str, PinpointPosting] = {}
        for item in items:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid Pinpoint posting")
            posting = self._posting(item, subdomain)
            previous = posts.setdefault(posting.external_id, posting)
            if previous.raw != posting.raw:
                raise ConnectorParseError("Conflicting duplicate Pinpoint posting")
        total = self._payload_total(data)
        if total is not None and total != len(posts):
            raise ConnectorParseError("Pinpoint listing total does not reconcile")
        dates = await self._rss_dates(subdomain)
        if dates:
            joined: dict[str, PinpointPosting] = {}
            for external_id, posting in posts.items():
                key = _job_id(posting.raw) or (
                    external_id if external_id.isdigit() else None
                )
                if posting.posted_at_raw is None and key in dates:
                    posting = replace(posting, posted_at_raw=dates[key])
                joined[external_id] = posting
            posts = joined
        return ListingPage(
            tuple(posts.values()),
            is_last=True,
            total_expected=total if total is not None else len(posts),
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> PinpointPosting:
        subdomain = self._subdomain(tenant)
        if (
            not isinstance(posting, PinpointPosting)
            or posting.tenant_key != subdomain
            or posting.source_id != self.context.config.source_id
        ):
            raise ValueError("Pinpoint detail requires a posting belonging to this source")
        # The feed already carries the full description sections; there is
        # no documented per-posting JSON endpoint. Re-list only when the
        # listing copy had no description to refresh.
        if posting.description_html:
            return posting
        page = await self.list_page(tenant)
        for fresh in page.postings:
            if fresh.external_id == posting.external_id:
                assert isinstance(fresh, PinpointPosting)
                return fresh
        raise ConnectorParseError("Pinpoint posting is no longer listed")
