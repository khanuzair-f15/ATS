"""Bundle builders for S11 M24 proofs (A's manifest/weights formats).

Synthetic reviewed dictionaries v11/v12 (pending_aliases=0, so
activation is legitimate) drive flip/rollback/retention proofs; the
real v1/v2 artefacts drive loader, skew-refusal and guard-block
proofs. v2 is the determinism candidate f491ecea… — UNAPPROVED test
fixture only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jobindex.skills.artifacts.manifest import build_manifest, canonical_json_bytes
from jobindex.skills.artifacts.weights import derive_weights_artifact

BUILD_MANIFEST_SHA = "3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e"


def _skill(sid: int, key: str, label: str, introduced: int) -> dict[str, Any]:
    return {"skill_id": sid, "concept_key": key, "label": label,
            "label_normalized": label.lower(), "domain": "technology",
            "introduced_in": introduced, "retired_in": None,
            "wave_introduced": 1, "source_class": "onet_cc_by_4_0"}


def _alias(sid: int, form: str, introduced: int) -> dict[str, Any]:
    return {"skill_id": sid, "surface_form": form,
            "surface_form_normalized": form.lower(), "match_mode": "token",
            "context_rule_ref": None, "review_status": "double_reviewed",
            "introduced_in": introduced, "retired_in": None}


def synthetic_payload(version: int) -> dict[str, Any]:
    """v11: skills 101-104. v12: adds 105, retires 104 (re-issue shape)."""
    skills = [_skill(101, "onet:python", "Python", 11),
              _skill(102, "onet:sql", "SQL", 11),
              _skill(103, "onet:go", "Go", 11),
              _skill(104, "onet:perl", "Perl", 11)]
    aliases = [_alias(101, "Python", 11), _alias(102, "SQL", 11),
               _alias(103, "Go", 11), _alias(104, "Perl", 11)]
    if version == 12:
        skills[3] = {**skills[3], "retired_in": 12}
        skills.append(_skill(105, "onet:rust", "Rust", 12))
        aliases.append(_alias(105, "Rust", 12))
    return {"dict_version": version, "normalization_version": 1,
            "esco_version": "1.2.1", "onet_version": "31.0",
            "skills": skills, "aliases": aliases,
            "mappings": [{"skill_id": 101, "source": "onet", "source_version": "31.0",
                          "upstream_concept_id": "onet:python", "upstream_label": "Python",
                          "modification_type": "verbatim_label", "licence": "CC-BY-4.0",
                          "segregation_flag": "none", "include_in_seed": True,
                          "curation_status": "accepted", "concept_key": "onet:python"}],
            "stoplist": [], "counts": {}, "gates": {}}


def synthetic_registry() -> dict[str, Any]:
    return {"registry_version": 1, "policy": "append-only; IDs never reused",
            "entries": [{"skill_id": sid, "concept_key": key, "allocated_in": 11}
                        for sid, key in [(101, "onet:python"), (102, "onet:sql"),
                                         (103, "onet:go"), (104, "onet:perl"),
                                         (105, "onet:rust")]]}


def write_bundle(bundle_dir: Path, payload_bytes: bytes, registry_bytes: bytes,
                 version: int) -> str:
    """Write artefact + registry + manifest; return manifest filename."""
    bundle_dir.mkdir(parents=True, exist_ok=True)
    (bundle_dir / f"dictionary_v{version}.json").write_bytes(payload_bytes)
    (bundle_dir / "id_registry.json").write_bytes(registry_bytes)
    manifest = build_manifest(
        payload_bytes, registry_bytes,
        artifact_file=f"dictionary_v{version}.json",
        id_registry_file="id_registry.json",
        built_utc="2026-12-09 00:00 UTC")
    name = f"manifest_v{version}.json"
    (bundle_dir / name).write_bytes(canonical_json_bytes(manifest.to_json_dict()))
    return name


def synthetic_bundle(bundle_dir: Path, version: int) -> str:
    return write_bundle(bundle_dir,
                        canonical_json_bytes(synthetic_payload(version)),
                        canonical_json_bytes(synthetic_registry()), version)


def real_bundle(bundle_dir: Path, fixture_dir: Path, version: int) -> str:
    """Bundle over the real staged artefact bytes (v1 canonical / v2 candidate)."""
    src = fixture_dir / f"v{version}"
    return write_bundle(bundle_dir,
                        (src / f"dictionary_v{version}.json").read_bytes(),
                        (src / "id_registry.json").read_bytes(), version)


def registry_rows(payload: dict[str, Any]) -> tuple[tuple[int, int, int | None, int | None], ...]:
    return tuple((s["skill_id"], s["introduced_in"], s["retired_in"], None)
                 for s in payload["skills"])


def write_weights(bundle_dir: Path, skill_ids: frozenset[int], *,
                  dict_version: int, epoch: int, n: int = 30000,
                  df_seed: int = 0) -> Any:
    """Derive + write a weights artefact; return the WeightsArtifact."""
    df = {sid: (sid + df_seed) % 97 for sid in skill_ids}
    artifact = derive_weights_artifact(df, skill_ids, dict_version=dict_version,
                                       weights_epoch=epoch, eligible_job_count=n)
    weights_dir = bundle_dir / "weights"
    weights_dir.mkdir(parents=True, exist_ok=True)
    (weights_dir / f"weights_v{dict_version}_e{epoch}.json").write_bytes(
        artifact.canonical_bytes())
    return artifact


def read_manifest(bundle_dir: Path, name: str) -> dict[str, Any]:
    return json.loads((bundle_dir / name).read_bytes())
