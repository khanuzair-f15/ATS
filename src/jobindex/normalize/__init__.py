"""Normalization: raw posting -> canonical fields. Pure functions, no I/O.

Contract C-2 (`SHARED_CONTRACTS.md`) and `docs/schema.md` §12: every raw
value is preserved alongside its normalized form, and an unparseable value
normalizes to `unknown`/NULL rather than a guess. Reads the C-1 RawPosting
extension fields (`company_raw`, `employment_type_raw`, `remote_raw`,
`updated_at_raw`) defensively via `getattr`, so it works before and after
that extension lands.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser

from jobindex.connectors.base import RawPosting
from jobindex.db.enums import EmploymentType, RemoteStatus, SalaryPeriod
from jobindex.normalize.location import (
    parse_location,
    parse_remote_raw,
    remote_signal_from_text,
)
from jobindex.normalize.salary import extract_salary


@dataclass(frozen=True, slots=True)
class NormalizedPosting:
    """Canonical fields for one posting, mirroring the `job` columns."""

    title: str
    company: str
    company_normalized: str
    city_raw: str | None
    region_raw: str | None
    country_code: str | None
    location_raw: str | None
    remote_status: RemoteStatus
    employment_type: EmploymentType
    salary_min: Decimal | None
    salary_max: Decimal | None
    salary_currency: str | None
    salary_period: SalaryPeriod
    salary_is_estimated: bool
    posted_at: datetime | None  # tz-aware UTC when present
    description_text: str  # may be "", never None


# ---------------------------------------------------------------------------
# Company
# ---------------------------------------------------------------------------

_LEGAL_SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation",
    "co", "company", "gmbh", "ag", "sa", "sas", "bv", "nv", "plc", "pty",
    "kk", "gk", "srl", "spa", "oy", "ab", "as", "hf", "ehf", "kft", "kg",
    "kgaa", "bvba", "sarl", "sl", "sc", "sro", "doo", "dd", "ad", "ead",
    "ood", "zrt", "nyrt", "asbl", "vzw", "stiftung", "eg", "ev", "ug",
    "ohg", "gbr", "pte", "sdn", "bhd", "tbk", "persero", "dmcc", "fz",
    "fzc", "llp", "lp", "pllc", "pc", "pa", "sca", "sci", "se", "sce",
    "rt", "oyj", "asa", "slf", "sam",
}


def normalize_company(name: str) -> str:
    """Casefolded, punctuation- and legal-suffix-stripped company form."""
    text = name.casefold().replace("&", " and ")
    text = re.sub(r"['\u2019\u02bc]", "", text)
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE).replace("_", " ")
    tokens = text.split()
    if tokens and tokens[0] == "the":
        tokens = tokens[1:]
    stripped = list(tokens)
    while len(stripped) > 1 and stripped[-1] in _LEGAL_SUFFIXES:
        stripped.pop()
    return " ".join(stripped)


def _clean_text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return " ".join(value.split())
    return None


def _company_of(posting: RawPosting, company_fallback: str | None) -> str:
    for candidate in (
        getattr(posting, "company_raw", None),
        getattr(posting, "company_name", None),
        posting.raw.get("company_name"),
        posting.raw.get("company"),
        posting.raw.get("organization_name"),
        company_fallback,
    ):
        cleaned = _clean_text(candidate)
        if cleaned:
            return cleaned
    return ""


# ---------------------------------------------------------------------------
# Employment type
# ---------------------------------------------------------------------------

_EMPLOYMENT_PHRASES: tuple[tuple[EmploymentType, re.Pattern[str]], ...] = (
    (EmploymentType.FULL_TIME, re.compile(r"full[-_\s]?time", re.I)),
    (EmploymentType.PART_TIME, re.compile(r"part[-_\s]?time", re.I)),
    (
        EmploymentType.CONTRACT,
        re.compile(r"contractor|contract[-_\s]to[-_\s]hire|freelanc\w*|\bcontract\b", re.I),
    ),
    (
        EmploymentType.TEMPORARY,
        re.compile(r"temporary|\btemp\b|seasonal|fixed[-_\s]?term", re.I),
    ),
    (
        EmploymentType.INTERNSHIP,
        re.compile(r"internship|\bintern\b|co[-_\s]?op\b|coop\b", re.I),
    ),
    (EmploymentType.VOLUNTEER, re.compile(r"volunteer\w*", re.I)),
    (EmploymentType.PER_DIEM, re.compile(r"per[-_\s]?diem", re.I)),
)
_EMPLOYMENT_ABBREV: dict[str, EmploymentType] = {
    "ft": EmploymentType.FULL_TIME,
    "pt": EmploymentType.PART_TIME,
    "prn": EmploymentType.PER_DIEM,
    "c2c": EmploymentType.CONTRACT,
}


def _employment_from_value(value: str) -> EmploymentType:
    compact = re.sub(r"[-_\s]+", "", value.strip().casefold())
    if compact in _EMPLOYMENT_ABBREV:
        return _EMPLOYMENT_ABBREV[compact]
    matches = {kind for kind, pattern in _EMPLOYMENT_PHRASES if pattern.search(value)}
    if len(matches) == 1:
        return matches.pop()
    return EmploymentType.UNKNOWN  # absent or conflicting markers


def _employment_from_title(title: str) -> EmploymentType:
    """Title fallback: only phrases that cannot be a job-function noun.

    Bare "contract" is excluded ("Contract Manager" manages contracts);
    "contractor" and a parenthetical "(Contract)" are explicit markers.
    """
    matches: set[EmploymentType] = set()
    if re.search(r"internship|\bintern\b|co[-_\s]?op\b", title, re.I):
        matches.add(EmploymentType.INTERNSHIP)
    if re.search(r"contractor|\(\s*contract\s*\)", title, re.I):
        matches.add(EmploymentType.CONTRACT)
    if re.search(r"part[-_\s]?time", title, re.I):
        matches.add(EmploymentType.PART_TIME)
    if re.search(r"full[-_\s]?time", title, re.I):
        matches.add(EmploymentType.FULL_TIME)
    if re.search(r"\btemporary\b|\bseasonal\b", title, re.I):
        matches.add(EmploymentType.TEMPORARY)
    if re.search(r"per[-_\s]?diem", title, re.I):
        matches.add(EmploymentType.PER_DIEM)
    if len(matches) == 1:
        return matches.pop()
    return EmploymentType.UNKNOWN


def _employment_type(posting: RawPosting, title: str) -> EmploymentType:
    raw_value = getattr(posting, "employment_type_raw", None)
    if isinstance(raw_value, str) and raw_value.strip():
        return _employment_from_value(raw_value)
    for key in ("employment_type", "employmentType", "job_type", "employment"):
        value = posting.raw.get(key)
        if isinstance(value, str) and value.strip():
            return _employment_from_value(value)
    return _employment_from_title(title)


# ---------------------------------------------------------------------------
# Remote status
# ---------------------------------------------------------------------------


def _remote_status(
    posting: RawPosting, title: str, location_signal: RemoteStatus | None
) -> RemoteStatus:
    explicit = parse_remote_raw(getattr(posting, "remote_raw", None))
    if explicit is not None:
        return explicit
    signals = {
        s
        for s in (location_signal, remote_signal_from_text(title))
        if s is not None
    }
    if len(signals) == 1:
        return signals.pop()
    return RemoteStatus.UNKNOWN  # no signal, or conflicting signals


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------

_EPOCH_RE = re.compile(r"\d{10}(\.\d+)?|\d{13}(\.\d+)?")


def _epoch_to_datetime(value: float) -> datetime | None:
    seconds = value / 1000 if abs(value) >= 1e12 else value
    try:
        parsed = datetime.fromtimestamp(seconds, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None
    return parsed if 1990 <= parsed.year <= 2100 else None


def parse_timestamp(value: object) -> datetime | None:
    """ISO-8601 with offset, epoch seconds/ms, or RFC 2822 -> UTC.

    Naive timestamps (including date-only strings) return None: without an
    offset the instant is unknowable, and guessing a zone would be a lie.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return _epoch_to_datetime(float(value))
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if _EPOCH_RE.fullmatch(text):
        return _epoch_to_datetime(float(text))
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None:
        return None
    result = parsed.astimezone(UTC)
    return result if 1990 <= result.year <= 2100 else None


