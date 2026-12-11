"""PgEpochManagerStore: EpochManagerStore over disposable PG.

All writes go through the migration-0036 definer functions as
``skill_worker`` (the worker holds no UPDATE grant on
``skill_weights_epoch``); reads use the worker's SELECT grants. Sync
facade over asyncpg (one short-lived connection per call), mirroring
``tests/skills/s11_m24/pgstore.py``.
"""

from __future__ import annotations

import asyncio

import asyncpg

from jobindex.skills.artifacts.epoch_manager import (
    EpochExists,
    EpochPublishDrift,
    PermissionRow,
)
from jobindex.skills.artifacts.transitions import StagedEpoch


def esc(platform: str, tenant: str) -> str:
    return platform.replace("%", "%25").replace("-", "%2D") + "-" + tenant


class PgEpochManagerStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def _run(self, coro_fn):
        async def main():
            from tests.skills.security.test_sec_pg import dsn_with_user

            conn = await asyncpg.connect(dsn_with_user(self._dsn, "skill_worker"))
            try:
                return await coro_fn(conn)
            finally:
                await conn.close()

        return asyncio.run(main())

    def suspect_epochs(self, dict_version: int) -> tuple[int, ...]:
        async def q(conn):
            rows = await conn.fetch(
                "SELECT weights_epoch FROM skill_weights_epoch"
                " WHERE dict_version=$1 AND status='suspect' AND dropped_at IS NULL"
                " ORDER BY weights_epoch", dict_version)
            return tuple(int(r["weights_epoch"]) for r in rows)

        return self._run(q)

    def resolve_suspect(self, dict_version: int, weights_epoch: int) -> str:
        async def q(conn):
            return str(await conn.fetchval(
                "SELECT skill_epoch_resolve_suspect($1,$2)",
                dict_version, weights_epoch))

        return self._run(q)

    def servable_current(self, dict_version: int) -> int | None:
        async def q(conn):
            value = await conn.fetchval(
                "SELECT weights_epoch FROM skill_weights_epoch"
                " WHERE dict_version=$1 AND status='current' AND dropped_at IS NULL",
                dict_version)
            return int(value) if value is not None else None

        return self._run(q)

    def live_df(self, dict_version: int) -> tuple[dict[int, int], int]:
        async def q(conn):
            rows = await conn.fetch(
                "SELECT skill_ids FROM job"
                " WHERE skill_provenance_state='current' AND skill_match_eligible"
                " AND status='open' AND (is_canonical OR (cluster_id IS NULL"
                " AND merged_into_job_id IS NULL)) AND skill_dict_version=$1",
                dict_version)
            df: dict[int, int] = {}
            for row in rows:
                for sid in row["skill_ids"] or []:
                    df[int(sid)] = df.get(int(sid), 0) + 1
            return df, len(rows)

        return self._run(q)

    def all_skill_ids(self, dict_version: int) -> frozenset[int]:
        async def q(conn):
            rows = await conn.fetch(
                "SELECT skill_id FROM skill_id_registry"
                " WHERE introduced_in<=$1 AND (retired_in IS NULL OR retired_in>$1)",
                dict_version)
            return frozenset(int(r["skill_id"]) for r in rows)

        return self._run(q)

    def permission_rows(self, dict_version: int) -> tuple[PermissionRow, ...]:
        async def q(conn):
            sources = await conn.fetch(
                "SELECT platform_key, tenant_key, skill_permission_basis FROM source")
            out: list[PermissionRow] = []
            for src in sources:
                key = esc(src["platform_key"], src["tenant_key"])
                skill_decision = await conn.fetchval(
                    "SELECT decision FROM skill_approval_record WHERE source_key=$1"
                    " ORDER BY recorded_seq DESC LIMIT 1", key)
                # Publication fold mirror (0035 skill_source_publication_approved):
                # latest (decided_at, recorded_at) group exists, all approve.
                pub_approved = bool(await conn.fetchval(
                    "WITH latest_group AS ("
                    " SELECT decided_at, recorded_at FROM publication_approval_record"
                    "  WHERE source_key=$1 ORDER BY decided_at DESC, recorded_at DESC"
                    "  LIMIT 1)"
                    " SELECT EXISTS (SELECT 1 FROM latest_group)"
                    "  AND NOT EXISTS (SELECT 1 FROM publication_approval_record r,"
                    "   latest_group g WHERE r.source_key=$1"
                    "   AND r.decided_at=g.decided_at AND r.recorded_at=g.recorded_at"
                    "   AND r.decision<>'approve')", key))
                out.append(PermissionRow(
                    source_key=key,
                    skill_decision=str(skill_decision or "none"),
                    publication_approved=pub_approved,
                    basis=str(src["skill_permission_basis"]),
                ))
            return tuple(out)

        return self._run(q)

    def next_epoch(self, dict_version: int) -> int:
        async def q(conn):
            value = await conn.fetchval(
                "SELECT coalesce(max(weights_epoch),0)+1 FROM skill_weights_epoch"
                " WHERE dict_version=$1", dict_version)
            return int(value)

        return self._run(q)

    def publish_fresh(self, dict_version: int, staged: StagedEpoch) -> int:
        artifact = staged.artifact

        async def q(conn):
            return int(await conn.fetchval(
                "SELECT skill_epoch_publish_fresh($1,$2,$3,$4,$5,$6,$7,$8)",
                dict_version, artifact.weights_epoch, artifact.sha256(),
                bytes.fromhex(artifact.df_vector_hash),
                bytes.fromhex(staged.input_fingerprint_hex),
                bytes.fromhex(staged.permission_fingerprint_hex),
                staged.trigger_kind, staged.trigger_ref))

        try:
            return self._run(q)
        except asyncpg.PostgresError as exc:
            message = str(exc)
            if "df drift" in message:
                raise EpochPublishDrift(message) from exc
            if "already exists" in message:
                raise EpochExists(message) from exc
            raise
