# W2 — M26 Validation-Integrity Design + V1 Harness Specification

**Track:** C — Resume Matching (JI-PROMPT-2026-12-08-05, final approval 2026-12-08 01:07 IST)
**Workstream:** W2 (M26 validation integrity + V1 labelled-set inventory)
**Status:** Gate-1-input design document. Documentation only — no calibration, no
labelling, no harness code, no live requests were performed for this document.
**Governing requirements:** M7 (no launch without V1/V6), M16 (recall definitions,
capped-pagination acceptance), M20 (thresholds proposed in Gate 1, accepted by
Uzair before calibration), M26 (validation integrity), R1 (labelled set from real
captures first). Source: `jobindex-resume-matching-implementation-review-2026-12-08.md`.
**Evidence labels:** measured / estimated / proposed (awaiting Gate 1 freeze) /
not measured. Proposed numbers in this document have no force until frozen in
Gate 1 and accepted by Uzair (§3).

This document specifies: (§1) the calibration/held-out split protocol with
cluster-aware partitioning and near-duplicate leakage prevention; (§2) the
threshold-freeze procedure; (§3) the capped-pagination acceptance protocol with
recall semantics; (§4) the reconciled Gate 4/5 criterion table; (§5) the V1
harness specification (labelling schema, adjudication, metrics, reporting).
The labelled-set inventory and gap analysis are in `INVENTORY.md`.

Failure classes (from the -03 investigation, WAVE2_REPORT.md WS-RM-04, measured
by prototype): **boilerplate** false positives, **negation**, **ambiguity**
(Go/C/R single-token skills; Java ≠ JavaScript token boundaries), and
**multilingual** descriptions. Every V1 quantity is reported per failure class;
a single blended accuracy number is never the V1 result (M26).

---

## 1. Split protocol (M26 i–ii)

### 1.1 Split unit

The atomic split unit is the **split group**: the connected component formed by
unioning two relations over postings —

1. **Canonical-cluster membership:** all occurrences/postings belonging to one
   canonical cluster (the dedup cluster whose canonical job is served) are one
   unit. The same job cross-posted to multiple platforms must never straddle
   the split.
2. **Near-duplicate grouping (§1.2):** postings whose normalized description
   text is substantially identical (reposts, template variants differing only
   in boilerplate/location/salary blocks) are one unit, even if dedup placed
   them in different clusters or on different platforms.

Formally: build a graph whose vertices are postings, with an edge between two
postings if they share a canonical cluster **or** are near-duplicates under
§1.2; each connected component is one split group. A group is assigned wholly
to calibration or wholly to held-out. Splitting by individual posting is
prohibited.

Postings without a cluster assignment at labelling time (captures not yet
ingested) are grouped by near-duplicate detection alone, plus an exact
`(normalized title, normalized company)` blocking key: two postings with the
same normalized title+company are candidate duplicates and are grouped if they
also pass the secondary similarity rule in §1.2(c). Where a capture later
ingests into a cluster, the group record is updated with the cluster id; the
split assignment does not change (§1.5, freeze rule).

### 1.2 Near-duplicate method (concrete; frozen in Gate 1)

**(a) Normalization** (applied to the description text exactly as the
extractor sees it, i.e. post-`normalize_posting` plain text):

1. Unicode NFKC normalization; case-fold to lowercase.
2. Replace every character that is not a Unicode letter, digit, `+`, `#`, or
   `.` with a space (preserves `c++`, `c#`, `.net`-style tokens for the
   ambiguity class); collapse runs of whitespace.
3. Tokenize on whitespace. Drop tokens of length 1 **except** the ambiguity
   tokens `c` and `r` (kept, since dropping them would hide the very class
   under test); drop pure-digit tokens (salaries, years, headcounts differ
   across reposts and carry no skill signal).
4. Remove a frozen stopword list (English function words; the list is
   versioned with the split manifest). Location/company tokens are **not**
   removed at this stage — the secondary rule (c) handles location-variant
   reposts explicitly so the removal stays auditable.

**(b) Primary similarity.** Word **5-gram shingles** over the normalized token
sequence. Similarity = Jaccard index of the two shingle sets. Two postings are
near-duplicates if **Jaccard ≥ 0.80**. For short descriptions (< 40 shingles,
i.e. roughly < 45 tokens after normalization — common in truncated discovery
samples), shingle Jaccard is unstable; use token-set Jaccard instead with
threshold **≥ 0.90**.

