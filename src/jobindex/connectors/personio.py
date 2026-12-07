"""Public Personio XML job feed. Network access is restricted to the tenant's Personio job host.

Protocol evidence (verified 2026-12-07): Personio documents a public,
unauthenticated XML feed of a company's published positions at
``GET https://{company}.jobs.personio.com/xml`` (the ``.de`` host serves the
same board; the tenant's own domain is preserved). The feed must be enabled
per company (Settings > Recruiting > Career page); a nonexistent company or
a disabled feed answers HTTP 404 with an HTML page, never an empty feed.
The response is one ``<workzag-jobs>`` document with one ``<position>`` per
published job and no pagination (300 positions observed in one response),
so completeness is FULL with ``total_expected`` set to the number of
distinct positions parsed. A board with no published jobs answers HTTP 200
with an empty ``<workzag-jobs>`` — a valid complete listing.

Transport is ``BOARD_API``: the feed is a board-level public API (one GET
enumerates the board), but its payload is XML, so ``API_JSON`` would
misdescribe it; nothing is scraped from HTML or rendered headlessly.

Language: the bare ``/xml`` URL returns the board's default-language feed
and is the completeness authority. Language variants (``?language=en``)
share the same position ids but carry per-language description text — a
board whose default language has no description text returns empty
``jobDescriptions`` in the bare feed while the English variant carries the
text (verified live). ``list_page`` therefore reads the bare feed, and
``fetch_detail`` enriches a posting whose listing description is empty
from the English variant; absence there is not closure evidence and the
listing posting is returned unchanged.

Live-shape notes (public boards read 2026-12-07): each position carries
``id``, ``subcompany`` (legal entity, sometimes suffixed with an internal
code such as ``- 9698``), ``office``, ``additionalOffices`` (extra places,
including ``Remote``/``Hybrid`` markers — there is no remote flag),
``department``, ``recruitingCategory``, ``name``, ``jobDescriptions``
(sections of ``name`` + CDATA HTML ``value``), ``employmentType``
(``permanent``/``intern``/``trainee``/``freelance``), ``seniority``,
``schedule`` (``full-time``/``part-time``/``full-or-part-time``),
``yearsOfExperience``, ``keywords``, ``occupation``,
``occupationCategory``, ``createdAt`` (ISO-8601 with offset) and
``applyUrl``. ``jobDescriptionCombined`` duplicates the sections as one
HTML blob and is excluded from ``raw``. ``salaryInformation``
(``min``/``max``/``currencySymbol``/``currencyCode``/``type``) appears
when the employer fills it in; it is composed into ``salary_raw`` only
with currency evidence. There is no updated-at field. The feed carries no
job link besides ``applyUrl`` (the tenant's ``/job/{id}`` page, which
hosts the application form; ``/job/{id}/apply`` is the direct form):
``source_url`` is built as ``https://{host}/job/{id}`` and a present
``applyUrl`` must name that page or its ``/apply`` form on the tenant
host, otherwise the listing is rejected. Posting and apply URLs never
leave ``{slug}.jobs.personio.com`` / ``{slug}.jobs.personio.de``.

No authentication is required and Personio publishes no rate limit for
the XML feed (the 429 handling in ``ConnectorContext`` covers throttling;
the Recruiting API's application limits are a different surface). The XML
is parsed with external entities and network access disabled, and DTD
entity declarations are rejected outright.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from html import escape
from urllib.parse import urlsplit

from lxml import etree, html

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.db.enums import TransportClass

PLATFORM = "personio"
_SLUG_PATTERN = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_BOARD = re.compile(
    rf"https://(?P<token>{_SLUG_PATTERN})\.jobs\.personio\.(?P<tld>com|de)"
    r"(?:/job/[1-9][0-9]*(?:/apply)?|/xml)?/?"
)
_ID = re.compile(r"[0-9]+")
_SCALARS = frozenset(
    {
        "id",
        "subcompany",
        "office",
        "department",
        "recruitingCategory",
        "name",
        "employmentType",
        "seniority",
        "schedule",
        "yearsOfExperience",
        "keywords",
        "occupation",
        "occupationCategory",
        "createdAt",
        "applyUrl",
    }
)
# employmentType values that already decide the normalized type; for the
# rest (permanent/trainee) the schedule carries the full/part-time signal.
_DECIDING_TYPES = frozenset({"intern", "freelance"})


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported hosted board and job-post URLs."""
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Personio board URL")
    token = match["token"]
    return Tenant(token, f"https://{token}.jobs.personio.{match['tld']}")


