"""M22 section 4.2 epoch-manager automation: suspect resolution + publish.

Suspect *marking* is trigger-driven since migration 0045 (revoke-direction
commits mark epochs suspect in the revoking transaction). This module is
the automated *resolution* path that replaces manual operator clearing:

1. For every suspect epoch of the dictionary, run the section 4.2 safety
   determination (S11 design section 11.5: hash comparison + recompute
   over the live base set). Weights are a pure function of ``(df, N)``
   under the frozen formula, so a suspect epoch whose stored
   ``(df_vector_hash, eligible_job_count)`` exactly equals the live
   serving-base recomputation provably encodes no revoked evidence and
   clears back to its pre-suspect status. Any mismatch condemns the
   epoch ``unsafe`` (artefact dropped); grant-direction events never
   auto-clear — only this recomputation proof clears.
2. If no servable current epoch remains (the was-current suspect was
   condemned, or none exists), publish a fresh epoch over the
   post-revoke live df. An empty eligible base publishes nothing: the
   epoch-0 sentinel serves empty (C6).

The PostgreSQL definer functions of migration 0049
(``skill_epoch_resolve_suspect`` / ``skill_epoch_publish_fresh``)
re-derive the live df in SQL and decide — the worker proposes, the
definer decides (the SEC-18 pattern). ``safety_decision`` below mirrors
the definer rule exactly so offline tests pin Python == SQL; the store
protocol keeps all PG access behind one seam, as in ``transitions.py``.

Resolution is idempotent and safe to run on a schedule or after any
revoke-direction commit: with no suspects and a servable current epoch
it is a no-op. It never weakens servability: suspect/unsafe epochs stay
unservable until cleared by proof or replaced by a fresh publish, and
the 0033 publish guard (STOP-2) still refuses flips that would retain
more than two artefacts — resolution runs first, so the guard is met
by construction rather than by manual clearing.
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from typing import Literal, Protocol

from jobindex.skills.artifacts.transitions import StagedEpoch
from jobindex.skills.artifacts.weights import derive_weights_artifact
from jobindex.skills.matching.idf import FORMULA_VERSION

SafetyDecision = Literal["clear", "condemn"]

MAX_PUBLISH_ATTEMPTS = 3
"""Bounded retries on df drift / epoch-number races (recompute each time)."""


class EpochPublishDrift(Exception):
    """The live df moved between artefact derivation and publish."""


class EpochExists(Exception):
    """The proposed epoch number was taken by a concurrent publish."""


class EpochManagerError(Exception):
    """Resolution could not complete within the bounded retry budget."""


def safety_decision(
    *,
    epoch_df_vector_hash: str,
    epoch_eligible_job_count: int,
    live_df_vector_hash: str,
    live_eligible_job_count: int,
) -> SafetyDecision:
    """The section 4.2 determination, mirroring the 0049 definer exactly.

    Clear iff both the df vector hash and the eligible count equal the
    live recomputation; the df hash alone does not bind ``N``, and the
    weights depend on both.
    """
    if (
        epoch_df_vector_hash == live_df_vector_hash
        and epoch_eligible_job_count == live_eligible_job_count
    ):
        return "clear"
    return "condemn"


@dataclass(frozen=True)
class PermissionRow:
    """One source's permission snapshot row for the epoch fingerprint."""

    source_key: str
    skill_decision: str  # latest skill-key decision ('approve'/'revoke'/...)
    publication_approved: bool  # publication key fold result
    basis: str  # M23 skill_permission_basis


def permission_fingerprint(rows: tuple[PermissionRow, ...]) -> str:
    """SHA-256 over the canonical permission snapshot (hex).

    Binds the published epoch to the permission state its df was
    computed under (S11 design: an epoch computed under a different
    permission fingerprint is not silently reusable). Rows are sorted
    by source key and length-prefixed, so row order and field
    boundaries can never alias two snapshots.
    """
    digest = hashlib.sha256()
    digest.update(b"jobindex.epoch.permission.v1\x00")
    for row in sorted(rows, key=lambda r: r.source_key):
        for field in (
            row.source_key,
            row.skill_decision,
            "approve" if row.publication_approved else "not_approve",
            row.basis,
        ):
            encoded = field.encode("utf-8")
            digest.update(struct.pack(">I", len(encoded)))
            digest.update(encoded)
    return digest.hexdigest()


def input_fingerprint(
    *, dict_version: int, df_vector_hash_hex: str, eligible_job_count: int
) -> str:
    """SHA-256 binding the epoch's derivation inputs (hex)."""
    digest = hashlib.sha256()
    digest.update(b"jobindex.epoch.input.v1\x00")
    digest.update(struct.pack(">i", dict_version))
    digest.update(bytes.fromhex(df_vector_hash_hex))
    digest.update(struct.pack(">q", eligible_job_count))
    digest.update(FORMULA_VERSION.encode("ascii"))
    return digest.hexdigest()


