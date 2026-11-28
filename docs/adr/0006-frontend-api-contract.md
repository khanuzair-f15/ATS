# ADR 0006 — Public API contract, Next.js frontend, and publication policy

- **Status:** Accepted (backend implementation only)
- **Date:** 2026-11-28
- **Deciders:** project owner (architecture direction), engineering (contract and frontend design)
- **Supersedes:** the Jinja server-rendered UI planned in `plans/jobindex-blueprint.md` §4 and `docs/adr/0001-tech-stack.md` §Supporting decisions (UI row)
- **Affects:** `docs/openapi.yaml` (new), `plans/jobindex-blueprint.md` §4, `docs/adr/0001-tech-stack.md`, `docs/adr/0004-search.md`, `docs/README.md`, `README.md`, `plans/MUTATIONS.md`
- **Scope:** Contract and documentation only. No API handler implementation, no frontend implementation, no migrations, no deployment.

---

## 1. Decision

**Adopt a versioned public API contract (`docs/openapi.yaml`) backed by the existing FastAPI backend and existing Supabase PostgreSQL database, with an independently replaceable Next.js frontend.**

| Concern | Decision |
|---|---|
| Backend | Existing FastAPI (Python 3.12), unchanged for this decision |
| Database | Existing Supabase PostgreSQL 16 (`pg_trgm`, `unaccent`, `pgcrypto`) |
| Frontend | Next.js (React), independently replaceable |
| Hosting | Vercel + Supabase only |
| Deployment topology | Separate frontend and backend Vercel projects |
| Search engine | Postgres FTS + `pg_trgm` only — no new external search engine or hosting service |
| Schema migrations | None without demonstrated query-performance requirements; additive migrations only when measured query plans establish a requirement |
| UI templating (original plan) | Jinja server-rendered UI — **departed** (see §2) |

This approval covers architecture and contract preparation only, not deployment or public content publication.

---

## 2. Departure from the original Jinja frontend plan

The original plan (`plans/jobindex-blueprint.md` §4, `docs/adr/0001-tech-stack.md` §Supporting decisions) specified a server-rendered minimal Jinja UI with no SPA build step, on the grounds of simplicity and handoff.

**Amended decision:** Replace the Jinja UI plan with a Next.js frontend, independently replaceable, owned by the frontend project. The backend remains FastAPI and is not required to render any HTML.

### Maintainability benefits

- **Independent replaceability:** The frontend is a separate Vercel project with its own build and deploy. It can be redesigned, rebuilt, or swapped without touching FastAPI, the database schema, extraction workers, or the public API contract.
- **Centralized design tokens and global theme** (`apps/web/styles/tokens.css`, `apps/web/config/branding.ts`) make a full visual redesign possible by editing token values and branding config rather than hunting duplicated styles.
- **Separation of concerns:** Typed API client and response models (`apps/web/lib/api/`) are separate from presentation; search state and business logic (`apps/web/features/search/`) are separate from UI components (`apps/web/components/`). No database queries and no extraction logic live inside UI components.
- **Reusable, independently editable presentation components** (`ui/`, `layout/`, `jobs/`, `search/`) with no unnecessary hardcoded styling or duplicated components.
- **Customization documentation** (`apps/web/README.md`) tells a maintainer exactly which files to touch for a redesign.

### Deployment trade-offs

- **Two Vercel projects** (frontend + backend) instead of one monolithic deployment: more configuration to manage, two domains to secure, and cross-origin considerations that must be resolved with fixed forwarding to the backend origin (§7). The frontend calls its own API routes, which forward only to approved public `GET /v1/*` backend endpoints; the browser never calls the backend or Supabase directly.
- **Build step introduced:** A SPA-style frontend adds a build/CI step that the Jinja plan avoided. This is accepted because the project owner explicitly requires an easy-to-modify, easy-to-replace frontend.
- **Loss of server-rendered simplicity:** The backend no longer owns the UI; the frontend must consume `/v1/*` over HTTP. The API contract (`docs/openapi.yaml`) becomes the hard boundary, which is intentional — it protects the backend from frontend churn.

### Acceptance criterion (preserved)

> A complete visual redesign must be possible without modifying FastAPI, the database schema, extraction workers, or the public API contract.

