"""Gate 4 match execution service: POST /api/match core (backend only).

Executes one match request end to end inside a single PostgreSQL
transaction (REPEATABLE READ snapshot): boundary validation, cursor
validation (W4 order), class-aware admission (quota.py: <=2 total,
<=1 quota-class), 2 s SET LOCAL statement timeout, exact integer
scoring (A_ARR / A-pruned with per-query proof / B2g verification
form), 5,000 cap with ``bounded`` flag, NULL-aware keyset paging.

Frozen contract (Gate 1 section 5 + C3 Decision 3 + C6 specs):
integer IDF ``idf1000_ln_v1`` weights pinned per (dict_version,
weights_epoch); score ``floor(10000*matched_w*min(count,5)/(user_w*5))``
(the min(count,5)/5 factor is the frozen small-count confidence
adjustment — a single final floor, never two-step rounding); order
``final_score DESC, sort_at DESC NULLS LAST, id ASC``; page-1 fails
closed with 503 during suspect/unsafe epochs (QF-13a); historical
cursors fail closed with W4 restart codes; unknown/retired/restricted
skill IDs are indistinguishable (one generic rejection); skill arrays
are request-scoped only and never persisted or logged.

Eligibility (C6 section 1, C-owned conditions): provenance-current,
match-eligible, open, canonical jobs under the pinned dictionary
version. Publication-policy wiring (condition 1) is F-owned and is
consumed through the ``skill_match_eligible`` derivation upstream.

Connection surface is asyncpg-shaped (duck-typed, as in admission.py).
Weights and the dictionary are artefact-resident (S11): the runtime
holds verified artefacts in memory; PostgreSQL stores only epoch
pointers/hashes.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from jobindex.skills.dictionary.loader import Dictionary
from jobindex.skills.matching import boundary, idf, quota
from jobindex.skills.matching import cursor as cursor_mod
from jobindex.skills.matching.cursor import (
    CursorPosition,
    EpochState,
    KeyRing,
    MatchCursorError,
    MatchQuery,
)

logger = logging.getLogger(__name__)

CAP = 5000
PAGE_SIZE_DEFAULT = 20
PAGE_SIZE_MAX = 100
PRUNE_WIDTH = 20_000
B2G_RARE_POOL_CAP = 5000
B2G_RARE_DF_FRACTION = 0.02

CODE_EPOCH_RECOMPUTING = "MATCH_EPOCH_RECOMPUTING"
CODE_ADMISSION_FULL = "MATCH_ADMISSION_FULL"
CODE_TIMEOUT = "MATCH_TIMEOUT"
CODE_FILTER_INVALID = "MATCH_FILTER_INVALID"
CODE_DISABLED = "MATCH_DISABLED"

# Phase 0 filter allowlist: equality filters over job columns, values
# validated against the frozen enum vocabularies before hashing.
FILTER_COLUMNS = {"remote_status": "remote_status", "employment_type": "employment_type"}
FILTER_VALUES = {
    "remote_status": frozenset({"remote", "hybrid", "onsite", "unknown"}),
    "employment_type": frozenset(
        {"full_time", "part_time", "contract", "internship", "temporary", "unknown"}
    ),
}


class MatchServiceError(Exception):
    """Client-visible match failure; ``code`` is the only exposed part."""

    def __init__(self, status: int, code: str, *, restart: bool = False,
                 retry_after: int | None = None) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.restart = restart
        self.retry_after = retry_after


@dataclass(frozen=True)
class EpochWeights:
    """Verified weights artefact for one (dict_version, weights_epoch)."""

    weights: dict[int, int]
    df_counts: dict[int, int]
    eligible_job_count: int
    _array: tuple[int, ...] = field(default=(), repr=False, compare=False)

    def weight_array(self, max_skill_id: int) -> list[int]:
        """Weight array for SQL subscript scoring.

        PostgreSQL arrays sent by asyncpg are 1-indexed: SQL ``W[s]``
        reads Python element ``s - 1``, so element ``i`` holds the
        weight of skill ``i + 1`` (absent skills take the df=0 weight).
        """
        df0 = idf.idf_weight(0, self.eligible_job_count)
        return [self.weights.get(sid, df0) for sid in range(1, max_skill_id + 1)]

    def user_weight(self, skill_ids: tuple[int, ...]) -> int:
        return sum(
            self.weights.get(sid, idf.idf_weight(0, self.eligible_job_count))
            for sid in skill_ids
        )


@dataclass
class MatchRuntime:
    """Artefact-resident runtime: dictionary, weights, keys, activation."""

    dictionary: Dictionary
    weights: dict[tuple[int, int], EpochWeights]
    keyring: KeyRing
    enabled: bool = False
    quota_enabled: bool = False

    @property
    def max_skill_id(self) -> int:
        return max(self.dictionary.skills, default=0)


class _Row(Protocol):
    def __getitem__(self, key: str) -> Any: ...


class PgConnection(Protocol):
    async def fetch(self, query: str, *args: object) -> list[_Row]: ...
    async def fetchval(self, query: str, *args: object) -> object: ...
    async def fetchrow(self, query: str, *args: object) -> object: ...
    async def execute(self, query: str, *args: object) -> object: ...
    def is_in_transaction(self) -> bool: ...
    def transaction(self, **kwargs: object) -> object: ...


@dataclass(frozen=True)
class MatchRequestInput:
    skill_ids: tuple[int, ...]
    session_salt: bytes
    page_size: int = PAGE_SIZE_DEFAULT
    cursor: str | None = None
    filters: dict[str, object] = field(default_factory=dict)
    sort_mode: str = cursor_mod.SORT_MODE_MATCH
    formula_version: str | None = None
    dict_version: int | None = None
    force_form: quota.ShapeForm | None = None  # verification only (tests/bench)


@dataclass(frozen=True)
class MatchResultRow:
    job_id: str
    score: int
    sort_at: datetime | None
    matched_skill_ids: tuple[int, ...]


@dataclass(frozen=True)
class MatchPage:
    results: tuple[MatchResultRow, ...]
    next_cursor: str | None
    bounded: bool
    dict_version: int
    weights_epoch: int
    formula_version: str
    match_class: str
    shape_form: str
    exact: bool
    candidate_count_capped: int  # min(E, PRUNE_WIDTH+1); aggregate metadata


def _log_outcome(**fields: object) -> None:
    """Allowlisted structured log (C6 section 3): codes/counts only."""
    allowed = {
        "event", "code", "match_class", "shape_form", "exact", "bounded",
        "skill_count", "result_count", "candidate_count_capped",
        "dict_version", "weights_epoch", "latency_ms", "admission",
    }
    safe = {k: v for k, v in fields.items() if k in allowed}
    logger.info("match %s", safe)


def validate_filters(filters: dict[str, object]) -> dict[str, str]:
    """Validate filters against the Phase 0 allowlist; generic rejection."""
    out: dict[str, str] = {}
    for key, value in filters.items():
        if key not in FILTER_COLUMNS or not isinstance(value, str):
            raise MatchServiceError(400, CODE_FILTER_INVALID)
        if value not in FILTER_VALUES[key]:
            raise MatchServiceError(400, CODE_FILTER_INVALID)
        out[key] = value
    return out


def _epoch_state_of(status: str, dropped: bool, retired: bool) -> EpochState:
    # Suspect/unsafe outrank dropped/retired (mirrors
    # skill_epoch_cursor_state and loader.classify_epoch_state): a
    # condemned epoch is dropped *because* it is unsafe, and its
    # cursors must restart as EPOCH_UNSAFE (safety), never as the
    # benign window-expiry EPOCH_RETIRED.
    if status in ("suspect", "unsafe"):
        return status  # type: ignore[return-value]
    if retired or dropped:
        return "retired"
    return {
        "current": "current",
        "superseded": "superseded_safe",
    }.get(status, "unknown")  # type: ignore[return-value]


# Candidate reads go through the security_barrier view
# match_candidate_job (migration 0049): the serving reader role
# holds no SELECT on job.skill_ids (reader-surface denial, sec
# battery), and the view enforces the eligibility predicates at
# the database boundary. The predicates below stay as
# defence-in-depth and carry the dict_version pin the view
# deliberately does not bake in (pinned superseded dictionaries
# must remain servable for cursor sessions).
_ELIGIBLE = (
    "j.skill_match_eligible AND j.skill_provenance_state = 'current' "
    "AND j.skill_dict_version = $1 AND j.status = 'open' "
    "AND (j.is_canonical OR (j.cluster_id IS NULL AND j.merged_into_job_id IS NULL)) "
    "AND j.skill_ids && $2::int[]"
)


def _filter_sql(filters: dict[str, str], start_param: int) -> tuple[str, list[object]]:
    parts: list[str] = []
    params: list[object] = []
    n = start_param
    for key in sorted(filters):
        parts.append(f" AND j.{FILTER_COLUMNS[key]}::text = ${n}")
        params.append(filters[key])
        n += 1
    return "".join(parts), params


def _keyset_sql(position: CursorPosition, start_param: int) -> tuple[str, list[object]]:
    """NULL-aware keyset predicate over (final_score, sort_at, id uuid).

    The cursor carries the F-3B-7 pinned ``UUID.int`` encoding; the
    SQL parameter is the decoded uuid (never the decimal text of the
    integer, which is not a uuid). Integer order and PostgreSQL uuid
    order coincide (bytewise over the 16 big-endian bytes; Gate 3c
    harness proof), so the keyset comparison is order-exact.
    """
    job_id = position.job_uuid()
    if position.sort_at is not None:
        sql = (
            f" AND (final_score < ${start_param}"
            f" OR (final_score = ${start_param} AND (sort_at < ${start_param + 1}"
            f" OR sort_at IS NULL"
            f" OR (sort_at = ${start_param + 1} AND id > ${start_param + 2}::uuid))))"
        )
        return sql, [position.score, position.sort_at, job_id]
    sql = (
        f" AND (final_score < ${start_param}"
        f" OR (final_score = ${start_param} AND sort_at IS NULL"
        f" AND id > ${start_param + 1}::uuid))"
    )
    return sql, [position.score, job_id]


class MatchService:
    def __init__(self, runtime: MatchRuntime) -> None:
        self._rt = runtime

    def precheck(
        self, req: MatchRequestInput
    ) -> tuple[tuple[int, ...], dict[str, str], quota.MatchClass]:
        """All validation that needs no database (route runs this
        before acquiring a connection, so invalid or deferred
        requests hold no connection — M18 discipline)."""
        rt = self._rt
        if not rt.enabled:
            raise MatchServiceError(503, CODE_DISABLED, retry_after=60)
        if not 1 <= req.page_size <= PAGE_SIZE_MAX:
            raise MatchServiceError(400, boundary.CODE_SKILL_SET_INVALID)
        try:
            boundary.validate_sort_mode(req.sort_mode)
        except boundary.BoundaryRejection as exc:
            raise MatchServiceError(400, exc.code) from exc
        if req.formula_version is not None and req.formula_version != idf.FORMULA_VERSION:
            raise MatchServiceError(400, cursor_mod.CODE_SKILL_SET_CHANGED, restart=True)
        filters = validate_filters(req.filters)
        # Canonicalize (types/count) before any DB work; visibility is
        # checked against the pinned dict version inside the snapshot.
        try:
            canonical = cursor_mod.canonical_skill_ids(req.skill_ids)
        except ValueError as exc:
            raise MatchServiceError(400, boundary.CODE_SKILL_SET_INVALID) from exc
        match_class = quota.classify(len(canonical))
        if match_class is quota.MatchClass.QUOTA_200 and not rt.quota_enabled:
            # Decision 3: quota class unavailable for public activation
            # until performance gates pass; deferral is retryable.
            raise MatchServiceError(503, CODE_ADMISSION_FULL, retry_after=60)
        return canonical, filters, match_class

    async def execute(self, conn: PgConnection, req: MatchRequestInput) -> MatchPage:
        started = time.monotonic()
        canonical, filters, match_class = self.precheck(req)

        txn = conn.transaction(isolation="repeatable_read")
        await txn.start()  # type: ignore[attr-defined]
        try:
            page = await self._execute_in_txn(conn, req, canonical, filters, match_class)
        except MatchServiceError:
            await txn.rollback()  # type: ignore[attr-defined]
            raise
        except Exception as exc:
            await txn.rollback()  # type: ignore[attr-defined]
            if type(exc).__name__ == "QueryCanceledError" or getattr(
                exc, "sqlstate", None
            ) == "57014":
                _log_outcome(event="timeout", code=CODE_TIMEOUT,
                             match_class=match_class.value,
                             latency_ms=round((time.monotonic() - started) * 1000))
                raise MatchServiceError(503, CODE_TIMEOUT, retry_after=1) from exc
            raise
        await txn.commit()  # type: ignore[attr-defined]
        _log_outcome(
            event="page", match_class=page.match_class, shape_form=page.shape_form,
            exact=page.exact, bounded=page.bounded, skill_count=len(canonical),
            result_count=len(page.results),
            candidate_count_capped=page.candidate_count_capped,
            dict_version=page.dict_version, weights_epoch=page.weights_epoch,
            latency_ms=round((time.monotonic() - started) * 1000),
        )
        return page

    async def _execute_in_txn(
        self,
        conn: PgConnection,
        req: MatchRequestInput,
        canonical: tuple[int, ...],
        filters: dict[str, str],
        match_class: quota.MatchClass,
    ) -> MatchPage:
        rt = self._rt
        await conn.execute(
            f"SET LOCAL statement_timeout = {quota.STATEMENT_TIMEOUT_MS}"
        )
        # --- snapshot reads: dict/epoch state (W4 steps 6-7 snapshot) ---
        dict_rows = await conn.fetch(
            "SELECT dict_version, status FROM skill_dictionary_version"
        )
        retained = frozenset(
            int(r["dict_version"]) for r in dict_rows
            if r["status"] in ("active", "superseded")
        )
        active_dv = next(
            (int(r["dict_version"]) for r in dict_rows if r["status"] == "active"), None
        )
        epoch_rows = await conn.fetch(
            "SELECT dict_version, weights_epoch, status, "
            "(dropped_at IS NOT NULL) AS dropped, (retired_at IS NOT NULL) AS retired "
            "FROM skill_weights_epoch"
        )
        states: dict[tuple[int, int], EpochState] = {
            (int(r["dict_version"]), int(r["weights_epoch"])): _epoch_state_of(
                str(r["status"]), bool(r["dropped"]), bool(r["retired"])
            )
            for r in epoch_rows
        }

        position: CursorPosition | None = None
        if req.cursor is not None:
            query = MatchQuery(
                skill_ids=canonical, dict_version=0, weight_epoch=0,
                formula_version=idf.FORMULA_VERSION, filters=filters,
                sort_mode=req.sort_mode,
            )
            try:
                payload = cursor_mod.validate_cursor(
                    keyring=rt.keyring, session_salt=req.session_salt, query=query,
                    cursor=req.cursor, retained_dict_versions=retained,
                    epoch_state=lambda dv, we: states.get((dv, we), "unknown"),
                )
            except MatchCursorError as exc:
                raise MatchServiceError(400, exc.code, restart=True) from exc
            dv, we = payload.dict_version, payload.weight_epoch
            position = payload.position()
        else:
            dv_opt = req.dict_version if req.dict_version is not None else active_dv
            if dv_opt is None:
                return self._sentinel_page(match_class)
            dv = dv_opt
            if dv not in retained:
                raise MatchServiceError(
                    400, cursor_mod.CODE_DICT_RETIRED, restart=True
                )
            we_opt = self._servable_current_epoch(dv, states)
            if we_opt is None:
                if any(
                    s in ("suspect", "unsafe")
                    for (edv, _), s in states.items() if edv == dv
                ):
                    raise MatchServiceError(503, CODE_EPOCH_RECOMPUTING, retry_after=5)
                return self._sentinel_page(match_class, dv=dv)
            we = we_opt

        # Skill visibility against the pinned dictionary version.
        if dv != rt.dictionary.dict_version:
            # Artefact for a superseded retained version must be loaded
            # to serve pinned sessions; fail closed if absent.
            raise MatchServiceError(503, CODE_EPOCH_RECOMPUTING, retry_after=5)
        try:
            boundary.validate_skill_set_for_match(
                canonical, visible_skill_ids=rt.dictionary.visible_skill_ids()
            )
        except boundary.BoundaryRejection as exc:
            raise MatchServiceError(400, exc.code) from exc

        epoch_weights = rt.weights.get((dv, we))
        if epoch_weights is None or epoch_weights.eligible_job_count < 1:
            raise MatchServiceError(503, CODE_EPOCH_RECOMPUTING, retry_after=5)

        # --- admission (before candidate generation; waits hold nothing) ---
        outcome = await quota.try_acquire_class_pg(conn, match_class)
        if not outcome.admitted:
            _log_outcome(event="admission", code=CODE_ADMISSION_FULL,
                         match_class=match_class.value, admission="budget_deferred")
            raise MatchServiceError(
                503, CODE_ADMISSION_FULL, retry_after=1
            )

        user_w = epoch_weights.user_weight(canonical)
        w_array = epoch_weights.weight_array(rt.max_skill_id)
        w_max = max(w_array) if w_array else 0
        fsql, fparams = _filter_sql(filters, 3)
        base_params: list[object] = [dv, list(canonical), *fparams]
        eligible_sql = _ELIGIBLE + fsql

        e_capped = int(  # type: ignore[call-overload]
            await conn.fetchval(
                f"SELECT count(*) FROM (SELECT 1 FROM match_candidate_job j WHERE {eligible_sql} "  # noqa: S608
                f"LIMIT {PRUNE_WIDTH + 1}) t",
                *base_params,
            )
        )
        bounded = e_capped > CAP
        multi_skill = len(canonical) >= 3
        decision = quota.select_shape(match_class, e_capped, multi_skill=multi_skill)
        form = req.force_form or decision.form

        rows: list[MatchResultRow]
        exact: bool
        form_label = form.value
        if form is quota.ShapeForm.A_ARR:
            rows, exact = await self._run_a_arr(
                conn, eligible_sql, base_params, w_array, user_w, position, req.page_size
            )
        elif form is quota.ShapeForm.A_PRUNED:
            rows, exact, form_label = await self._run_a_pruned(
                conn, eligible_sql, base_params, w_array, user_w, w_max,
                position, req.page_size,
            )
        else:
            rows, exact = await self._run_b2g(
                conn, eligible_sql, base_params, w_array, user_w,
                canonical, epoch_weights, position, req.page_size,
            )

        next_cursor: str | None = None
        if len(rows) > req.page_size:
            rows = rows[: req.page_size]
            last = rows[-1]
            query = MatchQuery(
                skill_ids=canonical, dict_version=dv, weight_epoch=we,
                formula_version=idf.FORMULA_VERSION, filters=filters,
                sort_mode=req.sort_mode,
            )
            next_cursor = cursor_mod.mint_cursor(
                keyring=rt.keyring, session_salt=req.session_salt, query=query,
                position=CursorPosition.from_job_uuid(
                    score=last.score, sort_at=last.sort_at,
                    job_id=uuid_job_id(last.job_id),
                ),
            )
        return MatchPage(
            results=tuple(rows), next_cursor=next_cursor, bounded=bounded,
            dict_version=dv, weights_epoch=we, formula_version=idf.FORMULA_VERSION,
            match_class=match_class.value, shape_form=form_label, exact=exact,
            candidate_count_capped=e_capped,
        )

    @staticmethod
    def _servable_current_epoch(
        dv: int, states: dict[tuple[int, int], EpochState]
    ) -> int | None:
        for (edv, we), state in states.items():
            if edv == dv and state == "current" and we > 0:
                return we
        return None

    @staticmethod
    def _sentinel_page(match_class: quota.MatchClass, dv: int = 0) -> MatchPage:
        """Epoch-0 sentinel: dictionary not activated -> 200, empty (C6)."""
        return MatchPage(
            results=(), next_cursor=None, bounded=False, dict_version=dv,
            weights_epoch=0, formula_version=idf.FORMULA_VERSION,
            match_class=match_class.value, shape_form=quota.ShapeForm.A_ARR.value,
            exact=True, candidate_count_capped=0,
        )

    async def _run_a_arr(
        self, conn: PgConnection, eligible_sql: str, base_params: list[object],
        w_array: list[int], user_w: int, position: CursorPosition | None,
        page_size: int,
    ) -> tuple[list[MatchResultRow], bool]:
        n = len(base_params) + 1
        ksql: str
        kparams: list[object]
        ksql, kparams = ("", [])
        if position is not None:
            ksql, kparams = _keyset_sql(position, n + 2)
        sql = (
            "WITH scored AS ("  # noqa: S608 - constants + bound params
            " SELECT j.id, j.sort_at,"
            f" (10000 * sum((${n}::int[])[s]) * LEAST(COALESCE(j.job_skill_count, 0), 5)"
            f" / ({user_w} * 5))::int AS final_score,"
            " array_agg(s ORDER BY s) AS matched"
            " FROM match_candidate_job j, unnest(j.skill_ids & $2::int[]) AS s"
            f" WHERE {eligible_sql}"
            " GROUP BY j.id, j.sort_at, j.job_skill_count),"
            " capped AS (SELECT * FROM scored"
            " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
            f" LIMIT {CAP})"
            " SELECT id, sort_at, final_score, matched FROM capped WHERE true"
            + ksql
            + " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
            f" LIMIT ${n + 1}"
        )
        fetched = await conn.fetch(sql, *base_params, w_array, page_size + 1, *kparams)
        return [self._row(r) for r in fetched], True

    def _pool_page_sql(
        self, eligible_sql: str, base_params: list[object], user_w: int,
        pool_sql: str, position: CursorPosition | None, page_size: int,
        extra_meta: str = "",
    ) -> tuple[str, list[object]]:
        """Score a pre-ranked pool in SQL; cap + keyset + page in SQL.

        Only page-size rows cross to Python (the pool stays in the
        database), so per-page cost is the frozen O(E) scan, not
        O(pool) transfer. ``extra_meta`` adds proof-input columns.
        """
        n = len(base_params) + 1
        ksql: str
        kparams: list[object]
        ksql, kparams = ("", [])
        if position is not None:
            ksql, kparams = _keyset_sql(position, n + 2)
        sql = (
            "WITH cand AS MATERIALIZED ("  # noqa: S608 - constants + bound params
            " SELECT j.id, j.sort_at, COALESCE(j.job_skill_count, 0) AS jsc,"
            " (j.skill_ids & $2::int[]) AS inter,"
            " cardinality(j.skill_ids & $2::int[]) AS ovl"
            f" FROM match_candidate_job j WHERE {eligible_sql}),"
            f" pool AS ({pool_sql}),"
            " scored AS ("
            " SELECT p.id, p.sort_at,"
            f" (10000 * sum((${n}::int[])[s]) * LEAST(p.jsc, 5)"
            f" / ({user_w} * 5))::int AS final_score,"
            " array_agg(s ORDER BY s) AS matched"
            " FROM pool p, unnest(p.inter) AS s GROUP BY p.id, p.sort_at, p.jsc),"
            " capped AS (SELECT * FROM scored"
            " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
            f" LIMIT {CAP})"
            f" SELECT id, sort_at, final_score, matched{extra_meta} FROM capped"
            " WHERE true"
            + ksql
            + " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC"
            f" LIMIT ${n + 1}"
        )
        return sql, kparams

    async def _run_a_pruned(
        self, conn: PgConnection, eligible_sql: str, base_params: list[object],
        w_array: list[int], user_w: int, w_max: int,
        position: CursorPosition | None, page_size: int,
    ) -> tuple[list[MatchResultRow], bool, str]:
        pool_sql = (
            "SELECT * FROM cand ORDER BY ovl DESC,"  # noqa: S608
            f" sort_at DESC NULLS LAST, id ASC LIMIT {PRUNE_WIDTH}"
        )
        meta = (
            ", (SELECT count(*) FROM pool) AS pool_n"  # noqa: S608 - constants + bound params
            ", (SELECT final_score FROM capped ORDER BY final_score DESC,"
            " sort_at DESC NULLS LAST, id ASC OFFSET 4999 LIMIT 1) AS s5"
            ", (SELECT ovl FROM cand"
            " ORDER BY ovl DESC, sort_at DESC NULLS LAST, id ASC"
            f" OFFSET {PRUNE_WIDTH} LIMIT 1) AS o_excl"
        )
        sql, kparams = self._pool_page_sql(
            eligible_sql, base_params, user_w, pool_sql, position, page_size,
            extra_meta=meta,
        )
        fetched = await conn.fetch(sql, *base_params, w_array, page_size + 1, *kparams)
        rows = [self._row(r) for r in fetched]
        exact = True
        if fetched:
            pool_n = int(fetched[0]["pool_n"])
            s5 = fetched[0]["s5"]
            o_excl = fetched[0]["o_excl"]
            if s5 is not None and o_excl is not None and pool_n >= CAP:
                bound = (10000 * int(o_excl) * w_max) // user_w
                exact = bound < int(s5)
        if not exact:
            # Proof failed: exact A_ARR fallback, relabelled in the
            # page metadata so a pruned claim is never made silently.
            fallback, _ = await self._run_a_arr(
                conn, eligible_sql, base_params, w_array, user_w, position, page_size
            )
            return fallback, True, quota.ShapeForm.A_ARR.value
        return rows, True, quota.ShapeForm.A_PRUNED.value

    async def _run_b2g(
        self, conn: PgConnection, eligible_sql: str, base_params: list[object],
        w_array: list[int], user_w: int, canonical: tuple[int, ...],
        epoch_weights: EpochWeights, position: CursorPosition | None,
        page_size: int,
    ) -> tuple[list[MatchResultRow], bool]:
        threshold = B2G_RARE_DF_FRACTION * epoch_weights.eligible_job_count
        rare = [s for s in canonical if epoch_weights.df_counts.get(s, 0) < threshold]
        pool_sql = (
            "SELECT * FROM cand ORDER BY ovl DESC,"  # noqa: S608
            f" sort_at DESC NULLS LAST, id ASC LIMIT {PRUNE_WIDTH}"
        )
        if rare:
            # The weights array is appended after base_params by the
            # caller of _pool_page_sql: rare ids take the next index,
            # weights the one after.
            rare_param = len(base_params) + 1
            weights_param = len(base_params) + 2
            pool_sql = (
                "SELECT * FROM ("  # noqa: S608 - constants + bound params
                " SELECT * FROM cand ORDER BY ovl DESC,"
                f" sort_at DESC NULLS LAST, id ASC LIMIT {PRUNE_WIDTH}"
                ") w UNION SELECT * FROM ("
                f" SELECT c.* FROM cand c WHERE c.inter && ${rare_param}::int[]"
                f" ORDER BY (SELECT COALESCE(sum((${weights_param}::int[])[s]), 0)"
                f" FROM unnest(c.inter & ${rare_param}::int[]) AS s) DESC,"
                " c.sort_at DESC NULLS LAST, c.id ASC"
                f" LIMIT {B2G_RARE_POOL_CAP}) r"
            )
            base_params = [*base_params, rare]
        sql, kparams = self._pool_page_sql(
            eligible_sql, base_params, user_w, pool_sql, position, page_size
        )
        fetched = await conn.fetch(sql, *base_params, w_array, page_size + 1, *kparams)
        return [self._row(r) for r in fetched], False

    @staticmethod
    def _row(r: _Row) -> MatchResultRow:
        sort_at = r["sort_at"]
        if isinstance(sort_at, datetime) and sort_at.tzinfo is None:
            sort_at = sort_at.replace(tzinfo=UTC)
        return MatchResultRow(
            job_id=str(r["id"]),
            score=int(r["final_score"]),
            sort_at=sort_at,
            matched_skill_ids=tuple(int(s) for s in (r["matched"] or ())),
        )


def session_salt_for(keyring: KeyRing, session_token: str) -> bytes:
    """Derive the per-session salt from the client's session token.

    The salt never leaves the server: it is an HMAC of the opaque
    session token under the domain-separated fingerprint key, so the
    client cannot compute fingerprints and different sessions produce
    unrelated salts. Production salt provisioning/rotation is Track F
    (DEP-C-21); rotation of the kid or the token restarts cursors.
    """
    import hashlib
    import hmac as hmac_mod

    _, fingerprint_key = cursor_mod.derive_keys(keyring.current)
    return hmac_mod.new(
        fingerprint_key,
        b"jobindex.match.session-salt.v1\x00" + session_token.encode("utf-8"),
        hashlib.sha256,
    ).digest()


def uuid_job_id(job_id: str) -> UUID:
    return UUID(job_id)
