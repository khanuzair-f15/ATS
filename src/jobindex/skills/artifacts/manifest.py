"""S11 dictionary artefact manifest: build, verify, ID-stability (design §3).

The manifest pins a dictionary payload and its ID registry by SHA-256
and carries counts/gates *computed from the payload* (never copied
from payload self-reports). PostgreSQL stores the same SHAs/counts in
``skill_dictionary_version`` at stage time; instances recompute at
load and refuse to serve on any mismatch (fail closed, design §5).

Stdlib only. No database access: staging writes go through
``transitions.PointerStore``.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FORMAT_VERSION = 1
SUPPORTED_FORMAT_VERSIONS = frozenset({1})

REVIEWED_STATUSES = frozenset({"single_reviewed", "double_reviewed"})
SEGREGATED_FLAGS = frozenset({"transversal_cc_by_sa", "isco08_derived", "other_share_alike"})
KNOWN_LICENCES = frozenset({"CC-BY-4.0", "CC-BY-SA-4.0", "JobIndex-original"})
KNOWN_SOURCES = frozenset({"esco", "onet", "jobindex"})


class ArtifactError(RuntimeError):
    """Base class: any artefact problem means skill features are unavailable."""


class MissingArtifactError(ArtifactError):
    """A required artefact file is absent from the bundle."""


class CorruptArtifactError(ArtifactError):
    """Bytes do not match their pinned SHA-256, or payload is malformed."""


class IncompatibleFormatError(ArtifactError):
    """The artefact declares a format_version this code does not support."""


class IdStabilityError(ArtifactError):
    """Dictionary IDs disagree with the append-only ID registry."""


class ValidationError(ArtifactError):
    """A build-time validation (design §3.3) failed; manifest refused."""


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_bytes(payload: Any) -> bytes:
    """Byte-stable JSON: sorted keys, compact separators, UTF-8."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


@dataclass(frozen=True)
class ArtifactCounts:
    skills: int
    aliases: int
    mappings: int
    pending_aliases: int
    registry_ids: int


@dataclass(frozen=True)
class ArtifactGates:
    q1_segregated_resolved: int
    q6_ambiguous_forms: int