def _posted_at(posting: RawPosting) -> datetime | None:
    parsed = parse_timestamp(posting.posted_at_raw)
    if parsed is not None:
        return parsed
    for key in ("first_published", "published_at", "posted_at", "date_posted", "publish_date"):
        parsed = parse_timestamp(posting.raw.get(key))
        if parsed is not None:
            return parsed
    return None


# ---------------------------------------------------------------------------
# Description HTML -> text
# ---------------------------------------------------------------------------

_BLOCK_TAGS = (
    "br", "p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr",
    "ul", "ol", "table", "section", "article", "header", "footer",
    "blockquote", "pre",
)


class _TextExtractor(HTMLParser):
    """Stdlib fallback when lxml cannot parse the fragment."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "template"}:
            self._skip += 1
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "template"} and self._skip:
            self._skip -= 1
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._parts.append(data)

    def text(self) -> str:
        return "".join(self._parts)


def _collapse_lines(text: str) -> str:
    lines = (" ".join(line.split()) for line in text.replace("\xa0", " ").splitlines())
    return "\n".join(line for line in lines if line)


def html_to_text(html_text: str) -> str:
    """HTML (or entity-encoded HTML, or plain text) -> plain text lines."""
    if not html_text or not html_text.strip():
        return ""
    source = unescape(html_text) if "&lt;" in html_text else html_text
    if "<" not in source:
        return _collapse_lines(unescape(source))
    try:
        from lxml import etree

        from jobindex.connectors.parsing import parse_html_fragment_bounded

        tree = parse_html_fragment_bounded(source, create_parent="div")
        for el in tree.xpath(".//script|.//style|.//template"):
            el.drop_tree()
        for el in tree.iter(*_BLOCK_TAGS):
            el.tail = "\n" + (el.tail or "")
        return _collapse_lines(etree.tostring(tree, method="text", encoding="unicode"))
    except Exception:  # malformed markup: stdlib parser is the honest fallback
        parser = _TextExtractor()
        parser.feed(source)
        parser.close()
        return _collapse_lines(parser.text())


def _description_text(posting: RawPosting) -> str:
    if posting.description_html.strip():
        return html_to_text(posting.description_html)
    for key in ("description", "description_text", "content"):
        value = posting.raw.get(key)
        if isinstance(value, str) and value.strip():
            return html_to_text(value)
    return ""


# ---------------------------------------------------------------------------
# Location raw fallback
# ---------------------------------------------------------------------------


def _location_raw(posting: RawPosting) -> str | None:
    cleaned = _clean_text(posting.location_raw)
    if cleaned:
        return cleaned
    location = posting.raw.get("location")
    if isinstance(location, Mapping):
        cleaned = _clean_text(location.get("name"))
        if cleaned:
            return cleaned
    elif isinstance(location, str):
        cleaned = _clean_text(location)
        if cleaned:
            return cleaned
    return _clean_text(posting.raw.get("location_name"))


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def normalize_posting(
    posting: RawPosting, *, company_fallback: str | None = None
) -> NormalizedPosting:
    """Normalize one raw posting. Unavailable/unparseable -> None/UNKNOWN."""
    title = " ".join(posting.title.split())
    company = _company_of(posting, company_fallback)
    location_raw = _location_raw(posting)
    location = parse_location(location_raw)
    salary = extract_salary(posting.salary_raw, posting.raw)
    return NormalizedPosting(
        title=title,
        company=company,
        company_normalized=normalize_company(company),
        city_raw=location.city_raw,
        region_raw=location.region_raw,
        country_code=location.country_code,
        location_raw=location_raw,
        remote_status=_remote_status(posting, title, location.remote_signal),
        employment_type=_employment_type(posting, title),
        salary_min=salary.salary_min,
        salary_max=salary.salary_max,
        salary_currency=salary.salary_currency,
        salary_period=salary.salary_period,
        salary_is_estimated=salary.salary_is_estimated,
        posted_at=_posted_at(posting),
        description_text=_description_text(posting),
    )


__all__ = [
    "NormalizedPosting",
    "html_to_text",
    "normalize_company",
    "normalize_posting",
    "parse_timestamp",
]
