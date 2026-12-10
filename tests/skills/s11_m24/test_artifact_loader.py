"""S11 M24 offline proofs against A's artifacts implementation.

Proof 3 (loader half): sha mismatch, truncated file, format_version+1,
missing file -> fail-closed ArtifactError subclasses, no partial
serving. Proof 5 (offline half): artefact inputs are dictionary data
only; extraction over restricted-source postings leaves artefact
hashes unchanged. PG halves live in test_m24_pg.py.
"""

from __future__ import annotations

import hashlib
import json

import pytest

from jobindex.skills.artifacts.loader import load_dictionary, load_weights
from jobindex.skills.artifacts.manifest import (
    CorruptArtifactError,
    IncompatibleFormatError,
    MissingArtifactError,
    load_manifest_file,
)
from jobindex.skills.artifacts.weights import derive_weights_artifact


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


V1_SHA = "3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e"
V2_SHA = "f491ecea44555f888b26e02eab13fbefe233f3df9283da81b30d558d2c40ba03"
PAYLOAD_KEYS = {
    "aliases",
    "counts",
    "dict_version",
    "esco_version",
    "gates",
    "mappings",
    "normalization_version",
    "onet_version",
    "skills",
    "stoplist",
}
EVIDENCE_KEYS = {
    "job_id",
    "occurrence_id",
    "source_id",
    "external_id",
    "description",
    "skill_ids",
    "df_count",
    "weight",
}


def test_real_bundles_load_and_match_pinned_shas(bundles):
    for name, sha, skills in (("v1", V1_SHA, 6309), ("v2", V2_SHA, 6426)):
        bundle_dir, manifest_file = bundles[name]
        loaded = load_dictionary(
            bundle_dir, manifest_file, pointer=_pointer_for(bundle_dir, manifest_file)
        )
        assert loaded.manifest.artifact_sha256 == sha
        assert len(loaded.skills) == skills
    # v2 is the determinism candidate: UNAPPROVED test fixture only.
    manifest = load_manifest_file(bundles["v2"][0], bundles["v2"][1])
    assert manifest.counts.pending_aliases > 0  # DO NOT ACTIVATE stands


def test_sha_mismatch_fails_closed(bundle_copy):
    bundle_dir, manifest_file = bundle_copy("v11")
    artifact = bundle_dir / "dictionary_v11.json"
    data = bytearray(artifact.read_bytes())
    data[50] ^= 0xFF
    artifact.write_bytes(bytes(data))
    with pytest.raises(CorruptArtifactError):
        load_dictionary(bundle_dir, manifest_file, pointer=_pointer_for(bundle_dir, manifest_file))


def test_truncated_artifact_fails_closed(bundle_copy):
    bundle_dir, manifest_file = bundle_copy("v11")
    artifact = bundle_dir / "dictionary_v11.json"
    artifact.write_bytes(artifact.read_bytes()[:200])
    with pytest.raises(CorruptArtifactError):
        load_dictionary(bundle_dir, manifest_file, pointer=_pointer_for(bundle_dir, manifest_file))


def test_format_version_plus_one_is_incompatible(bundle_copy):
    bundle_dir, manifest_file = bundle_copy("v11")
    manifest_path = bundle_dir / manifest_file
    manifest = json.loads(manifest_path.read_bytes())
    manifest["format_version"] += 1
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(IncompatibleFormatError):
        load_dictionary(bundle_dir, manifest_file, pointer=_pointer_for(bundle_dir, manifest_file))


def test_missing_files_fail_closed(bundle_copy):
    for name in ("dictionary_v11.json", "id_registry.json", "manifest_v11.json"):
        bundle_dir, manifest_file = bundle_copy("v11")
        (bundle_dir / name).unlink()
        with pytest.raises(MissingArtifactError):
            load_dictionary(
                bundle_dir, manifest_file, pointer=_pointer_for(bundle_dir, manifest_file)
            )


def test_weights_tamper_fails_closed(bundle_copy):
    from jobindex.skills.artifacts.loader import EpochPointer

    bundle_dir, manifest_file = bundle_copy("v11")
    loaded = load_dictionary(
        bundle_dir, manifest_file, pointer=_pointer_for(bundle_dir, manifest_file)
    )
    artifact = derive_weights_artifact(
        {101: 5}, loaded.skill_ids, dict_version=11, weights_epoch=1, eligible_job_count=30000
    )
    weights_dir = bundle_dir / "weights"
    weights_dir.mkdir()
    path = weights_dir / "weights_v11_e1.json"
    path.write_bytes(artifact.canonical_bytes())
    epoch = EpochPointer(11, 1, artifact.sha256(), artifact.df_vector_hash)
    assert (
        load_weights(
            bundle_dir, "weights/weights_v11_e1.json", dictionary=loaded, epoch=epoch
        ).weights
        == artifact.weights
    )
    # Smuggled non-formula weight: recomputation rejects even before SHA
    # (SHA also breaks; either way fail-closed, never served).
    raw = json.loads(path.read_bytes())
    raw["weights"]["101"] = [5, 999999]
    path.write_text(json.dumps(raw))
    with pytest.raises(CorruptArtifactError):
        load_weights(bundle_dir, "weights/weights_v11_e1.json", dictionary=loaded, epoch=epoch)
    path.unlink()
    with pytest.raises(MissingArtifactError):
        load_weights(bundle_dir, "weights/weights_v11_e1.json", dictionary=loaded, epoch=epoch)


def test_artifact_inputs_are_dictionary_data_only(bundles):
    for name in ("v1", "v2"):
        bundle_dir, _ = bundles[name]
        version = 1 if name == "v1" else 2
        payload = json.loads((bundle_dir / f"dictionary_v{version}.json").read_bytes())
        assert set(payload) == PAYLOAD_KEYS
        for row in payload["skills"][:50] + payload["aliases"][:50]:
            assert not (set(row) & EVIDENCE_KEYS)


def test_restricted_extraction_leaves_artifact_hashes_unchanged(bundles):
    """Extraction evidence never enters artefacts (proof 5, offline)."""
    from jobindex.skills.extraction.dictionary import AliasIndex
    from jobindex.skills.extraction.engine import extract
    from jobindex.skills.extraction.synthetic import build_synthetic_dictionary

    def hashes():
        return {
            name: hashlib.sha256(
                (bundles[name][0] / f"dictionary_v{name[1:]}.json").read_bytes()
            ).hexdigest()
            for name in ("v1", "v2")
        }

    before = hashes()
    index = AliasIndex.from_records(build_synthetic_dictionary())
    evidence = [
        extract(text, index).skill_ids
        for text in (
            "Requirements\n- Python and SQL required. Restricted source posting A.",
            "Requirements\n- React and TypeScript. Restricted source posting B.",
        )
    ]
    assert any(evidence), "synthetic extraction produced no evidence; probe is vacuous"
    assert hashes() == before == {"v1": V1_SHA, "v2": V2_SHA}
