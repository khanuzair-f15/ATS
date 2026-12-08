# C2 — Dictionary second-reviewer review package (preparation only)

Assignment C2 under JI-PROMPT-2026-12-08-07 / -05 (Track C, resume matching).
Branch `track-c/c2-dict-review` from `2b99601`. Local preparation only; no push.

**Dictionary v1 status: DO NOT ACTIVATE** (build manifest verdict, measured):
32,361 aliases pending review, 215 single-reviewed, 0 double-reviewed.
This package prepares the independent second-reviewer review. It does **not**
perform that review: actual independent human review requires the resourcing
decision in `resourcing/RESOURCING_DECISION_PACKET.md`. AI/agent adjudication
recorded in Gate 2 (`pilot_decisions.json`) is single review and is never
represented here as independent human review.

## Contents

- `review-set/` — the 467 critical aliases (union set, per-alias evidence)
  and the 7 stoplist forms.
- `reviewer-protocol/` — assignment structure, independence rules,
  adjudication path, agreement metrics, disposition taxonomy, evidence
  requirements, and the blank disposition record schema.
- `licensing/` — licensing and activation requirements checklist
  (activation gate = double review complete + QA disposition).
- `resourcing/` — decision packet for Uzair: timing model, options,
  consequences.

## Facts the package rests on (measured, Gate 2 artefacts)

- Dictionary v1: 6,309 skills, 32,576 aliases (ESCO v1.2.1 + O*NET 31.0).
- Aliases by match mode: ngram 31,674; token 673; context_required 227;
  exact_case_sensitive 2.
- Pending review by mode: ngram 31,477; token 655; context_required 227;
  exact_case_sensitive 2. Pending by source: esco_alt_label 25,847;
  jobindex_curated 6,514.
- Frequency basis is dictionary-internal + seeded synthetic corpus only
  (M23: 0 permitted real classes). Synthetic counts are not real-corpus
  evidence and are labelled as such everywhere in this package.
- Build gates Q1–Q6 pass (measured); activation blocked solely by review
  state, not by build defects.
