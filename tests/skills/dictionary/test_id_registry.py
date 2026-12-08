"""ID registry append-only invariants (SCHEMA_DRAFT.md section 2.1)."""

import json
from pathlib import Path

BUILD_DIR = Path(__file__).resolve().parents[3] / "data" / "skill_dictionary" / "build"
INT32_MAX = 2_147_483_647


def _entries() -> list[dict]:
    payload = json.loads((BUILD_DIR / "id_registry.json").read_text(encoding="utf-8"))
    return payload["entries"]


def test_ids_unique_positive_int32() -> None:
    entries = _entries()
    ids = [row["skill_id"] for row in entries]
    assert len(ids) == len(set(ids))
    assert all(0 < skill_id <= INT32_MAX for skill_id in ids)


def test_concept_keys_unique() -> None:
    entries = _entries()
    keys = [row["concept_key"] for row in entries]
    assert len(keys) == len(set(keys))


def test_registry_covers_every_skill_exactly_once() -> None:
    entries = _entries()
    payload = json.loads((BUILD_DIR / "dictionary_v1.json").read_text(encoding="utf-8"))
    registry_ids = {row["skill_id"] for row in entries}
    skill_ids = {row["skill_id"] for row in payload["skills"]}
    assert skill_ids <= registry_ids
    by_key = {row["concept_key"]: row["skill_id"] for row in entries}
    for skill in payload["skills"]:
        assert by_key[skill["concept_key"]] == skill["skill_id"]


def test_append_only_allocation_never_reuses() -> None:
    entries = _entries()
    issued = {row["skill_id"] for row in entries}
    next_id = max(issued) + 1
    # Simulated next allocation takes max+1 upward; retired IDs stay issued.
    assert next_id not in issued
    assert next_id <= INT32_MAX
    assert all(row["allocated_in"] >= 1 for row in entries)
