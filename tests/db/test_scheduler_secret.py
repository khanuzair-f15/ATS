"""Disposable-DB tests for scheduler-secret storage (SEC-08/SEC-36).

Runs against a migrated disposable PostgreSQL (migration 0026
applied by the harness). Sentinel secrets only. Proves: unauthorized
roles get exact SQLSTATE 42501, the scheduler role can retrieve and
sign, the signing helper's output verifies with the Python verifier,
nonce replay semantics are concurrency-safe, and the activation
state is seeded disabled (backup-restore safety).
"""

from __future__ import annotations

import asyncio
import time
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.api.scheduler_auth import record_nonce, verify_signature

pytestmark = pytest.mark.db

SENTINEL = "sentinel-scheduler-secret-for-tests-only-0123456789"
BODY = b'{"batch_size": 5}'


async def _seed_secret(session: AsyncSession) -> None:
    await session.execute(
        text(
            "INSERT INTO public.scheduler_secret (key_id, secret) VALUES ('primary', :s) "
            "ON CONFLICT (key_id) DO UPDATE SET secret = EXCLUDED.secret, retired_at = NULL"
        ),
        {"s": SENTINEL},
    )
    await session.flush()


async def _sqlstate(session: AsyncSession, sql: str) -> str | None:
    try:
        async with session.begin_nested():
            await session.execute(text(sql))
    except DBAPIError as exc:
        return getattr(exc.orig, "sqlstate", None)
    return None


async def test_unauthorized_roles_cannot_read_secret(db_session: AsyncSession) -> None:
    await _seed_secret(db_session)
    for role in ("search_reader", "search_limiter"):
        exists = (
            await db_session.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}
            )
        ).first()
        if exists is None:
            await db_session.execute(text(f"CREATE ROLE {role} NOLOGIN"))
        await db_session.execute(text(f"SET LOCAL ROLE {role}"))
        state = await _sqlstate(
            db_session, "SELECT secret FROM public.scheduler_secret"
        )
        assert state == "42501", f"{role} must get 42501, got {state}"
        await db_session.execute(text("RESET ROLE"))


async def test_scheduler_role_can_sign_and_python_verifies(
    db_session: AsyncSession,
) -> None:
    await _seed_secret(db_session)
    await db_session.execute(text("SET LOCAL ROLE jobindex_scheduler"))
    result = await db_session.execute(
        text(
            "SELECT public.jobindex_scheduler_headers("
            "'POST', '/api/extract', :body, 'test', 'primary')"
        ),
        {"body": BODY.decode()},
    )
    headers = result.scalar_one()
    await db_session.execute(text("RESET ROLE"))
    assert SENTINEL not in str(headers)
    key_id, nonce = verify_signature(
        credentials={"primary": SENTINEL},
        environment="test",
        method="POST",
        endpoint="/api/extract",
        body=BODY,
        headers={k.lower(): str(v) for k, v in headers.items()},
        now=int(time.time()),
    )
    assert key_id == "primary"
    assert len(nonce) == 32


async def test_scheduler_role_cannot_write_secret(db_session: AsyncSession) -> None:
    await db_session.execute(text("SET LOCAL ROLE jobindex_scheduler"))
    state = await _sqlstate(
        db_session,
        "INSERT INTO public.scheduler_secret (key_id, secret) VALUES ('x', 'y')",
    )
    assert state == "42501"
    await db_session.execute(text("RESET ROLE"))


async def test_nonce_replay_semantics(db_session: AsyncSession) -> None:
    nonce = uuid.uuid4().hex
    assert await record_nonce(db_session, nonce=nonce, body=BODY) == "new"
    # Legitimate retry: same nonce, same body.
    assert await record_nonce(db_session, nonce=nonce, body=BODY) == "retry"
    # Replay attack: same nonce, different body.
    with pytest.raises(Exception, match="replay"):
        await record_nonce(db_session, nonce=nonce, body=b'{"batch_size": 99}')


async def test_nonce_concurrent_insert_single_winner(db_engine) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    # Unique per run: a fixed nonce collides with rows left by prior
    # runs on a reused disposable DB (both attempts then read "retry").
    nonce = uuid.uuid4().hex

    async def attempt() -> str:
        async with factory() as session:
            outcome = await record_nonce(session, nonce=nonce, body=BODY)
            await session.commit()
            return outcome

    results = await asyncio.gather(attempt(), attempt(), return_exceptions=True)
    outcomes = [r for r in results if isinstance(r, str)]
    assert outcomes.count("new") == 1
    assert outcomes.count("retry") == 1


async def test_activation_state_seeded_disabled(db_session: AsyncSession) -> None:
    enabled = (
        await db_session.execute(
            text("SELECT enabled FROM public.scheduler_state WHERE id = 1")
        )
    ).scalar_one()
    assert enabled is False


async def test_missing_secret_fails_closed(db_session: AsyncSession) -> None:
    await db_session.execute(
        text("DELETE FROM public.scheduler_secret WHERE key_id = 'primary'")
    )
    await db_session.flush()
    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                text(
                    "SELECT public.jobindex_scheduler_headers("
                    "'POST', '/api/extract', '{}', 'test', 'primary')"
                )
            )
