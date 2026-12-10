"""ADP Workforce Now public career-center connector.

Protocol evidence (2026-12-07, ``specs/adp.md`` + samples): the public
careers search answers unauthenticated JSON at
``GET https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions``
with ``cid``/``ccId``/``lang``/``$top``/``$skip`` parameters (VERIFIED
live: cid ``30b34f46-…``, ``meta.totalNumber=36``), and
``GET .../job-requisitions/{itemID}`` adds ``requisitionDescription``
(VERIFIED). The official token-gated ADP API is not used. Note: the
WS-F POST-path review describes this surface as a search POST, but the
verified spec evidence is the GET route above; this connector
implements the verified GET route and records the POST premise as
unverified (coordinator M10 step) rather than inventing a POST body.

Tenant key (spec rule): ``cid`` (career-center GUID) + ``ccId`` +
``lang`` copied from the employer's ``recruitment.html`` URL. There is
no slug→cid resolution; onboarding needs the employer-published URL.
``lang`` is pinned from that URL (the verified sample used ``en_US``):
results are lang-sensitive (INFERRED: a wrong locale can return an
empty list), so a missing or malformed ``lang`` is rejected at
discovery instead of silently defaulting. The payload carries no
employer display name, so ``company_raw`` stays ``None`` (the registry
carries the name alongside the GUID).

Completeness is FULL by ``meta.totalNumber`` reconciliation: page with
``$skip += len(page)`` until the unique ``itemID`` count equals
``totalNumber``; the total must stay constant across pages, an empty
page before the total and any duplicate ``itemID`` are incomplete
extraction. ``$top`` is pinned at 20 (spec: ``$top < ~20`` returns an
empty list, INFERRED) — the connector never sends ``$top < 20``.
Apply URLs are the recruitment deep link with
``jobId=ExternalJobID`` (INFERRED from public URLs; one third-party
source claims ``itemID``), falling back to ``itemID`` when no
ExternalJobID is published; the choice must be validated against one
live posting per tenant at onboarding.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorContext, ConnectorParseError
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "adp"
API = (
    "https://workforcenow.adp.com/mascsr/default/careercenter"
    "/public/events/staffing/v1/job-requisitions"
)
RECRUITMENT_PATH = "/mascsr/default/mdf/recruitment/recruitment.html"
# Pinned: $top < ~20 returns an empty list (INFERRED, spec blocker).
PAGE_SIZE = 20
# Runaway guard: at most 100k requisitions per career center.
MAX_SKIP = PAGE_SIZE * 5000

_CID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_CCID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_LANG = re.compile(r"[a-z]{2}_[A-Z]{2}")
_ITEM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_CURSOR = re.compile(r"0|[1-9][0-9]*")


def discover_account(url: str) -> Tenant:
    """Canonical identity from an employer's ADP recruitment URL."""
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("Unsupported ADP recruitment URL") from exc
    if (
        parts.scheme != "https"
        or parts.hostname != "workforcenow.adp.com"
        or parts.username is not None
        or parts.path != RECRUITMENT_PATH
        or parts.fragment
    ):
        raise ValueError("Unsupported ADP recruitment URL")
    query = parse_qs(parts.query, keep_blank_values=True)
    if set(query) - {"cid", "ccId", "lang", "jobId"}:
        raise ValueError("Unsupported ADP recruitment URL")

    def single(name: str, pattern: re.Pattern[str]) -> str:
        values = query.get(name)
        if not values or len(values) != 1 or not pattern.fullmatch(values[0]):
            raise ValueError("Unsupported ADP recruitment URL")
        return values[0]

    cid = single("cid", _CID)
    cc_id = single("ccId", _CCID)
    lang = single("lang", _LANG)
    entry = f"https://workforcenow.adp.com{RECRUITMENT_PATH}?cid={cid}&ccId={cc_id}&lang={lang}"
    return Tenant(cid, entry)


@dataclass(frozen=True, slots=True, kw_only=True)
class AdpPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected ADP text field")
    return value.strip() or None


def _string_field(job: dict[str, Any], name: str) -> str | None:
    """One ``customFieldGroup.stringFields`` value by code, verbatim."""
    group = job.get("customFieldGroup")
    if group is None:
        return None
    if not isinstance(group, dict):
        raise ConnectorParseError("Invalid ADP customFieldGroup")
    fields = group.get("stringFields")
    if fields is None:
        return None
    if not isinstance(fields, list):
        raise ConnectorParseError("Invalid ADP stringFields")
    for field in fields:
        if not isinstance(field, dict):
            raise ConnectorParseError("Invalid ADP stringField")
        name_code = field.get("nameCode")
        if isinstance(name_code, dict) and name_code.get("codeValue") == name:
            return _text(field.get("stringValue"))
    return None


def _location_raw(job: dict[str, Any]) -> str | None:
    locations = job.get("requisitionLocations")
    if locations is None:
        return None
    if not isinstance(locations, list):
        raise ConnectorParseError("Invalid ADP requisitionLocations")
    places: list[str] = []
    for location in locations:
        if not isinstance(location, dict):
            raise ConnectorParseError("Invalid ADP requisitionLocation")
        name_code = location.get("nameCode")
        short_name = _text(name_code.get("shortName")) if isinstance(name_code, dict) else None
        if short_name:
            places.append(short_name)
            continue
        address = location.get("address")
        if isinstance(address, dict):
            subdivision = address.get("countrySubdivisionLevel1")
            code = _text(subdivision.get("codeValue")) if isinstance(subdivision, dict) else None
            composed = ", ".join(part for part in (_text(address.get("cityName")), code) if part)
            if composed:
                places.append(composed)
    return "; ".join(dict.fromkeys(places)) or None


class AdpConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context
        self._seen: set[str] = set()
        self._total: int | None = None

    def _tenant_parts(self, tenant: Tenant) -> tuple[str, str, str]:
        discovered = discover_account(tenant.entry_url)
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or discovered != tenant
        ):
            raise ValueError("ADP source and career center do not match")
        query = parse_qs(urlsplit(tenant.entry_url).query)
        return query["cid"][0], query["ccId"][0], query["lang"][0]

    def _posting(
        self, job: dict[str, Any], cid: str, cc_id: str, lang: str, *, detail: bool
    ) -> AdpPosting:
        item_id = _text(job.get("itemID"))
        title = _text(job.get("requisitionTitle"))
        if not item_id or not _ITEM_ID.fullmatch(item_id) or not title:
            raise ConnectorParseError("Invalid ADP itemID or title")
        external_job_id = _string_field(job, "ExternalJobID")
        if external_job_id is not None and not _JOB_ID.fullmatch(external_job_id):
            raise ConnectorParseError("Invalid ADP ExternalJobID")
        job_id = external_job_id or item_id
        url = (
            f"https://workforcenow.adp.com{RECRUITMENT_PATH}"
            f"?cid={cid}&ccId={cc_id}&jobId={job_id}&lang={lang}"
        )
        description = ""
        if detail:
            raw_description = job.get("requisitionDescription")
            if not isinstance(raw_description, str):
                raise ConnectorParseError("ADP detail carries no requisitionDescription")
            description = raw_description
        work_level = job.get("workLevelCode")
        employment = _text(work_level.get("shortName")) if isinstance(work_level, dict) else None
        if work_level is not None and not isinstance(work_level, dict):
            raise ConnectorParseError("Invalid ADP workLevelCode")
        return AdpPosting(
            external_id=item_id,
            title=title,
            source_url=url,
            apply_urls=(url,),
            # The listing carries no description; fetch_detail adds it.
            description_html=description,
            location_raw=_location_raw(job),
            salary_raw=_string_field(job, "SalaryRange"),
            posted_at_raw=_text(job.get("postDate")),
            # No employer display name in the payload; never invented.
            company_raw=None,
            employment_type_raw=employment,
            # No clean remote field observed; never derived from text here.
            remote_raw=None,
            raw=job,
            tenant_key=cid,
            source_id=self.context.config.source_id,
        )

    async def _read(self, url: str, operation: str) -> tuple[dict[str, Any], int]:
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        data = parse_json_bounded(response.content)
        if not isinstance(data, dict):
            raise ConnectorParseError("Expected an ADP JSON object")
        return data, response.status_code

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        cid, cc_id, lang = self._tenant_parts(tenant)
        if cursor is None:
            skip = 0
            self._seen = set()
            self._total = None
        elif _CURSOR.fullmatch(cursor):
            skip = int(cursor)
            if skip > MAX_SKIP:
                raise ValueError("ADP pagination bound exceeded")
        else:
            raise ValueError("Invalid ADP pagination cursor")
        url = f"{API}?cid={cid}&ccId={cc_id}&lang={lang}&$top={PAGE_SIZE}&$skip={skip}"
        data, status = await self._read(url, "adp.list")
        meta = data.get("meta")
        jobs = data.get("jobRequisitions")
        if not isinstance(meta, dict) or not isinstance(jobs, list):
            # Lacking the envelope is an error, never an empty board.
            raise ConnectorParseError("Missing ADP meta or jobRequisitions")
        total = meta.get("totalNumber")
        if type(total) is not int or total < 0 or total > MAX_SKIP:
            raise ConnectorParseError("Invalid ADP totalNumber")
        if self._total is None:
            self._total = total
        elif total != self._total:
            raise ConnectorParseError("ADP totalNumber changed across pages")
        if skip + len(jobs) > total:
            raise ConnectorParseError("ADP page overruns totalNumber")
        if not jobs and skip < total:
            raise ConnectorParseError("Empty ADP page before totalNumber")
        postings: list[AdpPosting] = []
        for job in jobs:
            if not isinstance(job, dict):
                raise ConnectorParseError("Invalid ADP job requisition")
            posting = self._posting(job, cid, cc_id, lang, detail=False)
            if posting.external_id in self._seen:
                raise ConnectorParseError("Duplicate ADP itemID across pages")
            self._seen.add(posting.external_id)
            postings.append(posting)
        next_skip = skip + len(jobs)
        is_last = next_skip >= total
        if is_last and len(self._seen) != total:
            raise ConnectorParseError("ADP totalNumber did not reconcile")
        return ListingPage(
            tuple(postings),
            next_cursor=None if is_last else str(next_skip),
            is_last=is_last,
            total_expected=total,
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> AdpPosting:
        cid, cc_id, lang = self._tenant_parts(tenant)
        if (
            not isinstance(posting, AdpPosting)
            or posting.tenant_key != cid
            or posting.source_id != self.context.config.source_id
            or not _ITEM_ID.fullmatch(posting.external_id)
        ):
            raise ValueError("ADP detail requires a posting belonging to this source")
        url = f"{API}/{posting.external_id}?cid={cid}&ccId={cc_id}&lang={lang}"
        data, _status = await self._read(url, "adp.detail")
        detailed = self._posting(data, cid, cc_id, lang, detail=True)
        if detailed.external_id != posting.external_id:
            raise ConnectorParseError("ADP detail itemID mismatch")
        return detailed
