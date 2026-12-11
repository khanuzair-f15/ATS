"""M24 residual item (1), PG half: automated suspect resolution.

End-to-end on the migrated schema (0033+0034+0035+0036): revocation
suspect-marks atomically (0035), then ``resolve_suspects`` — worker
role, definer functions only, no manual UPDATEs — clears on proof or
condemns and publishes a fresh epoch over the post-revoke df. The
manual clearing the harnesses used (checkpoint section 32) is not
used anywhere in this file.
"""

from __future__ import annotations

import asyncio
import threading

import pytest
from tests.skills.m24res.pg_epoch_store import PgEpochManagerStore
from tests.skills.security.test_sec_pg import (
    approval,
    conn,
    epoch_state,
    in_view,
    mk_job,
    mk_platform,
    mk_source,
    recompute,
    tenant,
)

from jobindex.skills.artifacts.epoch_manager import resolve_suspects
from jobindex.skills.artifacts.weights import derive_weights_artifact, df_vector_hash
from jobindex.skills.matching import idf

pytestmark = pytest.mark.db

FP32 = b"\x00" * 32
SHA = "a" * 64
ALL_SKILLS = frozenset({101, 102, 103, 104})


@pytest.fixture(scope="module")
def seeded(pg_dsn):
    async def setup() -> None:
        c = await conn(pg_dsn)
        await mk_platform(c, "p1")
        for v in (11, 12):
            await c.execute(
                "INSERT INTO skill_dictionary_version(dict_version,status,"
                "normalization_version,build_manifest_sha256,artifact_sha256,"
                "id_registry_sha256,artifact_format_version,skill_count,alias_count,"
                "mapping_count,pending_alias_count,gate_q1_count,gate_q6_count)"
                " VALUES($1,'building',1,$2,$2,$2,1,5,0,0,0,0,0)"
                " ON CONFLICT (dict_version) DO NOTHING", v, SHA)
        for sid, intro, retired in ((101, 11, None), (102, 11, None), (103, 11, None),
                                    (104, 11, 12), (105, 12, None)):
            await c.execute(
                "INSERT INTO skill_id_registry(skill_id,introduced_in,retired_in)"
                " VALUES($1,$2,$3) ON CONFLICT (skill_id) DO NOTHING", sid, intro, retired)
        await c.execute(
            "UPDATE skill_dictionary_version SET status='active', activated_at=now()"
            " WHERE dict_version=11 AND status='building'")
        for role in ("search_reader", "skill_worker"):
            await c.execute(f"ALTER ROLE {role} LOGIN")
        await c.close()

    asyncio.run(setup())
    return pg_dsn


def store(pg_dsn: str) -> PgEpochManagerStore:
    return PgEpochManagerStore(pg_dsn)


async def live_df(owner) -> tuple[dict[int, int], int]:
    rows = await owner.fetch("SELECT skill_ids FROM match_eligible_job")
    df: dict[int, int] = {}
    for row in rows:
        for sid in row["skill_ids"] or []:
            df[int(sid)] = df.get(int(sid), 0) + 1
    return df, len(rows)


async def publish_over_live(owner, pg_dsn: str) -> int:
    """Ensure a current epoch over the current live df.

    Runs the automated resolver first (it resolves any suspect
    epochs left by earlier tests/battery runs and publishes when
    needed), then publishes only if the current epoch's df differs
    from the live df.
    """
    st = store(pg_dsn)
    await asyncio.to_thread(resolve_suspects, st, 11, trigger_ref="m24res-setup")
    df0, n0 = await live_df(owner)
    current = await asyncio.to_thread(st.servable_current, 11)
    if current is not None and n0 >= 1:
        row = await epoch_row(owner, current)
        full0 = {sid: df0.get(sid, 0) for sid in sorted(ALL_SKILLS)}
        if bytes(row["df_vector_hash"]).hex() == df_vector_hash(full0) \
                and int(row["eligible_job_count"]) == n0:
            return current
    df, n = await live_df(owner)
    assert n >= 1
    epoch = await asyncio.to_thread(st.next_epoch, 11)
    artifact = derive_weights_artifact(
        df, ALL_SKILLS, dict_version=11, weights_epoch=epoch, eligible_job_count=n)
    from jobindex.skills.artifacts.epoch_manager import (
        input_fingerprint,
        permission_fingerprint,
    )
    from jobindex.skills.artifacts.transitions import StagedEpoch

    staged = StagedEpoch(
        artifact=artifact,
        input_fingerprint_hex=input_fingerprint(
            dict_version=11, df_vector_hash_hex=artifact.df_vector_hash,
            eligible_job_count=n),
        permission_fingerprint_hex=permission_fingerprint(
            await asyncio.to_thread(st.permission_rows, 11)),
        trigger_kind="freshness_refresh", trigger_ref="m24res-setup")
    return await asyncio.to_thread(st.publish_fresh, 11, staged)


