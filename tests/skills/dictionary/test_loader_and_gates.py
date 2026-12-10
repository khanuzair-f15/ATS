"""Loader manifest verification + Q1-Q6 build-gate artefact checks."""

import json
from pathlib import Path

import pytest

from jobindex.skills.dictionary.loader import DictionaryLoadError, load_dictionary

BUILD_DIR = Path(__file__).resolve().parents[3] / "data" / "skill_dictionary" / "build"


@pytest.fixture(scope="module")
def dictionary():  # type: ignore[no-untyped-def]
    return load_dictionary(BUILD_DIR, dict_version=1)


def test_loader_verifies_manifest_and_loads(dictionary) -> None:  # type: ignore[no-untyped-def]
    assert dictionary.dict_version == 1
    assert len(dictionary.skills) > 0
    assert len(dictionary.aliases) > len(dictionary.skills)


def test_loader_rejects_tampered_manifest(tmp_path: Path) -> None:
    manifest = json.loads((BUILD_DIR / "build_manifest.json").read_text(encoding="utf-8"))
    manifest["artefacts"]["dictionary_v1.json"]["sha256"] = "0" * 64
    (tmp_path / "build_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "dictionary_v1.json").write_bytes((BUILD_DIR / "dictionary_v1.json").read_bytes())
    with pytest.raises(DictionaryLoadError):
        load_dictionary(tmp_path, dict_version=1)


def test_lookup_uses_normalization(dictionary) -> None:  # type: ignore[no-untyped-def]
    hits = dictionary.lookup("  PYTHON ")
    assert hits
    assert all(alias.surface_form_normalized == "python" for alias in hits)


def test_lookup_excludes_retired_skill_aliases() -> None:
    """RM-C-SEC-23 regression: lookup must not surface aliases whose
    owning skill is retired (or not yet introduced) at this version."""
    from jobindex.skills.dictionary.loader import Alias, Dictionary, Skill

    def skill(sid: int, introduced: int, retired: int | None) -> Skill:
        return Skill(skill_id=sid, label=f"s{sid}", domain="d", source_class="c",
                     wave_introduced=1, introduced_in=introduced, retired_in=retired)

    def alias(sid: int, form: str) -> Alias:
        return Alias(skill_id=sid, surface_form=form, surface_form_normalized=form,
                     alias_type="label", match_mode="token", context_rule_ref=None,
                     review_status="approved")

    d = Dictionary(
        dict_version=12, normalization_version=1,
        skills={101: skill(101, 11, None), 104: skill(104, 11, 12),
                105: skill(105, 13, None)},
        aliases=(alias(101, "python"), alias(104, "perl"), alias(105, "rust")),
        aliases_by_normalized={
            "python": (alias(101, "python"),),
            "perl": (alias(104, "perl"),),
            "rust": (alias(105, "rust"),),
        },
        manifest_sha256="0" * 64,
    )
    assert [a.skill_id for a in d.lookup("python")] == [101]
    assert d.lookup("perl") == ()   # retired in 12: indistinguishable from unknown
    assert d.lookup("rust") == ()   # introduced in 13, not visible at 12
    assert d.lookup("cobol") == ()
    assert len(d.aliases) == 3      # build data retained; only lookup filters


def _payload() -> dict:
    return json.loads((BUILD_DIR / "dictionary_v1.json").read_text(encoding="utf-8"))


def test_q1_zero_share_alike_behind_visible_skills() -> None:
    payload = _payload()
    visible = {row["skill_id"] for row in payload["skills"]}
    offenders = [
        row
        for row in payload["mappings"]
        if row["skill_id"] in visible
        and (row["licence"] == "CC-BY-SA-4.0" or row["segregation_flag"] != "none")
    ]
    assert offenders == []


def test_q2_every_visible_skill_has_allowed_provenance() -> None:
    payload = _payload()
    covered = {
        row["skill_id"]
        for row in payload["mappings"]
        if row["include_in_seed"]
        and row["licence"] in ("CC-BY-4.0", "JobIndex-original")
        and row["segregation_flag"] == "none"
    }
    assert {row["skill_id"] for row in payload["skills"]} <= covered


def test_q3_no_included_mapping_outside_visible_set() -> None:
    payload = _payload()
    visible = {row["skill_id"] for row in payload["skills"]}
    assert all(row["skill_id"] in visible for row in payload["mappings"] if row["include_in_seed"])


def test_q4_transversal_classification_ran() -> None:
    payload = _payload()
    excluded = [
        row
        for row in payload["mappings"]
        if row["segregation_flag"] == "transversal_cc_by_sa" and not row["include_in_seed"]
    ]
    assert len(excluded) > 0
    assert all(row["skill_id"] is None for row in excluded)


def test_q5_no_isco_derived_included() -> None:
    payload = _payload()
    assert not any(
        row["include_in_seed"] and row["segregation_flag"] == "isco08_derived"
        for row in payload["mappings"]
    )


def test_q6_no_ambiguous_form_without_context() -> None:
    payload = _payload()
    by_form: dict[str, list[dict]] = {}
    for alias in payload["aliases"]:
        by_form.setdefault(alias["surface_form_normalized"], []).append(alias)
    bad = [
        form
        for form, rows in by_form.items()
        if len({row["skill_id"] for row in rows}) > 1
        and any(row["match_mode"] != "context_required" for row in rows)
    ]
    assert bad == []


def test_watchlist_dispositions() -> None:
    payload = _payload()
    by_form: dict[str, list[dict]] = {}
    for alias in payload["aliases"]:
        by_form.setdefault(alias["surface_form_normalized"], []).append(alias)
    # Bare lowercase go/c/r are stoplisted: no token-mode rows for them.
    for form in ("go", "c", "r"):
        assert all(row["match_mode"] != "token" for row in by_form.get(form, []))
    assert any(row["match_mode"] == "exact_case_sensitive" for row in by_form.get("go", []))
    # java never yields javascript and vice versa (distinct normalized forms).
    assert by_form.get("java") and by_form.get("javascript")
    assert {row["skill_id"] for row in by_form["java"]}.isdisjoint(
        {row["skill_id"] for row in by_form["javascript"]}
    )
