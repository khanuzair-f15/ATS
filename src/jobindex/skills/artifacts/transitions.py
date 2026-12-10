"""S11 version transitions: stage -> verify -> flip, rollback (design §4.2).

All PostgreSQL access sits behind the ``PointerStore`` protocol so the
state machine is testable offline. The PG side of the protocol is the
spec in ``plans/.../s11/design/s11_schema.sql``: ``flip_*`` methods
must execute as ONE transaction (supersede old + activate new), with
the version guard trigger enforcing gates inside that transaction.
The checks here mirror the guard so failures surface before the flip
is attempted; the trigger remains the authority.

Weights retention is exactly two epochs per dictionary (amendment A2,
design §11): the current epoch plus the retained predecessor (the
rollback target). Publishing a new epoch drops every other epoch in
the same transaction (``dropped_at`` set in PG; the artefact leaves
the bundle at the next deploy and is unservable from the drop commit
onward). Rollback beyond the window fails closed.

STOP rulings (A4, design §12.4): servability/epoch-state checks read
PG fresh at validation time — any pointer TTL covers dictionary-
version propagation for staging only, never servability (STOP-1).
Publish is blocked pre-flip while unresolved suspects would leave
more than two retained artefacts after the flip (STOP-2).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol

from jobindex.skills.artifacts.loader import EpochPointer, VersionPointer
from jobindex.skills.artifacts.manifest import ArtifactError, ArtifactManifest
from jobindex.skills.artifacts.weights import WeightsArtifact


class TransitionError(ArtifactError):
    """A stage/flip/rollback step is not legal from the current state."""


class PublishBlocked(TransitionError):
    """Publish refused pre-flip: unresolved suspects (STOP-2 ruling).

    ``suspects`` names the unresolved suspect epochs that would leave
    more than ``RETENTION_EPOCHS`` artefacts retained after the flip.
    Nothing was flipped; resolve (clear or mark unsafe) at least one
    suspect via M22 §4.2, then publish again.
    """

    def __init__(self, dict_version: int, weights_epoch: int, suspects: tuple[int, ...]) -> None:
        self.suspects = suspects
        super().__init__(
            f"publish blocked for epoch ({dict_version}, {weights_epoch}): "
            f"unresolved suspect epochs {list(suspects)} would leave more than "
            f"{RETENTION_EPOCHS} retained artefacts after the flip; "
            "resolve suspects (M22 §4.2) before publishing"
        )


RETENTION_EPOCHS = 2
"""Weights artefacts retained per dictionary: current + predecessor (A2)."""


@dataclass(frozen=True)
class EpochRecord:
    """One epoch-registry row, reduced to what retention decides on."""

    weights_epoch: int
    status: str  # building/current/superseded/suspect/unsafe
    dropped: bool = False
    pre_suspect_status: str | None = None
    superseded_seq: int = 0
    """Monotonic supersession order (PG: superseded_at); higher = later."""


def retained_predecessor(records: tuple[EpochRecord, ...], current_epoch: int) -> int | None:
    """The one non-current epoch that keeps its artefact, or None.

    The predecessor is the most recently superseded epoch that is not
    dropped and not unsafe. A suspect epoch that was current when
    marked holds the slot until §4.2 resolution (its artefact must
    survive so a cleared epoch can serve again); unsafe epochs never
    hold the slot (zero servability window, artefact dropped).
    """
    candidates = [
        r
        for r in records
        if r.weights_epoch != current_epoch
        and not r.dropped
        and r.status in ("superseded", "suspect")
    ]
    if not candidates:
        return None

    def rank(r: EpochRecord) -> tuple[int, int, int]:
        was_current_suspect = r.status == "suspect" and r.pre_suspect_status == "current"
        return (1 if was_current_suspect else 0, r.superseded_seq, r.weights_epoch)

    return max(candidates, key=rank).weights_epoch


def retention_drops(records: tuple[EpochRecord, ...], current_epoch: int) -> tuple[int, ...]:
    """Epochs whose artefacts drop when ``current_epoch`` is current.

    Publish semantics (design §11): with ``current_epoch`` current, the
    retained set is ``{current_epoch, retained_predecessor}``; every
    other published epoch (superseded or unsafe, not yet dropped) is
    dropped in the same transaction. ``building`` epochs are untouched
    (never published, nothing to drop); a suspect epoch holding the
    predecessor slot is not dropped while unresolved.
    """
    keep = {current_epoch}
    predecessor = retained_predecessor(records, current_epoch)
    if predecessor is not None:
        keep.add(predecessor)
    return tuple(
        sorted(
            r.weights_epoch
            for r in records
            if r.weights_epoch not in keep
            and not r.dropped
            and r.status in ("superseded", "unsafe")
        )
    )


def retained_after_publish(
    records: tuple[EpochRecord, ...], new_epoch: int
) -> tuple[int, ...]:
    """Retained artefacts if ``new_epoch`` became current now.

    Simulates the flip (old current becomes the most recently
    superseded epoch) and applies retention: the new current, every
    unresolved suspect (suspects are never dropped while unresolved,
    so a cleared epoch keeps its M22 §4.2 clearing path), and the
    retained predecessor. Mirrors the spec-SQL publish guard +
    retention trigger in ``s11_schema.sql``.
    """
    max_seq = max((r.superseded_seq for r in records), default=0)
    post = tuple(
        replace(r, status="current")
        if r.weights_epoch == new_epoch
        else replace(r, status="superseded", superseded_seq=max_seq + 1)
        if r.status == "current"
        else r
        for r in records
    )
    keep = {new_epoch}
    keep.update(r.weights_epoch for r in post if r.status == "suspect" and not r.dropped)
    predecessor = retained_predecessor(post, new_epoch)
    if predecessor is not None:
        keep.add(predecessor)
    return tuple(sorted(keep))


def publish_blocking_suspects(
    records: tuple[EpochRecord, ...], new_epoch: int
) -> tuple[int, ...]:
    """Suspects blocking a publish of ``new_epoch`` (STOP-2 ruling).

    Publish is blocked while unresolved suspects would leave more
    than ``RETENTION_EPOCHS`` retained artefacts after the flip.
    Returns the unresolved suspect epochs when blocked, else ``()``.
    Suspect slot-holder semantics are unchanged: a lone was-current
    suspect still holds the predecessor slot and does not block.
    """
    if len(retained_after_publish(records, new_epoch)) <= RETENTION_EPOCHS:
        return ()
    return tuple(
        sorted(
            r.weights_epoch
            for r in records
            if r.status == "suspect" and not r.dropped and r.weights_epoch != new_epoch
        )
    )


@dataclass(frozen=True)
class StagedVersion:
    manifest: ArtifactManifest
    build_manifest_sha256: str
    new_skill_ids: tuple[tuple[int, int, int | None, int | None], ...]
    """(skill_id, introduced_in, retired_in, merged_into) registry rows to insert."""


@dataclass(frozen=True)
class StagedEpoch:
    artifact: WeightsArtifact
    input_fingerprint_hex: str
    permission_fingerprint_hex: str
    trigger_kind: str
    trigger_ref: str | None


class PointerStore(Protocol):
    """Thin PG-facing interface; implementations own transactions.

    F-S11-2: version pointer reads must populate the pinned
    counts/gates from the PG version row (see ``VersionPointer``);
    flip verification compares them against the staged manifest's
    recomputed counts/gates and refuses the flip on mismatch.
    """

    def current_version(self) -> VersionPointer | None: ...

    def version_pointer(self, dict_version: int) -> VersionPointer | None:
        """Pointer (incl. pinned counts/gates) for one version row."""
        ...

    def stage_version(self, staged: StagedVersion) -> None:
        """Insert the ``building`` version row + new registry rows (one tx)."""
        ...

    def flip_version(self, dict_version: int) -> None:
        """One tx: supersede current active, activate ``dict_version``.

        Used for both activation and rollback (target may be a
        ``superseded`` row). The PG guard trigger enforces gates and
        legal transitions; implementations must surface its rejection.
        """
        ...

    def version_status(self, dict_version: int) -> str | None: ...

    def current_epoch(self, dict_version: int) -> EpochPointer | None: ...

    def stage_epoch(self, staged: StagedEpoch) -> None:
        """Insert the ``building`` epoch row incl. weights SHA (one tx)."""
        ...

    def flip_epoch(self, dict_version: int, weights_epoch: int) -> None:
        """One tx: supersede current epoch, mark target ``current``.

        The same transaction applies two-epoch retention (A2): every
        epoch outside ``{target, retained predecessor}`` gets
        ``dropped_at`` set (see ``retention_drops``). The PG retention
        trigger in the spec SQL is the authority; implementations
        must not split flip and drop across transactions. A publish
        flip (``building`` → ``current``) is additionally refused by
        the PG publish-guard trigger while unresolved suspects would
        leave >2 retained artefacts (STOP-2); implementations must
        surface that rejection, never retry around it.
        """
        ...

    def epoch_status(self, dict_version: int, weights_epoch: int) -> str | None: ...

    def epoch_dropped(self, dict_version: int, weights_epoch: int) -> bool:
        """True once the epoch's artefact is dropped (``dropped_at`` set)."""
        ...

    def retained_epochs(self, dict_version: int) -> tuple[int, ...]:
        """Epochs whose artefacts are retained (not dropped), ascending."""
        ...

    def epoch_records(self, dict_version: int) -> tuple[EpochRecord, ...]:
        """All epoch-registry rows for the dictionary, read fresh from PG.

        Feeds the STOP-2 pre-flip publish guard; servability state is
        never TTL-cached (STOP-1), so implementations must not serve
        this from a stale cache.
        """
        ...


