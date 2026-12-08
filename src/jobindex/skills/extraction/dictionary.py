"""In-memory alias index: the seam between dictionary data and the engine.

The engine consumes an iterable of :class:`AliasRecord` values. Workstream
T1's dictionary loader integrates at coordinator level by producing these
records (or mappings accepted by :meth:`AliasRecord.from_mapping`); the
engine itself performs no file or database I/O.

Match types (W5 SCHEMA_DRAFT section 5): ``token`` (single normalized
token), ``ngram`` (sequence of normalized tokens), ``context_required``
(token/ngram form that emits only when its context rule holds), and
``exact_case_sensitive`` (original-case token equality, for forms whose
capitalisation is the signal, e.g. ``Go``). Any record may additionally
carry a context rule.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from jobindex.skills.extraction.normalize import normalize_surface


class MatchType(StrEnum):
    TOKEN = "token"  # noqa: S105 (match-type name, not a credential)
    NGRAM = "ngram"
    CONTEXT_REQUIRED = "context_required"
    EXACT_CASE_SENSITIVE = "exact_case_sensitive"


@dataclass(frozen=True)
class ContextRule:
    """Neighbour-window context conditions for an ambiguous alias.

    The alias emits when at least one enabled condition holds:
    a neighbour token key within ``window`` tokens (same section segment),
    co-occurrence with an unambiguous technology skill in the same
    segment, or original-text capitalisation matching the rule.
    """

    neighbours: frozenset[str] = frozenset()
    window: int = 6
    any_tech_skill: bool = False
    require_capitalized: bool = False
    reject_sentence_initial_capital: bool = False


@dataclass(frozen=True)
class AliasRecord:
    """One dictionary alias: a surface form bound to a skill."""

    skill_id: int
    alias_text: str
    match_type: MatchType = MatchType.TOKEN
    context: ContextRule | None = None
    allow_version_suffix: bool = False
    keys: tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        keys = normalize_surface(self.alias_text)
        if not keys:
            raise ValueError(f"alias has no matchable tokens: {self.alias_text!r}")
        object.__setattr__(self, "keys", keys)
        if self.match_type is MatchType.TOKEN and len(keys) != 1:
            raise ValueError(f"token alias must normalize to one token: {self.alias_text!r}")
        if self.match_type is MatchType.CONTEXT_REQUIRED and self.context is None:
            raise ValueError(f"context_required alias needs a context rule: {self.alias_text!r}")

    @classmethod
    def from_mapping(
        cls, row: Mapping[str, Any], *, dictionary_version: int = 1
    ) -> AliasRecord:
        """Build a record from a loader row (the T1 integration seam).

        Accepted keys: ``skill_id``, ``alias_text`` (or ``surface_form``),
        ``match_type`` (or ``match_mode``), ``context`` (a ContextRule or a
        mapping with neighbours/window/any_tech_skill/require_capitalized),
        ``allow_version_suffix``.

        Dictionary v2 emission rules (C4; v1 artefacts unchanged):
        a ``token``-mode surface form that normalizes to multiple keys
        (slash compounds such as ``C/C++``) is emitted as ``ngram``
        instead of being rejected, and a context mapping flagged
        ``tech_neighbour`` additionally enables ``any_tech_skill``
        co-occurrence. Under v1 the strict token check applies and
        ``tech_neighbour`` is ignored.
        """
        context_raw = row.get("context")
        context: ContextRule | None
        if isinstance(context_raw, ContextRule):
            context = context_raw
        elif isinstance(context_raw, Mapping):
            any_tech = bool(context_raw.get("any_tech_skill", False))
            if dictionary_version >= 2 and context_raw.get("tech_neighbour"):
                any_tech = True
            context = ContextRule(
                neighbours=frozenset(str(n) for n in context_raw.get("neighbours", ())),
                window=int(context_raw.get("window", 6)),
                any_tech_skill=any_tech,
                require_capitalized=bool(context_raw.get("require_capitalized", False)),
                reject_sentence_initial_capital=bool(
                    context_raw.get("reject_sentence_initial_capital", False)
                ),
            )
        else:
            context = None
        alias_text = str(row.get("alias_text") or row["surface_form"])
        match_type = MatchType(
            str(row.get("match_type") or row.get("match_mode") or "token")
        )
        if (
            dictionary_version >= 2
            and match_type is MatchType.TOKEN
            and len(normalize_surface(alias_text)) != 1
        ):
            match_type = MatchType.NGRAM
        return cls(
            skill_id=int(row["skill_id"]),
            alias_text=alias_text,
            match_type=match_type,
            context=context,
            allow_version_suffix=bool(row.get("allow_version_suffix", False)),
        )


class AliasIndex:
    """Hash index over alias records, keyed by first matching token.

    ``dictionary_version`` identifies the dictionary build the records
    came from; the engine fails closed when an explicit engine
    dictionary version disagrees with it (C4).
    """

    def __init__(
        self, records: Iterable[AliasRecord], *, dictionary_version: int = 1
    ) -> None:
        self.dictionary_version = dictionary_version
        self._by_first_key: dict[str, list[AliasRecord]] = {}
        self.records: tuple[AliasRecord, ...] = tuple(records)
        for record in self.records:
            self._by_first_key.setdefault(record.keys[0], []).append(record)
        for bucket in self._by_first_key.values():
            bucket.sort(key=lambda r: (-len(r.keys), r.skill_id, r.alias_text))
        self.max_ngram = max((len(r.keys) for r in self.records), default=0)

    @classmethod
    def from_records(
        cls, records: Iterable[AliasRecord], *, dictionary_version: int = 1
    ) -> AliasIndex:
        return cls(records, dictionary_version=dictionary_version)

    @classmethod
    def from_mappings(
        cls, rows: Iterable[Mapping[str, Any]], *, dictionary_version: int = 1
    ) -> AliasIndex:
        return cls(
            (
                AliasRecord.from_mapping(row, dictionary_version=dictionary_version)
                for row in rows
            ),
            dictionary_version=dictionary_version,
        )

    def candidates(self, first_key: str) -> tuple[AliasRecord, ...]:
        return tuple(self._by_first_key.get(first_key, ()))
