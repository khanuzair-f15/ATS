# JobIndex

A single, deduplicated, searchable index of job postings harvested from ATS platforms
and job-board software platforms — built to stay current, to never lie about a closed
role, and to be operable by a team that did not write it.

Greenhouse is the first implemented connector; Phase H (2026-12-07) added the S7 C1 tranche (Ashby, Breezy HR, Comeet, Lever.co, Manatal, Personio, Pinpoint, Recruitee, SmartRecruiters, Workable) on a shared generic extraction engine — 11 of 78 platforms implemented, 67 registry-only, hosted activation pending. The Greenhouse official API has been exercised through the queued worker for Boulevard in Preview. The contractual inventory remains 58 ATS and 20 job-board platforms. The S4 backend search foundation (read-only search database session, publication policy, typed search models, signed cursors, and the PostgreSQL query layer) is implemented per `docs/openapi.yaml`; public HTTP routes and the UI remain planned for S4-C2 and the frontend project respectively.

Run `python -m pytest -m "not db"` for offline verification. The native FastAPI entrypoint is `app.py`. Keep Production strategy extraction disabled and schedulers inactive pending operator approval. See [the acceptance audit](S3C2_FINAL_ACCEPTANCE_AUDIT.md) for CI evidence and the Production checklist.

CI status (2026-12-07, checkpoint §31): the first S1 dispatch at `fb0bc62` failed both legs — PG16 on a lint-only E501 (functional results passed: DB 239/239 ×2, offline 1396, migration cycle, readiness/roles) and PG17 at client installation (`postgresql-client-17` unavailable in default apt repos; PG17 functional verification outstanding). A consolidated 3-file operator correction patch (CI-2026-12-07-14/15) is prepared and rehearsed; CI acceptance requires both legs green after the operator push and S1 re-dispatch. S4 remains deferred.

---

## What this repo currently contains

| Path | What it decides |
|---|---|
| `plans/jobindex-blueprint.md` | The build plan: 16 steps, dependency graph, per-wave gates, risks |
| `plans/MUTATIONS.md` | Every change to the plan, with reasons and invariant impact |
| `docs/adr/0001-tech-stack.md` | Python/FastAPI/Postgres/Playwright — options compared, reversal cost |
| `docs/adr/0002-deduplication.md` | Blocking keys, similarity, precision-first thresholds, eval protocol |
| `docs/adr/0003-scheduling-and-queue.md` | Postgres `SKIP LOCKED` queue, refresh tiers, circuit breaker |
| `docs/adr/0004-search.md` | Postgres FTS + `pg_trgm`, ranking, measured triggers to revisit |
| `docs/adr/0005-tenants-and-secrets.md` | Platform coverage (A), tenant discovery (B), 500k benchmark (C), secret handling |
| `docs/schema.md` | `platform`, `source`, `job`, `job_cluster`, `job_occurrence`, `fetch_run`, `change_event` + invariants |
| `docs/platforms.md` | The brief's exact 78 platforms classified by transport, each owned by exactly one wave |
| `docs/brief-platforms.txt` | Frozen verbatim manifest: 58 ATS + 20 board platforms = 78 |
| `docs/openapi.yaml` | Versioned public API contract: `GET /v1/jobs`, `/v1/jobs/{id}`, `/v1/sources`, `/v1/coverage` |
| `scripts/verify_phase0.py` | The inventory gate: manifest ↔ inventory, counts, waves, schema refs |
| `vercel.json` | Vercel FastAPI deployment configuration; `app.py` function duration is capped at 30 seconds for Preview verification |
| `certs/` | Public Supabase CA certificate material and TLS verification documentation; no secrets |
| `IMPLEMENTATION_CHECKPOINT.md` | Authoritative implementation checkpoint (Phases A–H; §21 G8 closeout; §22 overnight 2026-12-07; §25 Phase H execution; §31 first-CI recovery) |
| `integration/evidence/phase-h-2026-12-07/PHASE_H_EXECUTION_REPORT.md` (workspace evidence tree) | Phase H execution report: S7 C1 connectors + generic engine, problem-ID dispositions, updated 78-platform matrix, activation prerequisites and next decisions (U-03/U-04, migrations 0022–0024, U-12, U-08, U-07, benchmark) |
| `integration/evidence/overnight-2026-12-07/OVERNIGHT_HANDOFF.md` (workspace evidence tree) | Overnight 2026-12-07 authoritative handoff: Phase H plan, 78-platform matrix, 819-test verification, defects, 18 decisions U-01…U-18 |
| `HOSTED_DEPLOYMENT_PLAN.md` | Phase G hosted migration/deployment plan and final statuses |
| `PHASE_G_FINAL_REPORT.md` | Phase G final report (G1–G8 verdicts, evidence, promotion prerequisites) |
| `apps/web/` | (planned) Next.js frontend, independently replaceable; see ADR 0006 |