def check_activation_gates(manifest: ArtifactManifest) -> None:
    """Mirror of the PG version guard's gate checks (design §8.2)."""
    if manifest.counts.pending_aliases > 0:
        raise TransitionError(
            f"activation blocked: {manifest.counts.pending_aliases} pending-review aliases"
        )
    if manifest.gates.q1_segregated_resolved > 0:
        raise TransitionError(
            f"activation blocked: Q1 segregated mappings {manifest.gates.q1_segregated_resolved}"
        )
    if manifest.gates.q6_ambiguous_forms > 0:
        raise TransitionError(
            f"activation blocked: Q6 ambiguous forms {manifest.gates.q6_ambiguous_forms}"
        )


def _check_staged_pins(store: PointerStore, manifest: ArtifactManifest) -> None:
    """F-S11-2 flip verification: PG pins must equal recomputed counts.

    Reads the staged row's pointer (incl. pins) back from the store
    and compares against the manifest — whose counts/gates were
    recomputed from the artefact bytes at build/verify time. A
    dishonest staging write (forced-zero pending, drifted counts)
    refuses the flip before it is attempted. Stores predating
    ``version_pointer`` fall back to post-flip verification only.
    """
    version_pointer = getattr(store, "version_pointer", None)
    if version_pointer is None:
        return
    pointer = version_pointer(manifest.dict_version)
    if pointer is None:
        raise TransitionError(
            f"staged dict v{manifest.dict_version} row missing at flip verification"
        )
    mismatches = pointer.pin_mismatches(manifest)
    if mismatches:
        raise TransitionError(
            f"flip refused for dict v{manifest.dict_version}: PG pinned "
            f"counts/gates disagree with recomputed values: {'; '.join(mismatches)}"
        )


