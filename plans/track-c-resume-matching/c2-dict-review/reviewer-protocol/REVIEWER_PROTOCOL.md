# Second-reviewer protocol (dictionary v1 → activation review)

Preparation only. No disposition in this package is a review outcome; the
review happens when two independent human reviewers are resourced
(see `../resourcing/`).

## Assignment structure

- **Two independent reviewers (R1, R2)** disposition every alias in the
  assigned set independently, blind to each other's dispositions and blind
  to the Gate 2 agent single-review where one exists (215 aliases carry
  `single_reviewed`; reviewers see the alias evidence, not the prior
  disposition, to keep the second review independent).
- Reviewers must not be the dictionary builder or the Gate 2 adjudicating
  agent. AI assistance may prepare evidence packs but may not cast a
  disposition counted toward double review.
- Work is split into batches of ≤100 aliases, stratified so each batch
  mixes critical classes; batch order randomized per reviewer (fixed seed
  recorded) to decorrelate fatigue effects.
- Each reviewer records elapsed time per batch (feeds the timing model;
  human throughput is currently **not measured**).

## Agreement metrics and the not-measured rule

- Compute Cohen's κ per critical class and overall, on the four-way
  disposition (accept / reject / context_required / stoplist), plus raw
  agreement and per-disposition confusion counts.
- **κ < 0.60 ⇒ the class is not measured**: its dispositions do not count
  toward activation; the class returns for protocol clarification and
  re-review of a fresh sample. This mirrors the accepted V1 rule
  (κ < 0.60 ⇒ class not measured) and the ≥30-support convention: classes
  with <30 double-reviewed aliases report κ as indicative only.
- Disagreements go to adjudication (below); κ is computed on pre-
  adjudication dispositions.

## Adjudication path

1. R1/R2 agreement → disposition stands.
2. Disagreement → adjudicator (third person, not R1/R2, not the builder)
   sees both dispositions + evidence, chooses one or escalates.
3. Escalation (genuine ambiguity, e.g. merge-vs-keep for multi-skill
   forms) → recorded as `escalated` with both positions; resolved at the
   dictionary-v2 design decision, never silently by the adjudicator.
4. Adjudication rate and overturn direction are reported per class; an
   adjudication rate >25% in any class triggers protocol review before
   further batches.

## Disposition taxonomy (exactly one per alias per reviewer)

- `accept` — alias correct as-is (form, skill, match mode).
- `reject` — alias wrong (wrong skill, non-skill phrase, upstream label
  error); alias retired in v2, skill retained via other aliases or flagged.
- `context_required` — alias valid only with context; reviewer names the
  rule (tech-neighbour / product-context / go-language / js-abbrev /
  ambiguous-form / new rule proposed) and required neighbours.
- `stoplist` — bare form must never emit; reviewer names the qualified
  replacement forms that remain valid.
- `escalate` — cannot disposition on available evidence (counts as
  disagreement for κ; must state what evidence is missing).

## Evidence requirements per disposition

Every disposition record (`disposition_record.schema.json`) requires:
alias identity (normalized form + skill id); disposition; one-line
rationale grounded in the evidence pack (provenance, ambiguity class,
sharing skills, context rule); for `reject`/`stoplist`, the replacement
or retirement consequence; for `context_required`, the rule + neighbours;
reviewer id; timestamp; batch id. Free-text rationale without an evidence
reference is returned as incomplete. Synthetic frequency may be cited
only as synthetic, never as real-world usage evidence (M23).

## Ambiguity disposition rules

- Multi-skill forms (200 in set): reviewer dispositions each
  (form, skill) pair separately; keeping ≥2 skills on one form requires
  the ambiguous-form rule or a merge decision — never bare ngram emission
  to multiple skills.
- Qualified-form bases (`python`, `excel`, …): bare form defaults to
  `context_required` or `stoplist`; `accept` as bare ngram requires
  explicit justification against the watchlist evidence.
- Slash-compounds: disposition states whole / split-aliases /
  context_required; split aliases enter v2 as new aliases needing their
  own double review.
- Cross-source merges: reviewer verifies the ESCO and O*NET concepts are
  the same skill (not merely same label); failed merges split in v2 with
  new IDs per registry rules (IDs never reused).
- Coined skills: reviewer verifies the coinage fills a real gap with no
  upstream text reproduced; provenance note must remain accurate.

## Completion criteria for the critical set

All 467 aliases + 7 stoplist forms double-reviewed; κ reported per class;
adjudications closed or escalated with owners; disposition file versioned
with the dictionary build it reviewed (dict_version + artefact SHA-256).
