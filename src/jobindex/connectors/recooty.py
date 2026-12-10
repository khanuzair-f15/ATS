"""Public Recooty tenant HTML listing + platform sitemap enumeration.

Protocol evidence (discovery 2026-12-07, spec ``recooty``;
rebrand measured live 2026-12-09: ``jobs.recooty.com/{slug}``
redirects to ``careerspage.io/{slug}`` and the platform sitemap
lives at ``careerspage.io/sitemap.xml`` with ``?src=``-suffixed
locs; this connector addresses the canonical careerspage.io host
directly and accepts the legacy host in discovery):
``GET https://careerspage.io/{tenant-slug}`` returns a
server-rendered HTML listing whose job links match
``/{tenant}/{job-slug}-{code}`` (the code suffix is workspace-unique
and is the external id). ``GET https://jobs.recooty.com/sitemap.xml``
enumerates job URLs platform-wide. The documented API-key JSON
endpoints require a tenant API key JobIndex does not hold and are
never used (no-credential rule).

Completeness (spec proof): FULL only when the tenant listing's code
set equals the sitemap's code set for that tenant, confirmed by a
second listing fetch showing the identical set (two-pass agreement).
On mismatch the listing reports the sitemap count as
``total_expected`` so ingestion records it incomplete and closes
nothing. Tenant validation (T1): the listing page must reference
the exact tenant slug (canonical link or job-link prefix); an
unknown slug must never read as a valid empty board. An empty
board is valid only when both passes and the sitemap agree on zero.

Host fragility is measured evidence: discovery detail fetches
timed out twice. Detail fetches therefore stay single-purpose
enrichment (20/run claim-time budget, per-fetch accounting); a
detail timeout leaves the run incomplete, never closed. Detail
structure was INFERRED in discovery (indexed pages + API docs);
this connector parses defensively (h3 title, largest description
container, explicit Published timestamp only when present) and
fails closed on identity mismatch. ``remote_raw`` maps only an
explicit ``[REMOTE]``/``Remote`` marker element, never prose
inference; salary stays null on the HTML route (structured pay is
API-only). A22: parsing uses the bounded streaming helpers in
``parsing.py``; Track F's final A22 disposition remains a Step 6
gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_html_bounded, parse_xml_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "recooty"
HOST = "careerspage.io"
LEGACY_HOST = "jobs.recooty.com"
MAX_SITEMAPS = 20

# Frozen extraction contract v1 declaration (DEP-C-16).
DEP_C_16: dict[str, str] = {
    "description_availability": "detail-required",
    "description_format": "html (detail page body)",
    "detail_fetch_route": "job-page-html (/{tenant}/{job-slug}-{code})",
    "detail_budget_class": (
        "high (1+N detail fetches; 20/run claim-time budget, per-fetch "
        "accounting; host fragility measured — timeouts leave the run "
        "incomplete)"
    ),
    "rate_domain": (
        "source+host+platform (Gate 1B multi-domain; canonical "
        "platform host careerspage.io (legacy jobs.recooty.com "
        "redirects there); strict spacing 0.5 rps initial; no "
        "published quota; low concurrency — host timeouts measured)"
    ),
    "extraction_state_mapping": (
        "detail 404/410 -> permanent (job closed mid-run; kept open "
        "until next complete walk); detail timeout/5xx -> transient "
        "and run INCOMPLETE; identity mismatch -> permanent-for-run "
        "(A15); 403/401/429 -> blocked/rate-limited (run stops); "
        "sitemap/listing mismatch -> run INCOMPLETE, closes nothing"
    ),
    "description_languages": "tenant-dependent (en observed)",
    "description_stability": "sha256 of detail description HTML",
    "permission_basis": (
        "M23 class pending Track F acknowledgement (0 classes permitted; no derivation claim)"
    ),
    "coverage_claim_basis": (
        "FULL only on two-pass listing/sitemap code-set equality for "
        "the tenant; mismatch reports sitemap total and closes nothing"
    ),
}

_SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_JOB_PATH = re.compile(r"/([a-z0-9][a-z0-9-]*)/([a-z0-9][a-z0-9-]*)-([a-z]{1,4}[0-9]{1,8})/?")
_TENANT_PATH = re.compile(r"/([a-z0-9][a-z0-9-]*)/?")
_PUBLISHED = re.compile(
    r"Published\s*:?\s*([0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9:]{4,8})?)", re.IGNORECASE
)
_EMPLOYMENT = re.compile(
    r"\b(Full[ -]?time|Part[ -]?time|Contract|Internship|Temporary)\b", re.IGNORECASE
)
_GENERIC_LINK_TEXTS = {"job details", "apply", "apply now", "view job", "view details"}


def discover_board(url: str) -> Tenant:
    """Canonical identity for a Recooty tenant or job URL."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Unsupported Recooty board URL")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported Recooty board URL") from exc
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.password is not None
        or port is not None
        or parts.query
        or parts.fragment
        or parts.hostname not in {HOST, LEGACY_HOST}
    ):
        raise ValueError("Unsupported Recooty board URL")
    job = _JOB_PATH.fullmatch(parts.path)
    if job:
        return Tenant(job.group(1), f"https://{HOST}/{job.group(1)}")
    tenant = _TENANT_PATH.fullmatch(parts.path)
    if tenant and _SLUG.fullmatch(tenant.group(1)):
        return Tenant(tenant.group(1), f"https://{HOST}/{tenant.group(1)}")
    raise ValueError("Unsupported Recooty board URL")