@dataclass(frozen=True)
class ArtifactManifest:
    format_version: int
    dict_version: int
    artifact_file: str
    artifact_sha256: str
    id_registry_file: str
    id_registry_sha256: str
    normalization_version: int
    esco_version: str | None
    onet_version: str | None
    counts: ArtifactCounts
    gates: ArtifactGates
    licence_refs: tuple[str, ...]
    provenance_refs: tuple[str, ...]
    built_utc: str

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "format_version": self.format_version,
            "dict_version": self.dict_version,
            "artifact_file": self.artifact_file,
            "artifact_sha256": self.artifact_sha256,
            "id_registry_file": self.id_registry_file,
            "id_registry_sha256": self.id_registry_sha256,
            "normalization_version": self.normalization_version,
            "esco_version": self.esco_version,
            "onet_version": self.onet_version,
            "counts": {
                "skills": self.counts.skills,
                "aliases": self.counts.aliases,
                "mappings": self.counts.mappings,
                "pending_aliases": self.counts.pending_aliases,
                "registry_ids": self.counts.registry_ids,
            },
            "gates": {
                "q1_segregated_resolved": self.gates.q1_segregated_resolved,
                "q6_ambiguous_forms": self.gates.q6_ambiguous_forms,
            },
            "licence_refs": list(self.licence_refs),
            "provenance_refs": list(self.provenance_refs),
            "built_utc": self.built_utc,
        }

    @classmethod
    def from_json_dict(cls, raw: Any) -> ArtifactManifest:
        if not isinstance(raw, dict):
            raise CorruptArtifactError("manifest is not a JSON object")

        def strict_int(value: Any, field: str) -> int:
            if not isinstance(value, int) or isinstance(value, bool):
                raise CorruptArtifactError(f"manifest field {field} is not an integer")
            return value

        try:
            counts = raw["counts"]
            gates = raw["gates"]
            return cls(
                format_version=strict_int(raw["format_version"], "format_version"),
                dict_version=strict_int(raw["dict_version"], "dict_version"),
                artifact_file=str(raw["artifact_file"]),
                artifact_sha256=str(raw["artifact_sha256"]),
                id_registry_file=str(raw["id_registry_file"]),
                id_registry_sha256=str(raw["id_registry_sha256"]),
                normalization_version=strict_int(
                    raw["normalization_version"], "normalization_version"),
                esco_version=raw.get("esco_version"),
                onet_version=raw.get("onet_version"),
                counts=ArtifactCounts(
                    skills=strict_int(counts["skills"], "counts.skills"),
                    aliases=strict_int(counts["aliases"], "counts.aliases"),
                    mappings=strict_int(counts["mappings"], "counts.mappings"),
                    pending_aliases=strict_int(counts["pending_aliases"], "counts.pending_aliases"),
                    registry_ids=strict_int(counts["registry_ids"], "counts.registry_ids"),
                ),
                gates=ArtifactGates(
                    q1_segregated_resolved=strict_int(
                        gates["q1_segregated_resolved"], "gates.q1_segregated_resolved"),
                    q6_ambiguous_forms=strict_int(
                        gates["q6_ambiguous_forms"], "gates.q6_ambiguous_forms"),
                ),
                licence_refs=tuple(str(x) for x in raw.get("licence_refs", ())),
                provenance_refs=tuple(str(x) for x in raw.get("provenance_refs", ())),
                built_utc=str(raw.get("built_utc", "")),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise CorruptArtifactError(f"manifest malformed: {exc}") from exc


def _require_format(manifest: ArtifactManifest) -> None:
    if manifest.format_version not in SUPPORTED_FORMAT_VERSIONS:
        raise IncompatibleFormatError(
            f"manifest format_version {manifest.format_version} unsupported; "
            f"supported: {sorted(SUPPORTED_FORMAT_VERSIONS)}"
        )


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise CorruptArtifactError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def _load_json_bytes(data: bytes, what: str) -> dict[str, Any]:
    try:
        parsed = json.loads(data, object_pairs_hook=_no_duplicate_keys)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as exc:
        raise CorruptArtifactError(f"{what} is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise CorruptArtifactError(f"{what} is not a JSON object")
    return parsed


def check_id_stability(
    payload: dict[str, Any],
    registry: dict[str, Any],
    previous_registry: dict[str, Any] | None = None,
) -> None:
    """Verify dictionary IDs against the append-only registry (design §3.3.2-3)."""
    entries = registry.get("entries")
    if not isinstance(entries, list):
        raise IdStabilityError("id registry has no entries list")
    by_id: dict[int, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise IdStabilityError(f"registry entry malformed: {entry!r}")
        sid = entry.get("skill_id")
        concept = entry.get("concept_key")
        if not isinstance(sid, int) or isinstance(sid, bool) or sid <= 0 \
                or not isinstance(concept, str):
            raise IdStabilityError(f"registry entry malformed: {entry!r}")
        if sid in by_id:
            raise IdStabilityError(f"registry skill_id {sid} allocated twice")
        by_id[sid] = concept
    if previous_registry is not None:
        for entry in previous_registry.get("entries", []):
            sid, concept = entry.get("skill_id"), entry.get("concept_key")
            if by_id.get(sid) != concept:
                raise IdStabilityError(
                    f"registry is not append-only: id {sid} was {concept!r}, now {by_id.get(sid)!r}"
                )
    seen: set[int] = set()
    for skill in payload.get("skills", []):
        if not isinstance(skill, dict):
            raise IdStabilityError(f"payload skill malformed: {skill!r}")
        sid = skill.get("skill_id")
        if not isinstance(sid, int) or isinstance(sid, bool) or sid <= 0:
            raise IdStabilityError(f"payload skill_id malformed: {sid!r}")
        if sid in seen:
            raise IdStabilityError(f"payload skill_id {sid} duplicated")
        seen.add(sid)
        if by_id.get(sid) != skill.get("concept_key"):
            raise IdStabilityError(
                f"skill {sid} concept_key {skill.get('concept_key')!r} "
                f"!= registry {by_id.get(sid)!r}"
            )
    for alias in payload.get("aliases", []):
        if not isinstance(alias, dict):
            raise IdStabilityError(f"payload alias malformed: {alias!r}")
        if alias.get("skill_id") not in seen:
            raise IdStabilityError(f"alias names unknown skill_id {alias.get('skill_id')!r}")
    for mapping in payload.get("mappings", []):
        if not isinstance(mapping, dict):
            raise IdStabilityError(f"payload mapping malformed: {mapping!r}")
        sid = mapping.get("skill_id")
        if sid is not None and sid not in seen:
            raise IdStabilityError(f"mapping names unknown skill_id {sid!r}")


def compute_counts_and_gates(
    payload: dict[str, Any], registry: dict[str, Any]
) -> tuple[ArtifactCounts, ArtifactGates]:
    """Compute counts/gates from the payload; raise on §3.3 violations."""
    skills = payload.get("skills", [])
    aliases = payload.get("aliases", [])
    mappings = payload.get("mappings", [])
    for section, items in (("skills", skills), ("aliases", aliases), ("mappings", mappings)):
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ValidationError(f"payload {section} must be a list of objects")
    skill_ids = {s.get("skill_id") for s in skills}

    for skill in skills:
        introduced, retired = skill.get("introduced_in"), skill.get("retired_in")
        if not isinstance(introduced, int) or isinstance(introduced, bool):
            raise ValidationError(f"skill {skill.get('skill_id')}: introduced_in malformed")
        if retired is not None and (
            not isinstance(retired, int) or isinstance(retired, bool) or retired <= introduced
        ):
            raise ValidationError(f"skill {skill.get('skill_id')}: retired_in <= introduced_in")

    active_forms: Counter[tuple[str, Any]] = Counter()
    forms_to_skills: dict[str, set[Any]] = {}
    forms_noncontext: set[str] = set()
    pending = 0
    for alias in aliases:
        form = alias.get("surface_form_normalized")
        if not isinstance(form, str) or not form.strip():
            raise ValidationError("alias with empty surface_form_normalized")
        mode = alias.get("match_mode")
        if mode == "context_required" and not alias.get("context_rule_ref"):
            raise ValidationError(f"alias {form!r}: context_required without context_rule_ref")
        if mode == "exact_case_sensitive" and not alias.get("surface_form"):
            raise ValidationError(f"alias {form!r}: exact_case_sensitive without case form")
        if alias.get("review_status") not in REVIEWED_STATUSES:
            pending += 1
        if alias.get("retired_in") is None:
            active_forms[(form, alias.get("skill_id"))] += 1
            forms_to_skills.setdefault(form, set()).add(alias.get("skill_id"))
            if mode != "context_required":
                forms_noncontext.add(form)
    dupes = [key for key, n in active_forms.items() if n > 1]
    if dupes:
        raise ValidationError(f"duplicate active aliases: {dupes[:3]!r}")
    q6 = sum(
        1 for form, sids in forms_to_skills.items() if len(sids) > 1 and form in forms_noncontext
    )

    q1 = 0
    for mapping in mappings:
        source, licence = mapping.get("source"), mapping.get("licence")
        flag = mapping.get("segregation_flag", "none")
        sid = mapping.get("skill_id")
        include = mapping.get("include_in_seed", True)
        if source not in KNOWN_SOURCES:
            raise ValidationError(f"mapping source {source!r} unknown")
        if licence not in KNOWN_LICENCES:
            raise ValidationError(f"mapping licence {licence!r} unknown")
        if (source == "jobindex") != (mapping.get("upstream_concept_id") is None):
            raise ValidationError("coined mapping must have no upstream concept (and vice versa)")
        if (source == "jobindex") != (licence == "JobIndex-original"):
            raise ValidationError(
                "coined mapping licence must be JobIndex-original (and vice versa)"
            )
        if flag != "none":
            if flag not in SEGREGATED_FLAGS:
                raise ValidationError(f"segregation_flag {flag!r} unknown")
            if sid is not None:
                q1 += 1  # Q1 gate count; the raise below makes it unstageable
            if include or sid is not None:
                raise ValidationError("segregated mapping must be excluded and carry no skill_id")
        if licence == "CC-BY-SA-4.0" and include:
            raise ValidationError("CC-BY-SA mapping included in seed")
        if include != (sid is not None):
            raise ValidationError("include_in_seed must equal (skill_id is not None)")
        if sid is not None and sid not in skill_ids:
            raise ValidationError(f"mapping skill_id {sid} not in payload skills")

    counts = ArtifactCounts(
        skills=len(skills),
        aliases=len(aliases),
        mappings=len(mappings),
        pending_aliases=pending,
        registry_ids=len(registry.get("entries", [])),
    )
    return counts, ArtifactGates(q1_segregated_resolved=q1, q6_ambiguous_forms=q6)


def build_manifest(
    artifact_bytes: bytes,
    registry_bytes: bytes,
    *,
    artifact_file: str,
    id_registry_file: str,
    provenance_refs: tuple[str, ...] = (),
    built_utc: str = "",
    previous_registry_bytes: bytes | None = None,
) -> ArtifactManifest:
    """Build a manifest from artefact bytes; refuses invalid payloads (§3.3)."""
    payload = _load_json_bytes(artifact_bytes, "dictionary artefact")
    registry = _load_json_bytes(registry_bytes, "id registry")
    previous = (
        _load_json_bytes(previous_registry_bytes, "previous id registry")
        if previous_registry_bytes is not None
        else None
    )
    check_id_stability(payload, registry, previous)
    counts, gates = compute_counts_and_gates(payload, registry)
    dict_version = payload.get("dict_version")
    if not isinstance(dict_version, int) or dict_version <= 0:
        raise ValidationError(f"payload dict_version malformed: {dict_version!r}")
    licences = sorted({str(m.get("licence")) for m in payload.get("mappings", [])})
    return ArtifactManifest(
        format_version=FORMAT_VERSION,
        dict_version=dict_version,
        artifact_file=artifact_file,
        artifact_sha256=sha256_hex(artifact_bytes),
        id_registry_file=id_registry_file,
        id_registry_sha256=sha256_hex(registry_bytes),
        normalization_version=int(payload.get("normalization_version", 0)),
        esco_version=payload.get("esco_version"),
        onet_version=payload.get("onet_version"),
        counts=counts,
        gates=gates,
        licence_refs=tuple(licences),
        provenance_refs=provenance_refs,
        built_utc=built_utc,
    )


def verify_manifest(
    manifest: ArtifactManifest,
    artifact_bytes: bytes,
    registry_bytes: bytes,
    *,
    expected_artifact_sha256: str | None = None,
    expected_id_registry_sha256: str | None = None,
) -> dict[str, Any]:
    """Verify bytes against the manifest (and PG-pinned SHAs when given).

    Returns the parsed payload. Raises an ArtifactError subclass on any
    mismatch — callers must treat that as fail-closed.
    """
    _require_format(manifest)
    artifact_sha = sha256_hex(artifact_bytes)
    if artifact_sha != manifest.artifact_sha256:
        raise CorruptArtifactError(
            f"artefact sha256 {artifact_sha} != manifest {manifest.artifact_sha256}"
        )
    if expected_artifact_sha256 is not None and artifact_sha != expected_artifact_sha256:
        raise CorruptArtifactError(
            f"artefact sha256 {artifact_sha} != PG pointer {expected_artifact_sha256}"
        )
    registry_sha = sha256_hex(registry_bytes)
    if registry_sha != manifest.id_registry_sha256:
        raise CorruptArtifactError(
            f"id registry sha256 {registry_sha} != manifest {manifest.id_registry_sha256}"
        )
    if expected_id_registry_sha256 is not None and registry_sha != expected_id_registry_sha256:
        raise CorruptArtifactError(
            f"id registry sha256 {registry_sha} != PG pointer {expected_id_registry_sha256}"
        )
    payload = _load_json_bytes(artifact_bytes, "dictionary artefact")
    registry = _load_json_bytes(registry_bytes, "id registry")
    if payload.get("dict_version") != manifest.dict_version:
        raise CorruptArtifactError(
            f"payload dict_version {payload.get('dict_version')!r} "
            f"!= manifest {manifest.dict_version}"
        )
    normalization_version = payload.get("normalization_version", 0)
    if not isinstance(normalization_version, int) or isinstance(normalization_version, bool):
        raise CorruptArtifactError("payload normalization_version malformed")
    if normalization_version != manifest.normalization_version:
        raise CorruptArtifactError("payload normalization_version != manifest")
    check_id_stability(payload, registry)
    counts, gates = compute_counts_and_gates(payload, registry)
    if counts != manifest.counts:
        raise CorruptArtifactError(f"recomputed counts {counts} != manifest {manifest.counts}")
    if gates != manifest.gates:
        raise CorruptArtifactError(f"recomputed gates {gates} != manifest {manifest.gates}")
    return payload


# Bundle files are attacker-influenceable bytes on disk; cap reads well
# above the largest legitimate artefact (dictionary v1 is ~22 MiB).
MAX_BUNDLE_FILE_BYTES = 256 * 1024 * 1024


def read_bundle_file(bundle_dir: Path, name: str) -> bytes:
    """Read ``name`` from ``bundle_dir``; the name must stay inside it.

    Manifest-declared file names are untrusted input: absolute paths and
    ``..`` escapes are refused, and oversized files are refused before
    hashing/parsing so a hostile bundle cannot exhaust memory at load.
    """
    if not name or Path(name).is_absolute():
        raise CorruptArtifactError(f"bundle file name {name!r} is not a relative path")
    base = bundle_dir.resolve()
    path = (base / name).resolve()
    if path != base and base not in path.parents:
        raise CorruptArtifactError(f"bundle file name {name!r} escapes the bundle directory")
    try:
        size = path.stat().st_size
    except FileNotFoundError as exc:
        raise MissingArtifactError(f"artefact file missing: {path}") from exc
    except OSError as exc:
        raise MissingArtifactError(f"artefact file unreadable: {path}: {exc}") from exc
    if size > MAX_BUNDLE_FILE_BYTES:
        raise CorruptArtifactError(
            f"artefact file {name!r} is {size} bytes; cap is {MAX_BUNDLE_FILE_BYTES}"
        )
    try:
        return path.read_bytes()
    except OSError as exc:
        raise MissingArtifactError(f"artefact file unreadable: {path}: {exc}") from exc


def load_manifest_file(bundle_dir: Path, manifest_file: str) -> ArtifactManifest:
    raw = _load_json_bytes(read_bundle_file(bundle_dir, manifest_file), "manifest")
    manifest = ArtifactManifest.from_json_dict(raw)
    _require_format(manifest)
    return manifest
