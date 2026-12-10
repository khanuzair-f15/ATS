"""Offline tests for the match cursor codec (T3 work item 1).

Covers: round-trip, cross-session fingerprint inequality + rejection,
per-bound-field tamper rejection (unsigned tamper and re-signed semantic
tamper), kid rotation, salt rotation, epoch/dict restart mapping, and the
unbound-parameter defect check (every result-affecting query parameter
must be bound in the payload).
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import hmac
import json
from datetime import UTC, datetime

import pytest

from jobindex.skills.matching import cursor as mc
from jobindex.skills.matching.idf import FORMULA_VERSION

SECRET1 = b"t3-test-secret-one-0123456789abcdef"
SECRET2 = b"t3-test-secret-two-0123456789abcdef"
SALT_A = b"session-salt-alpha-0123456789"
SALT_B = b"session-salt-bravo-0123456789"

NOW = 1_800_000_000.0
RETAINED = frozenset({7, 8})


def ring(current_kid: str = "kid-2026-12-a") -> mc.KeyRing:
    return mc.KeyRing(current=mc.KeyBundle(kid=current_kid, secret=SECRET1))


def query(**overrides: object) -> mc.MatchQuery:
    base: dict[str, object] = {
        "skill_ids": (3, 1, 2),
        "dict_version": 8,
        "weight_epoch": 4,
        "formula_version": FORMULA_VERSION,
        "filters": {"location": "delhi", "remote": True},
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


def epoch_ok(dv: int, we: int) -> mc.EpochState:
    return "current"


def mint(r: mc.KeyRing | None = None, salt: bytes = SALT_A, q: mc.MatchQuery | None = None,
         pos: mc.CursorPosition | None = None) -> str:
    return mc.mint_cursor(
        keyring=r or ring(), session_salt=salt, query=q or query(), position=pos or position()
    )


def validate(c: str, r: mc.KeyRing | None = None, salt: bytes = SALT_A,
             q: mc.MatchQuery | None = None, retained: frozenset[int] = RETAINED,
             epoch_state: object = epoch_ok, now: float = NOW) -> mc.MatchCursorPayload:
    return mc.validate_cursor(
        keyring=r or ring(),
        session_salt=salt,
        query=q or query(),
        cursor=c,
        retained_dict_versions=retained,
        epoch_state=epoch_state,  # type: ignore[arg-type]
        now=now,
    )


def expect_code(code: str, fn: object) -> None:
    with pytest.raises(mc.MatchCursorError) as excinfo:
        fn()  # type: ignore[operator]
    assert excinfo.value.code == code


# --- round-trip and binding enumeration ------------------------------------


def test_round_trip_preserves_position_and_pinning() -> None:
    payload = validate(mint())
    assert payload.dict_version == 8
    assert payload.weight_epoch == 4
    assert payload.formula_version == FORMULA_VERSION
    assert payload.position() == position()
    assert payload.kid == "kid-2026-12-a"


def test_round_trip_null_sort_at() -> None:
    payload = validate(mint(pos=position(sort_at=None)))
    assert payload.sort_at is None
    assert payload.position().job_id == 4242


def test_every_query_parameter_is_bound() -> None:
    """Unbound-parameter defect check: enumerate MatchQuery fields."""
    fields = {f.name for f in dataclasses.fields(mc.MatchQuery)}
    assert fields == set(mc.PARAMETER_BINDINGS), (
        f"query parameters {fields} != bound parameters {set(mc.PARAMETER_BINDINGS)}"
    )
    bound = {field for fields_ in mc.PARAMETER_BINDINGS.values() for field in fields_}
    position_fields = {"v", "kid", "score", "sort_at", "job_id"}
    assert bound | position_fields == set(mc.BOUND_FIELDS)


def test_payload_field_set_is_exactly_the_bound_set() -> None:
    body = mint().split(":")[1]
    data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    assert set(data.keys()) == set(mc.BOUND_FIELDS)


def test_skill_order_and_duplicates_do_not_change_fingerprint() -> None:
    a = validate(mint(q=query(skill_ids=(1, 2, 3))))
    b = validate(mint(q=query(skill_ids=(3, 2, 1, 2))))
    assert a.fingerprint == b.fingerprint


# --- fingerprint / salt behaviour -------------------------------------------


def test_cross_session_fingerprints_differ() -> None:
    _, fp_key = mc.derive_keys(mc.KeyBundle(kid="k", secret=SECRET1))
    fa = mc.compute_fingerprint(
        fingerprint_key=fp_key, session_salt=SALT_A, skill_ids=(1, 2, 3), dict_version=8
    )
    fb = mc.compute_fingerprint(
        fingerprint_key=fp_key, session_salt=SALT_B, skill_ids=(1, 2, 3), dict_version=8
    )
    assert fa != fb
    assert len(fa) == 32


def test_salt_rotation_rejects_with_skill_set_changed() -> None:
    c = mint(salt=SALT_A)
    expect_code(mc.CODE_SKILL_SET_CHANGED, lambda: validate(c, salt=SALT_B))


def test_skill_set_change_rejects() -> None:
    c = mint(q=query(skill_ids=(1, 2, 3)))
    expect_code(
        mc.CODE_SKILL_SET_CHANGED,
        lambda: validate(c, q=query(skill_ids=(1, 2, 4))),
    )


def test_unsalted_fingerprint_is_impossible() -> None:
    _, fp_key = mc.derive_keys(mc.KeyBundle(kid="k", secret=SECRET1))
    with pytest.raises(ValueError):
        mc.compute_fingerprint(
            fingerprint_key=fp_key, session_salt=b"short", skill_ids=(1,), dict_version=8
        )
    with pytest.raises(TypeError):
        mc.compute_fingerprint(  # type: ignore[call-arg]
            fingerprint_key=fp_key, skill_ids=(1,), dict_version=8
        )


def test_fingerprint_key_is_domain_separated_from_cursor_key() -> None:
    cursor_key, fp_key = mc.derive_keys(mc.KeyBundle(kid="k", secret=SECRET1))
    assert cursor_key != fp_key
    assert mc.CURSOR_LABEL != mc.FINGERPRINT_LABEL


def test_fingerprint_binds_dict_version() -> None:
    _, fp_key = mc.derive_keys(mc.KeyBundle(kid="k", secret=SECRET1))
    f8 = mc.compute_fingerprint(
        fingerprint_key=fp_key, session_salt=SALT_A, skill_ids=(1, 2, 3), dict_version=8
    )
    f7 = mc.compute_fingerprint(
        fingerprint_key=fp_key, session_salt=SALT_A, skill_ids=(1, 2, 3), dict_version=7
    )
    assert f8 != f7


# --- per-bound-field tamper matrix -------------------------------------------


def _decode_payload(c: str) -> dict[str, object]:
    body = c.split(":")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def _encode_unsigned(data: dict[str, object], mac: str) -> str:
    raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode()
    body = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    return f"m1:{body}:{mac}"


def _resign(data: dict[str, object], secret: bytes = SECRET1) -> str:
    """Re-sign a mutated payload with the real key (semantic-tamper harness)."""
    raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode()
    cursor_key, _ = mc.derive_keys(mc.KeyBundle(kid="k", secret=secret))
    digest = hmac.new(cursor_key, mc.CURSOR_LABEL + b"\x00" + raw, hashlib.sha256).digest()
    body = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    mac = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return f"m1:{body}:{mac}"


UNSIGNED_TAMPERS: dict[str, object] = {
    "v": 2,
    "kid": "kid-2026-12-aX",
    "fp": "0" * 32,
    "dv": 7,
    "we": 99,
    "fv": "idf9999_other",
    "fh": "0" * 64,
    "score": 1,
    "sort_at": None,
    "job_id": 9999,
}


@pytest.mark.parametrize("field", sorted(UNSIGNED_TAMPERS))
def test_unsigned_tamper_of_every_bound_field_rejected(field: str) -> None:
    original = mint()
    data = _decode_payload(original)
    mac = original.split(":")[2]
    data[field] = UNSIGNED_TAMPERS[field]
    expect_code(mc.CODE_INVALID, lambda: validate(_encode_unsigned(data, mac)))


def test_missing_and_extra_payload_fields_rejected() -> None:
    original = mint()
    mac = original.split(":")[2]
    data = _decode_payload(original)
    del data["we"]
    expect_code(mc.CODE_INVALID, lambda: validate(_encode_unsigned(data, mac)))
    data = _decode_payload(original)
    data["extra"] = 1
    expect_code(mc.CODE_INVALID, lambda: validate(_encode_unsigned(data, mac)))


def test_resigned_semantic_tampers_map_to_w4_codes() -> None:
    base = _decode_payload(mint())

    # Fingerprint replaced (valid MAC): skill-set restart.
    data = dict(base, fp="0" * 32)
    expect_code(mc.CODE_SKILL_SET_CHANGED, lambda: validate(_resign(data)))

    # Dict moved to a retained version: fingerprint binds the pinned dict,
    # so the recomputed fingerprint differs -> skill-set restart (proves
    # dv is fingerprint-bound, not just MAC-bound).
    data = dict(base, dv=7)
    expect_code(mc.CODE_SKILL_SET_CHANGED, lambda: validate(_resign(data)))

    # Filter hash replaced: query-binding restart.
    data = dict(base, fh="0" * 64)
    expect_code(mc.CODE_SKILL_SET_CHANGED, lambda: validate(_resign(data)))

    # Formula version replaced: query-binding restart.
    data = dict(base, fv="idf9999_other")
    expect_code(mc.CODE_SKILL_SET_CHANGED, lambda: validate(_resign(data)))

    # Epoch moved to unsafe / retired states: epoch restart codes.
    data = dict(base, we=5)
    expect_code(
        mc.CODE_EPOCH_UNSAFE,
        lambda: validate(_resign(data), epoch_state=lambda dv, we: "unsafe"),
    )
    expect_code(
        mc.CODE_EPOCH_RETIRED,
        lambda: validate(_resign(data), epoch_state=lambda dv, we: "retired"),
    )


def test_resigned_position_change_is_a_valid_different_cursor() -> None:
    """Position fields are protected by the MAC, not by semantics: a
    key-holder re-signing a new position mints a genuine cursor. The
    unsigned-tamper matrix above is the forgery boundary."""
    base = _decode_payload(mint())
    data = dict(base, score=100, job_id=7)
    payload = validate(_resign(data))
    assert payload.score == 100
    assert payload.job_id == 7


# --- kid rotation -------------------------------------------------------------


def test_kid_rotation_previous_accepted_inside_window() -> None:
    old_ring = mc.KeyRing(current=mc.KeyBundle(kid="kid-old", secret=SECRET1))
    c = mint(r=old_ring)
    rotated = mc.KeyRing(
        current=mc.KeyBundle(kid="kid-new", secret=SECRET2),
        previous=mc.KeyBundle(kid="kid-old", secret=SECRET1),
        previous_valid_until=NOW + 3600,
    )
    payload = validate(c, r=rotated)
    assert payload.kid == "kid-old"


def test_kid_rotation_previous_rejected_after_window() -> None:
    old_ring = mc.KeyRing(current=mc.KeyBundle(kid="kid-old", secret=SECRET1))
    c = mint(r=old_ring)
    rotated = mc.KeyRing(
        current=mc.KeyBundle(kid="kid-new", secret=SECRET2),
        previous=mc.KeyBundle(kid="kid-old", secret=SECRET1),
        previous_valid_until=NOW - 1,
    )
    expect_code(mc.CODE_INVALID, lambda: validate(c, r=rotated))


def test_retired_kid_rejected_and_new_mints_use_current() -> None:
    old_ring = mc.KeyRing(current=mc.KeyBundle(kid="kid-old", secret=SECRET1))
    c = mint(r=old_ring)
    new_only = mc.KeyRing(current=mc.KeyBundle(kid="kid-new", secret=SECRET2))
    expect_code(mc.CODE_INVALID, lambda: validate(c, r=new_only))
    fresh = mint(r=new_only)
    assert validate(fresh, r=new_only).kid == "kid-new"


def test_previous_kid_without_deadline_unconstructible() -> None:
    """F interface 3.2: a previous bundle without an explicit
    dual-verify deadline must not exist (unbounded window)."""
    with pytest.raises(ValueError, match="previous_valid_until"):
        mc.KeyRing(
            current=mc.KeyBundle(kid="kid-new", secret=b"n" * 32),
            previous=mc.KeyBundle(kid="kid-old", secret=b"o" * 32),
        )


def test_previous_kid_with_unsafe_epoch_yields_epoch_code() -> None:
    """W4 order proof: MAC passes under previous kid, epoch code surfaces."""
    old_ring = mc.KeyRing(current=mc.KeyBundle(kid="kid-old", secret=SECRET1))
    c = mint(r=old_ring)
    rotated = mc.KeyRing(
        current=mc.KeyBundle(kid="kid-new", secret=SECRET2),
        previous=mc.KeyBundle(kid="kid-old", secret=SECRET1),
        previous_valid_until=NOW + 3600,
    )
    expect_code(
        mc.CODE_EPOCH_UNSAFE,
        lambda: validate(c, r=rotated, epoch_state=lambda dv, we: "suspect"),
    )


def test_forgery_cannot_elicit_epoch_codes() -> None:
    """Bad MAC + unsafe epoch must still answer INVALID (W4 order)."""
    c = mint()
    tampered = c[:-1] + ("0" if c[-1] != "0" else "1")
    expect_code(
        mc.CODE_INVALID,
        lambda: validate(tampered, epoch_state=lambda dv, we: "unsafe"),
    )


# --- dict / epoch / query mapping ----------------------------------------------


def test_dict_retired_code() -> None:
    c = mint(q=query(dict_version=8))
    expect_code(
        mc.CODE_DICT_RETIRED,
        lambda: validate(c, retained=frozenset({9})),
    )


def test_pinned_session_survives_newer_current_epoch() -> None:
    """Session pinning: cursor on superseded-safe epoch still serves."""
    c = mint(q=query(weight_epoch=4))
    payload = validate(
        c,
        q=query(weight_epoch=5),
        epoch_state=lambda dv, we: "superseded_safe" if we == 4 else "current",
    )
    assert payload.weight_epoch == 4


def test_suspect_and_unknown_epoch_codes() -> None:
    c = mint()
    expect_code(
        mc.CODE_EPOCH_UNSAFE,
        lambda: validate(c, epoch_state=lambda dv, we: "suspect"),
    )
    expect_code(
        mc.CODE_EPOCH_RETIRED,
        lambda: validate(c, epoch_state=lambda dv, we: "unknown"),
    )


def test_filter_change_rejects() -> None:
    c = mint(q=query(filters={"location": "delhi"}))
    expect_code(
        mc.CODE_SKILL_SET_CHANGED,
        lambda: validate(c, q=query(filters={"location": "pune"})),
    )
    expect_code(
        mc.CODE_SKILL_SET_CHANGED,
        lambda: validate(c, q=query(sort_mode="newest")),
    )


def test_filter_key_order_is_canonical() -> None:
    a = query(filters={"a": 1, "b": 2})
    b = query(filters={"b": 2, "a": 1})
    assert a.canonical_filter_hash() == b.canonical_filter_hash()
    validate(mint(q=a), q=b)


# --- structure abuse -------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    ["", "m1:", "m1:onlytwo:parts", "v1:abc:def", "m2:abc:def", "m1::sig", "m1:!!!:sig"],
)
def test_malformed_cursors_rejected(bad: str) -> None:
    expect_code(mc.CODE_INVALID, lambda: validate(bad))


def test_oversized_cursor_rejected() -> None:
    expect_code(mc.CODE_INVALID, lambda: validate("m1:" + "a" * 3000 + ":sig"))


def test_wrong_secret_rejected() -> None:
    c = mint()
    other = mc.KeyRing(current=mc.KeyBundle(kid="kid-2026-12-a", secret=SECRET2))
    expect_code(mc.CODE_INVALID, lambda: validate(c, r=other))


def test_restart_codes_are_exactly_the_w4_set() -> None:
    assert set(mc.RESTART_CODES) == {
        "MATCH_CURSOR_INVALID",
        "MATCH_CURSOR_SKILL_SET_CHANGED",
        "MATCH_CURSOR_DICT_RETIRED",
        "MATCH_CURSOR_EPOCH_UNSAFE",
        "MATCH_CURSOR_EPOCH_RETIRED",
    }
