# Security findings register — Track F, Workstream C

**Prompt:** JI-PROMPT-2026-12-08-04 (approved 2026-12-08 01:13 IST
with 10 mandatory amendments) · **Workstream:** C (Security) ·
**Date:** 2026-12-08 (IST)
**Method:** static read-only audit of `repo-integration` (`src/`,
`api/`, `app.py`, `migrations/`, `.github/workflows/`,
`pyproject.toml`, `vercel.json`, `certs/`, `supabase/cron.sql`) +
one disposable dependency scan (pip-audit 2.10.1). No hosted system
was contacted; no credential value was read or copied (scans record
file:line + pattern class only). This register records findings; it
does not remediate application code. Remediation ownership is
coordinated with sibling tracks per finding.
**Skills invoked:** @ponytail, @karpathy-guidelines, @supabase
(security checklist), @supabase_postgres_best_practices
(security-rls-basics, security-privileges),
evidence-labelled reporting, integrated state verification — all
available and read. Status words only: pass / fail / partial /
estimated / not measured / blocked.

## Baseline separation

- **Preparation baseline (audited):** local `42d1d16` over
  `15754f5` (checkpoint §36 commit on preserved -06 content).
  Every file:line below describes this code.
- **PERF-preserved CI baseline / Gate 0 pin:** `e17b5633…` —
  established. Preservation + operator pass measured; S1 run
  47900828363 both legs green (247/247 DB tests ×2 per leg);
  Track A final acceptance 2026-12-08 01:21 IST. Checkpoint §37
  is Track A's closure; Track F integration will be §38.
- **Final integrated release candidate:** does not exist yet.
  Every verdict here must be revalidated against the exact
  approved candidate after Tracks B/C/E integration; the
  revalidation trigger column names the event per finding.
- **Deployed revision:** hosted 0021, extraction off, zero
  publication approvals, Preview READY/SSO-protected. Hosted
  verdicts below rest on Phase G evidence (G5 50/50, G7) and are
  labelled as such; nothing hosted was re-measured in this audit.

## Category verdicts

| # | Category | Verdict | Basis (evidence) |
|---|---|---|---|
| 1 | SQL injection | **pass** | All `text()` sites bind parameters (audit/01); the one f-string SQL builder (`cloud/queue.py:68-94`) interpolates only code-constant clauses selected by a bool, values stay bind params; `plainto_tsquery` via SQLAlchemy func binds (`db/search.py:443,1192`); sort is a `Literal` allowlist (`search_models.py:105`) mapped to fixed column expressions (`db/search.py:1194-1201`); no user-controlled identifiers anywhere |
| 2 | SSRF | **partial** | Fetch URLs built from regex-validated slugs/IDs, never payload URLs; all 11 connectors use `public_read` (no credentials, redirects off). Residuals: SEC-16, SEC-17 |
| 3 | Authentication | **partial** | Fail-closed CRON gate re-verified in code (`monitoring.py:141-158`, 503 when unset); cursor HMAC-SHA256 + `compare_digest` + size/expiry/domain checks (`search_cursor.py`). Residual: SEC-04 |
| 4 | Authorization | **partial** | Deny-by-default publication (`publication_policy.py`), reader column matrix + RLS (G5 measured), 0021/0022 self-harden. Residuals: SEC-06, 07, 09, 21, 26–32 |
| 5 | Input validation | **partial** | Search params strictly bounded (q/company/location/platform ≤100, limit 1–50, cursor ≤2048, `extra="forbid"`, salary triple-validation). Residual: SEC-25 |
| 6 | Resource exhaustion | **partial** | Search limiter shared/atomic/fail-closed; statement timeout 10 s; worker 20 s/15 s budgets inside 30 s maxDuration; regexes are flat alternations (no nested quantifiers). Residuals: SEC-02, 11, 12, 18, 24 |
| 7 | Dependency vulnerabilities | **partial** | pip-audit on the resolved set (2026-12-08): project dependencies **pass** (no known vulnerabilities); 12 advisories all in the venv's bundled `pip` 24.0 (SEC-15). No lockfile exists (SEC-13) |
| 8 | Supply-chain security | **partial** | No workflow secrets; CI uses inline disposable credentials only; CA bundle provenance documented + fingerprint re-measured. Residuals: SEC-13, 14 |
| 9 | Sensitive logging | **partial** | Contract error format, no stack/SQL/credential leakage in search paths (`errors.py`); G7 leak scan clean over 174 responses; connector RedactingFilter present. Residuals: SEC-19, 20 |
| 10 | CORS | **pass** | No CORSMiddleware anywhere (audit/10): same-origin API, no browser frontend yet. Decision needed before frontend (SEC-35) |
| 11 | Unsafe external content | **partial** | XML parsers hardened (`resolve_entities=False, no_network=True, load_dtd=False` + DTD-entity rejection, pinpoint/personio); descriptions stored as extracted plain text, never returned by the API; apply URLs policy-validated. Residual: SEC-12 |
| 12 | Resume-data privacy | **not measured** | Track C not landed. Current posture: descriptions/raw payloads never exposed (strict projections, reader matrix excludes description columns; synthetic records excluded by allowlist absence). Pending checks: SEC-34 |