async def epoch_row(owner, epoch: int):
    return await owner.fetchrow(
        "SELECT status, pre_suspect_status, dropped_at, unsafe_reason,"
        " df_vector_hash, eligible_job_count FROM skill_weights_epoch"
        " WHERE dict_version=11 AND weights_epoch=$1", epoch)


async def test_live_df_sql_matches_python(seeded) -> None:
    owner = await conn(seeded)
    t = tenant()
    src = await mk_source(owner, t + "ldf")
    j1 = await mk_job(owner, src, [(src, [101, 102])])
    j2 = await mk_job(owner, src, [(src, [101])])
    w = await conn(seeded, "skill_worker")
    assert await recompute(w, j1) == 1 and await recompute(w, j2) == 1
    df, n = await live_df(owner)
    full = {sid: df.get(sid, 0) for sid in sorted(ALL_SKILLS)}
    row = await owner.fetchrow("SELECT * FROM skill_live_df(11)")
    assert bytes(row["df_vector_hash"]).hex() == df_vector_hash(full)
    assert int(row["eligible_job_count"]) == n
    await w.close()
    await owner.close()


async def test_revoke_then_automated_resolution_publishes_fresh(seeded) -> None:
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src_p = await mk_source(owner, t + "p")
    src_q = await mk_source(owner, t + "q")
    j_p = await mk_job(owner, src_p, [(src_p, [101, 102])])
    j_q = await mk_job(owner, src_q, [(src_q, [101])])
    assert await recompute(w, j_p) == 1 and await recompute(w, j_q) == 1
    epoch_e = await publish_over_live(owner, seeded)
    assert await epoch_state(owner, epoch_e) == "current"
    df_with, n_with = await live_df(owner)
    weights_with = idf.weights_for(
        {sid: df_with.get(sid, 0) for sid in ALL_SKILLS}, n_with)

    # Revoke P: 0045 suspect-marks epoch_e in the revoking transaction.
    await approval(owner, "skill_approval_record", "p1", t + "p", "revoke")
    assert await epoch_state(owner, epoch_e) == "suspect"
    assert not await in_view(owner, j_p)

    # Automated resolution: worker role + definer only, no manual UPDATE.
    report = await asyncio.to_thread(
        resolve_suspects, store(seeded), 11, trigger_ref="m24res-test")
    assert (epoch_e, "condemned_unsafe") in report.resolutions
    assert report.published_epoch is not None and report.published_epoch > epoch_e
    row_e = await epoch_row(owner, epoch_e)
    assert row_e["status"] == "unsafe" and row_e["dropped_at"] is not None
    assert row_e["unsafe_reason"] == "m22_4_2_df_mismatch"
    assert await epoch_state(owner, epoch_e) == "unsafe"
    fresh = report.published_epoch
    assert await epoch_state(owner, fresh) == "current"

    # Fresh epoch df == post-revoke live df == absent world exactly.
    df_without, n_without = await live_df(owner)
    row_f = await epoch_row(owner, fresh)
    full = {sid: df_without.get(sid, 0) for sid in sorted(ALL_SKILLS)}
    assert bytes(row_f["df_vector_hash"]).hex() == df_vector_hash(full)
    assert int(row_f["eligible_job_count"]) == n_without
    weights_without = idf.weights_for(full, n_without)
    served = idf.score(weights_without[101],
                       weights_without[101] + idf.weight_of(weights_without, 102, n_without), 1)
    tainted = idf.score(weights_with[101],
                        weights_with[101] + idf.weight_of(weights_with, 102, n_with), 1)
    assert served != tainted  # revoked evidence no longer moves scores

    # Idempotent: a second run changes nothing.
    again = await asyncio.to_thread(resolve_suspects, store(seeded), 11)
    assert again.resolutions == () and again.published_epoch is None
    await w.close()
    await owner.close()


