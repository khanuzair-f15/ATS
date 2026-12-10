"""F-3B-7 regression tests: pinned uuid <-> cursor-id encoding.

The cursor payload carries ``job_id`` as an integer; real ``job.id``
is a uuid. The pin (Gate 3c): ``job_id == UUID.int`` (128-bit
unsigned), range-validated on decode, independent of dictionary
version and weights epoch.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from jobindex.skills.matching import cursor as mc
from jobindex.skills.matching.idf import FORMULA_VERSION
from jobindex.skills.matching.keyset import MatchKey, keyset_predicate_uuid

SECRET = b"f3b7-test-secret-0123456789abcdef"
SALT = b"session-salt-f3b7-0123456789"
NOW = 1_800_000_000.0


def _ring() -> mc.KeyRing:
    return mc.KeyRing(current=mc.KeyBundle(kid="kid-f3b7", secret=SECRET))


def _query(**overrides: object) -> mc.MatchQuery:
    base: dict[str, object] = {
        "skill_ids": (1, 2, 3),
        "dict_version": 8,
        "weight_epoch": 4,
        "formula_version": FORMULA_VERSION,
        "filters": {"location": "delhi"},
    }
    base.update(overrides)
    return mc.MatchQuery(**base)  # type: ignore[arg-type]


def test_round_trip_boundaries_and_random():
    cases = [
        UUID(int=0),
        UUID(int=1),
        UUID(int=mc.CURSOR_JOB_ID_MAX),
        UUID(int=2**127),
        UUID("550e8400-e29b-41d4-a716-446655440000"),
        *[uuid4() for _ in range(50)],
    ]
    for job_uuid in cases:
        encoded = mc.encode_job_id(job_uuid)
        assert isinstance(encoded, int) and not isinstance(encoded, bool)
        assert mc.decode_job_id(encoded) == job_uuid


def test_encoding_is_injective():
    uuids = [uuid4() for _ in range(200)]
    encoded = [mc.encode_job_id(u) for u in uuids]
    assert len(set(encoded)) == len(set(uuids))


def test_decode_rejects_out_of_range_and_wrong_types():
    for bad in (-1, 2**128, 2**200):
        with pytest.raises(ValueError):
            mc.decode_job_id(bad)
    for bad_type in (True, "123", 1.5, None, b"\x00"):
        with pytest.raises(TypeError):
            mc.decode_job_id(bad_type)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        mc.encode_job_id(123)  # type: ignore[arg-type]


def test_ordering_matches_uuid_int_order():
    uuids = sorted((uuid4() for _ in range(100)), key=lambda u: u.int)
    encoded = [mc.encode_job_id(u) for u in uuids]
    assert encoded == sorted(encoded)


def test_cursor_round_trip_with_uuid_position():
    job_uuid = uuid4()
    position = mc.CursorPosition.from_job_uuid(
        score=5000, sort_at=datetime(2026, 12, 1, tzinfo=UTC), job_id=job_uuid
    )
    token = mc.mint_cursor(
        keyring=_ring(), session_salt=SALT, query=_query(), position=position
    )
    payload = mc.validate_cursor(
        keyring=_ring(), session_salt=SALT, query=_query(), cursor=token,
        retained_dict_versions=frozenset({8}),
        epoch_state=lambda dv, we: "current", now=NOW,
    )
    assert payload.job_id == job_uuid.int
    assert payload.position().job_uuid() == job_uuid


def test_encoding_unambiguous_across_dict_epoch_transitions():
    """Same job uuid -> same payload job_id under any (dv, we) pin."""
    job_uuid = uuid4()
    seen: set[int] = set()
    for dv, we in ((8, 4), (8, 5), (9, 1), (9, 7)):
        q = _query(dict_version=dv, weight_epoch=we)
        position = mc.CursorPosition.from_job_uuid(
            score=100, sort_at=None, job_id=job_uuid
        )
        token = mc.mint_cursor(
            keyring=_ring(), session_salt=SALT, query=q, position=position
        )
        payload = mc.validate_cursor(
            keyring=_ring(), session_salt=SALT, query=q, cursor=token,
            retained_dict_versions=frozenset({8, 9}),
            epoch_state=lambda d, w: "current", now=NOW,
        )
        seen.add(payload.job_id)
        assert mc.decode_job_id(payload.job_id) == job_uuid
    assert seen == {job_uuid.int}


def test_mac_valid_out_of_range_job_id_rejected():
    """A re-signed payload with job_id >= 2**128 fails structure validation."""
    job_uuid = uuid4()
    position = mc.CursorPosition.from_job_uuid(score=100, sort_at=None, job_id=job_uuid)
    token = mc.mint_cursor(
        keyring=_ring(), session_salt=SALT, query=_query(), position=position
    )
    _, body_b64, _ = token.split(":")
    payload = json.loads(base64.urlsafe_b64decode(body_b64 + "=="))
    payload["job_id"] = 2**128
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    cursor_key, _ = mc.derive_keys(_ring().current)
    mac = base64.urlsafe_b64encode(
        hmac.new(cursor_key, mc.CURSOR_LABEL + b"\x00" + payload_bytes,
                 hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    forged = (
        f"m1:{base64.urlsafe_b64encode(payload_bytes).rstrip(b'=').decode()}:{mac}"
    )
    with pytest.raises(mc.MatchCursorError) as excinfo:
        mc.validate_cursor(
            keyring=_ring(), session_salt=SALT, query=_query(), cursor=forged,
            retained_dict_versions=frozenset({8}),
            epoch_state=lambda dv, we: "current", now=NOW,
        )
    assert excinfo.value.code == mc.CODE_INVALID


def test_keyset_predicate_uuid_typing():
    job_uuid = uuid4()
    cursor = MatchKey(score=10, sort_at=None, job_id=mc.encode_job_id(job_uuid))
    _sql, params = keyset_predicate_uuid(cursor)
    assert params[-1] == job_uuid
    assert isinstance(params[-1], UUID)
    dated = MatchKey(
        score=10, sort_at=datetime(2026, 12, 1, tzinfo=UTC),
        job_id=mc.encode_job_id(job_uuid),
    )
    _sql, params = keyset_predicate_uuid(dated)
    assert params[-1] == job_uuid
