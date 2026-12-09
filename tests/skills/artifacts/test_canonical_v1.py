"""Verification pass over the canonical dictionary v1 artefact.

Ground truth (task brief + build_manifest.json): dictionary_v1.json
SHA-256 3b9f3598…, ID registry dabc0546… (11,952 IDs), 6,309 skills /
32,576 aliases / 6,828 mappings, 32,361 pending-review aliases
(DO NOT ACTIVATE).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from jobindex.skills.artifacts.manifest import build_manifest, verify_manifest
from jobindex.skills.artifacts.transitions import TransitionError, check_activation_gates

BUILD_DIR = Path(__file__).resolve().parents[3] / "data" / "skill_dictionary" / "build"
ARTIFACT_SHA = "3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e"
REGISTRY_SHA = "dabc05461676b589e5b17bcb6d7aa774d0c972a4392c6eca6b1098536e6f8d8e"

pytestmark = pytest.mark.skipif(
    not (BUILD_DIR / "dictionary_v1.json").exists(), reason="canonical v1 artefact not present"
)


@pytest.fixture(scope="module")
def v1_manifest():
    return build_manifest(
        (BUILD_DIR / "dictionary_v1.json").read_bytes(),
        (BUILD_DIR / "id_registry.json").read_bytes(),
        artifact_file="dictionary_v1.json",
        id_registry_file="id_registry.json",
        provenance_refs=("build_manifest.json", "RELEASE_NOTES_v1.md"),
        built_utc="2026-12-08 00:15 UTC",
    )


def test_v1_shas_and_counts(v1_manifest) -> None:
    assert v1_manifest.artifact_sha256 == ARTIFACT_SHA
    assert v1_manifest.id_registry_sha256 == REGISTRY_SHA
    assert v1_manifest.counts.skills == 6309
    assert v1_manifest.counts.aliases == 32576
    assert v1_manifest.counts.mappings == 6828
    assert v1_manifest.counts.pending_aliases == 32361
    assert v1_manifest.counts.registry_ids == 11952
    assert v1_manifest.gates.q1_segregated_resolved == 0
    assert v1_manifest.gates.q6_ambiguous_forms == 0


def test_v1_verify_round_trip(v1_manifest) -> None:
    payload = verify_manifest(
        v1_manifest,
        (BUILD_DIR / "dictionary_v1.json").read_bytes(),
        (BUILD_DIR / "id_registry.json").read_bytes(),
        expected_artifact_sha256=ARTIFACT_SHA,
        expected_id_registry_sha256=REGISTRY_SHA,
    )
    assert payload["dict_version"] == 1
    assert payload["counts"]["skills_total"] == 6309


def test_v1_activation_blocked_pending_review(v1_manifest) -> None:
    # The canonical v1 build is DO NOT ACTIVATE; the S11 gate must say so.
    with pytest.raises(TransitionError, match="32361 pending-review"):
        check_activation_gates(v1_manifest)
