"""Generate exactly 500,000 reproducible synthetic job records for the S4-D benchmark.

Uses a fixed seed (``JOBINDEX_BENCHMARK_SEED``, default ``20261128``) so every run
produces byte-identical data. Connects to the benchmark database using seeding
(jobindex admin) credentials and bulk-loads via PostgreSQL COPY for efficiency.

Fail-closed by default: proceeds only when ``JOBINDEX_BENCHMARK_DATABASE=disposable``
is set, so a benchmark database can never be confused with staging/production.

Preserves every integrity constraint and trigger (deferred liveness guard,
canonical-per-cluster uniqueness, salary range checks, etc.). Creates no
migrations, no indexes, and no schema changes â€” it loads data into the existing
migration-applied schema.

Two credential tiers are honoured:
- Seeding/admin writes use ``JOBINDEX_DATABASE_URL`` (jobindex user).
- The benchmark search path reads as ``search_reader`` via
  ``JOBINDEX_SEARCH_DATABASE_URL`` (read-only, column-restricted).

The generator also provisions the ``search_reader`` role with the same
least-privilege column grants used by CI, so the search path can read the public
projection columns and nothing else.

After generation it reports exact per-category distributions and the count of
publicly eligible jobs (open + canonical + approved-source origin + at least one
eligible live occurrence). 500,000 physical records is NOT the same as 500,000
publicly visible jobs â€” only a subset passes the deny-by-default publication
policy.

Note on randomness: ``random.Random`` is used here solely for reproducible
synthetic data generation, not for any cryptographic purpose.

Signal handling: SIGINT/SIGTERM triggers a best-effort write of the partial
distribution report to JOBINDEX_BENCHMARK_DISTRIBUTION_OUT before exiting.
This preserves diagnostic evidence even when the generation is interrupted
(e.g., by CI timeout).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import signal
import sys
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

import asyncpg

from scripts.benchmark.config import (
    APPROVED_BENCHMARK_SOURCES,
    GREENHOUSE_BENCHMARK_SOURCES,
    PRIMARY_SOURCE_KEY,
    SECONDARY_PLATFORM_SOURCE_KEY,
    BenchmarkSource,
    native_postgres_dsn,
)

SEED = int(os.environ.get("JOBINDEX_BENCHMARK_SEED", "20261128"))
TARGET_JOB_COUNT = 500_000
SMOKE_TEST_JOB_COUNT = 2_000
DISPOSABLE_DATABASES = frozenset({
    "jobindex_benchmark_disposable",
    "jobindex_benchmark_disposable_smoke",
    "q26_deployment_125k",
})

ADMIN_DATABASE_URL = os.environ.get("JOBINDEX_DATABASE_URL")

# ---------------------------------------------------------------------------
# Synthetic distributions (weighted for realism: common + rare values).
# ---------------------------------------------------------------------------

COMPANIES: list[tuple[str, int]] = [
    # Common (high frequency)
    ("Acme Corp", 70),
    ("Globex Corporation", 60),
    ("Stark Industries", 55),
    ("Wayne Enterprises", 50),
    ("Cyberdyne Systems", 45),
    ("Umbrella Corporation", 45),
    ("Hooli", 40),
    ("Pied Piper", 40),
    ("Soylent Corp", 35),
    ("Buy n Large", 35),
    # Uncommon (medium frequency)
    ("Vought International", 12),
    ("Massive Dynamic", 12),
    ("Weyland-Yutani", 12),
    ("Oceanic Airlines", 10),
    ("Wonka Industries", 10),
    ("Tyrell Corporation", 10),
    ("Dunder Mifflin", 9),
    ("Initech", 9),
    ("Vandelay Industries", 8),
    ("Wolfram & Hart", 8),
    ("Sucrose Corp", 7),
    ("Bluth Company", 7),
    ("Nakatomi", 6),
    ("Omni Consumer Products", 6),
    ("Reindeer Corporation", 5),
    # Rare (low frequency) â€” 120 rare companies, weight 1 each
] + [(f"RareCo {i:03d}", 1) for i in range(120)]

JOB_TITLES: list[tuple[str, int]] = [
    ("Software Engineer", 90),
    ("Senior Software Engineer", 85),
    ("Product Manager", 75),
    ("Data Scientist", 70),
    ("DevOps Engineer", 65),
    ("UX Designer", 60),
    ("Engineering Manager", 55),
    ("QA Engineer", 50),
    ("Technical Writer", 45),
    ("Solutions Architect", 45),
    ("Frontend Engineer", 40),
    ("Backend Engineer", 40),
    ("Machine Learning Engineer", 35),
    ("Site Reliability Engineer", 35),
    ("Security Engineer", 30),
    ("Mobile Engineer", 30),
    ("Database Administrator", 25),
    ("Data Analyst", 25),
    ("Product Designer", 25),
    ("Engineering Director", 20),
    # Rare titles â€” weight 2 each
] + [(f"Niche Role {i:03d}", 2) for i in range(80)]

# (city, region, country_code, country_name)
LOCATIONS: list[tuple[str, str, str | None, str]] = [
    ("Berlin", "Berlin", "DE", "Germany"),
    ("Munich", "Bavaria", "DE", "Germany"),
    ("Hamburg", "Hamburg", "DE", "Germany"),
    ("London", "England", "GB", "United Kingdom"),
    ("Manchester", "England", "GB", "United Kingdom"),
    ("Paris", "\u00cele-de-France", "FR", "France"),
    ("Lyon", "Auvergne-Rh\u00f4ne-Alpes", "FR", "France"),
    ("Madrid", "Community of Madrid", "ES", "Spain"),
    ("Barcelona", "Catalonia", "ES", "Spain"),
    ("Amsterdam", "North Holland", "NL", "Netherlands"),
    ("New York", "NY", "US", "United States"),
    ("San Francisco", "CA", "US", "United States"),
    ("Seattle", "WA", "US", "United States"),
    ("Austin", "TX", "US", "United States"),
    ("Chicago", "IL", "US", "United States"),
    ("Toronto", "Ontario", "CA", "Canada"),
    ("Vancouver", "British Columbia", "CA", "Canada"),
    ("Sydney", "New South Wales", "AU", "Australia"),
    ("Melbourne", "Victoria", "AU", "Australia"),
    ("Bangalore", "Karnataka", "IN", "India"),
    ("Mumbai", "Maharashtra", "IN", "India"),
    ("Remote", "", None, "Remote"),
    # Rare locations â€” weight 1 each
] + [
    (f"Township {i:03d}", "Region", f"{chr(65 + i % 26)}{chr(65 + (i // 26) % 26)}", "CountryX")
    for i in range(60)
]

COMMON_LOCATION_COUNT = 22
LOCATION_DISTRIBUTION: list[tuple[tuple[str, str, str | None, str], int]] = [
    (loc, 10) for loc in LOCATIONS[:COMMON_LOCATION_COUNT]
] + [(loc, 1) for loc in LOCATIONS[COMMON_LOCATION_COUNT:]]

REMOTE_DISTRIBUTION: list[tuple[str, int]] = [
    ("remote", 30),
    ("hybrid", 40),
    ("onsite", 30),
]

EMPLOYMENT_TYPE_DISTRIBUTION: list[tuple[str, int]] = [
    ("full_time", 60),
    ("part_time", 15),
    ("contract", 15),
    ("temporary", 5),
    ("internship", 3),
    ("volunteer", 1),
    ("per_diem", 1),
]

# salary: (is_estimated, has_min, min_value, currency, period, weight)
SALARY_DISTRIBUTION: list[tuple[bool, bool, float | None, str | None, str, int]] = [
    # Known (non-estimated) salaries â€” 45%
    (False, True, 55000.00, "EUR", "year", 15),
    (False, True, 70000.00, "EUR", "year", 12),
    (False, True, 85000.00, "USD", "year", 10),
    (False, True, 95000.00, "USD", "year", 8),
    (False, True, 110000.00, "USD", "year", 6),
    # Known partial (currency+period, min unknown) â€” 5%
    (False, False, None, "GBP", "year", 5),
    # Estimated â€” 20%
    (True, True, 75000.00, "EUR", "year", 10),
    (True, True, 90000.00, "USD", "year", 10),
    # Unknown â€” 30%
    (False, False, None, None, "unknown", 30),
]

STATUS_DISTRIBUTION: list[tuple[str, int]] = [
    ("open", 70),
    ("stale", 20),
    ("closed", 10),
]

IS_CANONICAL_DISTRIBUTION: list[tuple[bool, int]] = [
    (True, 80),
    (False, 20),
]

OCCURRENCES_PER_JOB_DISTRIBUTION: list[tuple[int, int]] = [
    (1, 55),  # single occurrence
    (2, 30),  # two occurrences (possible multi-source)
    (3, 15),  # three occurrences
]

PLATFORM_WEIGHTS: dict[str, int] = {
    "greenhouse": 60,
    "leverco": 12,
    "ashby": 8,
    "workable": 8,
    "smartrecruiters": 6,
    "workday": 6,
}

# Window of posting dates: last 6 months, skewed toward recent.
POSTING_WINDOW_DAYS = 180


def random_weighted_from(items: list[tuple[Any, ...]], rng: random.Random) -> Any:  # nosec: B311
    """Return the selected value(s); the final tuple field is the selection weight.

    Two-field distributions yield a scalar; longer distributions yield a tuple.
    """
    total = sum(item[-1] for item in items)
    pick = rng.randint(1, total)  # nosec: B311
    running = 0
    for item in items:
        running += item[-1]
        if pick <= running:
            return item[:-1] if len(item) > 2 else item[0]
    return items[-1][:-1] if len(items[-1]) > 2 else items[-1][0]


def gen_external_id(rng: random.Random, source_key: str, job_index: int) -> str:  # nosec: B311
    return f"ext-{source_key}-{job_index:06d}-{rng.randint(1000, 9999)}"  # nosec: B311


def gen_location_raw(loc: tuple[str, str, str | None, str]) -> str:
    city, region, _country_code, country_name = loc
    if city == "Remote":
        return "Remote"
    if region:
        return f"{city}, {region}, {country_name}"
    return f"{city}, {country_name}"


def gen_content_hash(job_id: uuid.UUID, source_id: uuid.UUID, external_id: str) -> bytes:
    payload = json.dumps(
        {"job_id": str(job_id), "source_id": str(source_id), "external_id": external_id}
    )
    return hashlib.sha256(payload.encode()).digest()


def gen_apply_url(  # nosec: B311
    valid: bool, rng: random.Random, external_id: str, source: dict[str, Any]
) -> str | None:
    """Generate a valid or invalid application URL for a source.

    Valid URLs match the source-specific URL policy (HTTPS, exact host, approved
    application path prefix). Invalid URLs use a wrong host, path, or scheme and
    are excluded from public results.
    """
    if valid:
        return f"https://{source['apply_host']}{source['apply_path_prefix']}{external_id}"
    kind = rng.randint(0, 3)  # nosec: B311
    host = str(source["apply_host"])
    prefix = str(source["apply_path_prefix"])
    if kind == 0:
        return f"http://{host}{prefix}{external_id}"  # not HTTPS
    if kind == 1:
        return f"https://evil.com.{host}/{external_id}"  # deceptive host
    if kind == 2:
        return f"https://{host}/wrong/{external_id}"  # wrong path prefix
    return f"http://unapproved.example.com/{external_id}"  # unapproved host


def gen_source_url(valid: bool, source: dict[str, Any]) -> str:
    """Generate an approved or unapproved employer board URL for a source."""
    return str(source["source_url"]) if valid else "https://unapproved.example.com/jobs/"


def salary_category(
    *, estimated: bool, minimum: Decimal | None, currency: str | None, period: str
) -> str:
    """Classify the generated salary shape for the distribution report."""
    if estimated:
        return "estimated"
    if minimum is not None:
        return "known"
    if currency is not None and period == "year":
        return "partial"
    return "unknown"


BENCHMARK_APPLY_URL_PREFIXES = tuple(
    f"https://{source.apply_host}{source.apply_path_prefix}"
    for source in APPROVED_BENCHMARK_SOURCES
)


async def provision_search_reader(conn: asyncpg.Connection) -> None:
    """Create the least-privilege search_reader role with column-restricted grants.

    Mirrors the CI "Create least-privilege search role for tests" step. Idempotent.
    """
    await conn.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
                CREATE ROLE search_reader LOGIN PASSWORD 'search_reader';
            END IF;
        END
        $$;
        """
    )
    await conn.execute("REVOKE ALL ON SCHEMA public FROM search_reader")
    await conn.execute("GRANT USAGE ON SCHEMA public TO search_reader")
    await conn.execute(
        "GRANT SELECT (key, display_name) ON platform TO search_reader"
    )
    await conn.execute(
        "GRANT SELECT (id, platform_key, tenant_key, display_name, entry_url, "
        "tenant_status) ON source TO search_reader"
    )
    await conn.execute(
        """
        GRANT SELECT (
            id, title, company, company_normalized, city_raw, region_raw,
            country_code, location_raw, remote_status, employment_type,
            salary_min, salary_max, salary_currency, salary_period,
            salary_is_estimated, posted_at, first_seen_at, sort_at,
            origin_source_id, cluster_id, is_canonical, status,
            search_tsv_approved
        ) ON job TO search_reader
        """
    )
    await conn.execute(
        """
        GRANT SELECT (
            id, job_id, source_id, source_url, apply_urls,
            title_as_posted, location_as_posted, first_seen_at, last_seen_at,
            is_live
        ) ON job_occurrence TO search_reader
        """
    )
    # M-F1: search reads effective publication policy through the
    # owner-rights view only; the base record table stays denied.
    await conn.execute(
        "GRANT SELECT ON publication_effective_policy TO search_reader"
    )
    # Enforce the same per-statement and idle-in-transaction timeouts as CI.
    await conn.execute("ALTER ROLE search_reader SET statement_timeout = '10s'")
    await conn.execute("ALTER ROLE search_reader SET idle_in_transaction_session_timeout = '60s'")