## Findings

Severity rationale: impact × likelihood on the current
SSO-gated, extraction-off deployment, with promotion/activation
consequences stated. "Owner" is the track that schedules
remediation under a future approved prompt; F records and
revalidates.

### SEC-2026-12-08-01 — B3: pooler→database TLS leg is plaintext
- Category: TLS (see TLS_VERIFICATION_MATRIX.md leg 2)
- Evidence: `pg_stat_ssl=false` on pooler backends, measured
  Phase G (checkpoint §20/§21); SSL Enforcement not authorized.
- Severity: **medium** — impact high (role credentials + job data
  in plaintext), likelihood low (requires position inside the
  Supabase network). Promotion-blocking by recommendation:
  enable before promotion or record signed acceptance.
- Status: **fail** · Owner: Uzair decision (U-08), F verifies
- Remediation direction: enable SSL Enforcement in a quiet
  pre-promotion window, then close only on the §5.3-style
  evidence bundle (pg_stat_ssl=true per pool mode, non-SSL
  rejection, smoke checks).
- Revalidation trigger: SSL Enforcement execution; quarterly
  `pg_stat_ssl` spot check thereafter.

### SEC-2026-12-08-02 — B4: session-pooler exhaustion behaviour unproven
- Category: resource exhaustion
- Evidence: G7 measured peak 2/15 limiter backends, 23/60 total;
  >15-concurrent exhaustion not induced hosted; backend-loss
  fail-closed disposable-verified only (checkpoint §20).
- Severity: **medium** — saturation behaviour decides whether a
  burst degrades to 503 (safe) or worse; unproven either way.
- Status: **not measured** · Owner: F (probe), Uzair approves
  hosted execution
- Remediation direction: run the designed probe
  (audit/16-b4-exhaustion-probe-design.md) in Preview before
  public launch.
- Revalidation trigger: probe execution; any pool-mode or
  `max_connections` change.

### SEC-2026-12-08-03 — Database TLS strength is DSN-dependent, not code-enforced
- Category: TLS / configuration
- Evidence: zero ssl handling in `src/` (audit/13); engines pass
  only timeout `connect_args` (`search_session.py:94-105`,
  `session.py:30-34`, `rate_limit.py:147-150`). Leg-1 verify-full
  holds only because operator-entered DSNs carry
  `ssl=verify-full` + `PGSSLROOTCERT`.
- Severity: **medium** — a single mis-entered production DSN
  silently weakens leg 1; no alarm would fire.
- Status: **partial** · Owner: F
- Remediation direction: startup assertion on hosted DSNs
  (require `ssl=verify-full`, CA path resolvable) + wrong-CA
  negative test at promotion.
- Revalidation trigger: production env entry; any DSN change.

### SEC-2026-12-08-04 — CRON secret comparison is not constant-time
- Category: authentication
- Evidence: `monitoring.py:156` uses `token != secret.strip()`;
  the cursor path correctly uses `hmac.compare_digest`
  (`search_cursor.py:71-72`). Fail-closed behaviour itself is
  correct (503 unset / 401 mismatch, re-verified in code).
- Severity: **low** — timing side-channel over a network path
  against a high-entropy secret; practical exploitation is
  implausible, but the fix is one line and the inconsistency is
  needless.
- Status: **partial** · Owner: F
- Remediation direction: `hmac.compare_digest` on encoded bytes.
- Revalidation trigger: wiring/promotion change touching
  monitoring auth.

### SEC-2026-12-08-05 — FastAPI interactive docs exposed by default
- Category: information disclosure / attack surface
- Evidence: `FastAPI(...)` at `api/app.py:82` sets no
  `docs_url`/`redoc_url`/`openapi_url` (audit grep: no other
  site) — `/docs`, `/redoc`, `/openapi.json` are served wherever
  the app is reachable. Today that is SSO-gated Preview only.
