"""Contract-compatible error responses for the public search API.

All error responses use the OpenAPI ``Error`` schema:

    {
      "error": "<error_code>",
      "message": "<human-readable message>",
      "request_id": "<uuid>"
    }

FastAPI's default 422 validation-error structure is replaced with this
contract format. No stack traces, SQL statements, credentials or private
configuration are ever exposed in responses.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any
from uuid import uuid4

from fastapi import Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, ValidationError


class ErrorResponse(BaseModel):
    """Strict public error projection matching docs/openapi.yaml #components/schemas/Error."""

    model_config = ConfigDict(extra="forbid")

    error: str
    message: str
    request_id: str


class SearchError(Exception):
    """Base class for search API errors with a defined HTTP status and error code."""

    status_code: int
    error_code: str

    def __init__(self, message: str, *, request_id: str | None = None) -> None:
        self.message = message
        self.request_id = request_id or str(uuid4())
        super().__init__(message)


class BadRequestError(SearchError):
    """HTTP 400 — malformed cursor, malformed UUID, or malformed request."""

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "bad_request"


class NotFoundError(SearchError):
    """HTTP 404 — job not found or not publicly eligible."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "not_found"


class UnprocessableError(SearchError):
    """HTTP 422 — invalid parameter values or combinations."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "unprocessable"


class TooManyRequestsError(SearchError):
    """HTTP 429 — rate limit exceeded."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    error_code = "too_many_requests"

    def __init__(
        self, message: str, *, retry_after: int | None = None, request_id: str | None = None
    ) -> None:
        super().__init__(message, request_id=request_id)
        self.retry_after = retry_after


class ServiceUnavailableError(SearchError):
    """HTTP 503 — database unavailable, missing config, timeout, or exhausted budget."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "service_unavailable"

    def __init__(
        self,
        message: str,
        *,
        retry_after: int | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message, request_id=request_id)
        self.retry_after = retry_after


class ServerError(SearchError):
    """HTTP 500 — unexpected internal failure."""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code = "server_error"


# ---------------------------------------------------------------------------
# Exception handlers
# ---------------------------------------------------------------------------


def _error_response(
    *,
    status_code: int,
    error_code: str,
    message: str,
    request_id: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a JSON error response matching the contract Error schema.

    Error responses carry ``Cache-Control: no-store`` (SEC-33): a
    cached 404/503 must never outlive a publication-state change.
    """
    body = ErrorResponse(error=error_code, message=message, request_id=request_id)
    merged_headers = {"Cache-Control": "no-store", **(headers or {})}
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json"),
        headers=merged_headers,
    )


async def search_error_handler(request: Request, exc: SearchError) -> JSONResponse:
    """Handle SearchError subclasses into contract error responses."""
    headers: dict[str, str] = {}
    result = getattr(request.state, "rate_limit_result", None)
    if result is not None:
        headers.update({"X-RateLimit-Limit": str(result.limit),
                        "X-RateLimit-Remaining": str(result.remaining),
                        "X-RateLimit-Reset": str(result.reset_seconds)})
    if isinstance(exc, TooManyRequestsError) and exc.retry_after is not None:
        headers["Retry-After"] = str(exc.retry_after)
    if isinstance(exc, ServiceUnavailableError) and exc.retry_after is not None:
        headers["Retry-After"] = str(exc.retry_after)
    return _error_response(
        status_code=exc.status_code,
        error_code=exc.error_code,
        message=exc.message,
        request_id=exc.request_id,
        headers=headers,
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Replace FastAPI's default 422 validation-error structure with the contract format.

    Covers query-parameter validation failures (unknown/repeated scalars, invalid
    salary combinations, invalid limits, etc.) and invalid path parameters such as
    a malformed UUID for /v1/jobs/{id} (mapped to 400 per the contract).
    """
    request_id = str(uuid4())
    # Determine whether this is a path-parameter (UUID) validation failure -> 400,
    # otherwise a query/body parameter failure -> 422.
    is_path_param = False
    for error in exc.errors():
        loc = error.get("loc", ())
        if "path" in str(loc) or loc == ("path", "id"):
            is_path_param = True
            break
    if is_path_param:
        return _error_response(
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code="bad_request",
            message="Malformed UUID: job id must be a valid UUID.",
            request_id=request_id,
        )
    # Build a concise, contract-compatible message from the validation errors.
    parts: list[str] = []
    for error in exc.errors():
        loc = error.get("loc", ())
        loc_str = ".".join(str(part) for part in loc if part not in ("body", "query"))
        msg = error.get("msg", "invalid value")
        parts.append(f"{loc_str}: {msg}" if loc_str else msg)
    message = "; ".join(parts) if parts else "Invalid request parameters."
    return _error_response(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        error_code="unprocessable",
        message=message,
        request_id=request_id,
    )


async def pydantic_validation_error_handler(
    request: Request, exc: ValidationError
) -> JSONResponse:
    """Handle raw pydantic ValidationError (e.g. from sync model init in threadpool).

    Converts to the contract 422 format, matching validation_error_handler.
    """
    request_id = str(uuid4())
    parts: list[str] = []
    for error in exc.errors():
        loc = error.get("loc", ())
        loc_str = ".".join(str(part) for part in loc if part not in ("body", "query"))
        msg = error.get("msg", "invalid value")
        parts.append(f"{loc_str}: {msg}" if loc_str else msg)
    message = "; ".join(parts) if parts else "Invalid request parameters."
    return _error_response(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        error_code="unprocessable",
        message=message,
        request_id=request_id,
    )


class SearchRoute(APIRoute):
    """Keep public validation and internal-error formatting local to search."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def public_response(request: Request) -> Response:
            try:
                return await handle(request)
            except SearchError:
                raise
            except RequestValidationError as exc:
                return await validation_error_handler(request, exc)
            except ValidationError as exc:
                if exc.title in {"SearchParams", "SourceParams"}:
                    return await pydantic_validation_error_handler(request, exc)
                raise ServerError("Public response validation failed.") from exc
            except Exception as exc:
                raise ServerError("Search request failed.") from exc

        return public_response


def install_error_handlers(app: Any) -> None:
    """Only search-specific exceptions have an application-level handler."""
    app.add_exception_handler(SearchError, search_error_handler)


__all__ = [
    "BadRequestError",
    "ErrorResponse",
    "NotFoundError",
    "SearchError",
    "ServerError",
    "ServiceUnavailableError",
    "TooManyRequestsError",
    "UnprocessableError",
    "install_error_handlers",
    "pydantic_validation_error_handler",
    "search_error_handler",
    "validation_error_handler",
]
