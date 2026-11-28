"""Shared source contract for the disposable S4-D benchmark.

The dataset generator and benchmark app both derive publication approval and URL
policies from this module. These keys exist only in the benchmark process; the
production deny-by-default policy is not changed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.engine import make_url

from jobindex.db.search import source_key_for


def redact_secrets(text: str) -> str:
    """Redact URL credentials and key=value secrets from diagnostic text."""
    redacted = re.sub(
        r"((?:postgres(?:ql)?)(?:\+asyncpg)?://[^:/]+:)[^@]+@", r"\1***@", text
    )
    return re.sub(r"(?i)\b(password|secret|token)=([^\s&]+)", r"\1=***", redacted)


def native_postgres_dsn(sqlalchemy_url: str) -> str:
    """Return a native asyncpg DSN from the benchmark SQLAlchemy URL.

    SQLAlchemy accepts driver-qualified schemes; native asyncpg accepts only
    ``postgresql``/``postgres``. Convert at the connection boundary so both
    layers keep their own supported URL format.
    """
    try:
        parsed = make_url(sqlalchemy_url)
    except Exception:
        # The original URL may contain credentials; never echo it.
        raise ValueError("benchmark database URL is not a valid SQLAlchemy URL") from None
    if parsed.drivername != "postgresql+asyncpg" or not parsed.host or not parsed.database:
        raise ValueError("benchmark database URL must be postgresql+asyncpg with host and database")
    return parsed.set(drivername="postgresql").render_as_string(hide_password=False)


@dataclass(frozen=True)
class BenchmarkSource:
    platform_key: str
    tenant_key: str
    display_name: str
    apply_host: str
    apply_path_prefix: str
    source_host: str

    @property
    def source_key(self) -> str:
        return source_key_for(self.platform_key, self.tenant_key)

    @property
    def entry_url(self) -> str:
        return f"https://{self.source_host}/{self.tenant_key}"

    def apply_url(self, external_id: str) -> str:
        return f"https://{self.apply_host}{self.apply_path_prefix}{external_id}"

    def source_url(self, valid: bool, external_id: str) -> str:
        path = f"/{self.tenant_key}" if valid else "/wrong-path"
        host = self.source_host if valid else "unapproved.example.com"
        return f"https://{host}{path}/{external_id}"


GREENHOUSE_BENCHMARK_SOURCES: tuple[BenchmarkSource, ...] = (
    BenchmarkSource(
        "greenhouse", "benchmark-acme", "Benchmark Acme",
        "boards.greenhouse.io", "/acme/jobs/", "boards.greenhouse.io",
    ),
    BenchmarkSource(
        "greenhouse", "benchmark-acme-2", "Benchmark Acme Two",
        "boards.greenhouse.io", "/benchmark-acme-2/jobs/", "boards.greenhouse.io",
    ),
    BenchmarkSource(
        "greenhouse", "benchmark-acme-3", "Benchmark Acme Three",
        "boards.greenhouse.io", "/benchmark-acme-3/jobs/", "boards.greenhouse.io",
    ),
    BenchmarkSource(
        "greenhouse", "benchmark-acme-4", "Benchmark Acme Four",
        "boards.greenhouse.io", "/benchmark-acme-4/jobs/", "boards.greenhouse.io",
    ),
    BenchmarkSource(
        "greenhouse", "benchmark-acme-5", "Benchmark Acme Five",
        "boards.greenhouse.io", "/benchmark-acme-5/jobs/", "boards.greenhouse.io",
    ),
    BenchmarkSource(
        "greenhouse", "benchmark-acme-6", "Benchmark Acme Six",
        "boards.greenhouse.io", "/benchmark-acme-6/jobs/", "boards.greenhouse.io",
    ),
)

LEVERCO_BENCHMARK_SOURCE = BenchmarkSource(
    "leverco", "benchmark-lever", "Benchmark Lever",
    "jobs.lever.co", "/benchmark-lever/", "jobs.lever.co",
)

APPROVED_BENCHMARK_SOURCES: tuple[BenchmarkSource, ...] = (
    *GREENHOUSE_BENCHMARK_SOURCES,
    LEVERCO_BENCHMARK_SOURCE,
)

BENCHMARK_SOURCE_KEYS: frozenset[str] = frozenset(
    source.source_key for source in APPROVED_BENCHMARK_SOURCES
)
PRIMARY_SOURCE_KEY = GREENHOUSE_BENCHMARK_SOURCES[0].source_key
SECONDARY_PLATFORM_SOURCE_KEY = LEVERCO_BENCHMARK_SOURCE.source_key