- Severity: **medium** — at public launch this publishes the
  full API schema with a try-it-out console against production.
- Status: **partial** (safe today by SSO, unsafe at public
  exposure) · Owner: F / Uzair decision at promotion
- Remediation direction: disable docs in production
  (`docs_url=None` etc.) or gate them behind the cron secret;
  decide explicitly in the promotion bundle.
- Revalidation trigger: promotion; public-exposure step.

### SEC-2026-12-08-06 — Hosted privilege posture is operator-applied, not migration-codified
- Category: authorization / reproducibility
- Evidence: migrations enable RLS + revoke only for 0021/0022
  tables (audit/04b); baseline-table hardening lives in G4 grants
  + G5b SQL (`integration/phase_g/g5b_security_hardening.sql`,
  SHA-256 `544cc32a…`), outside the Alembic lineage. A rebuild
  from migrations alone would not reproduce the G5-measured
  posture (Data API catalog 0, reader matrix, default-privilege
  revokes on tables).
- Severity: **medium** — R3/R4 restore or a fresh project could
  silently serve with pre-hardening exposure (the exact state
  G5 pre-hardening measured as FAIL 43/50).
- Status: **partial** · Owner: F
- Remediation direction: codify G4+G5b as a versioned hardening
  pack with a G5-checker gate in every rebuild/migration runbook;
  consider a hardening migration so lineage self-reproduces.
- Revalidation trigger: hosted 0022–0024 application; any
  restore/rebuild.

### SEC-2026-12-08-07 — Function EXECUTE surface not verified (dispatch RPC exposure)
- Category: authorization
- Evidence: G5b revokes table privileges only; PostgreSQL grants
  EXECUTE on new functions to PUBLIC by default.
  `dispatch_serverless_tasks` (migrations 0004/0009) returns int
  and is SECURITY INVOKER — potentially callable via Data API
  RPC by any EXECUTE holder if the Data API is enabled. Hosted
  function EXECUTE grants were not measured in this audit; G5's
  catalog checks (0) do not by themselves prove the RPC surface.
- Severity: **medium** — unauthenticated task enqueue is an
  abuse/DoS vector (extraction itself stays gated by
  `JOBINDEX_REAL_EXTRACTION=0` + worker auth, which bounds
  impact).
- Status: **not measured** · Owner: F (verify), Uzair approves
  hosted check
- Remediation direction: hosted inventory
  (`has_function_privilege` per role over public functions);
  revoke EXECUTE from PUBLIC/anon/authenticated on operational
  functions; add to quarterly checklist (done in
  CREDENTIAL_AND_HARDENING.md §5).
- Revalidation trigger: hosted verification; every new function.

### SEC-2026-12-08-08 — Cron secret stored as a database GUC readable by every role
- Category: credential storage
- Evidence: `supabase/cron.sql` instructs
  `ALTER DATABASE … SET jobindex.cron_secret=…` and the pg_cron
  job reads it via `current_setting('jobindex.cron_secret')`.
  Custom GUCs set at database level are readable by any
  connected session — including `search_reader` and
  `search_limiter` — so the least-privilege roles can read the
  secret that gates extraction/monitoring.
- Severity: **medium** — a compromised reader/limiter credential
  (the most exposed credentials) escalates to full operator
  API access.
- Status: **fail** (design) · Owner: F
- Remediation direction: move the secret to a store readable
  only by the cron-owning role (restricted table with RLS/grants
  for the cron role only, or Supabase Vault); rotate the secret
  when moving it.
- Revalidation trigger: before extraction activation (the cron
  path becomes live then); secret rotation.

### SEC-2026-12-08-09 — `postgres` owner credential in the operational env (U-15 exception)
- Category: least privilege
- Evidence: `JOBINDEX_DATABASE_URL` uses the owner role for
  `/readyz` + worker (checkpoint §18/§20; WS6 Packet 4). Design
  to replace it: CREDENTIAL_AND_HARDENING.md §3.
- Severity: **medium** — any Vercel-env disclosure yields full
  database ownership; readiness needs no table privilege at all.
- Status: **partial** · Owner: F / Uzair decision (U-15)
- Remediation direction: execute the two-role split
  (readiness + worker roles) at promotion, or record signed
  acceptance of the exception.
- Revalidation trigger: promotion; quarterly env review.

