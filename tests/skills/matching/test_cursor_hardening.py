"""C6 cursor-hardening tests: ranges, rotation deadlines, strict JSON,
and the frozen cross-track test vectors (DEP-C-21 / QF-12).

The vectors below are the C-side contract Track F verifies its secret
provisioning against: fixed test secret/salt (never real material),
fixed query and positions, exact derived keys, fingerprint, filter
hash and cursor strings. Any change to labels, canonicalization or
MAC construction breaks these tests deliberately.
"""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime

import pytest

from jobindex.skills.matching import cursor as mc
from jobindex.skills.matching.idf import FORMULA_VERSION

SECRET = b"t3-test-secret-one-0123456789abcdef"
SALT = b"session-salt-alpha-0123456789"
NOW = 1_800_000_000.0


def ring() -> mc.KeyRing:
    return mc.KeyRing(current=mc.KeyBundle(kid="kid-2026-12-a", secret=SECRET))


def query(**overrides: object) -> mc.MatchQuery:
    base: dict[str, object] = {
        "skill_ids": (1, 2, 3),
        "dict_version": 8,
        "weight_epoch": 4,
        "formula_version": FORMULA_VERSION,
        "filters": {"location": "delhi"},
    }
    base.update(overrides)
    return mc.MatchQuery(**base)  # type: ignore[arg-type]


def position(**overrides: object) -> mc.CursorPosition:
    base: dict[str, object] = {
        "score": 8123,
        "sort_at": datetime(2026, 11, 27, 9, 30, tzinfo=UTC),
        "job_id": 4242,
    }
    base.update(overrides)
    return mc.CursorPosition(**base)  # type: ignore[arg-type]


def mint(q: mc.MatchQuery | None = None, pos: mc.CursorPosition | None = None) -> str:
    return mc.mint_cursor(
        keyring=ring(), session_salt=SALT, query=q or query(), position=pos or position()
    )


def validate(c: str, q: mc.MatchQuery | None = None) -> mc.MatchCursorPayload:
    return mc.validate_cursor(
        keyring=ring(),
        session_salt=SALT,
        query=q or query(),
        cursor=c,
        retained_dict_versions=frozenset({8}),
        epoch_state=lambda dv, we: "current",
        now=NOW,
    )


def _mutated(field: str, value: object) -> str:
    body, mac = mint().split(":")[1], mint().split(":")[2]
    data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    data[field] = value
    raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode()
    return f"m1:{base64.urlsafe_b64encode(raw).rstrip(b'=').decode()}:{mac}"


# --- payload range hardening (structure step, before MAC) --------------------


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("dv", 0),
        ("dv", -1),
        ("dv", 2**31),
        ("we", -1),
        ("we", 2**31),
        ("job_id", -7),
        ("job_id", 2**128),
        # F-3B-7 pin: UUID text (Gate 4 RM-C-G4-01 encoding) is not a
        # valid payload job_id; the payload carries UUID.int only.
        ("job_id", "550e8400-e29b-41d4-a716-446655440000"),
        ("score", -1),
        ("score", 10001),
        ("fp", "z" * 32),
        ("fp", "A" * 32),
        ("fh", "0" * 63),
        ("fh", "g" * 64),
    ],
)
def test_out_of_range_payload_fields_rejected(field: str, value: object) -> None:
    with pytest.raises(mc.MatchCursorError) as excinfo:
        validate(_mutated(field, value))
    assert excinfo.value.code == mc.CODE_INVALID


def test_mint_rejects_out_of_range_query_and_position() -> None:
    with pytest.raises(ValueError):
        mint(q=query(dict_version=0))
    with pytest.raises(ValueError):
        mint(q=query(weight_epoch=-1))
    with pytest.raises(ValueError):
        mint(pos=position(job_id=-1))
    with pytest.raises(ValueError):
        mint(pos=position(job_id=2**128))
    with pytest.raises(ValueError):
        mint(pos=position(job_id="550e8400-e29b-41d4-a716-446655440000"))
    with pytest.raises(ValueError):
        mint(pos=position(score=10001))


