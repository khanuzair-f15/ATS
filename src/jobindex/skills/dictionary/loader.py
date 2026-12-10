"""Loader for built skill-dictionary artefacts (Gate 2 workstream T1).

Loads ``dictionary_v<version>.json`` from a build directory, verifies its
SHA-256 against ``build_manifest.json``, and exposes skills, aliases and
IDs to consumers. No database access; repository artefacts are canonical
(SCHEMA_DRAFT.md section 5 draft recommendation, frozen at Gate 1).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jobindex.skills.dictionary.normalize import NORMALIZATION_VERSION, normalize_surface

INT32_MAX = 2_147_483_647


class DictionaryLoadError(RuntimeError):
    """Raised when a dictionary artefact fails verification."""


@dataclass(frozen=True)
class Skill:
    skill_id: int
    label: str
    domain: str
    source_class: str
    wave_introduced: int
    introduced_in: int
    retired_in: int | None


@dataclass(frozen=True)
class Alias:
    skill_id: int
    surface_form: str
    surface_form_normalized: str
    alias_type: str
    match_mode: str
    context_rule_ref: str | None
    review_status: str


@dataclass(frozen=True)
class Dictionary:
    dict_version: int
    normalization_version: int
    skills: dict[int, Skill]
    aliases: tuple[Alias, ...]
    aliases_by_normalized: dict[str, tuple[Alias, ...]]
    manifest_sha256: str

    def visible_skill_ids(self) -> frozenset[int]:
        version = self.dict_version
        return frozenset(
            skill.skill_id
            for skill in self.skills.values()
            if skill.introduced_in <= version
            and (skill.retired_in is None or skill.retired_in > version)
        )

    def lookup(self, text: str) -> tuple[Alias, ...]:
        """Aliases whose normalized form equals the normalized input.

        Aliases of skills not visible at this dict version (retired
        or not yet introduced) are excluded (RM-C-SEC-23), so
        extraction-facing lookup cannot surface retired skills; the
        full alias tuple stays available as build data.
        """
        visible = self.visible_skill_ids()
        return tuple(
            alias
            for alias in self.aliases_by_normalized.get(normalize_surface(text), ())
            if alias.skill_id in visible
        )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_dictionary(build_dir: Path, dict_version: int = 1) -> Dictionary:
    manifest_path = build_dir / "build_manifest.json"
    artefact_path = build_dir / f"dictionary_v{dict_version}.json"
    if not manifest_path.is_file() or not artefact_path.is_file():
        raise DictionaryLoadError(f"missing manifest or artefact in {build_dir}")
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = manifest.get("artefacts", {}).get(artefact_path.name, {}).get("sha256")
    actual = _sha256(artefact_path)
    if expected != actual:
        raise DictionaryLoadError(
            f"manifest hash mismatch for {artefact_path.name}: {actual} != {expected}"
        )
    payload: dict[str, Any] = json.loads(artefact_path.read_text(encoding="utf-8"))
    if payload["dict_version"] != dict_version:
        raise DictionaryLoadError("artefact dict_version does not match requested version")
    if payload["normalization_version"] != NORMALIZATION_VERSION:
        raise DictionaryLoadError(
            f"normalization_version {payload['normalization_version']} != {NORMALIZATION_VERSION}"
        )
    skills: dict[int, Skill] = {}
    for row in payload["skills"]:
        skill = Skill(
            skill_id=int(row["skill_id"]),
            label=row["label"],
            domain=row["domain"],
            source_class=row["source_class"],
            wave_introduced=int(row["wave_introduced"]),
            introduced_in=int(row["introduced_in"]),
            retired_in=row["retired_in"],
        )
        if not 0 < skill.skill_id <= INT32_MAX:
            raise DictionaryLoadError(f"skill_id out of int32 range: {skill.skill_id}")
        if skill.skill_id in skills:
            raise DictionaryLoadError(f"duplicate skill_id: {skill.skill_id}")
        skills[skill.skill_id] = skill
    aliases = tuple(
        Alias(
            skill_id=int(row["skill_id"]),
            surface_form=row["surface_form"],
            surface_form_normalized=row["surface_form_normalized"],
            alias_type=row["alias_type"],
            match_mode=row["match_mode"],
            context_rule_ref=row["context_rule_ref"],
            review_status=row["review_status"],
        )
        for row in payload["aliases"]
    )
    for alias in aliases:
        if alias.skill_id not in skills:
            raise DictionaryLoadError(f"alias references unknown skill_id {alias.skill_id}")
        if alias.surface_form_normalized != normalize_surface(alias.surface_form):
            raise DictionaryLoadError(f"alias normalized form drift: {alias.surface_form!r}")
    by_normalized: dict[str, list[Alias]] = {}
    for alias in aliases:
        by_normalized.setdefault(alias.surface_form_normalized, []).append(alias)
    return Dictionary(
        dict_version=dict_version,
        normalization_version=NORMALIZATION_VERSION,
        skills=skills,
        aliases=aliases,
        aliases_by_normalized={key: tuple(value) for key, value in by_normalized.items()},
        manifest_sha256=_sha256(manifest_path),
    )