---

## 3. Frontend maintainability design

Proposed organization (adjusted to repository conventions where justified):

```
apps/web/
  app/              # Next.js App Router routes and page shells
  components/
    ui/             # Primitive, theme-driven presentational components (button, input, card, pill, pagination)
    layout/         # Shell, header, footer, grid
    jobs/           # Job cards, job detail, source attribution
    search/         # Search form, filters, results list, no-results state
  features/
    search/         # Search state, business logic, API client invocation (no presentation)
  styles/
    tokens.css      # Centralized design tokens (color, type, spacing, radius, shadow)
  config/
    branding.ts     # Centralized branding configuration (name, logo, colors, URLs)
  lib/
    api/            # Typed API client + response models (generated/hand-maintained to match docs/openapi.yaml)
  types/            # Shared TypeScript types mirroring the OpenAPI schemas
  tests/            # Mock-API component tests + independent component tests
  README.md         # Frontend customization documentation
```

### Design rules

1. **Independently editable presentation components** — each visual piece lives in one place; a redesign edits components and tokens, not scattered inline styles.
2. **Centralized design tokens and global theme** — all color, typography, spacing, radius, and shadow values derive from `styles/tokens.css`; no magic numbers in components.
3. **Centralized branding configuration** — product name, logo, brand colors, and public URLs live in `config/branding.ts`.
4. **Reusable job cards, search controls, filters, navigation, pagination** — built once in `components/`, composed in `app/`.
5. **Separate typed API client and response models** — `lib/api/` holds the client and types mirroring `docs/openapi.yaml`; the contract is the source of truth.
6. **Separate search state and business logic from presentation** — `features/search/` owns filters, sorting, cursor handling, polling, and reconciliation; components only render.
7. **No database queries inside UI components** — all data access goes through the typed API client.
8. **No extraction logic inside the frontend** — extraction is a backend/worker concern; the frontend only displays indexed results.
9. **No unnecessary hardcoded styling or duplicated components** — styles flow from tokens; repeated UI is one component.
10. **Clear frontend customization documentation** — `apps/web/README.md` documents the redesign path and the acceptance criterion.

### Frontend customization test strategy

- **Mock API responses:** `tests/` contains fixture responses matching `docs/openapi.yaml` schemas (`JobPage`, `JobDetail`, `SourceList`, `CoverageReport`, error shapes). Components and search logic are tested against these fixtures, never against a live backend.
- **Independent component testing:** Each component in `components/ui/`, `components/jobs/`, `components/search/` is tested in isolation with its own props, including empty, error, loading, and long-list states.
- **Contract conformance:** Tests assert that request/response shapes match `docs/openapi.yaml`; any contract change breaks the frontend tests first, preventing silent drift.
- **Redesign safety:** A visual redesign is verified by running the component test suite against unchanged mock responses; passing tests mean presentation changed without contract or behavior change.

---

## 4. Visibility and publication policy

**Canonical visibility predicate (used identically for listing and direct detail requests).**
A canonical job is publicly visible only when ALL of the following hold:

| Rule | Detail |
|---|---|
| Canonical job status is open | `job.status = 'open'` and `job.is_canonical = true`. Closed, stale, unverified jobs return 404. |
| Job is the designated canonical record | Exactly one member per `job_cluster` is `is_canonical = true`; the canonical record is the designated representative. |
| Canonical origin independently satisfies the publication policy | The canonical origin source/platform must independently satisfy the deny-by-default publication allowlist; an approved alias or occurrence must **not** cause an unapproved or synthetic canonical record to become visible. |
| At least one eligible live occurrence | At least one live (`is_live = true`) occurrence exists with an approved application URL. |
| Synthetic validation records excluded | Synthetic validation records are excluded from public results. |
| Every occurrence independently allowlisted | Each occurrence is independently checked against the publication allowlist; no occurrence bypasses the check. |

**Deny-by-default source publication allowlist.** No source is published unless explicitly approved. Extraction ≠ publication.

