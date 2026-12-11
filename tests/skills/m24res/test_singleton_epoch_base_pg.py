"""Final-assembly reconciliation regression (2026-12-11, PG half).

Migration 0037 (epoch manager, renumbered from 0036 at assembly)
must derive its live serving base with the 0036 self-canonical
predicate, not the bare ``is_canonical`` it was authored with:
an eligible clusterless singleton (B-CAND-01 route (b)) is part of
the serving set, so it must be counted by ``skill_live_df`` and
visible in ``match_candidate_job``; a known duplicate loser must
be in neither. The Python mirror (``PgEpochManagerStore.live_df``)
must agree with the SQL derivation byte-for-byte.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from tests.skills.m24res.pg_epoch_store import PgEpochManagerStore
from tests.skills.security.test_sec_pg import (
    H16,
    conn,
    mk_job,
    mk_occ,
    mk_platform,
    mk_source,
    recompute,
    tenant,
)

from jobindex.skills.artifacts.weights import df_vector_hash

pytestmark = pytest.mark.db

SHA = "a" * 64
ALL_SKILLS = frozenset({101, 102, 103, 104})


@pytest.fixture(scope="module")
def seeded(pg_dsn):
    async def setup() -> None:
        c = await conn(pg_dsn)
        await mk_platform(c, "p1")
        await c.execute(
            "INSERT INTO skill_dictionary_version(dict_version,status,"
            "normalization_version,build_manifest_sha256,artifact_sha256,"
            "id_registry_sha256,artifact_format_version,skill_count,alias_count,"
            "mapping_count,pending_alias_count,gate_q1_count,gate_q6_count)"
            " VALUES(11,'building',1,$1,$1,$1,1,5,0,0,0,0,0)"
            " ON CONFLICT (dict_version) DO NOTHING", SHA)
        for sid in (101, 102, 103, 104):
            await c.execute(
                "INSERT INTO skill_id_registry(skill_id,introduced_in,retired_in)"
                " VALUES($1,11,NULL) ON CONFLICT (skill_id) DO NOTHING", sid)
        await c.execute(
            "UPDATE skill_dictionary_version SET status='active', activated_at=now()"
            " WHERE dict_version=11 AND status='building'")
        await c.close()

    asyncio.run(setup())
    return pg_dsn


async def _sql_live_df(c) -> tuple[str, int]:
    row = await c.fetchrow("SELECT * FROM skill_live_df(11)")
    return bytes(row["df_vector_hash"]).hex(), int(row["eligible_job_count"])


async def _in_candidate_view(c, job_id) -> bool:
    return bool(await c.fetchval(
        "SELECT count(*) FROM match_candidate_job WHERE id=$1", job_id))


async def test_singleton_in_epoch_base_and_candidate_view(seeded) -> None:
    c = await conn(seeded)
    try:
        t = tenant()
        sid = await mk_source(c, t)
        # Canonical baseline job.
        canon = await mk_job(c, sid, occs=[(sid, [101, 102])])
        await recompute(c, canon)
        # Clusterless singleton: is_canonical=false, no cluster, no
        # merge evidence (the candidate dedup partition shape).
        single = uuid.uuid4()
        async with c.transaction():
            await c.execute(
                "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
                "company_normalized,content_hash,description_hash,status,is_canonical)"
                " VALUES($1,$2,$3,'T','C','c',$4,$5,'open',false)",
                single, sid, str(single)[:8], b"\x01" * 8, H16)
            await mk_occ(c, single, sid, [102, 103])
        # eligible=True: the 0036 definer clamp accepts the singleton.
        await recompute(c, single, eligible=True)
        state = await c.fetchrow(
            "SELECT skill_match_eligible, skill_provenance_state FROM job WHERE id=$1",
            single)
        assert state["skill_match_eligible"] is True, dict(state)
        assert state["skill_provenance_state"] == "current", dict(state)

        assert await _in_candidate_view(c, single)
        assert await _in_candidate_view(c, canon)

        sql_hash, sql_n = await _sql_live_df(c)
        st = PgEpochManagerStore(seeded)
        df, n = await asyncio.to_thread(st.live_df, 11)
        assert n == sql_n
        full = {s: df.get(s, 0) for s in sorted(ALL_SKILLS)}
        assert df_vector_hash(full) == sql_hash
        # The singleton contributes: skill 103 df >= 1 and N >= 2.
        assert df.get(103, 0) >= 1
        assert sql_n >= 2

        # Known duplicate loser (cluster + merge evidence): never in
        # the candidate view, never counted.
        cluster = uuid.uuid4()
        async with c.transaction():
            await c.execute(
                "INSERT INTO job_cluster(id,canonical_job_id,dedup_version)"
                " VALUES($1,$2,'assembly-test')", cluster, canon)
            await c.execute("UPDATE job SET cluster_id=$1 WHERE id=$2", cluster, canon)
        loser = uuid.uuid4()
        async with c.transaction():
            await c.execute(
                "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
                "company_normalized,content_hash,description_hash,status,is_canonical,"
                "cluster_id,merged_into_job_id)"
                " VALUES($1,$2,$3,'T','C','c',$4,$5,'open',false,$6,$7)",
                loser, sid, str(loser)[:8], b"\x01" * 8, H16, cluster, canon)
            await mk_occ(c, loser, sid, [104])
        await recompute(c, loser, eligible=True)
        lstate = await c.fetchrow(
            "SELECT skill_match_eligible FROM job WHERE id=$1", loser)
        assert lstate["skill_match_eligible"] is False
        assert not await _in_candidate_view(c, loser)
        _, sql_n2 = await _sql_live_df(c)
        assert sql_n2 == sql_n
    finally:
        await c.close()