@dataclass(frozen=True, slots=True, kw_only=True)
class RecootyPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _element_text(element: object) -> str:
    itertext = getattr(element, "itertext", None)
    raw = "".join(itertext()) if callable(itertext) else ""
    return " ".join(str(raw).split())


def _localname(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child_text(element: Any, name: str) -> str | None:
    for child in element:
        if _localname(child.tag) == name:
            return (child.text or "").strip() or None
    return None


class RecootyConnector:
    platform_key = PLATFORM
    transport = TransportClass.HTML
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _tenant(self, tenant: Tenant) -> str:
        key = discover_board(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or key != tenant.tenant_key
        ):
            raise ValueError("Recooty source and board do not match")
        return key

    def _validate_tenant_page(self, content: bytes, slug: str) -> None:
        """T1: the page must reference the exact tenant slug."""
        tree = parse_html_bounded(content)
        for link in tree.xpath('//link[@rel="canonical"]'):
            parts = urlsplit(urljoin(f"https://{HOST}/", link.get("href") or ""))
            match = _TENANT_PATH.fullmatch(parts.path)
            if parts.hostname == HOST and match and match.group(1) == slug:
                return
        for anchor in tree.xpath("//a[@href]"):
            parts = urlsplit(urljoin(f"https://{HOST}/", anchor.get("href") or ""))
            match = _JOB_PATH.fullmatch(parts.path)
            if match and match.group(1) == slug:
                return
        raise ConnectorParseError("Recooty listing does not identify as the tenant board")

    def _rows(self, content: bytes, slug: str) -> dict[str, dict[str, object]]:
        tree = parse_html_bounded(content)
        rows: dict[str, dict[str, object]] = {}
        for anchor in tree.xpath("//a[@href]"):
            parts = urlsplit(urljoin(f"https://{HOST}/", anchor.get("href") or ""))
            match = _JOB_PATH.fullmatch(parts.path)
            if not match or parts.hostname != HOST:
                continue
            if match.group(1) != slug:
                raise ConnectorParseError("Recooty listing links outside the tenant board")
            code = match.group(3)
            # Measured live 2026-12-09: each job is linked twice —
            # title anchor + "Job Details" button anchor. Generic
            # button texts never become the title; the longest
            # non-generic anchor text wins, and two distinct
            # non-generic titles for one code still fail closed.
            title = _element_text(anchor) or None
            if title and title.lower() in _GENERIC_LINK_TEXTS:
                title = None
            row: dict[str, object] = {"href": f"https://{HOST}{parts.path}"}
            if title:
                row["title"] = title
            if code in rows and rows[code].get("title") and title:
                if rows[code]["title"] != title:
                    raise ConnectorParseError("Conflicting Recooty listing rows")
            rows.setdefault(code, row)
            if title and "title" not in rows[code]:
                rows[code]["title"] = title
        return rows

    async def _sitemap_codes(self, slug: str) -> set[str]:
        pending = [f"https://{HOST}/sitemap.xml"]
        found: set[str] = set()
        seen: set[str] = set()
        while pending:
            if len(seen) >= MAX_SITEMAPS:
                raise ConnectorParseError("Recooty sitemap index exceeds bound")
            url = pending.pop()
            if url in seen:
                continue
            seen.add(url)
            response = await self.context.get(
                url, operation="recooty.sitemap", public_read=True
            )
            root = parse_xml_bounded(response.content)
            kind = _localname(root.tag)
            if kind == "sitemapindex":
                for entry in root:
                    if _localname(entry.tag) != "sitemap":
                        continue
                    loc = _child_text(entry, "loc")
                    if not loc:
                        continue
                    parts = urlsplit(loc)
                    if parts.scheme != "https" or parts.hostname != HOST:
                        raise ConnectorParseError("Recooty sitemap index leaves the platform host")
                    pending.append(loc)
                continue
            if kind != "urlset":
                raise ConnectorParseError("Recooty sitemap is not a urlset")
            for entry in root:
                if _localname(entry.tag) != "url":
                    continue
                loc = _child_text(entry, "loc")
                if not loc:
                    continue
                parts = urlsplit(loc)
                match = _JOB_PATH.fullmatch(parts.path)
                if not match or match.group(1) != slug:
                    continue  # query suffixes (?src=) ignored: path is identity
                if parts.scheme != "https" or parts.hostname != HOST:
                    raise ConnectorParseError("Recooty sitemap job URL leaves the platform host")
                found.add(match.group(3))
        return found

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        slug = self._tenant(tenant)
        if cursor is not None:
            raise ValueError("Recooty listings walk in one call; no cursor")
        url = f"https://{HOST}/{slug}"
        first = await self.context.get(url, operation="recooty.list", public_read=True)
        self._validate_tenant_page(first.content, slug)
        rows = self._rows(first.content, slug)
        sitemap_codes = await self._sitemap_codes(slug)
        second = await self.context.get(url, operation="recooty.list", public_read=True)
        confirm = self._rows(second.content, slug)
        if set(confirm) != set(rows):
            raise ConnectorParseError("Recooty two-pass listing mismatch; listing incomplete")
        postings = []
        for code in sorted(rows):
            row = rows[code]
            title = row.get("title")
            href = row.get("href")
            if not isinstance(title, str) or not title:
                raise ConnectorParseError("Recooty listing row has no title")
            if not isinstance(href, str):
                raise ConnectorParseError("Recooty listing row has no URL")
            postings.append(
                RecootyPosting(
                    external_id=code,
                    title=title,
                    source_url=href,
                    apply_urls=(href,),
                    raw={"listing": row},
                    tenant_key=slug,
                    source_id=self.context.config.source_id,
                )
            )
        # FULL only on listing/sitemap code-set equality; a mismatch
        # reports the sitemap total so the run closes nothing.
        total = len(sitemap_codes) if set(rows) != sitemap_codes else len(rows)
        return ListingPage(
            tuple(postings),
            is_last=True,
            total_expected=total,
            http_status=first.status_code,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> RecootyPosting:
        slug = self._tenant(tenant)
        if (
            not isinstance(posting, RecootyPosting)
            or posting.tenant_key != slug
            or posting.source_id != self.context.config.source_id
        ):
            raise ValueError("Recooty detail requires a post belonging to this source")
        parts = urlsplit(posting.source_url)
        match = _JOB_PATH.fullmatch(parts.path)
        if not match or match.group(1) != slug or match.group(3) != posting.external_id:
            raise ValueError("Recooty detail requires a post belonging to this source")
        response = await self.context.get(
            posting.source_url, operation="recooty.detail", public_read=True
        )
        tree = parse_html_bounded(response.content)
        # Measured live 2026-12-09: title in <h3>, description in
        # .job-details-content; <title> is "{title} - {company} - …".
        headings = tree.xpath("//h3 | //h1")
        title = _element_text(headings[0]) if headings else ""
        if not title:
            titles = tree.xpath("//title")
            raw_title = _element_text(titles[0]) if titles else ""
            title = raw_title.split(" - ")[0].strip()
        if not title:
            raise ConnectorParseError("Recooty detail page has no title")
        description = ""
        for container in tree.xpath(
            '//*[contains(@class,"job-details-content")'
            ' or contains(@class,"description") or contains(@id,"description")]'
        ):
            text = _element_text(container)
            if len(text) > len(description):
                description = text
        if not description:
            raise ConnectorParseError("Recooty detail page has no description body")
        body_text = _element_text(tree)
        published = _PUBLISHED.search(body_text)
        employment = _EMPLOYMENT.search(body_text)
        remote = "remote" if "[REMOTE]" in body_text.upper() else None
        return RecootyPosting(
            external_id=posting.external_id,
            title=title,
            source_url=posting.source_url,
            apply_urls=posting.apply_urls,
            description_html=description,
            posted_at_raw=published.group(1) if published else None,
            employment_type_raw=employment.group(1) if employment else None,
            remote_raw=remote,
            raw={"listing": posting.raw.get("listing")},
            tenant_key=slug,
            source_id=self.context.config.source_id,
        )
