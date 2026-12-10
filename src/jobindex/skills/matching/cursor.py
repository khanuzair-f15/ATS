"""Signed match cursors with per-session salted skill fingerprints.

Cursor form: ``m1:<base64url(json payload)>:<base64url(hmac mac)>``,
aligned with ``jobindex.api.search_cursor`` conventions (versioned prefix,
size caps, constant-time comparison) but with match-specific binding.

Every result-affecting parameter is bound in the payload (enumerated in
``BOUND_FIELDS`` / ``PARAMETER_BINDINGS`` and enforced by test):

- ``fp``: skill-set fingerprint (see below);
- ``dv``: pinned ``dict_version``; ``we``: pinned ``weights_epoch``;
- ``fv``: scoring ``formula_version``;
- ``score`` / ``sort_at`` / ``job_id``: last returned keyset position
  (``sort_at`` nullable, NULLS LAST semantics in ``keyset.py``);
- ``fh``: canonical filter hash over all filters + sort mode;
- ``kid``: key-bundle identifier for rotation.

Domain separation: each kid bundle secret derives two independent keys,
``HMAC(secret, "jobindex.match.cursor.v1")`` for the cursor MAC and
``HMAC(secret, "jobindex.match.fingerprint.v1")`` for fingerprints, so a
fingerprint can never be replayed as a MAC or vice versa.

Fingerprint: ``HMAC(fp_key, label || salt || canonical sorted skill IDs ||
dict_version)`` truncated to 128 bits, compared constant-time. The
per-session salt is a mandatory argument (minimum 16 bytes); there is no
API path that constructs an unsalted fingerprint, so identical skill sets
in different sessions produce unrelated fingerprints and raw skill arrays
are never stored in cursors.

Validation follows the W4 frozen order (structure -> kid -> MAC ->
fingerprint -> dict -> epoch -> query) and maps failures to the W4
restart codes. Only MAC-valid cursors can elicit semantic restart codes,
so forgery cannot probe epoch safety. Session pinning: a cursor keeps
serving under its pinned ``(dict_version, weights_epoch)`` while that
epoch is servable (current or superseded-safe), even after newer epochs
become current for new sessions.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import struct
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

CURSOR_VERSION = 1
CURSOR_LABEL = b"jobindex.match.cursor.v1"
FINGERPRINT_LABEL = b"jobindex.match.fingerprint.v1"

MAX_ENCODED_CHARS = 2048
MAX_DECODED_BYTES = 2048
MIN_SALT_BYTES = 16
MIN_SECRET_BYTES = 16
MAX_SKILLS = 200

CODE_INVALID = "MATCH_CURSOR_INVALID"
CODE_SKILL_SET_CHANGED = "MATCH_CURSOR_SKILL_SET_CHANGED"
CODE_DICT_RETIRED = "MATCH_CURSOR_DICT_RETIRED"
CODE_EPOCH_UNSAFE = "MATCH_CURSOR_EPOCH_UNSAFE"
CODE_EPOCH_RETIRED = "MATCH_CURSOR_EPOCH_RETIRED"

RESTART_CODES = (
    CODE_INVALID,
    CODE_SKILL_SET_CHANGED,
    CODE_DICT_RETIRED,
    CODE_EPOCH_UNSAFE,
    CODE_EPOCH_RETIRED,
)

EpochState = Literal["current", "superseded_safe", "suspect", "unsafe", "retired", "unknown"]

# Payload field names (short JSON keys) bound by the MAC. Every field is
# result-affecting; adding a query parameter without binding it here fails
# the enumeration test in tests/skills/matching/test_cursor.py.
BOUND_FIELDS: tuple[str, ...] = (
    "v",
    "kid",
    "fp",
    "dv",
    "we",
    "fv",
    "fh",
    "score",
    "sort_at",
    "job_id",
)

# Result-affecting MatchQuery parameters and the payload field(s) binding each.
# Page size is deliberately absent: it slices the sequence without changing
# its content or order, so it is not result-affecting.
PARAMETER_BINDINGS: dict[str, tuple[str, ...]] = {
    "skill_ids": ("fp",),
    "dict_version": ("dv", "fp"),
    "weight_epoch": ("we",),
    "formula_version": ("fv",),
    "filters": ("fh",),
    "sort_mode": ("fh",),
}

SORT_MODE_MATCH = "match_score"


class MatchCursorError(ValueError):
    """Cursor validation failure carrying a W4 restart code.

    ``code`` is the only client-visible part (byte-identical bodies per
    code); ``reason`` is an internal diagnostic and must never be echoed
    to clients.
    """

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code
        self.reason = reason


def _invalid(reason: str) -> MatchCursorError:
    return MatchCursorError(CODE_INVALID, reason)


@dataclass(frozen=True)
class KeyBundle:
    """One kid's secret material (provisioned by Track F, never stored in repo)."""

    kid: str
    secret: bytes

    def __post_init__(self) -> None:
        if not self.kid:
            raise ValueError("kid must be non-empty")
        if len(self.secret) < MIN_SECRET_BYTES:
            raise ValueError(f"secret must be at least {MIN_SECRET_BYTES} bytes")


