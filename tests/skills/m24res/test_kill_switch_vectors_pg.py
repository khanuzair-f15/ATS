"""M24 residual item (3), PG half: kill-switch activation vectors.

Executes the KS-* vectors of
``plans/track-c-resume-matching/c7-gate3-entry/m24res/activation_vectors.json``
against the real match service on the migrated schema with synthetic
secrets. Epoch states are driven through the real revocation path
(0045 suspect-marking) and the automated resolver (0049) where the
vector needs them; ``unsafe`` is reached by resolver condemnation.
F re-runs this file at activation with production secrets
(JOBINDEX_VECTOR_SECRET_CURRENT) under its own approval — synthetic
passes here are local-scope only.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest
from tests.skills.m24res.pg_epoch_store import PgEpochManagerStore
from tests.skills.m24res.test_epoch_manager_pg import live_df, publish_over_live
from tests.skills.m24res.test_snapshot_concurrency_pg import build_runtime
from tests.skills.security.test_sec_pg import (
    approval,
    conn,
    mk_job,
    mk_platform,
    mk_source,
    recompute,
    tenant,
)

from jobindex.skills.artifacts.epoch_manager import resolve_suspects
from jobindex.skills.matching.cursor import KeyBundle, KeyRing
from jobindex.skills.matching.service import (
    MatchRequestInput,
    MatchService,
    MatchServiceError,
    session_salt_for,
)

pytestmark = pytest.mark.db

SHA = "a" * 64
VECTORS = json.loads(
    (Path(__file__).resolve().parents[3]
     / "plans/track-c-resume-matching/c7-gate3-entry/m24res/activation_vectors.json")
    .read_text())["kill_switch_vectors"]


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


def _secret() -> bytes:
    raw = os.environ.get("JOBINDEX_VECTOR_SECRET_CURRENT", "").strip()
    return bytes.fromhex(raw) if raw else b"C" * 32


async def _execute(service: MatchService, pg_dsn: str, request: MatchRequestInput):
    reader = await conn(pg_dsn, "search_reader")
    try:
        page = await service.execute(reader, request)
        return 200, "ok", page
    except MatchServiceError as exc:
        return exc.status, exc.code, None
    finally:
        await reader.close()


async def test_kill_switch_vectors(seeded) -> None:
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src_p = await mk_source(owner, t + "p")
    src_q = await mk_source(owner, t + "q")
    j_p = await mk_job(owner, src_p, [(src_p, [101, 102])])
    j_q = await mk_job(owner, src_q, [(src_q, [101])])
    j_q2 = await mk_job(owner, src_q, [(src_q, [101, 103])])
    assert await recompute(w, j_p) == 1
    assert await recompute(w, j_q) == 1 and await recompute(w, j_q2) == 1
    epoch = await publish_over_live(owner, seeded)
    df, n = await live_df(owner)
    runtime = build_runtime(epoch, df, n)
    runtime.keyring = KeyRing(current=KeyBundle("kid-current", _secret()))
    service = MatchService(runtime)
    salt = session_salt_for(runtime.keyring, "ks-vector-session-token-0123456789")
    page1_req = MatchRequestInput(skill_ids=(101, 102), session_salt=salt, page_size=1)

    observed: dict[str, tuple[int, str]] = {}

    # KS-06: current epoch serves.
    status, code, page = await _execute(service, seeded, page1_req)
    observed["KS-06"] = (status, code)
    assert page is not None and page.next_cursor is not None
    cursor = page.next_cursor

    # Revoke P: epoch suspect (0035). KS-01 page1, KS-03 cursor.
    await approval(owner, "skill_approval_record", "p1", t + "p", "revoke")
    observed["KS-01"] = (await _execute(service, seeded, page1_req))[:2]
    observed["KS-03"] = (await _execute(
        service, seeded,
        MatchRequestInput(skill_ids=(101, 102), session_salt=salt,
                          page_size=1, cursor=cursor)))[:2]

    # KS-05: the automated resolver condemns the suspect epoch and
    # publishes a fresh one; with its weights loaded, serving resumes
    # and the revoked job is gone.
    report = await asyncio.to_thread(resolve_suspects, PgEpochManagerStore(seeded), 11)
    assert report.published_epoch is not None
    fresh = report.published_epoch
    df2, n2 = await live_df(owner)
    runtime2 = build_runtime(fresh, df2, n2)
    runtime2.keyring = runtime.keyring
    service2 = MatchService(runtime2)
    status, code, page = await _execute(service2, seeded, page1_req)
    observed["KS-05"] = (status, code)
    assert page is not None and page.weights_epoch == fresh
    assert str(j_p) not in {r.job_id for r in page.results}
    assert page.next_cursor is not None
    fresh_cursor = page.next_cursor

    # KS-02/KS-04: revoke every source so the eligible base empties
    # (shared-DB leftovers from earlier suites included); the
    # resolver condemns the fresh epoch unsafe and publishes nothing
    # (sentinel). Page 1 against an unsafe-only epoch set fails
    # closed 503, and the fresh-epoch cursor restarts EPOCH_UNSAFE.
    sources = await owner.fetch("SELECT platform_key, tenant_key FROM source")
    for src in sources:
        await approval(owner, "skill_approval_record",
                       src["platform_key"], src["tenant_key"], "revoke")
    report2 = await asyncio.to_thread(resolve_suspects, PgEpochManagerStore(seeded), 11)
    assert report2.published_epoch is None and report2.sentinel_empty_base
    observed["KS-02"] = (await _execute(service2, seeded, page1_req))[:2]
    observed["KS-04"] = (await _execute(
        service2, seeded,
        MatchRequestInput(skill_ids=(101, 102), session_salt=salt,
                          page_size=1, cursor=fresh_cursor)))[:2]

    for vector in VECTORS:
        got = observed[vector["id"]]
        assert got == (vector["expect_status"], vector["expect_code"]), (
            vector["id"], got, vector)
    await w.close()
    await owner.close()
