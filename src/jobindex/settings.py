"""Runtime configuration.

Secrets never live in the database (`source.config` has a `config_no_secrets` check).
They are resolved by `source.id` from the environment: `JOBINDEX_SECRET_<id>` or
`$JOBINDEX_SECRET_DIR/<id>` (ADR 0005). This module holds only process settings.

Search path configuration is independent of the operational extraction database and
fails closed when required search credentials are missing (ADR 0006 §7).
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_USER_AGENT = (
    "JobIndexBot/0.1 (+https://example.invalid/jobindex; contact=ops@example.invalid)"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="JOBINDEX_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # SEC-22: no credential-bearing default. A bare local DSN fails
    # authentication closed unless JOBINDEX_DATABASE_URL is set.
    database_url: str = "postgresql+asyncpg://localhost:5432/jobindex"

    # Deployment environment. Defaults to production so hosted
    # safeguards (DSN TLS assertion, docs disabled) apply unless a
    # developer explicitly opts into a local environment.
    environment: str = "production"

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in ("production", "prod", "hosted")

    # Identifiable UA on every outbound request. A blank UA is a config error, not a default.
    user_agent: str = DEFAULT_USER_AGENT

    http_timeout_s: float = 20.0
    max_concurrency_per_host: int = 1
    request_jitter_ms: int = 250

    log_level: str = "INFO"

    # Least-privilege readiness-probe credentials (jobindex_readiness:
    # CONNECT + alembic_version SELECT only, M-F4). Optional: when set,
    # /readyz round-trips through this role instead of the operational
    # engine, so the probe never needs worker or owner privileges.
    readiness_database_url: str | None = None

    def require_user_agent(self) -> str:
        if not self.user_agent.strip():
            raise ValueError("JOBINDEX_USER_AGENT must be a non-empty identifiable UA")
        return self.user_agent


class SearchSettings(BaseSettings):
    """Independent read-only search database configuration.

    The search path uses its own credentials and never falls back to the
    operational extraction database. Required values are absent by default so the
    search path fails closed unless explicitly configured.
    """

    model_config = SettingsConfigDict(
        env_prefix="JOBINDEX_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Independent read-only search credentials. No default: missing means fail closed.
    search_database_url: str | None = None
    # Cursor signing secret. No default: missing means fail closed.
    search_cursor_secret: str | None = None
    # Shared rate-limiter database (least-privilege role, bucket table
    # only). No default: hosted search fails closed without it.
    search_limiter_database_url: str | None = None
    # Fixed-window rate limit for public search routes.
    search_rate_limit: int = Field(default=60, ge=1)
    search_rate_window_s: int = Field(default=60, ge=1)

    # Bounded connection pool for the read-only search path.
    search_pool_size: int = 5
    search_max_overflow: int = 5
    # Pool class: "nullpool" (default, pgbouncer transaction mode) or
    # "queuepool" (explicit opt-in for local/dev without pgbouncer).
    search_pool_class: str = "nullpool"
    # Pool pre-ping (default on): validates pooled connections on checkout.
    # Disabling trades one round trip per checkout for stale-connection
    # risk; pair with pool recycling and/or the bounded read retry below.
    search_pool_pre_ping: bool = True
    # Pool recycle age in seconds (-1 = never). Bounds connection age; does
    # not detect sudden disconnects.
    search_pool_recycle_s: int = -1
    # Bounded whole-operation retry for read-only search requests after a
    # disconnect-class failure. Only 0 (disabled, default) or 1 (one
    # retry) are supported; anything else fails settings validation.
    # Each retry restarts the complete operation on a fresh
    # session/connection, inside the shared deadline below.
    search_read_retries: int = Field(default=0, ge=0, le=1)
    # Connection timeout in seconds.
    search_connect_timeout_s: int = Field(default=3, gt=0)
    # Per-statement timeout in seconds (bounds any public query).
    search_statement_timeout_s: int = Field(default=10, gt=0)
    # Shared whole-operation deadline in seconds covering pool
    # acquisition, connection establishment, source resolution, candidate
    # selection, hydration, retry handling and transaction cleanup.
    # 0 (default) derives the budget as statement timeout + connect
    # timeout, so one worst-case statement plus connection setup fits
    # while retries cannot extend the request indefinitely.
    search_deadline_s: int = Field(default=0, ge=0)

    @property
    def search_deadline_budget_s(self) -> float:
        """Effective whole-operation deadline budget in seconds."""
        if self.search_deadline_s > 0:
            return float(self.search_deadline_s)
        return float(self.search_statement_timeout_s + self.search_connect_timeout_s)

    def require_search_database_url(self) -> str:
        """Return the search database URL, raising if not configured (fail closed)."""
        if not self.search_database_url or not self.search_database_url.strip():
            raise ValueError(
                "JOBINDEX_SEARCH_DATABASE_URL is required for the search path "
                "and has no fallback to the operational database"
            )
        return self.search_database_url.strip()

    def require_search_cursor_secret(self) -> str:
        """Return the cursor signing secret, raising if not configured (fail closed)."""
        if not self.search_cursor_secret or not self.search_cursor_secret.strip():
            raise ValueError(
                "JOBINDEX_SEARCH_CURSOR_SECRET is required for signed search cursors"
            )
        return self.search_cursor_secret.strip()

    def require_search_pool_class(self) -> str:
        """Return the validated search pool class, raising if invalid."""
        valid_classes = {"nullpool", "queuepool"}
        pool_class = (self.search_pool_class or "").strip().lower()
        if pool_class not in valid_classes:
            raise ValueError(
                f"JOBINDEX_SEARCH_POOL_CLASS must be one of {sorted(valid_classes)}, "
                f"got {pool_class!r}"
            )
        return pool_class


def validate_hosted_dsn(database_url: str, *, environment: str) -> None:
    """SEC-03: assert hosted DSN TLS strength at engine creation.

    In production the DSN must carry ``ssl=verify-full`` (asyncpg) or
    ``sslmode=verify-full`` and the CA bundle named by
    ``PGSSLROOTCERT`` (or the bundled ``certs/prod-ca-2021.crt``) must
    resolve to a readable file. Non-production environments skip the
    assertion so local development stays usable; production is never
    silently weakened. Raises ValueError on violation (fail closed).
    """
    if environment.strip().lower() not in ("production", "prod", "hosted"):
        return
    query = parse_qs(urlsplit(database_url).query)
    ssl_values = [v.lower() for v in query.get("ssl", []) + query.get("sslmode", [])]
    if "verify-full" not in ssl_values:
        raise ValueError(
            "hosted database DSN must set ssl=verify-full (SEC-03); "
            "refusing to start with a weaker TLS mode"
        )
    ca_path = os.environ.get("PGSSLROOTCERT", "").strip()
    candidates = [Path(ca_path)] if ca_path else []
    candidates.append(Path(__file__).resolve().parents[2] / "certs" / "prod-ca-2021.crt")
    if not any(p.is_file() for p in candidates):
        raise ValueError(
            "hosted database CA bundle not resolvable: set PGSSLROOTCERT "
            "to the Supabase CA file (SEC-03)"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


class MatchSettings(BaseSettings):
    """Gate 4 match API configuration; activation disabled by default.

    Matching serves only when ``match_enabled`` is set AND the
    dictionary artefact, weights artefacts and cursor key material
    are configured — every missing piece fails closed with 503. The
    quota (200-skill) class stays disabled until its performance
    gates pass (C3 Decision 3). Key material is provisioned by
    Track F (DEP-C-21); the secret value itself never lives in repo.
    """

    model_config = SettingsConfigDict(
        env_prefix="JOBINDEX_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    match_enabled: bool = False
    match_quota_enabled: bool = False
    match_database_url: str | None = None
    match_cursor_kid: str = "match-v1"
    match_cursor_secret: str | None = None
    match_dictionary_dir: str | None = None
    match_weights_dir: str | None = None
    match_rate_limit: int = Field(default=30, ge=1)
    match_rate_window_s: int = Field(default=60, ge=1)


@lru_cache(maxsize=1)
def get_search_settings() -> SearchSettings:
    return SearchSettings()


@lru_cache(maxsize=1)
def get_match_settings() -> MatchSettings:
    return MatchSettings()
