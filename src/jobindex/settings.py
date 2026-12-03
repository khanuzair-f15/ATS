"""Runtime configuration.

Secrets never live in the database (`source.config` has a `config_no_secrets` check).
They are resolved by `source.id` from the environment: `JOBINDEX_SECRET_<id>` or
`$JOBINDEX_SECRET_DIR/<id>` (ADR 0005). This module holds only process settings.

Search path configuration is independent of the operational extraction database and
fails closed when required search credentials are missing (ADR 0006 §7).
"""

from __future__ import annotations

from functools import lru_cache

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

    database_url: str = "postgresql+asyncpg://jobindex:jobindex@localhost:5432/jobindex"

    # Identifiable UA on every outbound request. A blank UA is a config error, not a default.
    user_agent: str = DEFAULT_USER_AGENT

    http_timeout_s: float = 20.0
    max_concurrency_per_host: int = 1
    request_jitter_ms: int = 250

    log_level: str = "INFO"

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

    # Bounded connection pool for the read-only search path.
    search_pool_size: int = 5
    search_max_overflow: int = 5
    # Pool class: "nullpool" (default, pgbouncer transaction mode) or "queuepool" (explicit opt-in for local/dev without pgbouncer).
    search_pool_class: str = "nullpool"
    # Connection timeout in seconds.
    search_connect_timeout_s: int = 3
    # Per-statement timeout in seconds (bounds any public query).
    search_statement_timeout_s: int = 10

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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


@lru_cache(maxsize=1)
def get_search_settings() -> SearchSettings:
    return SearchSettings()
