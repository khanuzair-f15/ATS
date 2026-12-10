"""Workstream E adversarial battery (offline): S11 artefact loader,
weights verification, bundle confinement, picker enumeration, codec.

Secure-behaviour assertions that fail on the pre-fix code are the
regression tests for RM-C-SEC-02..08 (fixed in this workstream).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bundles import (
    read_manifest,
    synthetic_payload,
    synthetic_registry,
    write_bundle,
    write_weights,
)

from jobindex.skills import occurrence_codec
from jobindex.skills.artifacts.loader import (
    ArtifactGate,
    EpochPointer,
    SkillFeaturesUnavailable,
    VersionPointer,
    load_dictionary,
    load_weights,
)
from jobindex.skills.artifacts.manifest import (
    ArtifactError,
    canonical_json_bytes,
    load_manifest_file,
    read_bundle_file,
    sha256_hex,
)
from jobindex.skills.artifacts.weights import derive_weights_artifact, verify_weights_artifact


def _pointer(bundle_dir: Path, manifest_file: str, **pin_overrides) -> VersionPointer:
    manifest = load_manifest_file(bundle_dir, manifest_file)
    pins = {
        "skill_count": manifest.counts.skills,
        "alias_count": manifest.counts.aliases,
        "mapping_count": manifest.counts.mappings,
        "pending_alias_count": manifest.counts.pending_aliases,
        "gate_q1_count": manifest.gates.q1_segregated_resolved,
        "gate_q6_count": manifest.gates.q6_ambiguous_forms,
    }
    pins.update(pin_overrides)
    return VersionPointer(
        dict_version=manifest.dict_version,
        artifact_sha256=manifest.artifact_sha256,
        id_registry_sha256=manifest.id_registry_sha256,
        **pins,
    )


def _epoch(artifact, **kw) -> EpochPointer:
    return EpochPointer(
        dict_version=artifact.dict_version,
        weights_epoch=artifact.weights_epoch,
        weights_artifact_sha256=artifact.sha256(),
        df_vector_hash=artifact.df_vector_hash,
        **kw,
    )


# ------------------------------------------------------------- dictionary loading

def test_load_with_pointer_ok(bundle_copy) -> None:
    bundle_dir, manifest_file = bundle_copy("v11")
    loaded = load_dictionary(bundle_dir, manifest_file, pointer=_pointer(bundle_dir, manifest_file))
    assert loaded.skill_ids == frozenset({101, 102, 103, 104})


def test_pointer_is_required(bundle_copy) -> None:
    """RM-C-SEC-05: pointer-less load must be impossible (fail-closed)."""
    bundle_dir, manifest_file = bundle_copy("v11")
    with pytest.raises(TypeError):
        load_dictionary(bundle_dir, manifest_file)  # type: ignore[call-arg]


def test_truncated_artefact_refused(bundle_copy) -> None:
    bundle_dir, manifest_file = bundle_copy("v11")
    artifact = bundle_dir / "dictionary_v11.json"
    artifact.write_bytes(artifact.read_bytes()[:100])
    with pytest.raises(ArtifactError):
        load_dictionary(bundle_dir, manifest_file, pointer=_pointer(bundle_dir, manifest_file))


def test_single_byte_flip_refused(bundle_copy) -> None:
    bundle_dir, manifest_file = bundle_copy("v11")
    artifact = bundle_dir / "dictionary_v11.json"
    data = bytearray(artifact.read_bytes())
    data[len(data) // 2] ^= 0x01
    artifact.write_bytes(bytes(data))
    with pytest.raises(ArtifactError):
        load_dictionary(bundle_dir, manifest_file, pointer=_pointer(bundle_dir, manifest_file))


def test_missing_artefact_file_refused(bundle_copy) -> None:
    bundle_dir, manifest_file = bundle_copy("v11")
    (bundle_dir / "dictionary_v11.json").unlink()
    with pytest.raises(ArtifactError):
        load_dictionary(bundle_dir, manifest_file, pointer=_pointer(bundle_dir, manifest_file))


def test_manifest_counts_tamper_refused(bundle_copy) -> None:
    bundle_dir, manifest_file = bundle_copy("v11")
    pointer = _pointer(bundle_dir, manifest_file)
    raw = read_manifest(bundle_dir, manifest_file)
    raw["counts"]["skills"] = 999
    (bundle_dir / manifest_file).write_bytes(canonical_json_bytes(raw))
    with pytest.raises(ArtifactError):
        load_dictionary(bundle_dir, manifest_file, pointer=pointer)


def test_stale_version_pointer_refused(bundle_copy) -> None:
    v11_dir, v11_manifest = bundle_copy("v11")
    v12_dir, v12_manifest = bundle_copy("v12")
    with pytest.raises(SkillFeaturesUnavailable):
        load_dictionary(v11_dir, v11_manifest, pointer=_pointer(v12_dir, v12_manifest))


def test_forged_self_consistent_bundle_refused_by_pointer(bundle_copy, tmp_path) -> None:
    """Attacker rebuilds a self-consistent bundle; PG pointer still refuses."""
    bundle_dir, manifest_file = bundle_copy("v11")
    pointer = _pointer(bundle_dir, manifest_file)
    payload = synthetic_payload(11)
    payload["skills"][0]["label"] = "ForgedLabel"
    forged_dir = tmp_path / "forged"
    forged_manifest = write_bundle(
        forged_dir, canonical_json_bytes(payload),
        canonical_json_bytes(synthetic_registry()), 11)
    with pytest.raises(SkillFeaturesUnavailable):
        load_dictionary(forged_dir, forged_manifest, pointer=pointer)


def test_dishonest_and_partial_pins_refused(bundle_copy) -> None:
    bundle_dir, manifest_file = bundle_copy("v11")
    with pytest.raises(SkillFeaturesUnavailable):
        load_dictionary(bundle_dir, manifest_file,
                        pointer=_pointer(bundle_dir, manifest_file, skill_count=0))
    manifest = load_manifest_file(bundle_dir, manifest_file)
    partial = VersionPointer(
        dict_version=manifest.dict_version,
        artifact_sha256=manifest.artifact_sha256,
        id_registry_sha256=manifest.id_registry_sha256,
        skill_count=manifest.counts.skills,
    )
    with pytest.raises(SkillFeaturesUnavailable):
        load_dictionary(bundle_dir, manifest_file, pointer=partial)


def test_gate_refuses_after_pointer_moves_or_pins_flip(bundle_copy) -> None:
    v11_dir, v11_manifest = bundle_copy("v11")
    v12_dir, v12_manifest = bundle_copy("v12")
    gate = ArtifactGate(v11_dir, v11_manifest)
    gate.reload(_pointer(v11_dir, v11_manifest))
    with pytest.raises(SkillFeaturesUnavailable):
        gate.ensure_current(_pointer(v12_dir, v12_manifest))
    with pytest.raises(SkillFeaturesUnavailable):
        gate.ensure_current(_pointer(v11_dir, v11_manifest, pending_alias_count=7))


def test_mixed_version_weights_refused(bundle_copy) -> None:
    bundle_dir, manifest_file = bundle_copy("v12")
    dictionary = load_dictionary(bundle_dir, manifest_file,
                                 pointer=_pointer(bundle_dir, manifest_file))
    wrong_dict = derive_weights_artifact(
        {101: 5}, dictionary.skill_ids, dict_version=11, weights_epoch=1,
        eligible_job_count=1000)
    (bundle_dir / "weights.json").write_bytes(wrong_dict.canonical_bytes())
    with pytest.raises(SkillFeaturesUnavailable):
        load_weights(bundle_dir, "weights.json", dictionary=dictionary, epoch=_epoch(wrong_dict))
    wrong_epoch = derive_weights_artifact(
        {101: 5}, dictionary.skill_ids, dict_version=12, weights_epoch=9,
        eligible_job_count=1000)
    (bundle_dir / "weights.json").write_bytes(wrong_epoch.canonical_bytes())
    epoch = _epoch(wrong_epoch)
    epoch = EpochPointer(dict_version=12, weights_epoch=3,
                         weights_artifact_sha256=epoch.weights_artifact_sha256,
                         df_vector_hash=epoch.df_vector_hash)
    with pytest.raises(SkillFeaturesUnavailable):
        load_weights(bundle_dir, "weights.json", dictionary=dictionary, epoch=epoch)


def test_suspect_and_dropped_epoch_bytes_refused(bundle_copy) -> None:
    bundle_dir, manifest_file = bundle_copy("v11")
    dictionary = load_dictionary(bundle_dir, manifest_file,
                                 pointer=_pointer(bundle_dir, manifest_file))
    artifact = write_weights(bundle_dir, dictionary.skill_ids, dict_version=11, epoch=1)
    weights_file = "weights/weights_v11_e1.json"
    assert load_weights(bundle_dir, weights_file, dictionary=dictionary,
                        epoch=_epoch(artifact)).weights_epoch == 1
    for kw in ({"status": "suspect"}, {"status": "unsafe"}, {"dropped": True}, {"retired": True}):
        with pytest.raises(SkillFeaturesUnavailable):
            load_weights(bundle_dir, weights_file, dictionary=dictionary,
                         epoch=_epoch(artifact, **kw))


# --------------------------------------------------------------- bundle confinement

def test_bundle_path_traversal_refused(bundle_copy, tmp_path) -> None:
    """RM-C-SEC-02: manifest file names must stay inside the bundle dir."""
    bundle_dir, _manifest_file = bundle_copy("v11")
    outside = tmp_path / "outside.json"
    outside.write_bytes((bundle_dir / "dictionary_v11.json").read_bytes())
    with pytest.raises(ArtifactError):
        read_bundle_file(bundle_dir, "../outside.json")
    with pytest.raises(ArtifactError):
        read_bundle_file(bundle_dir, str(outside))
    with pytest.raises(ArtifactError):
        read_bundle_file(bundle_dir, "sub/../../outside.json")


def test_manifest_traversal_name_refused(bundle_copy) -> None:
    bundle_dir, manifest_file = bundle_copy("v11")
    pointer = _pointer(bundle_dir, manifest_file)
    raw = read_manifest(bundle_dir, manifest_file)
    raw["artifact_file"] = "../dictionary_v11.json"
    (bundle_dir / manifest_file).write_bytes(canonical_json_bytes(raw))
    with pytest.raises(ArtifactError):
        load_dictionary(bundle_dir, manifest_file, pointer=pointer)


def test_oversized_bundle_file_refused(bundle_copy) -> None:
    """RM-C-SEC-03: bundle reads are size-capped before hashing/parsing."""
    bundle_dir, _ = bundle_copy("v11")
    big = bundle_dir / "big.json"
    with big.open("wb") as fh:
        fh.truncate(300 * 1024 * 1024)
    with pytest.raises(ArtifactError):
        read_bundle_file(bundle_dir, "big.json")


def test_duplicate_json_keys_refused(bundle_copy) -> None:
    """RM-C-SEC-04: duplicate keys make parsers disagree; reject outright."""
    bundle_dir, manifest_file = bundle_copy("v11")
    pointer = _pointer(bundle_dir, manifest_file)
    raw = (bundle_dir / manifest_file).read_text()
    dup = raw.replace('"dict_version":11', '"dict_version":99,"dict_version":11', 1)
    assert dup != raw
    (bundle_dir / manifest_file).write_text(dup)
    with pytest.raises(ArtifactError):
        load_dictionary(bundle_dir, manifest_file, pointer=pointer)


def test_deeply_nested_json_refused_cleanly(bundle_copy) -> None:
    """RM-C-SEC-04: nesting bombs surface as ArtifactError, not RecursionError."""
    bundle_dir, manifest_file = bundle_copy("v11")
    pointer = _pointer(bundle_dir, manifest_file)
    (bundle_dir / manifest_file).write_bytes(b'{"a":' * 5000 + b"1" + b"}" * 5000)
    with pytest.raises(ArtifactError):
        load_dictionary(bundle_dir, manifest_file, pointer=pointer)


def test_malformed_payload_types_refused_cleanly(tmp_path) -> None:
    """RM-C-SEC-06: non-int retired_in / non-dict entries -> ArtifactError."""
    payload = synthetic_payload(11)
    payload["skills"][0]["retired_in"] = "never"
    bundle_dir = tmp_path / "badtypes"
    # Build-time refusal is also fail-closed; either stage must raise
    # ArtifactError, never TypeError/AttributeError.
    with pytest.raises(ArtifactError):
        manifest_file = write_bundle(bundle_dir, canonical_json_bytes(payload),
                                     canonical_json_bytes(synthetic_registry()), 11)
        load_dictionary(bundle_dir, manifest_file, pointer=_pointer(bundle_dir, manifest_file))


# ------------------------------------------------------------------ weights verify

def _weights_bytes(**overrides) -> tuple[bytes, str]:
    artifact = derive_weights_artifact({101: 5, 102: 3}, frozenset({101, 102, 103}),
                                       dict_version=11, weights_epoch=1,
                                       eligible_job_count=1000)
    raw = json.loads(artifact.canonical_bytes())
    raw.update(overrides)
    data = canonical_json_bytes(raw)
    return data, sha256_hex(data)


def _verify(data: bytes, sha: str):
    return verify_weights_artifact(data, expected_sha256=sha,
                                   all_skill_ids=frozenset({101, 102, 103}))


def test_weights_happy_path() -> None:
    data, sha = _weights_bytes()
    assert _verify(data, sha).weights_epoch == 1


@pytest.mark.parametrize("overrides", [
    {"eligible_job_count": 0},
    {"eligible_job_count": -5},
    {"eligible_job_count": True},
    {"formula_version": "idf9999"},
    {"format_version": 99},
])
def test_weights_bad_scalars_refused_cleanly(overrides) -> None:
    """RM-C-SEC-07: idf ValueErrors must surface as CorruptArtifactError."""
    data, sha = _weights_bytes(**overrides)
    with pytest.raises(ArtifactError):
        _verify(data, sha)


def test_weights_df_above_n_refused_cleanly() -> None:
    data, sha = _weights_bytes(weights={"101": [5000, 1], "102": [3, 1], "103": [0, 1]})
    with pytest.raises(ArtifactError):
        _verify(data, sha)


def test_weights_negative_and_bool_df_refused() -> None:
    for pair in ([-1, 100], [True, 100], [1.5, 100], ["5", 100]):
        data, sha = _weights_bytes(
            weights={"101": pair, "102": [3, 1], "103": [0, 1]})
        with pytest.raises(ArtifactError):
            _verify(data, sha)


def test_weights_coverage_and_hash_refused() -> None:
    data, sha = _weights_bytes(weights={"101": [5, 1], "102": [3, 1]})
    with pytest.raises(ArtifactError):
        _verify(data, sha)
    data, sha = _weights_bytes(df_vector_hash="0" * 64)
    with pytest.raises(ArtifactError):
        _verify(data, sha)
    data, _ = _weights_bytes()
    with pytest.raises(ArtifactError):
        _verify(data, "f" * 64)


def test_weights_duplicate_keys_and_nesting_refused() -> None:
    data, _ = _weights_bytes()
    dup = data.replace(b'"weights_epoch":1', b'"weights_epoch":9,"weights_epoch":1', 1)
    with pytest.raises(ArtifactError):
        _verify(dup, sha256_hex(dup))
    nested = b'{"a":' * 5000 + b"1" + b"}" * 5000
    with pytest.raises(ArtifactError):
        _verify(nested, sha256_hex(nested))


def test_weights_noncanonical_skill_key_refused() -> None:
    data, sha = _weights_bytes(weights={" 101": [5, 1], "102": [3, 1], "103": [0, 1]})
    with pytest.raises(ArtifactError):
        _verify(data, sha)


# ---------------------------------------------------------------- picker enumeration

def test_picker_excludes_retired_skills(bundle_copy) -> None:
    """RM-C-SEC-08: v12 retires skill 104; its alias must not surface it."""
    bundle_dir, manifest_file = bundle_copy("v12")
    loaded = load_dictionary(bundle_dir, manifest_file,
                             pointer=_pointer(bundle_dir, manifest_file))
    assert loaded.search_labels("perl") == ()
    assert 104 not in {sid for _, sid in loaded.picker_index}
    assert "perl" not in loaded.aliases_by_normalized
    assert loaded.search_labels("rust")[0].skill_id == 105


def test_picker_unknown_and_retired_indistinguishable(bundle_copy) -> None:
    bundle_dir, manifest_file = bundle_copy("v12")
    loaded = load_dictionary(bundle_dir, manifest_file,
                             pointer=_pointer(bundle_dir, manifest_file))
    assert loaded.search_labels("perl") == loaded.search_labels("nonexistent-skill") == ()


# ------------------------------------------------------------------------- codec

def test_codec_adversarial_inputs() -> None:
    assert occurrence_codec.decode(b"") == []
    assert occurrence_codec.decode(occurrence_codec.encode([1, 128, 16384])) == [1, 128, 16384]
    for bad in (b"\x80", b"\x80\x00", b"\x00", b"\x81\x80\x80\x80\x80\x00",
                b"\xff\xff\xff\xff\x7f\x01", b"\x01\x00"):
        with pytest.raises(ValueError):
            occurrence_codec.decode(bad)
    with pytest.raises(TypeError):
        occurrence_codec.decode("not-bytes")  # type: ignore[arg-type]


def test_codec_oversized_input_refused() -> None:
    """RM-C-SEC-09: stored enc bytes are untrusted; decode is capped."""
    with pytest.raises(ValueError):
        occurrence_codec.decode(b"\x01" * 1_000_001)
    assert occurrence_codec.decode(b"\x01" * 1000) == list(range(1, 1001))


def test_codec_encode_rejects_abuse() -> None:
    for bad in ([2, 2], [3, 1], [0], [-1], [2**31], [True]):
        with pytest.raises((TypeError, ValueError)):
            occurrence_codec.encode(bad)


# ------------------------------------------------------------------------ logging

def test_artefact_errors_carry_no_payload_content(bundle_copy, caplog) -> None:
    import logging

    bundle_dir, manifest_file = bundle_copy("v11")
    artifact = bundle_dir / "dictionary_v11.json"
    data = bytearray(artifact.read_bytes())
    data[50] ^= 0xFF
    artifact.write_bytes(bytes(data))
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(ArtifactError) as exc:
            load_dictionary(bundle_dir, manifest_file,
                            pointer=_pointer(bundle_dir, manifest_file))
    rendered = str(exc.value)
    assert "Python" not in rendered and "onet" not in rendered
    assert caplog.records == []
    assert datetime.now(UTC) is not None  # keep datetime import honest
