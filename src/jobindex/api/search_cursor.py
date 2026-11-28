"""Signed, versioned cursor pagination for search endpoints.

Cursor form: ``v1:<base64url(json payload)>:<base64url(hmac signature)>``

The cursor preserves:
- version (v1)
- endpoint domain (jobs | sources) — job and source cursors are never interchangeable
- last sort keys (sort_at / rank, id)
- lossless relevance rank (string-serialized to avoid float drift)
- normalized filter fingerprint (all query-affecting decisions)
- company matching mode (exact | fuzzy)
- publication-policy fingerprint
- expiry
- integrity signature (HMAC-SHA256, constant-time comparison)

Tampered, expired, malformed, oversized and filter-mismatched cursors are rejected
with 400 Bad Request by the route layer (S4-C2).

Insert-only guarantees and limitations (ADR 0006 §5, ADR 0004 §Pagination):
- Keyset pagination is a boundary, not a point-in-time snapshot.
- Unchanged eligible rows are returned exactly once while new rows are inserted.
- During concurrent updates, closures and canonical merges, a row may move between
  pages, disappear, or reappear. This is a documented limitation, not a bug.
- No cross-request historical snapshot or guaranteed stability under concurrent
  updates is claimed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any

# Cursor version emitted by this implementation.
CURSOR_VERSION = 1

# Encoded (string) length limit per the OpenAPI contract.
MAX_ENCODED_CHARS = 2048
# Decoded payload byte limit.
MAX_DECODED_BYTES = 2048

# Endpoint domains — a cursor issued for one domain is invalid for the other.
DOMAIN_JOBS = "jobs"
DOMAIN_SOURCES = "sources"

_DEFAULT_TTL_SECONDS = 300  # 5 minutes default cursor expiry


class CursorError(ValueError):
    """Raised when a cursor is tampered, expired, malformed, oversized or mismatched."""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _sign(secret: str, payload: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()
    return _b64url_encode(digest)


def _constant_time_compare(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("ascii"), b.encode("ascii"))


def _fingerprint(filters: dict[str, Any]) -> str:
    """Normalized filter fingerprint: stable hash of query-affecting decisions."""
    canonical = json.dumps(filters, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CursorPayload:
    version: int
    domain: str
    expiry: float
    filter_fingerprint: str
    sort: str
    sort_keys: list[str | float]
    rank: str | None
    company_mode: str
    policy_fingerprint: str

    def to_json(self) -> str:
        return json.dumps(
            {
                "v": self.version,
                "d": self.domain,
                "e": self.expiry,
                "f": self.filter_fingerprint,
                "s": self.sort,
                "k": self.sort_keys,
                "r": self.rank,
                "c": self.company_mode,
                "p": self.policy_fingerprint,
            },
            separators=(",", ":"),
            sort_keys=True,
        )


def encode_cursor(
    *,
    secret: str,
    domain: str,
    filters: dict[str, Any],
    sort: str,
    sort_keys: list[str | float],
    rank: str | None,
    company_mode: str,
    policy_fingerprint: str,
    ttl_seconds: int = _DEFAULT_TTL_SECONDS,
) -> str:
    """Encode a signed, versioned cursor.

    Raises ValueError if the encoded or decoded payload exceeds the contract limits.
    """
    if domain not in (DOMAIN_JOBS, DOMAIN_SOURCES):
        raise ValueError(f"unknown cursor domain: {domain!r}")

    payload = CursorPayload(
        version=CURSOR_VERSION,
        domain=domain,
        expiry=time.time() + ttl_seconds,
        filter_fingerprint=_fingerprint(filters),
        sort=sort,
        sort_keys=sort_keys,
        rank=rank,
        company_mode=company_mode,
        policy_fingerprint=policy_fingerprint,
    )
    payload_bytes = payload.to_json().encode("utf-8")
    if len(payload_bytes) > MAX_DECODED_BYTES:
        raise ValueError(
            f"cursor payload {len(payload_bytes)} bytes exceeds {MAX_DECODED_BYTES}"
        )

    body = _b64url_encode(payload_bytes)
    signature = _sign(secret, payload_bytes)
    encoded = f"v1:{body}:{signature}"
    if len(encoded) > MAX_ENCODED_CHARS:
        raise ValueError(
            f"cursor {len(encoded)} chars exceeds {MAX_ENCODED_CHARS} limit"
        )
    return encoded


def decode_cursor(
    *,
    secret: str,
    domain: str,
    cursor: str,
    now: float | None = None,
) -> CursorPayload:
    """Decode and verify a signed cursor.

    Raises CursorError on any tampering, expiry, malformation, oversize or domain
    mismatch.
    """
    if now is None:
        now = time.time()

    if not cursor or not cursor.startswith("v1:"):
        raise CursorError("malformed cursor: missing version prefix")

    parts = cursor.split(":")
    if len(parts) != 3:
        raise CursorError("malformed cursor: expected v1:<payload>:<signature>")

    _, body_b64, sig_b64 = parts

    if len(cursor) > MAX_ENCODED_CHARS:
        raise CursorError("cursor too long")

    try:
        payload_bytes = _b64url_decode(body_b64)
    except Exception as exc:
        raise CursorError("malformed cursor: invalid payload encoding") from exc

    if len(payload_bytes) > MAX_DECODED_BYTES:
        raise CursorError("cursor payload too large")

    expected_sig = _sign(secret, payload_bytes)
    if not _constant_time_compare(expected_sig, sig_b64):
        raise CursorError("tampered cursor: bad signature")

    try:
        payload_data = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        raise CursorError("malformed cursor: invalid payload JSON") from exc

    if not isinstance(payload_data, dict):
        raise CursorError("malformed cursor: payload is not an object")

    if payload_data.get("v") != CURSOR_VERSION:
        raise CursorError("unsupported cursor version")

    if payload_data.get("d") != domain:
        raise CursorError("cursor domain mismatch: cursor issued for a different endpoint")

    expiry = payload_data.get("e")
    if not isinstance(expiry, (int, float)) or now > expiry:
        raise CursorError("cursor expired")

    return CursorPayload(
        version=int(payload_data["v"]),
        domain=str(payload_data["d"]),
        expiry=float(expiry),
        filter_fingerprint=str(payload_data.get("f", "")),
        sort=str(payload_data.get("s", "newest")),
        sort_keys=list(payload_data.get("k", [])),
        rank=payload_data.get("r"),
        company_mode=str(payload_data.get("c", "exact")),
        policy_fingerprint=str(payload_data.get("p", "")),
    )
