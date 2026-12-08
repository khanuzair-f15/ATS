"""C4: dictionary-v2 engine behaviours + v1 regression pins.

Synthetic only (M23: 0 permitted real classes). Version 1 behaviour
is the Gate 2 baseline; every v2 behaviour is asserted alongside its
v1 counterpart so the version boundary stays explicit.
"""

import pytest

from jobindex.skills.extraction.dictionary import (
    AliasIndex,
    AliasRecord,
    ContextRule,
    MatchType,
)
from jobindex.skills.extraction.engine import EngineConfig, extract
from jobindex.skills.extraction.synthetic import SKILLS, build_synthetic_dictionary

V1 = AliasIndex.from_records(build_synthetic_dictionary(1), dictionary_version=1)
V2 = AliasIndex.from_records(build_synthetic_dictionary(2), dictionary_version=2)
BY_NAME = {v: k for k, v in SKILLS.items()}


def names(result: object) -> set[str]:
    return {SKILLS[s] for s in result.skill_ids}  # type: ignore[attr-defined]


def negated_names(result: object) -> set[str]:
    return {SKILLS[m.skill_id] for m in result.negated}  # type: ignore[attr-defined]


def levels(result: object) -> dict[str, str]:
    return {SKILLS[e.skill_id]: str(e.requirement_level) for e in result.evidence}  # type: ignore[attr-defined]


def test_version_mismatch_fails_closed() -> None:
    with pytest.raises(ValueError, match="dictionary_version"):
        extract("Python", V1, EngineConfig(dictionary_version=2))
    with pytest.raises(ValueError, match="dictionary_version"):
        extract("Python", V2, EngineConfig(dictionary_version=1))
    assert extract("Python", V2).dictionary_version == 2
    assert extract("", V2).dictionary_version == 2


def test_negation_list_continuation_v2_only() -> None:
    text = "Requirements\n- No experience with Docker, Kubernetes or Python."
    assert names(extract(text, V2)) == set()
    assert negated_names(extract(text, V2)) == {"Docker", "Kubernetes", "Python"}
    # v1 pin: comma clause boundary stops the scope after Docker.
    assert names(extract(text, V1)) == {"Kubernetes", "Python"}
    assert negated_names(extract(text, V1)) == {"Docker"}


def test_negation_list_stops_at_but_v2() -> None:
    text = "Requirements\n- No Docker experience, but Python is essential."
    for index in (V1, V2):
        result = extract(text, index)
        assert names(result) == {"Python"}
        assert negated_names(result) == {"Docker"}


def test_negation_list_stops_at_sentence_v2() -> None:
    text = "Requirements\n- No Docker, Kubernetes. Python experience required."
    result = extract(text, V2)
    assert names(result) == {"Python"}
    assert negated_names(result) == {"Docker", "Kubernetes"}


def test_not_only_is_not_negation_v2() -> None:
    text = "Requirements\n- Not only Python but also Docker experience."
    assert names(extract(text, V2)) == {"Python", "Docker"}
    assert negated_names(extract(text, V2)) == set()
    # v1 pin: bare "not" pre-cue suppresses Python.
    assert negated_names(extract(text, V1)) == {"Python"}


def test_not_required_but_preferred_v2() -> None:
    text = "Requirements\n- Docker is not required but nice to have."
    result = extract(text, V2)
    assert levels(result) == {"Docker": "preferred"}
    assert negated_names(result) == set()
    # v1 pin: post-cue suppresses outright.
    assert negated_names(extract(text, V1)) == {"Docker"}
    # Without a preferred cue the post-cue still suppresses in v2.
    plain = extract("Requirements\n- Docker is not required.", V2)
    assert negated_names(plain) == {"Docker"}


def test_nearest_cue_requirement_levels_v2() -> None:
    for text in (
        "Requirements\n- Python required, Docker preferred.",
        "Requirements\n- Docker preferred, Python required.",
    ):
        assert levels(extract(text, V2)) == {
            "Python": "required",
            "Docker": "preferred",
        }
    # Preferred cue in another sentence never leaks.
    text = "Requirements\n- Python experience. Docker is a plus."
    assert levels(extract(text, V2)) == {"Python": "required", "Docker": "preferred"}
    # Section still dominates cues.
    text = "Nice to have\n- Python required for the role."
    assert levels(extract(text, V2)) == {"Python": "preferred"}


