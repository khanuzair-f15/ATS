"""Scheduler request authentication (SEC-08 / SEC-36, JI-PROMPT-2026-12-08-06 M3).

Supabase pg_cron + pg_net trigger ``POST /api/extract``. The legacy
design placed the bearer secret in a pg_net request header, where
queued headers may be readable by database roles (SEC-36) and the
secret itself lived in a database GUC readable by every role
(SEC-08). This module replaces bearer-in-header with HMAC-SHA256
signed requests:

- The signing secret is never transmitted: headers carry only a key
  id, timestamp, nonce and the HMAC signature.
- The versioned canonical string binds environment, key id, HTTP
  method, endpoint, timestamp, nonce and the SHA-256 of the exact
  body, so a signature cannot be replayed across environments
  (disposable credentials cannot authorize hosted operations),
  endpoints, methods or bodies.
- Timestamp validity is bounded: at most ``MAX_AGE_SECONDS`` old and
  at most ``MAX_FUTURE_SKEW_SECONDS`` in the future.
- Replay prevention is concurrency-safe: nonces are inserted into
  ``scheduler_nonce`` with the nonce as primary key. A repeated
  nonce with the identical body hash inside the validity window is
  a legitimate retry (idempotent accept; the extraction handler's
  claim-fenced queue makes re-execution safe). A repeated nonce
  with a different body hash is rejected as a replay.
- Scheduler authentication is scoped to scheduler operations only
  (``POST /api/extract``). It never substitutes for the
  administrative monitoring credential, and monitoring routes do
  not accept scheduler signatures.
- Activation requires BOTH the app-side ``JOBINDEX_SCHEDULER_ENABLED=1``
  environment flag and the database ``scheduler_state.enabled``
  flag, so restoring a database backup alone cannot activate real
  scheduled requests.
- Every failure mode fails closed with a fixed public error body;
  no secret material appears in errors or logs.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SIGNING_VERSION = "jobindex-scheduler-v1"
MAX_AGE_SECONDS = 300
MAX_FUTURE_SKEW_SECONDS = 60
NONCE_RETENTION_SECONDS = MAX_AGE_SECONDS + MAX_FUTURE_SKEW_SECONDS + 60

HEADER_KEY_ID = "x-jobindex-scheduler-key-id"
HEADER_TIMESTAMP = "x-jobindex-scheduler-timestamp"
HEADER_NONCE = "x-jobindex-scheduler-nonce"
HEADER_SIGNATURE = "x-jobindex-scheduler-signature"


class SchedulerAuthError(Exception):
    """Scheduler authentication failed; ``reason`` is log-safe."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class SchedulerCredentials:
    key_id: str
    secret: str


def scheduler_environment() -> str:
    """Environment binding for signatures (hosted vs disposable)."""
    explicit = os.environ.get("JOBINDEX_SCHEDULER_ENV", "").strip()
    if explicit:
        return explicit
    from jobindex.settings import get_settings

    return get_settings().environment.strip().lower()


def load_scheduler_credentials() -> dict[str, str]:
    """Return {key_id: secret} from the environment (fail closed: empty)."""
    credentials: dict[str, str] = {}
    primary = os.environ.get("JOBINDEX_SCHEDULER_SECRET", "").strip()
    if primary:
        key_id = os.environ.get("JOBINDEX_SCHEDULER_KEY_ID", "primary").strip() or "primary"
        credentials[key_id] = primary
    previous = os.environ.get("JOBINDEX_SCHEDULER_SECRET_PREVIOUS", "").strip()
    if previous:
        prev_id = (
            os.environ.get("JOBINDEX_SCHEDULER_KEY_ID_PREVIOUS", "previous").strip()
            or "previous"
        )
        credentials[prev_id] = previous
    return credentials


def scheduler_enabled_env() -> bool:
    return os.environ.get("JOBINDEX_SCHEDULER_ENABLED", "").strip() == "1"


def canonical_string(
    *,
    environment: str,
    key_id: str,
    method: str,
    endpoint: str,
    timestamp: int,
    nonce: str,
    body: bytes,
) -> str:
    body_hash = hashlib.sha256(body).hexdigest()
    return "\n".join(
        [
            SIGNING_VERSION,
            environment,
            key_id,
            method.upper(),
            endpoint,
            str(timestamp),
            nonce,
            body_hash,
        ]
    )