| Rule | Detail |
|---|---|
| Figma & Boulevard | Publication approval **pending** — neither source is activated for public publication; both excluded from public results. |
| Synthetic examples | Synthetic contract examples and local test fixtures are used for development only; never exposed publicly. |
| Synthetic validation records | Excluded from public results. |
| Public results | Eligible open canonical jobs only. |
| Eligibility | At least one approved live occurrence with an acceptable application link. |
| Attribution | Approved multi-source attribution preserved; every place a job was shown and every apply link retained. |
| Historical attribution | Approved historical sources appear as **inactive**, without actionable historical application links. Inactive occurrences return null or empty application-link fields. |
| Excluded from public listing/detail | Closed, stale, unverified jobs. |
| Never exposed | Original descriptions, HTML, raw payloads, private evidence, operational metadata, internal UUIDs or private operational metadata. |

### Description-based search restriction

Description-based keyword search (`q`) remains subject to content-policy approval. It must **not** silently enable matching against restricted employer-authored description text through the existing `search_tsv` column, and ordinary keyword searches must **not** be rejected with 400 or 403 merely because description-based search is unavailable.

- Until content-policy approval, `q` matches against approved indexed text only
  (title, company, structured location, raw location). Restricted description text is
  excluded from both matching and relevance ranking.
- A valid keyword query with no approved matching field match returns HTTP 200 with
  an empty result set. Free-text description queries are unavailable for restricted
  content; users get title/company/location matching only until approval.
- The `search_tsv` generated column and its GIN index remain defined (per
  `docs/schema.md` §5 and ADR 0004) but are not used to match restricted description
  text. No new index is added for restricted text; adding one awaits content-policy
  approval and a new ADR.

---

## 5. Pagination guarantees

**Deterministic keyset ordering with signed, versioned cursors.**

| Guarantee | Detail |
|---|---|
| Ordering | Deterministic total ordering. Newest: `sort_at DESC, id DESC`. Relevance: `rank DESC, sort_at DESC, id DESC`. `sort_at = coalesce(posted_at, first_seen_at)` is `NOT NULL` (schema §5). Total and NULL-safe. |
| Relevance requirement | Relevance sort requires a non-empty valid keyword query. |
| Cursor form | Signed, versioned opaque string (e.g. `v1:<base64url(payload)>`). |
| Cursor content | The cursor preserves: version; last sort keys; lossless relevance rank where applicable; normalized filter fingerprint; sort mode; company exact/fuzzy matching decision; publication-policy version or fingerprint; expiry; and an integrity signature. |
| Cursor bounds | Cursor length limited to 2048 characters; decoded payload size is bounded. |
| Rejected cursors | Tampered (bad signature), expired, malformed, oversized and filter-mismatched cursors rejected consistently with `400 Bad Request`. |
| Cursor fingerprint | All query-affecting decisions (filters, sort, limit) are included in the signed payload; a cursor issued for one filter set is invalid for another. |
| Insert-only traversal | Unchanged eligible rows are returned exactly once while new rows are inserted. The cursor is a keyset boundary, not a point-in-time snapshot. |
| Boundary testing | Inserts before and after the cursor boundary are tested to confirm no duplicates or skips. |
| Concurrent updates / no snapshot | Keyset pagination provides no cross-request snapshot; during concurrent updates, closures, and canonical merges, a row may appear on a later page, disappear, or move. This is a documented limitation, not a bug. The API does **not** claim a cross-request historical snapshot or guaranteed stability under concurrent updates, closures and canonical merges. |

## 5.5. Salary semantics

| Rule | Detail |
|---|---|
| Salary fields together | `salary_min`, `salary_currency` and `salary_period` must be supplied together. Invalid or unsupported combinations are rejected with `422 Unprocessable`. |
| Matching | Match only compatible currency and pay period. No currency conversion or annualization is performed. |
| Unknown salary | Null salary means unknown; unknown salary does not mean zero and never matches a salary floor filter. |
| Estimated salaries | Excluded from salary-floor matching by default (`is_estimated`). |
| Decimal precision | Lossless decimal representations preferred over unrestricted floating-point; bounded numeric range per schema. |
| Raw text | Unexamined verbatim salary text is not exposed; `salary.raw` is preserved when supplied but not used for floor matching. |
| Verification | Currency and salary-period values verified against actual schema semantics (`currency` ISO 4217 `^[A-Z]{3}$`; `period` enum `year|month|week|day|hour|unknown`). |

