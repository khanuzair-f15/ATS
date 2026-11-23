# Greenhouse public job boards

Greenhouse is registered under `greenhouse`. The inventory describes platforms. Each employer board needs its own source before it can be monitored. The Phase 5A dispatcher continues to use its synthetic extractor.

## Onboard a board

Start with the employer's public HTTPS board at `boards.greenhouse.io/<board>` or `job-boards.greenhouse.io/<board>`. A hosted job link ending in `/jobs/<positive numeric id>` resolves to the same board. The parser accepts lowercase ASCII board slugs with digits, hyphens and underscores. Custom career domains, query strings, embeds, regional hosts and redirects currently require a verified canonical board URL supplied by the operator.

`discover_board(url)` returns a canonical `Tenant`. It validates the URL shape offline. Only a successful public listing establishes that the board exists. After approval, call `await jobindex.db.greenhouse.register_board(session, url)` in a caller-owned transaction. The platform seed must exist. The function returns the source UUID and uses the database's unique platform/tenant constraint to handle repeated or concurrent onboarding. New sources are disabled candidates. Existing source settings are preserved. Onboarding fetches nothing.

## Extract and normalize

Create a context with `await create_connector_context("greenhouse", tenant, str(source_id))`. Inside `async with context`, obtain `get_connector("greenhouse", context)` and call `await connector.list_page(tenant)`. For optional enrichment, pass a returned posting to `await connector.fetch_detail(tenant, posting)`. Use the same source UUID and canonical tenant throughout.

The list request uses `content=true` and one response. Each returned posting carries its platform, board, source UUID and public post ID. Use `(source_id, external_id)` as the occurrence key on every run. Multiple advertisements for one internal job remain distinct. The internal ID may be null for a prospect post. The original application link is data only. Detail requests always use the fixed public API origin.

Description text is extracted from the decoded HTML and escaped for display. Script, style and template content is discarded from the display field. The original JSON, including metadata and HTML, is retained in `raw`. Detail results retain the original listing object in `listing_raw`. Departments, offices, company and both timestamps are available when supplied. An update date never substitutes for a publication date. Missing salary, work arrangement and employment type stay unknown. The connector returns records in memory. It performs no job persistence or closure decisions.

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
