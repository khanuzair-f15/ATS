"""M24 residual item (4): definer re-verification extension.

The sec battery (tests/skills/security/test_sec_pg.py, 21/21 at the
merged tree) already covers the RM-C-SEC-18 definer hardening basics
and the RM-C-MERGE-02 16-byte hash pin + cluster-member derivation.
This file extends the derivation cases MERGE-02 aligned but the
battery does not pin: the two-key fold edges (publication ambiguity,
skill-fold ordering), the per-occurrence eligibility gates
(apply_urls, liveness, extraction state, dictionary pin, hash-prefix
half), and cluster scoping (restricted members, cross-cluster
evidence). Every case asserts the definer's re-derivation — a worker
union that disagrees with it is rejected, never written.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from tests.skills.security.test_sec_pg import (
    approval,
    conn,
    in_view,
    job_state,
    mk_job,
    mk_occ,
    mk_platform,
    mk_source,
    recompute,
    tenant,
)

pytestmark = pytest.mark.db

SHA = "a" * 64
H16 = bytes(range(16))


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
        # Epoch 1 seeded building (derivation tests need no servable
        # epoch; earlier files may have condemned/dropped epoch 1 —
        # dropped_at is set-once, so never resurrect it here).
        await c.execute(
            "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,"
            "input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,"
            "trigger_kind,weights_artifact_sha256,weights_format_version)"
            " VALUES(11,1,'building',$1,$1,$1,0,'freshness_refresh',$2,1)"
            " ON CONFLICT (dict_version,weights_epoch) DO NOTHING",
            b"\x00" * 32, "b" * 64)
        for role in ("search_reader", "skill_worker"):
            await c.execute(f"ALTER ROLE {role} LOGIN")
        await c.close()

    asyncio.run(setup())
    return pg_dsn


async def test_publication_ambiguity_fails_closed(seeded) -> None:
    """Latest publication group containing a non-approve decision is
    not approved (0035 fold mirror): derivation excludes the source
    and a worker union claiming its skills is rejected."""
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t + "amb")
    j = await mk_job(owner, src, [(src, [101])])
    assert await recompute(w, j) == 1 and await in_view(owner, j)
    # Ambiguous latest group: approve + revoke at the same stamps.
    await owner.execute(
        "INSERT INTO publication_approval_record(platform_key,tenant_key,source_key,"
        "decision,decided_by,evidence_ref,rationale,decided_at,recorded_at)"
        " VALUES('p1',$1,$2,'approve','t','e','r',now(),now()),"
        " ('p1',$1,$2,'revoke','t','e','r',now(),now())",
        t + "amb", "p1-" + (t + "amb").replace("-", "%2D"))
    # The revoke insert stale-marks the job; derivation now excludes it.
    with pytest.raises(Exception) as exc:
        await recompute(w, j, union=[101], eligible=True)
    assert "derived eligible union" in str(exc.value)
    assert await recompute(w, j, union=[], eligible=False) == 1
    st = await job_state(owner, j)
    assert st["job_skill_count"] == 0 and not await in_view(owner, j)
    await w.close()
    await owner.close()


async def test_skill_fold_latest_recorded_seq_wins(seeded) -> None:
    """Skill key: approve -> revoke -> approve derives approved again;
    the definer follows recorded_seq order, not insert wall-clock."""
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t + "fold")
    j = await mk_job(owner, src, [(src, [102])])
    await approval(owner, "skill_approval_record", "p1", t + "fold", "revoke")
    with pytest.raises(Exception, match="derived eligible union"):
        await recompute(w, j, union=[102], eligible=True)
    await approval(owner, "skill_approval_record", "p1", t + "fold", "approve")
    assert await recompute(w, j, union=[102], eligible=True) == 1
    assert await in_view(owner, j)
    await w.close()
    await owner.close()


async def test_occurrence_gates_exclude_from_derivation(seeded) -> None:
    """Each per-occurrence gate (apply_urls, liveness, extraction
    state, dictionary pin) excludes its evidence from the derived
    union; claiming the excluded skill is rejected."""
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t + "gates")
    j = await mk_job(owner, src, [(src, [101])])
    assert await recompute(w, j) == 1

    async def expect_excluded(skill: int) -> None:
        with pytest.raises(Exception) as exc:
            await recompute(w, j, union=[101, skill], eligible=True)
        assert "derived eligible union" in str(exc.value)
        assert await recompute(w, j, union=[101], eligible=True) == 1

    # Empty apply_urls.
    oid = await mk_occ(owner, j, src, [102])
    await owner.execute("UPDATE job_occurrence SET apply_urls='{}' WHERE id=$1", oid)
    await expect_excluded(102)
    # Not live.
    oid = await mk_occ(owner, j, src, [103])
    await owner.execute("UPDATE job_occurrence SET is_live=false WHERE id=$1", oid)
    await expect_excluded(103)
    # Extraction not successful.
    oid = await mk_occ(owner, j, src, [104])
    await owner.execute(
        "UPDATE job_occurrence SET skill_extraction_state='failed_transient' WHERE id=$1", oid)
    await expect_excluded(104)
    # Dictionary pin mismatch (occurrence extracted under dict 12).
    oid = await mk_occ(owner, j, src, [102], dict_v=12)
    await expect_excluded(102)
    await w.close()
    await owner.close()


async def test_hash_pin_wrong_half_excluded(seeded) -> None:
    """MERGE-02 extension: the pin is bytes 1..16 of the job sha256;
    an occurrence carrying bytes 17..32 (the wrong half) derives
    empty even though both halves come from the same digest."""
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t + "half")
    full32 = bytes(range(32))
    j = uuid.uuid4()
    async with owner.transaction():
        await owner.execute(
            "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
            "company_normalized,content_hash,description_hash,status,is_canonical)"
            " VALUES($1,$2,$3,'T','C','c',$4,$5,'open',true)",
            j, src, str(j)[:8], b"\x01" * 8, full32)
        oid = await mk_occ(owner, j, src, [101])
        await owner.execute(
            "UPDATE job_occurrence SET skill_description_hash=$1 WHERE id=$2",
            full32[16:], oid)
    with pytest.raises(Exception, match="derived eligible union"):
        await recompute(w, j, union=[101], eligible=True)
    assert await recompute(w, j, union=[], eligible=False) == 1
    st = await job_state(owner, j)
    assert st["job_skill_count"] == 0
    # Correct half derives.
    await owner.execute(
        "UPDATE job_occurrence SET skill_description_hash=$1 WHERE job_id=$2",
        full32[:16], j)
    assert await recompute(w, j, union=[101], eligible=True) == 1
    assert await in_view(owner, j)
    await w.close()
    await owner.close()


async def test_cluster_restricted_member_excluded_cross_cluster_rejected(seeded) -> None:
    """Cluster scoping: a restricted cluster member's evidence never
    enters the canonical union; evidence from a different cluster is
    not derivable for this job at all."""
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src_ok = await mk_source(owner, t + "ok")
    src_r = await mk_source(owner, t + "r", basis="restricted_no_retain")
    full32 = bytes(range(32))
    j = uuid.uuid4()
    cluster = uuid.uuid4()
    async with owner.transaction():
        await owner.execute(
            "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
            "company_normalized,content_hash,description_hash,status,is_canonical)"
            " VALUES($1,$2,$3,'T','C','c',$4,$5,'open',true)",
            j, src_ok, str(j)[:8], b"\x01" * 8, full32)
        await owner.execute(
            "INSERT INTO job_cluster(id,canonical_job_id,dedup_version)"
            " VALUES($1,$2,'m24res')", cluster, j)
        await owner.execute("UPDATE job SET cluster_id=$1 WHERE id=$2", cluster, j)
        oid = await mk_occ(owner, j, src_ok, [101])
        await owner.execute(
            "UPDATE job_occurrence SET skill_description_hash=$1 WHERE id=$2",
            full32[:16], oid)
        # Restricted member of the same cluster claims skill 103.
        member = uuid.uuid4()
        await owner.execute(
            "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
            "company_normalized,content_hash,description_hash,status,is_canonical,"
            "cluster_id) VALUES($1,$2,$3,'T','C','c',$4,$5,'open',false,$6)",
            member, src_r, str(member)[:8], b"\x01" * 8, full32, cluster)
        oid = await mk_occ(owner, member, src_r, [103])
        await owner.execute(
            "UPDATE job_occurrence SET skill_description_hash=$1 WHERE id=$2",
            full32[:16], oid)
    # Restricted member skill is not derivable; own skill is.
    with pytest.raises(Exception, match="derived eligible union"):
        await recompute(w, j, union=[101, 103], eligible=True)
    assert await recompute(w, j, union=[101], eligible=True) == 1
    # A job in a different cluster derives only its own evidence:
    # claiming the first cluster's skill 101 for it is rejected.
    other = await mk_job(owner, src_ok, [(src_ok, [102])])
    with pytest.raises(Exception, match="derived eligible union"):
        await recompute(w, other, union=[101, 102], eligible=True)
    assert await recompute(w, other, union=[102], eligible=True) == 1
    await w.close()
    await owner.close()
