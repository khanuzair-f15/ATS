"""S11 artefact-residency: dictionary bulk in versioned artefacts.

Design: ``plans/track-c-resume-matching/c7-gate3-entry/s11/design/``.
PostgreSQL keeps authorization-critical state and the SHA-pinned
current-version pointer; this package builds, verifies, loads, and
transitions the artefacts instances serve from. Everything fails
closed: unverified bytes are never served.
"""

from jobindex.skills.artifacts.loader import (
    SUPERSEDED_SERVABLE_WINDOW,
    ArtifactGate,
    EpochCursorState,
    EpochPointer,
    LoadedDictionary,
    SkillFeaturesUnavailable,
    VersionPointer,
    classify_epoch_state,
    load_dictionary,
    load_weights,
)
from jobindex.skills.artifacts.manifest import (
    ArtifactError,
    ArtifactManifest,
    CorruptArtifactError,
    IdStabilityError,
    IncompatibleFormatError,
    MissingArtifactError,
    ValidationError,
    build_manifest,
    verify_manifest,
)
from jobindex.skills.artifacts.transitions import (
    RETENTION_EPOCHS,
    EpochRecord,
    PointerStore,
    PublishBlocked,
    StagedEpoch,
    StagedVersion,
    TransitionError,
    publish_blocking_suspects,
    retained_after_publish,
    retained_predecessor,
    retention_drops,
    rollback_epoch,
    rollback_version,
    stage_and_activate,
    stage_and_publish_epoch,
)
from jobindex.skills.artifacts.weights import (
    WeightsArtifact,
    derive_weights_artifact,
    df_vector_hash,
    verify_weights_artifact,
)

__all__ = [
    "RETENTION_EPOCHS",
    "SUPERSEDED_SERVABLE_WINDOW",
    "ArtifactError",
    "ArtifactGate",
    "ArtifactManifest",
    "CorruptArtifactError",
    "EpochCursorState",
    "EpochPointer",
    "EpochRecord",
    "IdStabilityError",
    "IncompatibleFormatError",
    "LoadedDictionary",
    "MissingArtifactError",
    "PointerStore",
    "PublishBlocked",
    "SkillFeaturesUnavailable",
    "StagedEpoch",
    "StagedVersion",
    "TransitionError",
    "ValidationError",
    "VersionPointer",
    "WeightsArtifact",
    "build_manifest",
    "classify_epoch_state",
    "derive_weights_artifact",
    "df_vector_hash",
    "load_dictionary",
    "load_weights",
    "publish_blocking_suspects",
    "retained_after_publish",
    "retained_predecessor",
    "retention_drops",
    "rollback_epoch",
    "rollback_version",
    "stage_and_activate",
    "stage_and_publish_epoch",
    "verify_manifest",
    "verify_weights_artifact",
]
