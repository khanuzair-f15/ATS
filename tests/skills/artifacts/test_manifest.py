"""Manifest build/verify: good, corrupt, missing, incompatible, ID stability."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from tests.skills.artifacts.conftest import make_payload, make_registry, write_json

from jobindex.skills.artifacts.manifest import (
    CorruptArtifactError,
    IdStabilityError,
    IncompatibleFormatError,
    MissingArtifactError,
    ValidationError,
    build_manifest,
    canonical_json_bytes,
    load_manifest_file,
    sha256_hex,
    verify_manifest,
)


def _build(payload=None, registry=None):
    return build_manifest(
        canonical_json_bytes(payload if payload is not None else make_payload()),
        canonical_json_bytes(registry if registry is not None else make_registry()),
        artifact_file="dictionary_v1.json",
        id_registry_file="id_registry.json",
    )


def test_build_manifest_counts_and_gates() -> None:
    manifest = _build()
    assert manifest.dict_version == 1
    assert manifest.counts.skills == 3
    assert manifest.counts.aliases == 4
    assert manifest.counts.mappings == 3
    assert manifest.counts.pending_aliases == 0
    assert manifest.counts.registry_ids == 4
    assert manifest.gates.q1_segregated_resolved == 0
    assert manifest.gates.q6_ambiguous_forms == 0
    assert set(manifest.licence_refs) == {"CC-BY-4.0", "CC-BY-SA-4.0", "JobIndex-original"}


def test_pending_aliases_counted() -> None:
    manifest = _build(make_payload(pending=True))
    assert manifest.counts.pending_aliases == 1


def test_verify_good() -> None:
    payload_bytes = canonical_json_bytes(make_payload())
    registry_bytes = canonical_json_bytes(make_registry())
    manifest = _build()
    payload = verify_manifest(manifest, payload_bytes, registry_bytes)
    assert payload["dict_version"] == 1


def test_verify_corrupt_payload_byte() -> None:
    payload_bytes = canonical_json_bytes(make_payload())
    registry_bytes = canonical_json_bytes(make_registry())
    manifest = _build()
    tampered = payload_bytes.replace(b"Python", b"Pyth0n", 1)
    with pytest.raises(CorruptArtifactError, match="sha256"):
        verify_manifest(manifest, tampered, registry_bytes)


def test_verify_pg_pointer_mismatch() -> None:
    payload_bytes = canonical_json_bytes(make_payload())
    registry_bytes = canonical_json_bytes(make_registry())
    manifest = _build()
    with pytest.raises(CorruptArtifactError, match="PG pointer"):
        verify_manifest(
            manifest, payload_bytes, registry_bytes, expected_artifact_sha256="0" * 64
        )


def test_verify_counts_tampered_in_manifest() -> None:
    payload_bytes = canonical_json_bytes(make_payload())
    registry_bytes = canonical_json_bytes(make_registry())
    raw = _build().to_json_dict()
    raw["counts"]["pending_aliases"] = 0
    raw["counts"]["skills"] = 999
    from jobindex.skills.artifacts.manifest import ArtifactManifest

    manifest = ArtifactManifest.from_json_dict(raw)
    with pytest.raises(CorruptArtifactError, match="counts"):
        verify_manifest(manifest, payload_bytes, registry_bytes)


def test_missing_bundle_file(bundle: Path) -> None:
    (bundle / "dictionary_v1.json").unlink()
    from jobindex.skills.artifacts.manifest import read_bundle_file

    with pytest.raises(MissingArtifactError):
        read_bundle_file(bundle, "dictionary_v1.json")


def test_incompatible_format_version(bundle: Path) -> None:
    raw = __import__("json").loads((bundle / "manifest_v1.json").read_text())
    raw["format_version"] = 99
    write_json(bundle / "manifest_v1.json", raw)
    with pytest.raises(IncompatibleFormatError):
        load_manifest_file(bundle, "manifest_v1.json")


def test_id_stability_concept_mismatch() -> None:
    payload = make_payload()
    payload["skills"][0]["concept_key"] = "onet:renamed"
    with pytest.raises(IdStabilityError, match="concept_key"):
        _build(payload)


def test_id_stability_unknown_skill_in_alias() -> None:
    payload = make_payload()
    payload["aliases"][0]["skill_id"] = 777
    with pytest.raises(IdStabilityError, match="unknown skill_id"):
        _build(payload)


def test_id_stability_registry_not_append_only() -> None:
    previous = make_registry()
    current = make_registry()
    current["entries"][0]["concept_key"] = "onet:renumbered"
    with pytest.raises(IdStabilityError, match="append-only"):
        build_manifest(
            canonical_json_bytes(make_payload()),
            canonical_json_bytes(current),
            artifact_file="dictionary_v1.json",
            id_registry_file="id_registry.json",
            previous_registry_bytes=canonical_json_bytes(previous),
        )


def test_id_stability_append_only_growth_ok() -> None:
    previous = make_registry()
    current = copy.deepcopy(previous)
    current["entries"].append({"skill_id": 5, "concept_key": "onet:new", "allocated_in": 2})
    manifest = build_manifest(
        canonical_json_bytes(make_payload()),
        canonical_json_bytes(current),
        artifact_file="dictionary_v1.json",
        id_registry_file="id_registry.json",
        previous_registry_bytes=canonical_json_bytes(previous),
    )
    assert manifest.counts.registry_ids == 5


def test_segregated_mapping_with_skill_refused() -> None:
    payload = make_payload()
    payload["mappings"][2]["skill_id"] = 1
    payload["mappings"][2]["include_in_seed"] = True
    with pytest.raises(ValidationError, match="segregated"):
        _build(payload)


def test_sharealike_included_refused() -> None:
    payload = make_payload()
    payload["mappings"][0]["licence"] = "CC-BY-SA-4.0"
    with pytest.raises(ValidationError, match="CC-BY-SA"):
        _build(payload)


def test_q6_ambiguous_form_counted() -> None:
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
    manifest = _build(payload)
    assert manifest.gates.q6_ambiguous_forms == 1


def test_q6_context_required_exempt() -> None:
    payload = make_payload()
    payload["aliases"].append(
        {
            "skill_id": 2,
            "surface_form": "py",
            "surface_form_normalized": "py",
            "match_mode": "context_required",
            "context_rule_ref": "ctx:py",
            "review_status": "double_reviewed",
            "introduced_in": 1,
            "retired_in": None,
        }
    )
    # The pre-existing skill-1 "py" alias is token mode, so the form is
    # still ambiguous under the C5 rule (bool_or(match_mode <> 3)).
    manifest = _build(payload)
    assert manifest.gates.q6_ambiguous_forms == 1


def test_duplicate_active_alias_refused() -> None:
    payload = make_payload()
    payload["aliases"].append(copy.deepcopy(payload["aliases"][1]))
    with pytest.raises(ValidationError, match="duplicate active"):
        _build(payload)


def test_manifest_round_trip() -> None:
    manifest = _build()
    raw = manifest.to_json_dict()
    from jobindex.skills.artifacts.manifest import ArtifactManifest

    assert ArtifactManifest.from_json_dict(raw) == manifest
    assert manifest.artifact_sha256 == sha256_hex(canonical_json_bytes(make_payload()))