class EpochManagerStore(Protocol):
    """PG-facing seam for the resolver; implementations own transactions.

    ``resolve_suspect`` and ``publish_fresh`` must execute through the
    migration-0049 definer functions (``skill_epoch_resolve_suspect`` /
    ``skill_epoch_publish_fresh``) as ``skill_worker`` — direct UPDATEs
    on ``skill_weights_epoch`` are not granted to the worker and would
    bypass the definer's re-derivation. ``live_df`` reads the serving
    base (provenance-current, match-eligible, open, canonical jobs of
    the dictionary) — the same base ``skill_live_df`` derives in SQL.
    """

    def suspect_epochs(self, dict_version: int) -> tuple[int, ...]:
        """Undropped suspect epochs of the dictionary, ascending."""
        ...

    def resolve_suspect(self, dict_version: int, weights_epoch: int) -> str:
        """Run the definer determination; return its outcome text
        (``cleared_current`` / ``cleared_superseded`` /
        ``condemned_unsafe`` / ``not_suspect``)."""
        ...

    def servable_current(self, dict_version: int) -> int | None:
        """The current epoch number, or None when none is servable."""
        ...

    def live_df(self, dict_version: int) -> tuple[dict[int, int], int]:
        """``(df_by_skill, N)`` over the live serving base."""
        ...

    def all_skill_ids(self, dict_version: int) -> frozenset[int]:
        """Dict-valid registry skill IDs (zero-df completeness set)."""
        ...

    def permission_rows(self, dict_version: int) -> tuple[PermissionRow, ...]:
        """Current permission snapshot rows (all sources)."""
        ...

    def next_epoch(self, dict_version: int) -> int:
        """Next free epoch number (max + 1; races retry)."""
        ...

    def publish_fresh(self, dict_version: int, staged: StagedEpoch) -> int:
        """Definer stage+flip; returns the published epoch number.

        Raises :class:`EpochPublishDrift` when the live df moved since
        derivation and :class:`EpochExists` on an epoch-number race.
        """
        ...


@dataclass(frozen=True)
class ResolutionReport:
    """Outcome of one resolver run (audit record; no evidence bytes)."""

    dict_version: int
    resolutions: tuple[tuple[int, str], ...]
    """(weights_epoch, definer outcome) per suspect resolved."""
    published_epoch: int | None
    sentinel_empty_base: bool
    """True when no current epoch is servable and the live base is
    empty: the epoch-0 sentinel serves, nothing was published."""

    @property
    def changed(self) -> bool:
        return bool(self.resolutions) or self.published_epoch is not None


def resolve_suspects(
    store: EpochManagerStore,
    dict_version: int,
    *,
    trigger_kind: str = "skill_revoke",
    trigger_ref: str | None = None,
) -> ResolutionReport:
    """Resolve every suspect epoch, then restore serving if needed.

    Order matters: determinations run before any publish, so the
    STOP-2 publish guard is satisfied by resolved state, never by
    manual clearing. A cleared was-current suspect resumes serving
    without a publish; a condemned one is replaced by a fresh epoch
    over the post-revoke df in the same run.
    """
    resolutions = tuple(
        (epoch, store.resolve_suspect(dict_version, epoch))
        for epoch in store.suspect_epochs(dict_version)
    )
    published: int | None = None
    sentinel = False
    if store.servable_current(dict_version) is None:
        for _ in range(MAX_PUBLISH_ATTEMPTS):
            df_by_skill, n = store.live_df(dict_version)
            if n < 1:
                sentinel = True
                break
            artifact = derive_weights_artifact(
                df_by_skill,
                store.all_skill_ids(dict_version),
                dict_version=dict_version,
                weights_epoch=store.next_epoch(dict_version),
                eligible_job_count=n,
            )
            staged = StagedEpoch(
                artifact=artifact,
                input_fingerprint_hex=input_fingerprint(
                    dict_version=dict_version,
                    df_vector_hash_hex=artifact.df_vector_hash,
                    eligible_job_count=n,
                ),
                permission_fingerprint_hex=permission_fingerprint(
                    store.permission_rows(dict_version)
                ),
                trigger_kind=trigger_kind,
                trigger_ref=trigger_ref,
            )
            try:
                published = store.publish_fresh(dict_version, staged)
                break
            except (EpochPublishDrift, EpochExists):
                continue
        else:
            raise EpochManagerError(
                f"fresh epoch publish for dict {dict_version} did not land "
                f"within {MAX_PUBLISH_ATTEMPTS} attempts (df drift / races)"
            )
    return ResolutionReport(
        dict_version=dict_version,
        resolutions=resolutions,
        published_epoch=published,
        sentinel_empty_base=sentinel,
    )
