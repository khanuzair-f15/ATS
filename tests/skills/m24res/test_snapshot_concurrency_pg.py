"""M24 residual item (5): SEC-16 single-snapshot contract at the API layer.

RM-C-SEC-16 closed the recompute mixed-snapshot race definer-side;
the Gate 4 worker/API contract (one REPEATABLE READ transaction per
match execution) remains as defence-in-depth. This file proves the
API-layer half on the migrated schema: ``MatchService.execute``
reads epoch state and candidates inside one snapshot, so a revocation
committing mid-execution is either fully invisible to the in-flight
page (snapshot-boundary semantics: it applies exactly at the next
snapshot) or fully applied — never mixed (suspect epoch state paired
with pre-revoke candidates, or current state paired with post-revoke
candidates scored under tainted weights).

The pause points are the two snapshot reads that matter: after the
epoch-state fetch, and after the candidate-count fetch. A wrapped
connection blocks the execution at the pause point while a second
connection commits the revocation.
"""

from __future__ import annotations

import asyncio

import pytest
from tests.skills.m24res.test_epoch_manager_pg import live_df, publish_over_live
from tests.skills.security.test_sec_pg import (
    approval,
    conn,
    epoch_state,
    mk_job,
    mk_platform,
    mk_source,
    recompute,
    tenant,
)

from jobindex.skills.dictionary.loader import Dictionary, Skill
from jobindex.skills.matching.cursor import KeyBundle, KeyRing
from jobindex.skills.matching.service import (
    CODE_EPOCH_RECOMPUTING,
    EpochWeights,
    MatchRequestInput,
    MatchRuntime,
    MatchService,
    MatchServiceError,
    session_salt_for,
)

pytestmark = pytest.mark.db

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


def build_runtime(epoch: int, df: dict[int, int], n: int) -> MatchRuntime:
    from jobindex.skills.matching import idf

    skills = {
        sid: Skill(skill_id=sid, label=f"skill-{sid}", domain="synthetic",
                   source_class="synthetic", wave_introduced=1, introduced_in=11,
                   retired_in=12 if sid == 104 else None)
        for sid in sorted(ALL_SKILLS)
    }
    dictionary = Dictionary(
        dict_version=11, normalization_version=1, skills=skills, aliases=(),
        aliases_by_normalized={}, manifest_sha256="0" * 64)
    full = {sid: df.get(sid, 0) for sid in sorted(ALL_SKILLS)}
    return MatchRuntime(
        dictionary=dictionary,
        weights={(11, epoch): EpochWeights(
            weights=idf.weights_for(full, n), df_counts=full, eligible_job_count=n)},
        keyring=KeyRing(current=KeyBundle("kid-snap", b"S" * 32)),
        enabled=True, quota_enabled=True)


class PausingConn:
    """asyncpg-shaped wrapper pausing execute() at a chosen snapshot read."""

    def __init__(self, inner, pause_on: str) -> None:
        self._inner = inner
        self._pause_on = pause_on
        self.paused = asyncio.Event()
        self.release = asyncio.Event()
        self._fired = False

    async def _maybe_pause(self, query: str) -> None:
        if not self._fired and self._pause_on in query:
            self._fired = True
            self.paused.set()
            await self.release.wait()

    async def fetch(self, query, *args):
        rows = await self._inner.fetch(query, *args)
        await self._maybe_pause(query)
        return rows

    async def fetchval(self, query, *args):
        value = await self._inner.fetchval(query, *args)
        await self._maybe_pause(query)
        return value

    async def fetchrow(self, query, *args):
        return await self._inner.fetchrow(query, *args)

    async def execute(self, query, *args):
        return await self._inner.execute(query, *args)

    def is_in_transaction(self) -> bool:
        return self._inner.is_in_transaction()

    def transaction(self, **kwargs):
        return self._inner.transaction(**kwargs)