def sign_request(
    *,
    secret: str,
    environment: str,
    key_id: str,
    method: str,
    endpoint: str,
    timestamp: int,
    nonce: str,
    body: bytes,
) -> str:
    canonical = canonical_string(
        environment=environment,
        key_id=key_id,
        method=method,
        endpoint=endpoint,
        timestamp=timestamp,
        nonce=nonce,
        body=body,
    )
    return hmac.new(secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_signature(
    *,
    credentials: Mapping[str, str],
    environment: str,
    method: str,
    endpoint: str,
    body: bytes,
    headers: Mapping[str, str],
    now: int | None = None,
) -> tuple[str, str]:
    """Verify signature + timestamp; return (key_id, nonce).

    Raises SchedulerAuthError on any failure. Replay recording is
    separate (``record_nonce``) so signature validity is established
    before any state is written.
    """
    lowered = {k.lower(): v for k, v in headers.items()}
    key_id = lowered.get(HEADER_KEY_ID, "").strip()
    timestamp_raw = lowered.get(HEADER_TIMESTAMP, "").strip()
    nonce = lowered.get(HEADER_NONCE, "").strip()
    signature = lowered.get(HEADER_SIGNATURE, "").strip()
    if not key_id or not timestamp_raw or not nonce or not signature:
        raise SchedulerAuthError("missing scheduler signature headers")
    if len(nonce) < 16 or len(nonce) > 128:
        raise SchedulerAuthError("invalid scheduler nonce")
    try:
        timestamp = int(timestamp_raw)
    except ValueError:
        raise SchedulerAuthError("invalid scheduler timestamp") from None
    current = int(time.time()) if now is None else now
    if timestamp < current - MAX_AGE_SECONDS:
        raise SchedulerAuthError("scheduler timestamp expired")
    if timestamp > current + MAX_FUTURE_SKEW_SECONDS:
        raise SchedulerAuthError("scheduler timestamp beyond future skew bound")
    secret = credentials.get(key_id)
    if not secret:
        raise SchedulerAuthError("unknown scheduler key id")
    expected = sign_request(
        secret=secret,
        environment=environment,
        key_id=key_id,
        method=method,
        endpoint=endpoint,
        timestamp=timestamp,
        nonce=nonce,
        body=body,
    )
    if not hmac.compare_digest(expected, signature.lower()):
        raise SchedulerAuthError("scheduler signature mismatch")
    return key_id, nonce


async def scheduler_state_enabled(session: AsyncSession) -> bool:
    """Database-side activation flag (seeded disabled by migration)."""
    result = await session.execute(
        text("SELECT enabled FROM public.scheduler_state WHERE id = 1")
    )
    row = result.first()
    return bool(row and row[0])


async def record_nonce(
    session: AsyncSession, *, nonce: str, body: bytes, now: int | None = None
) -> str:
    """Record a nonce concurrency-safely; return 'new' or 'retry'.

    Raises SchedulerAuthError for a replayed nonce carrying a
    different body. Expired nonces are pruned opportunistically.
    """
    current = int(time.time()) if now is None else now
    body_hash = hashlib.sha256(body).hexdigest()
    inserted = await session.execute(
        text(
            """
            INSERT INTO public.scheduler_nonce (nonce, body_sha256, seen_at, expires_at)
            VALUES (:nonce, :body_hash,
                    to_timestamp(:now), to_timestamp(:expires))
            ON CONFLICT (nonce) DO NOTHING
            RETURNING nonce
            """
        ),
        {"nonce": nonce, "body_hash": body_hash, "now": current,
         "expires": current + NONCE_RETENTION_SECONDS},
    )
    if inserted.first() is not None:
        await session.execute(
            text("DELETE FROM public.scheduler_nonce WHERE expires_at < to_timestamp(:now)"),
            {"now": current},
        )
        return "new"
    existing = await session.execute(
        text(
            "SELECT body_sha256, expires_at > to_timestamp(:now) "
            "FROM public.scheduler_nonce WHERE nonce = :nonce"
        ),
        {"nonce": nonce, "now": current},
    )
    row = existing.first()
    if row is None:  # pruned concurrently; treat as new attempt next time
        raise SchedulerAuthError("scheduler nonce state unavailable")
    if not row[1]:
        raise SchedulerAuthError("scheduler nonce expired")
    if not hmac.compare_digest(str(row[0]), body_hash):
        raise SchedulerAuthError("scheduler nonce replay with different body")
    return "retry"
