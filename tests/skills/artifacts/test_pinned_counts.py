"""F-S11-2 closure: PG-pinned counts/gates cross-checked (design §8.1(a)).

Workstream C measured (M24 1b): staging with ``pending_alias_count``
forced to 0 flipped and served 33,222 pending aliases because the
loader never compared recomputed counts against PG pins. These tests
pin the fix: the pointer read carries pinned counts/gates, the loader
compares them against recomputation at load, and flip verification
refuses a dishonest/drifted staged row before the flip.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from tests.skills.artifacts.conftest import FakePointerStore, make_payload, make_registry

from jobindex.skills.artifacts.loader import (
    ArtifactGate,
    SkillFeaturesUnavailable,
    VersionPointer,
    load_dictionary,
)
from jobindex.skills.artifacts.manifest import (
    ArtifactManifest,
    build_manifest,
    canonical_json_bytes,
    load_manifest_file,
)
from jobindex.skills.artifacts.transitions import (
    StagedVersion,
    TransitionError,
    stage_and_activate,
)


def _manifest(dict_version: int = 1, *, pending: bool = False) -> ArtifactManifest:
    return build_manifest(
        canonical_json_bytes(make_payload(dict_version, pending=pending)),
        canonical_json_bytes(make_registry()),
        artifact_file=f"dictionary_v{dict_version}.json",
        id_registry_file="id_registry.json",
    )


def _honest_pointer(manifest: ArtifactManifest) -> VersionPointer:
    return VersionPointer(
        dict_version=manifest.dict_version,
        artifact_sha256=manifest.artifact_sha256,
        id_registry_sha256=manifest.id_registry_sha256,
        skill_count=manifest.counts.skills,
        alias_count=manifest.counts.aliases,
        mapping_count=manifest.counts.mappings,
        pending_alias_count=manifest.counts.pending_aliases,
        gate_q1_count=manifest.gates.q1_segregated_resolved,
        gate_q6_count=manifest.gates.q6_ambiguous_forms,
    )


def _write_bundle(tmp_path: Path, manifest: ArtifactManifest, *, pending: bool) -> Path:
    (tmp_path / manifest.artifact_file).write_bytes(
        canonical_json_bytes(make_payload(manifest.dict_version, pending=pending))
    )
    (tmp_path / "id_registry.json").write_bytes(canonical_json_bytes(make_registry()))
    (tmp_path / "manifest.json").write_bytes(canonical_json_bytes(manifest.to_json_dict()))
    return tmp_path


# --- load-time cross-check -----------------------------------------------------


def test_honest_pins_load(bundle: Path) -> None:
    manifest = load_manifest_file(bundle, "manifest_v1.json")
    loaded = load_dictionary(bundle, "manifest_v1.json", pointer=_honest_pointer(manifest))
    assert loaded.skill_ids == frozenset({1, 2, 3})


def test_forced_zero_pending_pin_refused_at_load(tmp_path: Path) -> None:
    # The C 1b measurement, offline: payload has a pending alias,
    # PG pin forced to 0. Honest instance must refuse to serve.
    manifest = _manifest(pending=True)
    assert manifest.counts.pending_aliases == 1
    bundle_dir = _write_bundle(tmp_path, manifest, pending=True)
    dishonest = replace(_honest_pointer(manifest), pending_alias_count=0)
    with pytest.raises(SkillFeaturesUnavailable, match="pending_alias_count"):
        load_dictionary(bundle_dir, "manifest.json", pointer=dishonest)


@pytest.mark.parametrize(
    ("field", "delta"),
    [
        ("skill_count", 1),
        ("skill_count", -1),
        ("alias_count", 1),
        ("alias_count", -1),
        ("mapping_count", 1),
        ("mapping_count", -1),
        ("pending_alias_count", 1),
    ],
)
def test_count_drift_refused_at_load(bundle: Path, field: str, delta: int) -> None:
    manifest = load_manifest_file(bundle, "manifest_v1.json")
    pointer = _honest_pointer(manifest)
    drifted = replace(pointer, **{field: getattr(pointer, field) + delta})
    with pytest.raises(SkillFeaturesUnavailable, match=field):
        load_dictionary(bundle, "manifest_v1.json", pointer=drifted)


@pytest.mark.parametrize("field", ["gate_q1_count", "gate_q6_count"])
def test_gate_mismatch_refused_at_load(bundle: Path, field: str) -> None:
    manifest = load_manifest_file(bundle, "manifest_v1.json")
    pointer = _honest_pointer(manifest)
    assert getattr(pointer, field) == 0
    drifted = replace(pointer, **{field: 1})
    with pytest.raises(SkillFeaturesUnavailable, match=field):
        load_dictionary(bundle, "manifest_v1.json", pointer=drifted)


def test_partial_pins_refused_at_load(bundle: Path) -> None:
    manifest = load_manifest_file(bundle, "manifest_v1.json")
    pointer = replace(_honest_pointer(manifest), alias_count=None)
    with pytest.raises(SkillFeaturesUnavailable, match="partial"):
        load_dictionary(bundle, "manifest_v1.json", pointer=pointer)


def test_gate_refuses_pin_drift_after_load(bundle: Path) -> None:
    manifest = load_manifest_file(bundle, "manifest_v1.json")
    gate = ArtifactGate(bundle, "manifest_v1.json")
    gate.ensure_current(_honest_pointer(manifest))
    drifted = replace(_honest_pointer(manifest), pending_alias_count=0, skill_count=99)
    with pytest.raises(SkillFeaturesUnavailable, match="pinned counts"):
        gate.ensure_current(drifted)


# --- flip verification ----------------------------------------------------------


def _staged(manifest: ArtifactManifest) -> StagedVersion:
    return StagedVersion(manifest=manifest, build_manifest_sha256="b" * 64, new_skill_ids=())


def test_honest_stage_flips_with_pins(store: FakePointerStore) -> None:
    pointer = stage_and_activate(store, _staged(_manifest()))
    assert pointer.skill_count == 3
    assert pointer.pending_alias_count == 0
    assert store.version_status(1) == "active"


def test_flip_refused_on_count_drift_in_staged_row(store: FakePointerStore) -> None:
    staged = _staged(_manifest())
    store.stage_version(staged)
    store.versions[1]["skill_count"] += 1  # drifted staging write
    with pytest.raises(TransitionError, match="flip refused"):
        stage_and_activate(store, staged)
    assert store.version_status(1) == "building"
    assert store.current_version() is None


def test_flip_refused_on_gate_pin_drift_in_staged_row(store: FakePointerStore) -> None:
    staged = _staged(_manifest())
    store.stage_version(staged)
    store.versions[1]["gate_q6_count"] = 1
    with pytest.raises(TransitionError, match="gate_q6_count"):
        stage_and_activate(store, staged)
    assert store.current_version() is None


def test_flip_refused_forced_zero_pending(store: FakePointerStore) -> None:
    # Pending-alias payload staged dishonestly: PG row forced to 0.
    staged = _staged(_manifest(pending=True))
    store.stage_version(staged)
    store.versions[1]["pending_alias_count"] = 0
    with pytest.raises(TransitionError):
        stage_and_activate(store, staged)
    assert store.version_status(1) == "building"
    assert store.current_version() is None