def stage_and_activate(store: PointerStore, staged: StagedVersion) -> VersionPointer:
    """Stage a verified manifest, check gates, flip the pointer."""
    manifest = staged.manifest
    check_activation_gates(manifest)
    status = store.version_status(manifest.dict_version)
    if status is None:
        store.stage_version(staged)
    elif status != "building":
        raise TransitionError(
            f"dict v{manifest.dict_version} already staged with status {status!r}"
        )
    _check_staged_pins(store, manifest)
    store.flip_version(manifest.dict_version)
    pointer = store.current_version()
    if pointer is None or pointer.dict_version != manifest.dict_version:
        raise TransitionError("pointer flip did not land on the staged version")
    if pointer.artifact_sha256 != manifest.artifact_sha256:
        raise TransitionError("pointer sha after flip != staged manifest sha")
    mismatches = pointer.pin_mismatches(manifest)
    if mismatches:
        raise TransitionError(
            "flip verification failed: PG pinned counts/gates disagree "
            f"with recomputed values: {'; '.join(mismatches)}"
        )
    return pointer


def rollback_version(store: PointerStore, dict_version: int) -> VersionPointer:
    """Flip the pointer back to a retained ``superseded`` version."""
    status = store.version_status(dict_version)
    if status != "superseded":
        raise TransitionError(
            f"rollback target dict v{dict_version} has status {status!r}, not 'superseded'"
        )
    version_pointer = getattr(store, "version_pointer", None)
    if version_pointer is not None:
        pointer = version_pointer(dict_version)
        # F-S11-2: a rollback target whose PG pins carry nonzero
        # gates must not flip (loader pin cross-check is the second
        # line of defence at serve time).
        if pointer is not None and (
            (pointer.pending_alias_count or 0) > 0
            or (pointer.gate_q1_count or 0) > 0
            or (pointer.gate_q6_count or 0) > 0
        ):
            raise TransitionError(
                f"rollback refused for dict v{dict_version}: PG pinned gates "
                f"pending={pointer.pending_alias_count} q1={pointer.gate_q1_count} "
                f"q6={pointer.gate_q6_count} are not all zero"
            )
    store.flip_version(dict_version)
    pointer = store.current_version()
    if pointer is None or pointer.dict_version != dict_version:
        raise TransitionError("rollback flip did not land on the target version")
    return pointer


