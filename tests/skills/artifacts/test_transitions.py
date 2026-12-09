"""Transition/rollback state machine against the in-memory PointerStore."""

from __future__ import annotations

import pytest
from tests.skills.artifacts.conftest import FakePointerStore, make_payload, make_registry

from jobindex.skills.artifacts.manifest import build_manifest, canonical_json_bytes
from jobindex.skills.artifacts.transitions import (
    StagedEpoch,
    StagedVersion,
    TransitionError,
    rollback_epoch,
    rollback_version,
    stage_and_activate,
    stage_and_publish_epoch,
)
from jobindex.skills.artifacts.weights import derive_weights_artifact


def _staged(dict_version: int = 1, *, pending: bool = False) -> StagedVersion:
    manifest = build_manifest(
        canonical_json_bytes(make_payload(dict_version, pending=pending)),
        canonical_json_bytes(make_registry()),
        artifact_file=f"dictionary_v{dict_version}.json",
        id_registry_file="id_registry.json",
    )
    return StagedVersion(
        manifest=manifest,
        build_manifest_sha256="b" * 64,
        new_skill_ids=((1, 1, None, None), (2, 1, None, None), (3, 1, None, None)),
    )


def test_stage_and_activate(store: FakePointerStore) -> None:
    pointer = stage_and_activate(store, _staged(1))
    assert pointer.dict_version == 1
    assert store.version_status(1) == "active"
    assert len(store.registry_rows) == 3


def test_activation_blocked_by_pending_aliases(store: FakePointerStore) -> None:
    with pytest.raises(TransitionError, match="pending-review"):
        stage_and_activate(store, _staged(1, pending=True))
    assert store.current_version() is None


def test_activation_blocked_by_q6(store: FakePointerStore) -> None:
    payload = make_payload()
    payload["aliases"].append(
        {
            "skill_id": 2,
            "surface_form": "py",
            "surface_form_normalized": "py",
            "match_mode": "token",
            "context_rule_ref": None,
            "review_status": "double_reviewed",
            "introduced_in": 1,
            "retired_in": None,
        }
    )
    manifest = build_manifest(
        canonical_json_bytes(payload),
        canonical_json_bytes(make_registry()),
        artifact_file="dictionary_v1.json",
        id_registry_file="id_registry.json",
    )
    staged = StagedVersion(manifest=manifest, build_manifest_sha256="b" * 64, new_skill_ids=())
    with pytest.raises(TransitionError, match="Q6"):
        stage_and_activate(store, staged)


def test_flip_supersedes_previous(store: FakePointerStore) -> None:
    stage_and_activate(store, _staged(1))
    pointer = stage_and_activate(store, _staged(2))
    assert pointer.dict_version == 2
    assert store.version_status(1) == "superseded"
    assert store.version_status(2) == "active"


def test_rollback_version(store: FakePointerStore) -> None:
    stage_and_activate(store, _staged(1))
    stage_and_activate(store, _staged(2))
    pointer = rollback_version(store, 1)
    assert pointer.dict_version == 1
    assert store.version_status(2) == "superseded"


def test_rollback_requires_superseded(store: FakePointerStore) -> None:
    stage_and_activate(store, _staged(1))
    with pytest.raises(TransitionError, match="not 'superseded'"):
        rollback_version(store, 1)
    with pytest.raises(TransitionError, match="not 'superseded'"):
        rollback_version(store, 99)


def test_reactivate_active_refused(store: FakePointerStore) -> None:
    stage_and_activate(store, _staged(1))
    with pytest.raises(TransitionError, match="already staged"):
        stage_and_activate(store, _staged(1))


def _staged_epoch(epoch: int, df: dict[int, int]) -> StagedEpoch:
    artifact = derive_weights_artifact(
        df,
        frozenset({1, 2, 3}),
        dict_version=1,
        weights_epoch=epoch,
        eligible_job_count=100,
    )
    return StagedEpoch(
        artifact=artifact,
        input_fingerprint_hex="c" * 64,
        permission_fingerprint_hex="d" * 64,
        trigger_kind="freshness_refresh",
        trigger_ref=None,
    )


def test_epoch_publish_and_rollback(store: FakePointerStore) -> None:
    stage_and_activate(store, _staged(1))
    pointer = stage_and_publish_epoch(store, _staged_epoch(1, {1: 40}))
    assert pointer.weights_epoch == 1
    pointer2 = stage_and_publish_epoch(store, _staged_epoch(2, {1: 41}))
    assert pointer2.weights_epoch == 2
    assert store.epoch_status(1, 1) == "superseded"
    back = rollback_epoch(store, 1, 1)
    assert back.weights_epoch == 1
    assert back.weights_artifact_sha256 == pointer.weights_artifact_sha256


def test_epoch_rollback_requires_superseded(store: FakePointerStore) -> None:
    stage_and_publish_epoch(store, _staged_epoch(1, {1: 40}))
    with pytest.raises(TransitionError, match="not 'superseded'"):
        rollback_epoch(store, 1, 1)
