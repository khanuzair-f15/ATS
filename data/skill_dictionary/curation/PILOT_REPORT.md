# Timed 200-skill pilot report (CURATION_PLAN §6)

Dictionary version: 1 · Pilot date: 2026-12-08 · Workstream: Gate 2 T1
(JI-PROMPT-2026-12-08-05)

## What was run

The pilot took the first 200 wave-1 skills by `skill_id` from the built
dictionary, ran automated pre-curation checks over their aliases, and
adjudicated every flag. The queue is `pilot_queue.json`; machine-readable
timing and flag counts are in `pilot_report.json`; adjudication decisions
consumed by the build are in `pilot_decisions.json`.

Method honesty note: this was an **agent single review** (one reviewer),
not a human-curator timing study and not a double review. Automated
checks flagged exceptions; the agent inspected the pilot aliases,
adjudicated the flags, and additionally adjudicated the dictionary-wide
generic-category candidate list described below. A second independent
reviewer has not yet reviewed anything, so every alias class that
CURATION_PLAN requires to be double-reviewed remains pending.

## Measured pilot results

All values in this section are **measured** from `pilot_report.json` and
`pilot_decisions.json`.

| Measure | Value |
|---|---:|
| Pilot skills | 200 |
| Pilot aliases inspected | 220 |
| Pilot aliases by match mode | ngram 202 · token 16 · context_required 2 |
| Pilot skills with context-required aliases | 2 |
| Flagged pilot skills | 16 |
| Generic-category candidates in pilot | 15 |
| Ambiguity flags in pilot | 1 (`apache spark`, maps to 2 skills) |
| Automated-check elapsed | 0.453 s |
| Adjudication elapsed (agent workflow wall-clock) | 16 s |
| Total pilot elapsed | 16.453 s |

Pilot generic-category flags (15): 3D graphics software, Access
management software, Account management software, Accounts payable
software, Accounts receivable software, Active directory software, ADP
software, Air dispersion modeling software, Allscripts healthcare
automation software, Alteryx software, Annuities analysis software,
Ansible software, ANSYS simulation software, Anti-spyware software,
Antivirus software.

The one ambiguity flag, `apache spark`, is dispositioned by the build's
Q6 rule: a normalized form shared by more than one skill is
`context_required` on every row. It remains pending double review.

## Generic-category adjudication (dictionary-wide)

The pilot's generic screen (≤4 words, ending in
software/system/tool/platform/application/program/suite, no proper-noun
token after the first word) flagged 15 of 200 pilot skills. The same
screen was then run dictionary-wide over O*NET wave-1 skills.

Measured outcome:

| Measure | Value |
|---|---:|
| Generic candidates screened (dictionary-wide) | 455 |
| Excluded as category phrases | 403 |
| Kept as brand/product-led names | 52 |

Decision rule: a candidate naming no matchable skill (for example
"Database software", "Email software", "Payroll software") is excluded
from wave 1; a candidate led by a brand or product name (for example
"Ansible software", "Salesforce software", "SAP software") is kept,
because postings name the product. The 403 excluded normalized forms and
the 52 kept labels are recorded in `pilot_decisions.json`; the build
applies the exclusions and reports `onet_excluded_generic: 403`.

## Effect on the final build

Measured from `build_manifest.json` after rebuild with pilot decisions
applied:

| Measure | Value |
|---|---:|
| Skills total | 6,309 |
| Aliases total | 32,576 |
| Aliases pending review | 32,361 |
| Aliases single-reviewed | 215 |
| Aliases double-reviewed | 0 |
| Activation verdict | **DO NOT ACTIVATE** |

The decisions file records 200 pilot concept keys. The final build marks
215 aliases `single_reviewed`: aliases on included pilot-reviewed skills,
excluding context-required/exact-case-sensitive rows and other
double-review classes, which stay `auto_generated_pending` by rule.
Nine pilot skills were themselves excluded as generic categories, so
their concept keys no longer resolve to included skills.

## Review queues remaining (measured)

Counts below are measured from the final artefact
`build/dictionary_v1.json`.

| Queue | Aliases |
|---|---:|
| context_required + exact_case_sensitive aliases | 229 |
| Aliases on cross-source merged skills (51 skills) | 224 |
| Aliases on JobIndex-coined skills (20 skills) | 22 |
| Double-review union (above three, overlaps removed) | 467 |
| — of which still pending first review | 440 |
| — of which single-reviewed, second review outstanding | 27 |
| Routine aliases (outside double-review union) | 32,109 |
| — of which pending | 31,921 |
| Routine QA sample minimum (≥10% of routine, ceil) | 3,211 |

Seven stoplist admissions (`go`, `c`, `r`, `it`, `us`, `pm`, `hr` forms
with recorded reasons) also require double review as review items; they
are stoplist forms, not alias rows, and are not included in the alias
counts above.

## Extrapolated effort

### Agent-workflow extrapolation (estimated)

The pilot measured an agent workflow, so agent-throughput extrapolation
is reported separately from human effort:

- Skill-scaled: 16 s ÷ 200 skills × 6,309 skills ≈ 505 s (≈8.4 min)
  estimated for skill-level screening at pilot pace.
- Alias-scaled: 16 s ÷ 220 aliases × 32,576 aliases ≈ 2,369 s
  (≈39.5 min) estimated for alias-level disposition at pilot pace.

Final alias density is 5.16 aliases per skill (measured) versus 1.10 in
the pilot (measured), because ESCO alternative labels dominate the full
dictionary while the pilot's first 200 skills are mostly O*NET
canonical-label skills. The alias-scaled figure is therefore the more
relevant agent-workflow extrapolation; the skill-scaled figure is a
lower bound for seed screening only. Both are **estimated**, and neither
measures human curator throughput.

### Human review effort (estimated; rate not measured)

The pilot did not measure human review speed. Human effort below uses
measured queue sizes with an explicitly assumed disposition rate of
30–60 seconds per review touch (assumption, **not measured**), so the
range can be re-priced when a human rate exists:

- **Plan QA-sample path**: complete double review of the 467-alias
  union (440 pending × 2 touches + 27 single-reviewed × 1 further touch
  = 907 touches) plus a 3,211-alias routine QA sample = 4,118 touches
  ≈ **34–69 hours estimated**. This is consistent with the CURATION_PLAN
  planning envelope of 40–80 hours (estimated). This path satisfies the
  plan's sampling gate; it does not by itself clear every pending alias.
- **Strict zero-pending activation path**: disposition all 31,921
  pending routine aliases plus the 907 double-review touches = 32,828
  touches ≈ **274–547 hours estimated**. This is the cost of reaching
  zero pending-review aliases if sampled batch acceptance of routine
  aliases is not adopted as a disposition rule.

Until one of those paths is completed and recorded, dictionary v1 must
not activate: 32,361 aliases in included skills remain
`auto_generated_pending` (measured).

## Limitations

- Pilot skills are the first 200 by `skill_id` (O*NET-led, alphabetical
  allocation order), not a stratified sample across source classes;
  pilot alias density (1.10/skill, measured) understates final density
  (5.16/skill, measured).
- Adjudication elapsed time is agent-workflow wall-clock recorded by
  script; it excludes upstream download and dictionary build time and
  must not be read as human review time.
- Double review by a second independent reviewer is outstanding for all
  context-required, exact-case-sensitive, merged-skill, coined-skill and
  stoplist items.
- Generic-category adjudication used a brand-led keep rule applied by
  one reviewer; borderline keeps (for example "Compass software") are
  recorded in `pilot_decisions.json` for second-reviewer challenge.
