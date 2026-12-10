"""T1 dictionary -> T2 extraction integration (Gate 2 coordinator test).

Loads the real built dictionary v1 through the manifest-verifying loader,
maps aliases into the extraction AliasIndex (context rules from the T1
handoffs file), and extracts from synthetic text. Offline prototype
verification only: dictionary v1 activation remains blocked while
pending-review aliases exist (asserted below), so nothing here is
production evidence.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from jobindex.skills.dictionary.loader import load_dictionary
from jobindex.skills.dictionary.normalize import normalize_surface as t1_normalize
from jobindex.skills.extraction.dictionary import AliasIndex
from jobindex.skills.extraction.engine import extract
from jobindex.skills.extraction.normalize import normalize_surface as t2_normalize

BUILD_DIR = Path("data/skill_dictionary/build")
HANDOFFS = Path("data/skill_dictionary/handoffs")


def _load_index() -> tuple[object, AliasIndex]:
    dictionary = load_dictionary(BUILD_DIR, dict_version=1)
    rules = json.loads((HANDOFFS / "context_rules.json").read_text(encoding="utf-8"))["rules"]
    rows = []
    coerced: list[str] = []
    for alias in dictionary.aliases:
        mode = alias.match_mode
        # Integration finding (Gate 2): T1 normalization keeps slash-compound
        # forms as one token string (e.g. 'c/c++') while T2 tokenization
        # splits on '/'. Three token-mode aliases therefore carry multiple
        # T2 keys and map as ngram here; dictionary v2 must emit ngram for
        # slash-compound forms (recorded in the preservation checkpoint).
        if mode == "token" and len(t2_normalize(alias.surface_form)) != 1:
            mode = "ngram"
            coerced.append(alias.surface_form)
        row: dict[str, object] = {
            "skill_id": alias.skill_id,
            "surface_form": alias.surface_form,
            "match_mode": mode,
        }
        if alias.match_mode == "context_required":
            rule = rules.get(alias.context_rule_ref or "", {})
            row["context"] = {
                "neighbours": rule.get("neighbour_tokens", []),
                "window": rule.get("window_tokens", 6),
                "any_tech_skill": not rule.get("neighbour_tokens"),
            }
        rows.append(row)
    assert coerced == ["C/C++", "DATACOM/DB", "GN&C"]  # known v1 set; grows = defect
    return dictionary, AliasIndex.from_mappings(rows)


def test_dictionary_loads_and_activation_blocked_by_pending_review() -> None:
    dictionary, _index = _load_index()
    pending = sum(
        1 for a in dictionary.aliases if a.review_status == "auto_generated_pending"
    )
    assert pending > 0  # DO NOT ACTIVATE until review completes (Gate 2 record)
    assert len(dictionary.skills) == 6309
    assert len(dictionary.aliases) == 32576


def test_normalization_parity_t1_t2() -> None:
    for sample in ["C++", "C#", ".NET", "Machine-Learning", "PostgreSQL", "Node.js"]:
        assert t1_normalize(sample) == " ".join(t2_normalize(sample)), sample


def test_extraction_over_real_dictionary() -> None:
    dictionary, index = _load_index()
    python_ids = {a.skill_id for a in dictionary.lookup("python")}
    postgres_ids = {a.skill_id for a in dictionary.lookup("postgresql")}
    java_ids = {a.skill_id for a in dictionary.lookup("java")}
    assert python_ids and postgres_ids and java_ids
    # 'python' is context_required (tech-neighbour) in v1: two Python
    # skills share the form (Q6). The authored rule needs a tech neighbour
    # token; co-occurring unambiguous tech skills alone do not satisfy it
    # (integration finding: v2 handoff should add any_tech_skill
    # co-occurrence to tech-neighbour; recorded in the checkpoint).
    text = (
        "Requirements\n"
        "Strong Python programming and PostgreSQL experience. No Java required.\n"
    )
    result = extract(text, index)
    assert result.skill_ids & python_ids
    assert result.skill_ids & postgres_ids
    assert not (result.skill_ids & java_ids)  # negated mention suppressed
    negated_ids = {m.skill_id for m in result.negated}
    assert negated_ids & java_ids


@pytest.mark.parametrize("surface", ["go", "r", "c"])
def test_bare_ambiguous_forms_do_not_emit(surface: str) -> None:
    _dictionary, index = _load_index()
    result = extract(f"We go to market and {surface} is a letter.", index)
    assert not result.skill_ids
