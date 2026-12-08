"""Alias surface-form normalization (normalization_version 1).

This module is the reference implementation of the frozen normalization
spec (data/skill_dictionary/NORMALIZATION_SPEC.md). The extraction
workstream (T2) must produce exactly these forms: import
``normalize_surface`` from here rather than re-implementing the rules.

Rules (v1):
1. Unicode NFKC normalization.
2. Case-folding (``str.casefold``).
3. Hyphen variants and underscore become a space.
4. Apostrophes are removed (``don't`` -> ``dont``).
5. Whitespace tokenization; per-token leading/trailing punctuation in
   ``_STRIP_CHARS`` is stripped, except the protected tokens ``c++``,
   ``c#`` and ``.net`` which survive intact. Internal ``+``, ``#`` and
   ``.`` are preserved (``node.js`` stays one token; a trailing sentence
   dot is stripped).
6. Empty tokens are dropped; tokens join with a single space.
"""

from __future__ import annotations

import unicodedata

NORMALIZATION_VERSION = 1

_HYPHENS = "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212_"
_STRIP_CHARS = ".,;:!?()[]{}<>\"'`~\u201c\u201d\u2018\u2019\u00ab\u00bb@^&*=|\\/"
_PROTECTED = frozenset({"c++", "c#", ".net"})


def _normalize_token(token: str) -> str:
    if token in _PROTECTED:
        return token
    stripped = token.strip(_STRIP_CHARS)
    if stripped in _PROTECTED:
        return stripped
    # A leading dot is kept only for .net-family tokens (.net, .net5 style
    # version forms are alias-generation concerns, not normalization).
    if token.startswith(".net"):
        return token.rstrip(".,;:!?")
    return stripped


def normalize_surface(text: str) -> str:
    """Return the normalized form of a surface string under spec v1."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    for char in _HYPHENS:
        folded = folded.replace(char, " ")
    folded = folded.replace("'", "").replace("\u2019", "")
    tokens = (_normalize_token(token) for token in folded.split())
    return " ".join(token for token in tokens if token)
