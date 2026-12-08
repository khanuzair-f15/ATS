"""Normalization spec v1 tests (incl. c++/c#/.net preservation)."""

from jobindex.skills.dictionary.normalize import NORMALIZATION_VERSION, normalize_surface


def test_version_is_one() -> None:
    assert NORMALIZATION_VERSION == 1


def test_casefold_and_whitespace() -> None:
    assert normalize_surface("  Python   Programming ") == "python programming"


def test_hyphen_underscore_become_space() -> None:
    assert normalize_surface("front-end_developer") == "front end developer"


def test_protected_tokens_survive() -> None:
    assert normalize_surface("C++") == "c++"
    assert normalize_surface("C#") == "c#"
    assert normalize_surface(".NET") == ".net"
    text = "Experience with C++, C# and .NET."
    assert normalize_surface(text) == "experience with c++ c# and .net"


def test_internal_dots_preserved_trailing_dot_stripped() -> None:
    assert normalize_surface("Node.js.") == "node.js"
    assert normalize_surface("(ASP.NET)") == "asp.net"


def test_punctuation_and_apostrophes() -> None:
    assert normalize_surface("Don't use (Java)!") == "dont use java"


def test_nfkc_fullwidth() -> None:
    fullwidth_python = "\uff30\uff59\uff54\uff48\uff4f\uff4e"
    assert normalize_surface(fullwidth_python) == "python"


def test_empty_and_punctuation_only() -> None:
    assert normalize_surface("") == ""
    assert normalize_surface("...") == ""
