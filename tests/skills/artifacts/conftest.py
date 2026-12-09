"""Fixtures: tiny synthetic dictionary bundles + an in-memory PointerStore."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from jobindex.skills.artifacts.loader import EpochPointer, VersionPointer
from jobindex.skills.artifacts.manifest import build_manifest, canonical_json_bytes
from jobindex.skills.artifacts.transitions import (
    EpochRecord,
    StagedEpoch,
    StagedVersion,
    publish_blocking_suspects,
    retention_drops,
)


def make_payload(dict_version: int = 1, *, pending: bool = False) -> dict[str, Any]:
    review = "auto_generated_pending" if pending else "double_reviewed"
    return {
        "dict_version": dict_version,
        "normalization_version": 1,
        "esco_version": "1.2.1",
        "onet_version": "31.0",
        "skills": [
            {
                "skill_id": 1,
                "concept_key": "onet:python",
                "label": "Python",
                "label_normalized": "python",
                "domain": "technology",
                "introduced_in": 1,
                "retired_in": None,
                "wave_introduced": 1,
                "source_class": "onet_cc_by_4_0",
            },
            {
                "skill_id": 2,
                "concept_key": "onet:sql",
                "label": "SQL",
                "label_normalized": "sql",
                "domain": "technology",
                "introduced_in": 1,
                "retired_in": None,
                "wave_introduced": 1,
                "source_class": "onet_cc_by_4_0",
            },
            {
                "skill_id": 3,
                "concept_key": "jobindex:coined thing",
                "label": "Coined Thing",
                "label_normalized": "coined thing",
                "domain": "other",
                "introduced_in": 1,
                "retired_in": None,
                "wave_introduced": 1,
                "source_class": "jobindex_original",
            },
        ],
        "aliases": [
            {
                "skill_id": 1,
                "surface_form": "Python",
                "surface_form_normalized": "python",
                "match_mode": "token",
                "context_rule_ref": None,
                "review_status": review,
                "introduced_in": 1,
                "retired_in": None,
            },
            {
                "skill_id": 1,
                "surface_form": "py",
                "surface_form_normalized": "py",
                "match_mode": "token",
                "context_rule_ref": None,
                "review_status": "double_reviewed",
                "introduced_in": 1,
                "retired_in": None,
            },
            {
                "skill_id": 2,
                "surface_form": "SQL",
                "surface_form_normalized": "sql",
                "match_mode": "exact_case_sensitive",
                "context_rule_ref": None,
                "review_status": "double_reviewed",
                "introduced_in": 1,
                "retired_in": None,
            },
            {
                "skill_id": 3,
                "surface_form": "Coined Thing",
                "surface_form_normalized": "coined thing",
                "match_mode": "ngram",
                "context_rule_ref": None,
                "review_status": "double_reviewed",
                "introduced_in": 1,
                "retired_in": None,
            },
        ],
        "mappings": [
            {
                "skill_id": 1,
                "source": "onet",
                "source_version": "31.0",
                "upstream_concept_id": "onet:python",
                "upstream_label": "Python",
                "modification_type": "verbatim_label",
                "licence": "CC-BY-4.0",
                "segregation_flag": "none",
                "include_in_seed": True,
                "curation_status": "accepted",
                "concept_key": "onet:python",
            },
            {
                "skill_id": 3,
                "source": "jobindex",
                "source_version": "1",
                "upstream_concept_id": None,
                "upstream_label": None,
                "modification_type": "coined",
                "licence": "JobIndex-original",
                "segregation_flag": "none",
                "include_in_seed": True,
                "curation_status": "accepted",
                "concept_key": "jobindex:coined thing",
            },
            {
                "skill_id": None,
                "source": "esco",
                "source_version": "1.2.1",
                "upstream_concept_id": "esco:transversal/x",
                "upstream_label": "Transversal X",
                "modification_type": "verbatim_label",
                "licence": "CC-BY-SA-4.0",
                "segregation_flag": "transversal_cc_by_sa",
                "include_in_seed": False,
                "curation_status": "rejected",
                "concept_key": "esco:transversal/x",
            },
        ],
        "stoplist": [],
        "counts": {},
        "gates": {},
    }


def make_registry() -> dict[str, Any]:
    return {
        "registry_version": 1,
        "policy": "append-only; IDs never reused",
        "entries": [
            {"skill_id": 1, "concept_key": "onet:python", "allocated_in": 1},
            {"skill_id": 2, "concept_key": "onet:sql", "allocated_in": 1},
            {"skill_id": 3, "concept_key": "jobindex:coined thing", "allocated_in": 1},
            {"skill_id": 4, "concept_key": "onet:future skill", "allocated_in": 1},
        ],
    }


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    """A valid v1 bundle: payload + registry + manifest on disk."""
    payload_bytes = canonical_json_bytes(make_payload())
    registry_bytes = canonical_json_bytes(make_registry())
    manifest = build_manifest(
        payload_bytes,
        registry_bytes,
        artifact_file="dictionary_v1.json",
        id_registry_file="id_registry.json",
        built_utc="2026-12-09 00:00 UTC",
    )
    (tmp_path / "dictionary_v1.json").write_bytes(payload_bytes)
    (tmp_path / "id_registry.json").write_bytes(registry_bytes)
    (tmp_path / "manifest_v1.json").write_bytes(canonical_json_bytes(manifest.to_json_dict()))
    return tmp_path


class FakePointerStore:
    """In-memory PointerStore mirroring the spec SQL semantics."""

    def __init__(self) -> None:
        self.versions: dict[int, dict[str, Any]] = {}
        self.epochs: dict[tuple[int, int], dict[str, Any]] = {}
        self.registry_rows: list[tuple[int, int, int | None, int | None]] = []
        self._supersede_seq = 0

    def _pointer_for(self, row: dict[str, Any]) -> VersionPointer:
        # F-S11-2: pointer reads carry the PG-pinned counts/gates.
        return VersionPointer(
            dict_version=row["dict_version"],
            artifact_sha256=row["artifact_sha256"],
            id_registry_sha256=row["id_registry_sha256"],
            skill_count=row["skill_count"],
            alias_count=row["alias_count"],
            mapping_count=row["mapping_count"],
            pending_alias_count=row["pending_alias_count"],
            gate_q1_count=row["gate_q1_count"],
            gate_q6_count=row["gate_q6_count"],
        )

    def current_version(self) -> VersionPointer | None:
        for row in self.versions.values():
            if row["status"] == "active":
                return self._pointer_for(row)
        return None

    def version_pointer(self, dict_version: int) -> VersionPointer | None:
        row = self.versions.get(dict_version)
        return self._pointer_for(row) if row else None

    def stage_version(self, staged: StagedVersion) -> None:
        m = staged.manifest
        self.versions[m.dict_version] = {
            "dict_version": m.dict_version,
            "status": "building",
            "artifact_sha256": m.artifact_sha256,
            "id_registry_sha256": m.id_registry_sha256,
            "skill_count": m.counts.skills,
            "alias_count": m.counts.aliases,
            "mapping_count": m.counts.mappings,
            "pending_alias_count": m.counts.pending_aliases,
            "gate_q1_count": m.gates.q1_segregated_resolved,
            "gate_q6_count": m.gates.q6_ambiguous_forms,
        }
        self.registry_rows.extend(staged.new_skill_ids)

    def flip_version(self, dict_version: int) -> None:
        target = self.versions[dict_version]
        assert target["pending_alias_count"] == 0, "guard: pending aliases"
        assert target["gate_q1_count"] == 0, "guard: Q1"
        assert target["gate_q6_count"] == 0, "guard: Q6"
        assert target["status"] in ("building", "superseded"), "guard: transition"
        for row in self.versions.values():
            if row["status"] == "active":
                row["status"] = "superseded"
        target["status"] = "active"

    def version_status(self, dict_version: int) -> str | None:
        row = self.versions.get(dict_version)
        return row["status"] if row else None

    def epoch_pointer(self, dict_version: int, weights_epoch: int) -> EpochPointer | None:
        row = self.epochs.get((dict_version, weights_epoch))
        if row is None:
            return None
        return EpochPointer(
            dict_version=dict_version,
            weights_epoch=row["weights_epoch"],
            weights_artifact_sha256=row["weights_artifact_sha256"],
            df_vector_hash=row["df_vector_hash"],
            status=row["status"],
            dropped=row["dropped"],
            retired=row["retired"],
            superseded_at=row["superseded_at"],
        )

    def current_epoch(self, dict_version: int) -> EpochPointer | None:
        for (dv, we), row in self.epochs.items():
            if dv == dict_version and row["status"] == "current":
                return self.epoch_pointer(dv, we)
        return None

    def stage_epoch(self, staged: StagedEpoch) -> None:
        a = staged.artifact
        self.epochs[(a.dict_version, a.weights_epoch)] = {
            "weights_epoch": a.weights_epoch,
            "status": "building",
            "weights_artifact_sha256": a.sha256(),
            "df_vector_hash": a.df_vector_hash,
            "dropped": False,
            "retired": False,
            "superseded_at": None,
            "superseded_seq": 0,
            "pre_suspect_status": None,
        }

    def flip_epoch(self, dict_version: int, weights_epoch: int) -> None:
        target = self.epochs[(dict_version, weights_epoch)]
        assert target["status"] in ("building", "superseded"), "guard: epoch transition"
        assert not target["dropped"], "guard: dropped epoch cannot become current"
        if target["status"] == "building":
            # STOP-2 publish guard mirror (spec-SQL BEFORE trigger).
            suspects = publish_blocking_suspects(
                self.epoch_records(dict_version), weights_epoch
            )
            assert not suspects, f"publish guard: unresolved suspects {suspects}"
        for (dv, _), row in self.epochs.items():
            if dv == dict_version and row["status"] == "current":
                row["status"] = "superseded"
                self._supersede_seq += 1
                row["superseded_seq"] = self._supersede_seq
                row["superseded_at"] = row["superseded_at"] or _EPOCH_TIME
        target["status"] = "current"
        # Two-epoch retention in the same "transaction" (A2).
        records = tuple(
            EpochRecord(
                weights_epoch=row["weights_epoch"],
                status=row["status"],
                dropped=row["dropped"],
                pre_suspect_status=row["pre_suspect_status"],
                superseded_seq=row["superseded_seq"],
            )
            for (dv, _), row in self.epochs.items()
            if dv == dict_version
        )
        for dropped_epoch in retention_drops(records, weights_epoch):
            self.epochs[(dict_version, dropped_epoch)]["dropped"] = True

    def epoch_status(self, dict_version: int, weights_epoch: int) -> str | None:
        row = self.epochs.get((dict_version, weights_epoch))
        return row["status"] if row else None

    def epoch_dropped(self, dict_version: int, weights_epoch: int) -> bool:
        row = self.epochs.get((dict_version, weights_epoch))
        return bool(row and row["dropped"])

    def retained_epochs(self, dict_version: int) -> tuple[int, ...]:
        return tuple(
            sorted(
                we
                for (dv, we), row in self.epochs.items()
                if dv == dict_version and not row["dropped"] and row["status"] != "building"
            )
        )

    def epoch_records(self, dict_version: int) -> tuple[EpochRecord, ...]:
        return tuple(
            EpochRecord(
                weights_epoch=row["weights_epoch"],
                status=row["status"],
                dropped=row["dropped"],
                pre_suspect_status=row["pre_suspect_status"],
                superseded_seq=row["superseded_seq"],
            )
            for (dv, _), row in sorted(self.epochs.items())
            if dv == dict_version
        )

    def mark_suspect(self, dict_version: int, weights_epoch: int) -> None:
        row = self.epochs[(dict_version, weights_epoch)]
        row["pre_suspect_status"] = row["status"]
        row["status"] = "suspect"

    def clear_suspect(self, dict_version: int, weights_epoch: int) -> None:
        """M22 §4.2 clearing: restore pre-suspect status (artefact kept)."""
        row = self.epochs[(dict_version, weights_epoch)]
        assert row["status"] == "suspect", "only a suspect epoch can be cleared"
        restored = row["pre_suspect_status"] or "superseded"
        if restored == "current" and any(
            other["status"] == "current"
            for (dv, _), other in self.epochs.items()
            if dv == dict_version
        ):
            restored = "superseded"
        if restored == "superseded" and row["superseded_seq"] == 0:
            self._supersede_seq += 1
            row["superseded_seq"] = self._supersede_seq
            row["superseded_at"] = row["superseded_at"] or _EPOCH_TIME
        row["status"] = restored
        row["pre_suspect_status"] = None

    def mark_unsafe(self, dict_version: int, weights_epoch: int) -> None:
        row = self.epochs[(dict_version, weights_epoch)]
        row["status"] = "unsafe"
        row["dropped"] = True  # unsafe transition drops the artefact (A2)


@pytest.fixture
def store() -> FakePointerStore:
    return FakePointerStore()


_EPOCH_TIME = datetime(2026, 12, 9, tzinfo=UTC)


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")
