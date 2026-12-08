# Reviewer instructions — C2 pilot (R1 / R2)

You are one of two independent human reviewers. Your dispositions are
counted as human double review only if you work independently: do not
discuss aliases, dispositions, or timing with the other reviewer or the
adjudicator until both packs are submitted. AI tools may not cast or
draft your dispositions.

## Your pack

- `pilot_pack_R1.json` or `pilot_pack_R2.json` (yours only): 5 batches
  of 10 critical aliases + stoplist module S (7 forms).
- Work batches in pack order; within a batch, work in listed order.
- One alias at a time. Start the timer when you open an alias's
  evidence; stop it when its disposition record is complete. Record
  breaks as interruptions (see `timing_record.schema.json`).

## Per alias, produce exactly one disposition record

Schema: `../reviewer-protocol/disposition_record.schema.json`. Rules:

- Disposition is exactly one of `accept`, `reject`, `context_required`,
  `stoplist`, `escalate` (taxonomy in
  `../reviewer-protocol/REVIEWER_PROTOCOL.md`).
- Rationale must cite the evidence pack (provenance, ambiguity class,
  sharing skills, context rule). Free text without an evidence
  reference is incomplete and will be returned.
- `context_required`: name the rule + required neighbours.
  `stoplist`/`reject`: name replacement forms or the retirement
  consequence. `escalate`: state what evidence is missing.
- Multi-skill forms: disposition each (form, skill) pair separately;
  keeping ≥2 skills on one form needs the ambiguous-form rule or a
  merge decision — never bare emission to multiple skills.
- Bare qualified-form bases (`python`, `excel`, …) default to
  `context_required` or `stoplist`; bare `accept` needs explicit
  justification against the watchlist evidence.
- Cross-source merges: verify ESCO and O*NET concepts are the same
  skill, not merely the same label.
- Coined skills: verify a real gap is filled and no upstream text is
  reproduced; the provenance note must remain accurate.
- Synthetic frequency (`synthetic_postings_containing_form`) is
  synthetic-corpus evidence only — never cite it as real-world usage.
  427 of 467 critical forms occur in 0 synthetic postings; absence
  there is not evidence against an alias.
- The python pair (skills 1967 / 5534), slash-compounds, and the
  exact-case pair (`Go`, `R`) must be dispositioned explicitly per
  `../review-set/REVIEW_SET_SUMMARY.md` named findings.

## Stoplist module S

For each of `c, go, hr, it, pm, r, us`: confirm the stoplist decision
and that qualified replacements (e.g. `c programming`,
`r programming`, spelled-out initialisms) exist and are correctly
moded. One record per form, `skill_id: null`, timed separately.

## Timing

One timing record per alias (`timing_record.schema.json`), captured at
disposition time. Honest timing matters more than speed: the pilot
exists to replace estimated reviewer-hours with measured ones. Do not
batch-time, do not reconstruct times afterwards, do not compare pace
with the other reviewer.

## Submission

Submit per batch: disposition records (JSONL) + timing records
(JSONL). Incomplete records are returned once for completion; returned
aliases are re-timed and flagged as rework in the pilot report.
