"""Delta-varint codec for occurrence skill evidence (VA, Gate 3 S11 follow-on).

VA replaces ONLY ``job_occurrence.skill_ids`` (``integer[]``) with
``skill_ids_enc`` (``bytea``): the sorted skill IDs are delta-encoded
(first delta taken from 0) and each delta is written as an unsigned
LEB128 varint. ``job.skill_ids`` stays ``integer[]`` with its GIN index,
so matching and ranking are untouched; extraction writes and recompute
reads pass through this codec (priced in
``plans/track-c-resume-matching/c7-gate3-entry/s11/measure/
MARGINAL_REDUCTION_PACKAGE.md``, VA section). The byte format is
identical to the measurement reference ``delta_varint`` in
``s11/measure/load_and_measure_s11.py``; parity is pinned by tests.

Format contract (canonical form is the only accepted form):

- IDs are positive int32 (``1 <= id <= 2**31 - 1``), strictly increasing.
- Each delta is a minimal-length unsigned LEB128 varint (7 payload bits
  per byte, low group first, high bit = continuation). A delta is at
  most ``2**31 - 1``, so a varint is at most 5 bytes.
- The empty list encodes to ``b""`` and ``b""`` decodes to ``[]``.

NULL vs empty semantics (preserved from C5, enforced by the schema
shape CHECKs, not by this codec): the codec maps lists to bytes only.
A database NULL means "not extracted" (or purged under M23
``permission_blocked``) and never passes through the codec; the empty
bytea ``b""`` is the stored form of the empty list and means
``success_none_recognized``. Callers translate ``None`` <-> SQL NULL
outside this module.

Both directions are strict: ``encode`` rejects unsorted, duplicated,
non-positive or over-int32 IDs, and ``decode`` rejects truncated,
non-canonical (overlong), overflowing or zero-delta input, so a
malformed stored value fails loudly at recompute instead of silently
producing wrong evidence. The PL/pgSQL twin
(``skill_ids_enc_decode`` in the VA schema delta) enforces the same
rules at write time.
"""

from __future__ import annotations

from collections.abc import Buffer, Iterable

MAX_SKILL_ID = 2**31 - 1

# Stored enc bytes are untrusted at recompute time; cap decode work far
# above any legitimate occurrence (dictionary universe ~14k skills).
MAX_ENCODED_BYTES = 1_000_000
MAX_DECODED_SKILLS = 100_000

_MAX_VARINT_BYTES = 5  # ceil(31 / 7): a delta never exceeds MAX_SKILL_ID
_PAYLOAD_MASK = 0x7F
_CONTINUATION = 0x80


def encode(skill_ids: Iterable[int]) -> bytes:
    """Encode sorted unique positive int32 skill IDs to delta-varint bytes.

    ``skill_ids`` must be strictly increasing; the empty iterable
    encodes to ``b""`` (the ``success_none_recognized`` stored form).
    Raises ``TypeError`` for non-integer items (``bool`` included) and
    ``ValueError`` for non-positive, over-int32, duplicated or
    out-of-order IDs.
    """
    out = bytearray()
    previous = 0
    for skill_id in skill_ids:
        if isinstance(skill_id, bool) or not isinstance(skill_id, int):
            raise TypeError(f"skill_id must be int, got {type(skill_id).__name__}")
        if skill_id <= 0:
            raise ValueError(f"skill_id must be positive, got {skill_id}")
        if skill_id > MAX_SKILL_ID:
            raise ValueError(f"skill_id {skill_id} exceeds the int32 bound {MAX_SKILL_ID}")
        if skill_id <= previous:
            raise ValueError(
                f"skill_ids must be strictly increasing, got {skill_id} after {previous}"
            )
        delta = skill_id - previous
        previous = skill_id
        while True:
            group = delta & _PAYLOAD_MASK
            delta >>= 7
            if delta:
                out.append(group | _CONTINUATION)
            else:
                out.append(group)
                break
    return bytes(out)


def decode(data: Buffer) -> list[int]:
    """Decode delta-varint bytes back to the sorted skill ID list.

    ``b""`` decodes to ``[]``. Accepts any bytes-like buffer
    (``bytes``, ``bytearray``, ``memoryview``) and raises
    ``TypeError`` for anything else. Raises ``ValueError`` for
    truncated varints (continuation bit set at
    end of input, including a dangling trailing continuation byte),
    non-canonical overlong varints, varints longer than 5 bytes,
    zero deltas (a first delta of 0 would be ID 0; a later zero delta
    would duplicate the previous ID, which is also how a trailing
    ``0x00`` byte is rejected), and cumulative IDs overflowing int32.
    """
    if isinstance(data, (bytearray, memoryview)):
        data = bytes(data)
    if not isinstance(data, bytes):
        raise TypeError(f"data must be bytes, got {type(data).__name__}")
    if len(data) > MAX_ENCODED_BYTES:
        raise ValueError(
            f"encoded evidence {len(data)} bytes exceeds the {MAX_ENCODED_BYTES}-byte cap"
        )
    skill_ids: list[int] = []
    current = 0
    index = 0
    end = len(data)
    while index < end:
        delta = 0
        shift = 0
        varint_bytes = 0
        while True:
            if index >= end:
                raise ValueError("truncated varint: continuation bit set at end of input")
            byte = data[index]
            index += 1
            varint_bytes += 1
            if varint_bytes > _MAX_VARINT_BYTES:
                raise ValueError(f"varint longer than {_MAX_VARINT_BYTES} bytes overflows int32")
            delta |= (byte & _PAYLOAD_MASK) << shift
            shift += 7
            if not byte & _CONTINUATION:
                break
        if varint_bytes > 1 and delta < (1 << (7 * (varint_bytes - 1))):
            raise ValueError(f"non-canonical overlong varint for delta {delta}")
        if delta == 0:
            raise ValueError("zero delta: IDs must be positive and strictly increasing")
        current += delta
        if current > MAX_SKILL_ID:
            raise ValueError(f"cumulative skill_id {current} exceeds the int32 bound")
        skill_ids.append(current)
        if len(skill_ids) > MAX_DECODED_SKILLS:
            raise ValueError(
                f"decoded evidence exceeds the {MAX_DECODED_SKILLS}-skill cap"
            )
    return skill_ids
