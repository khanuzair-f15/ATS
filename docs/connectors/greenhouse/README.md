# Greenhouse public job boards

Greenhouse is registered under `greenhouse`. The inventory describes platforms. Each employer board needs its own source before it can be monitored. The Phase 5A dispatcher continues to use its synthetic extractor.

## Onboard a board

Start with the employer's public HTTPS board at `boards.greenhouse.io/<board>` or `job-boards.greenhouse.io/<board>`. A hosted job link ending in `/jobs/<positive numeric id>` resolves to the same board. The parser accepts lowercase ASCII board slugs with digits, hyphens and underscores. Custom career domains, query strings, embeds, regional hosts and redirects currently require a verified canonical board URL supplied by the operator.

`discover_board(url)` returns a canonical `Tenant`. It validates the URL shape offline. Only a successful public listing establishes that the board exists. After approval, call `await jobindex.db.greenhouse.register_board(session, url)` in a caller-owned transaction. The platform seed must exist. The function returns the source UUID and uses the database's unique platform/tenant constraint to handle repeated or concurrent onboarding. New sources are disabled candidates. Existing source settings are preserved. Onboarding fetches nothing.

### Manual canonicalisation (custom domains, embeds, regional hosts)

Discovery narrowness is a documented limitation (WS2 D7): `discover_board` accepts only the two hosted shapes above. Boards surfaced through a custom career domain, an embed, a regional host, or a redirect are onboarded by resolving the board token manually:

1. **Find the token.** Inspect the employer's careers page and its job links for `boards.greenhouse.io/<token>`, `job-boards.greenhouse.io/<token>`, an embed URL (`boards.greenhouse.io/embed/job_board?for=<token>`), or `gh_jid` application links. The token is the lowercase board slug.
2. **Verify against the public API.** Request `GET https://boards-api.greenhouse.io/v1/boards/<token>/jobs` (public, no credentials). A 200 response with `jobs` and `meta.total` proves the board exists under that token; a 404 means the token is wrong — do not guess further.
3. **Confirm identity.** Check the returned postings' `company_name` (and titles/locations) against the employer. Tokens are first-come identifiers; a token that resolves to a different employer must never be registered for this source.
4. **Register the canonical URL.** Call `register_board` with `https://job-boards.greenhouse.io/<token>`. The source is created as a disabled candidate like any other onboarding; enabling and validation remain separate reviewed steps.
5. **Record provenance.** Keep the custom-domain → token mapping, the verification date, and the API evidence (job count observed) with the onboarding record, so the canonicalisation can be re-audited. If the employer later migrates boards, repeat from step 1 rather than editing the tenant key in place.

## Extract and normalize

Create a context with `await create_connector_context("greenhouse", tenant, str(source_id))`. Inside `async with context`, obtain `get_connector("greenhouse", context)` and call `await connector.list_page(tenant)`. For optional enrichment, pass a returned posting to `await connector.fetch_detail(tenant, posting)`. Use the same source UUID and canonical tenant throughout.

The list request uses `content=true` and one response. Each returned posting carries its platform, board, source UUID and public post ID. Use `(source_id, external_id)` as the occurrence key on every run. Multiple advertisements for one internal job remain distinct. The internal ID may be null for a prospect post. The original application link is data only. Detail requests always use the fixed public API origin.

Description text is extracted from the decoded HTML and escaped for display. Script, style and template content is discarded from the display field. The original JSON, including metadata and HTML, is retained in `raw`. Detail results retain the original listing object in `listing_raw`. Departments, offices, company and both timestamps are available when supplied. Metadata custom fields matching salary, employment, or workplace names populate the posting's `salary_raw`/`employment_type_raw`/`remote_raw` normalization hints verbatim (WS2 D5). An update date never substitutes for a publication date. Missing salary, work arrangement and employment evidence stays unknown after normalization — never guessed. The connector returns records in memory. It performs no job persistence or closure decisions.

## Reliability and monitoring

Only a fully parsed jobs array whose distinct post count matches `meta.total` produces a terminal page. An explicit empty array with total zero is valid. Identical duplicate posts collapse; conflicting duplicates, truncated listings, malformed JSON and invalid required fields raise errors. Treat any exception as a failed or incomplete run. Never use it as absence evidence. Ordinary pipeline minimum-count and closure rules still apply to successful empty boards.

Requests use the shared rate limiter, timeout, retry classifier and structured logs. Public reads send only user-agent and accept headers, with redirects disabled. Rate limits and transient failures follow the context retry policy. A server delay beyond the local wait budget is returned for later scheduling. Logs use the source ID, tenant and operations `greenhouse.list` and `greenhouse.detail`. Existing monitoring endpoints report persisted runs; this standalone connector and smoke command do not create run history or verified coverage.

## Verification

Run `python -m pytest -q tests/connectors/test_greenhouse.py` offline. The Atlas and Beacon fixtures are synthetic examples. Run `python -m pytest -q tests/db/test_greenhouse_sources.py` against a migrated **disposable PostgreSQL 16 database** for onboarding isolation. CI runs the full database suite twice and compares nine-table snapshots.

