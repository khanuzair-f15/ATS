"""Schema-free matching prototypes (Track C Gate 2 workstream T3).

Cursor codec, NULL-aware keyset, IDF weights, scoring shapes A/B and the
global admission bound, implementing the Gate 1 frozen matching contract
against synthetic corpora. No persistent schema, no ingestion wiring, no
hosted access: disposable PostgreSQL only for benchmark prototypes.
"""

from jobindex.skills.matching import admission, boundary, cursor, idf, keyset, shapes

__all__ = ["admission", "boundary", "cursor", "idf", "keyset", "shapes"]