async def scenario(pg_dsn: str, pause_on: str) -> None:
    owner = await conn(pg_dsn)
    w = await conn(pg_dsn, "skill_worker")
    t = tenant()
    src_p = await mk_source(owner, t + "p")
    src_q = await mk_source(owner, t + "q")
    j_p = await mk_job(owner, src_p, [(src_p, [101, 102])])
    j_q = await mk_job(owner, src_q, [(src_q, [101])])
    assert await recompute(w, j_p) == 1 and await recompute(w, j_q) == 1
    epoch = await publish_over_live(owner, pg_dsn)
    df, n = await live_df(owner)
    runtime = build_runtime(epoch, df, n)
    service = MatchService(runtime)
    salt = session_salt_for(runtime.keyring, "snapshot-session-token-0123456789")
    request = MatchRequestInput(skill_ids=(101, 102), session_salt=salt, page_size=20)

    # Baseline page before the revocation.
    reader = await conn(pg_dsn, "search_reader")
    baseline = await service.execute(reader, request)
    assert baseline.weights_epoch == epoch
    baseline_rows = [(r.job_id, r.score) for r in baseline.results]
    assert str(j_p) in {r.job_id for r in baseline.results}
    await reader.close()

    # In-flight execution paused mid-snapshot; revocation commits.
    reader = await conn(pg_dsn, "search_reader")
    pausing = PausingConn(reader, pause_on)
    task = asyncio.create_task(service.execute(pausing, request))
    await asyncio.wait_for(pausing.paused.wait(), timeout=30)
    await approval(owner, "skill_approval_record", "p1", t + "p", "revoke")
    assert await epoch_state(owner, epoch) == "suspect"
    pausing.release.set()
    page = await asyncio.wait_for(task, timeout=30)
    await reader.close()

    # Single-snapshot proof: the in-flight page is exactly the
    # pre-revoke page (same epoch, same rows, same scores — the
    # revoked job still present under the snapshot's weights). A
    # mixed snapshot would drop j_p, change scores, or 503.
    assert page.weights_epoch == epoch
    assert [(r.job_id, r.score) for r in page.results] == baseline_rows

    # The revocation applies at the next snapshot boundary: page 1
    # now fails closed with the QF-13a recomputing 503.
    reader = await conn(pg_dsn, "search_reader")
    with pytest.raises(MatchServiceError) as exc:
        await service.execute(reader, request)
    assert exc.value.status == 503 and exc.value.code == CODE_EPOCH_RECOMPUTING
    await reader.close()
    await w.close()
    await owner.close()


async def test_snapshot_pause_after_epoch_state_read(seeded) -> None:
    await scenario(seeded, "FROM skill_weights_epoch")


async def test_snapshot_pause_after_candidate_count(seeded) -> None:
    await scenario(seeded, "LIMIT 20001")


async def test_cursor_page_after_revoke_restarts_epoch_unsafe(seeded) -> None:
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t + "cur")
    j1 = await mk_job(owner, src, [(src, [101, 102])])
    j2 = await mk_job(owner, src, [(src, [101])])
    assert await recompute(w, j1) == 1 and await recompute(w, j2) == 1
    epoch = await publish_over_live(owner, seeded)
    df, n = await live_df(owner)
    runtime = build_runtime(epoch, df, n)
    service = MatchService(runtime)
    salt = session_salt_for(runtime.keyring, "cursor-session-token-0123456789")
    reader = await conn(seeded, "search_reader")
    page1 = await service.execute(
        reader, MatchRequestInput(skill_ids=(101, 102), session_salt=salt, page_size=1))
    assert page1.next_cursor is not None
    await approval(owner, "skill_approval_record", "p1", t + "cur", "revoke")
    with pytest.raises(MatchServiceError) as exc:
        await service.execute(
            reader, MatchRequestInput(skill_ids=(101, 102), session_salt=salt,
                                      page_size=1, cursor=page1.next_cursor))
    assert exc.value.status == 400 and exc.value.code == "MATCH_CURSOR_EPOCH_UNSAFE"
    assert exc.value.restart
    await reader.close()
    await w.close()
    await owner.close()
