"""Two-epoch retention (amendment A2): rotation, rollback window, cursors.

Covers design §11: publish E+2 drops E in the same flip; rollback
works inside the window and fails closed beyond it; a cursor pinned
to a dropped epoch restarts (M22) and never re-scores; the loader
refuses dropped epochs even when artefact bytes are still present;
audit evidence (df-vector hash + weights SHA) survives the drop.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from tests.skills.artifacts.conftest import FakePointerStore, make_payload, make_registry

from jobindex.skills.artifacts.loader import (
    EpochPointer,
    SkillFeaturesUnavailable,
    classify_epoch_state,
    load_dictionary,
    load_weights,
)
from jobindex.skills.artifacts.manifest import build_manifest, canonical_json_bytes
from jobindex.skills.artifacts.transitions import (
    RETENTION_EPOCHS,
    EpochRecord,
    StagedEpoch,
    StagedVersion,
    TransitionError,
    retention_drops,
    rollback_epoch,
    stage_and_activate,
    stage_and_publish_epoch,
)
from jobindex.skills.artifacts.weights import derive_weights_artifact
from jobindex.skills.matching.cursor import (
    CODE_EPOCH_RETIRED,
    CursorPosition,
    KeyBundle,
    KeyRing,
    MatchCursorError,
    MatchQuery,
    mint_cursor,
    validate_cursor,
)


def _pointer_for(bundle_dir, manifest_file="manifest_v1.json"):
    """Honest PG pointer for a test bundle (RM-C-SEC-05: pointer mandatory)."""
    from jobindex.skills.artifacts.loader import VersionPointer
    from jobindex.skills.artifacts.manifest import load_manifest_file

    m = load_manifest_file(bundle_dir, manifest_file)
    return VersionPointer(
        dict_version=m.dict_version,
        artifact_sha256=m.artifact_sha256,
        id_registry_sha256=m.id_registry_sha256,
        skill_count=m.counts.skills,
        alias_count=m.counts.aliases,
        mapping_count=m.counts.mappings,
        pending_alias_count=m.counts.pending_aliases,
        gate_q1_count=m.gates.q1_segregated_resolved,
        gate_q6_count=m.gates.q6_ambiguous_forms,
    )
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


def _publish(store: FakePointerStore, epoch: int) -> EpochPointer:
    artifact = derive_weights_artifact(
        {1: 40 + epoch}, SKILLS, dict_version=1, weights_epoch=epoch, eligible_job_count=100
    )
    return stage_and_publish_epoch(
        store,
        StagedEpoch(
            artifact=artifact,
            input_fingerprint_hex="c" * 64,
            permission_fingerprint_hex="d" * 64,
            trigger_kind="freshness_refresh",
            trigger_ref=None,
        ),
    )


# --- rotation ---------------------------------------------------------------


def test_publish_e_plus_2_drops_e(store: FakePointerStore) -> None:
    _activate(store)
    _publish(store, 1)
    _publish(store, 2)
    assert store.retained_epochs(1) == (1, 2)
    _publish(store, 3)
    assert store.epoch_dropped(1, 1)
    assert store.retained_epochs(1) == (2, 3)
    _publish(store, 4)
    assert store.epoch_dropped(1, 2)
    assert store.retained_epochs(1) == (3, 4)
    assert len(store.retained_epochs(1)) == RETENTION_EPOCHS


def test_retention_drops_pure() -> None:
    records = (
        EpochRecord(1, "superseded", superseded_seq=1),
        EpochRecord(2, "superseded", superseded_seq=2),
        EpochRecord(3, "current"),
        EpochRecord(4, "building"),
    )
    assert retention_drops(records, 3) == (1,)


def test_suspect_holds_predecessor_slot() -> None:
    records = (
        EpochRecord(1, "superseded", superseded_seq=1),
        EpochRecord(2, "suspect", pre_suspect_status="current"),
        EpochRecord(3, "current"),
    )
    # Suspect epoch 2 keeps its artefact until §4.2 resolution; epoch 1 drops.
    assert retention_drops(records, 3) == (1,)


def test_unsafe_epoch_dropped_not_predecessor() -> None:
    records = (
        EpochRecord(1, "superseded", superseded_seq=1),
        EpochRecord(2, "unsafe", superseded_seq=2),
        EpochRecord(3, "current"),
    )
    assert retention_drops(records, 3) == (2,)


def test_suspect_then_unsafe_drops_and_frees_slot(store: FakePointerStore) -> None:
    _activate(store)
    _publish(store, 1)
    _publish(store, 2)
    store.mark_suspect(1, 2)  # revocation marks current suspect
    _publish(store, 3)  # recompute publishes; suspect 2 holds predecessor slot
    assert store.retained_epochs(1) == (2, 3)
    store.mark_unsafe(1, 2)  # §4.2: df differ + revocation -> unsafe, artefact dropped
    assert store.epoch_dropped(1, 2)
    assert store.retained_epochs(1) == (3,)


# --- rollback window ----------------------------------------------------------


def test_rollback_within_window_then_publish_drops_former_current(
    store: FakePointerStore,
) -> None:
    _activate(store)
    _publish(store, 1)
    _publish(store, 2)
    _publish(store, 3)  # drops 1; retained {2, 3}
    back = rollback_epoch(store, 1, 2)
    assert back.weights_epoch == 2
    assert store.retained_epochs(1) == (2, 3)  # rollback changes no retention set
    _publish(store, 4)  # 2 -> predecessor, 3 drops
    assert store.retained_epochs(1) == (2, 4)
    assert store.epoch_dropped(1, 3)


def test_rollback_beyond_window_fails_closed(store: FakePointerStore) -> None:
    _activate(store)
    _publish(store, 1)
    _publish(store, 2)
    _publish(store, 3)
    with pytest.raises(TransitionError, match="dropped"):
        rollback_epoch(store, 1, 1)
    current = store.current_epoch(1)
    assert current is not None and current.weights_epoch == 3


# --- cursor expiry / servability ----------------------------------------------


def _pointer(**overrides: object) -> EpochPointer:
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


def test_classify_epoch_state() -> None:
    assert classify_epoch_state(None, now=NOW) == "unknown"
    assert classify_epoch_state(_pointer(status="current"), now=NOW) == "current"
    assert classify_epoch_state(_pointer(), now=NOW) == "superseded_safe"
    assert classify_epoch_state(_pointer(dropped=True), now=NOW) == "retired"
    assert classify_epoch_state(_pointer(retired=True), now=NOW) == "retired"
    assert classify_epoch_state(_pointer(status="suspect"), now=NOW) == "suspect"
    assert classify_epoch_state(_pointer(status="unsafe"), now=NOW) == "unsafe"
    expired = _pointer(superseded_at=NOW - timedelta(hours=24, seconds=1))
    assert classify_epoch_state(expired, now=NOW) == "retired"
    boundary = _pointer(superseded_at=NOW - timedelta(hours=24))
    assert classify_epoch_state(boundary, now=NOW) == "superseded_safe"
    assert classify_epoch_state(_pointer(), now=NOW, dict_retained=False) == "retired"


def test_cursor_on_dropped_epoch_restarts_never_rescores(store: FakePointerStore) -> None:
    _activate(store)
    _publish(store, 1)
    _publish(store, 2)
    keyring = KeyRing(current=KeyBundle(kid="k1", secret=b"s" * 32))
    salt = b"salt" * 8
    query = MatchQuery(
        skill_ids=(1, 2),
        dict_version=1,
        weight_epoch=1,
        formula_version="idf1000_ln_v1",
        filters={"city": "Delhi"},
    )
    cursor = mint_cursor(
        keyring=keyring,
        session_salt=salt,
        query=query,
        position=CursorPosition(score=5000, sort_at=None, job_id=7),
    )

    def epoch_state(dv: int, we: int) -> str:
        return classify_epoch_state(store.epoch_pointer(dv, we), now=NOW)

    # Epoch 1 retained as predecessor: cursor still validates.
    payload = validate_cursor(
        keyring=keyring,
        session_salt=salt,
        query=query,
        cursor=cursor,
        retained_dict_versions=frozenset({1}),
        epoch_state=epoch_state,  # type: ignore[arg-type]
        now=NOW.timestamp(),
    )
    assert payload.weight_epoch == 1

    _publish(store, 3)  # epoch 1 drops
    with pytest.raises(MatchCursorError) as excinfo:
        validate_cursor(
            keyring=keyring,
            session_salt=salt,
            query=query,
            cursor=cursor,
            retained_dict_versions=frozenset({1}),
            epoch_state=epoch_state,  # type: ignore[arg-type]
            now=NOW.timestamp(),
        )
    assert excinfo.value.code == CODE_EPOCH_RETIRED


# --- loader currency / audit evidence ------------------------------------------


def test_loader_refuses_dropped_epoch_even_with_bytes_present(
    store: FakePointerStore, bundle: Path
) -> None:
    _activate(store)
    pointer1 = _publish(store, 1)
    _publish(store, 2)
    _publish(store, 3)  # epoch 1 dropped in PG; bundle bytes still on disk below
    dictionary = load_dictionary(bundle, "manifest_v1.json", pointer=_pointer_for(bundle))
    artifact = derive_weights_artifact(
        {1: 41}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
    )
    (bundle / "weights_v1_e1.json").write_bytes(artifact.canonical_bytes())
    dropped_pointer = store.epoch_pointer(1, 1)
    assert dropped_pointer is not None and dropped_pointer.dropped
    assert dropped_pointer.weights_artifact_sha256 == pointer1.weights_artifact_sha256
    with pytest.raises(SkillFeaturesUnavailable, match="dropped"):
        load_weights(bundle, "weights_v1_e1.json", dictionary=dictionary, epoch=dropped_pointer)


def test_audit_evidence_survives_drop(store: FakePointerStore) -> None:
    _activate(store)
    pointer1 = _publish(store, 1)
    _publish(store, 2)
    _publish(store, 3)
    row = store.epochs[(1, 1)]  # epoch row is permanent (append-only registry)
    assert row["dropped"] is True
    assert row["weights_artifact_sha256"] == pointer1.weights_artifact_sha256
    assert row["df_vector_hash"] == pointer1.df_vector_hash