### SEC-2026-12-08-10 — Bypass-token standing rule (carry-forward control)
- Category: credential governance
- Evidence: automation bypass count 0 measured at G7 closeout
  and G8 (checkpoint §20/§21); six pre-existing bypass secrets
  revoked during G7 cleanup, recorded as an authorization
  deviation accepted without retroactive authorization.
- Severity: **info** — control currently holding; recorded so
  it stays a rule, not a memory.
- Status: **pass** · Owner: F
- Remediation direction: none; keep count 0, single-task tokens
  only, independent post-revocation verification.
- Revalidation trigger: quarterly review; any token creation.

### SEC-2026-12-08-11 — PERF-2026-12-07-06: extraction limiter is process-local (cross-reference)
- Category: resource exhaustion / upstream-limit compliance
- Evidence: demonstrated in -06 (§35): TokenBucket state is
  per-process, so multiple workers/contexts can exceed a
  source's aggregate rate. Analysis owned by Track B; not
  duplicated here.
- Severity: **high** as an activation blocker — aggregate
  breaches violate upstream rate limits/ToS and can get source
  access revoked.
- Status: **fail** (aggregate-rate guarantee) · Owner: B
- Remediation direction (Track B): shared limiter, bounded
  concurrency, or explicit per-source acceptance that still
  demonstrates aggregate ≤ authorized limit (amendment 8).
- Revalidation trigger: Track B disposition + aggregate-rate
  proof before extraction activation.

### SEC-2026-12-08-12 — Upstream response size/depth unbounded except one detail path
- Category: resource exhaustion / unsafe external content
- Evidence: only Breezy detail caps bytes
  (`breezyhr.py:40,395`, 5 MB — and the cap is checked after
  `response.content` is fully read). All listing paths call
  `response.json()` / parse `response.content` with no size cap
  (audit/06, audit/11); httpx auto-decompresses gzip, so a
  hostile or compromised upstream (or a platform bug returning
  a huge payload) can exhaust function memory inside the 30 s
  budget. Deeply nested JSON raises RecursionError, classified
  transient — bounded retries, task fails, no crash loop
  (partial mitigation).
- Severity: **medium** — availability of the extraction worker
  and memory pressure at scale; search path unaffected.
- Status: **partial** · Owner: D (connectors) with F review;
  B coordinates deadline interaction
- Remediation direction: stream with a byte cap in
  ConnectorContext (single enforcement point), reject oversize
  as PARSE/PERMANENT; cap JSON depth via size cap.
- Revalidation trigger: connector changes; Track D tranche
  reviews apply the same cap.

### SEC-2026-12-08-13 — No lockfile: dependency resolution floats
- Category: supply chain
- Evidence: `pyproject.toml` declares only `>=` ranges; no
  lockfile in repo (audit/07). CI runs `pip install -e ".[dev]"`
  and Vercel builds resolve fresh each time — the deployed
  dependency set is whatever PyPI serves that day.
- Severity: **medium** — a compromised or breaking upstream
  release enters CI/production without a reviewable diff;
  builds are not reproducible.
- Status: **partial** · Owner: F
- Remediation direction: generate and commit a lockfile
  (hash-pinned), install from it in CI and Vercel; re-run
  pip-audit against the locked set at each update.
- Revalidation trigger: lockfile adoption; every dependency
  update.

### SEC-2026-12-08-14 — GitHub Actions pinned by mutable tags, no permissions block
- Category: supply chain
- Evidence: `actions/checkout@v4`, `actions/setup-python@v5`,
  `actions/upload-artifact@v4` (audit/08); no `permissions:`
  block in either workflow, so the GITHUB_TOKEN takes repo
  defaults. Mitigations measured: no `secrets.` usage anywhere;
  inline credentials are disposable loopback values only
  (audit/08b).
- Severity: **low** — tag mutability + default token scope
  widen CI compromise impact, but CI holds no production
  secrets and produces no deployable artifact today.
- Status: **partial** · Owner: F (operator workflow patch
  route)
- Remediation direction: pin actions by full SHA; add
  `permissions: contents: read` (least privilege) to both
  workflows.
- Revalidation trigger: next operator workflow patch.

### SEC-2026-12-08-15 — pip toolchain advisories; project dependencies clean
- Category: dependency vulnerabilities
- Evidence: pip-audit 2.10.1 over the resolved set
  (audit/07b freeze, 07c/07d results): **12 advisories, all in
  `pip` 24.0** (PYSEC-2026-1795/1796/196/2875/2876/3721, fixes
  25.3–26.2); zero findings in project runtime/dev packages
  (fastapi 0.165.2, sqlalchemy 2.1.10, asyncpg 0.32.0,
  httpx 0.29.0, lxml 6.2.1, pydantic 2.14.4, etc.).