async def test_revoke_without_df_change_clears(seeded) -> None:
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t + "c")
    j = await mk_job(owner, src, [(src, [103])])
    assert await recompute(w, j) == 1
    epoch_e = await publish_over_live(owner, seeded)
    # Revoke an approved source with NO eligible jobs: 0035 still
    # suspect-marks (any revoke-direction commit), but the serving
    # df is unchanged, so the section 4.2 proof clears the epoch.
    await mk_source(owner, t + "idle")
    await approval(owner, "skill_approval_record", "p1", t + "idle", "revoke")
    assert await epoch_state(owner, epoch_e) == "suspect"
    report = await asyncio.to_thread(resolve_suspects, store(seeded), 11)
    assert (epoch_e, "cleared_current") in report.resolutions
    assert report.published_epoch is None
    assert await epoch_state(owner, epoch_e) == "current"
    row = await epoch_row(owner, epoch_e)
    assert row["pre_suspect_status"] is None and row["dropped_at"] is None
    assert await in_view(owner, j)
    await w.close()
    await owner.close()


async def test_worker_cannot_bypass_definer(seeded) -> None:
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    # Direct epoch UPDATE: no grant (definer is the only write path).
    with pytest.raises(Exception) as exc:
        await w.execute(
            "UPDATE skill_weights_epoch SET status='current' WHERE dict_version=11")
    assert "permission denied" in str(exc.value).lower()
    # Live-df derivation is internal: no EXECUTE grant for the worker.
    with pytest.raises(Exception) as exc:
        await w.fetchval("SELECT df_vector_hash FROM skill_live_df(11)")
    assert "permission denied" in str(exc.value).lower()
    # Publish with a forged df hash: definer re-derivation refuses.
    st = store(seeded)
    df, n = await live_df(owner)
    artifact = derive_weights_artifact(
        df, ALL_SKILLS, dict_version=11,
        weights_epoch=await asyncio.to_thread(st.next_epoch, 11),
        eligible_job_count=n)
    from jobindex.skills.artifacts.epoch_manager import (
        EpochPublishDrift,
        input_fingerprint,
        permission_fingerprint,
    )
    from jobindex.skills.artifacts.transitions import StagedEpoch

    forged = StagedEpoch(
        artifact=artifact,
        input_fingerprint_hex=input_fingerprint(
            dict_version=11, df_vector_hash_hex=artifact.df_vector_hash,
            eligible_job_count=n),
        permission_fingerprint_hex=permission_fingerprint(
            await asyncio.to_thread(st.permission_rows, 11)),
        trigger_kind="freshness_refresh", trigger_ref="forged")
    import dataclasses

    forged = dataclasses.replace(
        forged, artifact=dataclasses.replace(artifact, df_vector_hash="f" * 64))
    with pytest.raises(EpochPublishDrift):
        await asyncio.to_thread(st.publish_fresh, 11, forged)
    # Resolution of a non-suspect epoch is an idempotent no-op;
    # an unknown epoch fails loud.
    current = await asyncio.to_thread(st.servable_current, 11)
    assert current is not None
    assert await asyncio.to_thread(st.resolve_suspect, 11, current) == "not_suspect"
    with pytest.raises(Exception, match="not found"):
        await asyncio.to_thread(st.resolve_suspect, 11, 999999)
    await w.close()
    await owner.close()