def _guard_records(store: PointerStore, dict_version: int) -> tuple[EpochRecord, ...]:
    """Epoch records for the publish guard, read fresh (STOP-1/2).

    Stores predating ``epoch_records`` fall back to retained epochs +
    per-epoch status (supersession order approximated by epoch
    number); the PG publish-guard trigger remains the authority.
    """
    epoch_records = getattr(store, "epoch_records", None)
    if epoch_records is not None:
        records: tuple[EpochRecord, ...] = epoch_records(dict_version)
        return records
    return tuple(
        EpochRecord(
            weights_epoch=epoch,
            status=store.epoch_status(dict_version, epoch) or "building",
            dropped=store.epoch_dropped(dict_version, epoch),
            superseded_seq=epoch,
        )
        for epoch in store.retained_epochs(dict_version)
    )


def stage_and_publish_epoch(store: PointerStore, staged: StagedEpoch) -> EpochPointer:
    """Stage a verified weights artefact and flip the epoch pointer.

    STOP-2: the flip is refused pre-flip (``PublishBlocked``) while
    unresolved suspects would leave more than ``RETENTION_EPOCHS``
    retained artefacts after it. The staged ``building`` row remains,
    so publishing again after resolving a suspect proceeds.
    """
    artifact = staged.artifact
    status = store.epoch_status(artifact.dict_version, artifact.weights_epoch)
    if status is None:
        store.stage_epoch(staged)
    elif status != "building":
        raise TransitionError(
            f"epoch ({artifact.dict_version}, {artifact.weights_epoch}) "
            f"already staged with status {status!r}"
        )
    suspects = publish_blocking_suspects(
        _guard_records(store, artifact.dict_version), artifact.weights_epoch
    )
    if suspects:
        raise PublishBlocked(artifact.dict_version, artifact.weights_epoch, suspects)
    store.flip_epoch(artifact.dict_version, artifact.weights_epoch)
    pointer = store.current_epoch(artifact.dict_version)
    if pointer is None or pointer.weights_epoch != artifact.weights_epoch:
        raise TransitionError("epoch flip did not land on the staged epoch")
    if pointer.weights_artifact_sha256 != artifact.sha256():
        raise TransitionError("epoch pointer sha after flip != staged weights sha")
    retained = store.retained_epochs(artifact.dict_version)
    if artifact.weights_epoch not in retained or len(retained) > RETENTION_EPOCHS:
        raise TransitionError(
            f"retention violated after publish: retained {retained}, "
            f"expected current {artifact.weights_epoch} within {RETENTION_EPOCHS} epochs"
        )
    return pointer


def rollback_epoch(store: PointerStore, dict_version: int, weights_epoch: int) -> EpochPointer:
    """Flip the epoch pointer back to the retained predecessor epoch.

    Fail-closed beyond the two-epoch window (A2): a dropped epoch can
    never become current again — recovery is publishing a fresh epoch.
    """
    status = store.epoch_status(dict_version, weights_epoch)
    if status != "superseded":
        raise TransitionError(
            f"rollback target epoch ({dict_version}, {weights_epoch}) "
            f"has status {status!r}, not 'superseded'"
        )
    if store.epoch_dropped(dict_version, weights_epoch):
        raise TransitionError(
            f"rollback target epoch ({dict_version}, {weights_epoch}) is dropped "
            f"(outside the {RETENTION_EPOCHS}-epoch retention window); "
            "publish a fresh epoch instead"
        )
    store.flip_epoch(dict_version, weights_epoch)
    pointer = store.current_epoch(dict_version)
    if pointer is None or pointer.weights_epoch != weights_epoch:
        raise TransitionError("epoch rollback flip did not land on the target epoch")
    return pointer