- Severity: **low** — pip is build-time only; CI upgrades pip
  before installing (S1:90, S4:127); Vercel's build pip version
  is not measured.
- Status: **partial** · Owner: F
- Remediation direction: keep CI pip upgrade; once a lockfile
  exists, audit the locked set (incl. build backend
  setuptools>=69 pin review).
- Revalidation trigger: lockfile adoption; quarterly audit.

### SEC-2026-12-08-16 — ConnectorContext latent credential/redirect path
- Category: SSRF / credential leakage (latent)
- Evidence: the shared client is built with
  `follow_redirects=True` and the source Bearer secret injected
  into default headers (`context.py:841-865`); the non-public
  request path uses it as-is. All 11 implemented connectors use
  `public_read=True` exclusively (fresh bare GET, redirects
  off, no credentials — measured by grep), so the risky path is
  currently unreachable from connectors. httpx strips
  Authorization on cross-host redirects, bounding leakage.
- Severity: **low** — latent footgun for the next connector
  author (Track D's 67), not a live exposure.
- Status: **partial** · Owner: D with F review
- Remediation direction: make `public_read` the enforced
  default (or remove the secret from client default headers and
  inject per-request only for authenticated platform APIs).
- Revalidation trigger: each Track D connector review.

### SEC-2026-12-08-17 — No transport-layer private-IP / DNS-rebinding guard
- Category: SSRF
- Evidence: no `ipaddress`/private-range checks in `src/`
  (audit/02). Mitigations by construction: hosts are
  platform-fixed templates; slugs/IDs regex-validated
  (`_BOARD`/`_TENANT_PATTERN` fullmatches, numeric ID checks);
  detail URLs built from tenant + validated IDs, never payload
  text; publication URLs exact-host validated
  (`url_security.py`, single-label tenant suffixes, port 443
  only, userinfo rejected).
- Severity: **low** — rebinding/private-IP reach requires
  platform DNS compromise; the worker has no cloud metadata
  endpoint exposure on Vercel comparable to IMDS.
- Status: **partial** · Owner: D/F
- Remediation direction: optional defense-in-depth resolve-and-
  pin check in ConnectorContext if a future connector ever
  fetches tenant-supplied hosts.
- Revalidation trigger: any connector fetching non-template
  hosts.

### SEC-2026-12-08-18 — Operational engine has no statement timeout
- Category: resource exhaustion
- Evidence: operational engine sets only connect `timeout: 3`
  (`session.py:30-34`); search path has `command_timeout` 10 s
  and strategy worker sets `SET LOCAL statement_timeout`
  (`strategy_worker.py:82`). A hung operational query runs
  until the Vercel 30 s kill, holding its transaction/locks.
- Severity: **low** — worker task deadlines bound the app
  level; the DB-level bound is missing only on the operational
  path.
- Status: **partial** · Owner: B/F
- Remediation direction: add `command_timeout` to the
  operational engine (value coordinated with Track B deadline
  work).
- Revalidation trigger: Track B persistence-deadline
  disposition.

### SEC-2026-12-08-19 — `/readyz` returns the exception class name
- Category: sensitive logging / information disclosure
- Evidence: `api/app.py:113-117` returns
  `detail: type(exc).__name__` and logs the same. Class names
  only (no message/SQL/DSN); G7's 174-response leak scan was
  clean.
- Severity: **info** — negligible disclosure; recorded for
  completeness against G7's scan scope.
- Status: **partial** · Owner: F
- Remediation direction: return a fixed detail string; keep the
  class name in logs only.
- Revalidation trigger: promotion hardening pass.

### SEC-2026-12-08-20 — Retry logger bypasses the redacting filter
- Category: sensitive logging
- Evidence: `RedactingFilter` is attached to per-platform
  connector loggers (`context.py:550-556`); tenacity's
  `before_sleep_log`/`after_log` write to
  `jobindex.connectors.retry` (`context.py:752-760`), which
  carries no filter (parent-logger filters do not apply to
  propagated child records). Connector request/response logs
  include full URLs (`context.py:990-1050`); current connectors
  put no secrets in URLs, and Comeet strips its token param
  (`comeet.py:50`), so today's exposure is tenant slugs only.
  `runtime_trace` explicitly excludes payloads/headers/SQL
  (`runtime_trace.py:81`) — pass.
- Severity: **low** — a future connector with a token-bearing
  URL would log it unredacted via the retry path.
- Status: **partial** · Owner: D/F
- Remediation direction: attach the filter at handler level
  (root connector handler) so every child logger is covered.
- Revalidation trigger: connector logging changes; Track D
  reviews.

### SEC-2026-12-08-21 — `job_closure_candidates` view lacks `security_invoker`
- Category: authorization
- Evidence: view created in migration 0001:374 without
  `security_invoker=true`; PG15+ views otherwise run with owner
  rights. Current exposure is nil (G5b revoked all table
  privileges from Data API roles; view grants follow the same
  revocation set as measured by G5 catalog 0), so this is
  defense-in-depth, not a live hole.
- Severity: **low** · Status: **partial** · Owner: F
- Remediation direction: recreate with
  `security_invoker=true` in the next hardening migration;
  verify closure job still functions under its role.
- Revalidation trigger: hardening migration (SEC-06).

### SEC-2026-12-08-22 — Default localhost DSN with embedded dev credential
- Category: configuration
- Evidence: value-shaped DSN at `settings.py:31` (location
  recorded only; a local-development default). Hosted envs set
  `JOBINDEX_DATABASE_URL` explicitly; if it were missing hosted,
  the app would attempt localhost and `/readyz` would fail
  closed (503) rather than serve.
- Severity: **low** · Status: **partial** · Owner: F
- Remediation direction: remove the credential-bearing default
  (fail closed on missing env, mirroring SearchSettings).
- Revalidation trigger: promotion hardening pass.

### SEC-2026-12-08-23 — Legacy Vercel handler rebuilds query strings unencoded
- Category: input validation
- Evidence: `api/extract.py` `_build_url` interpolates query
  key=value pairs without URL-encoding into the internal ASGI
  request URL. `vercel.json` routes functions through `app.py`
  (direct ASGI), so this handler's reachability in the current
  deployment shape is not measured.
- Severity: **low** — worst case is parameter smuggling into
  the internal request of an already-authenticated endpoint
  family.
- Status: **not measured** (reachability) · Owner: F
- Remediation direction: delete the legacy handler if unused,
  else `urlencode` the reconstruction.
- Revalidation trigger: promotion (confirm single entrypoint).

### SEC-2026-12-08-24 — Expensive-query denial-of-service bounds
- Category: resource exhaustion
- Evidence: keyword search combines `plainto_tsquery` FTS with
  trigram `similarity()` branches (`db/search.py:443,1142-1153`)
  over ≤100-char inputs; bounded by shared 60/min/IP limiter,
  10 s statement timeout, whole-operation deadline
  (`settings.py:96-110`), and pooler connection limits. Hosted
  behaviour under adversarial query mix is not measured (the
  cold relevance timeout is a recorded perf failure, and
  benchmark execution is a separate gate).
- Severity: **low** — bounds exist at every layer; saturation
  degrades to 429/503, not unbounded work.
- Status: **partial** · Owner: F (benchmark workstream)
- Remediation direction: include adversarial-query workloads
  in the hosted benchmark pack; consider per-key concurrency
  caps if measured saturation warrants.
- Revalidation trigger: hosted benchmark execution.

### SEC-2026-12-08-25 — No app-level request-body size limit on authenticated POSTs
- Category: input validation
- Evidence: `monitoring.py:411` reads `request.json()`;
  extract handler reads the full body (`api/extract.py`
  `_read_body`). No app-level cap (audit/05); Vercel's platform
  payload limit is the only bound. All such endpoints require
  the cron secret.
- Severity: **low** — authenticated surface only.
- Status: **partial** · Owner: F
- Remediation direction: reject bodies above a small explicit
  cap (e.g. 64 KiB) before parsing.
- Revalidation trigger: wiring/promotion hardening pass.

### SEC-2026-12-08-26 — F-KS-01: record-backed publication policy not wired into routes
- Category: authorization / activation readiness
- Evidence: WS-D KILL_SWITCH_VERIFICATION.md (SHA-256
  `8366b73f…`) F-KS-01: routes bind empty `default_policy()` at
  all four routes; `load_publication_policy` has no production
  caller. Measured disposable: approve records committed →
  unmodified HTTP search 0 jobs. Fail-closed today.
- Severity: **medium** — no exposure, but every positive-path
  activation claim is blocked, and a rushed wiring change is
  exactly where authorization defects enter.
- Status: **blocked** · Owner: F (activation-prep defect;
  remediation under a future approved prompt, not -04)
- Remediation direction: wire record-loaded policy at the
  dependency seam + re-run WS-D rows 1–3 unmodified.
- Revalidation trigger: wiring change landing.

### SEC-2026-12-08-27 — F-KS-02: search-path URL policies unpopulated
- Category: authorization / activation readiness
- Evidence: WS-D F-KS-02: routes consult per-source
  `SOURCE_URL_POLICIES`, populated by no production code; the
  platform registry (`db/url_policies.py`) serves ingestion
  only. Fresh-process proof: approved source + record policy →
  HTTP 0 jobs (occurrences fail URL validation).
- Severity: **medium** — fail-closed, but F-KS-01's fix alone
  would still publish nothing; wiring both in one change is
  mandatory to avoid a false "wired" claim.
- Status: **blocked** · Owner: F
- Remediation direction: populate per-source policies from the
  platform registry at wiring time; re-run WS-D rows 1–3.
- Revalidation trigger: wiring change landing.

### SEC-2026-12-08-28 — F-KS-03: synthetic validation source is publishable
- Category: authorization
- Evidence: WS-D F-KS-03: no denylist guard in
  `record_publication_decision` / `build_policy_from_records` /
  `resolve_approved_source_ids`; approve record for
  `synthetic-validation` made its job visible (disposable,
  measured). The hosted validation source
  (`greenhouse-__phase5a_cloud_validation__`) is protected today
  only by nobody approving it.
- Severity: **medium** — synthetic/validation data reaching the
  public index undermines result integrity; requires an
  operator-recorded approval, so likelihood is process-bound.
- Status: **fail** (against the "never publishable"
  expectation) · Owner: F
- Remediation direction: code-level denylist for synthetic/
  validation source keys in the recording + resolution path,
  with a regression test; process EXCLUDE as backup only.
- Revalidation trigger: wiring change; any U-03 approval batch.

### SEC-2026-12-08-29 — F-KS-04: `PENDING_PUBLICATION_SOURCES` is informational, not a control
- Category: authorization
- Evidence: WS-D F-KS-04: approve record for `greenhouse/figma`
  approved it despite the pending set (`publication_policy.py:24`
  is consulted by no enforcement path).
- Severity: **low** — U-03 per-source approval is the real
  gate; the risk is a reader mistaking the constant for
  enforcement.
- Status: **partial** · Owner: F
- Remediation direction: either enforce the set in the
  recording path or rename/document it as informational at
  wiring time.
- Revalidation trigger: wiring change.

### SEC-2026-12-08-30 — F-KS-05: disabling a source does not de-publish it
- Category: authorization / operations
- Evidence: WS-D F-KS-05: beta stayed visible with
  `enabled=false` and `tenant_status='candidate'` — by design
  (`source.enabled` is the extraction switch, never a
  publication permission), but operationally dangerous if a
  runbook assumes disable = kill-switch.
- Severity: **medium** — an incident responder disabling
  extraction during a publication incident would leave the
  source public.
- Status: **partial** · Owner: F (runbooks)
- Remediation direction: every activation/incident runbook
  states: **the kill-switch is a revoke record**; disable is
  extraction-only. Consider an operator warning when disabling
  a publication-approved source.
- Revalidation trigger: activation runbook approval.

### SEC-2026-12-08-31 — F-KS-06: stale-policy window depends on wiring choice
- Category: authorization / caching
- Evidence: WS-D §3: per-request record loading measured
  0-request staleness; a cached policy object authorized a
  revoked source until reload; in-flight REPEATABLE READ
  snapshots bound staleness to one attempt.
- Severity: **medium** — a process-cached policy (the current
  `lru_cache` shape) would make revocation wait for redeploy.
- Status: **not measured** (wiring does not exist yet) ·
  Owner: F
- Remediation direction: wiring loads per request (records are
  human-scale) or records a bounded-TTL acceptance with the
  stale window stated.
- Revalidation trigger: wiring change (WS-D row 4 re-run).

### SEC-2026-12-08-32 — F-KS-07: policy loading must not run on the search role
- Category: least privilege (design constraint)
- Evidence: WS-D F-KS-07: `search_reader` gets 42501 on
  `publication_approval_record` (by grant design, migration
  0022). Wiring must load the policy on the operational session
  and pass the object in; granting the reader access would
  widen the most-exposed credential.
- Severity: **low** — constraint is clear and the denial is
  correct; risk is a future "fix" granting reader access.
- Status: **partial** · Owner: F
- Remediation direction: load via operational session (or a
  dedicated minimal policy-reader role with SELECT on the
  records table only — design in CREDENTIAL_AND_HARDENING.md
  §3 spirit); add a regression test asserting reader 42501
  persists after wiring.
- Revalidation trigger: wiring change.

### SEC-2026-12-08-33 — No `Cache-Control: no-store` on search/detail responses
- Category: caching / de-publication completeness
- Evidence: WS-D §3 measured `Cache-Control: None` on search
  and detail responses; no other cache layer in `src/`.
  De-publish is immediate server-side (0-request staleness),
  but client/CDN default caching could retain a pre-revoke
  response outside JobIndex's control.
- Severity: **low** — API clients (no browser frontend yet)
  rarely cache; becomes material at public launch.
- Status: **partial** · Owner: F
- Remediation direction: explicit `no-store` on search/detail
  responses at wiring time.
- Revalidation trigger: wiring change; public launch.

### SEC-2026-12-08-34 — Resume-data privacy: pending integration checks
- Category: privacy
- Evidence: no resume code exists at the baseline (audit/12:
  zero resume references in `src/`/`api/`). Current adjacent
  posture measured: descriptions stored as extracted plain
  text, excluded from the reader column matrix and from every
  API projection (`search_models.py` strict models);
  `search_tsv_approved` excludes description text
  (migration 0010); synthetic records excluded by allowlist
  absence (but see SEC-28).
- Severity: **medium** as an activation gate — resumes are
  personal data; skill-evidence leakage paths (counts, rarity
  weights, metadata) are exactly what Track C M17/M22/M23
  govern.
- Status: **not measured** · Owner: C with F (pending checks
  owned jointly; never passed by inference)
- Pending checks (from WS-D §5 + amendment 4): matched results
  include only publication-approved sources; de-publish removes
  jobs from match results/counts/metadata; pre-revoke match
  cursors fail closed; restricted-source skills never influence
  score/rank/presence/rarity; resume PII retention + deletion
  behaviour; skill-evidence exposure in any API serializer.
- Revalidation trigger: Track C integration (WS-D row 7).

### SEC-2026-12-08-35 — CORS: pass by absence, decision owed before frontend
- Category: CORS
- Evidence: no CORSMiddleware or Access-Control handling
  anywhere (audit/10); the API is same-origin/server-to-server
  today, so browsers receive no CORS grants — the safe default.
- Severity: **info** · Status: **pass** · Owner: Uzair
  decision (frontend phase)
- Remediation direction: when the frontend lands, allowlist
  exact origins (never `*` with credentials); record the
  decision in the frontend prompt.
- Revalidation trigger: frontend implementation.

## Kill-switch cross-reference (WS-D, cited not re-run)

WS-D verification: 48 checks, disposable PG16.15 at 0024,
`03-publication-readiness/KILL_SWITCH_VERIFICATION.md`
(SHA-256 `8366b73f…`). Rows: search **partial**, detail
**partial**, cursors **partial** (all production-wiring
blocked, SEC-26/27), caches **pass** (0-request staleness),
concurrent extraction **pass**, accidental republication
**partial** (SEC-28/29/30), resume-matching **not measured**
(SEC-34). F-KS-01…07 map to SEC-26…32 above. Rows 1–3 upgrade
only on an unmodified-app re-run after wiring lands.

## Counts

35 findings: **1 high** (SEC-11, Track B), **16 medium**,
**15 low**, **3 info**. By status: pass 2, fail 4 (SEC-01,
SEC-08, SEC-11, SEC-28), partial 22, not measured 5 (SEC-02,
07, 23, 31, 34), blocked 2 (SEC-26, 27), estimated 0. No critical
findings: nothing measured gives an unauthenticated remote
attacker data or control on the current SSO-gated,
extraction-off deployment. The promotion/activation-blocking
set is SEC-01, 11, 26, 27, 28, 30, 31 (plus SEC-08 before
activation).

Skipped / not checked: hosted grant/TLS state re-measurement
(blocked — no hosted access authorized; G5/G7 evidence cited
instead); dynamic testing (fuzzing, live SSRF probes) — static
audit only; PG17-specific behaviour (S1 CI covers it);
third-party platform ToS/robots posture (WS-D/Track D scope);
browser/CDN cache behaviour beyond response headers; Vercel
build-environment pip version (SEC-15). Risk: verdicts describe
preparation baseline `42d1d16`; sibling-track integration
(B/C/E) can invalidate individual findings — each carries its
revalidation trigger for the release-candidate pass.
