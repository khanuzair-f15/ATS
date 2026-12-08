"""Text normalization and tokenization for skill extraction (Gate 2, T2).

Normalization spec (normalization_version 1; must match the dictionary
build exactly, W5 SCHEMA_DRAFT section 5): Unicode NFKC, case-fold for
matching keys, hyphen/underscore treated as space, and a punctuation
table that preserves intra-token ``+``, ``#`` and ``.`` so ``c++``,
``c#`` and ``.net`` survive as single tokens. The tokenizer preserves
original-case tokens so ``exact_case_sensitive`` aliases (for example
``Go``) can be checked against pre-normalization text.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

NORMALIZATION_VERSION = 1

# Token characters: Unicode letters/digits (excluding underscore) plus
# the preserved punctuation ``+``, ``#``, ``.``. Everything else
# (including hyphen, underscore, slash, apostrophe) is a separator,
# which implements the hyphen/underscore-to-space rule.
_TOKEN_RUN = re.compile(r"(?:[^\W_]|[+#.])+", re.UNICODE)
_VERSION_TOKEN = re.compile(r"v?\d+(?:\.\d+)*")
_TRAILING_DIGITS = re.compile(r"^(.*[+#])(\d+)$")


@dataclass(frozen=True)
class Token:
    """One token of posting text with its matching key and span."""

    text: str  # original-case surface text
    key: str  # NFKC + case-folded matching key
    start: int  # char offset into the source text (inclusive)
    end: int  # char offset into the source text (exclusive)
    sentence: int  # sentence index within the tokenized text
    sentence_initial: bool  # True when first token of its sentence

    @property
    def capitalized(self) -> bool:
        """True when the original token starts with an uppercase letter."""
        return bool(self.text) and self.text[0].isupper()


def _clean_run(raw: str) -> str:
    """Trim punctuation that cannot be part of a token form.

    Leading dots are kept only for dot-led forms such as ``.net``;
    trailing dots are sentence punctuation (``Python.`` -> ``Python``).
    A run of only punctuation is not a token.
    """
    cleaned = raw.lstrip("+#")
    cleaned = cleaned.rstrip(".")
    cleaned = cleaned.lstrip(".") if not re.match(r"\.[^\W\d_]", cleaned) else cleaned
    if not any(ch.isalnum() for ch in cleaned):
        return ""
    return cleaned


def tokenize(text: str) -> list[Token]:
    """Tokenize *text*, preserving original case and char offsets."""
    tokens: list[Token] = []
    sentence = 0
    sentence_initial = True
    for match in _TOKEN_RUN.finditer(text):
        # Gap is measured from the previous token's cleaned end so a
        # sentence-final dot absorbed into the previous raw run still
        # registers as a sentence boundary.
        gap_start = tokens[-1].end if tokens else 0
        gap = text[gap_start : match.start()]
        if tokens and any(ch in gap for ch in ".!?;\n"):
            sentence += 1
            sentence_initial = True
        raw = match.group()
        cleaned = _clean_run(raw)
        if cleaned:
            start = match.start() + raw.index(cleaned)
            tokens.append(
                Token(
                    text=cleaned,
                    key=unicodedata.normalize("NFKC", cleaned).casefold(),
                    start=start,
                    end=start + len(cleaned),
                    sentence=sentence,
                    sentence_initial=sentence_initial,
                )
            )
            sentence_initial = False
    return tokens


def normalize_surface(surface: str) -> tuple[str, ...]:
    """Normalize an alias surface form to its tuple of matching keys."""
    return tuple(tok.key for tok in tokenize(surface))


def is_version_token(key: str) -> bool:
    """True for version tokens such as ``3``, ``17``, ``2019``, ``v2.1``."""
    return _VERSION_TOKEN.fullmatch(key) is not None


def key_variants(key: str) -> tuple[str, ...]:
    """Matching variants of a token key.

    ``c++17`` yields ``c++`` as an additional variant so version-suffixed
    symbol forms match their base alias (W5 CURATION_PLAN section 3.1).
    """
    match = _TRAILING_DIGITS.match(key)
    if match:
        return (key, match.group(1))
    return (key,)
