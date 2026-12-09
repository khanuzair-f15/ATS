"""Public PageUp careers listing + detail HTML per tenant instance.

Protocol evidence (discovery 2026-12-07, spec ``pageup``):
``GET https://careers.pageuppeople.com/{instance}/cw/{lang}/listing/``
returns server-rendered HTML with job links to
``/{instance}/cw/{lang}/job/{jobno}/{slug}``; pagination uses
``?page={n}&page-items=20``. The listing page embeds
``PU.Jobs.source = {"instId":…}`` — the tenant-validation anchor
(T1: a page whose ``instId`` differs from the configured instance
is never read as this tenant's board). Detail pages are HTML with
no JobPosting JSON-LD in the verified sample; the job number in the
URL is the external id and the detail page repeats it. The
authenticated REST API (per-tenant OAuth) and the customer-generated
Clinch feed are not used: no credentials are held and the feed id
is not publicly derivable.

Completeness is weak by platform design (D4): no authoritative
total exists on the HTML route. The walk ends on a page with zero
new job numbers and is confirmed by a page-1 re-fetch showing the
identical first-page id set; any mid-walk failure or confirmation
mismatch raises, so the run is incomplete and closes nothing.
Declared completeness is WINDOWED (never closure-eligible from a
single run): FULL would require the Clinch feed or a two-run rule
the connector cannot prove inside one run. An empty board is valid
only when page 1 validates as the tenant instance and shows zero
job links under the same confirmation.

Quota: PageUp publishes no HTML rate limit (NOT FOUND in
discovery). Declaration is conservative: strict 0.5 rps spacing,
concurrency 1 (Gate 1B initial defaults), honest UA, backoff on
429/5xx. Detail-required: listings carry no description;
descriptions converge through the 20/run enrichment budget at one
fetch per posting (per-fetch accounting). ``remote_raw`` and
``salary_raw`` stay null — neither is a structured field on the
verified route (prose mentions are never promoted). A22: parsing
uses the bounded streaming helpers in ``parsing.py``; Track F's
final A22 disposition remains a Step 6 gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "pageup"
HOST = "careers.pageuppeople.com"
MAX_PAGES = 200
PAGE_ITEMS = 20

# Frozen extraction contract v1 declaration (DEP-C-16).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (detail page body)",
    "detail_fetch_route": "job-page-html (/{instance}/cw/{lang}/job/{jobno}/{slug})",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch accounting)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; single platform "
        "host careers.pageuppeople.com; strict spacing 0.5 rps "
        "initial; quota unpublished — conservative declaration, no "
        "vendor cap claimed)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent (job closed mid-run; kept open "
        "until next complete walk); instId mismatch or jobno "
        "mismatch -> permanent-for-run (A15); 403/401/429 -> "
        "blocked/rate-limited (run stops); 5xx/network -> transient"
    ),
    "description_languages": "tenant lang segment (en verified; en-us observed)",
    "description_stability": "sha256 of detail description HTML",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "procedural walk proof only (empty-page termination + page-1 "
        "confirmation); no authoritative total on the HTML route — "
        "WINDOWED, closures never authorized from a single run"
    ),
}

_INSTANCE = re.compile(r"[1-9][0-9]{0,9}")
_LANG = re.compile(r"[a-z]{2}(?:-[a-z]{2})?")
_JOB_PATH = re.compile(r"/([1-9][0-9]*)/cw/([a-z]{2}(?:-[a-z]{2})?)/job/([1-9][0-9]*)/[^/]+/?")
_LISTING_PATH = re.compile(r"/([1-9][0-9]*)/cw/([a-z]{2}(?:-[a-z]{2})?)/listing/?")
_INST_ID = re.compile(r'"instId"\s*:\s*([1-9][0-9]*)')
_JOBNO_TEXT = re.compile(r"Job no\.?\s*:?\s*([1-9][0-9]*)", re.IGNORECASE)
_DATE_TEXT = re.compile(r"Advertised\s*:?\s*([0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})")
_WORK_TYPE = re.compile(r"Work type\s*:?\s*([A-Za-z][A-Za-z /-]{1,40}?)(?=\s+Advertised|\s*$)")


def discover_board(url: str) -> Tenant:
    """Canonical identity for a PageUp listing or job URL."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported PageUp board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported PageUp board URL") from exc
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or parts.hostname != HOST
    ):
        raise ValueError("Unsupported PageUp board URL")
    listing = _LISTING_PATH.fullmatch(parts.path)
    job = _JOB_PATH.fullmatch(parts.path)
    match = listing or job
    if not match:
        raise ValueError("Unsupported PageUp board URL")
    instance, lang = match.group(1), match.group(2)
    return Tenant(
        f"{instance}/{lang}",
        f"https://{HOST}/{instance}/cw/{lang}/listing/",
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class PageUpPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _element_text(element: object) -> str:
    itertext = getattr(element, "itertext", None)
    raw = "".join(itertext()) if callable(itertext) else ""
    return " ".join(str(raw).split())


class PageUpConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.WINDOWED

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _tenant(self, tenant: Tenant) -> tuple[str, str]:
        key = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or key != tenant.tenant_key
        ):
            raise ValueError("PageUp source and board do not match")
        instance, lang = key.split("/", 1)
        return instance, lang

    def _validate_instance(self, content: bytes, instance: str) -> None:
        """T1: PU.Jobs.source instId must equal the configured instance."""
        text = content.decode("utf-8", "replace")
        match = _INST_ID.search(text)
        if not match or match.group(1) != instance:
            raise ConnectorParseError("PageUp listing does not identify as the tenant instance")

    def _rows(
        self, content: bytes, instance: str, lang: str
    ) -> dict[str, dict[str, object]]:
        tree = parse_html_bounded(content)
        rows: dict[str, dict[str, object]] = {}
        for anchor in tree.xpath("//a[@href]"):
            href = anchor.get("href") or ""
            parts = urlsplit(urljoin(f"https://{HOST}/", href))
            match = _JOB_PATH.fullmatch(parts.path)
            if not match or parts.hostname != HOST:
                continue
            if match.group(1) != instance or match.group(2) != lang:
                raise ConnectorParseError("PageUp listing links outside the tenant instance")
            jobno = match.group(3)
            title = _element_text(anchor) or None
            row: dict[str, object] = {
                "href": f"https://{HOST}{parts.path}",
            }
            if title:
                row["title"] = title
            if jobno in rows and rows[jobno].get("title") and title:
                if rows[jobno]["title"] != title:
                    raise ConnectorParseError("Conflicting PageUp listing rows")
            rows.setdefault(jobno, row)
            if title and "title" not in rows[jobno]:
                rows[jobno]["title"] = title
        return rows

    async def _page(
        self, instance: str, lang: str, page: int
    ) -> tuple[dict[str, dict[str, object]], int]:
        response = await self.context.get(
            f"https://{HOST}/{instance}/cw/{lang}/listing/"
            f"?page={page}&page-items={PAGE_ITEMS}",
            operation="pageup.list",
            public_read=True,
        )
        if page == 1:
            self._validate_instance(response.content, instance)
        return self._rows(response.content, instance, lang), response.status_code

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        instance, lang = self._tenant(tenant)
        if cursor is not None:
            raise ValueError("PageUp listings walk in one call; no cursor")
        seen: dict[str, dict[str, object]] = {}
        first_page_ids: set[str] | None = None
        status = 200
        for page in range(1, MAX_PAGES + 1):
            rows, status = await self._page(instance, lang, page)
            if page == 1:
                first_page_ids = set(rows)
            new = {jobno: row for jobno, row in rows.items() if jobno not in seen}
            seen.update(rows)
            if not new:
                break
        else:
            raise ConnectorParseError("PageUp walk exceeded page bound; listing incomplete")
        confirm, _ = await self._page(instance, lang, 1)
        if set(confirm) != first_page_ids:
            raise ConnectorParseError("PageUp page-1 confirmation mismatch; listing incomplete")
        postings = []
        for jobno in sorted(seen, key=int):
            row = seen[jobno]
            title = row.get("title")
            href = row.get("href")
            if not isinstance(title, str) or not title:
                raise ConnectorParseError("PageUp listing row has no title")
            if not isinstance(href, str):
                raise ConnectorParseError("PageUp listing row has no URL")
            postings.append(
                PageUpPosting(
                    external_id=jobno,
                    title=title,
                    source_url=href,
                    apply_urls=(href,),
                    raw={"listing": row},
                    tenant_key=tenant.tenant_key,
                    source_id=self.context.config.source_id,
                )
            )
        return ListingPage(
            tuple(postings),
            is_last=True,
            total_expected=None,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> PageUpPosting:
        instance, lang = self._tenant(tenant)
        match = _JOB_PATH.fullmatch(urlsplit(posting.source_url).path)
        if (
            not isinstance(posting, PageUpPosting)
            or posting.tenant_key != tenant.tenant_key
            or posting.source_id != self.context.config.source_id
            or not posting.external_id.isdigit()
            or not match
            or match.group(1) != instance
            or match.group(2) != lang
            or match.group(3) != posting.external_id
        ):
            raise ValueError("PageUp detail requires a post belonging to this source")
        response = await self.context.get(
            posting.source_url, operation="pageup.detail", public_read=True
        )
        tree = parse_html_bounded(response.content)
        body_text = _element_text(tree)
        jobno_match = _JOBNO_TEXT.search(body_text)
        if jobno_match and jobno_match.group(1) != posting.external_id:
            raise ConnectorParseError("PageUp detail does not match the listing post")
        # Measured live 2026-12-09: the job title is an <h2> (the
        # <title> tag reads "Job Details - {title}"); prefer the h2
        # matching the listing title, then <title>, then <h1>.
        title = ""
        for heading in tree.xpath("//h2"):
            text = _element_text(heading)
            if text and text == posting.title:
                title = text
                break
        if not title:
            titles = tree.xpath("//title")
            raw_title = _element_text(titles[0]) if titles else ""
            title = re.sub(r"^Job Details\s*-\s*", "", raw_title).strip()
        if not title:
            headings = tree.xpath("//h1")
            title = _element_text(headings[0]) if headings else ""
        if not title:
            raise ConnectorParseError("PageUp detail page has no title")
        description = ""
        for container in tree.xpath(
            '//*[@id="job-content" or @id="job-details"'
            ' or contains(@class,"job-description")]'
        ):
            text = _element_text(container)
            if len(text) > len(description):
                description = text
        if not description:
            raise ConnectorParseError("PageUp detail page has no description body")
        date_match = _DATE_TEXT.search(body_text)
        work_match = _WORK_TYPE.search(body_text)
        return PageUpPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=description,
            posted_at_raw=date_match.group(1) if date_match else None,
            employment_type_raw=work_match.group(1).strip() if work_match else None,
            raw={"listing": posting.raw.get("listing")},
            tenant_key=tenant.tenant_key,
            source_id=self.context.config.source_id,
        )
