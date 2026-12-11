"""Gate 3c skill extraction hook + canonical recompute worker.

Implements the Gate 3c worker contract
(``plans/track-c-resume-matching/c7-gate3-entry/gate3a-duties/
GATE3C_WORKER_CONTRACT.md``) on the real ingestion/persistence paths:

- Shared extraction hook after normalization (contract v1): both the
  generic and Greenhouse persist paths call
  :func:`extract_occurrences` with the normalized description text.
  The hook consumes the contract v1 declaration
  (:mod:`jobindex.skills.declarations`), checks the description hash
  and dictionary version against the stored pins, runs the C4 v2
  extraction engine, VA-encodes evidence
  (:mod:`jobindex.skills.occurrence_codec`), and writes through the
  M19 state machine (:mod:`jobindex.skills.extraction.state`).
- Generation fencing (F-3B-6, frozen at Gate 3b P11; supersedes the
  C-6 predicate form): an extraction attempt first claims a
  generation — ``skill_attempts`` CAS-increment from an attemptable
  state with ``skill_attempts < 5``; the new attempts value is the
  generation token and exactly one worker wins each generation.
  Write-back is fenced on (generation, attemptable state,
  description-hash pin captured at claim, active-dictionary pin);
  a stale generation cannot overwrite, and exactly one durable
  write lands per generation. No generation column is required.
  Non-attempt transitions (scope resets, deferrals, permission
  changes) write through the staged fence on (state, attempts,
  hash pin, dict pin) without consuming a generation.
- Canonical recompute via the SECURITY DEFINER path
  (``skill_recompute_write``) with epoch compare-and-swap (C-2),
  under the frozen lock order (C-1: source rows, then
  ``job … ORDER BY id FOR UPDATE``, then occurrences ``ORDER BY id``
  ``FOR SHARE``). VA Python-codec incremental recompute is the
  default mechanism (C-4); the decode working set is bounded by the
  segment (B-5).
- Segment admission consumes Track B sizing unchanged
  (:mod:`jobindex.skills.sizing`, B-1…B-9): actual pool cardinality
  measured at admission, ``T = S`` fallback, pairs term, remaining
  deadline with the 3.0 s holdback, 64 MB memory admission, and
  fail-closed deferral (``budget_deferred``) — never an unsized or
  partial write.
- Durable checkpoints: every worker run writes a ``fetch_run``
  checkpoint row (``worker_id='skill-recompute'``) with segment
  accounting; per-occurrence extraction state and job stale marks are
  themselves durable, so an interrupted run recovers by re-running —
  committed segments stay ``current``, uncommitted work rolls back
  and its jobs remain ``stale`` for the next run.
- Retryable vs terminal extraction states follow the M19 machine:
  transient failures are bounded at 5 attempts per
  (description-hash, dictionary-version) scope with backoff;
  terminal states leave only through an external change (content,
  route, dictionary, permission). A permission-basis change to
  ``permitted`` re-eligibilizes ``permission_blocked`` occurrences.
- Skill writes emit no ``change_event`` rows: the hook writes only
  skill columns and never calls the ingestion ``_event`` helpers
  (audited by the Gate 3c harness).

Dictionary activation remains prohibited (DO NOT ACTIVATE): with no
active dictionary version the hook defers extraction as
``budget_deferred`` without consuming attempts, and recompute
segments defer fail-closed.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from jobindex.db.models import (
    FetchRun,
    Job,
    JobOccurrence,
    PublicationApprovalRecord,
    SkillApprovalRecord,
    Source,
)
from jobindex.db.search import source_key_for
from jobindex.skills.approval_fold import eligible_sources
from jobindex.skills.declarations import (
    DescriptionAvailability,
    SkillDeclaration,
    declaration_for,
)
from jobindex.skills.dictionary.loader import DictionaryLoadError, load_dictionary
from jobindex.skills.extraction.dictionary import (
    AliasIndex,
    AliasRecord,
    ContextRule,
    MatchType,
)
from jobindex.skills.extraction.engine import extract
from jobindex.skills.extraction.state import (
    MAX_TRANSIENT_ATTEMPTS,
    Event,
    ExtractionRecord,
    State,
    apply,
    is_eligible,
    skip_current,
)
from jobindex.skills.occurrence_codec import decode, encode
from jobindex.skills.sizing import (
    blocked_backoff_s,
    choose_segment_size,
    classify_oversized,
    reserve_s,
)

WORKER_ID = "skill-recompute"
# Resolved against the repository root, never the process cwd: a
# worker launched outside the repo root must still find the
# artefact (RM-C-3C-02).
DEFAULT_DICTIONARY_DIR = (
    Path(__file__).resolve().parents[3] / "data" / "skill_dictionary" / "build"
)
# Shared detail budget (contract v1 §6 / GATE3C §6): 20 per run maximum,
# shared between ingestion detail fetches and skill follow-up work.
SHARED_DETAIL_BUDGET = 20
_CAS_RETRIES = 3


def description_hash16(description_text: str) -> bytes:
    """16-byte skill-scope description hash (schema CHECK: 16 octets)."""
    return hashlib.sha256(description_text.encode("utf-8")).digest()[:16]


def input_fingerprint(contributions: list[tuple[UUID, bytes, int]]) -> bytes:
    """16-byte recompute input fingerprint over contributing evidence.

    Contributions are ``(occurrence_id, skill_ids_enc, dict_version)``
    sorted by occurrence id, so the fingerprint changes iff the
    evidence set changes.
    """
    digest = hashlib.sha256()
    for occurrence_id, enc, dict_version in sorted(contributions, key=lambda c: str(c[0])):
        digest.update(occurrence_id.bytes)
        digest.update(enc)
        digest.update(dict_version.to_bytes(4, "big"))
    return digest.digest()[:16]


@dataclass(frozen=True)
class SkillRuntime:
    """Active dictionary + alias index for one extraction/recompute run."""

    dict_version: int
    index: AliasIndex


_runtime_cache: dict[tuple[str, int], SkillRuntime] = {}

# Requirement-vocabulary neighbours (C4 v2 context semantics; the
# synthetic Gate 2 set unions this vocabulary into every context rule).
_REQ_VOCAB = frozenset({
    "experience", "knowledge", "proficiency", "skills", "strong", "solid",
    "hands", "worked", "production", "modern", "tooling", "required",
    "erfahrung", "kenntnisse", "ervaring", "kennis", "vereist",
    "erforderlich", "gute", "goede",
})


def _context_rule(ref: str | None) -> ContextRule | None:
    """Map an artefact ``context_rule_ref`` to engine context data.

    Ref-level mapping only: per-alias curated neighbour sets remain
    dictionary-activation scope (register RM-C-3C-01). Unknown refs
    fail closed for context-required aliases by requiring requirement
    vocabulary neighbours, never by emitting unconditionally.
    """
    if ref is None:
        return None
    if ref == "tech-neighbour":
        return ContextRule(neighbours=_REQ_VOCAB, window=6, any_tech_skill=True)
    if ref == "go-language":
        return ContextRule(
            neighbours=_REQ_VOCAB, window=6,
            require_capitalized=True, reject_sentence_initial_capital=True,
        )
    return ContextRule(neighbours=_REQ_VOCAB, window=6)


async def active_dict_version(session: AsyncSession) -> int | None:
    version = await session.scalar(
        text("SELECT dict_version FROM skill_dictionary_version WHERE status = 'active'")
    )
    return int(version) if version is not None else None


async def load_runtime(
    session: AsyncSession, build_dir: Path = DEFAULT_DICTIONARY_DIR
) -> SkillRuntime | None:
    """Load the active dictionary runtime, or ``None`` when inactive.

    ``None`` is the DO-NOT-ACTIVATE steady state: callers defer
    fail-closed instead of extracting against an unapproved artefact.
    """
    version = await active_dict_version(session)
    if version is None:
        return None
    key = (str(build_dir), version)
    cached = _runtime_cache.get(key)
    if cached is not None:
        return cached
    try:
        dictionary = load_dictionary(build_dir, version)
    except DictionaryLoadError:
        return None
    records = []
    for alias in dictionary.aliases:
        try:
            match_type = MatchType(alias.match_mode)
        except ValueError:
            continue
        try:
            records.append(
                AliasRecord(
                    skill_id=alias.skill_id,
                    alias_text=alias.surface_form,
                    match_type=match_type,
                    context=_context_rule(alias.context_rule_ref),
                )
            )
        except ValueError:
            # Artefact token-mode aliases whose surface normalizes to
            # several tokens (e.g. 'C/C++') cannot be TOKEN records;
            # retry as NGRAM (same token sequence, ngram semantics)
            # and skip only when even that shape is invalid
            # (RM-C-3C-04).
            try:
                records.append(
                    AliasRecord(
                        skill_id=alias.skill_id,
                        alias_text=alias.surface_form,
                        match_type=MatchType.NGRAM,
                        context=_context_rule(alias.context_rule_ref),
                    )
                )
            except ValueError:
                continue
    runtime = SkillRuntime(dict_version=version, index=AliasIndex.from_records(records))
    _runtime_cache[key] = runtime
    return runtime


# ---------------------------------------------------------------------------
# Extraction hook
# ---------------------------------------------------------------------------


@dataclass
class ExtractionCounters:
    extracted: int = 0
    none_recognized: int = 0
    skipped_current: int = 0
    deferred: int = 0
    fenced: int = 0
    failed_transient: int = 0
    failed_permanent: int = 0
    unavailable_retryable: int = 0
    unavailable_terminal: int = 0
    permission_blocked: int = 0
    reeligibilized: int = 0
    not_eligible: int = 0


@dataclass(frozen=True)
class _StagedWrite:
    occurrence_id: UUID
    expected_state: str
    expected_attempts: int
    expected_hash: bytes | None
    expected_dict: int | None
    values: dict[str, Any]


def _record_of(occurrence: JobOccurrence) -> ExtractionRecord:
    return ExtractionRecord(
        state=State(occurrence.skill_extraction_state),
        content_hash=(
            occurrence.skill_description_hash.hex()
            if occurrence.skill_description_hash
            else ""
        ),
        dict_version=occurrence.skill_dict_version or 0,
        attempts=occurrence.skill_attempts,
        next_retry_at=(
            occurrence.skill_next_retry_at.timestamp()
            if occurrence.skill_next_retry_at
            else None
        ),
        purge_required=occurrence.skill_purge_required,
        last_error=occurrence.skill_last_error_code or "",
    )


def _staged(
    occurrence: JobOccurrence,
    record: ExtractionRecord,
    *,
    enc: bytes | None,
    dict_version: int | None,
    hash16: bytes | None,
    now: datetime,
) -> _StagedWrite:
    values: dict[str, Any] = {
        "skill_extraction_state": record.state.value,
        "skill_attempts": min(record.attempts, MAX_TRANSIENT_ATTEMPTS),
        "skill_next_retry_at": (
            datetime.fromtimestamp(record.next_retry_at, UTC)
            if record.next_retry_at is not None
            else None
        ),
        "skill_last_error_code": record.last_error or None,
        "skill_purge_required": record.purge_required,
    }
    if record.state.is_success:
        values["skill_ids_enc"] = enc
        values["skill_dict_version"] = dict_version
        values["skill_description_hash"] = hash16
    elif record.state is State.PERMISSION_BLOCKED:
        # M23 purge shape: evidence is cleared with the block.
        values["skill_ids_enc"] = None
        values["skill_description_hash"] = None
    return _StagedWrite(
        occurrence_id=occurrence.id,
        expected_state=occurrence.skill_extraction_state,
        expected_attempts=occurrence.skill_attempts,
        expected_hash=occurrence.skill_description_hash,
        expected_dict=occurrence.skill_dict_version,
        values=values,
    )


async def _apply_staged(session: AsyncSession, staged: _StagedWrite) -> bool:
    """Staged fenced write for non-attempt transitions.

    Fence: state AND attempts AND hash pin AND dict pin must still
    match the pins the transition was computed against (F-3B-6
    write-back fence, minus the generation claim that only
    extraction attempts take).
    """
    stmt = (
        update(JobOccurrence)
        .where(
            JobOccurrence.id == staged.occurrence_id,
            JobOccurrence.skill_extraction_state == staged.expected_state,
            JobOccurrence.skill_attempts == staged.expected_attempts,
            JobOccurrence.skill_description_hash.is_not_distinct_from(staged.expected_hash),
            JobOccurrence.skill_dict_version.is_not_distinct_from(staged.expected_dict),
        )
        .values(**staged.values)
    )
    result = cast("CursorResult[Any]", await session.execute(stmt))
    return bool(result.rowcount)


_ATTEMPTABLE = (
    State.PENDING.value,
    State.OUTDATED.value,
    State.BUDGET_DEFERRED.value,
    State.UNAVAILABLE_RETRYABLE.value,
    State.FAILED_TRANSIENT.value,
)


async def _claim_generation(
    session: AsyncSession, occurrence: JobOccurrence
) -> tuple[int, bytes | None] | None:
    """F-3B-6 generation claim: CAS-increment ``skill_attempts``.

    Exactly one worker wins each generation; the returned token is
    the new attempts value. Also captures the job's
    ``description_hash`` at claim time as the write-back hash pin.
    Returns ``None`` when the claim is refused (another worker won,
    state no longer attemptable, or the bounded scope is exhausted).
    """
    claim_hash = await session.scalar(
        select(Job.description_hash).where(Job.id == occurrence.job_id)
    )
    generation = await session.scalar(
        text(
            "UPDATE job_occurrence SET skill_attempts = skill_attempts + 1 "
            "WHERE id = :id AND skill_attempts = :expected "
            "AND skill_extraction_state = ANY(CAST(:attemptable AS text[])) "
            "AND skill_attempts < :cap RETURNING skill_attempts"
        ),
        {
            "id": occurrence.id,
            "expected": occurrence.skill_attempts,
            "attemptable": list(_ATTEMPTABLE),
            "cap": MAX_TRANSIENT_ATTEMPTS,
        },
    )
    if generation is None:
        return None
    return int(generation), claim_hash


async def _write_back(
    session: AsyncSession,
    occurrence: JobOccurrence,
    *,
    generation: int,
    claim_hash: bytes | None,
    record: ExtractionRecord,
    enc: bytes | None,
    dict_version: int,
    hash16: bytes | None,
) -> bool:
    """F-3B-6 fenced write-back for a claimed extraction attempt.

    Fence: generation (``skill_attempts`` = claimed token) AND
    attemptable state AND job ``description_hash`` still equals the
    claim-time pin AND the written dictionary version is still the
    active one. A 0-row result is fenced — the staged result is
    discarded, never forced.
    """
    values: dict[str, Any] = {
        "skill_extraction_state": record.state.value,
        "skill_next_retry_at": (
            datetime.fromtimestamp(record.next_retry_at, UTC)
            if record.next_retry_at is not None
            else None
        ),
        "skill_last_error_code": record.last_error or None,
    }
    if record.state.is_success:
        values["skill_ids_enc"] = enc
        values["skill_dict_version"] = dict_version
        values["skill_description_hash"] = hash16
    result = cast(
        "CursorResult[Any]",
        await session.execute(
            update(JobOccurrence)
        .where(
            JobOccurrence.id == occurrence.id,
            JobOccurrence.skill_attempts == generation,
            JobOccurrence.skill_extraction_state.in_(_ATTEMPTABLE),
            JobOccurrence.job_id == Job.id,
            Job.description_hash.is_not_distinct_from(claim_hash),
            text(
                ":dv = (SELECT dict_version FROM skill_dictionary_version "
                "WHERE status = 'active')"
            ).bindparams(dv=dict_version),
        )
            .values(**values)
            .execution_options(synchronize_session=False)
        ),
    )
    return bool(result.rowcount)


async def extract_occurrences(
    session: AsyncSession,
    *,
    source: Source,
    items: list[tuple[JobOccurrence, str, bool]],
    runtime: SkillRuntime | None,
    now: datetime | None = None,
    declaration: SkillDeclaration | None = None,
) -> ExtractionCounters:
    """Shared extraction hook, called after normalization in persist.

    ``items`` are ``(occurrence, normalized description_text,
    detail_fetched)`` triples for postings persisted in this run.
    ``detail_fetched`` records whether the shared detail budget
    actually fetched this posting's detail route. The caller owns the
    transaction; staged writes are fenced (C-6) and flushed here so
    stale-mark triggers compose inside the persist transaction.
    """
    counters = ExtractionCounters()
    now = now or datetime.now(UTC)
    now_s = now.timestamp()
    decl = declaration or declaration_for(source.platform_key)
    permitted = source.skill_permission_basis == "permitted"

    async def emit(staged: _StagedWrite) -> None:
        # Non-attempt transitions apply immediately so a following
        # generation claim fences against the exact post-transition
        # pins (F-3B-6 fence chain).
        if not await _apply_staged(session, staged):
            counters.fenced += 1

    for occurrence, description_text, detail_fetched in items:
        record = _record_of(occurrence)
        hash16 = description_hash16(description_text) if description_text else None
        hash_hex = hash16.hex() if hash16 else ""

        if not permitted:
            if record.state is not State.PERMISSION_BLOCKED:
                blocked = apply(
                    record, Event.PERMISSION_WITHDRAWN, now=now_s,
                    error="permission_basis_not_permitted",
                )
                await emit(
                    _staged(occurrence, blocked, enc=None, dict_version=None,
                            hash16=None, now=now)
                )
                counters.permission_blocked += 1
            continue
        if record.state is State.PERMISSION_BLOCKED:
            # Permission-change re-eligibility (M23): grant resets the
            # bounded attempt scope and re-enters pending. Evidence
            # was purged at block time, so the purge completes with
            # the grant (the purge-shape CHECK forbids
            # purge_required outside permission_blocked).
            record = apply(record, Event.PERMISSION_GRANTED, now=now_s)
            record = apply(record, Event.PURGE_COMPLETED, now=now_s)
            counters.reeligibilized += 1
            await emit(
                _staged(occurrence, record, enc=None, dict_version=None,
                        hash16=None, now=now)
            )
            # Fall through: the granted record is pending and may
            # extract in this same run under the new fence pins.
            occurrence = _with_record(occurrence, record)

        if runtime is None:
            # No active dictionary (DO NOT ACTIVATE): defer without
            # consuming attempts.
            if record.state in (State.PENDING, State.OUTDATED, State.BUDGET_DEFERRED):
                deferred = apply(record, Event.BUDGET_DEFERRED, now=now_s,
                                 error="no_active_dictionary")
                await emit(
                    _staged(occurrence, deferred, enc=None, dict_version=None,
                            hash16=None, now=now)
                )
                counters.deferred += 1
            continue

        if hash_hex and record.content_hash and record.content_hash != hash_hex:
            record = apply(record, Event.CONTENT_CHANGED, now=now_s,
                           new_content_hash=hash_hex)
            await emit(
                _staged(occurrence, record, enc=None, dict_version=None,
                        hash16=None, now=now)
            )
            occurrence = _with_record(occurrence, record)
        if record.dict_version and record.dict_version != runtime.dict_version:
            record = apply(record, Event.DICTIONARY_BUMPED, now=now_s,
                           new_dict_version=runtime.dict_version)
            await emit(
                _staged(occurrence, record, enc=None, dict_version=None,
                        hash16=None, now=now)
            )
            occurrence = _with_record(occurrence, record)

        if skip_current(record, content_hash=hash_hex, dict_version=runtime.dict_version):
            counters.skipped_current += 1
            continue
        # Availability re-eligibility: a retryable-unavailable record
        # whose description has now arrived (detail budget reached
        # it) re-enters pending; a terminal-unavailable record whose
        # declaration now offers a route does the same. Without
        # these transitions deferred work could never converge.
        if record.state is State.UNAVAILABLE_RETRYABLE and description_text.strip():
            record = apply(record, Event.DETAIL_AVAILABLE, now=now_s)
            await emit(
                _staged(occurrence, record, enc=None, dict_version=None,
                        hash16=None, now=now)
            )
            occurrence = _with_record(occurrence, record)
        elif record.state is State.UNAVAILABLE_TERMINAL and (
            decl.description_availability is not DescriptionAvailability.NONE
        ):
            record = apply(record, Event.ROUTE_AVAILABLE, now=now_s)
            await emit(
                _staged(occurrence, record, enc=None, dict_version=None,
                        hash16=None, now=now)
            )
            occurrence = _with_record(occurrence, record)
        if not is_eligible(record, now=now_s):
            counters.not_eligible += 1
            continue

        if not description_text.strip():
            await emit(
                _empty_description_write(
                    occurrence, record, decl, detail_fetched, now, now_s, counters
                )
            )
            continue

        # F-3B-6: claim a generation before extracting. Exactly one
        # worker wins; a refused claim is fenced, never forced.
        claim = await _claim_generation(session, occurrence)
        if claim is None:
            counters.fenced += 1
            continue
        generation, claim_hash = claim
        # The claim consumed this attempt: outcome records are
        # computed from attempts = generation - 1 so apply()'s
        # increment lands exactly on the generation token.
        from dataclasses import replace as _replace

        attempt_record = _replace(record, attempts=generation - 1)
        try:
            result = extract(description_text, runtime.index)
            skill_ids = sorted(result.skill_ids)
            enc = encode(skill_ids)
        except Exception as exc:  # engine/codec failure: bounded transient
            failed = apply(attempt_record, Event.EXTRACTION_FAILED_TRANSIENT,
                           now=now_s, error=f"extraction_error:{type(exc).__name__}")
            landed = await _write_back(
                session, occurrence, generation=generation,
                claim_hash=claim_hash, record=failed, enc=None,
                dict_version=runtime.dict_version, hash16=None,
            )
            if landed:
                counters.failed_transient += 1
            else:
                counters.fenced += 1
            continue
        event = (
            Event.EXTRACTION_SUCCEEDED_NONE if result.none_recognized
            else Event.EXTRACTION_SUCCEEDED
        )
        succeeded = apply(attempt_record, event, now=now_s)
        succeeded = _pin(succeeded, hash_hex, runtime.dict_version)
        landed = await _write_back(
            session, occurrence, generation=generation,
            claim_hash=claim_hash, record=succeeded, enc=enc,
            dict_version=runtime.dict_version, hash16=hash16,
        )
        if not landed:
            counters.fenced += 1
        elif result.none_recognized:
            counters.none_recognized += 1
        else:
            counters.extracted += 1

    await session.flush()
    return counters


def _with_record(occurrence: JobOccurrence, record: ExtractionRecord) -> JobOccurrence:
    """Snapshot of occurrence pins after an in-hook state transition.

    The fenced write for the follow-up transition must expect the
    intermediate pins; the ORM object is updated in place so the next
    staged write fences against the state this hook just wrote. The
    intermediate write itself is applied first (staged order), so the
    fence chain is exact.

    The snapshot mirrors exactly what ``_staged`` wrote for this
    record — never more. The occurrence is session-attached, so any
    attribute set here beyond the staged write is persisted by the
    next autoflush: writing ``skill_dict_version`` ahead of the
    re-extraction write-back pairs the new version with stale
    evidence (rejected by the registry fence when the bump retired
    a skill in that evidence; RM-C-G5I-02), and writing
    ``skill_description_hash`` ahead of extraction breaks the hash
    pin the same way. Dict/hash pins therefore move only on success
    records, exactly as in ``_staged``.
    """
    occurrence.skill_extraction_state = record.state.value
    occurrence.skill_attempts = min(record.attempts, MAX_TRANSIENT_ATTEMPTS)
    if record.state.is_success:
        occurrence.skill_dict_version = record.dict_version or None
        occurrence.skill_description_hash = (
            bytes.fromhex(record.content_hash) if record.content_hash else None
        )
    elif record.state is State.PERMISSION_BLOCKED:
        occurrence.skill_ids_enc = None
        occurrence.skill_description_hash = None
    occurrence.skill_next_retry_at = (
        datetime.fromtimestamp(record.next_retry_at, UTC)
        if record.next_retry_at is not None
        else None
    )
    occurrence.skill_purge_required = record.purge_required
    occurrence.skill_last_error_code = record.last_error or None
    return occurrence


def _pin(record: ExtractionRecord, hash_hex: str, dict_version: int) -> ExtractionRecord:
    from dataclasses import replace

    return replace(record, content_hash=hash_hex, dict_version=dict_version)


def _empty_description_write(
    occurrence: JobOccurrence,
    record: ExtractionRecord,
    decl: SkillDeclaration,
    detail_fetched: bool,
    now: datetime,
    now_s: float,
    counters: ExtractionCounters,
) -> _StagedWrite:
    """Contract v1 consumption: what an empty description means.

    - ``none`` availability: no route exists → terminal until a route
      change (``unavailable_terminal``).
    - ``detail``/``listing_partial`` with the detail route unfetched
      (shared budget spent or fetch failed): retryable gap
      (``unavailable_retryable``) — deferred work converges as the
      20/run budget reaches it on later runs.
    - ``listing``/``both`` with no text: the listing is the route and
      it carried no description → permanent per content hash.
    """
    availability = decl.description_availability
    if availability is DescriptionAvailability.NONE:
        nxt = apply(record, Event.DETAIL_UNAVAILABLE_TERMINAL, now=now_s,
                    error="no_description_route")
        counters.unavailable_terminal += 1
    elif availability in (
        DescriptionAvailability.DETAIL,
        DescriptionAvailability.LISTING_PARTIAL,
    ) and not detail_fetched:
        nxt = apply(record, Event.DETAIL_UNAVAILABLE_RETRYABLE, now=now_s,
                    error="detail_not_fetched")
        counters.unavailable_retryable += 1
    else:
        # No extraction attempt was claimed, so attempts do not move
        # (F-3B-6: attempts advance only via the generation claim);
        # the terminal state is scoped to this content hash.
        from dataclasses import replace as _replace

        nxt = _replace(record, state=State.FAILED_PERMANENT,
                       next_retry_at=None, last_error="no_description_text")
        counters.failed_permanent += 1
    return _staged(occurrence, nxt, enc=None, dict_version=None, hash16=None, now=now)


# ---------------------------------------------------------------------------
# Canonical recompute
# ---------------------------------------------------------------------------


def is_singleton_self_canonical(job: Job) -> bool:
    """B-CAND-01 route (b): a clusterless job with no merge evidence
    is its own singleton cluster for recompute/eligibility. A known
    duplicate loser always carries ``merged_into_job_id`` (and, per
    ``ck_job_merged_requires_cluster``, a cluster), so it never
    qualifies; two-key/M23/live-occurrence derivation is unchanged.
    Mirrors the SQL predicate in migration 0048."""
    return job.cluster_id is None and job.merged_into_job_id is None


def self_canonical_clause() -> ColumnElement[bool]:
    """SQLAlchemy form of (canonical OR singleton self-canonical)."""
    return or_(
        Job.is_canonical.is_(True),
        and_(Job.cluster_id.is_(None), Job.merged_into_job_id.is_(None)),
    )


def _servable(job: Job) -> bool:
    """Mirror of the definer clamp: canonical-or-singleton and open."""
    return (job.is_canonical or is_singleton_self_canonical(job)) and job.status == "open"


@dataclass
class RecomputeCounters:
    recomputed: int = 0
    fenced: int = 0
    failed: int = 0
    decode_errors: int = 0
    contributing_occurrences: int = 0


async def recompute_jobs(
    session: AsyncSession,
    job_ids: list[UUID],
    runtime: SkillRuntime,
) -> RecomputeCounters:
    """Recompute canonical unions for ``job_ids`` via the definer path.

    C-1 lock order: source rows ``FOR SHARE`` by id, jobs
    ``ORDER BY id FOR UPDATE``, occurrences ``ORDER BY id FOR
    SHARE``. Each write-back is the epoch CAS in
    ``skill_recompute_write`` (C-2); a 0-row result is fenced and the
    job is re-read and recomputed, bounded by ``_CAS_RETRIES``.
    """
    counters = RecomputeCounters()
    if not job_ids:
        return counters
    ordered = sorted(job_ids, key=str)
    source_ids = list(
        await session.scalars(
            select(JobOccurrence.source_id)
            .where(JobOccurrence.job_id.in_(ordered))
            .distinct()
        )
    )
    if source_ids:
        await session.execute(
            select(Source.id)
            .where(Source.id.in_(sorted(source_ids, key=str)))
            .order_by(Source.id)
            .with_for_update(read=True)
        )
    jobs = {
        job.id: job
        for job in await session.scalars(
            select(Job)
            .where(Job.id.in_(ordered))
            .order_by(Job.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    # The canonical union is over live occurrences of every cluster
    # member, not only the canonical job's own occurrences: a merge
    # loser's evidence still describes the canonical posting
    # (RM-C-3C-05). Expand the locked job set to cluster members
    # (still C-1: jobs ORDER BY id FOR UPDATE, then occurrences).
    cluster_ids = {job.cluster_id for job in jobs.values() if job.cluster_id}
    member_ids = set(ordered)
    if cluster_ids:
        member_ids.update(
            await session.scalars(
                select(Job.id)
                .where(Job.cluster_id.in_(sorted(cluster_ids, key=str)))
                .order_by(Job.id)
                .with_for_update()
            )
        )
    occurrences = list(
        await session.scalars(
            select(JobOccurrence)
            .where(JobOccurrence.job_id.in_(sorted(member_ids, key=str)))
            .order_by(JobOccurrence.id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    )
    # Derivation eligibility mirrors skill_derive_eligible_union
    # (0045, RM-C-SEC-18): the definer re-derives the union and
    # rejects any mismatch, so the worker must apply the identical
    # predicate — two-key approval fold + M23 basis over every
    # member occurrence's source (cluster members included).
    member_source_ids = {occ.source_id for occ in occurrences}
    member_sources = list(
        await session.scalars(
            select(Source).where(Source.id.in_(sorted(member_source_ids, key=str) or [uuid4()]))
        )
    )
    source_keys = {
        source.id: source_key_for(source.platform_key, source.tenant_key)
        for source in member_sources
    }
    keys = sorted(set(source_keys.values()))
    publication_records = list(
        await session.scalars(
            select(PublicationApprovalRecord).where(
                PublicationApprovalRecord.source_key.in_(keys or [""])
            )
        )
    )
    skill_records = list(
        await session.scalars(
            select(SkillApprovalRecord).where(SkillApprovalRecord.source_key.in_(keys or [""]))
        )
    )
    eligible_keys = eligible_sources(
        publication_records,
        skill_records,
        {source_keys[s.id]: s.skill_permission_basis for s in member_sources},
    )
    permitted_sources = {
        source_id for source_id, key in source_keys.items() if key in eligible_keys
    }
    member_jobs = {
        job.id: job
        for job in await session.scalars(
            select(Job).where(Job.id.in_(sorted(member_ids, key=str)))
        )
    }
    # Map each canonical job to its cluster members' occurrences.
    members_of: dict[UUID, list[UUID]] = {}
    if cluster_ids:
        member_rows = list(
            await session.execute(
                select(Job.id, Job.cluster_id).where(
                    Job.cluster_id.in_(sorted(cluster_ids, key=str))
                )
            )
        )
        by_cluster: dict[UUID, list[UUID]] = {}
        for member_id, cluster_id in member_rows:
            if cluster_id is not None:  # IN-filter excludes NULL; type guard
                by_cluster.setdefault(cluster_id, []).append(member_id)
        for job_id in ordered:
            job = jobs.get(job_id)
            if job is not None and job.cluster_id is not None:
                members_of[job_id] = by_cluster.get(job.cluster_id, [job_id])
    by_job: dict[UUID, list[JobOccurrence]] = {}
    for occurrence in occurrences:
        by_job.setdefault(occurrence.job_id, []).append(occurrence)

    for job_id in ordered:
        job = jobs.get(job_id)
        if job is None:
            continue
        for _attempt in range(_CAS_RETRIES):
            contributions: list[tuple[UUID, bytes, int]] = []
            union: set[int] = set()
            decode_failed = False
            member_occs = [
                occ
                for member_id in members_of.get(job_id, [job_id])
                for occ in by_job.get(member_id, [])
            ]
            for occurrence in member_occs:
                if not occurrence.is_live:
                    continue
                if occurrence.source_id not in permitted_sources:
                    continue
                if not occurrence.apply_urls:
                    continue
                if occurrence.skill_extraction_state not in (
                    State.SUCCESS.value,
                    State.SUCCESS_NONE_RECOGNIZED.value,
                ):
                    continue
                if occurrence.skill_dict_version != runtime.dict_version:
                    continue
                member_job = member_jobs.get(occurrence.job_id)
                # Hash pin mirrors the SQL derivation: the 16-byte
                # skill hash is the prefix of the job's 32-byte
                # sha256 description_hash.
                if (
                    member_job is None
                    or member_job.description_hash is None
                    or occurrence.skill_description_hash != member_job.description_hash[:16]
                ):
                    continue
                if occurrence.skill_ids_enc is None:
                    continue
                try:
                    ids = decode(occurrence.skill_ids_enc)
                except ValueError:
                    decode_failed = True
                    counters.decode_errors += 1
                    continue
                contributions.append(
                    (occurrence.id, occurrence.skill_ids_enc, runtime.dict_version)
                )
                union.update(ids)
            counters.contributing_occurrences += len(contributions)
            epoch = job.skill_provenance_epoch
            if decode_failed:
                written = await session.scalar(
                    text("SELECT skill_recompute_fail(:job, :epoch)"),
                    {"job": job_id, "epoch": epoch},
                )
                if written:
                    counters.failed += 1
                    break
                counters.fenced += 1
                await session.refresh(job)
                continue
            fingerprint = input_fingerprint(contributions)
            # Mirror the definer clamp exactly (0045/0048): eligible
            # only when servable (canonical or singleton
            # self-canonical, open) with a non-empty derived union.
            eligible_expected = bool(contributions) and bool(union) and _servable(job)
            if (
                job.skill_provenance_state == "current"
                and job.skill_input_fingerprint == fingerprint
                and sorted(job.skill_ids or []) == sorted(union)
                and job.skill_dict_version == runtime.dict_version
                and job.skill_match_eligible == eligible_expected
            ):
                # Evidence unchanged: no write, no epoch churn. The
                # CAS below remains the only write path when anything
                # actually moved.
                counters.recomputed += 1
                break
            written = await session.scalar(
                text(
                    "SELECT skill_recompute_write(:job, :epoch, :union, "
                    ":dict_version, :fingerprint, :eligible)"
                ),
                {
                    "job": job_id,
                    "epoch": epoch,
                    "union": sorted(union),
                    "dict_version": runtime.dict_version,
                    "fingerprint": fingerprint,
                    "eligible": bool(contributions),
                },
            )
            if written:
                counters.recomputed += 1
                break
            counters.fenced += 1
            await session.refresh(job)
    await session.flush()
    return counters


# ---------------------------------------------------------------------------
# Segment runner (B sizing + durable checkpoint + recovery)
# ---------------------------------------------------------------------------


@dataclass
class SegmentResult:
    admitted: bool
    segment_size: int | None
    pool_size: int
    touched: int
    duplicate_density: float
    reserve_s: float | None
    elapsed_s: float
    recomputed: int = 0
    fenced: int = 0
    failed: int = 0
    deferred_reason: str | None = None
    blocked_reason: str | None = None
    next_retry_at: datetime | None = None
    coverage_limited: bool = False
    remaining_stale: int = 0
    checkpoint_run_id: UUID | None = None
    counters: RecomputeCounters = field(default_factory=RecomputeCounters)


async def _pool_measurements(
    session: AsyncSession, source: Source
) -> tuple[int, int, float, list[UUID]]:
    """B-1/B-3 admission measurements from actual pool state.

    The segment's stale set is scoped to canonical jobs with a live
    occurrence from ``source`` (fetch runs are per-source), while N
    is the same-company cross-source pool cardinality: canonical
    jobs sharing a company with any stale job in the set (the pool
    the segment's work runs against — pool size, not board size,
    B-1). Density comes from distinct titles over that pool (B-3).
    """
    stale_ids = list(
        await session.scalars(
            select(Job.id)
            .join(JobOccurrence, JobOccurrence.job_id == Job.id)
            .where(
                Job.skill_provenance_state == "stale",
                self_canonical_clause(),
                JobOccurrence.source_id == source.id,
                JobOccurrence.is_live.is_(True),
            )
            .distinct()
            .order_by(Job.id)
        )
    )
    touched = len(stale_ids)
    if touched == 0:
        return 0, 0, 0.0, stale_ids
    companies = select(Job.company_normalized).where(Job.id.in_(stale_ids)).distinct()
    pool_size, distinct_titles = (
        await session.execute(
            select(func.count(), func.count(func.distinct(Job.title))).where(
                Job.company_normalized.in_(companies),
                self_canonical_clause(),
            )
        )
    ).one()
    n_pool = int(pool_size)
    density = 1.0 - (int(distinct_titles) / n_pool) if n_pool else 0.0
    return n_pool, touched, max(0.0, min(density, 0.999999)), stale_ids


async def _blocked_attempts(session: AsyncSession) -> int:
    """Consecutive blocked checkpoints (durable B-8 attempt accounting)."""
    rows = list(
        await session.scalars(
            select(FetchRun.error_detail)
            .where(FetchRun.worker_id == WORKER_ID)
            .order_by(FetchRun.started_at.desc())
            .limit(50)
        )
    )
    attempts = 0
    for detail in rows:
        if detail and detail.startswith("oversized_pool"):
            attempts += 1
        else:
            break
    return attempts


async def run_recompute_segment(
    session: AsyncSession,
    *,
    source: Source,
    deadline_monotonic: float,
    runtime: SkillRuntime | None = None,
    now: datetime | None = None,
) -> SegmentResult:
    """Run one adaptively sized recompute segment (B-1…B-9, C-1…C-7).

    Fail-closed: any infeasibility defers (``budget_deferred``) or
    records structural blocking (B-8) — never an unsized segment and
    never a partial write. The caller owns the transaction; the
    checkpoint ``fetch_run`` row is written in the same transaction
    so a crash before commit leaves no phantom progress, and stale
    marks carry recovery to the next run.
    """
    now = now or datetime.now(UTC)
    started = time.monotonic()
    runtime = runtime if runtime is not None else await load_runtime(session)
    n_pool, touched, density, stale_ids = await _pool_measurements(session, source)

    def remaining() -> float:
        return deadline_monotonic - time.monotonic()

    if touched == 0:
        result = SegmentResult(
            admitted=True, segment_size=0, pool_size=0, touched=0,
            duplicate_density=0.0, reserve_s=0.0, elapsed_s=0.0,
        )
        result.checkpoint_run_id = await _checkpoint(session, source, result, now)
        return result

    if runtime is None:
        result = SegmentResult(
            admitted=False, segment_size=None, pool_size=n_pool, touched=touched,
            duplicate_density=density, reserve_s=None,
            elapsed_s=time.monotonic() - started,
            deferred_reason="budget_deferred:no_active_dictionary",
            coverage_limited=True, remaining_stale=touched,
        )
        result.checkpoint_run_id = await _checkpoint(session, source, result, now)
        return result

    segment_size = choose_segment_size(
        n_pool, touched, remaining(), duplicate_density=density
    )
    if segment_size is None:
        blocked_reason = classify_oversized(
            n_pool, zero_touched_window=(touched == 0), duplicate_density=density
        )
        result = SegmentResult(
            admitted=False, segment_size=None, pool_size=n_pool, touched=touched,
            duplicate_density=density, reserve_s=None,
            elapsed_s=time.monotonic() - started,
            deferred_reason="budget_deferred",
            blocked_reason=blocked_reason,
            coverage_limited=True, remaining_stale=touched,
        )
        if blocked_reason is not None:
            attempts = await _blocked_attempts(session) + 1
            result.next_retry_at = now + timedelta(seconds=blocked_backoff_s(attempts))
        result.checkpoint_run_id = await _checkpoint(session, source, result, now)
        return result

    reserve = reserve_s(n_pool, segment_size, min(touched, segment_size), density)
    segment_ids = stale_ids[:segment_size]
    counters = await recompute_jobs(session, segment_ids, runtime)
    elapsed = time.monotonic() - started
    remaining_stale = int(
        await session.scalar(
            select(func.count(func.distinct(Job.id)))
            .select_from(Job)
            .join(JobOccurrence, JobOccurrence.job_id == Job.id)
            .where(
                Job.skill_provenance_state == "stale",
                self_canonical_clause(),
                JobOccurrence.source_id == source.id,
                JobOccurrence.is_live.is_(True),
            )
        )
        or 0
    )
    result = SegmentResult(
        admitted=True, segment_size=segment_size, pool_size=n_pool,
        touched=touched, duplicate_density=density, reserve_s=reserve,
        elapsed_s=elapsed, recomputed=counters.recomputed,
        fenced=counters.fenced, failed=counters.failed,
        coverage_limited=remaining_stale > 0,
        remaining_stale=remaining_stale, counters=counters,
    )
    result.checkpoint_run_id = await _checkpoint(session, source, result, now)
    return result


async def _checkpoint(
    session: AsyncSession, source: Source, result: SegmentResult, now: datetime
) -> UUID:
    """Durable per-segment checkpoint (fetch_run row, same transaction)."""
    from jobindex.db.enums import ErrorClass, FetchOutcome

    run = FetchRun(
        id=uuid4(),
        source_id=source.id,
        started_at=now,
        finished_at=datetime.now(UTC),
        worker_id=WORKER_ID,
        outcome=FetchOutcome.SUCCESS if result.admitted else FetchOutcome.PARTIAL,
        error_class=ErrorClass.NONE if result.admitted else ErrorClass.TRANSIENT,
        error_detail=(
            result.blocked_reason
            or result.deferred_reason
            or f"segment={result.segment_size} pool={result.pool_size} "
            f"reserve_s={result.reserve_s} elapsed_s={result.elapsed_s:.3f}"
        ),
        listing_complete=False,
        jobs_found=result.touched,
        jobs_updated=result.recomputed,
        jobs_stale=result.remaining_stale,
        duration_ms=int(result.elapsed_s * 1000),
    )
    session.add(run)
    await session.flush()
    return run.id


async def run_until_converged(
    session: AsyncSession,
    *,
    source: Source,
    deadline_monotonic: float,
    runtime: SkillRuntime | None = None,
    max_segments: int = 100,
) -> list[SegmentResult]:
    """Drive segments until the stale backlog drains or budget ends.

    M25-shaped convergence: each segment is admitted under the same
    B clauses with freshly measured inputs; deferral stops the loop
    (correctness is claimed outside capacity assumptions, convergence
    only inside them — contract §6).
    """
    results: list[SegmentResult] = []
    for _ in range(max_segments):
        result = await run_recompute_segment(
            session, source=source, deadline_monotonic=deadline_monotonic,
            runtime=runtime,
        )
        results.append(result)
        if not result.admitted or result.remaining_stale == 0:
            break
        if time.monotonic() >= deadline_monotonic:
            break
    return results


__all__ = [
    "SHARED_DETAIL_BUDGET",
    "WORKER_ID",
    "ExtractionCounters",
    "RecomputeCounters",
    "SegmentResult",
    "SkillRuntime",
    "active_dict_version",
    "description_hash16",
    "extract_occurrences",
    "input_fingerprint",
    "load_runtime",
    "recompute_jobs",
    "run_recompute_segment",
    "run_until_converged",
]
