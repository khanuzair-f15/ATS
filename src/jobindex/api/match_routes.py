"""Gate 4 match API routes: POST /api/match + skill picker (backend only).

Phase 0 manual skill selection: clients submit skill IDs in the POST
body only (never the query string), page with signed match cursors,
and discover skills through the artefact-resident picker. Responses
follow the C6 error taxonomy: generic skill-set rejection (unknown /
retired / restricted IDs indistinguishable), byte-identical W4
restart bodies per code, 503 + Retry-After for admission deferral
(retryable ``budget_deferred``), epoch recomputation (QF-13a) and
statement timeout. Request bodies are never logged; the per-session
salt is derived server-side from the ``X-Match-Session`` token and
never leaves the server.

Activation is disabled by default (``JOBINDEX_MATCH_ENABLED``):
matching serves only when explicitly enabled with dictionary,
weights and key material configured — every missing piece fails
closed with 503. The quota (200-skill) class has its own activation
flag, off until the performance gates pass (Decision 3).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from jobindex.api.errors import SearchRoute
from jobindex.api.rate_limit import RateLimiter, get_rate_limiter
from jobindex.skills.matching import boundary
from jobindex.skills.matching import picker as picker_mod
from jobindex.skills.matching.service import (
    CODE_DISABLED,
    MatchPage,
    MatchRequestInput,
    MatchRuntime,
    MatchService,
    MatchServiceError,
    session_salt_for,
)

router = APIRouter(tags=["match"], route_class=SearchRoute)

MIN_SESSION_TOKEN_CHARS = 16


class MatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_ids: list[int]
    page_size: int = Field(default=20, ge=1, le=100)
    cursor: str | None = None
    filters: dict[str, Any] = Field(default_factory=dict)
    sort_mode: str = "match_score"
    formula_version: str | None = None
    dict_version: int | None = None


class MatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    score: int
    sort_at: datetime | None
    matched_skill_ids: list[int]


class MatchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[MatchResult]
    next_cursor: str | None
    bounded: bool
    dict_version: int
    weights_epoch: int
    formula_version: str
    match_class: str
    shape_form: str
    exact: bool


class PickerHitOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: int
    label: str
    domain: str
    matched_on: str


class PickerResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hits: list[PickerHitOut]
    dict_version: int


def _error(status: int, code: str, *, restart: bool = False,
           retry_after: int | None = None) -> JSONResponse:
    body: dict[str, Any] = {"error": {"code": code}}
    if restart:
        body["error"]["restart"] = True
    headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
    return JSONResponse(status_code=status, content=body, headers=headers)


def get_match_runtime(request: Request) -> MatchRuntime | None:
    return getattr(request.app.state, "match_runtime", None)


def get_match_pool(request: Request) -> Any:
    return getattr(request.app.state, "match_pool", None)


def get_picker(request: Request) -> picker_mod.PickerIndex | None:
    runtime = get_match_runtime(request)
    if runtime is None:
        return None
    cached = getattr(request.app.state, "match_picker", None)
    if cached is None:
        cached = picker_mod.PickerIndex(runtime.dictionary)
        request.app.state.match_picker = cached
    return cached


@router.post("/api/match", response_model=MatchResponse)
async def post_match(
    body: MatchBody,
    request: Request,
    session_token: Annotated[str | None, Header(alias="X-Match-Session")] = None,
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)] = None,  # type: ignore[assignment]
) -> Any:
    runtime = get_match_runtime(request)
    pool = get_match_pool(request)
    if runtime is None or pool is None or not runtime.enabled:
        return _error(503, CODE_DISABLED, retry_after=60)
    if session_token is None or len(session_token) < MIN_SESSION_TOKEN_CHARS:
        return _error(400, boundary.CODE_SKILL_SET_INVALID)
    client = request.client.host if request.client else "unknown"
    limit_result = await limiter.acquire(f"match:{client}")
    if not limit_result.allowed:
        return _error(429, "MATCH_RATE_LIMITED", retry_after=limit_result.retry_after)
    # Reject non-integer skill ids at the boundary (bool/float/str):
    # pydantic already coerces; re-check raw types via canonical form.
    service = MatchService(runtime)
    req = MatchRequestInput(
        skill_ids=tuple(body.skill_ids),
        session_salt=session_salt_for(runtime.keyring, session_token),
        page_size=body.page_size,
        cursor=body.cursor,
        filters=dict(body.filters),
        sort_mode=body.sort_mode,
        formula_version=body.formula_version,
        dict_version=body.dict_version,
    )
    try:
        service.precheck(req)
        async with pool.acquire() as conn:
            page: MatchPage = await service.execute(conn, req)
    except MatchServiceError as exc:
        return _error(exc.status, exc.code, restart=exc.restart,
                      retry_after=exc.retry_after)
    return MatchResponse(
        results=[
            MatchResult(
                job_id=r.job_id, score=r.score, sort_at=r.sort_at,
                matched_skill_ids=list(r.matched_skill_ids),
            )
            for r in page.results
        ],
        next_cursor=page.next_cursor, bounded=page.bounded,
        dict_version=page.dict_version, weights_epoch=page.weights_epoch,
        formula_version=page.formula_version, match_class=page.match_class,
        shape_form=page.shape_form, exact=page.exact,
    )


@router.get("/api/skills/search", response_model=PickerResponse)
async def search_skills(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=64)],
    limit: Annotated[int, Query(ge=1, le=picker_mod.MAX_LIMIT)] = picker_mod.DEFAULT_LIMIT,
) -> Any:
    runtime = get_match_runtime(request)
    index = get_picker(request)
    if runtime is None or index is None or not runtime.enabled:
        return _error(503, CODE_DISABLED, retry_after=60)
    hits = index.search(q, limit)
    return PickerResponse(
        hits=[
            PickerHitOut(skill_id=h.skill_id, label=h.label, domain=h.domain,
                         matched_on=h.matched_on)
            for h in hits
        ],
        dict_version=runtime.dictionary.dict_version,
    )