@dataclass(frozen=True)
class KeyRing:
    """Current kid plus an optional previous kid inside its rotation window.

    A previous bundle without an explicit ``previous_valid_until``
    deadline is unconstructible (F interface section 3.2: dual-verify
    window is at most 24 h; an unbounded window must not exist).
    """

    current: KeyBundle
    previous: KeyBundle | None = None
    previous_valid_until: float | None = None

    def __post_init__(self) -> None:
        if self.previous is not None and self.previous_valid_until is None:
            raise ValueError(
                "previous kid requires an explicit previous_valid_until deadline"
            )
        if self.previous is not None and self.previous.kid == self.current.kid:
            raise ValueError("previous kid must differ from current kid")

    def lookup(self, kid: str, now: float) -> KeyBundle | None:
        """Return the bundle for ``kid`` if servable at ``now``, else None."""
        if kid == self.current.kid:
            return self.current
        if self.previous is not None and kid == self.previous.kid:
            if self.previous_valid_until is not None and now <= self.previous_valid_until:
                return self.previous
        return None


def derive_keys(bundle: KeyBundle) -> tuple[bytes, bytes]:
    """Derive ``(cursor_key, fingerprint_key)`` with domain-separated labels."""
    cursor_key = hmac.new(bundle.secret, CURSOR_LABEL, hashlib.sha256).digest()
    fingerprint_key = hmac.new(bundle.secret, FINGERPRINT_LABEL, hashlib.sha256).digest()
    return cursor_key, fingerprint_key


def canonical_skill_ids(skill_ids: list[int] | tuple[int, ...]) -> tuple[int, ...]:
    """Validate and canonicalize a user skill set (sorted, deduplicated)."""
    try:
        ids = tuple(sorted(set(skill_ids)))
    except TypeError as exc:
        raise ValueError("skill ids must be hashable integers") from exc
    if not ids:
        raise ValueError("skill set must be non-empty")
    if len(ids) > MAX_SKILLS:
        raise ValueError(f"skill set has {len(ids)} skills; maximum is {MAX_SKILLS}")
    for sid in ids:
        if not isinstance(sid, int) or isinstance(sid, bool) or sid <= 0 or sid > 2**31 - 1:
            raise ValueError(f"invalid skill id {sid!r}")
    return ids


def _length_prefixed(parts: list[bytes]) -> bytes:
    out = bytearray()
    for part in parts:
        out += struct.pack(">I", len(part))
        out += part
    return bytes(out)


def compute_fingerprint(
    *,
    fingerprint_key: bytes,
    session_salt: bytes,
    skill_ids: list[int] | tuple[int, ...],
    dict_version: int,
) -> str:
    """Return the 128-bit salted skill-set fingerprint as 32 hex chars.

    ``session_salt`` is mandatory and must be at least 16 bytes; an
    unsalted fingerprint cannot be constructed through this API.
    """
    if len(session_salt) < MIN_SALT_BYTES:
        raise ValueError(f"session_salt must be at least {MIN_SALT_BYTES} bytes")
    if (
        not isinstance(dict_version, int)
        or isinstance(dict_version, bool)
        or not 1 <= dict_version <= 2**31 - 1
    ):
        raise ValueError("dict_version must be a positive int32")
    ids = canonical_skill_ids(skill_ids)
    encoded_ids = b"".join(struct.pack(">i", sid) for sid in ids)
    message = _length_prefixed(
        [
            FINGERPRINT_LABEL,
            session_salt,
            encoded_ids,
            struct.pack(">i", dict_version),
        ]
    )
    digest = hmac.new(fingerprint_key, message, hashlib.sha256).digest()
    return digest[:16].hex()