At V1 inventory scale (hundreds to low thousands of postings; see
`INVENTORY.md`), exact pairwise comparison is trivially affordable
(2,000 postings ⇒ ~2M pairs) and is the **required** method for the Gate 2
split — no approximation is needed and none is permitted, so the grouping is
exactly reproducible. The scale path, recorded now so a later corpus-scale
split does not silently change method: MinHash signatures (128 permutations
over the same 5-gram shingles, fixed seed) with LSH banding (32 bands × 4
rows) to generate candidate pairs, each candidate confirmed by exact Jaccard
≥ 0.80 before grouping. Any switch from exact to MinHash/LSH candidate
generation is a method-version bump recorded in the split manifest (§1.4) and
requires the leakage check (§1.5) to be re-run.

**(c) Secondary rule (template variants).** Two postings with identical
normalized `(title, company)` and token-set Jaccard ≥ 0.70 are grouped even if
shingle Jaccard < 0.80 (this catches reposts whose boilerplate/location blocks
were rewritten). Secondary-rule groupings are flagged `rule=secondary` in the
group record and are 100% manually audited (§1.3), because the lower threshold
can over-merge distinct roles at one employer.

**(d) Threshold status.** 0.80 / 0.90 / 0.70 are **proposed** values. Gate 1
freezes them after the grouping audit (§1.3) on the assembled inventory shows
the similarity distribution; the freeze records the histogram and the chosen
thresholds. Changing a threshold after the split is frozen invalidates the
split (§1.5).

### 1.3 Grouping audit

Before the split is frozen, the grouping is audited:

- **Distribution report:** histogram of pairwise similarities; group-size
  distribution (singletons, pairs, ≥3); count of groups formed by each rule
  (cluster / primary / secondary).
- **Manual spot-check:** every secondary-rule grouping, plus a random sample
  of ≥ 20 primary-rule groupings (or all, if fewer), is read by a human who
  confirms same-job/same-template. Over-merges (distinct jobs grouped) and
  under-merges (obvious reposts ungrouped, found by scanning the highest
  cross-group similarities) are recorded; threshold adjustments happen here,
  before freeze, never after.
- **Transitivity check:** connected components can chain (A≈B, B≈C, A≉C).
  Every component of size ≥ 3 is listed with its minimum pairwise similarity;
  a component whose minimum pairwise Jaccard < 0.60 is flagged and either
  split at its weakest edge (recorded) or accepted with a written rationale.
  Chaining is reported, not hidden.

### 1.4 Partition ratios, stratification, assignment record

- **Ratios (proposed):** calibration 60% / held-out 40% of **groups** (not
  postings — group sizes vary, and posting-level ratios would reintroduce
  leakage pressure). The held-out share is deliberately large: V1 gates a
  launch decision per failure class, so held-out per-class support matters
  more than calibration volume. Gate 1 may adjust the ratio once, before
  freeze, based on the assembled inventory size; the ratio and its rationale
  are recorded.
- **Stratification:** assignment is stratified so both splits carry comparable
  mixes of (i) platform, (ii) language, and (iii) failure-class presence
  (pre-labelling proxy tags: boilerplate-suspect, negation-marker present,
  ambiguity-token present, non-English). Because failure-class tags are
  multi-label, assignment uses iterative (multi-label) stratification at
  group level with a fixed RNG seed. Minimum-support rule: every failure
  class must have ≥ 30 held-out postings carrying that class's proxy tag, and
  every language with ≥ 20 postings in the inventory must appear in held-out;
  if the inventory cannot satisfy a minimum, that is a Gate 2 capture
  requirement (see `INVENTORY.md` §4), not a reason to relax the rule
  silently.