---

## 6. Refresh behavior

**Five-second frontend polling policy.**

| Rule | Detail |
|---|---|
| Poll target | Already indexed data only. |
| Extraction | The frontend never triggers extraction. |
| Preserved state | Filters, sorting, scroll position, and keyboard focus are preserved across polls. |
| Concurrency | Avoid concurrent polling requests (one in flight at a time). |
| Visibility | Pause polling when the tab is hidden (`visibilitychange`). |
| Error handling | Apply error backoff and honor `Retry-After`. |
| Reconciliation | Results reconciled using canonical IDs so a job is not shown twice. |
| First page | Automatically refreshed when appropriate. |
| Active interaction | During active interaction, display a new-results notification instead of disrupting the user (no silent replace, no scroll jump). |
| Deeper pages | Do not reset deeper-page cursors. |
| New job visibility | An eligible newly indexed job that belongs on the current first page becomes visible or is announced within two successful five-second polling intervals. |

**UI polling frequency ≠ extraction frequency.** The five-second poll is a frontend UI refresh of already-indexed data. Extraction (indexing new jobs) is a backend/scheduler concern with its own, much lower frequency and is never triggered by the frontend.

---

## 7. Security and deployment

| Control | Detail |
|---|---|
| Search DB credentials | Independent read-only credentials for the search path only; the search role cannot write. Extraction credentials and write functionality remain separate and unchanged and are not used by the search path. |
| Search-role privilege boundaries | The search role has `SELECT` only on public search tables; no `UPDATE`/`DELETE`; no access to operational tables (`fetch_run`, `source_run_queue`, `change_event`) beyond what `GET /v1/*` needs. |
| Search DB role | The search database role is read-only for the search path only, not the entire FastAPI service. Search privileges are restricted to necessary columns or reviewed projections; no access to restricted descriptions, raw payloads or operational tables. |
| Caching | Any caching must account for environment, publication policy and normalized search parameters. Publication revocation must invalidate affected cached results. |
| Vercel + Supabase only | Vercel + Supabase are the only infrastructure providers. No deployment or infrastructure configuration changes in this phase. |
| Query statement timeout | A per-statement timeout bounds any public query so a heavy filter cannot monopolize the database. |
| Connection limits | The search role/connection pool is capped separately from operational connections. |
| Parameterized queries | All public queries are parameterized; no string interpolation of user input into SQL. |
| Public endpoint abuse protection | Rate limiting per client/IP on `GET /v1/jobs`, `GET /v1/jobs/{id}`, `GET /v1/sources`, `GET /v1/coverage`; `429 Too Many Requests` with `Retry-After`. Rate limiting must work across serverless instances; it must not rely solely on per-process counters. |
| Safe source/apply URL policies | Returned `apply_url` and `source_url` values are validated allow-listed/sanitized absolute URLs; no JavaScript URLs, no open-redirect targets. |
| Fixed same-origin forwarding | The frontend forwards only to the backend origin (a fixed cross-origin target for the separate Vercel frontend project), only to approved public `GET /v1/*` endpoints. "Same-origin" here means the frontend's own API routes, which then call the backend; the browser never calls the backend or Supabase directly. |
| No generic forwarding | No generic proxy to operational endpoints (`POST /api/extract`, `/api/monitoring/*`, admin paths). |
| Server-only secrets | All secrets (API keys, DB credentials, signing keys) live server-side; never bundled with the frontend. |
| Protected Preview boundaries | Preview deployments are protected (authentication/IP allowlist) and never exposed as public search. |
| No browser-direct Supabase access | The browser never talks to Supabase directly; all data flows through the frontend's own API routes → backend → Supabase. |

---

## 8. Performance acceptance criteria

**Preserve the original benchmark:** 500,000 representative job rows in disposable PostgreSQL 16, **p95 < 300 ms** for filtered search queries.

