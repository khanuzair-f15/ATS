"""PgPointerStore: A's PointerStore protocol over disposable PG.

Implements ``jobindex.skills.artifacts.transitions.PointerStore``
against A's spec schema (s11/design/s11_schema.sql). Flips execute
as ONE transaction; guard-trigger rejections surface as
TransitionError. Also exposes the epoch-registry reads the M22
cursor servability check and the 2-epoch retention proofs need.

Sync facade over asyncpg (one short-lived connection per call) so
A's synchronous transition functions drive it directly.
"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import asyncpg

from jobindex.skills.artifacts.loader import EpochPointer, VersionPointer
from jobindex.skills.artifacts.transitions import (
    EpochRecord,
    StagedEpoch,
    StagedVersion,
    TransitionError,
)

RETENTION_EPOCHS = 2  # Uzair Decision 2 (2026-12-09): exactly 2 epochs retained


class PgPointerStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def _run(self, coro_fn):
        async def main():
            conn = await asyncpg.connect(self._dsn)
            try:
                return await coro_fn(conn)
            finally:
                await conn.close()

        return asyncio.run(main())

    # -- PointerStore protocol -------------------------------------
    # F-S11-2 (A4): pointer reads carry the PG-pinned counts/gates so
    # the loader/gate cross-check them against recomputation at load
    # and flip verification refuses dishonest/drifted staged rows.
    _VERSION_POINTER_COLS = (
        "dict_version, artifact_sha256, id_registry_sha256,"
        " skill_count, alias_count, mapping_count, pending_alias_count,"
        " gate_q1_count, gate_q6_count"
    )

    def current_version(self) -> VersionPointer | None:
        async def q(conn):
            row = await conn.fetchrow(
                f"SELECT {self._VERSION_POINTER_COLS}"  # noqa: S608 - fixed column constant
                " FROM skill_dictionary_version WHERE status='active'")
            return VersionPointer(**dict(row)) if row else None

        return self._run(q)

    def version_pointer(self, dict_version: int) -> VersionPointer | None:
        async def q(conn):
            row = await conn.fetchrow(
                f"SELECT {self._VERSION_POINTER_COLS}"  # noqa: S608 - fixed column constant
                " FROM skill_dictionary_version WHERE dict_version=$1", dict_version)
            if row is None or row["artifact_sha256"] is None:
                return None
            return VersionPointer(**dict(row))

        return self._run(q)

    def stage_version(self, staged: StagedVersion) -> None:
        m = staged.manifest

        async def q(conn):
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO skill_dictionary_version (dict_version, status,"
                    " normalization_version, esco_version, onet_version,"
                    " build_manifest_sha256, artifact_sha256, id_registry_sha256,"
                    " artifact_format_version, skill_count, alias_count, mapping_count,"
                    " pending_alias_count, gate_q1_count, gate_q6_count, licence_refs)"
                    " VALUES ($1,'building',$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)",
                    m.dict_version, m.normalization_version, m.esco_version, m.onet_version,
                    staged.build_manifest_sha256, m.artifact_sha256, m.id_registry_sha256,
                    m.format_version, m.counts.skills, m.counts.aliases, m.counts.mappings,
                    m.counts.pending_aliases, m.gates.q1_segregated_resolved,
                    m.gates.q6_ambiguous_forms, list(m.licence_refs))
                await conn.executemany(
                    "INSERT INTO skill_id_registry (skill_id, introduced_in, retired_in,"
                    " merged_into_skill_id) VALUES ($1,$2,$3,$4)",
                    list(staged.new_skill_ids))

        try:
            self._run(q)
        except asyncpg.PostgresError as exc:
            raise TransitionError(f"stage_version rejected: {exc}") from exc

    def flip_version(self, dict_version: int) -> None:
        async def q(conn):
            async with conn.transaction():
                await conn.execute(
                    "UPDATE skill_dictionary_version SET status='superseded',"
                    " superseded_at=now() WHERE status='active'")
                updated = await conn.execute(
                    "UPDATE skill_dictionary_version SET status='active',"
                    " activated_at=now(), superseded_at=NULL"
                    " WHERE dict_version=$1 AND status IN ('building','superseded')",
                    dict_version)
                if updated != "UPDATE 1":
                    raise TransitionError(f"flip to v{dict_version}: {updated}")

        try:
            self._run(q)
        except asyncpg.PostgresError as exc:
            raise TransitionError(f"flip_version rejected by guard: {exc}") from exc

    def version_status(self, dict_version: int) -> str | None:
        return self._run(lambda conn: conn.fetchval(
            "SELECT status FROM skill_dictionary_version WHERE dict_version=$1", dict_version))

    def current_epoch(self, dict_version: int) -> EpochPointer | None:
        async def q(conn):
            row = await conn.fetchrow(
                "SELECT weights_epoch, weights_artifact_sha256, df_vector_hash, status,"
                " dropped_at, retired_at, superseded_at FROM skill_weights_epoch"
                " WHERE dict_version=$1 AND status='current'", dict_version)
            return _pointer(dict_version, row) if row else None

        return self._run(q)

    def stage_epoch(self, staged: StagedEpoch) -> None:
        a = staged.artifact

        async def q(conn):
            await conn.execute(
                "INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,"
                " formula_version, input_fingerprint, permission_fingerprint,"
                " df_vector_hash, eligible_job_count, weights_artifact_sha256,"
                " weights_format_version, trigger_kind, trigger_ref)"
                " VALUES ($1,$2,'building',$3,$4,$5,$6,$7,$8,$9,$10,$11)",
                a.dict_version, a.weights_epoch, a.formula_version,
                bytes.fromhex(staged.input_fingerprint_hex),
                bytes.fromhex(staged.permission_fingerprint_hex),
                bytes.fromhex(a.df_vector_hash), a.eligible_job_count,
                a.sha256(), a.format_version, staged.trigger_kind, staged.trigger_ref)

        try:
            self._run(q)
        except asyncpg.PostgresError as exc:
            raise TransitionError(f"stage_epoch rejected: {exc}") from exc

    def flip_epoch(self, dict_version: int, weights_epoch: int) -> None:
        async def q(conn):
            async with conn.transaction():
                await conn.execute(
                    "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now()"
                    " WHERE dict_version=$1 AND status='current'", dict_version)
                updated = await conn.execute(
                    "UPDATE skill_weights_epoch SET status='current', superseded_at=NULL"
                    " WHERE dict_version=$1 AND weights_epoch=$2"
                    " AND status IN ('building','superseded')",
                    dict_version, weights_epoch)
                if updated != "UPDATE 1":
                    raise TransitionError(f"epoch flip ({dict_version},{weights_epoch}): {updated}")

        try:
            self._run(q)
        except asyncpg.PostgresError as exc:
            raise TransitionError(f"flip_epoch rejected: {exc}") from exc

    def epoch_status(self, dict_version: int, weights_epoch: int) -> str | None:
        return self._run(lambda conn: conn.fetchval(
            "SELECT status FROM skill_weights_epoch WHERE dict_version=$1 AND weights_epoch=$2",
            dict_version, weights_epoch))

    # -- registry reads for M22 / retention proofs ------------------
    def epoch_pointer(self, dict_version: int, weights_epoch: int) -> EpochPointer | None:
        async def q(conn):
            row = await conn.fetchrow(
                "SELECT weights_epoch, weights_artifact_sha256, df_vector_hash, status,"
                " dropped_at, retired_at, superseded_at FROM skill_weights_epoch"
                " WHERE dict_version=$1 AND weights_epoch=$2", dict_version, weights_epoch)
            if row is None or row["weights_artifact_sha256"] is None:
                return None
            return _pointer(dict_version, row)

        return self._run(q)

    def epoch_records(self, dict_version: int) -> tuple[EpochRecord, ...]:
        """All epoch rows for the STOP-2 publish guard, read fresh (STOP-1).

        ``superseded_seq`` ranks superseded rows by ``superseded_at``
        (epoch number breaks ties), mirroring the PG predecessor pick.
        """
        async def q(conn):
            return await conn.fetch(
                "SELECT weights_epoch, status, pre_suspect_status,"
                " dropped_at IS NOT NULL AS dropped, superseded_at"
                " FROM skill_weights_epoch WHERE dict_version=$1"
                " ORDER BY weights_epoch", dict_version)

        rows = self._run(q)
        superseded = sorted(
            (r for r in rows if r["superseded_at"] is not None),
            key=lambda r: (r["superseded_at"], r["weights_epoch"]))
        seq = {r["weights_epoch"]: i + 1 for i, r in enumerate(superseded)}
        return tuple(
            EpochRecord(
                weights_epoch=r["weights_epoch"],
                status=r["status"],
                dropped=r["dropped"],
                pre_suspect_status=r["pre_suspect_status"],
                superseded_seq=seq.get(r["weights_epoch"], 0),
            )
            for r in rows
        )

    def epoch_dropped(self, dict_version: int, weights_epoch: int) -> bool:
        return bool(self._run(lambda conn: conn.fetchval(
            "SELECT dropped_at IS NOT NULL FROM skill_weights_epoch"
            " WHERE dict_version=$1 AND weights_epoch=$2", dict_version, weights_epoch)))

    def retained_epochs(self, dict_version: int) -> tuple[int, ...]:
        async def q(conn):
            rows = await conn.fetch(
                "SELECT weights_epoch FROM skill_weights_epoch WHERE dict_version=$1"
                " AND dropped_at IS NULL AND status IN ('current','superseded','suspect')"
                " ORDER BY weights_epoch", dict_version)
            return tuple(r["weights_epoch"] for r in rows)

        return self._run(q)

    def epoch_state(self, dict_version: int, weights_epoch: int) -> str:
        """M22 cursor epoch_state via A's PG function (the authority)."""
        return self._run(lambda conn: conn.fetchval(
            "SELECT skill_epoch_cursor_state($1, $2)", dict_version, weights_epoch))

    def epoch_state_at(self, dict_version: int, weights_epoch: int, when) -> str:
        return self._run(lambda conn: conn.fetchval(
            "SELECT skill_epoch_cursor_state($1, $2, $3)", dict_version, weights_epoch, when))

    def drop_epoch(self, dict_version: int, weights_epoch: int, bundle_dir: Path) -> None:
        """Manual retention drop: dropped_at + retired_at + artefact removal."""
        self._run(lambda conn: conn.execute(
            "UPDATE skill_weights_epoch SET dropped_at=now(), retired_at=now()"
            " WHERE dict_version=$1 AND weights_epoch=$2 AND dropped_at IS NULL",
            dict_version, weights_epoch))
        (bundle_dir / "weights" / f"weights_v{dict_version}_e{weights_epoch}.json").unlink(
            missing_ok=True)

    def sync_bundle_drops(self, dict_version: int, bundle_dir: Path) -> list[int]:
        """Remove artefact files for PG-dropped epochs (next-deploy removal).

        Returns epochs whose files were removed by this sync.
        """
        async def q(conn):
            rows = await conn.fetch(
                "SELECT weights_epoch FROM skill_weights_epoch WHERE dict_version=$1"
                " AND dropped_at IS NOT NULL ORDER BY weights_epoch", dict_version)
            return [r["weights_epoch"] for r in rows]

        removed = []
        for epoch in self._run(q):
            path = bundle_dir / "weights" / f"weights_v{dict_version}_e{epoch}.json"
            if path.exists():
                path.unlink()
                removed.append(epoch)
        return removed

    def raw(self, sql: str, *args):
        return self._run(lambda conn: conn.fetchval(sql, *args))

    def execute(self, sql: str, *args) -> str:
        return self._run(lambda conn: conn.execute(sql, *args))


def _pointer(dict_version: int, row) -> EpochPointer:
    return EpochPointer(
        dict_version=dict_version,
        weights_epoch=row["weights_epoch"],
        weights_artifact_sha256=row["weights_artifact_sha256"],
        df_vector_hash=bytes(row["df_vector_hash"]).hex(),
        status=row["status"],
        dropped=row["dropped_at"] is not None,
        retired=row["retired_at"] is not None,
        superseded_at=row["superseded_at"],
    )


def fingerprint(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()
