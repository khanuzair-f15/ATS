"""Pure skill-extraction engine (Gate 2, T2).

A pure function from posting description text plus an in-memory alias
index to per-posting skill evidence. No database, no file I/O, no
network. Pipeline: section segmentation (requirements vs boilerplate),
dictionary-driven matching over the alias index, context rules for
ambiguous tokens, negation-scope suppression, boilerplate suppression
(section + phrase stoplist), and evidence output with char spans and a
binary desired-vs-required flag where the text supports it.

Context-rule semantics follow the W5 handoff (CURATION_PLAN section
3.2): a ``context_required`` alias emits only when a frozen context
condition holds in the same posting segment. Negation and boilerplate
cue/stoplist seeds are module data below; W5/T1 own their curation as
dictionary-build data and may replace them through ``EngineConfig``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from jobindex.skills.extraction.dictionary import AliasIndex, AliasRecord, MatchType
from jobindex.skills.extraction.normalize import Token, is_version_token, key_variants, tokenize

ENGINE_VERSION = "t2-1"


class SectionKind(StrEnum):
    REQUIREMENTS = "requirements"
    PREFERRED = "preferred"
    RESPONSIBILITIES = "responsibilities"
    BOILERPLATE = "boilerplate"
    OTHER = "other"


class RequirementLevel(StrEnum):
    REQUIRED = "required"
    PREFERRED = "preferred"


# Heading vocabularies (EN/DE/NL). Matched against normalized heading
# lines; order matters: boilerplate and preferred win over generic words.
_BOILERPLATE_HEADINGS = (
    "about us", "about the company", "who we are", "our company", "company overview",
    "benefits", "perks", "what we offer", "why join us", "equal opportunity",
    "equal employment", "eeo", "diversity", "how to apply", "application process",
    "über uns", "wer wir sind", "wir bieten", "unsere vorteile", "das bieten wir",
    "over ons", "wie wij zijn", "wij bieden", "wat wij bieden", "arbeidsvoorwaarden",
)
_PREFERRED_HEADINGS = (
    "nice to have", "preferred", "preferred qualifications", "bonus", "a plus",
    "desirable", "good to have", "wünschenswert", "von vorteil", "idealerweise",
    "pré", "een pluspunt", "wenselijk",
)
_REQUIREMENT_HEADINGS = (
    "requirements", "required skills", "qualifications", "must have", "what you bring",
    "what you'll need", "your profile", "skills and experience", "experience required",
    "anforderungen", "ihr profil", "was sie mitbringen", "voraussetzungen",
    "vereisten", "jouw profiel", "wat je meebrengt", "functie-eisen",
)
_RESPONSIBILITY_HEADINGS = (
    "responsibilities", "what you'll do", "the role", "about the role", "your tasks",
    "job description", "aufgaben", "ihre aufgaben", "tätigkeiten",
    "werkzaamheden", "jouw taken", "de functie",
)

# Boilerplate phrase stoplist seed (W5 handoff): matches whose span lies
# inside one of these phrases are suppressed even outside boilerplate
# sections. Phrases are normalized token-key sequences.
BOILERPLATE_STOPLIST: tuple[tuple[str, ...], ...] = (
    ("equal", "opportunity", "employer"),
    ("equal", "employment", "opportunity"),
    ("we", "are", "an", "equal"),
    ("competitive", "salary"),
    ("great", "benefits"),
    ("excellent", "benefits"),
    ("fun", "working", "environment"),
    ("fast", "paced", "environment"),
    ("team", "player"),
    ("send", "your", "cv"),
    ("apply", "now"),
    ("chancengleichheit",),
    ("gelijke", "kansen"),
)

# Negation cues. Pre-cues negate a following mention within the scope
# window; post-cues negate a preceding mention ("X is not required").
NEGATION_PRE_CUES: tuple[tuple[str, ...], ...] = (
    ("no", "experience", "with"),
    ("no", "experience", "in"),
    ("no", "prior"),
    ("no", "need", "for"),
    ("no", "knowledge", "of"),
    ("not", "required", "to", "have"),
    ("without",),
    ("no",),
    ("not",),
    ("never",),
    ("keine", "erfahrung", "mit"),
    ("keine",),
    ("kein",),
    ("ohne",),
    ("nicht", "erforderlich"),
    ("geen", "ervaring", "met"),
    ("geen",),
    ("zonder",),
    ("niet", "vereist"),
)
NEGATION_POST_CUES: tuple[tuple[str, ...], ...] = (
    ("not", "required"),
    ("not", "a", "requirement"),
    ("not", "necessary"),
    ("not", "needed"),
    ("no", "longer", "required"),
    ("is", "optional"),
    ("nicht", "erforderlich"),
    ("nicht", "notwendig"),
    ("keine", "voraussetzung"),
    ("niet", "vereist"),
    ("niet", "noodzakelijk"),
    ("geen", "vereiste"),
)
NEGATION_SCOPE_TOKENS = 8
NEGATION_POST_WINDOW = 4

_PREFERRED_CUES: tuple[tuple[str, ...], ...] = (
    ("nice", "to", "have"),
    ("preferred",),
    ("bonus",),
    ("ideally",),
    ("advantage",),
    ("a", "plus"),
    ("wünschenswert",),
    ("von", "vorteil"),
    ("idealerweise",),
    ("pré",),
    ("een", "pluspunt"),
    ("wenselijk",),
)
_REQUIRED_CUES: tuple[tuple[str, ...], ...] = (
    ("must", "have"),
    ("required",),
    ("essential",),
    ("proficient",),
    ("erforderlich",),
    ("voraussetzung",),
    ("vereist",),
    ("noodzakelijk",),
)

_CLAUSE_BOUNDARY_TOKENS = frozenset({"but", "however", "aber", "jedoch", "maar", "echter"})


@dataclass(frozen=True)
class EngineConfig:
    """Replaceable rule data (T1 handoffs land here at integration).

    ``dictionary_version`` selects versioned engine behaviours (C4).
    ``None`` adopts the index's dictionary version; an explicit value
    that disagrees with the index fails closed. Version 1 behaviour is
    the Gate 2 baseline and is unchanged. Version 2 adds: tech-skill
    co-occurrence context support from surviving (non-suppressed)
    mentions only, negation list continuation across list separators,
    the ``not only`` guard, ``not required but preferred`` emitting
    preferred evidence, and nearest-cue required/preferred resolution.
    """

    boilerplate_stoplist: tuple[tuple[str, ...], ...] = BOILERPLATE_STOPLIST
    negation_pre_cues: tuple[tuple[str, ...], ...] = NEGATION_PRE_CUES
    negation_post_cues: tuple[tuple[str, ...], ...] = NEGATION_POST_CUES
    negation_scope_tokens: int = NEGATION_SCOPE_TOKENS
    negation_post_window: int = NEGATION_POST_WINDOW
    dictionary_version: int | None = None


@dataclass(frozen=True)
class Evidence:
    """One emitted skill mention with its audit span."""

    skill_id: int
    alias_text: str
    match_type: MatchType
    start: int
    end: int
    section: SectionKind
    requirement_level: RequirementLevel

    @property
    def required(self) -> bool:
        """Binary desired-vs-required flag: True iff required."""
        return self.requirement_level is RequirementLevel.REQUIRED


@dataclass(frozen=True)
class SuppressedMention:
    """A matched mention suppressed by negation or boilerplate rules."""

    skill_id: int
    alias_text: str
    start: int
    end: int
    reason: str  # "negation" | "boilerplate_section" | "boilerplate_stoplist"


@dataclass
class ExtractionResult:
    """Per-posting extraction output."""

    evidence: list[Evidence] = field(default_factory=list)
    negated: list[SuppressedMention] = field(default_factory=list)
    boilerplate_suppressed: list[SuppressedMention] = field(default_factory=list)
    dictionary_version: int = 1

    @property
    def skill_ids(self) -> set[int]:
        return {e.skill_id for e in self.evidence}

    @property
    def required_skill_ids(self) -> set[int]:
        return {e.skill_id for e in self.evidence if e.required}

    @property
    def none_recognized(self) -> bool:
        return not self.evidence


@dataclass(frozen=True)
class _Segment:
    kind: SectionKind
    start: int  # char offset
    end: int


@dataclass(frozen=True)
class _Candidate:
    record: AliasRecord
    first: int  # token index
    last: int  # token index (inclusive, before version extension)
    end_token: int  # token index incl. version suffix
    segment: int


def _classify_heading(line: str) -> SectionKind | None:
    normalized = " ".join(tok.key for tok in tokenize(line))
    if not normalized or len(normalized) > 60:
        return None
    for vocab, kind in (
        (_BOILERPLATE_HEADINGS, SectionKind.BOILERPLATE),
        (_PREFERRED_HEADINGS, SectionKind.PREFERRED),
        (_REQUIREMENT_HEADINGS, SectionKind.REQUIREMENTS),
        (_RESPONSIBILITY_HEADINGS, SectionKind.RESPONSIBILITIES),
    ):
        if any(normalized == h or normalized.startswith(h + " ") for h in vocab):
            return kind
    return None


def segment_sections(text: str) -> list[_Segment]:
    """Split posting text into headed sections.

    A heading is a short line that classifies against the heading
    vocabularies, optionally ending with a colon. Text before the first
    heading is ``other`` (skill-bearing).
    """
    segments: list[_Segment] = []
    kind = SectionKind.OTHER
    seg_start = 0
    offset = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip().rstrip(":").strip()
        heading = _classify_heading(stripped) if stripped else None
        if heading is not None and len(stripped) <= 60:
            if offset > seg_start:
                segments.append(_Segment(kind, seg_start, offset))
            kind = heading
            seg_start = offset + len(line)
        offset += len(line)
    if len(text) > seg_start:
        segments.append(_Segment(kind, seg_start, len(text)))
    if not segments:
        segments.append(_Segment(SectionKind.OTHER, 0, len(text)))
    return segments


def _segment_of(segments: list[_Segment], char_pos: int) -> int:
    for idx, seg in enumerate(segments):
        if seg.start <= char_pos < seg.end:
            return idx
    return len(segments) - 1


def _find_cue_spans(
    keys: list[str], cues: tuple[tuple[str, ...], ...]
) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for cue in cues:
        n = len(cue)
        for i in range(len(keys) - n + 1):
            if tuple(keys[i : i + n]) == cue:
                spans.append((i, i + n - 1))
    return spans


def _clause_boundary_between(text: str, tokens: list[Token], a: int, b: int) -> bool:
    """True when a clause boundary separates token indices a..b."""
    for i in range(a, b):
        if tokens[i].key in _CLAUSE_BOUNDARY_TOKENS:
            return True
        gap = text[tokens[i].end : tokens[i + 1].start]
        if any(ch in gap for ch in ",;"):
            return True
        if tokens[i].sentence != tokens[i + 1].sentence:
            return True
    return False


def _pre_negated(
    cand: _Candidate,
    tokens: list[Token],
    text: str,
    pre_spans: list[tuple[int, int]],
    config: EngineConfig,
    *,
    version: int = 1,
) -> bool:
    for cue_first, cue_last in pre_spans:
        if version >= 2 and cue_first == cue_last and tokens[cue_first].key == "not":
            # v2 guard: "not only X but also Y" is not a negation.
            if cue_last + 1 < len(tokens) and tokens[cue_last + 1].key == "only":
                continue
        if cue_last < cand.first <= cue_last + config.negation_scope_tokens:
            if tokens[cue_first].sentence != tokens[cand.first].sentence:
                continue
            if not _clause_boundary_between(text, tokens, cue_last, cand.first):
                return True
    return False


def _post_negated(
    cand: _Candidate,
    tokens: list[Token],
    post_spans: list[tuple[int, int]],
    config: EngineConfig,
) -> bool:
    for cue_first, _cue_last in post_spans:
        if cand.end_token < cue_first <= cand.end_token + config.negation_post_window:
            if tokens[cue_first].sentence == tokens[cand.first].sentence:
                return True
    return False


def _is_negated(
    cand: _Candidate,
    tokens: list[Token],
    text: str,
    pre_spans: list[tuple[int, int]],
    post_spans: list[tuple[int, int]],
    config: EngineConfig,
) -> bool:
    return _pre_negated(cand, tokens, text, pre_spans, config) or _post_negated(
        cand, tokens, post_spans, config
    )


_LIST_SEPARATOR_KEYS = frozenset({"and", "or"})


def _list_continues_negation(
    prev: _Candidate,
    cand: _Candidate,
    tokens: list[Token],
    text: str,
    accepted: list[_Candidate],
) -> bool:
    """v2: a negated list item negates following list items.

    True when *cand* follows *prev* in the same sentence and every
    token between them is a list separator (``and``/``or`` key, comma
    or slash gap punctuation) or part of another accepted candidate.
    Clause-boundary words and sentence breaks stop the chain.
    """
    if tokens[prev.first].sentence != tokens[cand.first].sentence:
        return False
    covered: set[int] = set()
    for other in accepted:
        if prev.end_token < other.first and other.last < cand.first:
            covered.update(range(other.first, other.last + 1))
    for i in range(prev.end_token + 1, cand.first):
        if i in covered:
            continue
        if tokens[i].key in _CLAUSE_BOUNDARY_TOKENS:
            return False
        if tokens[i].key not in _LIST_SEPARATOR_KEYS:
            return False
    gap = text[tokens[prev.end_token].end : tokens[cand.first].start]
    return all(ch not in gap for ch in ";.!?")


def _context_holds(
    cand: _Candidate,
    tokens: list[Token],
    seg_token_range: tuple[int, int],
    tech_skill_segments: set[int],
    *,
    version: int = 1,
    tech_support_segments: set[int] | None = None,
) -> bool:
    rule = cand.record.context
    if rule is None:
        return True
    first_tok = tokens[cand.first]
    if rule.require_capitalized and not first_tok.capitalized:
        return False
    if rule.reject_sentence_initial_capital and first_tok.sentence_initial:
        # A sentence-initial capital is weak evidence; neighbours decide.
        pass
    lo, hi = seg_token_range
    if rule.neighbours:
        win_lo = max(lo, cand.first - rule.window)
        win_hi = min(hi, cand.end_token + rule.window)
        for i in range(win_lo, win_hi + 1):
            if cand.first <= i <= cand.end_token:
                continue
            if tokens[i].sentence != first_tok.sentence:
                continue
            if tokens[i].key in rule.neighbours:
                return True
    if version >= 2:
        # v2 tech-neighbour semantics: co-occurrence with a surviving
        # unambiguous technology skill in the same segment satisfies
        # an any_tech_skill rule (dictionary v2 sets that flag on
        # tech-neighbour rules). Neighbour-only watchlist rules are
        # NOT satisfied by co-occurrence: fresh-partition evidence
        # showed that widening collapses ambiguity precision.
        support = (
            tech_support_segments
            if tech_support_segments is not None
            else tech_skill_segments
        )
        if rule.any_tech_skill and cand.segment in support:
            return True
    elif rule.any_tech_skill and cand.segment in tech_skill_segments:
        return True
    if rule.require_capitalized and first_tok.capitalized:
        if rule.reject_sentence_initial_capital and first_tok.sentence_initial:
            return False
        return True
    return not rule.neighbours and not rule.any_tech_skill


def _cue_distance(
    cand: _Candidate, spans: list[tuple[int, int]], tokens: list[Token]
) -> int | None:
    sentence = tokens[cand.first].sentence
    best: int | None = None
    for cue_first, cue_last in spans:
        if tokens[cue_first].sentence != sentence:
            continue
        if cue_last < cand.first:
            dist = cand.first - cue_last
        elif cue_first > cand.end_token:
            dist = cue_first - cand.end_token
        else:
            dist = 0
        best = dist if best is None else min(best, dist)
    return best


def _nearest_cue(
    cand: _Candidate, spans: list[tuple[int, int]], tokens: list[Token]
) -> tuple[int, bool] | None:
    """Nearest same-sentence cue as (distance, follows_mention).

    A cue following the mention (``Docker preferred``) binds more
    strongly than an equally near preceding cue, so ties resolve to
    the following cue.
    """
    sentence = tokens[cand.first].sentence
    best: tuple[int, bool] | None = None
    for cue_first, cue_last in spans:
        if tokens[cue_first].sentence != sentence:
            continue
        if cue_last < cand.first:
            item = (cand.first - cue_last, False)
        elif cue_first > cand.end_token:
            item = (cue_first - cand.end_token, True)
        else:
            item = (0, True)
        if best is None or item[0] < best[0] or (item[0] == best[0] and item[1]):
            best = item
    return best


def _requirement_level(
    cand: _Candidate,
    tokens: list[Token],
    section: SectionKind,
    preferred_spans: list[tuple[int, int]],
    required_spans: list[tuple[int, int]],
    *,
    version: int = 1,
) -> RequirementLevel:
    if section is SectionKind.PREFERRED:
        return RequirementLevel.PREFERRED
    if version >= 2:
        # v2: the nearer cue in the same sentence wins (a following
        # cue breaks ties); the no-cue case stays required.
        pref = _nearest_cue(cand, preferred_spans, tokens)
        req = _nearest_cue(cand, required_spans, tokens)
        if pref is not None and pref[0] <= 10:
            if req is None or pref[0] < req[0] or (pref[0] == req[0] and pref[1]):
                return RequirementLevel.PREFERRED
        return RequirementLevel.REQUIRED
    sentence = tokens[cand.first].sentence
    for cue_first, _cue_last in preferred_spans:
        if tokens[cue_first].sentence == sentence and abs(cue_first - cand.first) <= 10:
            return RequirementLevel.PREFERRED
    for cue_first, _ in required_spans:
        if tokens[cue_first].sentence == sentence:
            return RequirementLevel.REQUIRED
    return RequirementLevel.REQUIRED


def extract(
    text: str,
    index: AliasIndex,
    config: EngineConfig | None = None,
) -> ExtractionResult:
    """Extract skill evidence from one posting description (pure).

    Fails closed (``ValueError``) when an explicit engine dictionary
    version disagrees with the index's dictionary version: extracting
    under mismatched dictionary semantics would silently mislabel
    evidence provenance.
    """
    cfg = config or EngineConfig()
    if cfg.dictionary_version is not None and cfg.dictionary_version != (
        index.dictionary_version
    ):
        raise ValueError(
            f"engine dictionary_version {cfg.dictionary_version} != "
            f"index dictionary_version {index.dictionary_version}"
        )
    version = index.dictionary_version
    result = ExtractionResult(dictionary_version=version)
    if not text or not text.strip():
        return result
    tokens = tokenize(text)
    if not tokens:
        return result
    keys = [tok.key for tok in tokens]
    segments = segment_sections(text)
    token_segment = [_segment_of(segments, tok.start) for tok in tokens]
    seg_ranges: dict[int, tuple[int, int]] = {}
    for i, seg_idx in enumerate(token_segment):
        lo, _hi = seg_ranges.get(seg_idx, (i, i))
        seg_ranges[seg_idx] = (lo, i)

    # Candidate matching over the alias index.
    candidates: list[_Candidate] = []
    for i, tok in enumerate(tokens):
        for variant in key_variants(tok.key):
            for record in index.candidates(variant):
                n = len(record.keys)
                if i + n > len(tokens):
                    continue
                if record.match_type is MatchType.EXACT_CASE_SENSITIVE:
                    original = " ".join(t.text for t in tokens[i : i + n])
                    if original != record.alias_text:
                        continue
                else:
                    window = tuple(
                        record.keys[j] if j == 0 else keys[i + j] for j in range(n)
                    )
                    if window != record.keys:
                        continue
                end_token = i + n - 1
                if (
                    record.allow_version_suffix
                    and end_token + 1 < len(tokens)
                    and is_version_token(keys[end_token + 1])
                    and tokens[end_token + 1].sentence == tok.sentence
                ):
                    end_token += 1
                candidates.append(
                    _Candidate(record, i, i + n - 1, end_token, token_segment[i])
                )

    # Overlap resolution: longest match wins; a strictly contained match
    # for a different skill also survives (``c/c++`` yields C and C++).
    candidates.sort(key=lambda c: (-(c.last - c.first), c.first, c.record.skill_id))
    accepted: list[_Candidate] = []
    for cand in candidates:
        overlap = False
        for other in accepted:
            if cand.first <= other.last and other.first <= cand.last:
                contained = (other.first <= cand.first and cand.last <= other.last) or (
                    cand.first <= other.first and other.last <= cand.last
                )
                if not (contained and cand.record.skill_id != other.record.skill_id):
                    overlap = True
                    break
        if not overlap:
            accepted.append(cand)
    accepted.sort(key=lambda c: c.first)

    # Segments carrying an unambiguous technology skill (context input).
    tech_segments = {
        c.segment
        for c in accepted
        if c.record.match_type in (MatchType.TOKEN, MatchType.NGRAM)
    }

    pre_spans = _find_cue_spans(keys, cfg.negation_pre_cues)
    post_spans = _find_cue_spans(keys, cfg.negation_post_cues)
    stoplist_spans = _find_cue_spans(keys, cfg.boilerplate_stoplist)
    preferred_spans = _find_cue_spans(keys, _PREFERRED_CUES)
    required_spans = _find_cue_spans(keys, _REQUIRED_CUES)

    # Pass 1: classify suppression per candidate. Negation is decided
    # before context so a negated mention is always accounted as
    # suppressed, never silently dropped.
    suppress_reason: dict[int, str] = {}
    preferred_despite_post_negation: set[int] = set()
    prev_negated: _Candidate | None = None
    for pos, cand in enumerate(accepted):
        section = segments[cand.segment].kind
        if section is SectionKind.BOILERPLATE:
            suppress_reason[pos] = "boilerplate_section"
            continue
        if any(s <= cand.first and cand.last <= e for s, e in stoplist_spans):
            suppress_reason[pos] = "boilerplate_stoplist"
            continue
        pre = _pre_negated(cand, tokens, text, pre_spans, cfg, version=version)
        if (
            version >= 2
            and not pre
            and prev_negated is not None
            and _list_continues_negation(prev_negated, cand, tokens, text, accepted)
        ):
            pre = True
        post = _post_negated(cand, tokens, post_spans, cfg)
        if pre or post:
            if (
                version >= 2
                and post
                and not pre
                and _cue_distance(cand, preferred_spans, tokens) is not None
            ):
                # v2: "X not required but nice to have" is preferred
                # evidence, not a suppressed mention.
                preferred_despite_post_negation.add(pos)
                prev_negated = None
                continue
            suppress_reason[pos] = "negation"
            prev_negated = cand
            continue
        prev_negated = None

    # v2 tech support: only surviving unambiguous mentions support a
    # context rule; a negated or boilerplate mention must not lend
    # credibility to an ambiguous neighbour, and a mention never
    # supports itself.
    tech_positions: dict[int, list[int]] = {}
    if version >= 2:
        for pos, c in enumerate(accepted):
            if pos not in suppress_reason and c.record.match_type in (
                MatchType.TOKEN,
                MatchType.NGRAM,
            ):
                tech_positions.setdefault(c.segment, []).append(pos)

    for pos, cand in enumerate(accepted):
        section = segments[cand.segment].kind
        start = tokens[cand.first].start
        end = tokens[cand.end_token].end
        reason = suppress_reason.get(pos)
        if reason is not None:
            mention = SuppressedMention(
                cand.record.skill_id, cand.record.alias_text, start, end, reason
            )
            if reason == "negation":
                result.negated.append(mention)
            else:
                result.boilerplate_suppressed.append(mention)
            continue
        if cand.record.match_type is MatchType.CONTEXT_REQUIRED or cand.record.context:
            support_segments = (
                {
                    seg
                    for seg, positions in tech_positions.items()
                    if any(p != pos for p in positions)
                }
                if version >= 2
                else None
            )
            if not _context_holds(
                cand,
                tokens,
                seg_ranges[cand.segment],
                tech_segments,
                version=version,
                tech_support_segments=support_segments,
            ):
                continue
        level = (
            RequirementLevel.PREFERRED
            if pos in preferred_despite_post_negation
            else _requirement_level(
                cand, tokens, section, preferred_spans, required_spans, version=version
            )
        )
        result.evidence.append(
            Evidence(
                skill_id=cand.record.skill_id,
                alias_text=cand.record.alias_text,
                match_type=cand.record.match_type,
                start=start,
                end=end,
                section=section,
                requirement_level=level,
            )
        )
    return result