@dataclass(frozen=True, slots=True, kw_only=True)
class PersonioPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _local(tag: object) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _text_of(element: etree._Element) -> str | None:
    return "".join(t for t in element.itertext() if isinstance(t, str)).strip() or None


def _inner_html(element: etree._Element) -> str:
    parts = [element.text or ""]
    parts.extend(etree.tostring(child, encoding="unicode") for child in element)
    return "".join(parts)


def _value_lines(value: str) -> list[str]:
    if not value.strip():
        return []
    try:
        tree = html.fragment_fromstring(value, create_parent="div")
    except etree.ParserError:
        return value.splitlines()
    for el in tree.xpath(".//script|.//style|.//template"):
        el.drop_tree()
    for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "tr"):
        el.tail = "\n" + (el.tail or "")
    return etree.tostring(tree, method="text", encoding="unicode").splitlines()


def _description(sections: list[dict[str, str | None]]) -> str:
    # Emit inert HTML containing only escaped text and breaks (as Greenhouse).
    lines: list[str] = []
    for section in sections:
        if heading := section.get("name"):
            lines.append(heading)
        lines.extend(_value_lines(section.get("value") or ""))
    return "<br>".join(escape(line.strip()) for line in lines if line.strip())


def _amount(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        Decimal(value)
    except InvalidOperation:
        return None
    return value


def _salary_raw(info: dict[str, str | None] | None) -> str | None:
    if not info:
        return None
    code = info.get("currencyCode") or ""
    currency = code.upper() if re.fullmatch(r"[A-Za-z]{3}", code) else info.get("currencySymbol")
    low, high = _amount(info.get("min")), _amount(info.get("max"))
    if not currency or (low is None and high is None):
        return None  # amounts without currency evidence cannot persist
    kind = (info.get("type") or "").strip().casefold()
    period = kind if kind in {"yearly", "monthly", "weekly", "daily", "hourly"} else ""
    if low is not None and high is not None:
        text = f"{currency} {low} - {high}"
    elif low is not None:
        text = f"from {currency} {low}"
    else:
        text = f"up to {currency} {high}"
    return f"{text} {period}".strip()


def _employment_type_raw(employment_type: str | None, schedule: str | None) -> str | None:
    if employment_type and employment_type.casefold() in _DECIDING_TYPES:
        return employment_type
    return schedule or employment_type


def _apply_urls(apply_text: str | None, host: str, external_id: str) -> tuple[str, ...]:
    source_url = f"https://{host}/job/{external_id}"
    if apply_text is None:
        return (f"{source_url}/apply",)
    try:
        parts = urlsplit(apply_text)
        port = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Personio applyUrl") from exc
    path = parts.path.rstrip("/")
    if (
        parts.scheme != "https"
        or parts.hostname != host
        or port not in (None, 443)
        or parts.username is not None
        or parts.fragment
        or "\\" in apply_text
        or any(ord(c) <= 32 or ord(c) == 127 for c in apply_text)
        or path not in {f"/job/{external_id}", f"/job/{external_id}/apply"}
    ):
        raise ConnectorParseError("Unexpected Personio applyUrl")
    return (f"https://{host}{path}",)


class PersonioConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _parts(self, tenant: Tenant) -> tuple[str, str]:
        match = _BOARD.fullmatch(tenant.entry_url)
        config = self.context.config
        if (
            not match
            or config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or match["token"] != tenant.tenant_key
        ):
            raise ValueError("Personio source and board do not match")
        return match["token"], match["tld"]

    def _posting(self, position: etree._Element, slug: str, tld: str) -> PersonioPosting:
        host = f"{slug}.jobs.personio.{tld}"
        raw: dict[str, object] = {}
        scalars: dict[str, str | None] = {}
        additional: list[str] = []
        sections: list[dict[str, str | None]] = []
        salary_info: dict[str, str | None] | None = None
        for child in position:
            name = _local(child.tag)
            if name in _SCALARS:
                text = _text_of(child)
                scalars.setdefault(name, text)
                raw.setdefault(name, text)
            elif name == "additionalOffices" and "additionalOffices" not in raw:
                additional = [
                    office
                    for office_el in child
                    if _local(office_el.tag) == "office" and (office := _text_of(office_el))
                ]
                raw["additionalOffices"] = additional
            elif name == "jobDescriptions" and "jobDescriptions" not in raw:
                for section_el in child:
                    if _local(section_el.tag) != "jobDescription":
                        continue
                    section: dict[str, str | None] = {"name": None, "value": ""}
                    for field_el in section_el:
                        field_name = _local(field_el.tag)
                        if field_name == "name":
                            section["name"] = _text_of(field_el)
                        elif field_name == "value":
                            section["value"] = _inner_html(field_el)
                    sections.append(section)
                raw["jobDescriptions"] = sections
            elif name == "salaryInformation" and salary_info is None:
                salary_info = {
                    _local(field_el.tag): _text_of(field_el)
                    for field_el in child
                    if _local(field_el.tag)
                }
                raw["salaryInformation"] = salary_info
            elif name == "jobDescriptionCombined":
                continue  # derived duplicate of the sections; not kept
            elif name:
                raw.setdefault(name, _text_of(child))

        id_text = scalars.get("id")
        title = scalars.get("name")
        if not id_text or not _ID.fullmatch(id_text) or int(id_text) <= 0 or not title:
            raise ConnectorParseError("Invalid Personio position ID or title")
        external_id = str(int(id_text))
        places = [place for place in [scalars.get("office"), *additional] if place]
        return PersonioPosting(
            external_id=external_id,
            title=title,
            source_url=f"https://{host}/job/{external_id}",
            apply_urls=_apply_urls(scalars.get("applyUrl"), host, external_id),
            description_html=_description(sections),
            location_raw="; ".join(dict.fromkeys(places)) or None,
            salary_raw=_salary_raw(salary_info),
            posted_at_raw=scalars.get("createdAt"),
            raw=raw,
            company_raw=scalars.get("subcompany") or slug,
            employment_type_raw=_employment_type_raw(
                scalars.get("employmentType"), scalars.get("schedule")
            ),
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )

    def _parse_feed(self, content: bytes, slug: str, tld: str) -> tuple[PersonioPosting, ...]:
        parser = etree.XMLParser(
            resolve_entities=False, no_network=True, load_dtd=False, recover=False
        )
        try:
            root = etree.fromstring(content, parser)
        except etree.XMLSyntaxError as exc:
            raise ConnectorParseError("Malformed Personio XML feed") from exc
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
            raise ConnectorParseError("Personio feed with DTD entities rejected")
        if _local(root.tag) != "workzag-jobs":
            raise ConnectorParseError("Unexpected Personio feed root element")
        postings: dict[str, PersonioPosting] = {}
        for child in root:
            if not isinstance(child.tag, str):
                continue
            if _local(child.tag) != "position":
                raise ConnectorParseError("Unexpected Personio feed element")
            posting = self._posting(child, slug, tld)
            previous = postings.setdefault(posting.external_id, posting)
            if previous.raw != posting.raw:
                raise ConnectorParseError("Conflicting duplicate Personio position")
        return tuple(postings.values())

    async def _read_feed(
        self, slug: str, tld: str, operation: str, query: str = ""
    ) -> tuple[tuple[PersonioPosting, ...], int]:
        url = f"https://{slug}.jobs.personio.{tld}/xml{query}"
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        return self._parse_feed(response.content, slug, tld), response.status_code

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug, tld = self._parts(tenant)
        if cursor is not None:
            raise ValueError("Personio feed listings have no cursor")
        postings, status = await self._read_feed(slug, tld, "personio.list")
        return ListingPage(postings, is_last=True, total_expected=len(postings), http_status=status)

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> PersonioPosting:
        slug, tld = self._parts(tenant)
        if (
            not isinstance(posting, PersonioPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not re.fullmatch(r"[1-9][0-9]*", posting.external_id)
        ):
            raise ValueError("Personio detail requires a post belonging to this source")
        if posting.description_html.strip():
            return posting  # the listing feed already carries full descriptions
        # The default-language feed may carry no description text; the
        # English variant shares position ids and can fill the gap.
        variants, _ = await self._read_feed(slug, tld, "personio.detail", query="?language=en")
        for variant in variants:
            if variant.external_id == posting.external_id and variant.description_html.strip():
                return replace(
                    posting,
                    description_html=variant.description_html,
                    raw={
                        **posting.raw,
                        "jobDescriptions": variant.raw.get("jobDescriptions", []),
                    },
                )
        return posting
