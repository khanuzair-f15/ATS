"""S11 artefact loader: load + verify + serve-or-refuse (design §4-§6).

An instance serves skill features only when its loaded artefact SHA
equals the PostgreSQL current-version pointer. Every failure raises
``SkillFeaturesUnavailable`` (or an ``ArtifactError`` subclass) —
callers must treat that as "skill features off, plain search
unaffected", never as a reason to serve unverified data.

Fresh-read contract (STOP-1 ruling, design §4.1/§12.4): servability
and epoch-state checks — ``classify_epoch_state``, ``load_weights``'s
epoch pointer, dictionary-retention — read PG **fresh at validation
time**. A pointer TTL, if used at all, applies only to dictionary-
version propagation for staging (noticing a newer ``VersionPointer``
to reload), never to servability: suspect/unsafe stop-serving and
dict-retired restarts take effect from the revocation commit, with
zero TTL window. Callers must pass freshly read pointers; this
module caches no servability state.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from jobindex.skills.artifacts.manifest import (
    ArtifactError,
    ArtifactManifest,
    load_manifest_file,
    read_bundle_file,
    verify_manifest,
)
from jobindex.skills.artifacts.weights import WeightsArtifact, verify_weights_artifact
from jobindex.skills.dictionary.normalize import normalize_surface


class SkillFeaturesUnavailable(ArtifactError):
    """Skill features must not be served (fail closed, design §5)."""


@dataclass(frozen=True)
class VersionPointer:
    """The PG current-version pointer for one dictionary version.

    F-S11-2: the pointer read also carries the PG-pinned counts/gates
    (``skill_count`` … ``gate_q6_count`` from the version row).
    ``PointerStore`` implementations must populate them; the loader
    compares them against counts/gates recomputed from the artefact
    bytes and refuses on any mismatch, so a dishonest staging write
    (e.g. ``pending_alias_count`` forced to 0) produces a version no
    honest instance serves (design §8.1(a)). Pins are all-or-nothing:
    a partially pinned pointer is refused; a pin-less pointer
    violates the store contract and is tolerated only for legacy
    test doubles (no cross-check possible).
    """

    dict_version: int
    artifact_sha256: str
    id_registry_sha256: str
    skill_count: int | None = None
    alias_count: int | None = None
    mapping_count: int | None = None
    pending_alias_count: int | None = None
    gate_q1_count: int | None = None
    gate_q6_count: int | None = None

    def pin_mismatches(self, manifest: ArtifactManifest) -> tuple[str, ...]:
        """PG pins that disagree with the manifest's recomputed values.

        ``verify_manifest`` has already proven manifest counts/gates
        equal recomputation from the bytes, so comparing pins to the
        manifest is comparing pins to recomputation. Empty when the
        pointer carries no pins (legacy store) or all pins agree.
        """
        pins = (
            ("skill_count", self.skill_count, manifest.counts.skills),
            ("alias_count", self.alias_count, manifest.counts.aliases),
            ("mapping_count", self.mapping_count, manifest.counts.mappings),
            ("pending_alias_count", self.pending_alias_count, manifest.counts.pending_aliases),
            ("gate_q1_count", self.gate_q1_count, manifest.gates.q1_segregated_resolved),
            ("gate_q6_count", self.gate_q6_count, manifest.gates.q6_ambiguous_forms),
        )
        present = [p for p in pins if p[1] is not None]
        if not present:
            return ()
        mismatches = [
            f"{name}: PG pin {pin} != recomputed {actual}"
            for name, pin, actual in pins
            if pin is not None and pin != actual
        ]
        if len(present) != len(pins):
            mismatches.append("pointer carries partial pinned counts/gates")
        return tuple(mismatches)

    def check_pins(self, manifest: ArtifactManifest) -> None:
        """Fail closed when PG pins disagree with recomputed counts/gates."""
        mismatches = self.pin_mismatches(manifest)
        if mismatches:
            raise SkillFeaturesUnavailable(
                f"dict v{self.dict_version} pinned counts/gates mismatch "
                f"(dishonest or drifted staging write): {'; '.join(mismatches)}"
            )


@dataclass(frozen=True)
class EpochPointer:
    """The PG epoch pointer: which weights artefact an epoch serves.

    ``status``/``dropped``/``retired``/``superseded_at`` mirror the PG
    epoch row so servability can be decided without trusting bundle
    contents: a dropped epoch is unservable even while its bytes are
    still present in a not-yet-redeployed bundle (amendment A2).
    """

    dict_version: int
    weights_epoch: int
    weights_artifact_sha256: str
    df_vector_hash: str
    status: str = "current"
    dropped: bool = False
    retired: bool = False
    superseded_at: datetime | None = None


SUPERSEDED_SERVABLE_WINDOW = timedelta(hours=24)
"""Freeze age cap: a superseded-safe epoch serves cursors ≤ 24 h."""

EpochCursorState = Literal["current", "superseded_safe", "suspect", "unsafe", "retired", "unknown"]


def classify_epoch_state(
    pointer: EpochPointer | None,
    *,
    now: datetime,
    dict_retained: bool = True,
) -> EpochCursorState:
    """Map a PG epoch row to the M22 cursor epoch state (design §11).

    Servable iff current, or superseded-safe: retained (not dropped),
    not retired, dict retained, and superseded ≤ 24 h ago (freeze age
    cap, evaluated at validation time). Dropped/retired/expired map to
    ``retired`` — the cursor layer turns that into the fail-closed
    pagination-restart code, never a re-score under newer weights.

    STOP-1: ``pointer`` and ``dict_retained`` must be read fresh from
    PG at validation time (never TTL-cached), so a suspect/unsafe
    marking or dictionary retirement is honoured from its commit.
    Mirrors ``skill_epoch_cursor_state`` in the spec SQL (STOP-3),
    including check order: suspect/unsafe outrank retired/dropped.
    """
    if pointer is None:
        return "unknown"
    if pointer.status == "suspect":
        return "suspect"
    if pointer.status == "unsafe":
        return "unsafe"
    if pointer.dropped or pointer.retired or not dict_retained:
        return "retired"
    if pointer.status == "current":
        return "current"
    if pointer.status == "superseded":
        if pointer.superseded_at is None:
            return "retired"
        superseded_at = pointer.superseded_at
        if superseded_at.tzinfo is None:
            superseded_at = superseded_at.replace(tzinfo=UTC)
        # RM-C-SEC-15: a future superseded_at (owner write / clock
        # skew) fails closed instead of classifying superseded-safe.
        if superseded_at <= now and now - superseded_at <= SUPERSEDED_SERVABLE_WINDOW:
            return "superseded_safe"
        return "retired"
    return "unknown"


@dataclass(frozen=True)
class LoadedSkill:
    skill_id: int
    label: str
    label_normalized: str
    domain: str
    introduced_in: int
    retired_in: int | None


@dataclass(frozen=True)
class LoadedAlias:
    skill_id: int
    surface_form_normalized: str
    match_mode: str
    context_rule_ref: str | None
    review_status: str


@dataclass(frozen=True)
class LoadedDictionary:
    """Immutable in-memory snapshot; operations pin one at start (§4.3)."""

    manifest: ArtifactManifest
    skills: dict[int, LoadedSkill]
    aliases_by_normalized: dict[str, tuple[LoadedAlias, ...]]
    picker_index: tuple[tuple[str, int], ...]  # (normalized form, skill_id), sorted

    @property
    def pointer(self) -> VersionPointer:
        """Pointer for the loaded snapshot, pins = recomputed counts/gates."""
        return VersionPointer(
            dict_version=self.manifest.dict_version,
            artifact_sha256=self.manifest.artifact_sha256,
            id_registry_sha256=self.manifest.id_registry_sha256,
            skill_count=self.manifest.counts.skills,
            alias_count=self.manifest.counts.aliases,
            mapping_count=self.manifest.counts.mappings,
            pending_alias_count=self.manifest.counts.pending_aliases,
            gate_q1_count=self.manifest.gates.q1_segregated_resolved,
            gate_q6_count=self.manifest.gates.q6_ambiguous_forms,
        )

    @property
    def skill_ids(self) -> frozenset[int]:
        return frozenset(self.skills)

    def search_labels(self, query: str, *, limit: int = 20) -> tuple[LoadedSkill, ...]:
        """Skill picker: prefix matches first, then substring (design §6.3)."""
        needle = normalize_surface(query)
        if not needle or limit <= 0:
            return ()
        prefix: list[int] = []
        substring: list[int] = []
        seen: set[int] = set()
        for form, sid in self.picker_index:
            if sid in seen:
                continue
            if form.startswith(needle):
                prefix.append(sid)
                seen.add(sid)
            elif needle in form:
                substring.append(sid)
                seen.add(sid)
            if len(prefix) >= limit:
                break
        ordered = (prefix + substring)[:limit]
        return tuple(self.skills[sid] for sid in ordered)


def load_dictionary(
    bundle_dir: Path,
    manifest_file: str,
    *,
    pointer: VersionPointer,
) -> LoadedDictionary:
    """Load and fully verify a dictionary artefact from the bundle.

    ``pointer`` (the PG current-version pointer) is mandatory: a
    self-consistent forged bundle must never load, so there is no
    pointer-less path. The loaded SHAs and PG-pinned counts/gates must
    equal the pointer exactly or loading refuses.
    """
    manifest = load_manifest_file(bundle_dir, manifest_file)
    if manifest.dict_version != pointer.dict_version:
        raise SkillFeaturesUnavailable(
            f"bundle manifest is dict v{manifest.dict_version}, "
            f"PG pointer is v{pointer.dict_version}"
        )
    if manifest.artifact_sha256 != pointer.artifact_sha256:
        raise SkillFeaturesUnavailable("manifest artefact sha != PG pointer sha")
    if manifest.id_registry_sha256 != pointer.id_registry_sha256:
        raise SkillFeaturesUnavailable("manifest registry sha != PG pointer sha")
    artifact_bytes = read_bundle_file(bundle_dir, manifest.artifact_file)
    registry_bytes = read_bundle_file(bundle_dir, manifest.id_registry_file)
    payload = verify_manifest(
        manifest,
        artifact_bytes,
        registry_bytes,
        expected_artifact_sha256=pointer.artifact_sha256,
        expected_id_registry_sha256=pointer.id_registry_sha256,
    )
    # F-S11-2: PG pins vs counts/gates recomputed from the bytes
    # (verify_manifest proved manifest == recomputation).
    pointer.check_pins(manifest)
    skills: dict[int, LoadedSkill] = {}
    for raw in payload["skills"]:
        skill = LoadedSkill(
            skill_id=int(raw["skill_id"]),
            label=str(raw["label"]),
            label_normalized=str(raw["label_normalized"]),
            domain=str(raw.get("domain", "other")),
            introduced_in=int(raw["introduced_in"]),
            retired_in=raw.get("retired_in"),
        )
        skills[skill.skill_id] = skill
    aliases: dict[str, list[LoadedAlias]] = {}
    picker: list[tuple[str, int]] = [
        (skill.label_normalized, skill.skill_id)
        for skill in skills.values()
        if skill.retired_in is None
    ]
    for raw in payload["aliases"]:
        if raw.get("retired_in") is not None:
            continue
        # A retired skill must not surface through its aliases: picker and
        # extraction indexes exclude retired skills entirely (RM-C-SEC-08).
        owner = skills.get(int(raw["skill_id"]))
        if owner is None or owner.retired_in is not None:
            continue
        alias = LoadedAlias(
            skill_id=int(raw["skill_id"]),
            surface_form_normalized=str(raw["surface_form_normalized"]),
            match_mode=str(raw["match_mode"]),
            context_rule_ref=raw.get("context_rule_ref"),
            review_status=str(raw.get("review_status", "")),
        )
        aliases.setdefault(alias.surface_form_normalized, []).append(alias)
        picker.append((alias.surface_form_normalized, alias.skill_id))
    picker.sort()
    return LoadedDictionary(
        manifest=manifest,
        skills=skills,
        aliases_by_normalized={k: tuple(v) for k, v in aliases.items()},
        picker_index=tuple(picker),
    )


def load_weights(
    bundle_dir: Path,
    weights_file: str,
    *,
    dictionary: LoadedDictionary,
    epoch: EpochPointer,
) -> WeightsArtifact:
    """Load and verify the weights artefact for one epoch (fail closed).

    STOP-1: ``epoch`` must be the freshly read PG epoch pointer —
    its status/dropped/retired fields decide servability at load
    time; a TTL-cached pointer would resurrect revoked epochs.
    """
    if epoch.dropped or epoch.retired:
        raise SkillFeaturesUnavailable(
            f"epoch ({epoch.dict_version}, {epoch.weights_epoch}) is dropped/retired; "
            "its artefact must not be served even if bytes remain in the bundle"
        )
    if epoch.status in ("suspect", "unsafe"):
        raise SkillFeaturesUnavailable(
            f"epoch ({epoch.dict_version}, {epoch.weights_epoch}) is {epoch.status}; "
            "zero servability window"
        )
    if epoch.dict_version != dictionary.manifest.dict_version:
        raise SkillFeaturesUnavailable(
            f"epoch is for dict v{epoch.dict_version}, loaded dictionary is "
            f"v{dictionary.manifest.dict_version}"
        )
    data = read_bundle_file(bundle_dir, weights_file)
    artifact = verify_weights_artifact(
        data,
        expected_sha256=epoch.weights_artifact_sha256,
        all_skill_ids=dictionary.skill_ids,
        expected_df_vector_hash=epoch.df_vector_hash,
    )
    if artifact.weights_epoch != epoch.weights_epoch:
        raise SkillFeaturesUnavailable(
            f"weights artefact is epoch {artifact.weights_epoch}, "
            f"PG pointer is {epoch.weights_epoch}"
        )
    return artifact


class ArtifactGate:
    """Serving gate: holds the loaded snapshot, checks PG currency (§4.1).

    ``ensure_current`` is called before serving skill features. If the
    PG pointer has moved past the loaded snapshot the gate refuses
    (outdated instance) until ``reload`` succeeds — it never serves a
    version PG no longer points at, outside already-pinned operations
    that captured ``snapshot`` earlier.

    STOP-1 scope: the ``VersionPointer`` this gate compares against
    is the dictionary-version propagation signal — the only pointer
    a short TTL may cover (staging/reload noticing). Epoch
    servability is not gated here and must never be TTL-cached:
    validate it fresh via ``classify_epoch_state``/``load_weights``
    on every serving/cursor-validation path.
    """

    def __init__(self, bundle_dir: Path, manifest_file: str) -> None:
        self._bundle_dir = bundle_dir
        self._manifest_file = manifest_file
        self._loaded: LoadedDictionary | None = None

    @property
    def snapshot(self) -> LoadedDictionary | None:
        return self._loaded

    def reload(self, pointer: VersionPointer) -> LoadedDictionary:
        loaded = load_dictionary(self._bundle_dir, self._manifest_file, pointer=pointer)
        self._loaded = loaded
        return loaded

    def ensure_current(self, pointer: VersionPointer) -> LoadedDictionary:
        if self._loaded is None:
            return self.reload(pointer)
        loaded_pointer = self._loaded.pointer
        if (loaded_pointer.dict_version, loaded_pointer.artifact_sha256,
                loaded_pointer.id_registry_sha256) != (
                pointer.dict_version, pointer.artifact_sha256,
                pointer.id_registry_sha256):
            raise SkillFeaturesUnavailable(
                f"loaded dict v{self._loaded.manifest.dict_version} "
                f"({self._loaded.manifest.artifact_sha256[:12]}…) is not the PG "
                f"current v{pointer.dict_version} ({pointer.artifact_sha256[:12]}…); "
                "reload required"
            )
        # F-S11-2: even with matching SHAs, PG pins must agree with
        # the counts/gates recomputed at load — a dishonest staging
        # write that flipped after this snapshot loaded must not
        # keep serving through the gate.
        pointer.check_pins(self._loaded.manifest)
        return self._loaded