@dataclass(frozen=True)
class MatchQuery:
    """The full result-affecting parameter set of a match request."""

    skill_ids: tuple[int, ...]
    dict_version: int
    weight_epoch: int
    formula_version: str
    filters: Mapping[str, object]
    sort_mode: str = SORT_MODE_MATCH

    def canonical_filter_hash(self) -> str:
        """SHA-256 over the canonical JSON of filters + sort mode.

        Strict JSON only: non-finite floats and non-serializable filter
        values raise ``ValueError`` so two semantically different filter
        sets can never collide through a lenient encoding.
        """
        try:
            canonical = json.dumps(
                {"filters": dict(self.filters), "sort_mode": self.sort_mode},
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("filters are not strict-JSON canonicalizable") from exc
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --- F-3B-7: pinned uuid <-> cursor-id encoding ---------------------------
# The cursor payload carries ``job_id`` as an integer (frozen payload
# shape); real ``job.id`` is a uuid. The pinned encoding is the
# uuid's 128-bit unsigned integer value (``UUID.int``): a pure
# function of the uuid alone, independent of dictionary version and
# weights epoch, so a cursor's keyset position is unambiguous across
# dictionary/epoch transitions. PostgreSQL uuid ordering is bytewise
# over the same 16 big-endian bytes, so integer order and uuid order
# coincide (proven on disposable PG in the Gate 3c harness).
CURSOR_JOB_ID_MAX = 2**128 - 1


def encode_job_id(job_id: UUID) -> int:
    """Encode a job uuid as the cursor payload integer (F-3B-7 pin)."""
    if not isinstance(job_id, UUID):
        raise TypeError(f"job_id must be UUID, got {type(job_id).__name__}")
    return job_id.int


def decode_job_id(value: int) -> UUID:
    """Decode a cursor payload integer back to the job uuid.

    Range-validated: anything outside ``0 <= value < 2**128`` (or a
    bool, which JSON would otherwise smuggle past an int check) is
    rejected, so a MAC-valid but out-of-range payload can never alias
    a real job.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"cursor job_id must be int, got {type(value).__name__}")
    if value < 0 or value > CURSOR_JOB_ID_MAX:
        raise ValueError(f"cursor job_id {value} outside uuid range")
    return UUID(int=value)


@dataclass(frozen=True)
class CursorPosition:
    """Last returned row's keyset position (score, nullable sort_at, job id).

    ``job_id`` is the F-3B-7 pinned integer encoding of the job uuid
    (see :func:`encode_job_id`); construct via :meth:`from_job_uuid`
    at serving call sites so no ad-hoc encoding can creep in.
    """

    score: int
    sort_at: datetime | None
    job_id: int

    @classmethod
    def from_job_uuid(
        cls, *, score: int, sort_at: datetime | None, job_id: UUID
    ) -> CursorPosition:
        return cls(score=score, sort_at=sort_at, job_id=encode_job_id(job_id))

    def job_uuid(self) -> UUID:
        return decode_job_id(self.job_id)


@dataclass(frozen=True)
class MatchCursorPayload:
    version: int
    kid: str
    fingerprint: str
    dict_version: int
    weight_epoch: int
    formula_version: str
    filter_hash: str
    score: int
    sort_at: datetime | None
    job_id: int

    def position(self) -> CursorPosition:
        return CursorPosition(score=self.score, sort_at=self.sort_at, job_id=self.job_id)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _payload_bytes(payload: MatchCursorPayload) -> bytes:
    sort_at_text: str | None = None
    if payload.sort_at is not None:
        ts = payload.sort_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        sort_at_text = ts.astimezone(UTC).isoformat()
    return json.dumps(
        {
            "v": payload.version,
            "kid": payload.kid,
            "fp": payload.fingerprint,
            "dv": payload.dict_version,
            "we": payload.weight_epoch,
            "fv": payload.formula_version,
            "fh": payload.filter_hash,
            "score": payload.score,
            "sort_at": sort_at_text,
            "job_id": payload.job_id,
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _mac(cursor_key: bytes, payload_bytes: bytes) -> str:
    digest = hmac.new(cursor_key, CURSOR_LABEL + b"\x00" + payload_bytes, hashlib.sha256).digest()
    return _b64url_encode(digest)


def mint_cursor(
    *,
    keyring: KeyRing,
    session_salt: bytes,
    query: MatchQuery,
    position: CursorPosition,
) -> str:
    """Mint a cursor under the current kid for ``position`` of ``query``."""
    if not 1 <= query.dict_version <= 2**31 - 1:
        raise ValueError("dict_version must be a positive int32")
    if not 0 <= query.weight_epoch <= 2**31 - 1:
        raise ValueError("weight_epoch must be a non-negative int32")
    if (
        isinstance(position.job_id, bool)
        or not isinstance(position.job_id, int)
        or not 0 <= position.job_id <= CURSOR_JOB_ID_MAX
        or not 0 <= position.score <= 10000
    ):
        raise ValueError("cursor position out of range")
    cursor_key, fingerprint_key = derive_keys(keyring.current)
    fingerprint = compute_fingerprint(
        fingerprint_key=fingerprint_key,
        session_salt=session_salt,
        skill_ids=query.skill_ids,
        dict_version=query.dict_version,
    )
    payload = MatchCursorPayload(
        version=CURSOR_VERSION,
        kid=keyring.current.kid,
        fingerprint=fingerprint,
        dict_version=query.dict_version,
        weight_epoch=query.weight_epoch,
        formula_version=query.formula_version,
        filter_hash=query.canonical_filter_hash(),
        score=position.score,
        sort_at=position.sort_at,
        job_id=position.job_id,
    )
    payload_bytes = _payload_bytes(payload)
    if len(payload_bytes) > MAX_DECODED_BYTES:
        raise ValueError(f"cursor payload {len(payload_bytes)} bytes exceeds {MAX_DECODED_BYTES}")
    encoded = f"m1:{_b64url_encode(payload_bytes)}:{_mac(cursor_key, payload_bytes)}"
    if len(encoded) > MAX_ENCODED_CHARS:
        raise ValueError(f"cursor {len(encoded)} chars exceeds {MAX_ENCODED_CHARS} limit")
    return encoded


def _parse_structure(cursor: str) -> tuple[dict[str, object], bytes, str]:
    if not cursor or len(cursor) > MAX_ENCODED_CHARS:
        raise _invalid("cursor empty or oversized")
    parts = cursor.split(":")
    if len(parts) != 3 or parts[0] != "m1":
        raise _invalid("malformed cursor: expected m1:<payload>:<mac>")
    _, body_b64, mac_b64 = parts
    try:
        payload_bytes = _b64url_decode(body_b64)
        mac_bytes = _b64url_decode(mac_b64)
    except Exception as exc:
        raise _invalid("invalid payload encoding") from exc
    # RM-C-SEC-11: one canonical form per cursor. Non-alphabet
    # characters and non-zero padding bits decode to identical bytes
    # under a lenient decoder; re-encoding must reproduce the exact
    # segments, or the cursor is not the canonical signed token.
    if _b64url_encode(payload_bytes) != body_b64 or _b64url_encode(mac_bytes) != mac_b64:
        raise _invalid("non-canonical cursor encoding")
    if len(payload_bytes) > MAX_DECODED_BYTES:
        raise _invalid("cursor payload too large")
    try:
        data = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        raise _invalid("invalid payload JSON") from exc
    if not isinstance(data, dict):
        raise _invalid("payload is not an object")
    if set(data.keys()) != set(BOUND_FIELDS):
        raise _invalid("payload field set mismatch")
    return data, payload_bytes, mac_b64


def _int_field(data: dict[str, object], name: str) -> int:
    value = data[name]
    if not isinstance(value, int) or isinstance(value, bool):
        raise _invalid(f"field {name} is not an integer")
    return value


def _is_hex(text: str) -> bool:
    return all(ch in "0123456789abcdef" for ch in text)


def _str_field(data: dict[str, object], name: str) -> str:
    value = data[name]
    if not isinstance(value, str) or not value:
        raise _invalid(f"field {name} is not a non-empty string")
    return value


def _parse_payload(data: dict[str, object]) -> MatchCursorPayload:
    version = _int_field(data, "v")
    if version != CURSOR_VERSION:
        raise _invalid("unsupported cursor version")
    sort_at_raw = data["sort_at"]
    sort_at: datetime | None
    if sort_at_raw is None:
        sort_at = None
    elif isinstance(sort_at_raw, str):
        try:
            sort_at = datetime.fromisoformat(sort_at_raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise _invalid("sort_at is not ISO-8601") from exc
        if sort_at.tzinfo is None:
            sort_at = sort_at.replace(tzinfo=UTC)
    else:
        raise _invalid("sort_at must be an ISO-8601 string or null")
    score = _int_field(data, "score")
    if score < 0 or score > 10000:
        raise _invalid("score out of range")
    # F-3B-7 payload range validation: job_id is a uuid.int, so the
    # full 128-bit unsigned range is the only valid range.
    job_id = _int_field(data, "job_id")
    if job_id < 0 or job_id > CURSOR_JOB_ID_MAX:
        raise _invalid("job_id outside uuid range")
    fingerprint = _str_field(data, "fp")
    if len(fingerprint) != 32 or not _is_hex(fingerprint):
        raise _invalid("fingerprint is not 128-bit hex")
    filter_hash = _str_field(data, "fh")
    if len(filter_hash) != 64 or not _is_hex(filter_hash):
        raise _invalid("filter hash is not SHA-256 hex")
    dict_version = _int_field(data, "dv")
    if not 1 <= dict_version <= 2**31 - 1:
        raise _invalid("dict_version out of range")
    weight_epoch = _int_field(data, "we")
    if not 0 <= weight_epoch <= 2**31 - 1:
        raise _invalid("weight_epoch out of range")
    formula_version = _str_field(data, "fv")
    if len(formula_version) > 64:
        raise _invalid("formula_version out of range")
    return MatchCursorPayload(
        version=version,
        kid=_str_field(data, "kid"),
        fingerprint=fingerprint,
        dict_version=dict_version,
        weight_epoch=weight_epoch,
        formula_version=formula_version,
        filter_hash=filter_hash,
        score=score,
        sort_at=sort_at,
        job_id=job_id,
    )


def validate_cursor(
    *,
    keyring: KeyRing,
    session_salt: bytes,
    query: MatchQuery,
    cursor: str,
    retained_dict_versions: frozenset[int],
    epoch_state: Callable[[int, int], EpochState],
    now: float | None = None,
) -> MatchCursorPayload:
    """Validate ``cursor`` for ``query`` in the W4 frozen order.

    Steps: structure -> kid -> MAC -> fingerprint -> dict servability ->
    epoch servability -> query binding (filter hash, formula version).
    Raises ``MatchCursorError`` with a W4 restart code on first failure;
    no candidate query may run on any failure path. ``epoch_state`` is
    consulted only after authenticity is proven, and callers must read it
    in the match query snapshot (W4 section 7.3 steps 6-7).
    """
    if now is None:
        now = time.time()
    if len(session_salt) < MIN_SALT_BYTES:
        raise ValueError(f"session_salt must be at least {MIN_SALT_BYTES} bytes")

    # 1. Structure (includes field-set and type checks).
    data, payload_bytes, mac_b64 = _parse_structure(cursor)
    payload = _parse_payload(data)

    # 2. kid: current, or previous inside its rotation window.
    bundle = keyring.lookup(payload.kid, now)
    if bundle is None:
        raise _invalid("unknown or retired kid")
    cursor_key, fingerprint_key = derive_keys(bundle)

    # 3. MAC (constant-time).
    if not hmac.compare_digest(_mac(cursor_key, payload_bytes), mac_b64):
        raise _invalid("bad MAC")

    # 4. Fingerprint: binds salt, skill set and the cursor's pinned dict.
    # RM-C-SEC-14: canonicalisation failures (oversized/invalid skill
    # set) are a skill-set mismatch, never a bare ValueError escape.
    try:
        expected_fp = compute_fingerprint(
            fingerprint_key=fingerprint_key,
            session_salt=session_salt,
            skill_ids=query.skill_ids,
            dict_version=payload.dict_version,
        )
    except ValueError as exc:
        raise MatchCursorError(CODE_SKILL_SET_CHANGED, "skill set not canonicalizable") from exc
    if not hmac.compare_digest(expected_fp, payload.fingerprint):
        raise MatchCursorError(CODE_SKILL_SET_CHANGED, "fingerprint mismatch")

    # 5. Dict servability.
    if payload.dict_version not in retained_dict_versions:
        raise MatchCursorError(CODE_DICT_RETIRED, "pinned dict_version not retained")

    # 6. Epoch servability + safety.
    state = epoch_state(payload.dict_version, payload.weight_epoch)
    if state in ("suspect", "unsafe"):
        raise MatchCursorError(CODE_EPOCH_UNSAFE, f"epoch state {state}")
    if state in ("retired", "unknown"):
        raise MatchCursorError(CODE_EPOCH_RETIRED, f"epoch state {state}")

    # 7. Query binding: filters, sort mode and scoring formula must match.
    if payload.formula_version != query.formula_version:
        raise MatchCursorError(CODE_SKILL_SET_CHANGED, "formula_version mismatch")
    try:
        filter_hash = query.canonical_filter_hash()
    except ValueError as exc:
        raise MatchCursorError(CODE_SKILL_SET_CHANGED, "filters not canonicalizable") from exc
    if not hmac.compare_digest(payload.filter_hash, filter_hash):
        raise MatchCursorError(CODE_SKILL_SET_CHANGED, "filter hash mismatch")

    return payload
