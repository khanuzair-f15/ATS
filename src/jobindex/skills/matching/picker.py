"""Skill-picker backend: artefact-resident dictionary lookup (Gate 4).

Serves manual skill selection (Phase 0): typeahead over the pinned
dictionary artefact's visible skills — canonical labels plus approved
alias surfaces — with no database access and no trigram index. S11
measured a linear picker scan at p95 123-178 ms and a trigram
prototype at 82-84 ms for +98 MB resident memory; Gate 4 keeps the
artefact-resident sorted index (bisect prefix range + bounded
substring fallback) and documents the trade-off with its own
measurements in GATE4_REPORT.md. Typo tolerance is out of scope for
Phase 0 (trigram adoption needs a separate measured decision).

Ranking is deterministic: exact normalized match, then prefix, then
substring; ties by (label, skill_id). Only dictionary-visible skills
are returned; restricted/retired skills never render (C6 section 1).
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass

from jobindex.skills.dictionary.loader import Dictionary
from jobindex.skills.dictionary.normalize import normalize_surface

MAX_QUERY_CHARS = 64
MAX_LIMIT = 50
DEFAULT_LIMIT = 10


@dataclass(frozen=True)
class PickerHit:
    skill_id: int
    label: str
    domain: str
    matched_on: str  # "label" | "alias"


@dataclass(frozen=True)
class _Entry:
    normalized: str
    skill_id: int
    is_label: bool


class PickerIndex:
    """Sorted normalized-surface index over visible skills."""

    def __init__(self, dictionary: Dictionary) -> None:
        visible = dictionary.visible_skill_ids()
        self._dictionary = dictionary
        entries: list[_Entry] = []
        for sid in visible:
            skill = dictionary.skills[sid]
            entries.append(_Entry(normalize_surface(skill.label), sid, True))
        for alias in dictionary.aliases:
            if alias.skill_id in visible and alias.review_status == "approved":
                entries.append(_Entry(alias.surface_form_normalized, alias.skill_id, False))
        entries.sort(key=lambda e: (e.normalized, e.skill_id, not e.is_label))
        self._entries = entries
        self._keys = [e.normalized for e in entries]

    @property
    def size(self) -> int:
        return len(self._entries)

    def search(self, query: str, limit: int = DEFAULT_LIMIT) -> tuple[PickerHit, ...]:
        if not 1 <= limit <= MAX_LIMIT:
            raise ValueError(f"limit must be 1..{MAX_LIMIT}")
        q = normalize_surface(query[:MAX_QUERY_CHARS])
        if not q:
            return ()
        # Prefix range via bisect on the sorted normalized keys.
        lo = bisect.bisect_left(self._keys, q)
        hi = bisect.bisect_left(self._keys, q[:-1] + chr(ord(q[-1]) + 1)) if q else lo
        ranked: dict[int, tuple[int, str, int, PickerHit]] = {}

        def consider(entry: _Entry, tier: int) -> None:
            skill = self._dictionary.skills[entry.skill_id]
            hit = PickerHit(
                skill_id=entry.skill_id, label=skill.label, domain=skill.domain,
                matched_on="label" if entry.is_label else "alias",
            )
            rank = (tier, skill.label, entry.skill_id, hit)
            current = ranked.get(entry.skill_id)
            if current is None or rank[:3] < current[:3]:
                ranked[entry.skill_id] = rank

        for entry in self._entries[lo:hi]:
            consider(entry, 0 if entry.normalized == q else 1)
        if len(ranked) < limit:
            for entry in self._entries:
                if q in entry.normalized:
                    consider(entry, 2)
        ordered = sorted(ranked.values(), key=lambda r: r[:3])
        return tuple(r[3] for r in ordered[:limit])