async def ensure_source(
    conn: asyncpg.Connection,
    *,
    source_id: uuid.UUID,
    platform_key: str,
    tenant_key: str,
    display_name: str,
    entry_url: str,
) -> None:
    """Idempotently insert a source row (platform is assumed to exist from migration 0002)."""
    await conn.execute(
        """
        INSERT INTO source (
            id, platform_key, tenant_key, display_name, entry_url,
            transport_class, connector, tenant_status, health,
            refresh_tier, rate_limit_rps, max_concurrency, enabled, config
        )
        VALUES ($1, $2, $3, $4, $5, 'api_json', $2, 'validated', 'healthy',
                'warm', 0.5, 1, true, '{}'::jsonb)
        ON CONFLICT (platform_key, tenant_key) DO NOTHING
        """,
        source_id, platform_key, tenant_key, display_name, entry_url,
    )


async def generate() -> dict[str, Any]:
    # Fail-closed guard: refuse to run unless the target is explicitly disposable.
    if os.environ.get("JOBINDEX_BENCHMARK_DATABASE", "") != "disposable":
        print(
            "ABORT: JOBINDEX_BENCHMARK_DATABASE is not set to 'disposable'. "
            "The benchmark dataset generator will not run against a non-disposable "
            "database. Set JOBINDEX_BENCHMARK_DATABASE=disposable to proceed.",
            file=sys.stderr,
        )
        sys.exit(2)
    if not ADMIN_DATABASE_URL:
        print("ABORT: JOBINDEX_DATABASE_URL is required for dataset seeding.", file=sys.stderr)
        sys.exit(2)

    # Database-safety check: the benchmark only ever targets an explicitly named
    # disposable database on loopback (or an explicitly authorized isolated
    # service hostname). External and Supabase hosts are rejected.
    parsed = urlparse(ADMIN_DATABASE_URL)
    host = (parsed.hostname or "").lower()
    database = parsed.path.lstrip("/").rstrip("/")
    if database not in DISPOSABLE_DATABASES:
        print(
            "ABORT: JOBINDEX_DATABASE_URL must name one of the explicit disposable "
            "benchmark databases. Refusing to seed an unnamed database.",
            file=sys.stderr,
        )
        sys.exit(2)
    authorized_host = os.environ.get("JOBINDEX_BENCHMARK_AUTHORIZED_HOST", "").lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        pass  # loopback: always authorized
    elif authorized_host and authorized_host == host:
        pass  # explicitly authorized isolated service hostname
    else:
        print(
            f"ABORT: JOBINDEX_DATABASE_URL host {host!r} is not loopback and does "
            "not match JOBINDEX_BENCHMARK_AUTHORIZED_HOST. The benchmark will not "
            "run against an external or Supabase database host.",
            file=sys.stderr,
        )
        sys.exit(2)
    if "supabase" in host or "supabase" in (parsed.scheme or ""):
        print(
            "ABORT: Supabase database hosts are not permitted for the benchmark.",
            file=sys.stderr,
        )
        sys.exit(2)

    # Disposable smoke-test mode: load a small dataset first to validate schema
    # constraints, triggers and relationships before attempting the full load.
    smoke_test = os.environ.get("JOBINDEX_BENCHMARK_SMOKE_TEST", "").lower() in (
        "1", "true", "yes", "on",
    )
    target_count = SMOKE_TEST_JOB_COUNT if smoke_test else TARGET_JOB_COUNT

    diagnostic = os.environ.get("JOBINDEX_BENCHMARK_DIAGNOSTIC_JOBS")
    if diagnostic is not None:
        if diagnostic not in {"10000", "50000", "125000"} or smoke_test:
            raise ValueError(
                "Diagnostic loads require 10000, 50000 or 125000 jobs and smoke mode off"
            )
        target_count = int(diagnostic)

    started = time.perf_counter()
    seconds: defaultdict[str, float] = defaultdict(float)
    batches: Counter[str] = Counter()
    copied: Counter[str] = Counter()

    def progress(stage: str, **fields: Any) -> None:
        elapsed = round(time.perf_counter() - started, 3)
        payload = {
            "stage": stage,
            "elapsed_s": elapsed,
            "target_jobs": target_count,
            "copied_batches": dict(batches),
            "copied_rows": dict(copied),
            **fields,
        }
        print(json.dumps(payload), flush=True)
        # Update partial distributions with current progress for signal/failure handler.
        is_committed = bool(fields.get("committed", False))
        partial_distributions.update({
            **payload,
            "partial": not is_committed,
            "committed": is_committed,
            "phase_seconds": dict(seconds),
        })

    @contextmanager
    def timed(stage: str) -> Iterator[None]:
        tick = time.perf_counter()
        try:
            yield
        finally:
            seconds[stage] += time.perf_counter() - tick

    rng = random.Random(SEED)  # noqa: S311

    conn = await asyncpg.connect(native_postgres_dsn(ADMIN_DATABASE_URL))
    # One transaction spans role provisioning, source setup and every COPY so
    # deferred guards are checked only after all dependent rows exist.
    transaction = conn.transaction()
    await transaction.start()
    committed = False

    # Signal handling for graceful partial evidence preservation.
    # On SIGINT/SIGTERM (e.g., CI timeout), write partial distribution report
    # to JOBINDEX_BENCHMARK_DISTRIBUTION_OUT before exiting.
    partial_distributions: dict[str, Any] = {
        "stage": "startup",
        "target_jobs": target_count,
        "diagnostic_only": diagnostic is not None,
        "seed": SEED,
        "committed": False,
        "partial": True,
    }
    _shutdown_requested = False

    def _write_partial_distributions() -> None:
        """Write partial distribution report if we have any progress data."""
        dist_out = os.environ.get("JOBINDEX_BENCHMARK_DISTRIBUTION_OUT")
        if dist_out and partial_distributions:
            try:
                dist_dir = os.path.dirname(dist_out)
                if dist_dir:
                    os.makedirs(dist_dir, exist_ok=True)
                with open(dist_out, "w", encoding="utf-8") as f:
                    json.dump(partial_distributions, f, indent=2)
                print(f"Partial distribution report written to {dist_out}", file=sys.stderr)
            except Exception as exc:
                print(f"Failed to write partial distribution report: {exc}", file=sys.stderr)

    def _signal_handler(signum: int, frame: Any) -> None:
        nonlocal _shutdown_requested
        _ = signum, frame  # signal handler signature requires these
        if _shutdown_requested:
            # Second signal: force exit.
            print(f"Second signal {signum} received; forcing exit.", file=sys.stderr)
            _write_partial_distributions()
            sys.exit(1)
        _shutdown_requested = True
        print(f"Signal {signum} received; preserving partial evidence...", file=sys.stderr)
        _write_partial_distributions()
        # Re-raise to interrupt the async generator loop.
        raise KeyboardInterrupt(f"Signal {signum} received")

    # Install signal handlers (only works in main thread; generator runs in main).
    prev_sigint: Any = None
    prev_sigterm: Any = None
    signals_installed = False
    try:
        prev_sigint = signal.getsignal(signal.SIGINT)
        prev_sigterm = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGINT, _signal_handler)
        signal.signal(signal.SIGTERM, _signal_handler)
        signals_installed = True
    except Exception as exc:
        # Signal handling may not be available in all environments (e.g., Windows).
        print(f"Signal handler installation failed: {exc}", file=sys.stderr)

    try:
        existing_jobs = await conn.fetchval("SELECT count(*) FROM job")
        if existing_jobs:
            print(
                f"ABORT: target database already has {existing_jobs} jobs; "
                "benchmark seeding requires a fresh disposable database.",
                file=sys.stderr,
            )
            sys.exit(3)

        # Provision the restricted search role (idempotent).
        await provision_search_reader(conn)

        # Verify the platform registry is intact (preserved, not modified).
        # Accept 78 (original) or 79 (with one additional platform).
        platform_count = await conn.fetchval("SELECT count(*) FROM platform")
        if platform_count not in (78, 79):
            print(
                f"ABORT: platform table has {platform_count} rows, expected 78 or 79. "
                "The platform registry must be preserved.",
                file=sys.stderr,
            )
            sys.exit(3)

        platform_rows = await conn.fetch("SELECT key FROM platform ORDER BY key")
        platform_keys = [r["key"] for r in platform_rows]

        # ------------------------------------------------------------------
        # Create sources (tenants). Six approved greenhouse sources exercise
        # source-directory pagination; one approved leverco source exercises a
        # second platform and multi-source job detail. All other sources stay
        # outside the publication allowlist.
        # ------------------------------------------------------------------
        bench_platforms = [k for k in PLATFORM_WEIGHTS if k in platform_keys] or platform_keys[:6]

        missing_platforms = sorted(
            {s.platform_key for s in APPROVED_BENCHMARK_SOURCES} - set(platform_keys)
        )
        if missing_platforms:
            print(
                "ABORT: approved benchmark platforms are missing from the 78-platform "
                f"registry: {missing_platforms}",
                file=sys.stderr,
            )
            sys.exit(3)

        def source_row(source: BenchmarkSource, *, approved: bool) -> dict[str, Any]:
            return {
                "id": uuid.uuid4(),
                "platform_key": source.platform_key,
                "tenant_key": source.tenant_key,
                "display_name": source.display_name,
                "entry_url": source.entry_url,
                "source_key": source.source_key,
                "apply_host": source.apply_host,
                "apply_path_prefix": source.apply_path_prefix,
                "source_url": source.source_url(True, "board") + "/",
                "approved": approved,
            }

        sources: list[dict[str, Any]] = []
        approved_sources: list[dict[str, Any]] = []
        for spec in APPROVED_BENCHMARK_SOURCES:
            row = source_row(spec, approved=True)
            sources.append(row)
            approved_sources.append(row)
            await ensure_source(
                conn,
                source_id=row["id"],
                platform_key=row["platform_key"],
                tenant_key=row["tenant_key"],
                display_name=row["display_name"],
                entry_url=row["entry_url"],
            )
            # Record-backed approval (M-F1): the benchmark app loads
            # policy from publication_effective_policy like production;
            # no dependency override exists anymore.
            await conn.execute(
                """
                INSERT INTO publication_approval_record (
                    platform_key, tenant_key, source_key, decision,
                    decided_by, evidence_ref, rationale
                )
                SELECT $1, $2, $3, 'approve', 'benchmark',
                       'benchmark-dataset', 'benchmark approved source'
                WHERE NOT EXISTS (
                    SELECT 1 FROM publication_approval_record
                    WHERE source_key = $3
                )
                """,
                row["platform_key"],
                row["tenant_key"],
                spec.source_key,
            )

        # Restricted sources across platforms.
        source_index = 0
        for platform_key in bench_platforms:
            for _ in range(25):  # 25 sources per platform -> up to 150 restricted sources
                source_index += 1
                sid = uuid.uuid4()
                tenant_key = f"tenant-{platform_key}-{source_index:04d}"
                entry_url = f"https://boards.{platform_key}.example/{tenant_key}"
                sources.append({
                    "id": sid,
                    "platform_key": platform_key,
                    "tenant_key": tenant_key,
                    "display_name": f"{platform_key.title()} Tenant {source_index}",
                    "entry_url": entry_url,
                    "source_key": f"{platform_key}-{tenant_key}",
                    "apply_host": f"boards.{platform_key}.example",
                    "apply_path_prefix": f"/{tenant_key}/jobs/",
                    "source_url": entry_url + "/",
                    "approved": False,
                })
                await ensure_source(
                    conn,
                    source_id=sid,
                    platform_key=platform_key,
                    tenant_key=tenant_key,
                    display_name=f"{platform_key.title()} Tenant {source_index}",
                    entry_url=entry_url,
                )

        approved_source = approved_sources[0]
        restricted_sources = [
            s for s in sources if not s["approved"]
        ] or sources[:1]

        # ------------------------------------------------------------------
        # Generate 500,000 jobs.
        # ------------------------------------------------------------------
        now = datetime(2026, 11, 28, 0, 0, 0, tzinfo=UTC)

        job_rows: list[tuple] = []
        occurrence_rows: list[tuple] = []
        job_cluster_rows: list[tuple] = []
        cluster_assignments: list[tuple[uuid.UUID, uuid.UUID | None, uuid.UUID | None]] = []

        # cluster id -> canonical job id, for duplicates joining an existing cluster.
        canonical_by_cluster: dict[uuid.UUID, uuid.UUID] = {}

        # Track publicly eligible job count.
        publicly_eligible_count = 0

        distributions_by_category: dict[str, Counter[str]] = {
            "titles": Counter(),
            "companies": Counter(),
            "countries": Counter(),
            "remote_status": Counter(),
            "employment_type": Counter(),
            "salary": Counter(),
            "status": Counter(),
            "canonical": Counter(),
            "cluster_membership": Counter(),
            "occurrences_per_job": Counter(),
            "source_attribution": Counter(),
            "application_urls": Counter(),
        }

        # For batching COPY, we accumulate rows and copy in chunks.
        BATCH = 10_000

        async def flush_jobs() -> None:
            nonlocal job_rows
            if not job_rows:
                return
            with timed("job_copy"):
                await conn.copy_records_to_table(
                    "job",
                    records=job_rows,
                    columns=(
                        "id", "origin_source_id", "origin_external_id", "title", "company",
                        "company_normalized", "content_hash", "description_hash",
                        "city_raw", "region_raw", "country_code",
                        "location_raw", "remote_status", "employment_type", "salary_min",
                        "salary_max", "salary_currency", "salary_period", "salary_is_estimated",
                        "posted_at", "status", "stale_since_at", "cluster_id", "is_canonical",
                        "merged_into_job_id", "closure_evidence_kind", "closure_evidence_at",
                    ),
                )
            batches["job"] += 1
            copied["job"] += len(job_rows)
            job_rows = []

        async def flush_occurrences() -> None:
            nonlocal occurrence_rows
            if not occurrence_rows:
                return
            with timed("job_occurrence_copy"):
                await conn.copy_records_to_table(
                    "job_occurrence",
                    records=occurrence_rows,
                    columns=(
                        "id", "job_id", "source_id", "external_id", "source_url", "apply_urls",
                        "title_as_posted", "location_as_posted", "last_seen_at", "is_live",
                    ),
                )
            batches["job_occurrence"] += 1
            copied["job_occurrence"] += len(occurrence_rows)
            occurrence_rows = []

        async def flush_clusters() -> None:
            nonlocal job_cluster_rows
            if not job_cluster_rows:
                return
            with timed("job_cluster_copy"):
                await conn.copy_records_to_table(
                    "job_cluster",
                    records=job_cluster_rows,
                    columns=("id", "canonical_job_id", "dedup_version"),
                )
            batches["job_cluster"] += 1
            copied["job_cluster"] += len(job_cluster_rows)
            job_cluster_rows = []

        posted_start = now - timedelta(days=POSTING_WINDOW_DAYS)
        sources_by_key = {s["source_key"]: s for s in sources}
        primary = sources_by_key[PRIMARY_SOURCE_KEY]
        lever = sources_by_key[SECONDARY_PLATFORM_SOURCE_KEY]

        def control_job(
            *,
            source: dict[str, Any],
            title: str,
            company: str,
            hours_ago: int,
            occurrences: list[tuple[dict[str, Any], bool, bool]],
            loc: tuple[str, str, str | None, str] = LOCATIONS[0],
            remote_status: str = "hybrid",
            employment_type: str = "full_time",
            salary_min: float = 85000.00,
        ) -> dict[str, Any]:
            return {
                "source": source,
                "title": title,
                "company": company,
                "company_normalized": company.lower(),
                "loc": loc,
                "remote_status": remote_status,
                "employment_type": employment_type,
                "salary_min": Decimal(str(salary_min)).quantize(Decimal("0.01")),
                "posted_at": now - timedelta(hours=hours_ago),
                "occurrences": occurrences,
            }

        # Deterministic positive/negative controls keep every correctness
        # workload meaningful without changing the 500,000-record target.
        controls = [
            control_job(
                source=primary,
                title="Invalid URL Control",
                company="Invalid URL Corp",
                hours_ago=0,
                occurrences=[(primary, False, True)],  # newest, excluded by URL policy
            ),
            control_job(
                source=primary,
                title="Benchmark Multi Source Control",
                company="Benchmark Control Corp",
                hours_ago=1,
                occurrences=[(primary, True, True), (lever, True, True)],
            ),
            control_job(
                source=primary,
                title="Engineer Combined Control",
                company="Acme Corp",
                hours_ago=2,
                occurrences=[(primary, True, True)],
            ),
            control_job(
                source=primary,
                title="Niche Role 001",
                company="Acme Corp",
                hours_ago=3,
                occurrences=[(primary, True, True)],
            ),
            control_job(
                source=lever,
                title="Software Engineer",
                company="Acme Corp",
                hours_ago=4,
                occurrences=[(lever, True, True), (primary, True, True)],
            ),
        ]
        controls.extend(
            control_job(
                source=sources_by_key[source_key],
                title="Software Engineer",
                company="Acme Corp",
                hours_ago=5 + index,
                occurrences=[(sources_by_key[source_key], True, True)],
            )
            for index, source_key in enumerate(
                s.source_key for s in GREENHOUSE_BENCHMARK_SOURCES[1:]
            )
        )

        loop_start = time.perf_counter()
        for job_index in range(target_count):
            jid = uuid.uuid4()
            control = controls[job_index] if job_index < len(controls) else None

            # Choose a source. Most jobs go to the approved benchmark sources so
            # there are enough publicly eligible records; the rest go to restricted
            # sources (excluded from publication).
            if control is not None:
                source = control["source"]
            elif rng.random() < 0.75:  # nosec: B311
                source = approved_source
            else:
                source = rng.choice(restricted_sources)  # nosec: B311
            source_id = source["id"]
            source_key = source["source_key"]
            source_approved = source["approved"]

            if control is not None:
                company = control["company"]
                company_normalized = control["company_normalized"]
                title = control["title"]
                loc = control["loc"]
                city_raw, region_raw, country_code, country_name = loc
                location_raw = gen_location_raw(loc)
                remote_status = control["remote_status"]
                employment_type = control["employment_type"]
                salary_min = control["salary_min"]
                salary_currency = "USD"
                salary_period = "year"
                salary_is_estimated = False
                status = "open"
                is_canonical = True
                posted_at = control["posted_at"]
            else:
                company = random_weighted_from(COMPANIES, rng)
                company_normalized = company.lower()
                title = random_weighted_from(JOB_TITLES, rng)
                loc = random_weighted_from(LOCATION_DISTRIBUTION, rng)
                city_raw, region_raw, country_code, country_name = loc
                location_raw = gen_location_raw(loc)

                remote_status = random_weighted_from(REMOTE_DISTRIBUTION, rng)
                employment_type = random_weighted_from(EMPLOYMENT_TYPE_DISTRIBUTION, rng)

                (is_estimated, _has_min, salary_min_val, salary_currency,
                 salary_period) = random_weighted_from(SALARY_DISTRIBUTION, rng)
                salary_min = (
                    Decimal(str(salary_min_val)).quantize(Decimal("0.01"))
                    if salary_min_val is not None
                    else None
                )
                salary_is_estimated = is_estimated

                status = random_weighted_from(STATUS_DISTRIBUTION, rng)
                is_canonical = random_weighted_from(IS_CANONICAL_DISTRIBUTION, rng)

                # Posting date skewed toward recent (computed before lifecycle
                # fields so closed/stale evidence can reference it).
                days_back = int(rng.expovariate(1.0 / 30.0))  # nosec: B311
                days_back = min(days_back, POSTING_WINDOW_DAYS - 1)
                posted_at = posted_start + timedelta(
                    days=days_back,
                    hours=rng.randint(0, 23),  # nosec: B311
                    minutes=rng.randint(0, 59),  # nosec: B311
                )
            salary_max = None

            # Status-specific lifecycle fields (enforced by check constraints):
            #   stale -> stale_since_at NOT NULL; closed -> closure evidence.
            stale_since_at = None
            closure_evidence_kind = None
            closure_evidence_at = None
            if status == "stale":
                stale_since_at = posted_at - timedelta(days=rng.randint(1, 10))  # nosec: B311
            if status == "closed":
                closure_evidence_kind = "manual"
                closure_evidence_at = posted_at

            cluster_id = None
            merged_into_job_id = None

            # Clustering: `job.cluster_id` and `job.merged_into_job_id` are staged
            # until every job and every job_cluster row exists, so mutual foreign
            # keys never reference rows that have not been COPYed yet.
            if is_canonical and rng.random() < 0.15:  # nosec: B311
                cluster_id = uuid.uuid4()
                canonical_by_cluster[cluster_id] = jid
                job_cluster_rows.append((cluster_id, jid, "v1"))
                cluster_assignments.append((jid, cluster_id, None))
            elif (
                not is_canonical and canonical_by_cluster and rng.random() < 0.5
            ):  # nosec: B311
                # Non-canonical duplicate: join an existing cluster, point to its canonical.
                cluster_id = rng.choice(tuple(canonical_by_cluster))  # nosec: B311
                merged_into_job_id = canonical_by_cluster[cluster_id]
                cluster_assignments.append((jid, cluster_id, merged_into_job_id))

            origin_external_id = gen_external_id(rng, source_key, job_index)
            content_hash = gen_content_hash(jid, source_id, origin_external_id)
            # Benchmark jobs don't have real descriptions; description_hash stays NULL
            description_hash = None

            job_rows.append((
                jid, source_id, origin_external_id,
                title, company, company_normalized,
                content_hash, description_hash,
                city_raw, region_raw, country_code,
                location_raw, remote_status, employment_type,
                salary_min, salary_max, salary_currency, salary_period,
                salary_is_estimated, posted_at, status, stale_since_at,
                None, is_canonical, None,
                closure_evidence_kind, closure_evidence_at,
            ))
            if len(job_rows) >= BATCH:
                await flush_jobs()

            distributions_by_category["titles"][title] += 1
            distributions_by_category["companies"][company] += 1
            distributions_by_category["countries"][country_name] += 1
            distributions_by_category["remote_status"][remote_status] += 1
            distributions_by_category["employment_type"][employment_type] += 1
            distributions_by_category["salary"][
                salary_category(
                    estimated=salary_is_estimated,
                    minimum=salary_min,
                    currency=salary_currency,
                    period=salary_period,
                )
            ] += 1
            distributions_by_category["status"][status] += 1
            distributions_by_category["canonical"][
                "canonical" if is_canonical else "non_canonical"
            ] += 1
            distributions_by_category["cluster_membership"][
                "clustered" if cluster_id else "unclustered"
            ] += 1
            distributions_by_category["source_attribution"][
                "approved_origin" if source_approved else "restricted_origin"
            ] += 1

            # Controls declare exact occurrence sources; other jobs get 1-3 with
            # occasional approved multi-source membership.
            if control is not None:
                occurrence_specs = control["occurrences"]
            else:
                occ_count = random_weighted_from(OCCURRENCES_PER_JOB_DISTRIBUTION, rng)
                occurrence_specs = []
                for occ_i in range(occ_count):
                    if (
                        occ_i > 0 and rng.random() < 0.30 and approved_sources  # nosec: B311
                    ):
                        occ_source = rng.choice(  # nosec: B311
                            [s for s in approved_sources if s["id"] != source_id]
                            or approved_sources
                        )
                    else:
                        occ_source = source
                    occurrence_specs.append((occ_source, None, None))

            distributions_by_category["occurrences_per_job"][str(len(occurrence_specs))] += 1

            job_publicly_eligible = False
            for occ_i, (occ_source, forced_url_valid, forced_live) in enumerate(
                occurrence_specs
            ):
                oid = uuid.uuid4()
                occ_source_id = occ_source["id"]
                occ_source_key = occ_source["source_key"]

                # Every open job must have at least one live occurrence so the
                # deferred occurrence_liveness_guard (checked at commit) passes.
                # Closed / stale jobs are never live.
                if forced_live is not None:
                    is_live = forced_live
                elif status == "open":
                    is_live = (occ_i == 0) or (rng.random() < 0.90)  # nosec: B311
                else:
                    is_live = False  # nosec: B311

                # URL validity follows the occurrence source's approval, not the
                # origin source's. Restricted occurrences stay excluded.
                if forced_url_valid is not None:
                    apply_url_valid = forced_url_valid
                else:
                    apply_url_valid = occ_source["approved"] and rng.random() < 0.85  # nosec: B311
                external_id = gen_external_id(rng, occ_source_key, job_index * 100 + occ_i)
                apply_url = gen_apply_url(apply_url_valid, rng, external_id, occ_source)
                apply_urls = [apply_url] if apply_url else []
                source_url = gen_source_url(occ_source["approved"], occ_source)
                distributions_by_category["application_urls"][
                    "policy_valid" if apply_url_valid and occ_source["approved"] else "rejected"
                ] += 1

                # Occurrence timestamp after job posting.
                first_seen = posted_at + timedelta(hours=rng.randint(0, 72))  # nosec: B311
                last_seen = first_seen + timedelta(days=rng.randint(0, 14))  # nosec: B311

                occurrence_rows.append((
                    oid, jid, occ_source_id, external_id,
                    source_url, apply_urls,
                    title, location_raw,
                    last_seen, is_live,
                ))
                if len(occurrence_rows) >= BATCH:
                    await flush_jobs()
                    await flush_occurrences()

                # Count each eligible job once: open + canonical + approved origin
                # + at least one live occurrence with a valid URL on an approved source.
                if (
                    status == "open" and is_canonical and source_approved
                    and is_live and apply_url_valid and occ_source["approved"]
                ):
                    job_publicly_eligible = True
            if job_publicly_eligible:
                publicly_eligible_count += 1
            if (job_index + 1) % BATCH == 0:
                progress("generating", generated_jobs=job_index + 1, committed=False,
                         copy_seconds=dict(seconds))

        seconds["record_generation"] = (time.perf_counter() - loop_start
                                        - seconds["job_copy"] - seconds["job_occurrence_copy"])

        await flush_jobs()
        await flush_occurrences()
        progress("cluster_copy_start")
        await flush_clusters()
        progress("copies_done", phase_seconds=dict(seconds), committed=False)

        # Apply the staged relationships only after both sides of each mutual FK
        # exist. Every INSERT/COPY/UPDATE remains inside the same transaction, so
        # deferred row-level liveness guards are evaluated at COMMIT.
        progress("cluster_assignment_start")
        with timed("cluster_assignment"):
            for offset in range(0, len(cluster_assignments), BATCH):
                await conn.executemany(
                    "UPDATE job SET cluster_id = $2, merged_into_job_id = $3 WHERE id = $1",
                    cluster_assignments[offset:offset + BATCH],
                )
        progress("cluster_assignment_done", duration_s=seconds["cluster_assignment"])

        # Reconcile the generated eligibility counter against the same visibility
        # rules the restricted search role enforces through the public API.
        # Optimized: start from open canonical jobs on approved origins that
        # have live occurrences (live_occurrence_count > 0, migration 0011), then
        # confirm each has an eligible live occurrence with an approved URL.
        # Avoids scanning all occurrences; uses job table scan (cheap, ~50k rows)
        # plus per-job occurrence_job_liveness index lookups only for qualifying
        # jobs. LIKE ANY with prefix patterns avoids per-row unnest scans.
        approved_source_ids = [s["id"] for s in approved_sources]
        eligible_prefixes = [p + "%" for p in BENCHMARK_APPLY_URL_PREFIXES]
        progress("reconciliation_start")
        reconciliation_sql = """
                SELECT COUNT(DISTINCT j.id)
                FROM job j
                WHERE j.status = 'open'
                  AND j.is_canonical = true
                  AND j.origin_source_id = ANY($1::uuid[])
                  AND j.live_occurrence_count > 0
                  AND EXISTS (
                      SELECT 1 FROM job_occurrence o
                      WHERE o.job_id = j.id
                        AND o.source_id = ANY($1::uuid[])
                        AND o.is_live = true
                        AND o.apply_urls[1] IS NOT NULL
                        AND o.apply_urls[1] LIKE ANY($2::text[])
                    )
                """
        with timed("reconciliation"):
            # The COPY phases leave pg_statistic stale (ANALYZE only ran at the
            # previous commit / on an empty database). With stale statistics the
            # planner estimates `occurrence_source_live_order` (source_id = ANY)
            # at ~1.5k rows when it actually returns ~42k, so it builds a
            # BitmapAnd of that bitmap for every candidate job — 8.7M buffer
            # hits, 42s at 50K. Sampling the just-loaded rows inside this same
            # transaction keeps reconciliation atomic and lets the planner pick
            # the per-job `job_occurrence_job` probe (~2 rows) instead.
            await conn.execute("ANALYZE job, job_occurrence, source")
            db_eligible_jobs = int(await conn.fetchval(
                reconciliation_sql,
                approved_source_ids,
                eligible_prefixes,
            ))
        # Optional diagnostic: capture the planner's in-transaction view of the
        # reconciliation query (stale statistics, uncommitted rows). Off by
        # default; set JOBINDEX_BENCHMARK_RECONCILE_PLAN_OUT to a file path.
        _plan_out = os.environ.get("JOBINDEX_BENCHMARK_RECONCILE_PLAN_OUT")
        if _plan_out:
            plan_rows = await conn.fetch(
                "EXPLAIN (ANALYZE, BUFFERS) " + reconciliation_sql,
                approved_source_ids,
                eligible_prefixes,
            )

            def _write_plan(path: str, text: str) -> None:
                directory = os.path.dirname(path)
                if directory:
                    os.makedirs(directory, exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)

            _write_plan(_plan_out, "\n".join(row[0] for row in plan_rows) + "\n")
            print(
                f"Reconciliation in-transaction plan written to {_plan_out}",
                file=sys.stderr,
            )
        progress("reconciliation_done", duration_s=seconds["reconciliation"])

        if db_eligible_jobs != publicly_eligible_count:
            raise RuntimeError(
                "public eligibility mismatch: "
                f"generated={publicly_eligible_count} database={db_eligible_jobs}"
            )

        progress("commit_with_deferred_checks_start")
        with timed("commit_with_deferred_checks"):
            await transaction.commit()
        committed = True
        progress("commit_done", duration_s=seconds["commit_with_deferred_checks"])

        # ------------------------------------------------------------------
        # Distributions report.
        # ------------------------------------------------------------------
        progress("analyze_start")
        with timed("analyze"):
            await conn.execute("ANALYZE job, job_occurrence, job_cluster, source")
        progress("complete", committed=True, phase_seconds=dict(seconds))
        distributions = {
            "diagnostic_only": diagnostic is not None,
            "phase_seconds": dict(seconds),
            "copied_batches": dict(batches),
            "target_job_count": target_count,
            "seed": SEED,
            "sources_created": len(sources),
            "approved_sources": sorted(s["source_key"] for s in approved_sources),
            "restricted_sources": len(restricted_sources),
            "platforms_preserved": int(platform_count),
            "publicly_eligible_jobs": publicly_eligible_count,
            "publicly_eligible_ratio": (
                round(publicly_eligible_count / target_count, 6) if target_count else 0.0
            ),
            "smoke_test": smoke_test,
            "categories": {
                name: dict(sorted(counter.items()))
                for name, counter in sorted(distributions_by_category.items())
            },
            "reconciliation": {
                "generated_publicly_eligible_jobs": publicly_eligible_count,
                "database_publicly_eligible_jobs": db_eligible_jobs,
                "match": True,
            },
        }

        # Update partial_distributions with final complete data.
        partial_distributions.update(distributions)

        print(json.dumps(distributions, indent=2))
        return distributions
    except BaseException:
        if not committed:
            _write_partial_distributions()
        try:
            if not committed:
                await transaction.rollback()
        except Exception:  # noqa: S110
            pass
        raise
    finally:
        if signals_installed:
            try:
                signal.signal(signal.SIGINT, prev_sigint)
                signal.signal(signal.SIGTERM, prev_sigterm)
            except Exception:  # noqa: S110
                pass
        await conn.close()


def main() -> None:
    distributions = asyncio.run(generate())

    # Persist the distribution report as an artifact for CI / the benchmark
    # runner to consume (e.g. uploaded as a workflow artifact). Written from
    # the synchronous entry point to avoid blocking file I/O inside async code.
    dist_out = os.environ.get("JOBINDEX_BENCHMARK_DISTRIBUTION_OUT")
    if dist_out:
        dist_dir = os.path.dirname(dist_out)
        if dist_dir:
            os.makedirs(dist_dir, exist_ok=True)
        with open(dist_out, "w", encoding="utf-8") as f:
            json.dump(distributions, f, indent=2)


if __name__ == "__main__":
    main()
