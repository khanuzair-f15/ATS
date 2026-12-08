"""Pure skill-extraction engine, state machine, and V1 harness (T2).

Gate 2 scope (JI-PROMPT-2026-12-08-05): schema-free only. No database
references, no ingestion wiring, no hosted access. Synthetic fixtures
only until M23 permits real description capture for a class.
"""

from jobindex.skills.extraction.dictionary import AliasIndex, AliasRecord, MatchType
from jobindex.skills.extraction.engine import ExtractionResult, extract
from jobindex.skills.extraction.state import (
    ExtractionRecord,
    State,
    apply,
    is_eligible,
    may_extract,
    success_event,
)

__all__ = [
    "AliasIndex",
    "AliasRecord",
    "ExtractionRecord",
    "ExtractionResult",
    "MatchType",
    "State",
    "apply",
    "extract",
    "is_eligible",
    "may_extract",
    "success_event",
]
