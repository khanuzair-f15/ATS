"""Location splitting and remote-status signals.

Splits `location_raw` into city/region/country only on explicit separators or
known patterns (`docs/schema.md` §12); anything unrecognized keeps the raw
string and leaves the split keys null. Country codes come from a small
built-in name/code map plus US-state and Canadian-province evidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from jobindex.db.enums import RemoteStatus


@dataclass(frozen=True, slots=True)
class LocationResult:
    city_raw: str | None
    region_raw: str | None
    country_code: str | None
    remote_signal: RemoteStatus | None  # None: no signal; UNKNOWN: conflicting signals


_COUNTRY_NAMES: dict[str, str] = {
    "united states": "US", "united states of america": "US", "usa": "US",
    "u.s.": "US", "u.s.a.": "US", "us": "US",
    "united kingdom": "GB", "uk": "GB", "u.k.": "GB", "great britain": "GB",
    "england": "GB", "scotland": "GB", "wales": "GB", "northern ireland": "GB",
    "germany": "DE", "deutschland": "DE", "france": "FR", "india": "IN",
    "canada": "CA", "australia": "AU", "netherlands": "NL", "holland": "NL",
    "spain": "ES", "italy": "IT", "ireland": "IE", "singapore": "SG",
    "japan": "JP", "brazil": "BR", "brasil": "BR", "mexico": "MX",
    "poland": "PL", "sweden": "SE", "switzerland": "CH", "austria": "AT",
    "belgium": "BE", "denmark": "DK", "norway": "NO", "finland": "FI",
    "portugal": "PT", "czechia": "CZ", "czech republic": "CZ",
    "romania": "RO", "ukraine": "UA", "israel": "IL",
    "united arab emirates": "AE", "uae": "AE", "south africa": "ZA",
    "new zealand": "NZ", "south korea": "KR", "korea": "KR", "china": "CN",
    "hong kong": "HK", "taiwan": "TW", "philippines": "PH",
    "indonesia": "ID", "vietnam": "VN", "viet nam": "VN", "thailand": "TH",
    "malaysia": "MY", "argentina": "AR", "chile": "CL", "colombia": "CO",
    "peru": "PE", "nigeria": "NG", "kenya": "KE", "egypt": "EG",
    "turkey": "TR", "türkiye": "TR", "greece": "GR", "hungary": "HU",
    "croatia": "HR", "serbia": "RS", "bulgaria": "BG", "slovakia": "SK",
    "slovenia": "SI", "lithuania": "LT", "latvia": "LV", "estonia": "EE",
    "iceland": "IS", "luxembourg": "LU", "malta": "MT", "cyprus": "CY",
    "pakistan": "PK", "bangladesh": "BD", "sri lanka": "LK", "nepal": "NP",
    "qatar": "QA", "saudi arabia": "SA", "kuwait": "KW", "oman": "OM",
    "bahrain": "BH", "jordan": "JO", "lebanon": "LB", "morocco": "MA",
    "tunisia": "TN", "algeria": "DZ", "ghana": "GH", "ethiopia": "ET",
    "tanzania": "TZ", "uganda": "UG", "rwanda": "RW", "angola": "AO",
    "zambia": "ZM", "zimbabwe": "ZW", "mozambique": "MZ", "botswana": "BW",
    "namibia": "NA", "senegal": "SN", "cameroon": "CM", "ivory coast": "CI",
    "côte d'ivoire": "CI", "mauritius": "MU", "madagascar": "MG",
    "costa rica": "CR", "panama": "PA", "guatemala": "GT", "ecuador": "EC",
    "bolivia": "BO", "paraguay": "PY", "uruguay": "UY", "venezuela": "VE",
    "dominican republic": "DO", "jamaica": "JM", "trinidad and tobago": "TT",
    "bahamas": "BS", "barbados": "BB", "puerto rico": "PR",
    "kazakhstan": "KZ", "uzbekistan": "UZ", "georgia": "GE", "armenia": "AM",
    "azerbaijan": "AZ", "moldova": "MD", "belarus": "BY", "albania": "AL",
    "montenegro": "ME", "north macedonia": "MK", "macedonia": "MK",
    "bosnia and herzegovina": "BA", "kosovo": "XK", "andorra": "AD",
    "monaco": "MC", "liechtenstein": "LI", "san marino": "SM",
    "mongolia": "MN", "cambodia": "KH", "laos": "LA", "myanmar": "MM",
    "brunei": "BN", "fiji": "FJ", "papua new guinea": "PG", "samoa": "WS",
    "tonga": "TO", "solomon islands": "SB", "vanuatu": "VU",
    "new caledonia": "NC", "french polynesia": "PF", "guam": "GU",
    "afghanistan": "AF", "iraq": "IQ", "iran": "IR", "yemen": "YE",
    "syria": "SY", "palestine": "PS", "libya": "LY", "sudan": "SD",
    "south sudan": "SS", "somalia": "SO", "eritrea": "ER", "djibouti": "DJ",
    "mauritania": "MR", "mali": "ML", "burkina faso": "BF", "niger": "NE",
    "chad": "TD", "central african republic": "CF", "congo": "CG",
    "dr congo": "CD", "democratic republic of the congo": "CD",
    "equatorial guinea": "GQ", "gabon": "GA", "guinea": "GN",
    "guinea-bissau": "GW", "sierra leone": "SL", "liberia": "LR",
    "togo": "TG", "benin": "BJ", "gambia": "GM", "cape verde": "CV",
    "cabo verde": "CV", "comoros": "KM", "seychelles": "SC",
    "bhutan": "BT", "maldives": "MV", "timor-leste": "TL", "east timor": "TL",
    "kyrgyzstan": "KG", "tajikistan": "TJ", "turkmenistan": "TM",
    "north korea": "KP", "russia": "RU", "russian federation": "RU",
    "guyana": "GY", "suriname": "SR", "belize": "BZ", "honduras": "HN",
    "el salvador": "SV", "nicaragua": "NI", "cuba": "CU", "haiti": "HT",
    "grenada": "GD", "saint lucia": "LC", "antigua and barbuda": "AG",
    "dominica": "DM", "saint kitts and nevis": "KN",
    "saint vincent and the grenadines": "VC", "aruba": "AW", "curaçao": "CW",
    "faroe islands": "FO", "greenland": "GL", "isle of man": "IM",
    "jersey": "JE", "guernsey": "GG", "gibraltar": "GI", "bermuda": "BM",
    "cayman islands": "KY", "british virgin islands": "VG",
    "us virgin islands": "VI", "american samoa": "AS",
    "northern mariana islands": "MP", "marshall islands": "MH",
    "micronesia": "FM", "palau": "PW", "kiribati": "KI", "nauru": "NR",
    "tuvalu": "TV", "cook islands": "CK", "niue": "NU", "tokelau": "TK",
    "wallis and futuna": "WF", "saint pierre and miquelon": "PM",
    "saint barthélemy": "BL", "saint martin": "MF", "martinique": "MQ",
    "guadeloupe": "GP", "french guiana": "GF", "mayotte": "YT",
    "réunion": "RE", "saint helena": "SH", "falkland islands": "FK",
    "south georgia": "GS", "antarctica": "AQ", "bouvet island": "BV",
    "heard island and mcdonald islands": "HM", "svalbard": "SJ",
    "åland": "AX", "aland": "AX", "western sahara": "EH",
    "sint maarten": "SX", "bonaire": "BQ", "turks and caicos": "TC",
    "anguilla": "AI", "montserrat": "MS", "saint vincent": "VC",
    "vatican": "VA", "vatican city": "VA", "holy see": "VA",
}
_COUNTRY_CODES = set(_COUNTRY_NAMES.values())

_US_STATES: dict[str, str] = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT",
    "delaware": "DE", "florida": "FL", "georgia": "GA", "hawaii": "HI",
    "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA",
    "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME",
    "maryland": "MD", "massachusetts": "MA", "michigan": "MI",
    "minnesota": "MN", "mississippi": "MS", "missouri": "MO",
    "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM",
    "new york": "NY", "north carolina": "NC", "north dakota": "ND",
    "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT",
    "virginia": "VA", "washington": "WA", "west virginia": "WV",
    "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
}
_US_STATE_CODES = set(_US_STATES.values())

_CA_PROVINCES: dict[str, str] = {
    "ontario": "ON", "quebec": "QC", "québec": "QC",
    "british columbia": "BC", "alberta": "AB", "manitoba": "MB",
    "saskatchewan": "SK", "nova scotia": "NS", "new brunswick": "NB",
    "newfoundland and labrador": "NL", "newfoundland": "NL",
    "prince edward island": "PE", "northwest territories": "NT",
    "nunavut": "NU", "yukon": "YT",
}
_CA_PROVINCE_CODES = set(_CA_PROVINCES.values())

# Small set of cities whose country is unambiguous in job-posting practice.
# Used only to fill country_code when no explicit country evidence exists and
# to disambiguate the DE/CA region tokens. "Cambridge" is excluded (UK/US).
_CITY_COUNTRY: dict[str, str] = {
    "berlin": "DE", "munich": "DE", "münchen": "DE", "hamburg": "DE",
    "frankfurt": "DE", "cologne": "DE", "köln": "DE", "stuttgart": "DE",
    "düsseldorf": "DE", "dusseldorf": "DE", "leipzig": "DE", "dresden": "DE",
    "hannover": "DE", "hanover": "DE", "nuremberg": "DE", "nürnberg": "DE",
    "london": "GB", "manchester": "GB", "edinburgh": "GB", "glasgow": "GB",
    "birmingham": "GB", "leeds": "GB", "bristol": "GB", "oxford": "GB",
    "dublin": "IE", "cork": "IE", "galway": "IE",
    "paris": "FR", "lyon": "FR", "marseille": "FR", "toulouse": "FR",
    "amsterdam": "NL", "rotterdam": "NL", "utrecht": "NL", "eindhoven": "NL",
    "madrid": "ES", "barcelona": "ES", "valencia": "ES", "seville": "ES",
    "milan": "IT", "rome": "IT", "turin": "IT", "bologna": "IT",
    "zurich": "CH", "zürich": "CH", "geneva": "CH", "bern": "CH",
    "vienna": "AT", "wien": "AT", "graz": "AT", "salzburg": "AT",
    "brussels": "BE", "antwerp": "BE", "ghent": "BE",
    "stockholm": "SE", "gothenburg": "SE", "göteborg": "SE", "malmö": "SE",
    "copenhagen": "DK", "københavn": "DK", "aarhus": "DK",
    "oslo": "NO", "bergen": "NO", "trondheim": "NO",
    "helsinki": "FI", "tampere": "FI", "espoo": "FI",
    "warsaw": "PL", "warszawa": "PL", "krakow": "PL", "kraków": "PL",
    "wroclaw": "PL", "wrocław": "PL", "gdansk": "PL", "gdańsk": "PL",
    "poznan": "PL", "poznań": "PL",
    "prague": "CZ", "praha": "CZ", "brno": "CZ",
    "budapest": "HU", "lisbon": "PT", "lisboa": "PT", "porto": "PT",
    "athens": "GR", "thessaloniki": "GR",
    "bucharest": "RO", "bucurești": "RO", "cluj-napoca": "RO",
    "sofia": "BG", "zagreb": "HR", "belgrade": "RS", "beograd": "RS",
    "bratislava": "SK", "ljubljana": "SI", "vilnius": "LT", "riga": "LV",
    "tallinn": "EE", "reykjavik": "IS", "reykjavík": "IS",
    "luxembourg": "LU", "valletta": "MT", "nicosia": "CY",
    "kyiv": "UA", "kiev": "UA", "lviv": "UA", "odesa": "UA", "odessa": "UA",
    "istanbul": "TR", "ankara": "TR", "izmir": "TR",
    "toronto": "CA", "vancouver": "CA", "montreal": "CA", "montréal": "CA",
    "ottawa": "CA", "calgary": "CA", "edmonton": "CA", "winnipeg": "CA",
    "waterloo": "CA", "quebec city": "CA", "halifax": "CA",
    "sydney": "AU", "melbourne": "AU", "brisbane": "AU", "perth": "AU",
    "adelaide": "AU", "canberra": "AU",
    "auckland": "NZ", "wellington": "NZ", "christchurch": "NZ",
    "singapore": "SG", "tokyo": "JP", "osaka": "JP", "kyoto": "JP",
    "bangalore": "IN", "bengaluru": "IN", "mumbai": "IN", "delhi": "IN",
    "new delhi": "IN", "hyderabad": "IN", "pune": "IN", "chennai": "IN",
    "gurgaon": "IN", "gurugram": "IN", "noida": "IN", "kolkata": "IN",
    "ahmedabad": "IN", "jaipur": "IN", "kochi": "IN", "indore": "IN",
    "tel aviv": "IL", "jerusalem": "IL", "haifa": "IL",
    "dubai": "AE", "abu dhabi": "AE",
    "são paulo": "BR", "sao paulo": "BR", "rio de janeiro": "BR",
    "mexico city": "MX", "ciudad de méxico": "MX", "guadalajara": "MX",
    "buenos aires": "AR", "córdoba": "AR", "cordoba": "AR",
    "santiago": "CL", "bogotá": "CO", "bogota": "CO", "medellín": "CO",
    "medellin": "CO", "lima": "PE", "quito": "EC", "montevideo": "UY",
    "seoul": "KR", "busan": "KR", "shanghai": "CN", "beijing": "CN",
    "shenzhen": "CN", "guangzhou": "CN", "hangzhou": "CN",
    "hong kong": "HK", "taipei": "TW", "manila": "PH", "cebu": "PH",
    "jakarta": "ID", "ho chi minh city": "VN", "hanoi": "VN",
    "bangkok": "TH", "kuala lumpur": "MY", "karachi": "PK", "lahore": "PK",
    "islamabad": "PK", "dhaka": "BD", "colombo": "LK", "kathmandu": "NP",
    "lagos": "NG", "abuja": "NG", "nairobi": "KE", "accra": "GH",
    "cairo": "EG", "casablanca": "MA", "tunis": "TN", "algiers": "DZ",
    "cape town": "ZA", "johannesburg": "ZA", "durban": "ZA", "pretoria": "ZA",
    "new york": "US", "new york city": "US", "nyc": "US", "san francisco": "US",
    "seattle": "US", "austin": "US", "boston": "US", "chicago": "US",
    "los angeles": "US", "denver": "US", "atlanta": "US", "miami": "US",
    "houston": "US", "dallas": "US", "portland": "US", "san diego": "US",
    "san jose": "US", "phoenix": "US", "philadelphia": "US", "nashville": "US",
    "charlotte": "US", "detroit": "US", "minneapolis": "US", "pittsburgh": "US",
    "raleigh": "US", "salt lake city": "US", "las vegas": "US",
    "washington dc": "US", "washington, dc": "US",
}

_REMOTE_RE = re.compile(r"\bremote\b|\bwork\s+from\s+home\b|\bwfh\b|\btelecommut\w*", re.I)
_HYBRID_RE = re.compile(r"\bhybrid\b", re.I)
_ONSITE_RE = re.compile(r"\bon[-\s]?site\b|\bin[-\s]?office\b|\boffice[-\s]based\b", re.I)
_MARKER_RE = re.compile(
    r"\bremote\b|\bhybrid\b|\bon[-\s]?site\b|\bin[-\s]?office\b"
    r"|\boffice[-\s]based\b|\bwork\s+from\s+home\b|\bwfh\b|\btelecommut\w*",
    re.I,
)
_PAREN_RE = re.compile(r"\(([^()]*)\)")
_SEPARATORS = " \t,;-\u2013\u2014/|•·"


def remote_signal_from_text(text: str | None) -> RemoteStatus | None:
    """Remote/hybrid/onsite signal from free text; None = no marker."""
    if not text:
        return None
    signals: set[RemoteStatus] = set()
    if _REMOTE_RE.search(text):
        signals.add(RemoteStatus.REMOTE)
    if _HYBRID_RE.search(text):
        signals.add(RemoteStatus.HYBRID)
    if _ONSITE_RE.search(text):
        signals.add(RemoteStatus.ONSITE)
    if not signals:
        return None
    if len(signals) > 1:
        return RemoteStatus.UNKNOWN  # conflicting markers: honest unknown
    return signals.pop()


def parse_remote_raw(value: str | None) -> RemoteStatus | None:
    """Explicit remote_raw field value; None = unrecognized (fall through)."""
    if not value or not value.strip():
        return None
    compact = re.sub(r"[-_\s]+", "", value.strip().casefold())
    if compact in {"remote", "fullyremote", "workfromhome", "wfh", "remotework", "yes", "true"}:
        return RemoteStatus.REMOTE
    if compact in {"hybrid", "partlyremote", "partiallyremote", "hybridremote"}:
        # "hybridremote" names hybrid work; keep it hybrid, not a conflict.
        return RemoteStatus.HYBRID
    if compact in {"onsite", "inoffice", "office", "officebased", "inperson"}:
        return RemoteStatus.ONSITE
    if compact in {"no", "false"}:
        return RemoteStatus.UNKNOWN  # not-remote does not prove onsite
    return remote_signal_from_text(value)


def _key(token: str) -> str:
    return " ".join(token.strip().strip(".").casefold().split())


def _country_from_token(token: str) -> str | None:
    key = _key(token)
    if key in _COUNTRY_NAMES:
        return _COUNTRY_NAMES[key]
    upper = token.strip().upper()
    if len(upper) == 2 and upper in _COUNTRY_CODES:
        return upper
    return None


def _strip_markers(text: str) -> str:
    """Remove remote/hybrid/onsite markers, keeping the geographic remainder."""

    def _paren(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        if not inner or _MARKER_RE.fullmatch(inner):
            return " "
        return f", {inner}"

    work = _PAREN_RE.sub(_paren, text)
    work = _MARKER_RE.sub(" ", work)
    work = re.sub(r"\bonly\b", " ", work, flags=re.I)
    return work.strip(_SEPARATORS)


def _parse_single(
    token: str, *, remote: bool = False
) -> tuple[str | None, str | None, str | None]:
    key = _key(token)
    if key in _CITY_COUNTRY:
        return token, None, _CITY_COUNTRY[key]
    if key in _US_STATES:
        return None, token, "US"
    if key in _CA_PROVINCES:
        return None, token, "CA"
    upper = token.strip().upper()
    country = _country_from_token(token)
    if len(upper) == 2 and upper in _US_STATE_CODES:
        # Codes like IN/CA/DE are both a US state and a country. After a
        # remote marker ("Remote - IN") the country reading wins; alone the
        # token stays an unresolved region rather than a guessed country.
        if upper in _COUNTRY_CODES:
            return (None, None, upper) if remote else (None, token, None)
        return None, token, "US"
    if country:
        return None, None, country
    if upper in _CA_PROVINCE_CODES:
        return None, token, "CA"
    if re.fullmatch(r"[A-Z]{2,6}", upper) and token.strip() == upper:
        return None, None, None  # macro region acronym (EMEA, APAC, ...), not a city
    return token, None, None


def _parse_pair(city: str, other: str) -> tuple[str | None, str | None, str | None]:
    city_country = _CITY_COUNTRY.get(_key(city))
    other_key = _key(other)
    other_upper = other.strip().upper()
    # A code equal to the known city's country is that country, not a
    # same-coded US state (Berlin, DE; Bangalore, IN; Toronto, CA).
    if city_country and other_upper == city_country:
        return city, None, city_country
    if other_key in _COUNTRY_NAMES:
        return city, None, _COUNTRY_NAMES[other_key]
    if other_key in _US_STATES or other_upper in _US_STATE_CODES:
        return city, other, "US"
    if other_key in _CA_PROVINCES or other_upper in _CA_PROVINCE_CODES:
        return city, other, "CA"
    country = _country_from_token(other)
    if country:
        return city, None, country
    return city, other, city_country


def parse_location(location_raw: str | None) -> LocationResult:
    """Split a raw location string; unparseable parts stay null, raw is kept."""
    if not location_raw or not location_raw.strip():
        return LocationResult(None, None, None, None)
    text = " ".join(location_raw.split())
    signal = remote_signal_from_text(text)
    work = _strip_markers(text)
    if not work:
        return LocationResult(None, None, None, signal)
    segment = re.split(r"[|;]|\s+or\s+", work, flags=re.I)[0].strip(_SEPARATORS)
    if not segment:
        return LocationResult(None, None, None, signal)
    if "," in segment:
        parts = [p.strip() for p in segment.split(",") if p.strip()]
    else:
        parts = [p.strip() for p in re.split(r"\s+[-\u2013\u2014]\s+", segment) if p.strip()]
    if not parts:
        return LocationResult(None, None, None, signal)
    if len(parts) == 1:
        city, region, country = _parse_single(
            parts[0], remote=signal is RemoteStatus.REMOTE
        )
    elif len(parts) == 2:
        city, region, country = _parse_pair(parts[0], parts[1])
    else:
        city = parts[0]
        country = _country_from_token(parts[-1])
        if country:
            region = ", ".join(parts[1:-1]) or None
        else:
            region = ", ".join(parts[1:])
            country = _CITY_COUNTRY.get(_key(city))
    return LocationResult(city, region, country, signal)


__all__ = ["LocationResult", "parse_location", "parse_remote_raw", "remote_signal_from_text"]