## Platform, tenant, connector, job

These four words are not interchangeable, and most of the scope confusion comes from
mixing them:

- **Platform** — an integration target named in the brief. There are **78 required**
  (58 ATS + 20 job-board software platforms). This is the contractual scope.
- **Tenant** — one employer career site or one board instance powered by a platform.
  One `source` row per tenant.
- **Connector** — one implementation per platform, parameterised by tenant. One
  connector should serve many tenants.
- **Job** — one posting observed at one tenant.

The 20 board platforms are **multi-tenant software** (Niceboard, WP Job Manager,
SmartJobBoard-class), not consumer job boards. LinkedIn, Indeed, Glassdoor,
ZipRecruiter, Monster, Dice, SimplyHired, Wellfound and YC are not in the brief and are
not in scope.

## Read in this order

1. `plans/jobindex-blueprint.md` §1 (invariants) — these are the rules that make the
   dataset trustworthy.
2. `docs/schema.md` §11 (closure state machine) — the requirement most job indexes get
   wrong.
3. `docs/openapi.yaml` — versioned public API contract (`/v1/jobs`, `/v1/jobs/{id}`,
   `/v1/sources`, `/v1/coverage`), contract-first before any handler.
4. `docs/adr/0006-frontend-api-contract.md` — frontend, publication, pagination,
   refresh, security, and performance decisions (Accepted for backend implementation only; frontend implementation remains blocked pending owner approval).
5. `docs/adr/0005-tenants-and-secrets.md` §Context — why 78 platforms, 8–10k tenants and
   500k jobs are three separate objectives.
6. `docs/platforms.md` §3 — the forecast: 52 of 78 with live evidence, 26 named
   outstanding, 0 excluded.

## The three rules that shape everything

1. **A failed fetch is never evidence that a job closed.** Only 404/410, an explicit
   closed marker, or absence from a *successful, complete* listing may close a job.
   Timeouts, 429s, 5xx and partial listings never do. This is enforced by DB
   constraints, a trigger, and a table-driven test suite.
2. **Every source URL survives.** Deduplication merges canonical fields; it never
   deletes an occurrence. A merged job still shows every place it was seen and every
   apply link.
3. **Nothing is claimed working without evidence.** A platform is `verified` only when
   a connector produced real jobs from a real tenant and a `fetch_run` row proves it.
   `outstanding` is an allowed state; overstated is not. A connector existing is never
   `verified`.

## Explicitly out of scope

- Job-seeker features: resumes, matching, alerts, in-app applications.
- Logged-in, paywalled, or auth-bypassed content.
- Consumer job boards not named in the brief (LinkedIn, Indeed, Glassdoor, and the rest).
- Distributed architecture: one region, one Postgres, one worker fleet.
- A production SPA with job-seeker features. The search UI is a Next.js frontend,
  independently replaceable and minimal (see ADR 0006).

## Next milestone

Review the S3 exit criteria and ADR 0006 (contract review), then implement S4 search
contract-first over `docs/openapi.yaml` with the Next.js frontend. The blueprint makes
S5 depend on S4 and S6 depend on S5.

The inventory assigns each platform to one wave. ADR 0005 distinguishes the contractual 78 platforms, the feasibility target of 8,000–10,000 tenants, and the 500,000-job design benchmark.

## Credits

The JobIndex skill dictionary (`data/skill_dictionary/`) is derived in
part from **ESCO version 1.2.1**, published by the European Commission,
and from the **O*NET 31.0 Database** (Technology Skills data) by the
U.S. Department of Labor, Employment and Training Administration
(USDOL/ETA). Both sources are used under the Creative Commons
Attribution 4.0 International (CC BY 4.0) licence; JobIndex has
modified the source material as described in the dictionary release
notes. This service uses the ESCO classification of the European
Commission. O*NET® is a trademark of USDOL/ETA. Full attribution,
licence terms and the changes indication are in
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

---

## Folder documentation rule (permanent)

Every newly created authored project folder and subfolder must contain its own
`README.md`. This applies to frontend, backend, workers, packages, tests, tools,
scripts, configuration and documentation directories.

Each directory README must document:

1. Purpose and responsibilities.
2. Files contained in that directory.
3. Subdirectories and their responsibilities.
4. How the directory's components work.
5. Dependencies and interfaces.
6. Relevant configuration.
7. Usage, development and testing instructions.
8. Known limitations and useful maintenance information.
9. A dated change history describing changes and their reasons.

Whenever a folder's files, responsibilities or interfaces change, update its README
accordingly. Whenever subdirectories are added, removed or reorganized, update the
parent README. Where an existing directory is modified but lacks folder documentation,
add an appropriate README during implementation. Exclude generated, vendor, virtual
environment and cache directories. Never put credentials or sensitive information in
documentation.

Future implementation plans must include folder-level README creation and update tasks.
Propose an automated offline documentation completeness check for future implementation.
