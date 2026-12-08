"""C4: dictionary v1->v2 compatibility, emission, and revocation.

Synthetic rows replicate the Gate 2 integration findings (three
slash-compound token aliases; the ``python`` tech-neighbour rule
shared by two skills) without loading the full dictionary build.
Dictionary v1 artefacts are unchanged: v1 keeps strict token
emission and neighbour-only context semantics.
"""

import pytest

from jobindex.skills.extraction.dictionary import AliasIndex, AliasRecord, MatchType
from jobindex.skills.extraction.engine import extract
from jobindex.skills.extraction.state import (
    Event,
    ExtractionRecord,
    State,
    apply,
    may_extract,
    success_event,
)

SLASH_ROWS = [
    {"skill_id": 501, "surface_form": "C/C++", "match_mode": "token"},
    {"skill_id": 502, "surface_form": "DATACOM/DB", "match_mode": "token"},
    {"skill_id": 503, "surface_form": "GN&C", "match_mode": "token"},
    {"skill_id": 504, "surface_form": "python", "match_mode": "token"},
]


def test_v1_token_emission_is_strict() -> None:
    with pytest.raises(ValueError, match="one token"):
        AliasIndex.from_mappings(SLASH_ROWS, dictionary_version=1)


def test_v2_slash_compounds_emit_as_ngram() -> None:
    index = AliasIndex.from_mappings(SLASH_ROWS, dictionary_version=2)
    by_id = {r.skill_id: r for r in index.records}
    assert by_id[501].match_type is MatchType.NGRAM
    assert by_id[501].keys == ("c", "c++")
    assert by_id[502].match_type is MatchType.NGRAM
    assert by_id[503].match_type is MatchType.NGRAM
    assert by_id[504].match_type is MatchType.TOKEN  # single-key stays token
    result = extract("Requirements\n- Experience with C/C++ systems.", index)
    assert 501 in result.skill_ids


def test_v2_tech_neighbour_mapping_enables_cooccurrence() -> None:
    rows = [
        {"skill_id": 14, "surface_form": "postgresql", "match_mode": "token"},
        {
            "skill_id": 601,
            "surface_form": "python",
            "match_mode": "context_required",
            "context": {"neighbours": ["scripting"], "tech_neighbour": True},
        },
        {
            "skill_id": 602,
            "surface_form": "python",
            "match_mode": "context_required",
            "context": {"neighbours": ["scripting"], "tech_neighbour": True},
        },
    ]
    v2 = AliasIndex.from_mappings(rows, dictionary_version=2)
    # Two skills share the form (Q6): co-occurrence emits both.
    assert extract("Requirements\n- Python and PostgreSQL.", v2).skill_ids == {
        14,
        601,
        602,
    }
    assert extract("Requirements\n- Python scripting.", v2).skill_ids == {601, 602}
    assert extract("Requirements\n- A python in the garden.", v2).skill_ids == set()
    # v1 mapping ignores tech_neighbour: co-occurrence alone is silent.
    v1 = AliasIndex.from_mappings(rows, dictionary_version=1)
    assert extract("Requirements\n- Python and PostgreSQL.", v1).skill_ids == {14}


def test_revoked_alias_absent_under_v2_present_under_v1() -> None:
    v1_rows = [
        {"skill_id": 701, "surface_form": "cobol", "match_mode": "token"},
        {"skill_id": 702, "surface_form": "rust", "match_mode": "token"},
    ]
    v2_rows = [{"skill_id": 702, "surface_form": "rust", "match_mode": "token"}]
    text = "Requirements\n- COBOL and Rust experience."
    assert extract(
        text, AliasIndex.from_mappings(v1_rows, dictionary_version=1)
    ).skill_ids == {701, 702}
    assert extract(
        text, AliasIndex.from_mappings(v2_rows, dictionary_version=2)
    ).skill_ids == {702}


def test_dictionary_bump_reextracts_without_revoked_skill() -> None:
    v1 = AliasIndex.from_mappings(
        [{"skill_id": 701, "surface_form": "cobol", "match_mode": "token"}],
        dictionary_version=1,
    )
    v2 = AliasIndex.from_mappings([], dictionary_version=2)
    text = "Requirements\n- COBOL experience."
    first = extract(text, v1)
    record = ExtractionRecord(state=State.PENDING, content_hash="h1", dict_version=1)
    record = apply(
        record, success_event(recognized=bool(first.evidence)), now=0.0
    )
    assert record.state is State.SUCCESS
    assert not may_extract(record, content_hash="h1", dict_version=1)
    # Success under v1 is not extractable under v2 until the bump lands.
    assert not may_extract(record, content_hash="h1", dict_version=2)
    record = apply(record, Event.DICTIONARY_BUMPED, new_dict_version=2)
    assert record.state is State.OUTDATED
    assert may_extract(record, content_hash="h1", dict_version=2)
    second = extract(text, v2)
    assert second.skill_ids == set()  # revoked skill cannot reappear
    record = apply(record, success_event(recognized=bool(second.evidence)))
    assert record.state is State.SUCCESS_NONE_RECOGNIZED


def test_direct_record_construction_unchanged() -> None:
    record = AliasRecord(1, "python", MatchType.TOKEN)
    assert record.keys == ("python",)
    with pytest.raises(ValueError, match="one token"):
        AliasRecord(1, "c/c++", MatchType.TOKEN)
