"""Public Jobvite XML job feed (Wave 2, JI-PROMPT-2026-12-09-02).

Protocol evidence (discovery 2026-12-07, re-proved at build): the public
feed ``GET https://app.jobvite.com/CompanyJobs/Xml.aspx?c={companyEId}``
answers 200 ``text/xml`` with one ``<result>`` document holding every open
job (276 jobs / 2.18 MB for Tyler Technologies, ``c=q6NaVfwI``); no
pagination, no auth, no cookies. ``app.jobvite.com/robots.txt`` does not
disallow ``/CompanyJobs/Xml.aspx``; ``jobs.jobvite.com`` serves no robots
file. The feed host is reported aggressively rate-limited (third-party
reports, partial evidence) — the shared 0.5 rps default plus stop-on-429
applies, and the authenticated Job Feed API (500 calls/day, paid add-on)
is not used.

Tenant identity is two-part: the vanity slug in
``jobs.jobvite.com/{slug}`` and the opaque ``companyEId`` the feed
requires. The EId is not derivable from the slug; it resolves at
onboarding (board scrape / stored mapping) and rides in
``tenant.config["company_eid"]`` — never guessed at runtime (W2-M5).

Completeness is FULL-enumeration (W2-M3): a 200 feed that is well-formed
to the closing ``</result>``, whose every ``<job>`` element maps to a
posting (identity reconciliation: distinct ids == mapped jobs, duplicates
identical or the run fails), and whose per-job ``detail-url``/``apply-url``
carry ``c`` == the tenant EId and ``j`` == the job id (wrong-tenant data
can never parse as this tenant's). An empty outcome — zero ``<job>``
elements, or a redirect to a NoJobs page — is a valid empty board only
when the board HTML at ``jobs.jobvite.com/{slug}/jobs`` also lists zero
jobs; a feed 404/403 with a live board is a disabled feed (eligibility
state, U-D11: DOCUMENTED, never empty), and a dead board is an invalid
tenant. Wrong-``companyEId`` behaviour is measured at build time (T1);
every non-proving outcome fails the run and closes nothing.

Descriptions are listing-inline (full HTML, entity-escaped in the feed);
detail budget class is zero. ``date`` is ``M/D/YYYY``, carried verbatim
as ``posted_at_raw``.

Live shape measured at build (Tyler Technologies, 270 jobs — supersedes
the discovery sample's field list): 147 postings are child variants of a
parent requisition — ``id`` is ``{parentId}-{suffix}``, a ``parentId``
element names the parent, and the feed URLs carry ``j={parentId}``
(identity guard accepts exactly that pairing). ``company_x0020_name``
carries the employer name on every job. Salary fields
(``salarycurrency``/``salaryfrequency``/``salarymin``/``salarymax``)
appear on a subset (220/270 measured) and compose into ``salary_raw``
only with an ISO currency code and Decimal-valid amounts. ``jobtype``
was empty on 270/270 — employment type stays null. No remote flag or
updated-at field exists. ``hiring_x0020_manager`` / ``created_x0020_by``
(personal names) are never retained.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from html import escape
from urllib.parse import parse_qsl, urlsplit

import httpx
from lxml import etree

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import (
    parse_html_bounded,
    parse_html_fragment_bounded,
    parse_xml_bounded,
)
from jobindex.db.enums import TransportClass

PLATFORM = "jobvite"

# Frozen extraction contract v1 declaration (DEP-C-16, W2-M7/W2-M9).
# rate_domain reconciled to Track B's Gate 1B contract: app.jobvite.com
# is a platform-shared feed host, so source + host + platform domains
# admit every request; jobs.jobvite.com board cross-checks attribute to
# their own host; redirect hops re-attribute per actual host with
# credential stripping; strict spacing at the 0.5 rps initial default
# (feed host reported aggressively rate-limited, partial evidence);
# per-board crawl-delay may only tighten; retries re-reserve per
# attempt. Feed routes are GET-only (W2-M8: no POST surface).
DEP_C_16: dict[str, str] = {
    "description_availability": "listing-inline",
    "description_format": "html (entity-escaped in feed)",
    "detail_fetch_route": "none",
    "detail_budget_class": "zero (descriptions inline; no detail fetches)",
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; app.jobvite.com "
        "platform-shared feed host; strict spacing 0.5 rps initial)"
    ),
    "extraction_state_mapping": (
        "feed 404/403 + board alive -> disabled (eligibility, run fails); "
        "board 404 -> invalid tenant; 429 -> rate-limited (run stops); "
        "5xx/network -> transient; parse/schema drift -> "
        "permanent-for-run (A15)"
    ),
    "description_languages": "per-tenant (feed text as posted)",
    "description_stability": "sha256 of (id, title, description, date)",
    "permission_basis": (
        "M23 class pending Track F acknowledgement "
        "(0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "single-response well-formedness to </result> + identity "
        "reconciliation (distinct ids == mapped jobs; c/j URL identity "
        "cross-check); empty only with board-HTML zero confirmation"
    ),
}

_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_EID = re.compile(r"[A-Za-z0-9]{4,32}")
_JOB_ID = re.compile(r"[A-Za-z0-9]{4,32}(?:-[A-Za-z0-9]{4,32})?")
_BASE_ID = re.compile(r"[A-Za-z0-9]{4,32}")
_CURRENCY = re.compile(r"\(([A-Z]{3})\b")
_DATE = re.compile(r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}")
_BOARD = re.compile(
    r"https://jobs\.jobvite\.com/(?P<slug>[a-z0-9][a-z0-9-]{0,62})"
    r"(?:/jobs|/job/[A-Za-z0-9]{4,32}(?:/apply)?)?/?"
)
_SCALARS = frozenset(
    {
        "id",
        "externalJobPostingId",
        "title",
        "requisitionid",
        "category",
        "jobtype",
        "location",
        "date",
        "detail-url",
        "apply-url",
        "description",
        "briefdescription",
        "company_x0020_name",
        "agency_x0020_access",
        "salarycurrency",
        "salaryfrequency",
        "salarymin",
        "salarymax",
        "parentId",
    }
)
# Personal names present in the feed; never retained (data minimization).
_DROP = frozenset({"hiring_x0020_manager", "created_x0020_by"})
_FEED_HOST = "app.jobvite.com"
_BOARD_HOST = "jobs.jobvite.com"


def discover_board(url: str) -> Tenant:
    """Canonical identity for supported Jobvite board and job URLs.

    The ``companyEId`` is not in the URL; onboarding stores it in
    ``tenant.config["company_eid"]`` before the connector runs.
    """
    match = _BOARD.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Jobvite board URL")
    slug = match["slug"]
    return Tenant(slug, f"https://{_BOARD_HOST}/{slug}")


@dataclass(frozen=True, slots=True, kw_only=True)
class JobvitePosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _local(tag: object) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _text_of(element: etree._Element) -> str | None:
    return "".join(t for t in element.itertext() if isinstance(t, str)).strip() or None


def _description_html(raw_html: str | None) -> str:
    """Feed descriptions are entity-escaped HTML; emit inert text HTML."""
    if not raw_html or not raw_html.strip():
        return ""
    try:
        tree = parse_html_fragment_bounded(raw_html, create_parent="div")
    except (etree.ParserError, ConnectorParseError):
        lines = raw_html.splitlines()
    else:
        for el in tree.xpath(".//script|.//style|.//template"):
            el.drop_tree()
        for el in tree.iter("br", "p", "div", "li", "h1", "h2", "h3", "tr"):
            el.tail = "\n" + (el.tail or "")
        lines = etree.tostring(tree, method="text", encoding="unicode").splitlines()
    return "<br>".join(escape(line.strip()) for line in lines if line.strip())


def _check_feed_url(
    url_text: str | None, eid: str, job_id: str, parent_id: str | None, kind: str
) -> None:
    """Identity guard: feed URLs must name this tenant and this job.

    Child postings (``id`` = ``{parentId}-{suffix}``) carry
    ``j={parentId}`` in their feed URLs (measured 147/147); that exact
    pairing is accepted, nothing else.
    """
    if url_text is None:
        return
    try:
        parts = urlsplit(url_text)
        port = parts.port
    except ValueError as exc:
        raise ConnectorParseError(f"Invalid Jobvite {kind} URL") from exc
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    j_ok = query.get("j") == job_id or (
        parent_id is not None
        and query.get("j") == parent_id
        and job_id.startswith(parent_id + "-")
    )
    if (
        parts.scheme not in {"http", "https"}
        or parts.hostname != _FEED_HOST
        or port not in (None, 80, 443)
        or parts.username is not None
        or parts.fragment
        or "\\" in url_text
        or any(ord(c) <= 32 or ord(c) == 127 for c in url_text)
        or query.get("c") != eid
        or not j_ok
    ):
        raise ConnectorParseError(f"Jobvite {kind} URL identity mismatch")


def _amount(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    return value if amount > 0 else None


def _salary_raw(scalars: dict[str, str | None]) -> str | None:
    match = _CURRENCY.search(scalars.get("salarycurrency") or "")
    if not match:
        return None  # amounts without an ISO currency code cannot persist
    low, high = _amount(scalars.get("salarymin")), _amount(scalars.get("salarymax"))
    if low is None and high is None:
        return None
    freq = (scalars.get("salaryfrequency") or "").strip().casefold()
    period = {"annually": "yearly", "hourly": "hourly", "monthly": "monthly"}.get(freq, "")
    code = match.group(1)
    if low is not None and high is not None:
        text = f"{code} {low} - {high}"
    elif low is not None:
        text = f"from {code} {low}"
    else:
        text = f"up to {code} {high}"
    return f"{text} {period}".strip()


class JobviteConnector:
    platform_key = PLATFORM
    transport = TransportClass.BOARD_API
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _parts(self, tenant: Tenant) -> tuple[str, str]:
        match = _BOARD.fullmatch(tenant.entry_url)
        config = self.context.config
        eid = tenant.config.get("company_eid")
        if (
            not match
            or config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or match["slug"] != tenant.tenant_key
            or not isinstance(eid, str)
            or not _EID.fullmatch(eid)
        ):
            raise ValueError("Jobvite source, board, or companyEId mapping do not match")
        return match["slug"], eid

    def _posting(self, job: etree._Element, slug: str, eid: str) -> JobvitePosting:
        raw: dict[str, object] = {}
        scalars: dict[str, str | None] = {}
        for child in job:
            name = _local(child.tag)
            if not name or name in _DROP:
                continue
            text = _text_of(child)
            if name in _SCALARS:
                scalars.setdefault(name, text)
                raw.setdefault(name, text)
            else:
                raw.setdefault(name, text)  # additions tolerated, kept verbatim

        job_id = scalars.get("id")
        title = scalars.get("title")
        if not job_id or not _JOB_ID.fullmatch(job_id) or not title:
            raise ConnectorParseError("Invalid Jobvite job ID or title")
        parent_id = scalars.get("parentId")
        if parent_id is not None and (
            not _BASE_ID.fullmatch(parent_id) or not job_id.startswith(parent_id + "-")
        ):
            raise ConnectorParseError("Jobvite parentId does not prefix job ID")
        if "description" not in scalars:
            raise ConnectorParseError("Jobvite job missing description element")
        date = scalars.get("date")
        if date is not None and not _DATE.fullmatch(date):
            raise ConnectorParseError("Unexpected Jobvite date format")
        _check_feed_url(scalars.get("detail-url"), eid, job_id, parent_id, "detail")
        _check_feed_url(scalars.get("apply-url"), eid, job_id, parent_id, "apply")
        board_id = parent_id or job_id
        source_url = f"https://{_BOARD_HOST}/{slug}/job/{board_id}"
        return JobvitePosting(
            external_id=job_id,
            title=title,
            source_url=source_url,
            apply_urls=(f"{source_url}/apply",),
            description_html=_description_html(scalars.get("description")),
            location_raw=scalars.get("location"),
            salary_raw=_salary_raw(scalars),
            posted_at_raw=date,
            raw=raw,
            company_raw=scalars.get("company_x0020_name"),
            employment_type_raw=scalars.get("jobtype"),
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )

    def _parse_feed(self, content: bytes, slug: str, eid: str) -> tuple[JobvitePosting, ...]:
        root = parse_xml_bounded(content)
        if _local(root.tag) != "result":
            raise ConnectorParseError("Unexpected Jobvite feed root element")
        postings: dict[str, JobvitePosting] = {}
        for child in root:
            if not isinstance(child.tag, str):
                continue
            if _local(child.tag) != "job":
                raise ConnectorParseError("Unexpected Jobvite feed element")
            posting = self._posting(child, slug, eid)
            previous = postings.setdefault(posting.external_id, posting)
            if previous.raw != posting.raw:
                raise ConnectorParseError("Conflicting duplicate Jobvite job")
        return tuple(postings.values())

    async def _board_job_count(self, slug: str) -> int:
        """Board cross-check: count job links on the public board page.

        Raises ConnectorParseError for an invalid tenant (board 404);
        transport/HTTP failures propagate (run incomplete, closes
        nothing).
        """
        try:
            response = await self.context.get(
                f"https://{_BOARD_HOST}/{slug}/jobs",
                operation="jobvite.board_check",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise ConnectorParseError(
                    "Jobvite tenant invalid: board not found"
                ) from exc
            raise
        response.raise_for_status()
        tree = parse_html_bounded(response.content)
        pattern = re.compile(rf"/{re.escape(slug)}/job/[A-Za-z0-9]{{4,32}}")
        return sum(
            1
            for anchor in tree.iter("a")
            if pattern.search(anchor.get("href") or "")
        )

    async def _empty_or_fail(self, slug: str, http_status: int) -> ListingPage:
        if await self._board_job_count(slug) != 0:
            raise ConnectorParseError(
                "Jobvite feed empty but board lists jobs (incomplete)"
            )
        return ListingPage((), is_last=True, total_expected=0, http_status=http_status)

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug, eid = self._parts(tenant)
        if cursor is not None:
            raise ValueError("Jobvite feed listings have no cursor")
        try:
            response = await self.context.get(
                f"https://{_FEED_HOST}/CompanyJobs/Xml.aspx?c={eid}",
                operation="jobvite.list",
                public_read=True,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in {403, 404, 410}:
                raise
            # Eligibility (W2-M5): disabled feed vs invalid tenant. Both
            # fail the run; neither is ever read as an empty board.
            await self._board_job_count(slug)  # raises if the board is dead
            raise ConnectorParseError(
                "Jobvite feed disabled for tenant (board alive; eligibility: disabled)"
            ) from exc
        if 300 <= response.status_code < 400:
            location = response.headers.get("location") or ""
            parts = urlsplit(location)
            if parts.hostname in {_FEED_HOST, _BOARD_HOST} and "nojobs" in parts.path.casefold():
                return await self._empty_or_fail(slug, response.status_code)
            # Measured T1 behaviour: a wrong companyEId 302s to the
            # recruiter home page (/Recruiting/Home.aspx) — an invalid
            # tenant signal, never an empty board.
            raise ConnectorParseError(
                "Jobvite feed redirect to non-NoJobs target "
                "(invalid companyEId or unexpected redirect)"
            )
        response.raise_for_status()
        postings = self._parse_feed(response.content, slug, eid)
        if not postings:
            return await self._empty_or_fail(slug, response.status_code)
        return ListingPage(
            postings,
            is_last=True,
            total_expected=len(postings),
            http_status=response.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> JobvitePosting:
        slug, _eid = self._parts(tenant)
        if (
            not isinstance(posting, JobvitePosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
            or not _JOB_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("Jobvite detail requires a post belonging to this source")
        return posting  # listing-inline: the feed already carries full descriptions
