"""FastAPI application: liveness and readiness only in S1.

`/healthz` answers "is this process alive" and never touches the database — a liveness
probe that fails on a database blip restarts a healthy process.

`/readyz` round-trips the database and returns 503 when it cannot. The probe is a
dependency so tests can substitute a failure without a database.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Response, status
from fastapi.responses import JSONResponse

from jobindex import __version__
from jobindex.api.match_routes import router as match_router
from jobindex.api.monitoring import router as monitoring_router
from jobindex.api.rate_limit import get_local_rate_limiter, get_rate_limiter
from jobindex.api.search_routes import (
    install_search_error_handlers,
)
from jobindex.api.search_routes import (
    router as search_router,
)
from jobindex.db.session import check_database
from jobindex.settings import get_settings

logger = logging.getLogger(__name__)

DbProbe = Callable[[], Awaitable[None]]

READYZ_DEADLINE_SECONDS = 3
# Database connection timeout from connect_args (3 seconds in production)
DB_CONNECT_TIMEOUT_SECONDS = 3


def _log_readiness_timing(
    *,
    event: str,
    started: float,
    deadline: float,
    connect_timeout_seconds: int | None = None,
    duration_ms: int | None = None,
    exception_type: str | None = None,
) -> None:
    """Emit a single structured, sanitized readiness timing log line.

    Distinguishes the configured database connection timeout from the
    end-to-end application deadline.
    """
    now = time.monotonic()
    line = {
        "event": "readiness_timing",
        "outcome": event,
        "elapsed_ms": round((now - started) * 1000),
        "remaining_ms": max(0, round((deadline - now) * 1000)),
        "connect_timeout_seconds": connect_timeout_seconds,
        "duration_ms": duration_ms,
        "exception_type": exception_type,
    }
    line = {k: v for k, v in line.items() if v is not None}
    try:
        print(json.dumps(line, separators=(",", ":")), file=sys.stdout, flush=True)
    except Exception:  # pragma: no cover - diagnostic sink is best effort
        return


def get_db_probe() -> DbProbe:
    return check_database


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)

    # SEC-05 / D5: interactive docs and the OpenAPI schema are
    # disabled in production; development environments keep them.
    docs_enabled = not settings.is_production
    app = FastAPI(
        title="JobIndex",
        version=__version__,
        description="Deduplicated, current, auditable job index.",
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    app.include_router(monitoring_router)
    app.include_router(search_router)
    app.include_router(match_router)
    install_search_error_handlers(app)

    @app.get("/healthz", tags=["ops"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", tags=["ops"])
    async def readyz(
        response: Response,
        probe: Annotated[DbProbe, Depends(get_db_probe)],
    ) -> Any:
        started = time.monotonic()
        deadline = started + READYZ_DEADLINE_SECONDS
        try:
            await probe()
        except Exception as exc:
            _log_readiness_timing(
                event="failed",
                started=started,
                deadline=deadline,
                connect_timeout_seconds=DB_CONNECT_TIMEOUT_SECONDS,
                exception_type=type(exc).__name__,
            )
            logger.warning("readiness probe failed: %s", type(exc).__name__)
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            # SEC-19: fixed public error contract; the exception
            # class stays in server-side logs only.
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "not_ready", "detail": "database unavailable"},
            )
        _log_readiness_timing(
            event="ok",
            started=started,
            deadline=deadline,
            connect_timeout_seconds=DB_CONNECT_TIMEOUT_SECONDS,
        )
        return {"status": "ready", "database": "ok"}

    return app


def create_local_search_app() -> FastAPI:
    """Explicit development entrypoint. Vercel imports the independent app below."""
    local_app = create_app()
    local_app.dependency_overrides[get_rate_limiter] = get_local_rate_limiter
    return local_app


app = create_app()