| Element | Specification |
|---|---|
| Measurement boundary | Exact boundaries: (a) database query latency measured inside PostgreSQL via `EXPLAIN (ANALYZE, BUFFERS)` timing; (b) warm API latency measured from request received by FastAPI to response sent, with warm connection pools and cached plans; (c) cold-start API latency measured from a cold process/cold cache; (d) deployed end-to-end latency measured through the deployed frontend → backend → Supabase path. Each boundary is reported separately; no single blended number. |
| Representative workload | Filtered `GET /v1/jobs` queries across keyword, company, location, remote, employment type, salary floor, posted date, sort, and cursor pagination at 500k rows, covering each workload class. |
| Concurrency | Concurrency levels 1 and 8, measured for each workload class. |
| Warm-up | At least 20 warm-up requests per workload class before measurement so caches and plans are representative. |
| Sample size | At least 100 measured requests per workload class to establish a stable p95 (per measurement protocol). |
| Metrics | p50, p95, p99 and error rates reported for each workload class at each concurrency level. |
| Pass/fail | Pass if p95 < 300 ms at 500k rows for the representative workload; fail otherwise. The original 300 ms p95 requirement is not weakened. Ingestion benchmarks are never substituted for search benchmarks. |
| Latency reporting | Database query latency, warm API latency, cold-start API latency, and deployed end-to-end latency reported separately; cold-start and deployed latency reported separately from warm API latency. |
| Indexes | Start with existing indexes. Propose additive migrations only when measured query plans (`EXPLAIN (ANALYZE, BUFFERS)`) establish a requirement; no speculative indexes. |

---

## 9. Consequences

**Positive**
- Hard, versioned API contract protects consumers from frontend churn.
- Frontend is independently replaceable; a full redesign touches only `apps/web/`.
- Deny-by-default publication keeps Figma/Boulevard and unapproved sources out of public results.
- Keyset pagination is correct under insert-only traversal; no duplicates/skips while rows are inserted.
- Security controls (read-only creds, parameterized queries, rate limiting, no browser-direct Supabase) are defined up front.
- 500k / p95 < 300 ms target preserved and measured separately at each layer.

**Negative / trade-offs**
- Two Vercel projects (frontend + backend) increase deployment surface.
- A build step is introduced where the Jinja plan had none.
- Description-based search is restricted until content-policy approval; users lose free-text description matching for restricted content.
- Keyset pagination gives no cross-request snapshot; concurrent updates may shift rows between pages (documented limitation).
- `openapi-spec-validator` is not installed offline; structural validation via PyYAML only (see §10).

---

## 10. Validation

- `docs/openapi.yaml` parses as valid YAML and passes structural checks (4 paths: `/jobs`, `/jobs/{id}`, `/sources`, `/coverage`; all GET; schemas and parameters present).
- `openapi-spec-validator` (Python) version 0.9.0 was installed in an isolated temporary virtual environment outside all ATS worktrees (no project dependency changes). Full OpenAPI 3.0.3 specification validation (`validate_spec`) PASSED. All request and response examples validate against their schemas.
- S4-B5 semantic patch revalidated the specification after targeted corrections (strict `additionalProperties: false` public response schemas, flattened `JobDetail`, bounded decimal `salary_min`, HTTP 400 on `/jobs/{id}` and `/sources`, source/apply URL distinctions). Full OpenAPI 3.0.3 validation re-PASSED after S4-B5.
- Spectral/swagger-cli (Node) is not installed. Validation is limited to `openapi-spec-validator` plus manual semantic checks; full third-party schema validation is deferred to contract review.

---

## 11. Remaining decisions and blockers

1. **Contract review** — `docs/openapi.yaml` must be reviewed before any handler or frontend implementation (required stop point).
2. **Frontend implementation blocker** — Frontend implementation MUST remain blocked until the project owner selects their preferred frontend development skills and explicitly approves implementation. This contract and ADR are architecture/contract preparation only; no frontend implementation is authorized by this ADR.
3. **Content-policy approval** for description-based search (`q`) against `search_tsv` — separate from this approval.
4. **Figma and Boulevard publication approval** — separate from this approval.
5. **Frontend framework choice within Next.js** (App Router vs Pages Router, UI library) — deferred to frontend implementation; not blocked by this contract.
6. **Cross-origin / same-origin forwarding configuration** between the two Vercel projects — deferred to deployment; not part of this contract.
7. **Rate-limit thresholds and `Retry-After` values** — to be set at deployment/operations time.
8. **Performance measurement** — requires a provisioned 500k-row dataset; not run here (no live DB access).