After explicit approval of a specific public board, use an installed checkout and run:

```powershell
python scripts/smoke_greenhouse.py --live "https://job-boards.greenhouse.io/<approved-board>"
```

The command lists one board and fetches at most one detail, subject to the SDK retry limit. It prints the board and count. No application submission, database write, scheduler or deployment is involved. Repeat for a second approved board if required for acceptance.

[Greenhouse Job Board API documentation](https://docs.greenhouse.io/job-board)

## S3B database ingestion

The separate persistence entry point is `jobindex.db.greenhouse_ingestion.ingest_greenhouse(session, source_id, connector)`. Supply a Greenhouse connector with its context configured for that source UUID and its canonical board token. Use the source's configured rate limit and concurrency. A reviewed source must be enabled and validated. Disabled or open-circuit health and unexpired backoff exclude a source. The onboarding helper creates a disabled candidate. Neither onboarding nor the synthetic worker calls ingestion.

The function locks the source before fetching the listing. A competing transaction, an active queue claim, an ineligible source, or a mismatched board prevents ingestion. Each admitted attempt creates a standalone fetch run with a null queue ID. The caller owns the transaction and commits promptly after return. A savepoint rolls back jobs, occurrences, audit events, health, and the run together on storage failure or cancellation. A classified upstream failure or partial result returns a run which the caller should commit to retain monitoring evidence. This manual path does not advance queue leases or change scheduling.

A job is identified by its origin source UUID and public post ID. A matching occurrence records the source UUID, post ID, application links, and latest observing run. Internal Greenhouse IDs, the upstream update time, departments, offices, and custom fields are parsed for normalization but not persisted as columns (the raw payload is transient since migration 0016); departments have no canonical column and remain unpersisted. No cross-tenant matching or fuzzy deduplication occurs in this path. Company attribution falls back to the configured source name, then its board token. Published timestamps require an offset.

Normalization (WS2 D5/G3): each posting passes through `normalize_posting`. City/region/country derive from `location.name`, falling back to the first office name when Greenhouse omits it (the verbatim `location_raw` stays as posted). Salary, remote status, and employment type derive from metadata custom fields (e.g. `Salary Range`, `Workplace`, `Employment Type`) and the payload scan; unparseable or absent evidence stays `unknown`/NULL rather than a guess. `company_normalized` is the suffix-stripped canonical form. `content_hash` is computed over the raw fields only (title, company, description, location string, apply URLs, publish time), so normalization backfills and metadata-only changes do not churn hashes for otherwise unchanged postings.

A listing must be full, terminal, internally consistent and at or above the source's expected minimum. A rejected posting vetoes the entire batch. Conflicting duplicate rows count as rejections. Identical duplicates count once. Blocked, failed and partial results leave existing jobs and occurrences untouched. A trusted empty board can be configured with a minimum of zero. On a complete run, an absent origin occurrence becomes non-live. A job with no surviving live occurrence becomes stale. Closing requires another qualifying absence, the database closure view's 72-hour grace period and no live occurrence. Reappearance reopens the same job. A missing occurrence retains its last positive fetch-run attribution.

The returned fetch run exposes discovered distinct IDs (`jobs_found`), inserted (`jobs_new`), materially updated, unchanged, rejected, newly stale and closed counts. A response that cannot be parsed at all has no countable IDs. The source records last attempt, last success, health and consecutive failures. Status, title, company, description, location, publish time, application-link, and normalized-field (company-normalized, city, region, country, remote status, employment type, salary) changes emit per-field events linked to the exact job, occurrence and run. Audit values over 512 UTF-8 bytes are SHA-256 digests to fit the event's indexed value. A metadata change that alters a normalized field counts as an update; metadata that changes nothing canonical does not.

### Disposable staging rehearsal

1. Use a fresh PostgreSQL 16 test database and point `JOBINDEX_DATABASE_URL` at it. Run `python -m alembic upgrade 0021_search_rate_limit_bucket` (never bare `upgrade head`: retired `0018_task_e_eligibility_flag` is a second head by design) and confirm `python -m alembic current` shows `0021_search_rate_limit_bucket`.
2. Run `python -m pytest -q tests/db/test_greenhouse_ingestion.py`. Fixtures supply all upstream responses and require no credentials. Run the full PostgreSQL workflow, including both passes, zero skips, nine-table snapshots and migration downgrade/re-upgrade.
3. Review the fixture results and source configuration before separately authorizing any real-board persistence. No deployment endpoint or schedule invokes this function. The source lock spans the single-board request and bounded SDK retries; use a dedicated short-lived session. This path loads one source's jobs and occurrences into memory.

### Controlled one-time Boulevard run

Use `scripts/ingest_greenhouse_once.py` from an installed checkout. Supply the registered UUID, exact canonical URL, board confirmation and the staging project reference copied independently from the dashboard. The runner checks the configured asyncpg database destination before connecting. It supports a direct Supabase host or a shared Supavisor host with a project-qualified username. Keep the connection string in your existing secure configuration.

Dry-run fetches the public listing in a read-only PostgreSQL transaction and rolls back. Its discovered and rejected counts describe that response. Its write counters are zero and do not predict what a future fetch would change. The earlier count of 12 is an observation, not an acceptance threshold.

Commit mode locks only the approved disabled candidate and temporarily activates it inside the same transaction as ingestion. Before commit it restores disabled/candidate. A classified failed or partial response retains its fetch-run and source-health evidence and exits nonzero. A database exception rolls back the transaction. If the connection fails during commit, check the source and fetch-run history before retrying. Successful invocations print the fetch-run UUID and all seven counters. Each invocation fetches once through the shared connector retry policy.

In PowerShell, with the project environment active and the staging connection already configured:

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
$stageRef = Read-Host 'Staging project reference from the Supabase dashboard'
$boardArgs = @('--source-id', '882427ad-5ea0-4b78-b084-9cb99911f68e',
               '--board-url', 'https://job-boards.greenhouse.io/boulevard',
               '--confirm-board', 'boulevard', '--confirm-project', $stageRef)
python scripts/ingest_greenhouse_once.py @boardArgs
```

Review the preview and obtain separate write authorization. To persist one attempt, run `python scripts/ingest_greenhouse_once.py @boardArgs --commit`. Verify exit code zero, the reported fetch-run UUID and disabled/candidate state. No deployment or scheduler invokes this command.

## S3C strategy capability

The reviewed strategy catalog exposes only the official Greenhouse API. The adapter uses the existing connector, minimum listing count, source attribution checks and posting validation. The strategy manager owns retries for this path. A successful result returns the complete original listing in memory. A blocked, incomplete or exhausted result supplies no inventory. The Boulevard one-time runner continues to call S3B ingestion directly.

See the [connector strategy documentation](../../../src/jobindex/connectors/README.md#selecting-an-extraction-method) for source approvals, failure classification, recovery and monitoring.

## Recorded public listing fixtures

Figma and Boulevard have offline listing fixtures alongside the synthetic Atlas and Beacon cases. The listing request includes `content=true`. The derived JSON envelopes retain real posting identities and use synthetic descriptions, role titles and location labels. They are suitable for connector regression and disposable database tests. Counts of 140 and 11 apply only to these captures. See the [fixture provenance](../../../tests/fixtures/greenhouse/README.md) for timestamps, hashes and privacy treatment.

### Deterministic Offline Replay

**Replay mechanism:** `tools/replay.py` provides `ReplayTransport` (httpx.BaseTransport) that:
1. Loads all fixtures from `tests/fixtures/`
2. Normalizes incoming requests (redacts sensitive params/headers, sorts keys)
3. Matches by SHA-256 hash of normalized request
4. Returns a derived replay envelope with reconstructed headers and synthetic content, not original wire responses

**Supported programmatic interfaces (see `tools/README.md`):**
Use `ReplayTransport` (httpx.BaseTransport) over all fixtures, or `create_replay_context("greenhouse", "figma_list")` for a single-case replay context.

Do not inject private attributes (e.g. `context._client`) into `ConnectorContext`; `_client` is not a supported public interface. For CLI validation run `python -m tools.replay validate` (or `list`); see `tools/README.md` and `tests/connectors/test_capture_replay.py` for the supported capture/replay contract rather than ad-hoc examples.

**Verification:** `python -m tools.replay validate` validates all fixture hashes match manifests.

### Sanitization and Data Minimization

**Automatic redaction (via `capture.py` and `replay.py`):**

| Target | Redaction Rule |
|--------|----------------|
| Query parameters | `token`, `key`, `secret`, `password`, `auth`, `access_token`, `refresh_token`, `api_key`, `client_secret`, `client_id`, `authorization` → `***REDACTED***` |
| Headers | `authorization`, `cookie`, `set-cookie`, `x-api-key`, `x-auth-token`, `proxy-authorization`, `x-csrf-token`, `x-xsrf-token` → `***REDACTED***` |
| JSON body fields | Same parameter names as query params (recursive) |
| URL userinfo | Username/password removed entirely |
| URL fragment | Replaced with `[REDACTED]` |

**Data minimization:**
- Only capture **list page** (one request: `.../jobs?content=true`)
- Do not capture paginated requests (Greenhouse returns all jobs in one response with `content=true`)
- Store only the JSON response body; no HTTP/2 frames, timing, or TLS metadata

### Publication Restrictions

- **Original employer-authored raw captures must remain outside the repository** — not committed to source control
- **Only derived envelopes with synthetic descriptions are published**
- Public posting facts retained per row: post ID, internal job ID, company name, application URL, published/updated timestamps
- Source URLs constructed from board token and posting ID
- Other employer metadata, contacts, and authored copy are omitted
- Role titles, locations, office and department labels are synthetic (array counts preserved)
- Source links and IDs document a dated capture — **do not establish current vacancy status**