async def test_stop2_guard_satisfied_by_resolution_not_manual_clearing(seeded) -> None:
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t + "s2")
    j = await mk_job(owner, src, [(src, [101])])
    assert await recompute(w, j) == 1
    epoch_1 = await publish_over_live(owner, seeded)
    # Change the live df so the second publish is a genuinely new epoch
    # (an unchanged df would idempotently return epoch_1).
    j2 = await mk_job(owner, src, [(src, [102])])
    assert await recompute(w, j2) == 1
    epoch_2 = await publish_over_live(owner, seeded)  # epoch_1 -> superseded
    assert epoch_2 > epoch_1
    # Revoke: BOTH current (epoch_2) and servable predecessor (epoch_1)
    # become suspect in the revoking transaction.
    await approval(owner, "skill_approval_record", "p1", t + "s2", "revoke")
    assert await epoch_state(owner, epoch_2) == "suspect"
    assert await epoch_state(owner, epoch_1) == "suspect"
    # A direct publish now is refused by the STOP-2 guard (>2
    # retained): stage an artefact over the live df and call the
    # definer publish without resolving suspects first.
    st = store(seeded)
    df_now, n_now = await live_df(owner)
    from jobindex.skills.artifacts.epoch_manager import (
        input_fingerprint,
        permission_fingerprint,
    )
    from jobindex.skills.artifacts.transitions import StagedEpoch

    artifact = derive_weights_artifact(
        df_now, ALL_SKILLS, dict_version=11,
        weights_epoch=await asyncio.to_thread(st.next_epoch, 11),
        eligible_job_count=n_now)
    staged = StagedEpoch(
        artifact=artifact,
        input_fingerprint_hex=input_fingerprint(
            dict_version=11, df_vector_hash_hex=artifact.df_vector_hash,
            eligible_job_count=n_now),
        permission_fingerprint_hex=permission_fingerprint(
            await asyncio.to_thread(st.permission_rows, 11)),
        trigger_kind="skill_revoke", trigger_ref="stop2-direct")
    with pytest.raises(Exception) as exc:
        await asyncio.to_thread(st.publish_fresh, 11, staged)
    assert "publish blocked" in str(exc.value)
    # The automated resolver resolves both suspects first, then the
    # fresh publish lands — no manual clearing UPDATE anywhere.
    report = await asyncio.to_thread(resolve_suspects, store(seeded), 11)
    outcomes = dict(report.resolutions)
    assert outcomes[epoch_1] == "condemned_unsafe"
    assert outcomes[epoch_2] == "condemned_unsafe"
    assert report.published_epoch is not None
    assert await epoch_state(owner, report.published_epoch) == "current"
    retained = await owner.fetch(
        "SELECT weights_epoch FROM skill_weights_epoch"
        " WHERE dict_version=11 AND dropped_at IS NULL AND status<>'building'")
    assert len(retained) <= 2
    await w.close()
    await owner.close()


async def test_concurrent_resolvers_converge_single_current(seeded) -> None:
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t + "cc")
    j = await mk_job(owner, src, [(src, [102])])
    assert await recompute(w, j) == 1
    epoch_e = await publish_over_live(owner, seeded)
    await approval(owner, "skill_approval_record", "p1", t + "cc", "revoke")
    assert await epoch_state(owner, epoch_e) == "suspect"

    reports: list[object] = []
    errors: list[BaseException] = []

    def run() -> None:
        try:
            reports.append(resolve_suspects(store(seeded), 11))
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert not errors, errors
    currents = await owner.fetch(
        "SELECT weights_epoch, df_vector_hash, eligible_job_count"
        " FROM skill_weights_epoch WHERE dict_version=11 AND status='current'")
    assert len(currents) == 1
    df, n = await live_df(owner)
    full = {sid: df.get(sid, 0) for sid in sorted(ALL_SKILLS)}
    assert bytes(currents[0]["df_vector_hash"]).hex() == df_vector_hash(full)
    assert int(currents[0]["eligible_job_count"]) == n
    suspects = await owner.fetchval(
        "SELECT count(*) FROM skill_weights_epoch"
        " WHERE dict_version=11 AND status='suspect'")
    assert suspects == 0
    await w.close()
    await owner.close()
