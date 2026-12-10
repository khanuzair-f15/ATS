"""Comeet (Spark Hire Recruit) Careers API. Token-gated; fixed API origin.

Protocol evidence (developers.comeet.com, verified 2026-12-07):
- ``GET https://www.comeet.co/careers-api/2.0/company/{company_uid}/positions?token={token}``
  returns a JSON array of every published position (single response, no
  pagination), so completeness is FULL with ``total_expected = len(postings)``.
- ``GET .../company/{company_uid}/positions/{position_uid}?token={token}``
  returns one position object (the payload's own ``position_url`` field).
- Position fields: ``uid``, ``name``, ``url_active_page``,
  ``url_recruit_hosted_page``, ``employment_type``, ``experience_level``,
  ``department``, ``company_name``, ``time_updated``,
  ``location{name,city,state,country}``, ``categories[]`` (incl.
  ``workplace_type``), ``details[]{name,value,order}`` (HTML sections,
  returned when ``details=true``).

The publisher token is resolved by source id through the ADR 0005 secret
path (``resolve_secret``); it never travels in ``Tenant.config``, is never
logged, and is redacted from ``raw`` (the payload's ``position_url`` embeds
it). A missing token is a blocked error, never a silent empty listing.

Live verification is BLOCKED: no publisher token is available, so this
connector is implemented and tested against doc-derived fixtures only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlsplit

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import (
    AccessRestricted,
    ConnectorContext,
    ConnectorParseError,
    resolve_secret,
)
from jobindex.connectors.parsing import parse_json_bounded
from jobindex.db.enums import TransportClass

PLATFORM = "comeet"
API = "https://www.comeet.co/careers-api/2.0/company"
_COMPANY_UID = re.compile(r"[A-Za-z0-9]{1,16}\.[A-Za-z0-9]{1,16}")
_POSITION_UID = re.compile(r"[A-Za-z0-9]{1,16}\.[A-Za-z0-9]{1,16}(?:-[A-Za-z0-9]{1,16})?")
_COMPANY_URL = re.compile(
    r"https://www\.comeet\.(?:co|com)/jobs/"
    r"(?P<slug>[a-z0-9][a-z0-9-]{0,127})/"
    r"(?P<uid>[A-Za-z0-9]{1,16}\.[A-Za-z0-9]{1,16})(?:/[^\s?#]*)?"
)
_TOKEN_PARAM = re.compile(r"([?&]token=)[^&\s\"']+", re.IGNORECASE)


class MissingTokenError(AccessRestricted):
    """No publisher token resolved for this source; extraction is blocked."""


def discover_company(url: str) -> Tenant:
    """Canonical identity for a Comeet hosted careers/company URL."""
    match = _COMPANY_URL.fullmatch(url)
    if not match:
        raise ValueError("Unsupported Comeet company URL")
    uid = match["uid"]
    return Tenant(uid, f"https://www.comeet.co/jobs/{match['slug']}/{uid}")


@dataclass(frozen=True, slots=True, kw_only=True)
class ComeetPosting(RawPosting):
    platform_key: str = PLATFORM
    tenant_key: str
    source_id: str


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConnectorParseError("Expected Comeet text field")
    return value.strip() or None


def _checked_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError as exc:
        raise ConnectorParseError("Invalid Comeet URL") from exc
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or "\\" in url
        or any(ord(c) <= 32 or ord(c) == 127 for c in url)
    ):
        raise ConnectorParseError("Invalid Comeet URL")
    return url


def _first_url(fields: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        if url := _text(fields.get(key)):
            return _checked_url(url)
    return None


def _redact(value: Any) -> Any:
    """Copy a payload value with any embedded ``token=`` credential removed."""
    if isinstance(value, str):
        return _TOKEN_PARAM.sub(r"\1***REDACTED***", value)
    if isinstance(value, dict):
        return {key: _redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def _location(fields: dict[str, Any]) -> tuple[str | None, str | None]:
    """Return (location_raw, remote hint from location.is_remote)."""
    location = fields.get("location")
    if location is None:
        return None, None
    if not isinstance(location, dict):
        raise ConnectorParseError("Invalid Comeet location")
    is_remote = location.get("is_remote")
    if is_remote is not None and not isinstance(is_remote, bool):
        raise ConnectorParseError("Invalid Comeet location.is_remote")
    composed = ", ".join(
        part
        for part in (
            _text(location.get("city")),
            _text(location.get("state")),
            _text(location.get("country")),
        )
        if part
    )
    return _text(location.get("name")) or composed or None, "Remote" if is_remote else None


def _remote(fields: dict[str, Any], location_hint: str | None) -> str | None:
    if workplace := _text(fields.get("workplace_type")):
        return workplace
    categories = fields.get("categories")
    if categories is not None:
        if not isinstance(categories, list) or not all(
            isinstance(item, dict) for item in categories
        ):
            raise ConnectorParseError("Invalid Comeet categories")
        for item in categories:
            if _text(item.get("name")) == "workplace_type":
                if value := _text(item.get("value")):
                    return value
    return location_hint


def _description(fields: dict[str, Any]) -> str:
    if description := _text(fields.get("description")):
        return description
    details = fields.get("details")
    if details is None:
        return ""
    if not isinstance(details, list) or not all(isinstance(item, dict) for item in details):
        raise ConnectorParseError("Invalid Comeet details")
    sections: list[tuple[int, int, str]] = []
    for index, item in enumerate(details):
        order = item.get("order")
        if order is not None and type(order) is not int:
            raise ConnectorParseError("Invalid Comeet details order")
        if value := _text(item.get("value")):
            sections.append((order if order is not None else index, index, value))
    sections.sort()
    return "\n".join(value for _, _, value in sections)


class ComeetConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, context: ConnectorContext):
        self.context = context

    def _company(self, tenant: Tenant) -> str:
        uid = discover_company(tenant.entry_url).tenant_key
        config = self.context.config
        if (
            config.platform_key != PLATFORM
            or not config.source_id
            or tenant != config.tenant
            or uid != tenant.tenant_key
            or not _COMPANY_UID.fullmatch(uid)
        ):
            raise ValueError("Comeet source and company do not match")
        return uid

    def _token(self) -> str:
        secret = resolve_secret(self.context.config.source_id)
        if not secret or not secret.strip():
            raise MissingTokenError(
                "Comeet publisher token not configured for this source; "
                "resolve it by source id via the ADR 0005 secret path"
            )
        return secret.strip()

    async def _read(self, url: str, operation: str) -> tuple[Any, int]:
        # public_read sends a bare GET (no cookies/custom headers/Bearer) and
        # never follows redirects; the token travels only in the query string,
        # as the Careers API requires, and log redaction covers token= values.
        response = await self.context.get(url, operation=operation, public_read=True)
        response.raise_for_status()
        try:
            return parse_json_bounded(response.content), response.status_code
        except ValueError as exc:
            raise ConnectorParseError("Invalid Comeet JSON response") from exc

    def _posting(self, data: dict[str, Any], company: str) -> ComeetPosting:
        uid = _text(data.get("uid"))
        title = _text(data.get("name"))
        if not uid or not _POSITION_UID.fullmatch(uid) or not title:
            raise ConnectorParseError("Invalid Comeet position uid or name")
        source_url = _first_url(
            data, ("url_active_page", "url_recruit_hosted_page", "url_comeet_hosted_page")
        )
        if not source_url:
            raise ConnectorParseError("Missing Comeet position URL")
        # The hosted/active page carries the apply form; url_apply wins when sent.
        apply_url = _first_url(data, ("url_apply",)) or source_url
        location_raw, location_hint = _location(data)
        return ComeetPosting(
            external_id=uid,
            title=title,
            source_url=source_url,
            apply_urls=(apply_url,),
            description_html=_description(data),
            location_raw=location_raw,
            posted_at_raw=_text(data.get("time_created")),
            updated_at_raw=_text(data.get("time_updated")),
            company_raw=_text(data.get("company_name")),
            employment_type_raw=_text(data.get("employment_type")),
            remote_raw=_remote(data, location_hint),
            raw=_redact(data),
            tenant_key=company,
            source_id=self.context.config.source_id,
        )

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        company = self._company(tenant)
        if cursor is not None:
            raise ValueError("Comeet position listings have no cursor")
        token = quote(self._token(), safe="")
        data, status = await self._read(
            f"{API}/{company}/positions?token={token}&details=true", "comeet.list"
        )
        if not isinstance(data, list):
            raise ConnectorParseError("Expected a Comeet positions array")
        posts: dict[str, ComeetPosting] = {}
        for item in data:
            if not isinstance(item, dict):
                raise ConnectorParseError("Invalid Comeet position")
            posting = self._posting(item, company)
            previous = posts.setdefault(posting.external_id, posting)
            if previous.raw != posting.raw:
                raise ConnectorParseError("Conflicting duplicate Comeet position")
        return ListingPage(
            tuple(posts.values()),
            is_last=True,
            total_expected=len(posts),
            http_status=status,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> ComeetPosting:
        company = self._company(tenant)
        if (
            not isinstance(posting, ComeetPosting)
            or posting.tenant_key != company
            or posting.source_id != self.context.config.source_id
            or not _POSITION_UID.fullmatch(posting.external_id)
        ):
            raise ValueError("Comeet detail requires a position belonging to this source")
        token = quote(self._token(), safe="")
        position = quote(posting.external_id, safe="")
        data, _ = await self._read(
            f"{API}/{company}/positions/{position}?token={token}&details=true", "comeet.detail"
        )
        if not isinstance(data, dict) or _text(data.get("uid")) != posting.external_id:
            raise ConnectorParseError("Comeet detail uid mismatch")
        return self._posting(data, company)
