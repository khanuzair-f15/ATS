"""Loader + gate: serve-or-refuse paths (fail-closed matrix, design §5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from jobindex.skills.artifacts.loader import (
    ArtifactGate,
    EpochPointer,
    SkillFeaturesUnavailable,
    VersionPointer,
    load_dictionary,
    load_weights,
)
from jobindex.skills.artifacts.manifest import (
    CorruptArtifactError,
    MissingArtifactError,
    load_manifest_file,
)
from jobindex.skills.artifacts.weights import derive_weights_artifact


def _pointer(bundle: Path) -> VersionPointer:
    manifest = load_manifest_file(bundle, "manifest_v1.json")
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


def test_load_good(bundle: Path) -> None:
    loaded = load_dictionary(bundle, "manifest_v1.json", pointer=_pointer(bundle))
    assert loaded.skill_ids == frozenset({1, 2, 3})
    assert loaded.aliases_by_normalized["py"][0].skill_id == 1


def test_load_missing_file_refuses(bundle: Path) -> None:
    (bundle / "id_registry.json").unlink()
    with pytest.raises(MissingArtifactError):
        load_dictionary(bundle, "manifest_v1.json", pointer=_pointer(bundle))


def test_load_corrupt_file_refuses(bundle: Path) -> None:
    data = (bundle / "dictionary_v1.json").read_bytes()
    (bundle / "dictionary_v1.json").write_bytes(data.replace(b"Python", b"Pyth0n", 1))
    with pytest.raises(CorruptArtifactError):
        load_dictionary(bundle, "manifest_v1.json", pointer=_pointer(bundle))


def test_load_pointer_mismatch_refuses(bundle: Path) -> None:
    pointer = _pointer(bundle)
    stale = VersionPointer(
        dict_version=pointer.dict_version,
        artifact_sha256="f" * 64,
        id_registry_sha256=pointer.id_registry_sha256,
    )
    with pytest.raises(SkillFeaturesUnavailable):
        load_dictionary(bundle, "manifest_v1.json", pointer=stale)


def test_gate_serves_current_then_refuses_outdated(bundle: Path) -> None:
    gate = ArtifactGate(bundle, "manifest_v1.json")
    pointer = _pointer(bundle)
    loaded = gate.ensure_current(pointer)
    assert gate.ensure_current(pointer) is loaded
    newer = VersionPointer(
        dict_version=2,
        artifact_sha256="a" * 64,
        id_registry_sha256=pointer.id_registry_sha256,
    )
    with pytest.raises(SkillFeaturesUnavailable, match="reload required"):
        gate.ensure_current(newer)
    # The pinned snapshot is untouched: in-flight ops keep their version.
    assert gate.snapshot is loaded


def test_gate_reload_to_newer_pointer(bundle: Path, tmp_path: Path) -> None:
    gate = ArtifactGate(bundle, "manifest_v1.json")
    gate.ensure_current(_pointer(bundle))
    # Simulate a v2 bundle replacing the manifest file in place.
    from tests.skills.artifacts.conftest import make_payload, make_registry

    from jobindex.skills.artifacts.manifest import build_manifest, canonical_json_bytes

    payload2 = make_payload(dict_version=2)
    payload2_bytes = canonical_json_bytes(payload2)
    registry_bytes = canonical_json_bytes(make_registry())
    manifest2 = build_manifest(
        payload2_bytes,
        registry_bytes,
        artifact_file="dictionary_v2.json",
        id_registry_file="id_registry.json",
    )
    (bundle / "dictionary_v2.json").write_bytes(payload2_bytes)
    (bundle / "manifest_v1.json").write_bytes(canonical_json_bytes(manifest2.to_json_dict()))
    pointer2 = VersionPointer(
        2,
        manifest2.artifact_sha256,
        manifest2.id_registry_sha256,
        skill_count=manifest2.counts.skills,
        alias_count=manifest2.counts.aliases,
        mapping_count=manifest2.counts.mappings,
        pending_alias_count=manifest2.counts.pending_aliases,
        gate_q1_count=manifest2.gates.q1_segregated_resolved,
        gate_q6_count=manifest2.gates.q6_ambiguous_forms,
    )
    loaded2 = gate.reload(pointer2)
    assert loaded2.manifest.dict_version == 2
    assert gate.ensure_current(pointer2) is loaded2


def test_picker_prefix_then_substring(bundle: Path) -> None:
    loaded = load_dictionary(bundle, "manifest_v1.json", pointer=_pointer(bundle))
    assert [s.label for s in loaded.search_labels("py")] == ["Python"]
    assert [s.label for s in loaded.search_labels("sql")] == ["SQL"]
    assert [s.label for s in loaded.search_labels("thing")] == ["Coined Thing"]
    assert loaded.search_labels("") == ()
    assert loaded.search_labels("zzz") == ()
    assert len(loaded.search_labels("s", limit=1)) == 1


def _stage_weights(bundle: Path, *, epoch: int = 1, n: int = 100) -> EpochPointer:
    loaded = load_dictionary(bundle, "manifest_v1.json", pointer=_pointer(bundle))
    artifact = derive_weights_artifact(
        {1: 40, 2: 5},
        loaded.skill_ids,
        dict_version=1,
        weights_epoch=epoch,
        eligible_job_count=n,
    )
    (bundle / f"weights_v1_e{epoch}.json").write_bytes(artifact.canonical_bytes())
    return EpochPointer(
        dict_version=1,
        weights_epoch=epoch,
        weights_artifact_sha256=artifact.sha256(),
        df_vector_hash=artifact.df_vector_hash,
    )


def test_load_weights_good(bundle: Path) -> None:
    loaded = load_dictionary(bundle, "manifest_v1.json", pointer=_pointer(bundle))
    pointer = _stage_weights(bundle)
    weights = load_weights(bundle, "weights_v1_e1.json", dictionary=loaded, epoch=pointer)
    assert set(weights.weights) == {1, 2, 3}
    assert weights.df_counts[3] == 0  # zero-df completeness


def test_load_weights_wrong_epoch_refuses(bundle: Path) -> None:
    loaded = load_dictionary(bundle, "manifest_v1.json", pointer=_pointer(bundle))
    pointer = _stage_weights(bundle, epoch=1)
    wrong = EpochPointer(1, 2, pointer.weights_artifact_sha256, pointer.df_vector_hash)
    with pytest.raises(SkillFeaturesUnavailable, match="epoch"):
        load_weights(bundle, "weights_v1_e1.json", dictionary=loaded, epoch=wrong)


def test_load_weights_corrupt_refuses(bundle: Path) -> None:
    loaded = load_dictionary(bundle, "manifest_v1.json", pointer=_pointer(bundle))
    pointer = _stage_weights(bundle)
    raw = json.loads((bundle / "weights_v1_e1.json").read_text())
    raw["weights"]["1"][1] += 1  # tamper a weight, keep sha stale
    (bundle / "weights_v1_e1.json").write_text(json.dumps(raw))
    with pytest.raises(CorruptArtifactError):
        load_weights(bundle, "weights_v1_e1.json", dictionary=loaded, epoch=pointer)
