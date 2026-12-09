"""S11 per-epoch weights artefacts (design §3.2).

Weights are a pure function of ``(df, N)`` under the frozen formula in
``matching/idf.py`` — this module never reimplements the formula, it
calls it. Verification recomputes every weight, so a weights artefact
cannot smuggle non-formula weights past the loader.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from jobindex.skills.artifacts.manifest import (
    CorruptArtifactError,
    IncompatibleFormatError,
    canonical_json_bytes,
    sha256_hex,
)
from jobindex.skills.matching.idf import FORMULA_VERSION, idf_weight

WEIGHTS_FORMAT_VERSION = 1
SUPPORTED_WEIGHTS_FORMAT_VERSIONS = frozenset({1})


def df_vector_hash(df_by_skill: dict[int, int]) -> str:
    """SHA-256 over the canonical df vector: ``"<skill_id>:<df>;"`` ascending."""
    digest = hashlib.sha256()
    for sid in sorted(df_by_skill):
        digest.update(f"{sid}:{df_by_skill[sid]};".encode("ascii"))
    return digest.hexdigest()


@dataclass(frozen=True)
class WeightsArtifact:
    format_version: int
    dict_version: int
    weights_epoch: int
    formula_version: str
    eligible_job_count: int
    df_vector_hash: str
    weights: dict[int, int]
    df_counts: dict[int, int]

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "format_version": self.format_version,
            "dict_version": self.dict_version,
            "weights_epoch": self.weights_epoch,
            "formula_version": self.formula_version,
            "eligible_job_count": self.eligible_job_count,
            "df_vector_hash": self.df_vector_hash,
            "weights": {
                str(sid): [self.df_counts[sid], self.weights[sid]] for sid in sorted(self.weights)
            },
        }

    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.to_json_dict())

    def sha256(self) -> str:
        return sha256_hex(self.canonical_bytes())


def derive_weights_artifact(
    df_by_skill: dict[int, int],
    all_skill_ids: frozenset[int],
    *,
    dict_version: int,
    weights_epoch: int,
    eligible_job_count: int,
) -> WeightsArtifact:
    """Derive a complete weights artefact from df counts.

    Skills absent from ``df_by_skill`` are df=0 by contract (matching
    ``idf.weights_for`` semantics, extended to the full skill set so
    zero-df completeness — M24 E1b — holds by construction).
    """
    unknown = set(df_by_skill) - set(all_skill_ids)
    if unknown:
        raise CorruptArtifactError(
            f"df counts name skills outside the dictionary: {sorted(unknown)[:5]}"
        )
    df_full = {sid: df_by_skill.get(sid, 0) for sid in sorted(all_skill_ids)}
    weights = {sid: idf_weight(df, eligible_job_count) for sid, df in df_full.items()}
    return WeightsArtifact(
        format_version=WEIGHTS_FORMAT_VERSION,
        dict_version=dict_version,
        weights_epoch=weights_epoch,
        formula_version=FORMULA_VERSION,
        eligible_job_count=eligible_job_count,
        df_vector_hash=df_vector_hash(df_full),
        weights=weights,
        df_counts=df_full,
    )


def parse_weights_artifact(data: bytes) -> WeightsArtifact:
    try:
        raw = json.loads(data)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise CorruptArtifactError(f"weights artefact is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise CorruptArtifactError("weights artefact is not a JSON object")
    try:
        format_version = int(raw["format_version"])
        if format_version not in SUPPORTED_WEIGHTS_FORMAT_VERSIONS:
            raise IncompatibleFormatError(
                f"weights format_version {format_version} unsupported; "
                f"supported: {sorted(SUPPORTED_WEIGHTS_FORMAT_VERSIONS)}"
            )
        if raw["formula_version"] != FORMULA_VERSION:
            raise CorruptArtifactError(
                f"weights formula_version {raw['formula_version']!r} != {FORMULA_VERSION!r}"
            )
        weights: dict[int, int] = {}
        df_counts: dict[int, int] = {}
        for sid_text, pair in raw["weights"].items():
            df, weight = int(pair[0]), int(pair[1])
            weights[int(sid_text)] = weight
            df_counts[int(sid_text)] = df
        return WeightsArtifact(
            format_version=format_version,
            dict_version=int(raw["dict_version"]),
            weights_epoch=int(raw["weights_epoch"]),
            formula_version=str(raw["formula_version"]),
            eligible_job_count=int(raw["eligible_job_count"]),
            df_vector_hash=str(raw["df_vector_hash"]),
            weights=weights,
            df_counts=df_counts,
        )
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise CorruptArtifactError(f"weights artefact malformed: {exc}") from exc


def verify_weights_artifact(
    data: bytes,
    *,
    expected_sha256: str,
    all_skill_ids: frozenset[int],
    expected_df_vector_hash: str | None = None,
) -> WeightsArtifact:
    """Verify a weights artefact against its PG-pinned SHA and the formula."""
    actual_sha = sha256_hex(data)
    if actual_sha != expected_sha256:
        raise CorruptArtifactError(
            f"weights artefact sha256 {actual_sha} != PG epoch row {expected_sha256}"
        )
    artifact = parse_weights_artifact(data)
    if set(artifact.weights) != set(all_skill_ids):
        missing = sorted(set(all_skill_ids) - set(artifact.weights))[:5]
        extra = sorted(set(artifact.weights) - set(all_skill_ids))[:5]
        raise CorruptArtifactError(
            f"weights coverage mismatch: missing {missing}, extra {extra}"
        )
    if df_vector_hash(artifact.df_counts) != artifact.df_vector_hash:
        raise CorruptArtifactError("weights df_vector_hash does not match embedded df counts")
    if expected_df_vector_hash is not None and artifact.df_vector_hash != expected_df_vector_hash:
        raise CorruptArtifactError("weights df_vector_hash != PG epoch row")
    for sid, df in artifact.df_counts.items():
        expected = idf_weight(df, artifact.eligible_job_count)
        if artifact.weights[sid] != expected:
            raise CorruptArtifactError(
                f"skill {sid}: stored weight {artifact.weights[sid]} != formula {expected}"
            )
    return artifact
