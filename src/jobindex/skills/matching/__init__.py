"""Matching core (Track C Gates 2-4).

Cursor codec, NULL-aware keyset, IDF weights, scoring shapes
A/B/B2g, admission + quota class, C6 boundary validation, the
Gate 4 match execution service and the artefact-resident skill
picker, implementing the Gate 1 frozen matching contract.
Artefact-resident dictionary/weights; disposable PostgreSQL only
for tests and benchmarks; no hosted access.
"""

from jobindex.skills.matching import (
    admission,
    boundary,
    cursor,
    idf,
    keyset,
    picker,
    quota,
    service,
    shapes,
)

__all__ = [
    "admission",
    "boundary",
    "cursor",
    "idf",
    "keyset",
    "picker",
    "quota",
    "service",
    "shapes",
]
