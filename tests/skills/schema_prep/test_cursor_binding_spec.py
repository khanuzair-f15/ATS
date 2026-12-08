"""Cursor bound-field enumeration vs the query parameter set (M24 C1).

Schema-free: runs against Gate 2 ``matching/cursor.py`` today. The
enumeration assertion is the load-bearing one — a result-affecting
match parameter with no cursor binding is a defect by definition
(freeze section 3). At Gate 3 the enumeration must additionally cover
the real API request schema; see the folder README.
"""

from __future__ import annotations

import base64
import dataclasses
import json

import pytest

from jobindex.skills.matching.cursor import (
    BOUND_FIELDS,
    CODE_INVALID,
    PARAMETER_BINDINGS,
    CursorPosition,
    KeyBundle,
    KeyRing,
    MatchCursorError,
    MatchQuery,
    mint_cursor,
    validate_cursor,
)

# Parameters that slice a sequence without changing its content or
# order. Page size is the only member; anything else added here needs
# a freeze-level justification recorded in M24_EXECUTION_SPECS.md.
NON_RESULT_AFFECTING = frozenset({"page_size"})

SALT = b"s" * 32
RING = KeyRing(current=KeyBundle(kid="k1", secret=b"k" * 32))
QUERY = MatchQuery(
    skill_ids=(1, 2, 3),
    dict_version=1,
    weight_epoch=1,
    formula_version="idf1000_ln_v1",
    filters={"city": "delhi"},
)
POSITION = CursorPosition(score=500, sort_at=None, job_id=42)


def _validate(cursor: str, query: MatchQuery = QUERY, salt: bytes = SALT) -> object:
    return validate_cursor(
        keyring=RING,
        session_salt=salt,
        query=query,
        cursor=cursor,
        retained_dict_versions=frozenset({1}),
        epoch_state=lambda dv, we: "current",
        now=1000.0,
    )


def test_every_query_parameter_is_bound() -> None:
    """Enumeration: MatchQuery fields == bound parameters (modulo allowlist)."""
    fields = {f.name for f in dataclasses.fields(MatchQuery)}
    unbound = fields - set(PARAMETER_BINDINGS) - NON_RESULT_AFFECTING
    assert not unbound, f"result-affecting parameters with no cursor binding: {unbound}"
    stale = set(PARAMETER_BINDINGS) - fields
    assert not stale, f"bindings for parameters that no longer exist: {stale}"


def test_bindings_reference_real_bound_fields() -> None:
    for param, bound in PARAMETER_BINDINGS.items():
        assert bound, f"{param} binds no payload field"
        assert set(bound) <= set(BOUND_FIELDS), f"{param} binds unknown fields {bound}"


def test_minted_payload_field_set_equals_bound_fields() -> None:
    cursor = mint_cursor(keyring=RING, session_salt=SALT, query=QUERY, position=POSITION)
    body = cursor.split(":")[1]
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    assert set(payload) == set(BOUND_FIELDS)


@pytest.mark.parametrize("field", BOUND_FIELDS)
def test_single_field_tamper_is_rejected(field: str) -> None:
    """Mutating any one bound field (MAC now stale) must reject as INVALID."""
    cursor = mint_cursor(keyring=RING, session_salt=SALT, query=QUERY, position=POSITION)
    prefix, body, mac = cursor.split(":")
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    value = payload[field]
    payload[field] = (value + 1) if isinstance(value, int) else f"{value}x"
    tampered_body = (
        base64.urlsafe_b64encode(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        )
        .rstrip(b"=")
        .decode()
    )
    with pytest.raises(MatchCursorError) as excinfo:
        _validate(f"{prefix}:{tampered_body}:{mac}")
    # MAC failure precedes every semantic code (validation order).
    assert excinfo.value.code == CODE_INVALID


def test_valid_cursor_validates() -> None:
    cursor = mint_cursor(keyring=RING, session_salt=SALT, query=QUERY, position=POSITION)
    payload = _validate(cursor)
    assert payload.job_id == 42  # type: ignore[attr-defined]


def test_cross_session_cursor_is_rejected() -> None:
    cursor = mint_cursor(keyring=RING, session_salt=SALT, query=QUERY, position=POSITION)
    with pytest.raises(MatchCursorError):
        _validate(cursor, salt=b"t" * 32)


def test_filter_change_is_rejected() -> None:
    cursor = mint_cursor(keyring=RING, session_salt=SALT, query=QUERY, position=POSITION)
    changed = dataclasses.replace(QUERY, filters={"city": "pune"})
    with pytest.raises(MatchCursorError):
        _validate(cursor, query=changed)
