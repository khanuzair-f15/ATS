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
    """Replaceable rule data (T1 handoffs land here at integration)."""

    boilerplate_stoplist: tuple[tuple[str, ...], ...] = BOILERPLATE_STOPLIST
    negation_pre_cues: tuple[tuple[str, ...], ...] = NEGATION_PRE_CUES
    negation_post_cues: tuple[tuple[str, ...], ...] = NEGATION_POST_CUES
    negation_scope_tokens: int = NEGATION_SCOPE_TOKENS
    negation_post_window: int = NEGATION_POST_WINDOW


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


def _is_negated(
    cand: _Candidate,
    tokens: list[Token],
    text: str,
    pre_spans: list[tuple[int, int]],
    post_spans: list[tuple[int, int]],
    config: EngineConfig,
) -> bool:
    for cue_first, cue_last in pre_spans:
        if cue_last < cand.first <= cue_last + config.negation_scope_tokens:
            if tokens[cue_first].sentence != tokens[cand.first].sentence:
                continue
            if not _clause_boundary_between(text, tokens, cue_last, cand.first):
                return True
    for cue_first, _cue_last in post_spans:
        if cand.end_token < cue_first <= cand.end_token + config.negation_post_window:
            if tokens[cue_first].sentence == tokens[cand.first].sentence:
                return True
    return False


def _context_holds(
    cand: _Candidate,
    tokens: list[Token],
    seg_token_range: tuple[int, int],
    tech_skill_segments: set[int],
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
    if rule.any_tech_skill and cand.segment in tech_skill_segments:
        return True
    if rule.require_capitalized and first_tok.capitalized:
        if rule.reject_sentence_initial_capital and first_tok.sentence_initial:
            return False
        return True
    return not rule.neighbours and not rule.any_tech_skill


def _requirement_level(
    cand: _Candidate,
    tokens: list[Token],
    section: SectionKind,
    preferred_spans: list[tuple[int, int]],
    required_spans: list[tuple[int, int]],
) -> RequirementLevel:
    if section is SectionKind.PREFERRED:
        return RequirementLevel.PREFERRED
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
    """Extract skill evidence from one posting description (pure)."""
    cfg = config or EngineConfig()
    result = ExtractionResult()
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

    for cand in accepted:
        section = segments[cand.segment].kind
        start = tokens[cand.first].start
        end = tokens[cand.end_token].end
        if section is SectionKind.BOILERPLATE:
            result.boilerplate_suppressed.append(
                SuppressedMention(
                    cand.record.skill_id, cand.record.alias_text, start, end,
                    "boilerplate_section",
                )
            )
            continue
        if any(s <= cand.first and cand.last <= e for s, e in stoplist_spans):
            result.boilerplate_suppressed.append(
                SuppressedMention(
                    cand.record.skill_id, cand.record.alias_text, start, end,
                    "boilerplate_stoplist",
                )
            )
            continue
        if _is_negated(cand, tokens, text, pre_spans, post_spans, cfg):
            result.negated.append(
                SuppressedMention(
                    cand.record.skill_id, cand.record.alias_text, start, end, "negation"
                )
            )
            continue
        # Context is evaluated after negation so a negated mention is
        # always accounted as suppressed, never silently dropped.
        if cand.record.match_type is MatchType.CONTEXT_REQUIRED or cand.record.context:
            if not _context_holds(
                cand, tokens, seg_ranges[cand.segment], tech_segments
            ):
                continue
        result.evidence.append(
            Evidence(
                skill_id=cand.record.skill_id,
                alias_text=cand.record.alias_text,
                match_type=cand.record.match_type,
                start=start,
                end=end,
                section=section,
                requirement_level=_requirement_level(
                    cand, tokens, section, preferred_spans, required_spans
                ),
            )
        )
    return result
