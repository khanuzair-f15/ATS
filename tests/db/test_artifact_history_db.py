"""E-R04 DB tests: bounded artifact history in the budget singleton.

Appends realistic review artifacts through the production
read-modify-write shape and proves the JSONB history stays bounded,
the summary accounting is exact, the pending decision slot survives,
and both pressure evaluation and reconciliation preserve (not reset)
the persisted history.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.db.retention import (
    ARTIFACT_HISTORY_KEEP,
    AdmissionConfig,
    _append_artifact_history,
    _json_dumps,
    build_retention_review_artifact,
    evaluate_pressure_transition,
    evaluate_tombstone_pressure,
    reconcile_storage_budget,
)

pytestmark = pytest.mark.db
BASE = datetime(2026, 12, 8, tzinfo=UTC)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _snapshot_budget(factory: async_sessionmaker[AsyncSession]) -> dict:
    async with factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT epoch, measured_db_bytes, measured_at, relation_bytes, "
                    "reserved_bytes, drift_bytes, drift_at FROM storage_budget_state "
                    "WHERE id = 1"
                )
            )
        ).one()
        return dict(row._mapping)


async def _restore_budget(factory: async_sessionmaker[AsyncSession], snap: dict) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE storage_budget_state SET epoch = :epoch, "
                "measured_db_bytes = :m, measured_at = :at, "
                "relation_bytes = CAST(:rb AS jsonb), reserved_bytes = :r, "
                "drift_bytes = :d, drift_at = :da, updated_at = now() WHERE id = 1"
            ),
            {
                "epoch": snap["epoch"],
                "m": snap["measured_db_bytes"],
                "at": snap["measured_at"],
                "rb": json.dumps(snap["relation_bytes"] or {}),
                "r": snap["reserved_bytes"],
                "d": snap["drift_bytes"],
                "da": snap["drift_at"],
            },
        )
        await session.commit()


async def _s2(factory: async_sessionmaker[AsyncSession]) -> dict:
    async with factory() as session:
        value = (
            await session.execute(
                text("SELECT relation_bytes -> '_s2' FROM storage_budget_state WHERE id = 1")
            )
        ).scalar_one()
        return value or {}


async def _realistic_artifact(
    factory: async_sessionmaker[AsyncSession], i: int
) -> dict:
    cfg = AdmissionConfig()
    now = BASE + timedelta(days=i)
    async with factory() as session:
        evaluation = evaluate_pressure_transition(
            tombstone_bytes=20 * 1024 * 1024,
            config=cfg,
            previous_state={},
            now=now,
            drift_breach=True,
        )
        return await build_retention_review_artifact(
            session, config=cfg, evaluation=evaluation, now=now,
            drift_bytes=9 * 1024 * 1024,
        )


async def test_artifact_history_bounded_in_database(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    try:
        base_artifact = await _realistic_artifact(factory, 0)
        record_bytes = len(
            json.dumps(
                {
                    "generated_at": base_artifact["generated_at"],
                    "trigger": base_artifact["trigger"],
                    "pressure_band": base_artifact["pressure_band"],
                    "artifact": base_artifact,
                    "decision": None,
                },
                sort_keys=True,
                default=str,
            ).encode()
        )
        assert record_bytes > 1000  # realistic payload, not a stub

        # 60 appends through the production UPDATE shape.
        relation_bytes: dict = {"_s2": {"artifact_history": []}}
        for i in range(60):
            artifact = dict(base_artifact)
            artifact["generated_at"] = (BASE + timedelta(days=i)).isoformat()
            _append_artifact_history(relation_bytes, artifact)
            async with factory() as session:
                await session.execute(
                    text(
                        "UPDATE storage_budget_state "
                        "SET relation_bytes = CAST(:rb AS jsonb), updated_at = now() "
                        "WHERE id = 1"
                    ),
                    {"rb": _json_dumps(relation_bytes)},
                )
                await session.commit()

        s2 = await _s2(factory)
        history = s2["artifact_history"]
        summary = s2["artifact_summary"]
        assert len(history) == ARTIFACT_HISTORY_KEEP
        assert summary["pruned_count"] == 60 - ARTIFACT_HISTORY_KEEP
        assert sum(summary["by_trigger"].values()) == summary["pruned_count"]
        assert history[-1]["decision"] is None  # pending slot preserved
        assert history[-1]["generated_at"] == (BASE + timedelta(days=59)).isoformat()

        # Physical bound: the stored JSONB stays within the kept
        # window plus summary slack, far below 60 full records.
        async with factory() as session:
            col_bytes = int(
                (
                    await session.execute(
                        text(
                            "SELECT pg_column_size(relation_bytes) "
                            "FROM storage_budget_state WHERE id = 1"
                        )
                    )
                ).scalar_one()
            )
        assert col_bytes < (ARTIFACT_HISTORY_KEEP + 2) * record_bytes
        assert col_bytes < 60 * record_bytes // 3
    finally:
        await _restore_budget(factory, snap)


async def test_evaluation_and_reconcile_preserve_history(db_engine) -> None:
    """Regression (E-R04): _s2 replacement must not reset history."""
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    try:
        now = datetime.now(UTC)
        _, artifact1 = await evaluate_tombstone_pressure(
            factory, now=now, drift_breach=True
        )
        assert artifact1 is not None
        _, artifact2 = await evaluate_tombstone_pressure(
            factory, now=now + timedelta(minutes=5), drift_breach=True
        )
        assert artifact2 is not None
        history = (await _s2(factory))["artifact_history"]
        assert len(history) == 2
        assert history[0]["generated_at"] == artifact1["generated_at"]
        assert history[1]["generated_at"] == artifact2["generated_at"]

        result = await reconcile_storage_budget(factory, now=now + timedelta(minutes=10))
        history_after = (await _s2(factory))["artifact_history"]
        # Reconcile preserves both records (and appends its own only
        # when its evaluation triggered).
        assert len(history_after) >= 2
        assert history_after[0]["generated_at"] == artifact1["generated_at"]
        assert history_after[1]["generated_at"] == artifact2["generated_at"]
        if result.artifact is not None:
            assert history_after[-1]["generated_at"] == result.artifact["generated_at"]
            assert history_after[-1]["decision"] is None
    finally:
        await _restore_budget(factory, snap)
