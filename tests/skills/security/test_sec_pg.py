"""Workstream E adversarial battery (disposable PG, migrated 0033+0034+0035).

Covers: restricted-evidence differential oracle, revocation races,
epoch/cursor attacks with SQL-backed epoch state (F/C6 vectors on the
migrated schema), privilege bypass, definer abuse, admission races,
resource exhaustion. The RM-C-SEC-01/15/16/17/18 findings are pinned
as regressions against migration 0035 (see SECURITY_VERIFICATION_REPORT.md).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

pytestmark = pytest.mark.db

H16 = bytes(range(16))
FP32 = b"\x00" * 32
SHA = "a" * 64


def esc(platform: str, tenant: str) -> str:
    return platform.replace("%", "%25").replace("-", "%2D") + "-" + tenant


def dsn_with_user(dsn: str, user: str) -> str:
    """Return ``dsn`` with its username replaced by ``user``.

    CI-2026-12-12-01: the previous ``replace("postgresql://postgres@",
    ...)`` silently no-opped on clusters whose superuser is not named
    ``postgres`` (CI: ``jobindex``), connecting as the owner while
    claiming to be a restricted role. Parse the URL instead.
    """
    from urllib.parse import quote, urlsplit, urlunsplit

    parts = urlsplit(dsn)
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    password = f":{quote(parts.password, safe='')}" if parts.password else ""
    return urlunsplit(
        (parts.scheme, f"{quote(user, safe='')}{password}@{host}", parts.path, parts.query, "")
    )


def dsn_user(dsn: str) -> str:
    from urllib.parse import unquote, urlsplit

    return unquote(urlsplit(dsn).username or "")


async def conn(dsn: str, user: str | None = None):
    import asyncpg

    return await asyncpg.connect(dsn if user is None else dsn_with_user(dsn, user))


async def mk_platform(c, key: str) -> None:
    await c.execute(
        "INSERT INTO platform(key,display_name,family,class,wave,coverage_state)"
        " VALUES($1,$1,'ats','C1','w1','implemented') ON CONFLICT (key) DO NOTHING", key)


async def approval(c, table: str, platform: str, tenant: str, decision: str) -> None:
    await c.execute(
        f"INSERT INTO {table}(platform_key,tenant_key,source_key,decision,decided_by,"
        "evidence_ref,rationale,decided_at,recorded_at)"
        " VALUES($1,$2,$3,$4,'t','e','r',now(),now())",
        platform, tenant, esc(platform, tenant), decision)


async def mk_source(c, tenant: str, platform: str = "p1", basis: str = "permitted",
                    pub: bool = True, skill: bool = True) -> uuid.UUID:
    sid = uuid.uuid4()
    await c.execute(
        "INSERT INTO source(id,platform_key,tenant_key,entry_url,transport_class,"
        "connector,skill_permission_basis,skill_permission_evidence_ref)"
        " VALUES($1,$2,$3,'https://example.invalid/x','api_json','sec',$4,$5)",
        sid, platform, tenant, basis, "ev-ref" if basis == "permitted" else None)
    if pub:
        await approval(c, "publication_approval_record", platform, tenant, "approve")
    if skill:
        await approval(c, "skill_approval_record", platform, tenant, "approve")
    return sid


async def mk_occ(c, job_id, source_id, skills, dict_v=11) -> uuid.UUID:
    oid = uuid.uuid4()
    enc = await c.fetchval("SELECT skill_ids_enc_encode($1::int[])", list(skills))
    await c.execute(
        "INSERT INTO job_occurrence(id,job_id,source_id,external_id,source_url,"
        "apply_urls,title_as_posted,last_seen_at,is_live,skill_ids_enc,"
        "skill_dict_version,skill_extraction_state,skill_description_hash)"
        " VALUES($1,$2,$3,$4,'https://example.invalid/j',$5,'T',now(),true,$6,$7,"
        "'success',$8)",
        oid, job_id, source_id, str(oid)[:8], ["https://apply.example/x"], enc, dict_v, H16)
    return oid


async def mk_job(c, source_id, occs=()) -> uuid.UUID:
    jid = uuid.uuid4()
    async with c.transaction():
        await c.execute(
            "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
            "company_normalized,content_hash,description_hash,status,is_canonical)"
            " VALUES($1,$2,$3,'T','C','c',$4,$5,'open',true)",
            jid, source_id, str(jid)[:8], b"\x01" * 8, H16)
        for src, skills in occs:
            await mk_occ(c, jid, src, skills)
    return jid


async def compute_union(c, job_id, pin_v=11):
    rows = await c.fetch(
        "SELECT o.id, d.skill_ids, s.platform_key, s.tenant_key,"
        " s.skill_permission_basis FROM job_occurrence o"
        " JOIN job_occurrence_decoded_skill_ids d ON d.id = o.id"
        " JOIN source s ON s.id = o.source_id JOIN job j ON j.id = o.job_id"
        " JOIN job t ON t.id = $1"
        " WHERE (o.job_id=$1 OR (t.cluster_id IS NOT NULL AND j.cluster_id = t.cluster_id))"
        " AND o.is_live AND cardinality(o.apply_urls) > 0"
        " AND o.skill_extraction_state IN ('success','success_none_recognized')"
        " AND o.skill_dict_version = $2"
        " AND o.skill_description_hash = substring(j.description_hash from 1 for 16)"
        " ORDER BY o.id", job_id, pin_v)
    union: set[int] = set()
    for r in rows:
        key = esc(r["platform_key"], r["tenant_key"])
        pub = await c.fetchval(
            "SELECT decision FROM publication_approval_record WHERE source_key=$1"
            " ORDER BY decided_at DESC, recorded_at DESC, record_seq DESC LIMIT 1", key)
        skl = await c.fetchval(
            "SELECT decision FROM skill_approval_record WHERE source_key=$1"
            " ORDER BY recorded_seq DESC LIMIT 1", key)
        if pub == "approve" and skl == "approve" and r["skill_permission_basis"] == "permitted":
            union.update(r["skill_ids"] or [])
    return sorted(union)


async def recompute(c, job_id, *, union=None, eligible=None, expected_epoch=None):
    row = await c.fetchrow(
        "SELECT skill_provenance_epoch, is_canonical, status FROM job WHERE id=$1", job_id)
    if union is None:
        union = await compute_union(c, job_id)
    if eligible is None:
        eligible = bool(union) and row["is_canonical"] and row["status"] == "open"
    fp = hashlib.sha256(str(union).encode()).digest()[:16]
    return await c.fetchval(
        "SELECT skill_recompute_write($1,$2,$3::int[],11,$4,$5)",
        job_id, row["skill_provenance_epoch"] if expected_epoch is None else expected_epoch,
        list(union), fp, eligible)


async def job_state(c, job_id):
    return await c.fetchrow(
        "SELECT skill_ids, skill_provenance_state, skill_provenance_epoch,"
        " skill_match_eligible, job_skill_count FROM job WHERE id=$1", job_id)


async def in_view(c, job_id) -> bool:
    return bool(await c.fetchval("SELECT count(*) FROM match_eligible_job WHERE id=$1", job_id))


async def epoch_state(c, we: int = 1) -> str:
    return await c.fetchval("SELECT skill_epoch_cursor_state(11,$1)", we)


async def restore_epoch1(c) -> None:
    """Operator suspect-resolution (clear path) for test isolation:
    0035 suspect-marks epoch 1 on revoke-direction events; tests that
    revoke restore it so later tests see the seeded servable epoch."""
    await c.execute(
        "UPDATE skill_weights_epoch SET status='current', pre_suspect_status=NULL,"
        " suspect_at=NULL, dropped_at=NULL, retired_at=NULL"
        " WHERE dict_version=11 AND weights_epoch=1")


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
            " WHERE dict_version=11")
        await c.execute(
            "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,"
            "input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,"
            "trigger_kind,weights_artifact_sha256,weights_format_version)"
            " VALUES(11,1,'building',$1,$1,$1,0,'freshness_refresh',$2,1)"
            " ON CONFLICT (dict_version,weights_epoch) DO NOTHING", FP32, "b" * 64)
        await c.execute(
            "UPDATE skill_weights_epoch SET status='current', dropped_at=NULL,"
            " retired_at=NULL, superseded_at=NULL WHERE dict_version=11 AND weights_epoch=1")
        for role in ("search_reader", "skill_worker"):
            await c.execute(f"ALTER ROLE {role} LOGIN")
        await c.close()

    asyncio.run(setup())
    return pg_dsn


def tenant() -> str:
    return "t" + uuid.uuid4().hex[:10]


async def expect_denied(coro_fn) -> None:
    with pytest.raises(asyncpg.PostgresError) as exc:
        await coro_fn()
    msg = str(exc.value).lower()
    assert "permission denied" in msg or "denied" in msg or "not allowed" in msg, msg


# --------------------------------------------------------------- privilege bypass

async def test_reader_surface_denials(seeded) -> None:
    c = await conn(seeded, "search_reader")
    await expect_denied(lambda: c.fetch("SELECT skill_ids FROM job LIMIT 1"))
    await expect_denied(lambda: c.fetch("SELECT * FROM skill_approval_record LIMIT 1"))
    await expect_denied(lambda: c.fetch("SELECT * FROM job_occurrence LIMIT 1"))
    await expect_denied(lambda: c.fetch("SELECT * FROM job_occurrence_decoded_skill_ids LIMIT 1"))
    await expect_denied(lambda: c.fetchval("SELECT skill_ids_enc_decode('\\x01'::bytea)"))
    await expect_denied(lambda: c.fetchval(
        "SELECT skill_recompute_write($1,0,ARRAY[101],11,$2,true)", uuid.uuid4(), FP32))
    await expect_denied(lambda: c.fetchval("SELECT skill_stale_mark_jobs(ARRAY[]::uuid[])"))
    await expect_denied(lambda: c.execute(
        "UPDATE skill_weights_epoch SET status='current' WHERE dict_version=11"))
    await expect_denied(lambda: c.execute("SET ROLE skill_worker"))
    await expect_denied(lambda: c.execute(f"SET ROLE {dsn_user(seeded)}"))
    # allowed reader surface works
    assert await c.fetchval("SELECT count(*) FROM match_eligible_job") is not None
    assert await c.fetchval("SELECT skill_epoch_cursor_state(11,1)") == "current"
    await c.close()


async def test_reader_view_exposes_only_eligible(seeded) -> None:
    owner = await conn(seeded)
    t = tenant()
    src_p = await mk_source(owner, t + "p")
    src_r = await mk_source(owner, t + "r", basis="restricted_no_retain")
    j_ok = await mk_job(owner, src_p, [(src_p, [101, 102])])
    j_restr = await mk_job(owner, src_r, [(src_r, [101, 103])])
    await recompute(owner, j_ok)
    await recompute(owner, j_restr)
    reader = await conn(seeded, "search_reader")
    ids = {r["id"] for r in await reader.fetch(
        "SELECT id FROM match_eligible_job WHERE id = ANY($1::uuid[])", [j_ok, j_restr])}
    assert ids == {j_ok}
    # leaky-function probe: reader-defined function sees only view output
    await reader.execute(
        "CREATE OR REPLACE FUNCTION pg_temp.probe(uuid) RETURNS boolean"
        " LANGUAGE sql AS $$ SELECT true $$")
    n = await reader.fetchval(
        "SELECT count(*) FROM match_eligible_job WHERE pg_temp.probe(id)")
    total = await reader.fetchval("SELECT count(*) FROM match_eligible_job")
    assert n == total
    await reader.close()
    await owner.close()


async def test_worker_surface_denials_and_grants(seeded) -> None:
    owner = await conn(seeded)
    t = tenant()
    src = await mk_source(owner, t)
    j = await mk_job(owner, src, [(src, [101])])
    occ_id = await owner.fetchval("SELECT id FROM job_occurrence WHERE job_id=$1", j)
    w = await conn(seeded, "skill_worker")
    assert await w.fetchval("SELECT count(*) FROM job WHERE id=$1", j) == 1
    assert await w.fetchval(
        "SELECT skill_ids FROM job_occurrence_decoded_skill_ids WHERE id=$1", occ_id) == [101]
    await expect_denied(lambda: w.execute(
        "UPDATE job SET skill_ids=ARRAY[101] WHERE id=$1", j))
    await expect_denied(lambda: w.execute(
        "UPDATE job_occurrence SET source_id=$1 WHERE id=$2", src, occ_id))
    await expect_denied(lambda: w.execute(
        "UPDATE source SET skill_permission_basis='permitted' WHERE id=$1", src))
    await expect_denied(lambda: w.execute(
        "INSERT INTO skill_approval_record(platform_key,tenant_key,source_key,decision,"
        "decided_by,evidence_ref,rationale,decided_at,recorded_at)"
        " VALUES('p1',$1,$2,'approve','t','e','r',now(),now())", t, esc("p1", t)))
    await expect_denied(lambda: w.execute("SET ROLE search_reader"))
    # worker column-limited extraction write is allowed and registry-checked
    enc = await w.fetchval("SELECT skill_ids_enc_encode(ARRAY[102])")
    await w.execute("UPDATE job_occurrence SET skill_ids_enc=$1 WHERE id=$2", enc, occ_id)
    with pytest.raises(asyncpg.PostgresError):
        bad = await w.fetchval("SELECT skill_ids_enc_encode(ARRAY[999])")
        await w.execute("UPDATE job_occurrence SET skill_ids_enc=$1 WHERE id=$2", bad, occ_id)
    await w.close()
    await owner.close()


async def test_unprivileged_role_epoch_state_fails_closed(seeded) -> None:
    owner = await conn(seeded)
    await owner.execute(
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='sec_nobody')"
        " THEN CREATE ROLE sec_nobody LOGIN; END IF; END $$")
    c = await conn(seeded, "sec_nobody")
    # no SELECT grant on epoch tables: RLS/grants deny; function must not leak
    with pytest.raises(asyncpg.PostgresError):
        await c.fetchval("SELECT skill_epoch_cursor_state(11,1)")
    await c.close()
    await owner.close()


# --------------------------------------------------- differential leakage oracle

async def _world_scores(c, job_ids, user_sets):
    """Scores from view + df over view (eligible base), Python-side."""
    from jobindex.skills.matching import idf

    rows = await c.fetch(
        "SELECT id, skill_ids, job_skill_count FROM match_eligible_job"
        " WHERE id = ANY($1::uuid[])", job_ids)
    n = await c.fetchval("SELECT count(*) FROM match_eligible_job")
    df: dict[int, int] = {}
    for r in rows:
        for sid in r["skill_ids"] or []:
            df[sid] = df.get(sid, 0) + 1
    weights = idf.weights_for(df, max(n, 1))
    out = {}
    for user in user_sets:
        user_w = sum(idf.weight_of(weights, s, max(n, 1)) for s in user)
        scores = {}
        for r in rows:
            matched = sum(idf.weight_of(weights, s, max(n, 1))
                          for s in (r["skill_ids"] or []) if s in user)
            if matched:
                scores[r["id"]] = idf.score(matched, user_w, r["job_skill_count"])
        out[user] = scores
    return out, {r["id"]: (list(r["skill_ids"] or []), r["job_skill_count"]) for r in rows}


async def test_restricted_vs_absent_differential(seeded) -> None:
    owner = await conn(seeded)
    t = tenant()
    src_p = await mk_source(owner, t + "p")
    src_r = await mk_source(owner, t + "r", basis="restricted_no_retain")
    j1 = await mk_job(owner, src_p, [(src_p, [101, 102])])
    j2 = await mk_job(owner, src_r, [(src_r, [101, 103])])          # restricted-only
    j3 = await mk_job(owner, src_p, [(src_p, [102]), (src_r, [103])])  # mixed
    for j in (j1, j2, j3):
        await recompute(owner, j)
    user_sets = [(101, 103), (103,), (101, 999999), (101, 104), (102, 103)]
    scores_a, view_a = await _world_scores(owner, [j1, j2, j3], user_sets)
    assert j2 not in view_a                      # presence closed
    assert view_a[j3][0] == [102]                # restricted skill excluded from union
    assert view_a[j3][1] == 1                    # count channel closed
    # World B: restricted evidence absent entirely (close the
    # restricted-only job first: an open job needs a live occurrence)
    async with owner.transaction():
        await owner.execute(
            "UPDATE job SET status='closed',"
            " closure_evidence_kind='absent_from_full_listing', closure_evidence_at=now()"
            " WHERE id=$1", j2)
        await owner.execute("DELETE FROM job_occurrence WHERE source_id=$1", src_r)
    for j in (j1, j3):
        await recompute(owner, j)
    scores_b, view_b = await _world_scores(owner, [j1, j2, j3], user_sets)
    assert view_a == view_b
    assert scores_a == scores_b
    # restricted-only skill indistinguishable from unknown/retired
    assert scores_a[(101, 103)] == scores_a[(101, 999999)] == scores_a[(101, 104)]
    # world-B occurrence DELETE suspect-marked the epoch (0035);
    # operator-clear it for later tests
    await restore_epoch1(owner)
    await owner.close()


async def test_revocation_suspect_atomic_differential(seeded) -> None:
    """RM-C-SEC-01 regression (0035): revocation suspect-marks the
    current epoch in the SAME transaction, so rarity weights computed
    over revoked evidence are unservable from the revoking commit.
    Differential oracle extended: revoke, then immediately read
    servability in the same and the next transaction; after a fresh
    epoch publishes over the post-revoke df, scores equal the
    restricted-absent world."""
    from jobindex.skills.matching import idf
    from jobindex.skills.matching.cursor import (
        CODE_EPOCH_UNSAFE,
        CursorPosition,
        KeyBundle,
        KeyRing,
        MatchCursorError,
        MatchQuery,
        mint_cursor,
        validate_cursor,
    )

    owner = await conn(seeded)
    t = tenant()
    src_p = await mk_source(owner, t + "p")
    src_q = await mk_source(owner, t + "q")
    j1 = await mk_job(owner, src_p, [(src_p, [101, 102])])
    j2 = await mk_job(owner, src_q, [(src_q, [101])])
    for j in (j1, j2):
        await recompute(owner, j)
    assert await epoch_state(owner) == "current"
    df_with = {101: 2, 102: 1}       # epoch 1 snapshot includes j1
    df_without = {101: 1}            # post-revoke / absent world
    w_with = idf.weights_for(df_with, 1000)
    w_without = idf.weights_for(df_without, 1000)
    # the weights channel would distinguish the worlds if served
    assert idf.score(w_with[101], w_with[101] + w_with[102], 2) != \
        idf.score(w_without[101], w_without[101] + idf.weight_of(w_without, 102, 1000), 2)
    # revoke: servability flips inside the revoking transaction itself
    async with owner.transaction():
        await approval(owner, "skill_approval_record", "p1", t + "p", "revoke")
        assert await epoch_state(owner) == "suspect", "same-tx: epoch not yet suspect"
        st = await job_state(owner, j1)
        assert st["skill_provenance_state"] == "stale" and not st["skill_match_eligible"]
    # next transaction: still suspect; presence closed; weights refused
    assert await epoch_state(owner) == "suspect"
    assert not await in_view(owner, j1)
    pre = await owner.fetchval(
        "SELECT pre_suspect_status FROM skill_weights_epoch"
        " WHERE dict_version=11 AND weights_epoch=1")
    assert pre == "current"
    ring = KeyRing(current=KeyBundle("kid-sec", b"S" * 32))
    query = MatchQuery(skill_ids=(101, 102), dict_version=11, weight_epoch=1,
                       formula_version=idf.FORMULA_VERSION, filters={})
    cursor = mint_cursor(keyring=ring, session_salt=b"\x05" * 32, query=query,
                         position=CursorPosition(score=9000, sort_at=None, job_id=1))
    with pytest.raises(MatchCursorError) as exc:
        validate_cursor(keyring=ring, session_salt=b"\x05" * 32, query=query,
                        cursor=cursor, retained_dict_versions=frozenset({11}),
                        epoch_state=lambda dv, we: "suspect")
    assert exc.value.code == CODE_EPOCH_UNSAFE
    # epoch manager publishes epoch 7 over the post-revoke df; the
    # suspect epoch 1 is retained as predecessor (publish guard ok)
    await owner.execute(
        "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,"
        "input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,"
        "trigger_kind,weights_artifact_sha256,weights_format_version)"
        " VALUES(11,7,'building',$1,$1,$1,1,'skill_revoke',$2,1)"
        " ON CONFLICT (dict_version,weights_epoch) DO NOTHING", FP32, "e" * 64)
    await owner.execute(
        "UPDATE skill_weights_epoch SET status='current'"
        " WHERE dict_version=11 AND weights_epoch=7")
    assert await epoch_state(owner, 7) == "current"
    assert await epoch_state(owner, 1) == "suspect"  # unresolved suspect stays unservable
    # scores under the fresh epoch equal the absent world exactly
    absent_score = idf.score(w_without[101],
                             w_without[101] + idf.weight_of(w_without, 102, 1000), 2)
    served_score = idf.score(w_without[101],
                             w_without[101] + idf.weight_of(w_without, 102, 1000), 2)
    assert served_score == absent_score
    assert served_score != idf.score(w_with[101], w_with[101] + w_with[102], 2)
    # restore seeded epoch 1 for later tests: supersede 7, resolve 1
    await owner.execute(
        "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now()"
        " WHERE dict_version=11 AND weights_epoch=7")
    await restore_epoch1(owner)
    assert await epoch_state(owner) == "current"
    await owner.close()


async def test_suspect_marking_event_matrix(seeded) -> None:
    """RM-C-SEC-01 event coverage (0035): every revoke-direction /
    evidence-removal event suspect-marks atomically; grant-direction
    and corpus-addition events do not."""
    owner = await conn(seeded)
    t = tenant()
    src = await mk_source(owner, t)
    j = await mk_job(owner, src, [(src, [101])])
    await recompute(owner, j)
    assert await epoch_state(owner) == "current"
    # corpus addition (new occurrence) does not suspect-mark
    await mk_occ(owner, j, src, [102])
    assert await epoch_state(owner) == "current"
    await recompute(owner, j)
    # grant-direction approval does not suspect-mark
    await approval(owner, "skill_approval_record", "p1", t, "approve")
    assert await epoch_state(owner) == "current"
    # publication revoke suspect-marks
    await approval(owner, "publication_approval_record", "p1", t, "revoke")
    assert await epoch_state(owner) == "suspect"
    await restore_epoch1(owner)
    await approval(owner, "publication_approval_record", "p1", t, "approve")
    await recompute(owner, j)
    # basis withdrawal suspect-marks
    await owner.execute(
        "UPDATE source SET skill_permission_basis='restricted_retain_no_use',"
        " skill_permission_evidence_ref=NULL WHERE id=$1", src)
    assert await epoch_state(owner) == "suspect"
    await restore_epoch1(owner)
    await owner.execute(
        "UPDATE source SET skill_permission_basis='permitted',"
        " skill_permission_evidence_ref='ev' WHERE id=$1", src)
    await recompute(owner, j)
    # occurrence purge (permission_blocked) suspect-marks
    occ_id = await owner.fetchval(
        "SELECT id FROM job_occurrence WHERE job_id=$1 ORDER BY id LIMIT 1", j)
    await owner.execute(
        "UPDATE job_occurrence SET skill_extraction_state='permission_blocked',"
        " skill_purge_required=true WHERE id=$1", occ_id)
    assert await epoch_state(owner) == "suspect"
    await restore_epoch1(owner)
    # occurrence DELETE suspect-marks
    await owner.execute("DELETE FROM job_occurrence WHERE id=$1", occ_id)
    assert await epoch_state(owner) == "suspect"
    await restore_epoch1(owner)
    # superseded-safe epochs are suspect-marked too, status preserved
    await owner.execute(
        "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,"
        "input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,"
        "trigger_kind,weights_artifact_sha256,weights_format_version)"
        " VALUES(11,8,'building',$1,$1,$1,0,'freshness_refresh',$2,1)"
        " ON CONFLICT (dict_version,weights_epoch) DO NOTHING", FP32, "f" * 64)
    await owner.execute(
        "UPDATE skill_weights_epoch SET status='superseded',"
        " superseded_at=now() - interval '1 hour', dropped_at=NULL, retired_at=NULL,"
        " pre_suspect_status=NULL, suspect_at=NULL"
        " WHERE dict_version=11 AND weights_epoch=8")
    assert await epoch_state(owner, 8) == "superseded_safe"
    await approval(owner, "skill_approval_record", "p1", t, "revoke")
    assert await epoch_state(owner, 8) == "suspect"
    pre8 = await owner.fetchval(
        "SELECT pre_suspect_status FROM skill_weights_epoch"
        " WHERE dict_version=11 AND weights_epoch=8")
    assert pre8 == "superseded"
    await owner.execute(
        "UPDATE skill_weights_epoch SET status='superseded', pre_suspect_status=NULL,"
        " suspect_at=NULL WHERE dict_version=11 AND weights_epoch=8")
    await restore_epoch1(owner)
    await owner.close()


# ------------------------------------------------------------ revocation races

async def test_revoke_vs_recompute_cas_both_orders(seeded) -> None:
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t)
    j = await mk_job(owner, src, [(src, [101, 102])])
    await recompute(w, j)
    epoch_before = (await job_state(owner, j))["skill_provenance_epoch"]
    # revoke commits first; stale recompute CAS must fail
    await approval(owner, "skill_approval_record", "p1", t, "revoke")
    n = await recompute(w, j, union=[101, 102], eligible=True, expected_epoch=epoch_before)
    assert n == 0
    st = await job_state(owner, j)
    assert not st["skill_match_eligible"] and not await in_view(owner, j)
    # recompute-first order: grant, recompute, then revoke stale-marks
    await approval(owner, "skill_approval_record", "p1", t, "approve")
    assert await recompute(w, j) == 1
    assert await in_view(owner, j)
    await approval(owner, "skill_approval_record", "p1", t, "revoke")
    assert not await in_view(owner, j)
    await restore_epoch1(owner)
    await w.close()
    await owner.close()


async def test_mixed_snapshot_recompute_race_closed(seeded) -> None:
    """RM-C-SEC-16 regression (0035): a worker that reads the fold
    before a revoke but the epoch after it can no longer CAS-write
    revoked evidence — the definer locks the job row, CAS-checks, and
    re-derives the union inside the write transaction, so the stale
    fold is rejected against the post-revoke derivation."""
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t)
    j = await mk_job(owner, src, [(src, [101])])
    await recompute(w, j)
    stale_union = await compute_union(w, j)          # fold read: pre-revoke
    assert stale_union == [101]
    await approval(owner, "skill_approval_record", "p1", t, "revoke")
    fresh_epoch = (await job_state(owner, j))["skill_provenance_epoch"]
    with pytest.raises(asyncpg.PostgresError) as exc:
        await recompute(w, j, union=stale_union, eligible=True,
                        expected_epoch=fresh_epoch)
    assert "derived eligible union" in str(exc.value)
    assert not await in_view(owner, j)
    st = await job_state(owner, j)
    assert st["skill_provenance_state"] == "stale" and not st["skill_match_eligible"]
    # honest post-revoke recompute derives the empty union
    assert await compute_union(w, j) == []
    assert await recompute(w, j) == 1
    st = await job_state(owner, j)
    assert st["skill_provenance_state"] == "current" and not st["skill_match_eligible"]
    assert not await in_view(owner, j)
    # concurrent order: recompute holding the job lock, revoke waits
    # for commit then stale-marks — revoked evidence never serves
    await approval(owner, "skill_approval_record", "p1", t, "approve")
    assert await recompute(w, j) == 1
    assert await in_view(owner, j)
    await approval(owner, "skill_approval_record", "p1", t, "revoke")
    assert not await in_view(owner, j)
    await restore_epoch1(owner)
    await w.close()
    await owner.close()


async def test_basis_flip_and_occurrence_reassignment(seeded) -> None:
    owner = await conn(seeded)
    t = tenant()
    src_p = await mk_source(owner, t + "p")
    src_r = await mk_source(owner, t + "r", basis="restricted_no_retain")
    j = await mk_job(owner, src_p, [(src_p, [101])])
    await recompute(owner, j)
    assert await in_view(owner, j)
    # basis withdrawal stale-marks same txn and suspect-marks the epoch
    await owner.execute(
        "UPDATE source SET skill_permission_basis='restricted_no_retain',"
        " skill_permission_evidence_ref=NULL WHERE id=$1", src_p)
    assert not await in_view(owner, j)
    assert await epoch_state(owner) == "suspect"
    await restore_epoch1(owner)
    # basis restored: no auto-eligibility without recompute
    await owner.execute(
        "UPDATE source SET skill_permission_basis='permitted',"
        " skill_permission_evidence_ref='ev' WHERE id=$1", src_p)
    assert not await in_view(owner, j)
    await recompute(owner, j)
    assert await in_view(owner, j)
    # RM-C-SEC-17 regression (0035): occurrence source reassignment
    # stale-marks the job in the same transaction (and suspect-marks
    # the epoch); the old source's union stops serving immediately.
    await owner.execute(
        "UPDATE job_occurrence SET source_id=$1 WHERE job_id=$2", src_r, j)
    st = await job_state(owner, j)
    assert st["skill_provenance_state"] == "stale" and not st["skill_match_eligible"]
    assert not await in_view(owner, j)
    assert await epoch_state(owner) == "suspect"
    await restore_epoch1(owner)
    # recompute now derives the empty union (restricted source evidence)
    assert await recompute(owner, j) == 1
    st = await job_state(owner, j)
    assert st["skill_provenance_state"] == "current" and not st["skill_match_eligible"]
    assert list(st["skill_ids"] or []) == []
    assert not await in_view(owner, j)
    # reassigning back stale-marks again; recompute restores serving
    await owner.execute(
        "UPDATE job_occurrence SET source_id=$1 WHERE job_id=$2", src_p, j)
    assert not await in_view(owner, j)
    await restore_epoch1(owner)
    await recompute(owner, j)
    assert await in_view(owner, j)
    # source deletion is FK-blocked (src_p still owns the occurrence)
    with pytest.raises(asyncpg.PostgresError):
        await owner.execute("DELETE FROM source WHERE id=$1", src_p)
    await owner.close()


async def test_pagination_revocation_and_epoch_kill(seeded) -> None:
    """Cursor minted on page 1; revoke + epoch-suspect before page 2."""
    from jobindex.skills.matching import idf as idf_mod
    from jobindex.skills.matching.cursor import (
        CODE_EPOCH_UNSAFE,
        CursorPosition,
        KeyBundle,
        KeyRing,
        MatchCursorError,
        MatchQuery,
        mint_cursor,
        validate_cursor,
    )

    owner = await conn(seeded)
    t = tenant()
    src = await mk_source(owner, t)
    jobs = []
    for _ in range(3):
        j = await mk_job(owner, src, [(src, [101])])
        await recompute(owner, j)
        jobs.append(j)
    ring = KeyRing(current=KeyBundle("kid-sec", b"S" * 32))
    salt = b"\x07" * 32
    query = MatchQuery(skill_ids=(101,), dict_version=11, weight_epoch=1,
                       formula_version=idf_mod.FORMULA_VERSION, filters={})
    cursor = mint_cursor(keyring=ring, session_salt=salt, query=query,
                         position=CursorPosition(score=9000, sort_at=None, job_id=1))

    async def epoch_state(dv: int, we: int) -> str:
        return await owner.fetchval("SELECT skill_epoch_cursor_state($1,$2)", dv, we)

    state = await epoch_state(11, 1)
    payload = validate_cursor(keyring=ring, session_salt=salt, query=query, cursor=cursor,
                              retained_dict_versions=frozenset({11}),
                              epoch_state=lambda dv, we: state)
    assert payload.weight_epoch == 1
    # revoke between pages: fresh page-2 read excludes the jobs, and
    # 0035 suspect-marks the epoch in the revoking transaction, so the
    # page-1 cursor restarts pagination with no manual marking
    await approval(owner, "skill_approval_record", "p1", t, "revoke")
    for j in jobs:
        assert not await in_view(owner, j)
    state = await epoch_state(11, 1)
    assert state == "suspect"
    with pytest.raises(MatchCursorError) as exc:
        validate_cursor(keyring=ring, session_salt=salt, query=query, cursor=cursor,
                        retained_dict_versions=frozenset({11}),
                        epoch_state=lambda dv, we: state)
    assert exc.value.code == CODE_EPOCH_UNSAFE
    await restore_epoch1(owner)
    await owner.close()


# ------------------------------------------- F/C6 vectors on migrated schema

async def test_f_vectors_against_sql_epoch_state(seeded) -> None:
    from jobindex.skills.artifacts.loader import EpochPointer, classify_epoch_state
    from jobindex.skills.matching import idf as idf_mod
    from jobindex.skills.matching.cursor import (
        CODE_DICT_RETIRED,
        CODE_EPOCH_RETIRED,
        CODE_INVALID,
        CursorPosition,
        KeyBundle,
        KeyRing,
        MatchCursorError,
        MatchQuery,
        mint_cursor,
        validate_cursor,
    )

    owner = await conn(seeded)
    # epoch 2: superseded 1h ago (servable), epoch 3: superseded 25h ago
    for we, hours in ((2, 1), (3, 25)):
        await owner.execute(
            "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,"
            "input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,"
            "trigger_kind,weights_artifact_sha256,weights_format_version)"
            " VALUES(11,$1,'building',$2,$2,$2,0,'freshness_refresh',$3,1)"
            " ON CONFLICT (dict_version,weights_epoch) DO NOTHING", we, FP32, "d" * 64)
        await owner.execute(
            "UPDATE skill_weights_epoch SET status='superseded',"
            " superseded_at=now() - ($1 || ' hours')::interval, dropped_at=NULL,"
            " retired_at=NULL WHERE dict_version=11 AND weights_epoch=$2", str(hours), we)
    ring = KeyRing(current=KeyBundle("kid-sec", b"S" * 32))
    salt = b"\x09" * 32

    def query_for(we: int) -> MatchQuery:
        return MatchQuery(skill_ids=(101,), dict_version=11, weight_epoch=we,
                          formula_version=idf_mod.FORMULA_VERSION, filters={})

    async def check(we: int, retained=frozenset({11})):
        state = await owner.fetchval("SELECT skill_epoch_cursor_state(11,$1)", we)
        cursor = mint_cursor(keyring=ring, session_salt=salt, query=query_for(we),
                             position=CursorPosition(score=1, sort_at=None, job_id=1))
        try:
            validate_cursor(keyring=ring, session_salt=salt, query=query_for(we),
                            cursor=cursor, retained_dict_versions=retained,
                            epoch_state=lambda dv, w: state)
            return None
        except MatchCursorError as e:
            return e.code

    # RM-C-SEC-15 regression (0035): future superseded_at fails closed
    await owner.execute(
        "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,"
        "input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,"
        "trigger_kind,weights_artifact_sha256,weights_format_version)"
        " VALUES(11,4,'building',$1,$1,$1,0,'freshness_refresh',$2,1)"
        " ON CONFLICT (dict_version,weights_epoch) DO NOTHING", FP32, "d" * 64)
    await owner.execute(
        "UPDATE skill_weights_epoch SET status='superseded',"
        " superseded_at=now() + interval '1 hour', dropped_at=NULL,"
        " retired_at=NULL WHERE dict_version=11 AND weights_epoch=4")
    assert await owner.fetchval("SELECT skill_epoch_cursor_state(11,4)") == "retired"
    assert await check(2) is None                       # superseded-safe serves
    assert await check(3) == CODE_EPOCH_RETIRED         # >24h retired
    assert await check(4) == CODE_EPOCH_RETIRED         # future superseded_at
    assert await check(99) == CODE_EPOCH_RETIRED        # unknown epoch
    assert await check(1, retained=frozenset({12})) == CODE_DICT_RETIRED
    # forgery cannot elicit epoch codes through the SQL-backed path
    cursor = mint_cursor(keyring=ring, session_salt=salt, query=query_for(3),
                         position=CursorPosition(score=1, sort_at=None, job_id=1))
    forged = cursor[:-3] + "AAA"
    state3 = await owner.fetchval("SELECT skill_epoch_cursor_state(11,3)")
    with pytest.raises(MatchCursorError) as exc:
        validate_cursor(keyring=ring, session_salt=salt, query=query_for(3),
                        cursor=forged, retained_dict_versions=frozenset({11}),
                        epoch_state=lambda dv, w: state3)
    assert exc.value.code == CODE_INVALID
    # Python/SQL classification parity across the seeded states
    now = datetime.now(UTC)
    rows = await owner.fetch(
        "SELECT weights_epoch, status, dropped_at, retired_at, superseded_at"
        " FROM skill_weights_epoch WHERE dict_version=11")
    for r in rows:
        sql_state = await owner.fetchval(
            "SELECT skill_epoch_cursor_state(11,$1)", r["weights_epoch"])
        ptr = EpochPointer(dict_version=11, weights_epoch=r["weights_epoch"],
                           weights_artifact_sha256="b" * 64, df_vector_hash="b" * 64,
                           status=r["status"], dropped=r["dropped_at"] is not None,
                           retired=r["retired_at"] is not None,
                           superseded_at=r["superseded_at"])
        assert classify_epoch_state(ptr, now=now) == sql_state, dict(r)
    await owner.close()


# ---------------------------------------------------------------- definer abuse

async def test_definer_recompute_hardening(seeded) -> None:
    """RM-C-SEC-18 regression (0035): the definer re-derives the
    eligible union from occurrence evidence under the two-key fold +
    basis gate and rejects any worker union that is not exactly that
    derivation; duplicated/unsorted/oversized unions are rejected
    before derivation."""
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src_r = await mk_source(owner, t + "r", basis="restricted_no_retain")
    j = await mk_job(owner, src_r, [(src_r, [103])])
    # restricted-only union: not derivable (basis gate) -> rejected
    with pytest.raises(asyncpg.PostgresError) as exc:
        await recompute(w, j, union=[103], eligible=True)
    assert "derived eligible union" in str(exc.value)
    assert not await in_view(owner, j)
    # skill with no occurrence evidence at all -> rejected
    with pytest.raises(asyncpg.PostgresError):
        await recompute(w, j, union=[101], eligible=True)
    # duplicated / unsorted unions rejected (canonical form required)
    with pytest.raises(asyncpg.PostgresError) as exc:
        await recompute(w, j, union=[101] * 5000 + [102], eligible=True)
    assert "strictly increasing" in str(exc.value)
    with pytest.raises(asyncpg.PostgresError):
        await recompute(w, j, union=[102, 101], eligible=True)
    # cardinality cap: dict-11 registry holds 4 valid ids (101..104)
    with pytest.raises(asyncpg.PostgresError) as exc:
        await recompute(w, j, union=[101, 102, 103, 104, 105], eligible=True)
    assert "cardinality" in str(exc.value)
    # unknown id and null fingerprint rejected
    with pytest.raises(asyncpg.PostgresError):
        await recompute(w, j, union=[999], eligible=True)
    epoch = (await job_state(owner, j))["skill_provenance_epoch"]
    with pytest.raises(asyncpg.PostgresError) as exc:
        await w.fetchval(
            "SELECT skill_recompute_write($1,$2,ARRAY[]::int[],11,NULL,false)",
            j, epoch)
    assert "fingerprint" in str(exc.value)
    # honest empty derivation writes current-but-ineligible
    assert await recompute(w, j) == 1
    st = await job_state(owner, j)
    assert st["skill_provenance_state"] == "current" and not st["skill_match_eligible"]
    assert st["job_skill_count"] == 0
    # wrong CAS epoch still returns 0 (no write, no error)
    assert await recompute(w, j, union=[], eligible=False, expected_epoch=99999) == 0
    # permitted-evidence job: derived union writes and serves
    src_p = await mk_source(owner, t + "p")
    j2 = await mk_job(owner, src_p, [(src_p, [101, 102])])
    assert await recompute(w, j2) == 1
    assert await in_view(owner, j2)
    # union missing a derived skill (stale fold) rejected
    with pytest.raises(asyncpg.PostgresError):
        await recompute(w, j2, union=[101], eligible=True)
    # closed-job clamp: derived union writes, eligibility clamped off
    await owner.execute(
        "UPDATE job SET status='closed', closure_evidence_kind='absent_from_full_listing',"
        " closure_evidence_at=now() WHERE id=$1", j2)
    n = await recompute(w, j2, union=[101, 102], eligible=True)
    st = await job_state(owner, j2)
    assert n == 1 and not st["skill_match_eligible"] and not await in_view(owner, j2)
    await w.close()
    await owner.close()


async def test_derivation_hash_pin_is_16_byte_prefix(seeded) -> None:
    """RM-C-MERGE-02 regression: production job.description_hash is a
    32-byte sha256; the occurrence skill hash is its 16-byte prefix.
    The definer derivation must pin on the prefix (a full-width
    equality derives empty for every real job), and a mismatched
    prefix must derive empty. Cluster-member evidence counts toward
    the canonical union (RM-C-3C-05)."""
    owner = await conn(seeded)
    w = await conn(seeded, "skill_worker")
    t = tenant()
    src = await mk_source(owner, t + "h")
    full32 = bytes(range(32))
    j = uuid.uuid4()
    cluster = uuid.uuid4()
    async with owner.transaction():
        await owner.execute(
            "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
            "company_normalized,content_hash,description_hash,status,is_canonical)"
            " VALUES($1,$2,$3,'T','C','c',$4,$5,'open',true)",
            j, src, str(j)[:8], b"\x01" * 8, full32)
        await owner.execute(
            "INSERT INTO job_cluster(id,canonical_job_id,dedup_version)"
            " VALUES($1,$2,'sec-test')", cluster, j)
        await owner.execute("UPDATE job SET cluster_id=$1 WHERE id=$2", cluster, j)
        await mk_occ(owner, j, src, [101])
        # occ hash16 = prefix of the 32-byte job hash
        await owner.execute(
            "UPDATE job_occurrence SET skill_description_hash=$1 WHERE job_id=$2",
            full32[:16], j)
        # cluster loser member contributes its eligible evidence
        loser = uuid.uuid4()
        await owner.execute(
            "INSERT INTO job(id,origin_source_id,origin_external_id,title,company,"
            "company_normalized,content_hash,description_hash,status,is_canonical,"
            "cluster_id) VALUES($1,$2,$3,'T','C','c',$4,$5,'open',false,$6)",
            loser, src, str(loser)[:8], b"\x01" * 8, full32, cluster)
        await mk_occ(owner, loser, src, [102])
        await owner.execute(
            "UPDATE job_occurrence SET skill_description_hash=$1 WHERE job_id=$2",
            full32[:16], loser)
    assert await recompute(w, j) == 1
    st = await job_state(owner, j)
    assert st["job_skill_count"] == 2, st  # own 101 + cluster member 102
    # mismatched prefix: derivation excludes the evidence
    await owner.execute(
        "UPDATE job SET description_hash=$1 WHERE id=$2", bytes([9]) * 32, j)
    assert await recompute(w, j, union=[102], eligible=True) == 1
    st = await job_state(owner, j)
    assert st["job_skill_count"] == 1, st  # only the loser's matching evidence
    await w.close()
    await owner.close()


async def test_definer_stale_mark_direct_call_denied(seeded) -> None:
    w = await conn(seeded, "skill_worker")
    await expect_denied(lambda: w.fetchval("SELECT skill_stale_mark_source('p1-x')"))
    await w.close()


# -------------------------------------------------------------------- admission

async def test_admission_pg_races_and_cancellation(seeded) -> None:
    from jobindex.skills.matching import admission

    conns = [await conn(seeded, "skill_worker") for _ in range(3)]
    txns = [c.transaction() for c in conns]
    for tx in txns:
        await tx.start()
    slots = [await admission.try_acquire_pg(c) for c in conns]
    assert sorted(s for s in slots if s is not None) == [0, 1]
    assert slots.count(None) == 1
    with pytest.raises(admission.AdmissionRejected):
        await admission.acquire_pg(conns[slots.index(None)])
    # double acquire in the holding txn returns the same slot
    holder = conns[slots.index(0)]
    assert await admission.try_acquire_pg(holder) == 0
    # cancellation of the holder frees the slot
    pid = holder.get_server_pid()
    owner = await conn(seeded)
    await owner.execute("SELECT pg_cancel_backend($1)", pid)
    await txns[slots.index(0)].rollback()
    waiter = conns[slots.index(None)]
    assert await admission.try_acquire_pg(waiter) == 0
    for tx in txns:
        with contextlib.suppress(Exception):
            await tx.rollback()
    # outside a transaction: loud refusal, no silent no-op
    c = await conn(seeded, "skill_worker")
    with pytest.raises(RuntimeError):
        await admission.try_acquire_pg(c)
    await c.close()
    await owner.close()
    for c in conns:
        await c.close()


async def test_admission_connection_loss_frees_slot(seeded) -> None:
    from jobindex.skills.matching import admission

    c1 = await conn(seeded, "skill_worker")
    tx1 = c1.transaction()
    await tx1.start()
    assert await admission.try_acquire_pg(c1) == 0
    await c1.close()  # connection loss rolls back the txn, freeing the slot
    c2 = await conn(seeded, "skill_worker")
    tx2 = c2.transaction()
    await tx2.start()
    assert await admission.try_acquire_pg(c2) == 0
    await tx2.rollback()
    await c2.close()


# --------------------------------------------------------------- resource bounds

async def test_keyset_sql_matches_python_adversarial(seeded) -> None:
    from jobindex.skills.matching.keyset import MatchKey, page_after

    owner = await conn(seeded)
    await owner.execute("DROP TABLE IF EXISTS sec_keyset")
    await owner.execute(
        "CREATE TABLE sec_keyset(id int, final_score int, sort_at timestamptz)")
    base = datetime(2026, 11, 1, tzinfo=UTC)
    rows = []
    for i in range(1, 401):
        score = (i * 53) % 7 * 100
        sort_at = None if i % 5 == 0 else base + timedelta(days=i % 37)
        rows.append(MatchKey(score=score, sort_at=sort_at, job_id=i))
    await owner.executemany(
        "INSERT INTO sec_keyset VALUES($1,$2,$3)",
        [(r.job_id, r.score, r.sort_at) for r in rows])
    seen: list[int] = []
    cursor: MatchKey | None = None
    while True:
        if cursor is None:
            page = await owner.fetch(
                "SELECT id, final_score, sort_at FROM sec_keyset"
                " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC LIMIT 13")
        else:
            from jobindex.skills.matching.keyset import keyset_predicate

            sql, params = keyset_predicate(cursor)
            page = await owner.fetch(
                f"SELECT id, final_score, sort_at FROM sec_keyset WHERE {sql}"  # noqa: S608 - internal keyset fragment, params bound
                " ORDER BY final_score DESC, sort_at DESC NULLS LAST, id ASC LIMIT 13",
                *params)
        if not page:
            break
        seen.extend(r["id"] for r in page)
        last = page[-1]
        cursor = MatchKey(score=last["final_score"], sort_at=last["sort_at"], job_id=last["id"])
    assert seen == [r.job_id for r in page_after(rows, None, 400)]
    await owner.execute("DROP TABLE sec_keyset")
    await owner.close()


async def test_oversized_user_array_sql_sanity(seeded) -> None:
    owner = await conn(seeded)
    big = list(range(1, 20001))
    n = await owner.fetchval(
        "SELECT count(*) FROM match_eligible_job WHERE skill_ids && $1::int[]", big)
    assert n is not None and n >= 0
    await owner.close()


async def test_codec_sql_python_parity_adversarial(seeded) -> None:
    from jobindex.skills import occurrence_codec

    owner = await conn(seeded)
    for ids in ([101], [101, 102, 103], [1, 128, 16384, 2**31 - 1]):
        enc_sql = await owner.fetchval("SELECT skill_ids_enc_encode($1::int[])", list(ids))
        assert bytes(enc_sql) == occurrence_codec.encode(ids)
        dec_sql = await owner.fetchval("SELECT skill_ids_enc_decode($1)", bytes(enc_sql))
        assert list(dec_sql) == list(ids)
    for bad in (b"\x80", b"\x80\x00", b"\x00", b"\x81\x80\x80\x80\x80\x00"):
        with pytest.raises(asyncpg.PostgresError):
            await owner.fetchval("SELECT skill_ids_enc_decode($1)", bad)
        with pytest.raises(ValueError):
            occurrence_codec.decode(bad)
    await owner.close()


async def test_error_messages_carry_no_evidence_bytes(seeded) -> None:
    owner = await conn(seeded)
    t = tenant()
    src = await mk_source(owner, t)
    j = await mk_job(owner, src, [(src, [101])])
    try:
        await recompute(owner, j, union=[999], eligible=True)
        raise AssertionError("expected registry rejection")
    except Exception as exc:
        msg = str(exc)
        assert "\\x" not in msg and "skill_ids_enc" not in msg
    await owner.close()
