"""Offline tests for the VA occurrence delta-varint codec (workstream 1).

Pins three things: round-trip identity (incl. boundary and randomized
corpora), strict rejection of malformed input in both directions, and
byte parity with the measurement reference ``delta_varint`` in
``s11/measure/load_and_measure_s11.py`` (the function VA was priced
with), extracted from that script by AST so the test tracks the
reference source rather than a copy.
"""

from __future__ import annotations

import ast
import random
from pathlib import Path
from types import FunctionType
from typing import cast

import pytest

from jobindex.skills import occurrence_codec as codec

INT32_MAX = 2**31 - 1


def _reference_delta_varint() -> FunctionType:
    script = (
        Path(__file__).resolve().parents[2]
        / "plans/track-c-resume-matching/c7-gate3-entry/s11/measure/load_and_measure_s11.py"
    )
    tree = ast.parse(script.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "delta_varint":
            namespace: dict[str, object] = {}
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(script), "exec"), namespace)  # noqa: S102 - trusted repo script, function node only
            return cast(FunctionType, namespace["delta_varint"])
    raise AssertionError("delta_varint not found in load_and_measure_s11.py")


def test_known_vectors() -> None:
    assert codec.encode([]) == b""
    assert codec.encode([1]) == b"\x01"
    assert codec.encode([1, 2, 3]) == b"\x01\x01\x01"
    assert codec.encode([127]) == b"\x7f"
    assert codec.encode([128]) == b"\x80\x01"
    assert codec.encode([300]) == b"\xac\x02"
    assert codec.encode([INT32_MAX]) == b"\xff\xff\xff\xff\x07"
    assert codec.decode(b"") == []
    assert codec.decode(b"\xff\xff\xff\xff\x07") == [INT32_MAX]


def test_round_trip_boundaries() -> None:
    cases: list[list[int]] = [
        [],
        [1],
        [INT32_MAX],
        [1, INT32_MAX],
        [INT32_MAX - 1, INT32_MAX],
        list(range(1, 1001)),  # dense: every delta is 1
        [1, 128, 16384, 2_097_152, 268_435_456, INT32_MAX],  # varint length steps
        [7 * k + 1 for k in range(500)],  # sparse, multi-byte deltas
    ]
    for ids in cases:
        assert codec.decode(codec.encode(ids)) == ids


def test_round_trip_random_20k() -> None:
    rng = random.Random(20261209)  # noqa: S311 - seeded test corpus, not cryptographic
    for _ in range(20_000):
        size = rng.randrange(0, 40)
        ids = sorted(rng.sample(range(1, INT32_MAX), size)) if size else []
        assert codec.decode(codec.encode(ids)) == ids


def test_parity_with_reference_delta_varint() -> None:
    reference = _reference_delta_varint()
    rng = random.Random(20261208)  # noqa: S311 - seeded test corpus, not cryptographic
    cases: list[list[int]] = [[], [1], [INT32_MAX], list(range(1, 500))]
    for _ in range(2_000):
        size = rng.randrange(0, 30)
        cases.append(sorted(rng.sample(range(1, 20_000), size)) if size else [])
    for ids in cases:
        assert codec.encode(ids) == reference(ids)


def test_encode_rejects_invalid_values() -> None:
    for bad in ([0], [-1], [1, 0], [INT32_MAX + 1], [2, 2], [3, 1], [1, 5, 5]):
        with pytest.raises(ValueError):
            codec.encode(bad)


def test_encode_rejects_non_integers() -> None:
    for bad in ([1.0], ["1"], [True], [None]):
        with pytest.raises(TypeError):
            codec.encode(bad)  # type: ignore[arg-type]


def test_decode_rejects_truncated() -> None:
    for bad in (b"\x80", b"\x81", b"\x01\x80", b"\xff\xff"):
        with pytest.raises(ValueError):
            codec.decode(bad)


def test_decode_rejects_non_canonical() -> None:
    # Overlong forms: the value fits in fewer bytes than used.
    for bad in (b"\x81\x00", b"\xff\x80\x00", b"\x80\x80\x80\x80\x00"):
        with pytest.raises(ValueError):
            codec.decode(bad)


def test_decode_rejects_overflow() -> None:
    for bad in (
        b"\x80\x80\x80\x80\x08",  # single delta of 2**31
        b"\xff\xff\xff\xff\x07\x01",  # INT32_MAX then delta 1: cumulative overflow
        b"\x80\x80\x80\x80\x80\x01",  # 6-byte varint
    ):
        with pytest.raises(ValueError):
            codec.decode(bad)


def test_decode_rejects_zero_delta_and_trailing_empty() -> None:
    for bad in (b"\x00", b"\x01\x00", b"\x01\x02\x00"):
        with pytest.raises(ValueError):
            codec.decode(bad)


def test_decode_rejects_non_bytes() -> None:
    with pytest.raises(TypeError):
        codec.decode("01")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        codec.decode(1)  # type: ignore[arg-type]


def test_decode_accepts_bytes_like() -> None:
    assert codec.decode(bytearray(b"\x01\x02")) == [1, 3]
    assert codec.decode(memoryview(b"\x01\x02")) == [1, 3]
