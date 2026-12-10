"""Weights derivation vs the frozen formula; verification by recomputation."""

from __future__ import annotations

import json

import pytest

from jobindex.skills.artifacts.manifest import CorruptArtifactError, IncompatibleFormatError
from jobindex.skills.artifacts.weights import (
    derive_weights_artifact,
    df_vector_hash,
    parse_weights_artifact,
    verify_weights_artifact,
)
from jobindex.skills.matching.idf import idf_weight

SKILLS = frozenset({1, 2, 3})


def test_derivation_matches_frozen_formula() -> None:
    artifact = derive_weights_artifact(
        {1: 40, 2: 5}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
    )
    assert artifact.weights[1] == idf_weight(40, 100)
    assert artifact.weights[2] == idf_weight(5, 100)
    assert artifact.weights[3] == idf_weight(0, 100)  # absent skill = df 0
    assert artifact.df_counts == {1: 40, 2: 5, 3: 0}
    assert artifact.formula_version == "idf1000_ln_v1"


def test_df_vector_hash_canonical() -> None:
    assert df_vector_hash({2: 5, 1: 40, 3: 0}) == df_vector_hash({1: 40, 3: 0, 2: 5})
    assert df_vector_hash({1: 40}) != df_vector_hash({1: 41})


def test_canonical_bytes_stable_and_round_trip() -> None:
    a = derive_weights_artifact(
        {1: 40, 2: 5}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
    )
    b = derive_weights_artifact(
        {2: 5, 1: 40}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
    )
    assert a.canonical_bytes() == b.canonical_bytes()
    assert a.sha256() == b.sha256()
    parsed = parse_weights_artifact(a.canonical_bytes())
    assert parsed.weights == a.weights
    assert parsed.df_counts == a.df_counts


def test_verify_good() -> None:
    artifact = derive_weights_artifact(
        {1: 40}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
    )
    verified = verify_weights_artifact(
        artifact.canonical_bytes(),
        expected_sha256=artifact.sha256(),
        all_skill_ids=SKILLS,
        expected_df_vector_hash=artifact.df_vector_hash,
    )
    assert verified.weights == artifact.weights


def test_verify_sha_mismatch() -> None:
    artifact = derive_weights_artifact(
        {1: 40}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
    )
    with pytest.raises(CorruptArtifactError, match="sha256"):
        verify_weights_artifact(
            artifact.canonical_bytes(), expected_sha256="0" * 64, all_skill_ids=SKILLS
        )


def test_verify_tampered_weight_caught_by_recomputation() -> None:
    artifact = derive_weights_artifact(
        {1: 40}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
    )
    raw = json.loads(artifact.canonical_bytes())
    raw["weights"]["1"][1] += 7
    from jobindex.skills.artifacts.manifest import canonical_json_bytes, sha256_hex

    tampered = canonical_json_bytes(raw)
    # Even with a "matching" sha (attacker re-pinned), recomputation refuses.
    with pytest.raises(CorruptArtifactError, match="formula"):
        verify_weights_artifact(
            tampered, expected_sha256=sha256_hex(tampered), all_skill_ids=SKILLS
        )


def test_verify_incomplete_coverage_refused() -> None:
    artifact = derive_weights_artifact(
        {1: 40}, frozenset({1, 2}), dict_version=1, weights_epoch=1, eligible_job_count=100
    )
    with pytest.raises(CorruptArtifactError, match="coverage"):
        verify_weights_artifact(
            artifact.canonical_bytes(),
            expected_sha256=artifact.sha256(),
            all_skill_ids=SKILLS,
        )


def test_verify_df_hash_mismatch_refused() -> None:
    artifact = derive_weights_artifact(
        {1: 40}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
    )
    with pytest.raises(CorruptArtifactError, match="df_vector_hash"):
        verify_weights_artifact(
            artifact.canonical_bytes(),
            expected_sha256=artifact.sha256(),
            all_skill_ids=SKILLS,
            expected_df_vector_hash="e" * 64,
        )


def test_incompatible_weights_format() -> None:
    artifact = derive_weights_artifact(
        {1: 40}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
    )
    raw = json.loads(artifact.canonical_bytes())
    raw["format_version"] = 99
    from jobindex.skills.artifacts.manifest import canonical_json_bytes, sha256_hex

    data = canonical_json_bytes(raw)
    with pytest.raises(IncompatibleFormatError):
        verify_weights_artifact(data, expected_sha256=sha256_hex(data), all_skill_ids=SKILLS)


def test_df_outside_dictionary_refused() -> None:
    with pytest.raises(CorruptArtifactError, match="outside the dictionary"):
        derive_weights_artifact(
            {99: 1}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
        )


def test_df_bounds_enforced_by_formula() -> None:
    with pytest.raises(ValueError, match="df must satisfy"):
        derive_weights_artifact(
            {1: 101}, SKILLS, dict_version=1, weights_epoch=1, eligible_job_count=100
        )
