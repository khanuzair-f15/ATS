# Adjudicator instructions — C2 pilot

You are the third person: not R1, not R2, not the dictionary builder.
You act only after both reviewers have submitted all batches. AI tools
may not cast or draft adjudications.

## Inputs

Both reviewers' disposition records + timing records, the alias
evidence packs, and `../reviewer-protocol/REVIEWER_PROTOCOL.md`.
Agreement statistics (κ, adjudication rate) are computed on
pre-adjudication dispositions by `review_stats.py`; your decisions do
not change κ.

## Workflow

1. Agreements stand as-is; do not revisit them.
2. For each disagreement (including any `escalate`): choose R1's
   disposition, choose R2's, or escalate. Record: chosen disposition,
   evidence-grounded rationale, and whether the disagreement was
   evidence-based, taxonomy-based, or a reviewer error.
3. Escalate genuine ambiguity (e.g. merge-vs-keep for multi-skill
   forms, the python dual-skill pair if evidence does not settle it):
   record `escalated` with both positions; resolution belongs to the
   dictionary-v2 design decision, never silently to you.
4. Stoplist module: adjudicate disagreements the same way; a stoplist
   form is confirmed only on agreement or your recorded decision.
5. Time your adjudications (one timing record per disagreement,
   `primary_class` = the alias's class, batch id `PILOT-ADJ`).

## Reporting duties

- Adjudication rate and overturn direction per primary class.
- If adjudication rate > 25% overall, or any class shows systematic
  taxonomy confusion: recommend protocol clarification and state
  whether you judge it material (taxonomy/evidence-requirement change)
  or non-material under the counting rule in `PILOT_PROTOCOL.md`.
  Materiality sign-off is yours + Uzair's, recorded in the pilot
  report.
- Flag any blinding breach or independence concern immediately; a
  breach voids the affected batch.

## Output

Adjudicated disposition file (one final record per alias + stoplist
form, versioned with dict_version 1 and the dictionary artefact
SHA-256 `3b9f3598…`), escalation list with owners, and the pilot
report inputs: κ table, adjudication summary, timing summary,
counting-rule determination.