- **Assignment record** (`split_manifest.json`, committed with the labelled
  set, SHA-256 in the Gate 2 evidence manifest): one record per group with
  fields `group_id`, `posting_ids[]`, `cluster_ids[]`, `platforms[]`,
  `languages[]`, `proxy_tags[]`, `grouping_rules[]` (cluster/primary/
  secondary), `min_pairwise_similarity`, `split` (calibration|heldout),
  plus a header recording `method_version`, normalization/stopword versions,
  thresholds, RNG seed, ratio, inventory snapshot hash, and freeze timestamp.
  The manifest is the auditable artefact M26 requires ("group assignments are
  recorded and auditable").

### 1.5 Leakage check (must return 0) and freeze discipline

The split is accepted only if the leakage check passes with **zero**
violations:

1. **Group straddle:** no `group_id` appears in both splits (by construction;
   asserted mechanically from the manifest).
2. **Cross-split near-duplicate audit:** recompute pairwise similarity for all
   cross-split posting pairs (exact Jaccard, §1.2). The maximum cross-split
   similarity must be **< 0.80** (primary threshold) and no cross-split pair
   may satisfy the secondary rule. Equivalently: **0 groups straddle**, and
   0 cross-split pairs meet the grouping criteria. The audit also reports the
   top-10 highest cross-split similarities so near-misses are visible.
3. **Cluster intersection:** the sets of `cluster_id`s in the two splits are
   disjoint.
4. **Exact-text intersection:** the sets of `description_hash` values are
   disjoint (catches identical text that normalization might have treated
   differently).

The leakage-check result (pass/fail, max cross-split similarity, pair counts)
is stated in every V1 report (M26: "split provenance (sizes, group counts,
leakage-check result)"). After freeze, the split changes only by creating a
new split version under §2.4; group assignments are never edited in place.

---

## 2. Threshold-freeze procedure (M20 + M26 iii)

### 2.1 Gate 1 proposal format

Gate 1 proposes, for Uzair's acceptance, one table with a row per failure class
plus an overall required-skill row. Each row states:

| Column | Content |
|---|---|
| Class | boilerplate / negation / ambiguity / multilingual / overall-required |
| Precision floor | numerical, e.g. 0.90 |
| Recall floor | numerical, e.g. 0.75 |
| Class-specific metric | e.g. boilerplate FP rate per source; negation suppression accuracy; per-language recall |
| Minimum held-out support | postings (and gold skill instances) the class needs before its verdict is meaningful |
| Rationale | why this floor: user harm of a miss vs a false claim, prototype-measured difficulty (WAVE2), launch consequence |

Proposed starting values for Gate 1 discussion (**proposed — not measured,
not in force**; anchored where an anchor exists):

| Class | Precision floor | Recall floor | Class-specific metric | Rationale |
|---|---|---|---|---|
| Overall (required skills) | ≥ 0.85 | ≥ 0.75 | — | FUTURE_VERIFICATION_PLAN V1 anchor (≥300 labelled descriptions; P ≥ 0.85, R ≥ 0.75 on required skills) |
| Boilerplate | ≥ 0.90 | ≥ 0.75 | FP rate ≤ 0.10 of predicted skills on boilerplate-tagged postings, reported per source | Boilerplate FPs were the prototype's dominant measured error (Greenhouse AE → {figma, prototyping}); false skills actively misrank, so precision is the binding side |
| Negation | ≥ 0.85 | ≥ 0.75 | Negated-mention suppression accuracy ≥ 0.90 (share of gold-negated mentions correctly excluded) | A negated skill counted as required is a precision error with a specific mechanism; the suppression metric isolates it |
| Ambiguity (Go/C/R, Java≠JavaScript) | ≥ 0.90 | ≥ 0.70 | Per-token precision reported separately for `go`, `c`, `r`, `java` | Single-token skills are precision-fragile (case/context rules); recall floor is lower because conservative extraction is acceptable for these tokens |
| Multilingual | ≥ 0.80 per language | ≥ 0.60 per language | Per-language P/R; EN-parity gap (EN recall − language recall) ≤ 0.15 | ESCO's 28-language labels make non-EN extraction feasible but weaker; a language below floor ships labelled as reduced-coverage, never silently (WAVE2) |

Minimum held-out support (proposed): ≥ 30 postings and ≥ 100 gold skill
instances per class; ≥ 20 postings per language for a per-language verdict.
A class below minimum support is reported as **not measured**, never as pass.

### 2.2 Acceptance record

Calibration is blocked until Uzair accepts the Gate 1 threshold table (M20
named boundary). The acceptance is recorded as a dated entry naming: the
threshold-table version and its SHA-256, the split-manifest version it pairs
with, any amended values, and the acceptance timestamp. The record lives with
the Gate 1 architecture document and is cited by every subsequent V1 report.
Thresholds proposed but not accepted have the same status as no thresholds:
Gate 2 calibration does not start.

### 2.3 Calibration discipline

- Calibration (dictionary curation, alias additions, stoplist/section-weight
  tuning, negation-window tuning) runs **only** against the calibration
  split. The calibration loop may iterate freely there.
- The held-out split is touched **only** by the frozen harness (§5): the
  harness takes a dictionary version + extractor version, runs extraction
  over held-out postings, and emits the per-class report. Held-out postings
  and their gold labels are not browsed during calibration; harness access is
  logged (who/what ran it, dictionary version, timestamp, report hash).
- Interim held-out runs during Gate 2 are permitted only as full frozen-harness
  runs whose reports are archived unedited; cherry-picking a favourable run
  is prohibited — every held-out run is retained in the evidence pack.

### 2.4 Re-freeze rule (contamination)

If held-out results influence any subsequent change — dictionary, thresholds,
extraction rules, or split — the held-out set is **contaminated** for further
unbiased evaluation. Exactly two lawful continuations:

1. **Fresh partition:** draw a new held-out partition (new RNG seed, re-run
   §1 grouping + leakage check over the full inventory, groups re-assigned),
   re-freeze thresholds if they changed (new acceptance record), and evaluate
   on the new held-out set. The old held-out postings retire into the
   calibration pool, labelled `retired-heldout` in the manifest so their
   history stays visible.
2. **Contamination label:** if no fresh partition is drawn (e.g. inventory too
   small to re-split), every subsequent V1 number is reported as
   **calibration-contaminated** with the influencing change named. A
   contaminated number can inform engineering; it cannot pass the V1 launch
   gate.

Threshold changes after seeing held-out results always require a new
acceptance record (§2.2) in addition to one of the two continuations above.
There is no third option in which the same held-out set quietly absorbs
feedback and still certifies generalization — that is the failure M26 exists
to prevent.

---

## 3. Capped-pagination acceptance protocol (M16 + M26)

### 3.1 Definitions

For a match query (fixed skill set, pinned `dict_version` + `weights_epoch`):

- **E** = number of eligible candidates (two-key-eligible, provenance-current
  canonical jobs overlapping the query skills, per M16/M17 predicates).
- **Uncapped reference** = the identical query with no candidate cap: all E
  candidates scored and ordered by the frozen total order
  (`final_score DESC, sort_at DESC, id ASC`).
- **Capped sequence** = the complete sequence obtained by walking the
  production capped path page by page via the authenticated cursor until
  `has_next` is false. The capped sequence has length min(E, 5000) when the
  cap binds, else E.
- **`bounded: true`** must be asserted on every page iff E > 5000.

**Recall@K** = |TopK_capped ∩ TopK_uncapped| / min(K, E), for K ∈ {20, 100,
500}, where TopK_capped is the first K entries of the capped sequence and
TopK_uncapped the first K of the uncapped reference. When E < K the
denominator is E: recall is 1.0 iff the capped sequence contains every
eligible result in its first E positions (which, for a correct capped path
with E ≤ 5000, it must). **E = 0** is reported as **no-match**: it is
excluded from recall aggregates and the exclusion is counted and reported
("N queries excluded as no-match"), never silently scored as recall 1.0 by
vacuity.

### 3.2 Acceptance procedure

For each query in the frozen query set (§4), on the disposable 125K
production-shape corpus:

1. Compute the uncapped reference (single query, no cap; record E and the
   full ordered id list, or at minimum its first 5,000 ids plus E).
2. Walk the capped sequence completely via cursor pagination (page size =
   production default; record every page's ids, `bounded` flag, and cursor
   chain). A walk that errors, duplicates an unchanged job, or terminates
   early fails the test regardless of recall numbers.
3. Compare:
   - **Shape (a) — score-all-then-cap (M16 default):** the capped sequence
     must equal the first min(E, 5000) entries of the uncapped reference
     **exactly, element by element, in order** (sequence equality). Any
     deviation proves an unordered `LIMIT` or nondeterminism and fails.
     Recall@K is then 1.0 by construction; the test's job is to prove the
     construction.
   - **Shape (b) — deterministic pre-rank (only if Gate 4 EXPLAIN evidence
     justifies it, M21):** report (i) Recall@20/100/500 against the frozen
     thresholds, (ii) complete-sequence overlap
     |capped ∩ first-5000(uncapped)| / min(5000, E), and (iii) exact Top-20
     sequence equality as a reported (not necessarily passing) diagnostic.
     `bounded: true` asserted whenever E > 5000.
4. Record per query: E, capped length, Recall@20/100/500, sequence-equality
   verdict (shape a) or overlap (shape b), `bounded` correctness, walk
   anomalies. Aggregate per query class; never average away a failing class.

### 3.3 Worked examples (< K semantics)

**Example 1 — E = 0.** A rare-skill query matches no eligible job. Capped
sequence is empty; `bounded: false`. Recall@K is undefined (0/0). Report:
`no-match (excluded)`. If the query set has 50 queries of which 3 are
no-match, aggregates are computed over 47 and the report states "3 no-match
exclusions". Scoring E = 0 as recall 1.0 would inflate every aggregate and is
prohibited.

**Example 2 — E = 3, K = 20.** Only 3 eligible jobs exist. Denominator =
min(20, 3) = 3. Correct capped sequence = all 3 jobs in uncapped order ⇒
|intersection| = 3 ⇒ Recall@20 = 3/3 = **1.0**. If the capped path returned
only 2 of the 3 (a defect — with E ≤ 5000 the cap cannot bind), Recall@20 =
2/3 ≈ 0.667 and the test fails on the candidates-≤5000 rule (§4). Note the
denominator is **not** 20: Recall@20 = 3/20 = 0.15 would punish the system
for the corpus containing only 3 matches.

**Example 3 — E = 5,854, K = 500** (the investigation's measured mixed
10-skill resume candidate count @125K). Denominator = min(500, 5854) = 500.
Shape (a): capped sequence = first 5,000 of uncapped ⇒ Top-500 identical ⇒
Recall@500 = 500/500 = **1.0**, `bounded: true` (5854 > 5000). Shape (b),
hypothetical: pre-rank keeps 430 of the true Top-500 in its capped Top-500 ⇒
Recall@500 = 430/500 = **0.86** — passes the proposed ≥ 0.85 floor (§4) but
the complete-sequence overlap must also be reported; if the capped 5,000
contains only 4,600 of the uncapped first 5,000, overlap = 4600/5000 = 0.92.
Both numbers appear in the report; neither substitutes for the other.

**Example 4 — E = 31,042** (measured common-skill {1,2,3} count @125K).
Denominator for K = 20 is 20. Shape (a) must still yield exact Top-20
sequence equality and Recall@20 = 1.0 — the cap binds at 5,000, far below
the Top-20 boundary, so any Top-20 loss under shape (a) is a correctness
defect, not a recall trade-off. This is why shape (a) is the default: its
recall is 1.0 by construction and the acceptance test reduces to proving
determinism.

---

## 4. Reconciled Gate 4/5 criterion table (M26)

One criterion set governs both gates. Gate 4 proves the criteria as contract
tests against the matching API on the disposable 125K corpus; Gate 5 repeats
the identical set integrated (full system, PG16+PG17). Identical query
classes, identical definitions (§3.1), identical thresholds. A divergence
between Gate 4 and Gate 5 results on the same criterion is a **defect to
explain** (environment, data, or code difference identified and recorded),
never two acceptable answers; the Gate 5 report carries a Gate-4-vs-Gate-5
reconciliation column for every row.

| # | Criterion | Definition (single, both gates) | Threshold | Gate 4 proves | Gate 5 repeats |
|---|---|---|---|---|---|
| C1 | Recall@20 | §3.1, min(20, E) denominator | shape (a): = 1.0 exactly; shape (b): ≥ 0.95 (proposed, frozen Gate 1) | Contract: capped path returns true Top-20 | Integrated: same queries on integrated corpus |
| C2 | Recall@100 | §3.1 | shape (a): = 1.0; shape (b): ≥ 0.90 (proposed) | as C1 | as C1 |
| C3 | Recall@500 | §3.1 | shape (a): = 1.0; shape (b): ≥ 0.85 (proposed) | as C1 | as C1 |
| C4 | Complete capped sequence | §3.2 walk vs first 5,000 uncapped | shape (a): exact sequence equality; shape (b): overlap reported, floor frozen in Gate 1 if shape (b) is adopted | Walk terminates, no duplicates, order exact (a) | Same walk integrated, incl. concurrent insert/close walk (M16 matrix) |
| C5 | Sub-cap exactness | E ≤ 5000 queries | Recall = 1.0 exactly, all K, both shapes | No truncation without cause | Same |
| C6 | Bounded flag | `bounded: true` iff E > 5000 | 100% correct assertion across query set | Flag semantics | Flag semantics under integrated eligibility (M17 predicates live) |
| C7 | No-match handling | E = 0 queries | Reported no-match, excluded from aggregates, exclusion counted | Contract error/empty semantics | Same, with exclusion count reconciled |
| C8 | Determinism | 100 identical requests ⇒ identical sequences | 100/100 identical | API-level determinism | Integrated determinism incl. weights-epoch pinning |

**Query classes** (identical at both gates, frozen in Gate 1 with concrete
skill sets): common-skill (ubiquitous skills; E in the tens of thousands —
the measured {1,2,3} class), mixed 10-skill (measured E ≈ 5,854 class),
rare-skill (df < 0.1% of eligible corpus), single-skill, max-size 200-skill.
Each class contributes ≥ 5 concrete queries (proposed minimum) so a class
verdict is not a single-query anecdote; per-query E is recorded so the
< K and sub-cap cases (C5, C7) are exercised deliberately, including at
least one engineered E = 0 and one 0 < E < 20 query.

**Threshold status:** the shape-(b) floors 0.95 / 0.90 / 0.85 are the M16
proposed values, **estimated until measured**; Gate 1 freezes them before
any calibration that could tune toward them (M26). If shape (a) ships, C1–C3
thresholds are exactness assertions and the shape-(b) floors remain dormant
but recorded, so a later shape-(b) adoption cannot invent its own bar.

**Divergence handling:** any Gate 4 PASS / Gate 5 FAIL (or numeric drift
beyond recorded corpus differences) opens a defect entry: reproduce on the
Gate 4 corpus, bisect corpus-vs-code, fix, re-run **both** gates' affected
rows. Gate 5 cannot pass with an unexplained divergence open.

---

## 5. V1 harness specification (design only — Gate 2 builds it)

### 5.1 Labelling schema

One gold record per posting (held-out and calibration alike; the schema is
identical so calibration feedback uses the same label semantics):

| Field | Content |
|---|---|
| `posting_ref` | Stable reference to the captured posting (platform, tenant/board, posting id, capture artefact path + SHA-256) |
| `group_id` / `split` | From `split_manifest.json` (§1.4) |
| `language` | ISO code of the description text actually labelled (per-language variants are separate posting records sharing a group) |
| `gold_skills[]` | Adjudicated skill set: each entry `{skill_id (dictionary int32, or `unmapped:<surface>` during pre-dictionary labelling), surface_form, section (requirements/preferred/about/other), requirement_level (required/preferred/mentioned)}` |
| `negated_mentions[]` | Skill mentions the text negates ("no X required"): `{surface_form, span}` — gold-negative evidence for the negation class |
| `failure_tags[]` | Multi-label: `boilerplate`, `negation`, `ambiguity`, `multilingual` (a posting may carry several; tags mark where the class is *exercised*, assigned during labelling) |
| `ambiguity_notes[]` | For ambiguity-tagged postings: each ambiguous token occurrence with its gold reading (e.g. `go` = language vs verb; `java` vs `javascript`) |
| `labeller_ids[]`, `adjudication` | Who labelled, who adjudicated, disagreement summary (§5.2) |
| `label_version` | Schema + guidelines version; guideline changes bump the version and trigger re-adjudication of affected postings |

Labelling guidelines (Gate 2 artefact, versioned with `label_version`) define:
what counts as a skill mention (requirements/preferred sections count;
company-about/boilerplate mentions are labelled `mentioned` with
`section=about` so boilerplate precision is measurable rather than argued);
negation scope (the negating phrase and its window); ambiguity readings
(case/context rules mirrored from the extractor's design intent, decided by
human reading); multilingual handling (label in the posting's language;
unmapped surfaces recorded verbatim for dictionary curation).

### 5.2 Double-labelling and adjudication

- **Held-out postings: 100% double-labelled** by two independent labellers;
  disagreements adjudicated by a third (adjudicator sees both label sets and
  the text, not the extractor output — adjudication is blind to predictions
  so gold cannot drift toward the system under test).
- **Calibration postings:** ≥ 30% double-labelled (all failure-tagged
  calibration postings double-labelled; the remainder single-labelled with
  spot adjudication). Calibration labels guide curation; their noise floor is
  acceptable because no launch verdict rests on them.
- **Agreement reporting:** per-class Cohen's κ on skill-set membership
  (posting × candidate-skill decisions) and exact-set agreement rate are
  reported with the V1 results. κ < 0.60 on a class (proposed floor) marks
  that class's gold as unreliable: the class verdict becomes **not measured**
  until guidelines are clarified and the class re-labelled. Low agreement is
  surfaced, never averaged away.
- Adjudication decisions that clarify a guideline are appended to the
  guidelines as worked examples (version bump); previously adjudicated
  postings affected by the clarification are re-adjudicated.

### 5.3 Metric computation

For each failure class C and overall:

- **Population:** held-out postings carrying tag C (overall = all held-out
  postings). Precision/recall are computed over skill instances:
  TP = predicted skill ∈ gold `required∪preferred` set for that posting;
  FP = predicted ∉ gold; FN = gold required skill ∉ predicted.
  `mentioned`/`section=about` gold entries: predicting them counts as FP for
  the boilerplate class and is excluded from overall FN (they are not
  requirements) — the exact counting rule is frozen in the harness spec
  before first run and stated in every report.
- **Precision** = TP/(TP+FP); **recall** = TP/(TP+FN), micro-averaged over
  the class population. Macro (per-skill) averages are reported as
  supplementary diagnostics, never as the gate metric.
- **Class-specific metrics:** boilerplate FP rate = FPs whose gold section is
  `about`/boilerplate ÷ total predictions on boilerplate-tagged postings,
  also broken out per source platform; negation suppression accuracy =
  gold-negated mentions not predicted ÷ total gold-negated mentions;
  ambiguity per-token precision for `go`/`c`/`r`/`java`; multilingual
  per-language P/R + EN-parity gap.
- **Support:** every metric is printed with its support (postings, gold
  instances, predicted instances). A metric below the §2.1 minimum support is
  printed as **not measured (support n=…)**.
- **Uncertainty:** 95% Wilson intervals on per-class precision/recall
  (proposed) so a floor met by a point estimate inside noise is visible as
  such; the pass rule (point estimate vs interval bound) is frozen in
  Gate 1 with the thresholds.

### 5.4 Report format (never a single blended score)

The V1 report (one per frozen-harness run, archived unedited) contains:

1. **Header:** dictionary version, extractor version, split-manifest version
   + hash, threshold-table version + acceptance-record reference, run
   timestamp, harness version.
2. **Split provenance:** calibration/held-out group and posting counts,
   per-class/per-language held-out support, leakage-check result (§1.5),
   contamination status (§2.4: clean / fresh-partition / contaminated).
3. **Per-class table:** precision, recall, class-specific metric, support,
   interval, floor, verdict (pass / fail / not measured) — one row per
   class plus overall-required. **No blended/averaged accuracy figure
   appears anywhere as a headline**; if an overall row is shown it is the
   overall-required row computed as in §5.3, labelled as such.
4. **Error appendix:** FP/FN examples per class (posting ref, surface form,
   section) sufficient to drive curation — drawn from calibration-style
   inspection of held-out errors only through the §2.4 lens (inspecting
   held-out errors to fix them contaminates; the appendix exists for the
   launch decision and for post-gate work under a fresh partition).
5. **Agreement block:** κ per class, adjudication counts (§5.2).

### 5.5 Harness inputs/outputs (Gate 2 build contract)

- **Inputs:** labelled-set directory (gold records §5.1 + `split_manifest.json`),
  dictionary artefact (versioned), extractor entry point (pure function:
  description text + language → skill ids + spans), threshold table
  (accepted version), run configuration (split selector: calibration|heldout).
- **Outputs:** `v1_report.json` (machine-readable per-class metrics, support,
  verdicts, provenance hashes) + `v1_report.md` (the §5.4 rendering) +
  `predictions.jsonl` (per-posting predicted skills with spans, for error
  analysis) + run log (access record per §2.3). Exit status: 0 = all
  measured classes pass; 1 = a measured class fails its floor; 2 = a class
  is not measured (support/agreement) — Gate 2 CI treats 1 and 2 distinctly
  so "not measured" can never masquerade as pass.
- **Determinism:** same inputs ⇒ byte-identical `v1_report.json` (no
  timestamps inside the hashed body; run metadata in the log). The harness
  runs offline against committed artefacts only — no live requests, no
  hosted access.

---

## 6. What this design does not do

No calibration, labelling, dictionary work, or harness implementation is
performed or authorized by this document; those are Gate 2 activities gated
on Gate 0 completion, Gate 1 freeze, and Uzair's threshold acceptance (§2.2).
The inventory in `INVENTORY.md` shows the currently available real-text
material is far below V1 needs; §2.1 minimum-support rules convert that
shortfall into explicit Gate 2 capture requirements rather than silent
threshold relaxation.
