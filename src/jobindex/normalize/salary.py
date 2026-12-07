"""Salary parsing: explicit salary text / structured raw fields -> normalized salary.

Honest-null rules (contract C-2 + `job` CHECK constraints in `db/models.py`):
amounts are only emitted with currency evidence (`salary_currency_required`
forbids amounts without a currency), conflicting currencies or periods reject
the whole salary, and `salary_is_estimated` is set only on explicit markers.
Period evidence is optional: a currency-backed amount with no period marker
keeps `SalaryPeriod.UNKNOWN` rather than guessing "year".
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from itertools import pairwise

from jobindex.db.enums import SalaryPeriod

_MAX_AMOUNT = Decimal("9999999999.99")  # Numeric(12, 2)
_CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class SalaryResult:
    salary_min: Decimal | None
    salary_max: Decimal | None
    salary_currency: str | None
    salary_period: SalaryPeriod
    salary_is_estimated: bool


EMPTY = SalaryResult(None, None, None, SalaryPeriod.UNKNOWN, False)

# Currency codes matched case-insensitively (none of these is an English word).
_CODES_CI = {
    "USD", "EUR", "GBP", "CAD", "AUD", "NZD", "CHF", "JPY", "CNY", "INR",
    "SGD", "HKD", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "BRL", "MXN",
    "ZAR", "AED", "ILS", "KRW", "THB", "MYR", "IDR", "PHP", "VND", "RUB",
    "UAH", "RON", "BGN", "ISK", "ARS", "CLP", "COP", "KES", "NGN", "EGP",
    "QAR", "SAR", "KWD", "PKR", "BDT", "LKR", "TWD",
}
# Matched uppercase-only: case-insensitive matching would hit English words
# ("try", "pen", "all", ...).
_CODES_CS = {"TRY", "PEN", "ALL", "MOP", "BAM", "MDL", "GEL", "AMD", "AZN", "KZT", "UZS"}
_ALL_CODES = _CODES_CI | _CODES_CS

_SYMBOL_CURRENCIES: tuple[tuple[str, str], ...] = (
    ("US$", "USD"), ("A$", "AUD"), ("C$", "CAD"), ("NZ$", "NZD"),
    ("HK$", "HKD"), ("S$", "SGD"), ("R$", "BRL"),
    ("€", "EUR"), ("£", "GBP"), ("₹", "INR"), ("₽", "RUB"), ("₩", "KRW"),
    ("$", "USD"),
)
# "¥" is deliberately absent: JPY vs CNY cannot be told apart from the symbol.

_CODE_CI_RE = re.compile(
    r"\b(" + "|".join(sorted(_CODES_CI)) + r")\b", re.IGNORECASE
)
_CODE_CS_RE = re.compile(r"\b(" + "|".join(sorted(_CODES_CS)) + r")\b")

_PERIOD_PATTERNS: tuple[tuple[SalaryPeriod, re.Pattern[str]], ...] = (
    (SalaryPeriod.HOUR, re.compile(r"per\s+hour|hourly|/\s*(?:hr|hour)\b|\bhr\b", re.I)),
    (SalaryPeriod.DAY, re.compile(r"per\s+day|daily|/\s*day\b", re.I)),
    (SalaryPeriod.WEEK, re.compile(r"per\s+week|weekly|/\s*(?:wk|week)\b", re.I)),
    (SalaryPeriod.MONTH, re.compile(r"per\s+month|monthly|/\s*(?:mo|month)\b", re.I)),
    (
        SalaryPeriod.YEAR,
        re.compile(
            r"per\s+(?:year|annum)|annually|annual\b|yearly|/\s*(?:yr|year)\b|\bp\.a\.\b",
            re.I,
        ),
    ),
)

_ESTIMATED_RE = re.compile(r"estimat\w*|approx\w*|\best\.|~", re.I)
_AMOUNT_RE = re.compile(r"(\d[\d.,]*\d|\d)([kKmM])?(?!\d)")
_RANGE_SEP_RE = re.compile(r"[-\u2013\u2014]|\bto\b", re.I)
_UP_TO_RE = re.compile(r"up\s+to|maximum|max\.?\b|≤|<=", re.I)
_FROM_RE = re.compile(r"\bfrom\b|starting|minimum|min\.?\b|at\s+least|≥|>=", re.I)


def _currencies_in(text: str) -> set[str]:
    found = {m.group(1).upper() for m in _CODE_CI_RE.finditer(text)}
    found |= {m.group(1) for m in _CODE_CS_RE.finditer(text)}
    upper = text.upper()
    for symbol, code in _SYMBOL_CURRENCIES:
        if symbol in text or symbol in upper:
            found.add(code)
    # A prefixed dollar (A$, C$, ...) also contains a bare "$"; drop the
    # bare-dollar USD reading when a prefixed form explains it.
    if "$" in text and found - {"USD"} and "US$" not in upper:
        prefixed = any(
            s in upper for s, _ in _SYMBOL_CURRENCIES if s.endswith("$") and s != "$"
        )
        bare_dollar = re.search(r"(?<![A-Z])\$", upper) is not None
        if prefixed and not bare_dollar:
            found.discard("USD")
    return found


def _periods_in(text: str) -> set[SalaryPeriod]:
    return {period for period, pattern in _PERIOD_PATTERNS if pattern.search(text)}


def _parse_number(token: str, suffix: str | None, period: SalaryPeriod) -> Decimal | None:
    """Parse one numeric token, handling US/European grouping and k/M suffixes."""
    try:
        if "." in token and "," in token:
            last = max(token.rfind("."), token.rfind(","))
            tail = token[last + 1 :]
            if len(tail) in (1, 2):  # last separator is the decimal separator
                thousands = "," if token[last] == "." else "."
                value = Decimal(token.replace(thousands, "").replace(token[last], "."))
            elif len(tail) == 3:  # both are thousands separators
                value = Decimal(token.replace(".", "").replace(",", ""))
            else:
                return None
        elif "," in token:
            if token.count(",") == 1 and len(token.split(",")[1]) in (1, 2):
                value = Decimal(token.replace(",", "."))  # decimal comma: "25,50"
            else:
                value = Decimal(token.replace(",", ""))  # grouping: "120,000", "12,00,000"
        elif "." in token:
            parts = token.split(".")
            if all(len(p) == 3 for p in parts[1:]) and len(parts[0]) <= 3:
                thousands_value = Decimal(token.replace(".", ""))
                # "60.000" is 60000, except an hourly 60000 is implausible.
                if period is SalaryPeriod.HOUR and thousands_value > 2000:
                    value = Decimal(token)
                else:
                    value = thousands_value
            elif len(parts) == 2 and len(parts[1]) in (1, 2):
                value = Decimal(token)  # decimal point: "25.50"
            else:
                return None
        else:
            value = Decimal(token)
    except InvalidOperation:
        return None
    if suffix is not None:
        value *= 1000 if suffix in "kK" else 1_000_000
    if value <= 0 or value > _MAX_AMOUNT:
        return None
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def _currency_adjacent(text: str, start: int, end: int) -> bool:
    """Currency symbol/code immediately beside the amount ("$120k", "120k USD")."""
    before = text[max(0, start - 6) : start]
    after = text[end : end + 7].lstrip()
    symbols = tuple(symbol for symbol, _ in _SYMBOL_CURRENCIES)
    if any(before.rstrip().endswith(s) or after.startswith(s) for s in symbols):
        return True
    if _CODE_CI_RE.search(before) or _CODE_CS_RE.search(before):
        return True
    return bool(_CODE_CI_RE.match(after) or _CODE_CS_RE.match(after))


def _qualified_amounts(text: str, period: SalaryPeriod) -> list[tuple[Decimal, int, int]]:
    """Amounts that look like salary figures, not stray numbers (years, counts)."""
    qualified: list[tuple[Decimal, int, int]] = []
    plain: list[tuple[Decimal, int, int]] = []
    for match in _AMOUNT_RE.finditer(text):
        token, suffix = match.group(1), match.group(2)
        value = _parse_number(token, suffix, period)
        if value is None:
            continue
        has_currency = _currency_adjacent(text, match.start(), match.end())
        grouped = ("," in token or "." in token) and value >= 1000
        entry = (value, match.start(), match.end())
        if suffix or has_currency or grouped:
            qualified.append(entry)
        else:
            plain.append(entry)
    # Plain numbers count only when nothing better qualified (e.g.
    # "120000 - 150000 USD"); this keeps years like "2024" out of ranges.
    # One exception: a plain number range-joined to a qualified amount is
    # that range's other bound ("150000-190000 USD" — only the second
    # bound is currency-adjacent), so include it rather than collapsing
    # the range to the qualified bound alone.
    if not qualified:
        return plain
    qualified_starts = {start for _, start, _ in qualified}
    ordered = sorted(qualified + plain, key=lambda entry: entry[1])
    included = list(qualified)
    for first, second in pairwise(ordered):
        if (first[1] in qualified_starts) == (second[1] in qualified_starts):
            continue
        if _RANGE_SEP_RE.search(text[first[2] : second[1]]):
            included.append(second if first[1] in qualified_starts else first)
    return sorted(included, key=lambda entry: entry[1])


def parse_salary_text(text: str) -> SalaryResult:
    """Parse one explicit salary string. Unparseable/ambiguous -> EMPTY."""
    cleaned = " ".join(text.split())
    if not cleaned:
        return EMPTY
    currencies = _currencies_in(cleaned)
    if len(currencies) != 1:
        return EMPTY  # no currency evidence, or conflicting currencies
    periods = _periods_in(cleaned)
    if len(periods) > 1:
        return EMPTY  # conflicting periods make the amounts ambiguous
    period = periods.pop() if periods else SalaryPeriod.UNKNOWN
    amounts = _qualified_amounts(cleaned, period)
    if not amounts or len(amounts) > 2:
        return EMPTY
    estimated = _ESTIMATED_RE.search(cleaned) is not None
    currency = currencies.pop()
    if len(amounts) == 2:
        between = cleaned[amounts[0][2] : amounts[1][1]]
        if _RANGE_SEP_RE.search(between) is None:
            return EMPTY  # two amounts, no range separator: ambiguous
        low, high = sorted((amounts[0][0], amounts[1][0]))
        return SalaryResult(low, high, currency, period, estimated)
    value, start, end = amounts[0]
    before = cleaned[:start]
    after = cleaned[end : end + 2]
    if _UP_TO_RE.search(before):
        return SalaryResult(None, value, currency, period, estimated)
    if _FROM_RE.search(before) or after.startswith("+"):
        return SalaryResult(value, None, currency, period, estimated)
    return SalaryResult(value, value, currency, period, estimated)


def _period_from_value(value: object) -> SalaryPeriod:
    if not isinstance(value, str):
        return SalaryPeriod.UNKNOWN
    text = value.strip().casefold()
    direct = {p.value: p for p in SalaryPeriod}
    if text in direct:
        return direct[text]
    periods = _periods_in(value)
    return periods.pop() if len(periods) == 1 else SalaryPeriod.UNKNOWN


def _amount_from_value(value: object) -> Decimal | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return _parse_number(str(value), None, SalaryPeriod.UNKNOWN)
    if isinstance(value, float):
        return _parse_number(repr(value), None, SalaryPeriod.UNKNOWN)
    if isinstance(value, str) and value.strip():
        match = _AMOUNT_RE.search(value)
        if match:
            return _parse_number(match.group(1), match.group(2), SalaryPeriod.UNKNOWN)
    return None


def _structured_salary(fields: Mapping[str, object]) -> SalaryResult | None:
    """Structured min/max/currency/period fields; None when absent."""
    low = _amount_from_value(
        fields.get("salary_min", fields.get("min_salary", fields.get("minimum")))
    )
    high = _amount_from_value(
        fields.get("salary_max", fields.get("max_salary", fields.get("maximum")))
    )
    single = _amount_from_value(fields.get("amount", fields.get("value")))
    if low is None and high is None and single is not None:
        low = high = single
    if low is None and high is None:
        return None
    currency_raw = fields.get("salary_currency", fields.get("currency"))
    if not isinstance(currency_raw, str) or currency_raw.strip().upper() not in _ALL_CODES:
        return EMPTY  # amounts without valid currency evidence cannot persist
    if low is not None and high is not None and low > high:
        low, high = high, low
    estimated_raw = fields.get("salary_is_estimated", fields.get("is_estimated"))
    estimated = estimated_raw is True or (
        isinstance(estimated_raw, str) and estimated_raw.strip().casefold() in {"true", "yes"}
    )
    period = _period_from_value(fields.get("salary_period", fields.get("period")))
    return SalaryResult(low, high, currency_raw.strip().upper(), period, estimated)


_TEXT_KEYS = (
    "salary", "salary_range", "salary_text", "compensation", "compensation_range",
    "pay", "pay_range", "remuneration",
)


def _metadata_salary(raw: Mapping[str, object]) -> str | None:
    """Greenhouse-style metadata lists sometimes carry a Salary entry."""
    metadata = raw.get("metadata")
    if not isinstance(metadata, list):
        return None
    for item in metadata:
        if not isinstance(item, Mapping):
            continue
        name = item.get("name")
        value = item.get("value")
        if (
            isinstance(name, str)
            and isinstance(value, str)
            and any(k in name.casefold() for k in ("salary", "compensation", "pay"))
        ):
            return value
    return None


_ASHBY_INTERVAL_PERIODS = {
    "YEAR": SalaryPeriod.YEAR,
    "MONTH": SalaryPeriod.MONTH,
    "HOUR": SalaryPeriod.HOUR,
    "WEEK": SalaryPeriod.WEEK,
    "DAY": SalaryPeriod.DAY,
}


def _ashby_tier_salary(raw: Mapping[str, object]) -> SalaryResult | None:
    """Ashby structured compensation tiers (spec §5).

    Exactly one ``Salary`` component across ``compensationTiers`` maps
    to structured salary; zero or multiple components yield None so the
    scrapeable summary text remains the evidence. Malformed tier shapes
    also yield None here — the connector rejects them at parse time, and
    normalization stays tolerant of legacy raw payloads.
    """
    compensation = raw.get("compensation")
    if not isinstance(compensation, Mapping):
        return None
    tiers = compensation.get("compensationTiers")
    if not isinstance(tiers, list):
        return None
    salaries: list[Mapping[str, object]] = []
    for tier in tiers:
        if not isinstance(tier, Mapping):
            return None
        components = tier.get("components")
        if components is None:
            continue
        if not isinstance(components, list):
            return None
        for component in components:
            if not isinstance(component, Mapping):
                return None
            ctype = component.get("compensationType")
            if isinstance(ctype, str) and ctype.casefold() == "salary":
                salaries.append(component)
    if len(salaries) != 1:
        return None
    component = salaries[0]
    low = _amount_from_value(component.get("minValue"))
    high = _amount_from_value(component.get("maxValue"))
    if low is None and high is None:
        return None
    currency_raw = component.get("currencyCode")
    if not isinstance(currency_raw, str) or currency_raw.strip().upper() not in _ALL_CODES:
        return None
    if low is not None and high is not None and low > high:
        low, high = high, low
    interval = component.get("interval")
    period = SalaryPeriod.UNKNOWN
    if isinstance(interval, str) and interval.split():
        period = _ASHBY_INTERVAL_PERIODS.get(
            interval.upper().split()[-1], SalaryPeriod.UNKNOWN
        )
    return SalaryResult(low, high, currency_raw.strip().upper(), period, False)


def extract_salary(salary_raw: str | None, raw: Mapping[str, object]) -> SalaryResult:
    """Salary from `salary_raw` first, then explicit raw salary fields."""
    # Employer display-suppression flags (Ashby/Pinpoint): compensation the
    # employer chose not to display is not extracted from raw fallbacks.
    if raw.get("shouldDisplayCompensationOnJobPostings") is False:
        return EMPTY
    if raw.get("compensation_visible") is False:
        return EMPTY
    if salary_raw and salary_raw.strip():
        parsed = parse_salary_text(salary_raw)
        if parsed.salary_currency is not None:
            return parsed
        # Unparseable salary text (e.g. an Ashby scrapeable summary with
        # no amounts) falls back to structured tiers in raw before
        # giving up; other raw fallbacks keep their existing precedence.
        tier = _ashby_tier_salary(raw)
        return tier if tier is not None else parsed
    tier = _ashby_tier_salary(raw)
    if tier is not None:
        return tier
    structured = _structured_salary(raw)
    if structured is not None:
        return structured
    for key in _TEXT_KEYS:
        value = raw.get(key)
        if isinstance(value, Mapping):
            nested = _structured_salary(value)
            if nested is not None:
                return nested
        elif isinstance(value, str) and value.strip():
            return parse_salary_text(value)
    metadata_text = _metadata_salary(raw)
    if metadata_text:
        return parse_salary_text(metadata_text)
    return EMPTY


__all__ = ["EMPTY", "SalaryResult", "extract_salary", "parse_salary_text"]
