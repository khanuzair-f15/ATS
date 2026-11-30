<a name="jobindex-top"></a>

<div align="center">

# 🔎 JobIndex

### One job search API. Every result links back to its source.

JobIndex brings vacancies from separate hiring platforms into one PostgreSQL index. A developer can search for a role once, see which sources listed it, and follow an approved application link.

<br/>

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3FCF8E?logo=supabase&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-D71F00?logo=sqlalchemy&logoColor=white)
[![CI workflow](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)][verification]
![Ruff](https://img.shields.io/badge/lint-Ruff-D7FF64?logo=ruff&logoColor=black)
![Mypy](https://img.shields.io/badge/types-Mypy-2A6DB2)
![Status](https://img.shields.io/badge/status-active_backend_development-orange)

<br/>

| 🌐 Registered platforms | 🧩 ATS | 📋 Job boards | ✅ Live connectors | 🧪 Offline tests | 🐘 PG integration tests |
|:---:|:---:|:---:|:---:|:---:|:---:|
| **78** | **58** | **20** | **1** · Greenhouse | **586** passed¹ | **190** passed¹ |

[Browse the search branch][repo] · [API contract][contract] · [Preview run evidence][rehearsal] · [Quickstart](#development-workflow)

</div>

> [!NOTE]
> **Backend in active development.** Greenhouse extraction has been verified with Boulevard. The registry covers 58 ATS and 20 job-board software platforms. Public search uses explicit source approval. The Next.js website and 500K latency benchmark are still ahead.
>
> ¹ Test counts are from the reported development checkpoint. [Verification workflow][verification].

---

<details>
<summary><strong>📑 Table of Contents</strong></summary>

- [Why JobIndex](#why-jobindex)
- [Architecture](#architecture)
- [Ingestion Pipeline](#ingestion-pipeline)
- [Data Model](#data-model)
- [Job Lifecycle](#job-lifecycle)
- [Search](#search)
- [API](#api)
- [Engineering Quality](#engineering-quality)
- [Performance and Scaling](#performance-and-scaling)
- [Tech Stack](#tech-stack)
- [Development Workflow](#development-workflow)
- [Roadmap](#roadmap)
- [Vision](#vision)

</details>

---

<a name="why-jobindex"></a>

## 💡 Why JobIndex

A missing vacancy can mean that the employer closed the role, that its careers site timed out, or that it returned only part of its catalogue. Treating all three alike would hide jobs people can still apply for.

```mermaid
flowchart LR
    Employer["Employer careers listing"] --> Vacancy["One canonical vacancy"]
    Board["Same role on a job board"] --> Vacancy
    Vacancy --> Hit["One search result"]
    Hit --> Links["Eligible original links"]
```

| What developers encounter | How JobIndex handles it |
| --- | --- |
| One role appears at several URLs | A canonical job represents the vacancy. Occurrences retain the listings and their original links. |
| Platforms use different titles, locations and pay formats | Connectors feed a common schema so one set of search filters works across sources. |
| A source stops responding | The worker records the failed fetch. Closing a job requires separate evidence. |

**A run you can inspect.** A queued Preview worker fetched Boulevard’s Greenhouse board through the official API in **579 ms**. It found **11 unchanged jobs**, marked **one** previously seen job stale and closed **zero**. Boulevard’s publication approval is pending, so this run demonstrates ingestion. [Run evidence][rehearsal] · [Greenhouse capture manifest][fixture].

---

<a name="architecture"></a>

## 🏗 Architecture

Solid arrows show the implemented backend path. Dashed arrows show planned integrations and the web client.

```mermaid
flowchart TD
    GH["Greenhouse · Boulevard verified"] --> W["Connector worker"]
    Others["Other platforms in the registry"] -.-> W
    Queue["Extraction queue"] --> W
    W --> Ingest["Normalize and reconcile postings"]
    W --> Health["Fetch outcome and source health"]
    Ingest --> Pg[("PostgreSQL 16 · Supabase")]
    Health --> Pg
    Pg --> API["FastAPI search routes"]
    API -.-> UI["Next.js website · planned"]
```

**Deployment architecture:** Vercel + Supabase. The local search app has an explicit single-process rate limiter. The deployment entry point keeps search unavailable until a shared limiter is implemented. [API runtime guide][api-docs].

---

<a name="ingestion-pipeline"></a>

## ⚙️ Ingestion Pipeline

```mermaid
sequenceDiagram
    participant Q as Queue
    participant W as Worker
    participant C as Connector
    participant S as Source
    participant DB as PostgreSQL
    W->>Q: Claim task and receive ownership token
    W->>C: Request listings for this tenant
    C->>S: Fetch listing page
    S-->>C: Return upstream response
    C-->>W: Return postings and completeness
    alt Successful listing
        W->>DB: Persist job and occurrence observations
        W->>Q: Complete the claimed task
    else Transient source failure
        W->>Q: Record failure for retry
    end
```

The connector owns platform-specific HTTP and parsing. The worker handles persistence and completion. The claim token identifies the current owner when a task is retried. Refresh timing follows each source’s limits. [Greenhouse connector guide][connector].

---

<a name="data-model"></a>

## 🗄 Data Model

```mermaid
erDiagram
    PLATFORM ||--o{ SOURCE : hosts
    SOURCE ||--o{ FETCH_RUN : records
    SOURCE ||--o{ JOB_OCCURRENCE : supplies
    JOB ||--o{ JOB_OCCURRENCE : retains
    JOB_CLUSTER o|--o{ JOB : groups
```

| Project term | Meaning in this repository |
| --- | --- |
| **Platform** | The integration target, such as Greenhouse. One connector can serve many employers. |
| **Source** | One tenant on that platform, such as Boulevard’s Greenhouse board. |
| **Job / cluster** | A job holds the normalized fields, including company. A cluster designates the canonical job when duplicates are grouped. |
| **Occurrence** | Where the posting was seen, with the original URL, application links and liveness. |
| **Fetch run** | The outcome of an extraction attempt for a particular source, including whether its listing was complete. |

[Database schema][schema] · [Database component guide][db-docs].

---

<a name="job-lifecycle"></a>

## ♻️ Job Lifecycle

Selected evidence-driven transitions for a previously observed job:

```mermaid
stateDiagram-v2
    unverified --> open: Detail fetch confirms a live posting
    open --> stale: Missing from a successful complete listing
    stale --> open: Listing reappears
    stale --> closed: Closure evidence meets policy
    open --> closed: Explicit closure or detail HTTP 404 or 410
    closed --> open: Live occurrence returns
```

An upstream timeout, rate limit or partial listing leaves the closure decision pending. In public search, the job must be open and canonical, its origin approved, and at least one live occurrence independently approved with an eligible application URL. [Lifecycle rules][schema] · [Publication policy][policy].

---

<a name="search"></a>

## 🔍 Search

| Find jobs by | Query parameters | Example |
| --- | --- | --- |
| Keywords or company | `q`, `company` | `q=python&sort=relevance` or `company=Boulevard` |
| Location or platform | `location`, `platform` | `platform=greenhouse` |
| Work arrangement or contract | `remote`, `employment_type` | `remote=remote&employment_type=full_time` |
| Salary floor | `salary_min`, `salary_currency`, `salary_period` together | `salary_min=80000&salary_currency=USD&salary_period=year` |
| Posting date | `posted_after` | `posted_after=2026-11-01T00:00:00Z` |
| Order and page size | `sort`, `limit`, `cursor` | `sort=newest&limit=20` |

Keyword search uses PostgreSQL full-text indexes. Company lookup tries an exact normalized name, then uses `pg_trgm` for approximate matches. Relevance ordering requires a keyword. Page size defaults to **20**, with a maximum of **50**. Reuse the same filters with the returned `next_cursor` for the next page. [OpenAPI contract][contract].

---

<a name="api"></a>

## 🌐 API

| Method | Endpoint | What you get |
| :---: | --- | --- |
| GET | `/v1/jobs` | A page of eligible jobs and a next-page cursor |
| GET | `/v1/jobs/{id}` | One canonical job and its eligible source occurrences |
| GET | `/v1/sources` | Approved recruitment sources |
| GET | `/v1/coverage` | Registry, implementation and live-verification counts |
| GET | `/healthz` | Process status and application version |
| GET | `/readyz` | Readiness after a database round trip |

**Try it in PowerShell.** After the [local setup](#development-workflow), the first request works without a database. The search requests use a configured read-only connection and signing secret.

```powershell
$api = 'http://127.0.0.1:8000'
Invoke-RestMethod "$api/healthz"

$page = Invoke-RestMethod "$api/v1/jobs?q=python&sort=relevance&limit=20"
$page.jobs | Select-Object title, company, apply_url

if ($page.jobs.Count -gt 0) {
    $id = $page.jobs[0].id
    (Invoke-RestMethod "$api/v1/jobs/$id").occurrences
}
```

With a configured database and no published matches, the search response has this shape:

```json
{"jobs": [], "next_cursor": null, "page_size": 20, "total_returned": 0}
```

> [!NOTE]
> The default publication allowlist is empty. A successful empty page is expected with that policy. HTTP `503` means the service is unavailable, for example when the reader connection or local limiter configuration is missing. [API guide][api-docs].

---

<a name="engineering-quality"></a>

## ✅ Engineering Quality

| Check | Recorded outcome | Where to inspect it |
| --- | --- | --- |
| Offline regression tests | **586 passed** at the reported checkpoint | [Test guide][test-guide] |
| PostgreSQL integration | **190 passed** in repeated runs | [Verification workflow][verification] |
| S1 PostgreSQL verification | **Run #57 passed** in the reported checkpoint | [Workflow history][actions] |
| Search smoke benchmark | **17 workloads** passed on **2,000 synthetic jobs** | [Workload definitions][workloads] |
| Migrations | Upgrade and reversal verified locally and in CI | [Migrations][migrations] |
| Live connector | Boulevard extraction completed in Preview | [Acceptance audit][rehearsal] |

For a small first test, the route suite exercises the HTTP contract with local test doubles. [Search route tests][api-tests].

---

<a name="performance-and-scaling"></a>

## 📈 Performance and Scaling

At [checkpoint `d337e32`][checkpoint], the loader completed both synthetic datasets.

| Measurement | 10,000 jobs | 50,000 jobs |
| --- | ---: | ---: |
| Dataset generation | ~8.34 s | ~90 s |

```mermaid
xychart-beta
    title "Transaction commit time for 10,000 jobs"
    x-axis ["Earlier baseline", "d337e32"]
    y-axis "Seconds" 0 --> 250
    bar [232, 1.14]
```

The chart measures **commit time for the 10K load**, from about **232 s** to **1.14 s**. The 2K search run checked functionality. Search latency at the larger sizes still needs measurement.

> [!IMPORTANT]
> **500K acceptance target:** return correct results with **p95 below 300 ms** for the required primary search workloads at both **1 and 8 concurrent requests**. [Measurement protocol][method] · [Benchmark workflow][bench-ci].

---

<a name="tech-stack"></a>

## 🧰 Tech Stack

| Layer | Technology |
| --- | --- |
| API and extraction | Python **3.12+**, FastAPI, HTTPX |
| Persistence | PostgreSQL **16**, SQLAlchemy **2.x**, asyncpg, Alembic |
| Search | PostgreSQL full-text search, GIN indexes, `pg_trgm` |
| Quality and CI | pytest, Ruff, Mypy, GitHub Actions |
| Deployment | Vercel + Supabase |
| Planned web client | Next.js |

Package version **0.1.0**. [Package metadata][meta].

---

<a name="development-workflow"></a>

## 🛠 Development Workflow

**Start the API on Windows.** From PowerShell with Git and Python 3.12 or newer installed, clone the search branch, install the development dependencies and launch the local app.

```powershell
git clone --branch s4-search-website --single-branch https://github.com/khanuzair-f15/ATS.git
Set-Location ATS
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:JOBINDEX_SEARCH_LIMITER_MODE = 'local'
.\.venv\Scripts\python.exe -m uvicorn jobindex.api.app:create_local_search_app --factory --host 127.0.0.1 --port 8000
```

Open [local Swagger UI](http://127.0.0.1:8000/docs) to inspect the routes. In another PowerShell window, use the [API example](#api) to call the health endpoint.

**Enable database-backed requests.** Use a disposable PostgreSQL 16 database for development. Configure these values in your local environment before starting the server:

| Setting | What it supplies |
| --- | --- |
| `JOBINDEX_DATABASE_URL` | Operational database connection for migrations and readiness |
| `JOBINDEX_SEARCH_DATABASE_URL` | Independent connection using the restricted search-reader role |
| `JOBINDEX_SEARCH_CURSOR_SECRET` | Private signing value for pagination cursors |
| `JOBINDEX_SEARCH_LIMITER_MODE` | Set to `local` in the local server process, as shown above |

Apply migrations with `.\.venv\Scripts\python.exe -m alembic upgrade head` after configuring the disposable database. The verification workflow includes the exact **Create least-privilege search role** step and grants. [Migration guide][migrations] · [Role provisioning][verification].

**Run checks** from the clone root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_search_routes.py -q
.\.venv\Scripts\python.exe -m pytest tests/ -m "not db" -q
.\.venv\Scripts\python.exe -m ruff check src tests
.\.venv\Scripts\python.exe -m mypy src
```

Run `.\.venv\Scripts\python.exe -m pytest tests/ -m db -q` with both database connections configured against the disposable instance. When changing a component, update its README with the affected interfaces, configuration and checks. [Test guide][test-guide] · [CI documentation][workflow-guide].

---

<a name="roadmap"></a>

## 🗺 Roadmap

| Area | Verified foundation | Next work |
| --- | --- | --- |
| **Ingestion** | 78-platform registry, connector contracts and Greenhouse live extraction | Expand connector coverage and complete the first extraction across the registry. |
| **Search and data** | Backend routes, filters, signed cursors, integrity checks and restricted reader | Repair reconciliation, platform filters, occurrence retrieval and query execution. Validate the 500K target. |
| **Web** | Documented API contract | Build the Next.js search interface with source attribution, sorting, filters and refresh. |
| **Operations** | Queue retries, ownership fencing and source health reporting | Complete the shared limiter, production deployment and operational acceptance. |

[Platform inventory][scope] · [Backend repair plan][repair] · [Frontend contract][frontend].

---

<a name="vision"></a>

## 🎯 Vision

A developer building a job-search client should be able to answer three questions from one result: **What is the role? Where was it listed? Can someone still apply?**

<div align="center">

[Explore the repository][repo] · [Read the API contract][contract] · [Back to top](#jobindex-top)

</div>

[contract]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/docs/openapi.yaml
[verification]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/.github/workflows/s1-postgresql-verification.yml
[api-docs]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/src/jobindex/api/README.md
[db-docs]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/src/jobindex/db/README.md
[scope]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/docs/platforms.md
[rehearsal]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/S3C2_FINAL_ACCEPTANCE_AUDIT.md
[connector]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/docs/connectors/greenhouse/README.md
[schema]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/docs/schema.md
[policy]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/src/jobindex/db/publication_policy.py
[workloads]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/docs/benchmark/WORKLOADS.md
[method]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/docs/benchmark/MEASUREMENT_METHODOLOGY.md
[bench-ci]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/.github/workflows/s4-search-benchmark.yml
[test-guide]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/tests/README.md
[api-tests]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/tests/test_search_routes.py
[migrations]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/migrations/README.md
[repair]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md
[frontend]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/docs/adr/0006-frontend-api-contract.md
[meta]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/pyproject.toml
[fixture]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/tests/fixtures/greenhouse/boulevard_list/manifest.json
[workflow-guide]: https://github.com/khanuzair-f15/ATS/blob/d337e32664f3ea4954c41b8b00d22634c859733a/.github/workflows/README.md
[repo]: https://github.com/khanuzair-f15/ATS/tree/s4-search-website
[checkpoint]: https://github.com/khanuzair-f15/ATS/commit/d337e32664f3ea4954c41b8b00d22634c859733a
[actions]: https://github.com/khanuzair-f15/ATS/actions/workflows/s1-postgresql-verification.yml