def test_validate_maps_noncanonicalizable_filters_to_skill_set_changed() -> None:
    # RM-C-SEC-14 class: strict-JSON filter canonicalisation failure
    # must surface as a cursor error, never a bare ValueError.
    bad = query(filters={"location": object()})
    with pytest.raises(mc.MatchCursorError) as excinfo:
        validate(mint(), q=bad)
    assert excinfo.value.code == mc.CODE_SKILL_SET_CHANGED


def test_fingerprint_rejects_bad_dict_version_cleanly() -> None:
    _, fp_key = mc.derive_keys(mc.KeyBundle(kid="k", secret=SECRET))
    for bad in (0, -1, 2**31, True):
        with pytest.raises(ValueError):
            mc.compute_fingerprint(
                fingerprint_key=fp_key, session_salt=SALT, skill_ids=(1,), dict_version=bad  # type: ignore[arg-type]
            )


def test_canonical_skill_ids_rejects_unhashable_and_mixed() -> None:
    with pytest.raises(ValueError):
        mc.canonical_skill_ids([[1], 2])  # type: ignore[list-item]
    with pytest.raises(ValueError):
        mc.canonical_skill_ids([1, "2"])  # type: ignore[list-item]


# --- strict-JSON filter canonicalization --------------------------------------


def test_filter_hash_rejects_non_finite_and_unserializable() -> None:
    with pytest.raises(ValueError):
        query(filters={"x": float("nan")}).canonical_filter_hash()
    with pytest.raises(ValueError):
        query(filters={"x": float("inf")}).canonical_filter_hash()
    with pytest.raises(ValueError):
        query(filters={"x": object()}).canonical_filter_hash()


# --- key-ring rotation discipline (QF-12) --------------------------------------


def test_previous_kid_requires_explicit_deadline() -> None:
    with pytest.raises(ValueError):
        mc.KeyRing(
            current=mc.KeyBundle(kid="kid-new", secret=SECRET),
            previous=mc.KeyBundle(kid="kid-old", secret=SECRET),
        )


def test_previous_kid_must_differ_from_current() -> None:
    with pytest.raises(ValueError):
        mc.KeyRing(
            current=mc.KeyBundle(kid="kid-x", secret=SECRET),
            previous=mc.KeyBundle(kid="kid-x", secret=SECRET),
            previous_valid_until=NOW + 3600,
        )


def test_short_secret_rejected() -> None:
    with pytest.raises(ValueError):
        mc.KeyBundle(kid="kid-short", secret=b"too-short")


# --- frozen test vectors (DEP-C-21 contract for Track F) ------------------------

