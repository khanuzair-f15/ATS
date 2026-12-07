# jobindex.normalize — Raw Posting → Canonical Fields

**Purpose**: Pure normalization of `RawPosting` into the canonical `job`
columns (contract C-2, `docs/schema.md` §12). No I/O, no database access;
ingestion owns persistence.

**Responsibilities**:
- `NormalizedPosting` — frozen dataclass mirroring the normalized `job` fields
- `normalize_posting(posting, *, company_fallback=None)` — the single entry point
- Salary parsing (`salary.py`) — ranges, currencies, periods, estimated flags
- Location splitting (`location.py`) — city/region/country, remote signals
- Company normalization, employment-type mapping, timestamp parsing,
  HTML→text description conversion (`__init__.py`)

## Honest-null contract

Unavailable or unparseable input normalizes to `None` / `UNKNOWN`, never a
guess. Decisions worth knowing:

- **Salary amounts require currency evidence.** The `job` table CHECK
  `salary_currency_required` forbids amounts without a currency, so a bare
  numeric range (`120000 - 150000`) yields no salary fields rather than
  unpersistable numbers. Conflicting currencies or periods reject the whole
  salary. A currency-backed amount without a period marker keeps
  `SalaryPeriod.UNKNOWN`. `salary_is_estimated` is set only on explicit
  markers (`estimated`, `approx`, `~`, structured flags).
- **Naive timestamps are null.** ISO-8601 requires an offset; epoch
  seconds/ms and RFC 2822 with a zone are accepted and converted to UTC.
  `updated_at_raw` is never used as `posted_at`.
- **Remote/employment inference** uses explicit fields first
  (`remote_raw`, `employment_type_raw`), then unambiguous location/title
  markers. Conflicting markers yield `UNKNOWN`. Title fallback excludes
  bare "contract" ("Contract Manager" is a job function).
- **Location splits** happen only on explicit separators or known patterns.
  Ambiguous two-letter codes (IN/CA/DE: US state vs country) resolve via a
  known city, a remote marker, or stay unresolved.
- **Company** comes from `company_raw`, `company_name`, raw company keys,
  then `company_fallback`. `company_normalized` is casefolded with legal
  suffixes (Inc, LLC, GmbH, …) and punctuation stripped; an unknown company
  stays `""` so dedup can refuse to merge on it.

## Interfaces

```python
from jobindex.normalize import NormalizedPosting, normalize_posting

normalized = normalize_posting(posting, company_fallback=source_company)
```

Reads the C-1 `RawPosting` extension fields defensively via `getattr`, so
it works with postings that predate the extension. Raw salary fallbacks:
structured `salary_min/max/currency/period` keys, salary text keys
(`salary`, `compensation`, …), and Greenhouse-style `metadata` Salary
entries. Description HTML is converted with lxml (script/style dropped),
falling back to a stdlib parser on malformed markup.

## Dependencies

- `jobindex.connectors.base.RawPosting` — input type
- `jobindex.db.enums` — `RemoteStatus`, `EmploymentType`, `SalaryPeriod`
- `lxml` — HTML parsing (already a project dependency)
- Standard library (dataclasses, decimal, datetime, re, html)

## Tests

`tests/test_normalize.py` — salary/location/remote/employment matrices,
honest-null cases, Greenhouse fixture payloads. Pure: no DB, no network.
