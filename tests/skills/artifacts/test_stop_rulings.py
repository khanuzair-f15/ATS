"""A4 STOP-item rulings (design §12.4): STOP-1/2/3 implementation tests.

STOP-1: servability/epoch-state checks read PG fresh at validation
time; a pointer TTL covers dictionary-version propagation only.
STOP-2: publish is blocked pre-flip while unresolved suspects would
leave >2 retained artefacts after the flip.
STOP-3: spec-SQL ``skill_epoch_cursor_state`` includes the
dictionary-retention check, at parity with Python
``classify_epoch_state`` (PG16 smoke below, disposable cluster only).
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import pytest
from tests.skills.artifacts.conftest import FakePointerStore, make_payload, make_registry

from jobindex.skills.artifacts.loader import EpochPointer, classify_epoch_state
from jobindex.skills.artifacts.manifest import build_manifest, canonical_json_bytes
from jobindex.skills.artifacts.transitions import (
    EpochRecord,
    PublishBlocked,
    StagedEpoch,
    StagedVersion,
    publish_blocking_suspects,
    retained_after_publish,
    stage_and_activate,
    stage_and_publish_epoch,
)
from jobindex.skills.artifacts.weights import derive_weights_artifact

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
SKILLS = frozenset({1, 2, 3})


def _activate(store: FakePointerStore) -> None:
    manifest = build_manifest(
        canonical_json_bytes(make_payload(1)),
        canonical_json_bytes(make_registry()),
        artifact_file="dictionary_v1.json",
        id_registry_file="id_registry.json",
    )
    stage_and_activate(
        store,
        StagedVersion(manifest=manifest, build_manifest_sha256="b" * 64, new_skill_ids=()),
    )


def _staged_epoch(epoch: int) -> StagedEpoch:
    artifact = derive_weights_artifact(
        {1: 40 + epoch}, SKILLS, dict_version=1, weights_epoch=epoch, eligible_job_count=100
    )
    return StagedEpoch(
        artifact=artifact,
        input_fingerprint_hex="c" * 64,
        permission_fingerprint_hex="d" * 64,
        trigger_kind="freshness_refresh",
        trigger_ref=None,
    )


def _publish(store: FakePointerStore, epoch: int) -> EpochPointer:
    return stage_and_publish_epoch(store, _staged_epoch(epoch))


# --- STOP-2: pre-flip publish guard -------------------------------------------


def test_publish_blocking_suspects_pure() -> None:
    two_suspects = (
        EpochRecord(1, "suspect", pre_suspect_status="superseded", superseded_seq=1),
        EpochRecord(2, "suspect", pre_suspect_status="current"),
        EpochRecord(3, "building"),
    )
    assert retained_after_publish(two_suspects, 3) == (1, 2, 3)
    assert publish_blocking_suspects(two_suspects, 3) == (1, 2)

    lone_slot_holder = (
        EpochRecord(1, "superseded", superseded_seq=1),
        EpochRecord(2, "suspect", pre_suspect_status="current"),
        EpochRecord(3, "building"),
    )
    # Slot-holder semantics unchanged: lone was-current suspect holds
    # the predecessor slot; epoch 1 drops; publish not blocked.
    assert retained_after_publish(lone_slot_holder, 3) == (2, 3)
    assert publish_blocking_suspects(lone_slot_holder, 3) == ()

    suspect_plus_predecessor = (
        EpochRecord(1, "suspect", pre_suspect_status="superseded", superseded_seq=1),
        EpochRecord(2, "current"),
        EpochRecord(3, "building"),
    )
    # Flip makes 2 the predecessor; suspect 1 is never dropped -> 3.
    assert retained_after_publish(suspect_plus_predecessor, 3) == (1, 2, 3)
    assert publish_blocking_suspects(suspect_plus_predecessor, 3) == (1,)

    no_suspects = (
        EpochRecord(1, "superseded", superseded_seq=1),
        EpochRecord(2, "current"),
        EpochRecord(3, "building"),
    )
    assert publish_blocking_suspects(no_suspects, 3) == ()


def test_publish_blocked_with_two_suspects_then_clear_unblocks(
    store: FakePointerStore,
) -> None:
    _activate(store)
    _publish(store, 1)
    _publish(store, 2)
    # M22 §4.2 revocation: current + servable predecessor suspect.
    store.mark_suspect(1, 2)
    store.mark_suspect(1, 1)
    with pytest.raises(PublishBlocked) as excinfo:
        _publish(store, 3)
    assert excinfo.value.suspects == (1, 2)
    # Nothing flipped: epoch 3 stays staged, suspects untouched.
    assert store.epoch_status(1, 3) == "building"
    assert store.current_epoch(1) is None
    assert store.retained_epochs(1) == (1, 2)
    assert store.epoch_status(1, 2) == "suspect"

    store.clear_suspect(1, 1)  # resolve one suspect -> publish proceeds
    pointer = _publish(store, 3)
    assert pointer.weights_epoch == 3
    # Suspect 2 still holds the predecessor slot; cleared epoch 1 drops.
    assert store.retained_epochs(1) == (2, 3)
    assert store.epoch_status(1, 2) == "suspect"
    assert not store.epoch_dropped(1, 2)
    assert store.epoch_dropped(1, 1)


def test_publish_blocked_then_unsafe_unblocks(store: FakePointerStore) -> None:
    _activate(store)
    _publish(store, 1)
    _publish(store, 2)
    store.mark_suspect(1, 2)
    store.mark_suspect(1, 1)
    with pytest.raises(PublishBlocked):
        _publish(store, 3)
    store.mark_unsafe(1, 2)  # unsafe drops the artefact, freeing the slot
    pointer = _publish(store, 3)
    assert pointer.weights_epoch == 3
    assert store.retained_epochs(1) == (1, 3)  # suspect 1 holds the slot


def test_single_suspect_publish_still_proceeds(store: FakePointerStore) -> None:
    _activate(store)
    _publish(store, 1)
    _publish(store, 2)
    store.mark_suspect(1, 2)
    pointer = _publish(store, 3)
    assert pointer.weights_epoch == 3
    assert store.retained_epochs(1) == (2, 3)


# --- STOP-1: fresh-read servability --------------------------------------------


def test_servability_reads_fresh_pointer_no_ttl_window(store: FakePointerStore) -> None:
    _activate(store)
    _publish(store, 1)
    fresh = store.epoch_pointer(1, 1)
    assert classify_epoch_state(fresh, now=NOW) == "current"
    store.mark_suspect(1, 1)  # revocation commit
    # The very next validation reads PG fresh: suspect immediately,
    # no TTL window in which the stale 'current' reading serves.
    fresh = store.epoch_pointer(1, 1)
    assert classify_epoch_state(fresh, now=NOW) == "suspect"
    store.mark_unsafe(1, 1)
    fresh = store.epoch_pointer(1, 1)
    assert classify_epoch_state(fresh, now=NOW) == "unsafe"


def test_dict_retention_is_fresh_input_to_classification() -> None:
    pointer = EpochPointer(
        dict_version=1,
        weights_epoch=2,
        weights_artifact_sha256="a" * 64,
        df_vector_hash="e" * 64,
        status="superseded",
        superseded_at=NOW - timedelta(hours=1),
    )
    assert classify_epoch_state(pointer, now=NOW, dict_retained=True) == "superseded_safe"
    # Dictionary retired in PG -> the same epoch row restarts fail-closed.
    assert classify_epoch_state(pointer, now=NOW, dict_retained=False) == "retired"


# --- STOP-3: Python classification matrix (SQL parity asserted on PG16) --------


def test_classify_matrix_for_sql_parity() -> None:
    def ptr(**overrides: object) -> EpochPointer:
        base: dict[str, object] = {
            "dict_version": 1,
            "weights_epoch": 2,
            "weights_artifact_sha256": "a" * 64,
            "df_vector_hash": "e" * 64,
            "status": "superseded",
            "superseded_at": NOW - timedelta(hours=1),
        }
        base.update(overrides)
        return EpochPointer(**base)  # type: ignore[arg-type]

    assert classify_epoch_state(ptr(status="current"), now=NOW) == "current"
    assert classify_epoch_state(ptr(), now=NOW) == "superseded_safe"
    assert classify_epoch_state(ptr(dropped=True), now=NOW) == "retired"
    assert classify_epoch_state(ptr(status="suspect"), now=NOW) == "suspect"
    assert classify_epoch_state(ptr(status="unsafe"), now=NOW) == "unsafe"
    # Retired dictionary retires current/superseded epochs alike...
    assert classify_epoch_state(ptr(status="current"), now=NOW, dict_retained=False) == "retired"
    assert classify_epoch_state(ptr(), now=NOW, dict_retained=False) == "retired"
    # ...but suspect/unsafe outrank dict-retired (SQL check order).
    assert classify_epoch_state(ptr(status="suspect"), now=NOW, dict_retained=False) == "suspect"
    assert classify_epoch_state(ptr(status="unsafe"), now=NOW, dict_retained=False) == "unsafe"
    assert classify_epoch_state(ptr(status="building"), now=NOW) == "unknown"
    assert classify_epoch_state(None, now=NOW) == "unknown"


# --- STOP-3 (+ STOP-2 SQL guard): PG16 smoke, disposable cluster only ----------

_PROTECTED_DBS = {"jobindex", "postgres", "template0", "template1", "q26_deployment_125k"}
_SCHEMA_SQL = (
    Path(__file__).resolve().parents[3]
    / "plans/track-c-resume-matching/c7-gate3-entry/s11/design/s11_schema.sql"
)


def _smoke_dsn() -> str:
    dsn = os.getenv("S11_PG16_SMOKE_DSN", "").strip()
    if not dsn:
        pytest.skip("S11_PG16_SMOKE_DSN not set (disposable PG16 smoke only)")
    parsed = urlparse(dsn)
    if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        pytest.fail(f"refusing non-loopback database host {parsed.hostname!r}")
    dbname = parsed.path.lstrip("/")
    if dbname in _PROTECTED_DBS or dbname.startswith("trackd2"):
        pytest.fail(f"refusing protected database {dbname!r}")
    return dsn.replace("postgresql+asyncpg://", "postgresql://", 1)


_EPOCH_INSERT = (
    "INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,"
    " pre_suspect_status, input_fingerprint, permission_fingerprint,"
    " df_vector_hash, eligible_job_count, weights_artifact_sha256,"
    " weights_format_version, trigger_kind, superseded_at, suspect_at,"
    " unsafe_at, dropped_at)"
    " VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)"
)


def _epoch_insert(dict_version: int, epoch: int, status: str, **extra: object) -> tuple[str, tuple]:
    args = (
        dict_version,
        epoch,
        status,
        extra.get("pre_suspect_status"),
        b"\x01" * 32,
        b"\x02" * 32,
        b"\x03" * 32,
        100,
        "a" * 64,
        1,
        "freshness_refresh",
        extra.get("superseded_at"),
        extra.get("suspect_at"),
        extra.get("unsafe_at"),
        extra.get("dropped_at"),
    )
    return _EPOCH_INSERT, args


def test_pg16_cursor_state_parity_and_publish_guard(tmp_path: Path) -> None:
    """Python classify_epoch_state == SQL skill_epoch_cursor_state.

    Covers current / predecessor / dropped / suspect / unsafe /
    retired-dict, plus the STOP-2 publish-guard trigger, the
    F-S11-3 publication fold-by-recorded_seq, and an F-S11-2
    end-to-end replication of C's forced-zero pending probe.
    Runs only against a disposable loopback PG16 (S11_PG16_SMOKE_DSN).
    """
    import asyncio

    import asyncpg

    dsn = _smoke_dsn()
    # Strip psql meta-commands (\set ...) for asyncpg execution.
    schema_sql = "\n".join(
        line
        for line in _SCHEMA_SQL.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("\\")
    )
    now = datetime.now(UTC)
    hour_ago = now - timedelta(hours=1)

    async def run() -> None:
        conn = await asyncpg.connect(dsn)
        try:
            await conn.execute(schema_sql)
            for dv, status in ((1, "active"), (2, "superseded")):
                await conn.execute(
                    "INSERT INTO skill_dictionary_version (dict_version, status,"
                    " normalization_version, build_manifest_sha256, artifact_sha256,"
                    " id_registry_sha256, artifact_format_version, skill_count,"
                    " alias_count, mapping_count, pending_alias_count, gate_q1_count,"
                    " gate_q6_count, activated_at, superseded_at)"
                    " VALUES ($1,$2,1,$3,$3,$3,1,3,4,3,0,0,0,now(),"
                    " CASE WHEN $2='superseded' THEN now() END)",
                    dv, status, "b" * 64,
                )
            # dict 1: current 3, predecessor 2, dropped 1, suspect 4, unsafe 5.
            rows = [
                _epoch_insert(1, 3, "current"),
                _epoch_insert(1, 2, "superseded", superseded_at=hour_ago),
                _epoch_insert(1, 1, "superseded", superseded_at=hour_ago, dropped_at=now),
                _epoch_insert(1, 4, "suspect", pre_suspect_status="superseded",
                              superseded_at=hour_ago, suspect_at=now),
                _epoch_insert(1, 5, "unsafe", unsafe_at=now, dropped_at=now),
                # dict 2 (retired below): superseded inside 24 h — the STOP-3 case.
                _epoch_insert(2, 1, "superseded", superseded_at=hour_ago),
            ]
            for sql, args in rows:
                await conn.execute(sql, *args)
            await conn.execute(
                "UPDATE skill_dictionary_version SET status='retired', retired_at=now()"
                " WHERE dict_version=2"
            )

            async def sql_state(dv: int, we: int) -> str:
                return await conn.fetchval(
                    "SELECT skill_epoch_cursor_state($1,$2,$3)", dv, we, now
                )

            def py_state(dv: int, we: int, status: str, **kw: object) -> str:
                pointer = EpochPointer(
                    dict_version=dv,
                    weights_epoch=we,
                    weights_artifact_sha256="a" * 64,
                    df_vector_hash="e" * 64,
                    status=status,
                    **kw,  # type: ignore[arg-type]
                )
                return classify_epoch_state(pointer, now=now, dict_retained=(dv == 1))

            cases = [
                (1, 3, "current", {}),
                (1, 2, "superseded", {"superseded_at": hour_ago}),
                (1, 1, "superseded", {"superseded_at": hour_ago, "dropped": True}),
                (1, 4, "suspect", {"superseded_at": hour_ago}),
                (1, 5, "unsafe", {"dropped": True}),
                (2, 1, "superseded", {"superseded_at": hour_ago}),  # retired dict
            ]
            expected = ["current", "superseded_safe", "retired", "suspect", "unsafe", "retired"]
            for (dv, we, status, kw), want in zip(cases, expected, strict=True):
                assert await sql_state(dv, we) == want, f"SQL ({dv},{we})"
                assert py_state(dv, we, status, **kw) == want, f"Python ({dv},{we})"
            assert await sql_state(1, 99) == "unknown"

            # STOP-2 SQL guard: dict 1 now has suspect 4 + predecessor 2
            # + current 3; publishing 6 would retain {6,4,3} -> blocked.
            sql, args = _epoch_insert(1, 6, "building")
            await conn.execute(sql, *args)
            with pytest.raises(asyncpg.PostgresError, match="publish blocked"):
                async with conn.transaction():
                    await conn.execute(
                        "UPDATE skill_weights_epoch SET status='superseded',"
                        " superseded_at=now() WHERE dict_version=1 AND status='current'"
                    )
                    await conn.execute(
                        "UPDATE skill_weights_epoch SET status='current'"
                        " WHERE dict_version=1 AND weights_epoch=6"
                    )
            # Resolve the suspect (unsafe -> dropped) and the flip lands.
            await conn.execute(
                "UPDATE skill_weights_epoch SET status='unsafe', unsafe_at=now()"
                " WHERE dict_version=1 AND weights_epoch=4"
            )
            async with conn.transaction():
                await conn.execute(
                    "UPDATE skill_weights_epoch SET status='superseded',"
                    " superseded_at=now() WHERE dict_version=1 AND status='current'"
                )
                await conn.execute(
                    "UPDATE skill_weights_epoch SET status='current'"
                    " WHERE dict_version=1 AND weights_epoch=6"
                )
            retained = await conn.fetchval(
                "SELECT count(*) FROM skill_weights_epoch WHERE dict_version=1"
                " AND dropped_at IS NULL AND status IN ('current','superseded','suspect')"
            )
            assert retained == 2

            # F-S11-3: publication fold by recorded_seq. Tied stamps,
            # approve recorded first with a HIGH uuid, revoke second
            # with a LOW uuid: the retired (decided_at, recorded_at,
            # id) fold picks 'approve'; recorded_seq picks 'revoke'.
            await conn.execute(
                "INSERT INTO platform (key, display_name, family)"
                " VALUES ('gh','Greenhouse','ats')"
            )
            tied = now
            await conn.execute(
                "INSERT INTO publication_approval_record (id, platform_key,"
                " tenant_key, source_key, decision, decided_by, decided_at,"
                " evidence_ref, rationale, recorded_at) VALUES"
                " ('ffffffff-ffff-ffff-ffff-ffffffffffff','gh','t1','s1',"
                " 'approve','op',$1,'ev','r',$1),"
                " ('00000000-0000-0000-0000-000000000001','gh','t1','s1',"
                " 'revoke','op',$1,'ev','r',$1)",
                tied,
            )
            by_seq = await conn.fetchval(
                "SELECT decision FROM publication_approval_record"
                " WHERE source_key='s1' ORDER BY recorded_seq DESC LIMIT 1"
            )
            by_old_fold = await conn.fetchval(
                "SELECT decision FROM publication_approval_record"
                " WHERE source_key='s1'"
                " ORDER BY decided_at DESC, recorded_at DESC, id DESC LIMIT 1"
            )
            assert by_seq == "revoke"
            assert by_old_fold == "approve"  # the F-C7-1 defect, for contrast
            with pytest.raises(asyncpg.PostgresError, match="append-only"):
                await conn.execute(
                    "UPDATE publication_approval_record SET decision='approve'"
                    " WHERE source_key='s1'"
                )

            # F-S11-2 end-to-end: C's forced-zero pending probe shape.
            # Stage dict v3 (payload has a pending alias) with PG pins
            # forced to 0; the PG guard flips it (it trusts pins),
            # but an honest instance reading the pin-carrying pointer
            # must refuse to serve.
            from dataclasses import replace as _replace

            from jobindex.skills.artifacts.loader import (
                SkillFeaturesUnavailable,
                VersionPointer,
                load_dictionary,
            )
            from jobindex.skills.artifacts.manifest import (
                build_manifest,
                canonical_json_bytes,
            )

            manifest3 = build_manifest(
                canonical_json_bytes(make_payload(3, pending=True)),
                canonical_json_bytes(make_registry()),
                artifact_file="dictionary_v3.json",
                id_registry_file="id_registry.json",
            )
            assert manifest3.counts.pending_aliases == 1
            (tmp_path / "dictionary_v3.json").write_bytes(
                canonical_json_bytes(make_payload(3, pending=True))
            )
            (tmp_path / "id_registry.json").write_bytes(
                canonical_json_bytes(make_registry())
            )
            (tmp_path / "manifest_v3.json").write_bytes(
                canonical_json_bytes(manifest3.to_json_dict())
            )
            await conn.execute(
                "INSERT INTO skill_dictionary_version (dict_version, status,"
                " normalization_version, build_manifest_sha256, artifact_sha256,"
                " id_registry_sha256, artifact_format_version, skill_count,"
                " alias_count, mapping_count, pending_alias_count, gate_q1_count,"
                " gate_q6_count) VALUES (3,'building',1,$1,$2,$3,1,$4,$5,$6,0,0,0)",
                "b" * 64,
                manifest3.artifact_sha256,
                manifest3.id_registry_sha256,
                manifest3.counts.skills,
                manifest3.counts.aliases,
                manifest3.counts.mappings,
            )
            async with conn.transaction():
                await conn.execute(
                    "UPDATE skill_dictionary_version SET status='superseded',"
                    " superseded_at=now() WHERE status='active'"
                )
                await conn.execute(
                    "UPDATE skill_dictionary_version SET status='active',"
                    " activated_at=now() WHERE dict_version=3"
                )
            row = await conn.fetchrow(
                "SELECT dict_version, artifact_sha256, id_registry_sha256,"
                " skill_count, alias_count, mapping_count, pending_alias_count,"
                " gate_q1_count, gate_q6_count FROM skill_dictionary_version"
                " WHERE status='active'"
            )
            pointer3 = VersionPointer(**dict(row))
            assert pointer3.pending_alias_count == 0  # dishonest pin landed
            with pytest.raises(SkillFeaturesUnavailable, match="pending_alias_count"):
                load_dictionary(tmp_path, "manifest_v3.json", pointer=pointer3)
            # Honest pins for the same bytes load fine (pins, not the
            # payload, were the lie).
            honest3 = _replace(pointer3, pending_alias_count=1)
            loaded3 = load_dictionary(tmp_path, "manifest_v3.json", pointer=honest3)
            assert loaded3.manifest.counts.pending_aliases == 1
        finally:
            await conn.close()

    asyncio.run(run())