VECTOR_SECRET = bytes(range(32))
VECTOR_SALT = bytes(range(16, 32))
VECTOR_CURSOR_KEY = "705618cccbbf8b873506f6e1362a0cdf12299d267c9c1cc7ab47d61864eb4fd9"
VECTOR_FINGERPRINT_KEY = "ffaac0a97e884f3fac794e18ba452ae7fbd7c39938e764edf174bd66b79a4a64"
VECTOR_FINGERPRINT = "3d3d4d4811e75cfc44d54ad04e37f6ec"
VECTOR_FILTER_HASH = "dc212a6c65b8a6e28d2092b84e7e33b7741bb86706e0b8ddbd46b7f5997ed512"
VECTOR_CURSOR = (
    "m1:eyJkdiI6OCwiZmgiOiJkYzIxMmE2YzY1YjhhNmUyOGQyMDkyYjg0ZTdlMzNiNzc0MWJiODY3MDZlMGI4ZGRiZDQ2YjdmNTk5N2VkNTEyIiwiZnAiOiIzZDNkNGQ0ODExZTc1Y2ZjNDRkNTRhZDA0ZTM3ZjZlYyIsImZ2IjoiaWRmMTAwMF9sbl92MSIsImpvYl9pZCI6NDI0Miwia2lkIjoia2lkLXRlc3QtdmVjdG9yLTEiLCJzY29yZSI6ODEyMywic29ydF9hdCI6IjIwMjYtMTEtMjdUMDk6MzA6MDArMDA6MDAiLCJ2IjoxLCJ3ZSI6NH0"
    ":ROgnqwpRC4qT3jeur_bbx9AAd-rsGx4fg8-wFeewjBg"
)
VECTOR_CURSOR_NULL_SORT = (
    "m1:eyJkdiI6OCwiZmgiOiJkYzIxMmE2YzY1YjhhNmUyOGQyMDkyYjg0ZTdlMzNiNzc0MWJiODY3MDZlMGI4ZGRiZDQ2YjdmNTk5N2VkNTEyIiwiZnAiOiIzZDNkNGQ0ODExZTc1Y2ZjNDRkNTRhZDA0ZTM3ZjZlYyIsImZ2IjoiaWRmMTAwMF9sbl92MSIsImpvYl9pZCI6OTksImtpZCI6ImtpZC10ZXN0LXZlY3Rvci0xIiwic2NvcmUiOjUwMDAsInNvcnRfYXQiOm51bGwsInYiOjEsIndlIjo0fQ"
    ":sc552hmoEW5Dbt2IYH5CzHLQ_gmG5jhy1T_gbWCodnE"
)


def vector_query() -> mc.MatchQuery:
    return mc.MatchQuery(
        skill_ids=(3, 1, 2),
        dict_version=8,
        weight_epoch=4,
        formula_version=FORMULA_VERSION,
        filters={"location": "delhi", "remote": True},
    )


def test_vector_derived_keys() -> None:
    cursor_key, fp_key = mc.derive_keys(
        mc.KeyBundle(kid="kid-test-vector-1", secret=VECTOR_SECRET)
    )
    assert cursor_key.hex() == VECTOR_CURSOR_KEY
    assert fp_key.hex() == VECTOR_FINGERPRINT_KEY


def test_vector_fingerprint_and_filter_hash() -> None:
    _, fp_key = mc.derive_keys(mc.KeyBundle(kid="kid-test-vector-1", secret=VECTOR_SECRET))
    assert (
        mc.compute_fingerprint(
            fingerprint_key=fp_key, session_salt=VECTOR_SALT, skill_ids=(3, 1, 2), dict_version=8
        )
        == VECTOR_FINGERPRINT
    )
    assert vector_query().canonical_filter_hash() == VECTOR_FILTER_HASH


def test_vector_cursors_mint_and_validate() -> None:
    ring_v = mc.KeyRing(current=mc.KeyBundle(kid="kid-test-vector-1", secret=VECTOR_SECRET))
    minted = mc.mint_cursor(
        keyring=ring_v,
        session_salt=VECTOR_SALT,
        query=vector_query(),
        position=mc.CursorPosition(
            score=8123, sort_at=datetime(2026, 11, 27, 9, 30, tzinfo=UTC), job_id=4242
        ),
    )
    assert minted == VECTOR_CURSOR
    minted_null = mc.mint_cursor(
        keyring=ring_v,
        session_salt=VECTOR_SALT,
        query=vector_query(),
        position=mc.CursorPosition(score=5000, sort_at=None, job_id=99),
    )
    assert minted_null == VECTOR_CURSOR_NULL_SORT
    for vector in (VECTOR_CURSOR, VECTOR_CURSOR_NULL_SORT):
        payload = mc.validate_cursor(
            keyring=ring_v,
            session_salt=VECTOR_SALT,
            query=vector_query(),
            cursor=vector,
            retained_dict_versions=frozenset({8}),
            epoch_state=lambda dv, we: "current",
            now=NOW,
        )
        assert payload.fingerprint == VECTOR_FINGERPRINT
