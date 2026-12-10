"""Normalization/tokenization tests (T2)."""

from jobindex.skills.extraction.normalize import (
    is_version_token,
    key_variants,
    normalize_surface,
    tokenize,
)


def test_symbol_tokens_preserved() -> None:
    keys = [t.key for t in tokenize("C++ and C# on .NET with ASP.NET")]
    assert keys == ["c++", "and", "c#", "on", ".net", "with", "asp.net"]


def test_case_preserved_and_key_casefolded() -> None:
    toks = tokenize("Go golang GO")
    assert [t.text for t in toks] == ["Go", "golang", "GO"]
    assert [t.key for t in toks] == ["go", "golang", "go"]


def test_hyphen_underscore_slash_are_separators() -> None:
    keys = [t.key for t in tokenize("front-end data_analyse C/C++")]
    assert keys == ["front", "end", "data", "analyse", "c", "c++"]


def test_trailing_sentence_dot_stripped() -> None:
    toks = tokenize("We use Python. Also Node.js daily.")
    assert [t.key for t in toks] == ["we", "use", "python", "also", "node.js", "daily"]


def test_nfkc_and_offsets() -> None:
    text = "\uff30\uff59\uff54\uff48\uff4f\uff4e 3"  # full-width Python
    toks = tokenize(text)
    assert toks[0].key == "python"
    assert text[toks[0].start : toks[0].end] == toks[0].text


def test_sentence_initial_flag() -> None:
    toks = tokenize("Go now. Then rest.")
    assert toks[0].sentence_initial
    assert toks[2].sentence_initial
    assert not toks[1].sentence_initial


def test_normalize_surface_ngram() -> None:
    assert normalize_surface("Machine Learning") == ("machine", "learning")
    assert normalize_surface("C++") == ("c++",)
    assert normalize_surface(".NET") == (".net",)


def test_version_tokens_and_variants() -> None:
    assert is_version_token("17") and is_version_token("2019") and is_version_token("v2.1")
    assert not is_version_token("python")
    assert key_variants("c++17") == ("c++17", "c++")
    assert key_variants("python") == ("python",)