def test_required_and_preferred_mentions_aggregate() -> None:
    text = (
        "Requirements\n- Python experience.\n\nNice to have\n"
        "- Python scripting is a plus."
    )
    result = extract(text, V2)
    python_levels = [
        str(e.requirement_level) for e in result.evidence if e.skill_id == BY_NAME["Python"]
    ]
    assert python_levels == ["required", "preferred"]
    assert BY_NAME["Python"] in result.required_skill_ids


def _tech_support_index(version: int) -> AliasIndex:
    records = [
        AliasRecord(14, "postgresql", MatchType.TOKEN),
        AliasRecord(
            1,
            "python",
            MatchType.CONTEXT_REQUIRED,
            ContextRule(neighbours=frozenset({"zzz"}), any_tech_skill=True),
        ),
    ]
    return AliasIndex.from_records(records, dictionary_version=version)


def test_tech_support_requires_surviving_mention_v2() -> None:
    text = "Requirements\n- No PostgreSQL. Python."
    assert extract(text, _tech_support_index(2)).skill_ids == set()
    # v1 pin: the negated PostgreSQL mention still lends support.
    assert extract(text, _tech_support_index(1)).skill_ids == {1}
    present = "Requirements\n- PostgreSQL. Python."
    assert extract(present, _tech_support_index(2)).skill_ids == {1, 14}


def test_tech_cooccurrence_satisfies_neighbour_rule_v2() -> None:
    text = "Requirements\n- Python and PostgreSQL."
    assert names(extract(text, V2)) == {"Python", "PostgreSQL"}
    # v1 pin: no neighbour token, so context_required Python stays silent.
    assert names(extract(text, V1)) == {"PostgreSQL"}


def test_ambiguous_alias_in_boilerplate_and_negation() -> None:
    boiler = extract(
        "Requirements\n- Python experience.\n\nAbout us\nWe build with Go and Slack.",
        V2,
    )
    assert names(boiler) == {"Python"}
    assert {SKILLS[m.skill_id] for m in boiler.boilerplate_suppressed} == {
        "Go",
        "Slack",
    }
    negated = extract("Requirements\n- No experience with Go required.", V2)
    assert names(negated) == set()
    assert negated_names(negated) == {"Go"}


def test_negated_then_positive_remention() -> None:
    text = (
        "Requirements\n- No Docker required.\n"
        "- Docker experience in production."
    )
    for index in (V1, V2):
        result = extract(text, index)
        assert names(result) == {"Docker"}
        assert negated_names(result) == {"Docker"}


@pytest.mark.parametrize(
    "text",
    ["", "   \n\t  ", "!!! ??? ...", "Requirements\n", "About us\nGreat benefits."],
)
def test_missing_and_empty_descriptions(text: str) -> None:
    for index in (V1, V2):
        result = extract(text, index)
        assert result.none_recognized
        assert result.evidence == []


def test_empty_index_and_boundary_mentions() -> None:
    empty = AliasIndex.from_records([], dictionary_version=2)
    assert extract("Python and Docker", empty).none_recognized
    # Bare context_required mention with no neighbour/support: silent.
    assert extract("Python", V2).none_recognized
    edge = extract("Docker", V2)
    assert names(edge) == {"Docker"}
    (evidence,) = edge.evidence
    assert (evidence.start, evidence.end) == (0, 6)


def test_duplicate_mentions_keep_separate_spans() -> None:
    text = "Requirements\n- Docker and Docker in production."
    result = extract(text, V2)
    docker = [e for e in result.evidence if e.skill_id == BY_NAME["Docker"]]
    assert len(docker) == 2
    assert docker[0].start < docker[1].start
    assert all(text[e.start : e.end] == "Docker" for e in docker)
    assert result.skill_ids == {BY_NAME["Docker"]}
