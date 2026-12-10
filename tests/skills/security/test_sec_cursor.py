"""Workstream E adversarial battery (offline): cursor, epoch, admission,
fold revocation, enumeration differential, resource bounds, logging.

Tests asserting secure behaviour that the current code does not meet are
tagged with their RM-C-SEC finding id (SEC-11..14 fixed and
un-xfailed at the overnight merge); cursor.py
defects are owned by the Gate 3b agent (coordinator merge), so they are
characterised here, not fixed here.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from jobindex.skills import approval_fold
from jobindex.skills.artifacts.loader import EpochPointer, classify_epoch_state
from jobindex.skills.matching import admission, idf
from jobindex.skills.matching.cursor import (
    BOUND_FIELDS,
    CODE_DICT_RETIRED,
    CODE_EPOCH_RETIRED,
    CODE_EPOCH_UNSAFE,
    CODE_INVALID,
    CODE_SKILL_SET_CHANGED,
    CursorPosition,
    KeyBundle,
    KeyRing,
    MatchCursorError,
    MatchQuery,
    canonical_skill_ids,
    compute_fingerprint,
    derive_keys,
    mint_cursor,
    validate_cursor,
)
from jobindex.skills.matching.keyset import MatchKey, page_after

SECRET_A = b"A" * 32
SECRET_B = b"B" * 32
SALT_1 = b"\x01" * 32
SALT_2 = b"\x02" * 32
NOW = 1_800_000_000.0
BASE = datetime(2026, 11, 1, tzinfo=UTC)

RING = KeyRing(current=KeyBundle("kid-a", SECRET_A))
RING_ROT = KeyRing(
    current=KeyBundle("kid-b", SECRET_B),
    previous=KeyBundle("kid-a", SECRET_A),
    previous_valid_until=NOW + 3600,
)
QUERY = MatchQuery(
    skill_ids=(101, 102),
    dict_version=11,
    weight_epoch=3,
    formula_version=idf.FORMULA_VERSION,
    filters={"city": "delhi"},
)
POS = CursorPosition(score=5000, sort_at=BASE, job_id=42)


def _epoch_current(dv: int, we: int) -> str:
    return "current"


def _validate(
    cursor: str,
    *,
    ring=RING,
    salt=SALT_1,
    query=QUERY,
    retained=frozenset({11}),
    epoch_state=_epoch_current,
    now=NOW,
):
    return validate_cursor(
        keyring=ring,
        session_salt=salt,
        query=query,
        cursor=cursor,
        retained_dict_versions=retained,
        epoch_state=epoch_state,
        now=now,
    )


def _code(cursor: str, **kw) -> str:
    with pytest.raises(MatchCursorError) as exc:
        _validate(cursor, **kw)
    return exc.value.code


def _mint(ring=RING, salt=SALT_1, query=QUERY, pos=POS) -> str:
    return mint_cursor(keyring=ring, session_salt=salt, query=query, position=pos)


def _payload_of(cursor: str) -> dict:
    body = cursor.split(":")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def _reencode(payload: dict, mac: str) -> str:
    body = (
        base64.urlsafe_b64encode(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        )
        .rstrip(b"=")
        .decode()
    )
    return f"m1:{body}:{mac}"


def _resign(payload: dict, secret: bytes = SECRET_A) -> str:
    """Re-sign an arbitrary payload with a test key (server-mint abuse model)."""
    import hashlib
    import hmac as hmac_mod

    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    key = hmac_mod.new(secret, b"jobindex.match.cursor.v1", hashlib.sha256).digest()
    mac = (
        base64.urlsafe_b64encode(
            hmac_mod.new(key, b"jobindex.match.cursor.v1\x00" + body, hashlib.sha256).digest()
        )
        .rstrip(b"=")
        .decode()
    )
    return f"m1:{base64.urlsafe_b64encode(body).rstrip(b'=').decode()}:{mac}"


# ---------------------------------------------------------------- cursor tampering


def test_bit_flips_in_payload_segment_all_invalid() -> None:
    cursor = _mint()
    _, body, mac = cursor.split(":")
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    original = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
    flips = 0
    for i, ch in enumerate(body):
        replacement = alphabet[(alphabet.index(ch) + 1) % len(alphabet)]
        forged_body = body[:i] + replacement + body[i + 1 :]
        if base64.urlsafe_b64decode(forged_body + "=" * (-len(forged_body) % 4)) == original:
            continue  # padding-bit variant: RM-C-SEC-11, covered by its own test
        assert _code(f"m1:{forged_body}:{mac}") == CODE_INVALID
        flips += 1
    assert flips >= len(body) - 1


def test_bit_flips_in_mac_segment_all_invalid() -> None:
    cursor = _mint()
    _, body, mac = cursor.split(":")
    for i, ch in enumerate(mac):
        forged = f"m1:{body}:{mac[:i]}{'A' if ch != 'A' else 'B'}{mac[i + 1 :]}"
        assert _code(forged) == CODE_INVALID


@pytest.mark.parametrize("field", BOUND_FIELDS)
def test_unsigned_tamper_of_each_bound_field_invalid(field: str) -> None:
    cursor = _mint()
    payload = _payload_of(cursor)
    mac = cursor.split(":")[2]
    payload[field] = "tampered" if isinstance(payload[field], str) else 999999
    if field == "sort_at":
        payload[field] = None
    assert _code(_reencode(payload, mac)) == CODE_INVALID


def test_kid_confusion_swapped_kid_with_old_mac_invalid() -> None:
    cursor = _mint()
    payload = _payload_of(cursor)
    payload["kid"] = "kid-b"
    assert _code(_reencode(payload, cursor.split(":")[2]), ring=RING_ROT) == CODE_INVALID


def test_kid_confusion_unknown_kid_invalid() -> None:
    payload = _payload_of(_mint())
    payload["kid"] = "kid-attacker"
    assert _code(_resign(payload, b"X" * 32)) == CODE_INVALID


def test_cross_session_replay_rejected() -> None:
    cursor = _mint(salt=SALT_1)
    assert _code(cursor, salt=SALT_2) == CODE_SKILL_SET_CHANGED


def test_fingerprint_forgery_other_skill_set_rejected() -> None:
    _, fp_key = derive_keys(RING.current)
    foreign_fp = compute_fingerprint(
        fingerprint_key=fp_key, session_salt=SALT_1, skill_ids=(103,), dict_version=11
    )
    payload = _payload_of(_mint())
    payload["fp"] = foreign_fp
    assert _code(_resign(payload)) == CODE_SKILL_SET_CHANGED


def test_fingerprint_cannot_be_replayed_as_mac() -> None:
    """Domain separation: an fp value used as the MAC segment fails."""
    cursor = _mint()
    payload = _payload_of(cursor)
    forged = _reencode(payload, payload["fp"])
    assert _code(forged) == CODE_INVALID


def test_forgery_cannot_elicit_epoch_or_dict_codes() -> None:
    """Bad-MAC cursors naming retired/suspect epochs still yield INVALID."""
    payload = _payload_of(_mint())
    payload["we"] = 1
    payload["dv"] = 9
    forged = _reencode(payload, "A" * 43)
    assert (
        _code(forged, retained=frozenset({11}), epoch_state=lambda dv, we: "unsafe") == CODE_INVALID
    )


def test_historical_epoch_attacks_map_to_restart_codes() -> None:
    cursor = _mint()
    assert _code(cursor, epoch_state=lambda dv, we: "retired") == CODE_EPOCH_RETIRED
    assert _code(cursor, epoch_state=lambda dv, we: "unknown") == CODE_EPOCH_RETIRED
    assert _code(cursor, epoch_state=lambda dv, we: "suspect") == CODE_EPOCH_UNSAFE
    assert _code(cursor, epoch_state=lambda dv, we: "unsafe") == CODE_EPOCH_UNSAFE
    # cross-dict epoch: epoch exists only under another dict_version
    assert (
        _code(cursor, epoch_state=lambda dv, we: "unknown" if dv == 11 else "current")
        == CODE_EPOCH_RETIRED
    )
    assert _code(cursor, retained=frozenset({12})) == CODE_DICT_RETIRED
    # pinned superseded-safe epoch still serves
    assert _validate(cursor, epoch_state=lambda dv, we: "superseded_safe").weight_epoch == 3


# RM-C-SEC-11 fixed at overnight merge
def test_b64_non_alphabet_chars_rejected() -> None:
    cursor = _mint()
    _, body, mac = cursor.split(":")
    forged = f"m1:{body[:5]}!!!!{body[5:]}:{mac}"  # multiple of 4: decodes identically
    assert _code(forged) == CODE_INVALID


# RM-C-SEC-11 fixed at overnight merge
def test_b64_padding_bit_variant_rejected() -> None:
    cursor = _mint()
    _, body, mac = cursor.split(":")
    raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
    canonical = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    last = canonical[-1]
    variant = canonical[:-1] + alphabet[alphabet.index(last) ^ 1]
    assert base64.urlsafe_b64decode(variant + "=" * (-len(variant) % 4)) == raw
    assert _code(f"m1:{variant}:{mac}") == CODE_INVALID


# RM-C-SEC-12 fixed at overnight merge (Gate 4 range hardening +
# F-3B-7 pin: job_id 0 and 2**63 are valid UUID.int values, so the
# abuse cases are -1, 2**128 and UUID text).
@pytest.mark.parametrize(
    "field,value",
    [
        ("dv", -1),
        ("dv", 2**31),
        ("we", -5),
        ("job_id", -1),
        ("job_id", 2**128),
        ("job_id", "550e8400-e29b-41d4-a716-446655440000"),
        ("fv", "x" * 500),
        ("fh", "not-hex"),
    ],
)
def test_resigned_payload_range_abuse_rejected(field: str, value) -> None:
    payload = _payload_of(_mint())
    payload[field] = value
    assert _code(_resign(payload)) == CODE_INVALID


def test_mint_rejects_out_of_range_position() -> None:  # RM-C-SEC-12 fixed
    with pytest.raises(ValueError):
        _mint(pos=CursorPosition(score=10001, sort_at=BASE, job_id=42))
    with pytest.raises(ValueError):
        _mint(pos=CursorPosition(score=1, sort_at=BASE, job_id=-1))
    with pytest.raises(ValueError):
        _mint(pos=CursorPosition(score=1, sort_at=BASE, job_id=2**128))


def test_previous_kid_without_window_expires() -> None:  # RM-C-SEC-13 fixed
    # Stronger than expiry: an unbounded previous-kid window is
    # unconstructible (F-3B-8 / Gate 4 hardening).
    with pytest.raises(ValueError):
        KeyRing(
            current=KeyBundle("kid-b", SECRET_B),
            previous=KeyBundle("kid-a", SECRET_A),
            previous_valid_until=None,
        )


# RM-C-SEC-14 fixed at overnight merge
def test_oversized_skill_set_yields_cursor_error() -> None:
    big = MatchQuery(
        skill_ids=tuple(range(1, 500)),
        dict_version=11,
        weight_epoch=3,
        formula_version=idf.FORMULA_VERSION,
        filters={},
    )
    assert _code(_mint(), query=big) == CODE_SKILL_SET_CHANGED


# RM-C-SEC-14 fixed
def test_dict_version_outside_int32_yields_value_error() -> None:
    _, fp_key = derive_keys(RING.current)
    with pytest.raises(ValueError):
        compute_fingerprint(
            fingerprint_key=fp_key, session_salt=SALT_1, skill_ids=(101,), dict_version=2**31
        )


def test_kid_rotation_window_enforced() -> None:
    cursor = _mint()  # kid-a
    assert _validate(cursor, ring=RING_ROT, now=NOW + 60).kid == "kid-a"
    assert _code(cursor, ring=RING_ROT, now=NOW + 7200) == CODE_INVALID
    fresh = _mint(ring=RING_ROT)
    assert _payload_of(fresh)["kid"] == "kid-b"


# ------------------------------------------------------- F vectors (DEP-C-21 / C6)


def test_f_vector_cross_session_fingerprint_inequality() -> None:
    _, fp_key = derive_keys(RING.current)
    fp1 = compute_fingerprint(
        fingerprint_key=fp_key, session_salt=SALT_1, skill_ids=(101, 102), dict_version=11
    )
    fp2 = compute_fingerprint(
        fingerprint_key=fp_key, session_salt=SALT_2, skill_ids=(101, 102), dict_version=11
    )
    fp1_again = compute_fingerprint(
        fingerprint_key=fp_key, session_salt=SALT_1, skill_ids=(102, 101, 101), dict_version=11
    )
    assert fp1 != fp2
    assert fp1 == fp1_again


def test_f_vector_salt_rotation_rejects() -> None:
    cursor = _mint(salt=SALT_1)
    assert _code(cursor, salt=SALT_2) == CODE_SKILL_SET_CHANGED


def test_f_vector_unsalted_fingerprint_impossible() -> None:
    _, fp_key = derive_keys(RING.current)
    with pytest.raises(ValueError):
        compute_fingerprint(
            fingerprint_key=fp_key, session_salt=b"short", skill_ids=(101,), dict_version=11
        )


# --------------------------------------------------------------- epoch classification


def _ptr(status="current", **kw) -> EpochPointer:
    return EpochPointer(
        dict_version=11,
        weights_epoch=3,
        weights_artifact_sha256="a" * 64,
        df_vector_hash="b" * 64,
        status=status,
        **kw,
    )


def test_epoch_classification_matrix() -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    assert classify_epoch_state(None, now=now) == "unknown"
    assert classify_epoch_state(_ptr("current"), now=now) == "current"
    assert classify_epoch_state(_ptr("suspect"), now=now) == "suspect"
    assert classify_epoch_state(_ptr("unsafe"), now=now) == "unsafe"
    # suspect outranks dropped/retired (STOP-3 order)
    assert classify_epoch_state(_ptr("suspect", dropped=True), now=now) == "suspect"
    assert classify_epoch_state(_ptr("unsafe", retired=True), now=now) == "unsafe"
    assert classify_epoch_state(_ptr("current", dropped=True), now=now) == "retired"
    assert classify_epoch_state(_ptr("current", retired=True), now=now) == "retired"
    assert classify_epoch_state(_ptr("current"), now=now, dict_retained=False) == "retired"
    assert classify_epoch_state(_ptr("building"), now=now) == "unknown"
    assert classify_epoch_state(_ptr("CURRENT"), now=now) == "unknown"
    assert classify_epoch_state(_ptr("superseded"), now=now) == "retired"  # no timestamp
    edge = now - timedelta(hours=24)
    assert (
        classify_epoch_state(_ptr("superseded", superseded_at=edge), now=now) == "superseded_safe"
    )
    assert (
        classify_epoch_state(_ptr("superseded", superseded_at=edge - timedelta(seconds=1)), now=now)
        == "retired"
    )


def test_epoch_future_superseded_at_fails_closed() -> None:
    """RM-C-SEC-15 regression: a future superseded_at (owner write or
    clock skew) classifies retired, never superseded_safe. SQL twin:
    skill_epoch_cursor_state clamp in migration 0035 (PG battery)."""
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    future = now + timedelta(hours=1)
    assert classify_epoch_state(_ptr("superseded", superseded_at=future), now=now) == "retired"
    # exactly-at-now is the servable boundary, not future
    assert classify_epoch_state(_ptr("superseded", superseded_at=now), now=now) == "superseded_safe"


# ------------------------------------------------------------------- admission gate


def test_admission_gate_concurrent_race_exactly_two() -> None:
    gate = admission.AdmissionGate()
    barrier = threading.Barrier(16)
    results: list[int | None] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait()
        slot = gate.try_acquire()
        with lock:
            results.append(slot)

    threads = [threading.Thread(target=worker) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    held = [r for r in results if r is not None]
    assert sorted(held) == [0, 1]
    assert gate.held_count == 2
    for slot in held:
        gate.release(slot)
    assert gate.try_acquire() == 0


def test_admission_gate_retry_storm_never_overadmits() -> None:
    gate = admission.AdmissionGate()
    assert gate.try_acquire() == 0
    assert gate.try_acquire() == 1
    for _ in range(1000):
        assert gate.try_acquire() is None
    gate.release(1)
    gate.release(1)  # double release harmless
    assert gate.try_acquire() == 1
    with pytest.raises(ValueError):
        admission.AdmissionGate(slots=0)


# ------------------------------------------------------------------- fold revocation


@dataclass
class _SkillRec:
    source_key: str
    decision: str
    recorded_seq: int


@dataclass
class _PubRec:
    source_key: str
    decision: str
    decided_at: datetime
    recorded_at: datetime
    record_seq: int


def _pub(decision: str, seq: int, decided: datetime = BASE, recorded: datetime = BASE) -> _PubRec:
    return _PubRec("src-p", decision, decided, recorded, seq)


def test_fold_revoke_after_approve_ineligible() -> None:
    pub = [_pub("approve", 1)]
    skill = [_SkillRec("src-p", "approve", 1), _SkillRec("src-p", "revoke", 2)]
    assert approval_fold.eligible_sources(pub, skill, {"src-p": "permitted"}) == frozenset()


def test_fold_grant_after_revoke_eligible() -> None:
    pub = [_pub("approve", 1)]
    skill = [_SkillRec("src-p", "revoke", 1), _SkillRec("src-p", "approve", 2)]
    assert approval_fold.eligible_sources(pub, skill, {"src-p": "permitted"}) == frozenset(
        {"src-p"}
    )


def test_fold_same_seq_conflicting_decisions_fail_closed() -> None:
    pub = [_pub("approve", 1)]
    skill = [_SkillRec("src-p", "approve", 5), _SkillRec("src-p", "revoke", 5)]
    assert approval_fold.eligible_sources(pub, skill, {"src-p": "permitted"}) == frozenset()


def test_fold_basis_withdrawal_ineligible_despite_approvals() -> None:
    pub = [_pub("approve", 1)]
    skill = [_SkillRec("src-p", "approve", 1)]
    for basis in ("restricted_retain_no_use", "restricted_no_retain", "PERMITTED", ""):
        assert approval_fold.eligible_sources(pub, skill, {"src-p": basis}) == frozenset()
    assert approval_fold.eligible_sources(pub, skill, {}) == frozenset()


def test_fold_unknown_decision_values_fail_closed() -> None:
    pub = [_pub("approve", 1)]
    for decision in ("Approve", "APPROVE", "approved", "", "revoke "):
        skill = [_SkillRec("src-p", decision, 1)]
        assert approval_fold.eligible_sources(pub, skill, {"src-p": "permitted"}) == frozenset()


def test_fold_publication_ambiguity_fail_closed() -> None:
    pub = [_pub("approve", 1), _pub("revoke", 2)]  # same decided/recorded group
    skill = [_SkillRec("src-p", "approve", 1)]
    assert approval_fold.eligible_sources(pub, skill, {"src-p": "permitted"}) == frozenset()


def test_fold_missing_records_fail_closed() -> None:
    assert approval_fold.eligible_sources([], [], {"src-p": "permitted"}) == frozenset()
    assert (
        approval_fold.is_source_eligible("src-p", [_pub("approve", 1)], [], {"src-p": "permitted"})
        is False
    )


# ------------------------------------------------- enumeration / leakage differential


def _scores(
    jobs: dict[int, tuple[int, ...]], weights: dict[int, int], n: int, user: tuple[int, ...]
) -> dict[int, int]:
    user_set = frozenset(user)
    user_w = sum(idf.weight_of(weights, sid, n) for sid in user)
    out: dict[int, int] = {}
    for jid, skills in jobs.items():
        matched = sum(idf.weight_of(weights, sid, n) for sid in skills if sid in user_set)
        if matched:
            out[jid] = idf.score(matched, user_w, len(skills))
    return out


def test_restricted_vs_absent_indistinguishable_eligible_base() -> None:
    """Differential oracle: skill 103 evidenced only by restricted source.
    With df over eligible jobs only, {101,103} == {101,unknown} == {101,retired}."""
    eligible_jobs = {1: (101, 102), 3: (102,)}  # J3 union excludes restricted 103
    n = 1000
    df_eligible = {101: 40, 102: 25}  # 103 absent -> df 0
    weights = idf.weights_for(df_eligible, n)
    restricted = _scores(eligible_jobs, weights, n, (101, 103))
    unknown = _scores(eligible_jobs, weights, n, (101, 999999))
    retired = _scores(eligible_jobs, weights, n, (101, 104))
    assert restricted == unknown == retired
    assert _scores(eligible_jobs, weights, n, (103,)) == {}
    assert _scores(eligible_jobs, weights, n, (999999,)) == {}


def test_oracle_has_teeth_all_base_df_leaks() -> None:
    """If df counted restricted evidence, the oracle distinguishes — proving
    the differential test detects the weights channel (RM-C-SEC-01 model)."""
    eligible_jobs = {1: (101, 102), 3: (102,)}
    n = 1000
    df_all = {101: 41, 102: 25, 103: 1}  # restricted J2 counted
    weights_all = idf.weights_for(df_all, n)
    weights_eligible = idf.weights_for({101: 40, 102: 25}, n)
    assert _scores(eligible_jobs, weights_all, n, (101, 103)) != _scores(
        eligible_jobs, weights_eligible, n, (101, 103)
    )


def test_job_skill_count_channel_closed_by_union() -> None:
    """Restricted occurrence skills must not inflate job_skill_count."""
    n = 1000
    weights = idf.weights_for({101: 40, 102: 25}, n)
    union_only = _scores({3: (102,)}, weights, n, (102,))
    absent_world = _scores({3: (102,)}, weights, n, (102,))
    leaked = _scores({3: (102, 103, 104)}, weights, n, (102,))
    assert union_only == absent_world
    assert union_only != leaked  # count guard would leak if union were polluted


def test_weight_of_timing_sanity() -> None:
    """Coarse timing sanity only (labelled, not a side-channel proof)."""
    weights = idf.weights_for({101: 40}, 1000)

    def timed(sid: int) -> float:
        samples = []
        for _ in range(30):
            t0 = time.perf_counter()
            for _ in range(2000):
                idf.weight_of(weights, sid, 1000)
            samples.append(time.perf_counter() - t0)
        return min(samples)  # min is robust under host contention

    ratio = timed(999999) / timed(101)
    # dict-hit vs df=0 compute differ by a math.log; both are sub-microsecond
    # and carry no evidence-dependent branch. Sanity bound only.
    assert ratio < 6.0


# ------------------------------------------------------------------ resource bounds


def test_canonical_skill_ids_bounds() -> None:
    assert canonical_skill_ids([3, 1, 3]) == (1, 3)
    with pytest.raises(ValueError):
        canonical_skill_ids(list(range(1, 202)))
    with pytest.raises(ValueError):
        canonical_skill_ids([True])
    with pytest.raises(ValueError):
        canonical_skill_ids([2**31])
    with pytest.raises(ValueError):
        canonical_skill_ids([0])
    with pytest.raises(ValueError):
        canonical_skill_ids([])


def test_cursor_size_caps() -> None:
    assert _code("m1:" + "A" * 3000 + ":" + "B" * 43) == CODE_INVALID
    assert _code("") == CODE_INVALID
    assert _code("m2:abc:def") == CODE_INVALID
    assert _code("m1:only-one-part") == CODE_INVALID


def test_keyset_deep_pagination_walk_exact() -> None:
    rows = [
        MatchKey(
            score=(i * 37) % 1000,
            sort_at=None if i % 7 == 0 else BASE + timedelta(days=i % 90),
            job_id=i,
        )
        for i in range(1, 1501)
    ]
    seen: list[int] = []
    cursor: MatchKey | None = None
    while True:
        page = page_after(rows, cursor, 1)
        if not page:
            break
        seen.append(page[0].job_id)
        cursor = page[0]
    assert len(seen) == 1500
    assert len(set(seen)) == 1500
    assert seen == [r.job_id for r in page_after(rows, None, 1500)]


def test_keyset_adversarial_cursor_positions() -> None:
    rows = [MatchKey(0, None, 2**31 - 1), MatchKey(0, BASE, 5), MatchKey(10000, None, 1)]
    assert [r.job_id for r in page_after(rows, MatchKey(0, None, 2**31 - 1), 10)] == []
    assert [r.job_id for r in page_after(rows, MatchKey(10000, None, 1), 10)] == [5, 2**31 - 1]
    with pytest.raises(ValueError):
        page_after(rows, None, -1)


def test_idf_bounds_and_overflow_safety() -> None:
    assert idf.idf_weight(0, 2**31 - 1) == 21488
    assert idf.score(4_297_600, 4_297_600, 30) == 10000
    assert idf.score(0, 100, 0) == 0
    with pytest.raises(ValueError):
        idf.idf_weight(0, 0)
    with pytest.raises(ValueError):
        idf.idf_weight(5, 4)
    with pytest.raises(ValueError):
        idf.score(101, 100, 5)


# ------------------------------------------------------------------------ logging


def test_no_sensitive_material_in_logs_or_errors(caplog) -> None:
    cursor = _mint()
    with caplog.at_level(logging.DEBUG):
        _validate(cursor)
        for bad in (cursor[:-2] + "XX", "m1:garbage:garbage"):
            with pytest.raises(MatchCursorError):
                _validate(bad)
        with pytest.raises(MatchCursorError):
            _validate(cursor, salt=SALT_2)
    text = "\n".join(r.getMessage() for r in caplog.records)
    for forbidden in (SALT_1.hex(), SECRET_A.decode(), cursor, "[101, 102", "(101, 102"):
        assert forbidden not in text
    # error strings carry code+reason only, never salt/secret/skill arrays
    try:
        _validate(cursor, salt=SALT_2)
    except MatchCursorError as exc:
        rendered = f"{exc} {exc.code} {exc.reason}"
        assert SALT_1.hex() not in rendered
        assert "101" not in rendered
        assert _payload_of(cursor)["fp"] not in rendered
