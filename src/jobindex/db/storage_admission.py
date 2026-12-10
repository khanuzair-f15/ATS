"""E-R08 lone-board storage admission contract (Track E owned).

Integration shim: the vendored copy of E's S-1 contract that Track B
consumed pre-integration is replaced by the canonical implementation
in ``jobindex.db.retention`` (B49 alignment; canonical semantics
include the D-E-37 resident-excludes-staging fix and the D-E-38
non-superuser GUC fix). This module only re-exports canonical names
so existing staged-ingestion imports keep working; do not add logic
here -- contract changes land in ``retention.py``.
"""

from jobindex.db.retention import (
    LONE_SNAPSHOT_STALE_AFTER_S,
    AdmissionConfig,
    AdmissionContext,
    LoneDeferralReason,
    admission_session_factory,
    evaluate_lone_board,
    refresh_lone_footprint,
    release_lone_board,
    release_storage_operation,
    reserve_lone_board,
    reserve_storage_operation,
    revalidate_lone_board,
    staging_projected_peak_bytes,
    storage_footprint_snapshot,
)

__all__ = [
    "LONE_SNAPSHOT_STALE_AFTER_S",
    "AdmissionConfig",
    "AdmissionContext",
    "LoneDeferralReason",
    "admission_session_factory",
    "evaluate_lone_board",
    "refresh_lone_footprint",
    "release_lone_board",
    "release_storage_operation",
    "reserve_lone_board",
    "reserve_storage_operation",
    "revalidate_lone_board",
    "staging_projected_peak_bytes",
    "storage_footprint_snapshot",
]
