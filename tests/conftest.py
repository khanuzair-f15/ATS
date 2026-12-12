"""pytest configuration: offline fixture, markers, shared test utilities."""

from __future__ import annotations

import os
import socket
from collections.abc import Generator
from dataclasses import dataclass

import pytest

# Set local rate limiter mode for all tests to avoid "Shared search rate
# limiter unavailable". This MUST be set before any jobindex import that
# reads it (jobindex.api.rate_limit is only imported inside test modules).
os.environ["JOBINDEX_SEARCH_LIMITER_MODE"] = "local"


def pytest_sessionstart(session: pytest.Session) -> None:
    """Provision canonical dictionary v1 from its preserved wrapper.

    The 21.6 MB artefact is excluded from the preserved tree; without
    provisioning, dictionary tests fail (and canonical tests silently
    skip) in a clean checkout. Fail-closed: any hash mismatch aborts the
    session instead of masking coverage. Provisioning is not activation
    (v1 remains DO NOT ACTIVATE).
    """
    import importlib.util
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    script = root / "scripts" / "skills" / "provision_dictionary_v1.py"
    spec = importlib.util.spec_from_file_location("provision_dictionary_v1", script)
    if spec is None or spec.loader is None:
        raise pytest.UsageError(f"cannot load {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.provision(root)
    except Exception as exc:
        raise pytest.UsageError(
            f"dictionary v1 provisioning failed (fail-closed): {exc}"
        ) from exc
print(
    "conftest.py: Set JOBINDEX_SEARCH_LIMITER_MODE="
    f"{os.environ.get('JOBINDEX_SEARCH_LIMITER_MODE')}"
)


@dataclass
class _TestSearchSettings:
    """Complete mock SearchSettings for tests.

    Values are derived from the supplied environment, not fixed defaults: a test
    that overrides JOBINDEX_SEARCH_* variables must observe those values, while
    missing/empty variables fail closed exactly like the production class:
    construction succeeds and require_* raise at use (ERR-D-2026-185).
    """
    search_database_url: str
    search_cursor_secret: str

    def require_search_database_url(self) -> str:
        if not self.search_database_url or not self.search_database_url.strip():
            raise ValueError(
                "JOBINDEX_SEARCH_DATABASE_URL is required for the search path "
                "and has no fallback to the operational database"
            )
        return self.search_database_url.strip()

    def require_search_cursor_secret(self) -> str:
        if not self.search_cursor_secret or not self.search_cursor_secret.strip():
            raise ValueError(
                "JOBINDEX_SEARCH_CURSOR_SECRET is required for signed search cursors"
            )
        return self.search_cursor_secret.strip()


@pytest.fixture(autouse=True)
def clear_settings_cache():
    """Clear lru_cache on settings functions so test overrides take effect."""
    from jobindex.settings import get_search_settings, get_settings
    get_settings.cache_clear()
    get_search_settings.cache_clear()
    yield
    get_settings.cache_clear()
    get_search_settings.cache_clear()


@pytest.fixture(autouse=True)
def clear_shared_sitemap_cache():
    """Isolate tests from the process-wide sitemap cache (ERR-D-2026-044).

    Production shares one platform-sitemap fetch across consumers;
    tests must not observe another test's cached documents.
    """
    from jobindex.connectors.sitemap_engine import SHARED_SITEMAP_CACHE
    SHARED_SITEMAP_CACHE.clear()
    yield
    SHARED_SITEMAP_CACHE.clear()


@pytest.fixture(autouse=True)
def mock_search_settings(monkeypatch):
    """Provide an env-faithful mock SearchSettings for tests.

    Reads JOBINDEX_SEARCH_DATABASE_URL and JOBINDEX_SEARCH_CURSOR_SECRET from
    the environment and returns settings built from those actual values.
    Construction never raises: like production, missing or empty variables
    fail closed at require_* use, so paths that never resolve search
    settings (e.g. the deployment entrypoint limiter check) reach their
    own contracts instead of being masked by an eager mock failure
    (ERR-D-2026-185).
    """
    def _mock_search_settings():
        db_url = os.getenv("JOBINDEX_SEARCH_DATABASE_URL", "").strip()
        cursor_secret = os.getenv("JOBINDEX_SEARCH_CURSOR_SECRET", "").strip()

        return _TestSearchSettings(
            search_database_url=db_url,
            search_cursor_secret=cursor_secret,
        )
    monkeypatch.setattr("jobindex.settings.get_search_settings", _mock_search_settings)

# -----------------------------------------------------------------------------
# no_network: autouse fixture that blocks all outbound socket connections
# -----------------------------------------------------------------------------
#
# This fixture is autouse so every test runs offline by default. Tests that need
# a live database are marked with @pytest.mark.db and skip the guard.
#
# Implementation: subclass socket.socket and override connect/connect_ex/getaddrinfo
# to raise an AssertionError with a clear message. This is stricter than monkeypatch
# because it catches direct socket() calls too.
# -----------------------------------------------------------------------------


class _BlockingSocket(socket.socket):
    """socket.socket subclass that refuses to connect to non-localhost addresses.

    Allows localhost connections so the asyncio proactor event loop can create its
    internal socketpair on Windows.
    """

    def connect(self, address):  # type: ignore[override]
        host = address[0] if address else ""
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"network call blocked: socket.connect({address!r})")
        return super().connect(address)

    def connect_ex(self, address):  # type: ignore[override]
        host = address[0] if address else ""
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"network call blocked: socket.connect_ex({address!r})")
        return super().connect_ex(address)

    @staticmethod
    def getaddrinfo(*args, **kwargs):  # type: ignore[override]
        # Allow localhost resolution
        host = args[0] if args else ""
        if host not in ("127.0.0.1", "::1", "localhost", ""):
            raise AssertionError(f"network call blocked: socket.getaddrinfo({args!r})")
        return socket.getaddrinfo(*args, **kwargs)


@pytest.fixture(autouse=True)
def no_network(request: pytest.FixtureRequest) -> Generator[None, None, None]:
    """Fail any test that attempts a real socket connection, unless marked @pytest.mark.db."""
    if request.node.get_closest_marker("db"):
        yield
        return

    original_socket = socket.socket
    try:
        socket.socket = _BlockingSocket
        yield
    finally:
        socket.socket = original_socket


# -----------------------------------------------------------------------------
# Event loop policy for pytest-asyncio (avoids "no current event loop" on Windows)
# -----------------------------------------------------------------------------
# Configured via pyproject.toml: asyncio_default_fixture_loop_scope = "function"


# -----------------------------------------------------------------------------
# Shared FastAPI test client helper
# -----------------------------------------------------------------------------
@pytest.fixture
def app():
    from jobindex.api.app import create_app

    return create_app()


@pytest.fixture
async def async_client(app):
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client