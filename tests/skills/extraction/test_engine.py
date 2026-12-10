"""Extraction engine tests: matching, context, negation, boilerplate."""

import pytest

from jobindex.skills.extraction.dictionary import AliasIndex
from jobindex.skills.extraction.engine import extract
from jobindex.skills.extraction.synthetic import SKILLS, build_synthetic_dictionary

IDX = AliasIndex.from_records(build_synthetic_dictionary())
BY_NAME = {v: k for k, v in SKILLS.items()}


def skills(text: str) -> set[str]:
    return {SKILLS[s] for s in extract(text, IDX).skill_ids}


def test_token_and_version_suffix() -> None:
    assert skills("Requirements\n- Python 3 and Java 17 experience.") == {"Python", "Java"}


def test_symbol_forms() -> None:
    result = skills("Requirements\n- C++17, C# and .NET services.")
    assert result == {"C++", "C#", ".NET"}


def test_java_never_from_javascript() -> None:
    result = skills("Requirements\n- JavaScript experience with React components.")
    assert "Java" not in result
    assert {"JavaScript", "React"} <= result


def test_go_case_and_context() -> None:
    assert "Go" in skills("Requirements\n- Experience with Go and microservices.")
    assert "Go" not in skills("Requirements\n- You go the extra mile for customers.")
    assert "Go" not in skills("Requirements\n- Go above and beyond for clients.")


def test_bare_c_and_r_stoplisted() -> None:
    assert "C" not in skills("Requirements\n- A grade C or above in mathematics.")
    assert "R" not in skills("Requirements\n- You will join our R&D team.")
    assert "C" in skills("Requirements\n- Solid C programming experience.")
    assert "R" in skills("Requirements\n- R for statistical analysis and modeling.")


def test_c_slash_cpp_yields_both() -> None:
    assert skills("Requirements\n- Experience with C/C++ in systems software.") == {"C", "C++"}


def test_watchlist_context() -> None:
    assert "Excel" not in skills("Requirements\n- You excel at teamwork and writing.")
    assert "Excel" in skills("Requirements\n- Microsoft Excel for reporting.")
    assert "Spring Boot" not in skills("Requirements\n- The role starts in spring.")
    assert "Swift" not in skills("Requirements\n- You ensure swift response times.")
    assert "Swift" in skills("Requirements\n- Swift development for iOS apps.")


def test_negation_pre_and_post_cues() -> None:
    result = extract(
        "Requirements\n- No experience with Docker required.\n"
        "- Kubernetes is not required for this role.\n"
        "- Python experience is required.",
        IDX,
    )
    assert result.skill_ids == {BY_NAME["Python"]}
    assert {m.skill_id for m in result.negated} == {BY_NAME["Docker"], BY_NAME["Kubernetes"]}


def test_negation_scope_stops_at_clause_boundary() -> None:
    result = extract(
        "Requirements\n- No Docker experience, but Python is essential.", IDX
    )
    assert BY_NAME["Python"] in result.skill_ids
    assert BY_NAME["Docker"] not in result.skill_ids


def test_negated_context_mention_still_accounted() -> None:
    result = extract("Requirements\n- React is not a requirement here.", IDX)
    assert result.skill_ids == set()
    assert {m.skill_id for m in result.negated} == {BY_NAME["React"]}


def test_boilerplate_section_suppressed() -> None:
    result = extract(
        "Requirements\n- Python experience.\n\nAbout us\n"
        "Our engineers love Go and Slack.",
        IDX,
    )
    assert result.skill_ids == {BY_NAME["Python"]}
    assert {m.skill_id for m in result.boilerplate_suppressed} == {
        BY_NAME["Go"], BY_NAME["Slack"],
    }


def test_preferred_flag() -> None:
    result = extract(
        "Requirements\n- Python experience.\n\nNice to have\n- Docker is a plus.", IDX
    )
    levels = {SKILLS[e.skill_id]: e.required for e in result.evidence}
    assert levels == {"Python": True, "Docker": False}


def test_evidence_spans_audit() -> None:
    text = "Requirements\n- Experience with Python 3."
    result = extract(text, IDX)
    (evidence,) = result.evidence
    assert text[evidence.start : evidence.end] == "Python 3"


def test_empty_text_none_recognized() -> None:
    result = extract("Requirements\n- Great attitude and energy.", IDX)
    assert result.none_recognized
    assert extract("", IDX).none_recognized


def test_multilingual_negation_and_headings() -> None:
    de = extract(
        "Anforderungen\n- Erfahrung mit Python.\n"
        "- Keine Erfahrung mit Docker erforderlich.\n\n"
        "Über uns\nWir nutzen Slack.",
        IDX,
    )
    assert de.skill_ids == {BY_NAME["Python"]}
    nl = extract(
        "Vereisten\n- Ervaring met SQL.\n- Kubernetes is niet vereist.", IDX
    )
    assert nl.skill_ids == {BY_NAME["SQL"]}


@pytest.mark.parametrize("surface,expected", [("Golang", "Go"), ("k8s", "Kubernetes"),
                                              ("Postgres", "PostgreSQL"), ("dotnet", ".NET")])
def test_alias_variants(surface: str, expected: str) -> None:
    assert expected in skills(f"Requirements\n- Experience with {surface} in production.")
