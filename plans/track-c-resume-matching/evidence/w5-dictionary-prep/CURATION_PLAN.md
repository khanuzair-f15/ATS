# Dictionary Curation Plan — Waves, Aliases, QA, Segregation (W5)

**Prompt:** JI-PROMPT-2026-12-08-05 · **Requirements:** R2 (waves), M4 (dictionary),
M19/M25 (convergence cost), M26 (validation integrity), R1 (labelled set first),
D-3 + §6(c)/(d) (segregation)
**Status:** DRAFT for Gate 1 freeze. No dictionary data downloaded; all counts and
effort figures are **estimated** with basis stated, to be replaced by Gate 2
download counts and a timed curation pilot.

---

## 1. Principles

1. **Curation is driven by measured failure classes, not intuition** (R1): the W2
   labelled set (real Greenhouse/Ashby captures + discovery samples incl.
   Personio multilingual boards) is built before wave-1 curation freezes, and
   wave-1 inclusion follows corpus frequency on the **calibration split only**
   (M26 — held-out data never drives curation).
2. **IDs are forever** (M4): curation never edits an issued ID's meaning. A wrong
   merge is fixed by retiring and issuing new IDs in the next `dict_version`,
   with `merged_into_skill_id` lineage recorded.
3. **Segregation before inclusion** (§5): classification of transversal/ISCO
   derivation runs at ingest, before any inclusion decision.
4. **Aliases are real work** (M4): surface-form curation, ambiguity handling and
   QA are budgeted explicitly (§3, §6), not treated as a copy step.
5. **Every wave is a `dict_version` bump** with release notes (LICENCE_ARTEFACTS.md
   §4) and a stated M19 convergence cost (§4).

## 2. Wave definitions

### 2.1 Wave 1 — `dict_version` 1: technology + common cross-domain (R2)

**Inclusion criteria (all must hold for a skill to enter wave 1):**

- **O*NET technology track:** the concept is a distinct technology in the
  downloadable O*NET Database Technology Skills file at the pinned version
  (31.0 expected), after deduplication and normalization. Generic category
  entries that name no matchable skill (e.g. office-equipment classes) are
  excluded in review with a recorded decision; named tools, languages,
  platforms, frameworks and products are included.
- **ESCO technology track:** the concept is in the ESCO Skills & Competences
  pillar under the ICT/technology branches of the skill hierarchy (exact branch
  identifiers recorded at ingest), is not segregation-flagged (§5), and meets
  the frequency criterion below **or** is the ESCO counterpart of an included
  O*NET technology (cross-source merge candidate).
- **Cross-domain track:** the concept is in the ESCO skills pillar **outside**
  the transversal hierarchy, is not segregation-flagged, and meets the
  frequency criterion. (Generic soft skills concentrated in the transversal
  hierarchy are excluded by D-3(c); see §2.3 for the compliant route and the
  labelled coverage gap.)
- **Frequency criterion (draft, frozen at Gate 1 with W2):** the concept's
  surface forms appear in at least <threshold> of calibration-split postings, or
  rank in the top <N> candidate concepts by calibration-split frequency. The
  threshold is set at Gate 1 once the labelled set exists; the method (frequency
  on calibration data only) is frozen here.

**Expected size (estimated):** 4,000–7,000 skills. Basis: ESCO has 13,939 skills
in total (prompt §2.1); the technology branches plus frequency-qualified
cross-domain concepts are a minority subset. O*NET distinct technologies are
counted exactly at Gate 2 download (planning envelope 1,500–4,000 distinct
technologies after dedup, **estimated** — the Technology Skills file lists
per-occupation technology examples, so the distinct count is a download-time
measurement, not asserted here). Cross-source merges (same technology in both
sources) reduce the union. The Gate 2 build records the realized counts per
track; wave-1 scope is re-confirmed against them before IDs are issued.

### 2.2 Later waves

- **Wave 2 (`dict_version` 2):** ESCO skills-pillar branches for the job families
  the corpus actually contains beyond technology (by calibration-split frequency
  per branch — e.g. healthcare, finance, sales, operations as corpus dictates),
  plus alias deepening from calibration-split false-negative mining (§3.4).
- **Wave 3+:** remaining ESCO skills-pillar coverage (13,939 minus
  segregation-excluded concepts), multilingual aliases for non-English boards
  (Personio samples in the labelled set size this), and long-tail technologies
  from corpus mining. Each wave re-runs segregation verification (§5) and the
  M19 convergence costing (§4).
- Wave boundaries are Gate 1 decisions informed by W2 corpus composition; a wave
  is never expanded mid-build — additions wait for the next `dict_version`.

### 2.3 The transversal soft-skill gap and JobIndex-coined skills

D-3(c) excludes the ESCO transversal hierarchy (CC BY-SA). Much generic
soft-skill vocabulary ("communication", "teamwork", "problem solving") sits in
that hierarchy, so wave 1 will under-cover soft skills from ESCO. Two compliant
options, Gate 1 decision:

- **(a) Accept the gap** in wave 1: soft-skill matching coverage is labelled
  limited; technology + non-transversal cross-domain skills carry wave 1.
- **(b) Coin JobIndex-original entries** for a small, frequency-justified set of
  generic skills: JobIndex-written labels only, no upstream text, definitions or
  card content copied; mapping rows carry `source='jobindex'`,
  `licence='JobIndex-original'`, `modification_type='coined'`, with a decision
  note recording independent coinage. Generic single-word skill names are not
  taken from the Bertelsmann cards; curation records the corpus-frequency basis
  for each coined entry.

Draft recommendation: (b) for a deliberately small set justified by
calibration-split frequency, because soft-skill absence would otherwise be the
dominant false-negative class for non-technical postings; the set size and list
are Gate 1/Gate 2 curation outputs, not pre-decided here. Either way, no
transversal concept, label text or hierarchy structure is copied.

## 3. Alias curation method

### 3.1 Surface-form generation

Candidate aliases are generated, then reviewed (§3.4):

1. **Upstream forms:** ESCO preferred + alternative labels (English at wave 1);
   O*NET technology names as listed.
2. **Punctuation/spacing variants:** hyphen/space/joined forms
   (`front-end` / `front end` / `frontend`), dot forms (`node.js` / `nodejs` /
   `node`), symbol forms (`c++`, `c#`, `.net` / `dotnet` / `dot net`).
3. **Abbreviation pairs:** both directions curated (`javascript` ↔ `js`,
   `kubernetes` ↔ `k8s`, `postgresql` ↔ `postgres`); an abbreviation is admitted
   only if it is unambiguous in job-posting context or is `context_required`
   (§3.2). Ambiguous initialisms (`ml`, `ai`, `it`, `us`, `hr` in non-HR senses)
   default to `context_required` or exclusion.
4. **Version-suffixed forms:** numeric version tokens map to the base skill where
   version does not change skill identity (`python 3` → Python, `java 17` →
   Java, `c++17` → C++, `sql server 2019` → SQL Server). The version-strip rule
   list is explicit per skill family in the build artefact; blanket stripping is
   forbidden (e.g. `windows 11` is not stripped to a generic skill unless such a
   skill exists and curation approves).
5. **Inflections and spelling variants:** plurals where natural (`api`/`apis`),
   US/UK spellings for cross-domain skills (`optimisation`/`optimization`).
6. **Legacy names:** renamed products (`google cloud platform` / `gcp`,
   `microsoft azure` / `azure`).

Case variants are **not** separate alias rows — normalization case-folds
(SCHEMA_DRAFT.md §5), except `exact_case_sensitive` forms (§3.2).

### 3.2 Ambiguity stoplists and context-required forms

A surface form that is also an ordinary word, a different skill, or a different
entity is either **stoplisted** (no alias row; recorded in the build artefact's
stoplist with reason) or admitted as **`context_required`** with a
`context_rule_ref` the extractor implements. Draft dispositions for the measured
failure classes (prompt §1) plus the extended watchlist — final dispositions are
Gate 2 curation outputs validated on the calibration split:

| Form | Risk | Draft disposition |
|---|---|---|
| `go` | verb/noun; lowercase `go` is never the language | `golang` → token; `Go` → `exact_case_sensitive` + context (programming-language neighbours); bare lowercase `go` stoplisted |
| `c` | single letter | bare `c` stoplisted; `c programming`, `c language`, `c/c++` → ngram/context |
| `r` | single letter | bare `r` stoplisted; `r programming`, `rstudio`, `r studio` → token/ngram; statistical-context rule for `R` |
| `java` vs `javascript` | substring confusion | token-boundary exact only; `javascript` never yields Java; `js` → JavaScript (context-checked); `java script` (spaced) → JavaScript ngram |
| `rust`, `swift`, `dart`, `ruby`, `python` | ordinary words / other senses | `context_required` (tech-neighbour rule); `python` lower risk in posting context, still calibration-validated |
| `excel`, `word`, `access`, `outlook`, `teams`, `slack`, `notion` | verbs/generic nouns vs products | `context_required` (product-context rule: neighbouring office/product tokens, capitalisation in original text) |
| `spring`, `spark`, `kafka`, `angular`, `react`, `node`, `shell`, `bash` | seasons/verbs/nouns vs frameworks | `context_required`; qualified forms (`spring boot`, `apache spark`, `react.js`) → token |
| `ai`, `ml`, `it`, `us`, `pm` | initialism collisions | `context_required` or stoplisted per calibration evidence; spelled-out forms → token |
| `c++`, `c#`, `.net` | punctuation-bearing tokens | token under the frozen punctuation table; `c sharp`, `dot net` → ngram variants |

**Context-rule semantics handed to the extractor design (contract, not
implementation):** a `context_required` alias emits its skill only when at least
one frozen context condition holds in the same posting segment — (i) a
programming/technology neighbour token from the rule's neighbour list within a
bounded window, (ii) co-occurrence with an unambiguous technology skill in the
same segment, or (iii) original-text capitalisation matching the rule
(`exact_case_sensitive`). The extractor workstream owns rule implementation and
unit tests per failure class (M19/Gate 2); W5 owns the form dispositions and
neighbour lists as dictionary-build data. Neighbour lists are curated per rule
and versioned with the dictionary.

### 3.3 Boilerplate and negation — extractor handoffs

Dictionary-side inputs W5 supplies; behaviour owned by the extractor design:

- **Boilerplate:** W5 supplies a boilerplate phrase stoplist seed (EEO/equal
  opportunity statements, benefits and legal boilerplate, "about us" company
  text patterns) as build data. Section segmentation (which posting regions are
  skill-bearing) is extractor design. Dictionary-side rule: no alias is admitted
  whose only evidence is boilerplate text; calibration false positives from
  boilerplate route to the stoplist or to `context_required`, never to silent
  acceptance.
- **Negation:** W5 supplies the negation cue list as build data (`no experience
  with`, `not required`, `without`, `no prior`, `not a requirement`, …).
  Contract handed to the extractor: a skill mention inside a negation scope does
  not emit evidence. Scope rules (window, clause boundaries) are extractor
  design, unit-tested against the negation failure class.
- **Desired vs required:** Phase 0 evidence is binary (mentioned = evidenced);
  "nice to have" mentions emit. Whether requirement strength is ever modelled
  is a Gate 1 open item; the dictionary takes no position beyond recording the
  decision.

### 3.4 Curation QA and the V1 feedback loop (M26-safe)

- **Double review:** 100% double review (two independent reviewers, adjudication
  on disagreement) for: all `context_required` / `exact_case_sensitive` aliases,
  all merges/splits, all coined entries, all stoplist admissions. Routine
  verbatim/token aliases: random sample ≥10% (minimum 200 per wave)
  double-reviewed; disagreement rate reported in the build manifest; a sample
  disagreement rate above the Gate-1-frozen threshold (draft proposal: 2%)
  escalates the whole class to 100% review.
- **Automated pre-curation:** deduplication, cross-source candidate matching,
  variant generation (§3.1) and frequency scoring are automated; human review
  concentrates on exceptions (merges, ambiguities, generic-category exclusions,
  cross-domain judgements). Auto-generated aliases stay
  `review_status='auto_generated_pending'` until reviewed; a dictionary version
  cannot activate with pending-review aliases in included skills (build gate).
- **V1 feedback loop:** W2 harness results **on the calibration split** generate
  curation tickets by failure class — boilerplate false positive → stoplist /
  context rule; negation miss → cue-list or extractor-scope ticket (extractor
  workstream); ambiguity error → disposition change (§3.2); false negative →
  alias addition candidate. Each accepted fix lands in the next `dict_version`
  (patch bumps permitted pre-launch; post-launch cadence frozen at Gate 1).
  Held-out results are never curated against directly (M26): held-out failure
  classes may motivate a *class-level* investigation on calibration data, and
  any dictionary change after seeing held-out results follows the M26 re-freeze
  rule.

## 4. `dict_version` bumps and M19 convergence cost

Each wave (and each accepted calibration fix batch) bumps `dict_version`. Under
M19, a bump marks every occurrence `outdated`; re-extraction rides normal
full-diff refresh (no platform offers updated-since — prompt §2.1):

- **Listing-description platforms (9 of 11):** re-extraction costs CPU only —
  corpus postings × 4.81 ms/job (measured, prompt §2.1) spread over normal
  syncs; the skip rule (`success` + matching `(description_hash,
  dict_version)`) bounds repeat cost to one re-extraction per posting per bump.
  5 unchanged refreshes after convergence ⇒ 0 re-extractions (M19 proof).
- **Detail platforms (Breezy HR, SmartRecruiters):** re-extraction needs detail
  fetches bounded by the shared 20/run maximum (D-5) and Track B's
  deadline-derived effective budget. Convergence bound stated in M25 terms:
  `runs ≥ backlog / effective_skill_slots_per_run`, with effective slots after
  shared pay-enrichment contention, failure retries and fairness recorded.
  The 500-postings-by-run-25 figure is the **controlled best case** (all 20
  slots available to skills, no failures) and is labelled as such wherever
  cited; production-shaped bounds come from the M25 model (W3).
- **Mixed versions are normal:** during convergence, jobs carry different
  `skill_dict_version` values; matching sessions pin one version (M16) and
  older-version jobs are excluded until re-extracted and labelled outdated —
  never served with fabricated skills (M10/RM-18).
- **Bump cadence:** pre-launch, bumps are cheap (small corpus, D-8 sequencing
  puts extraction before activation, so wave-1 convergence rides initial full
  extraction at zero marginal syncs). Post-launch cadence is a Gate 1 decision
  weighing fix latency against convergence churn (GIN rewrite growth per bump
  is measured under M18; REINDEX posture applies).

## 5. Segregation handling specification

Applies at every seed ingest (wave 1 and any future upstream refresh):

1. **Ingest scope:** ESCO Skills & Competences pillar download only. The
   occupation pillar is not ingested (no occupation concepts, hence no ISCO-08
   occupation codes/titles enter the pipeline at all). O*NET: downloadable
   Technology Skills file only.
2. **Transversal classification:** each ESCO skill concept's hierarchy position
   is recorded (`upstream_hierarchy_path`). A concept is classified
   `transversal_cc_by_sa` if any broader-concept path from it reaches the
   transversal skills hierarchy (concept-scheme/branch identifiers recorded at
   ingest from the v1.2.1 download). Classification is conservative: a concept
   reachable through both transversal and non-transversal paths is flagged.
   Flagged concepts get mapping rows with `licence='CC-BY-SA-4.0'`,
   `include_in_seed=false`, `skill_id=null` — audit rows, never skills.
3. **ISCO-derived classification:** skills-pillar concepts whose label or
   derivation evidence ties them to ISCO-08 titles are flagged
   `isco08_derived` and excluded the same way. No ISCO code or title text is
   stored (SCHEMA_DRAFT.md §4 has no ISCO column); the hierarchy path and
   decision note are the evidence. Detection method: hierarchy/metadata review
   at ingest plus manual review of occupation-like skill labels; the method and
   its limits are recorded in the build manifest.
4. **Schema enforcement:** CHECK constraints make a flagged or CC BY-SA row
   structurally unable to be included or to hold a skill ID
   (SCHEMA_DRAFT.md §4). Curation cannot override segregation; only a named
   amendment + constraint change can.
5. **Verification (build gate):** queries Q1–Q6 (SCHEMA_DRAFT.md §7) run on the
   built dictionary before activation. **Wave-1 zero-share-alike proof:** Q1
   counts skills visible in `dict_version` 1 whose provenance includes any
   CC BY-SA or segregation-flagged row — required result **0**; Q2 proves every
   visible skill traces to CC BY 4.0 / JobIndex-original provenance only; Q4
   proves the transversal classification actually ran (excluded-row count > 0,
   recorded in the manifest). Results are published in the release notes
   (LICENCE_ARTEFACTS.md §4).
6. **Refresh rule:** any future ESCO/O*NET version refresh re-runs steps 1–5 in
   full; a concept clean in v1.2.1 that becomes transversal-derived in a later
   ESCO release is flagged at that ingest and its skill retired in the next
   `dict_version` (ID never reused).

## 6. Effort estimation method

All figures **estimated**; the method replaces them with pilot measurements
before wave-1 commitment.

**Method:**

1. **Timed pilot (Gate 2, first task):** curate the first 200 skills end-to-end
   (seed review, alias generation + review, ambiguity dispositions, double
   review) with time recorded per activity class. Pilot rates replace the
   planning rates below; wave-1 effort is re-estimated and reported before the
   full wave proceeds.
2. **Effort model:** `effort = S×r_seed + A×r_alias + X×r_context + M×r_merge +
   QA_sample`, where S = skills, A = aliases reviewed, X = context-rule forms,
   M = merge/split decisions, QA_sample = double-review load from §3.4.
3. **Planning rates (estimated, pilot-calibrated later):** seed review
   1–2 min/skill for exception-flagged skills (auto-accepted verbatim
   single-source skills are sample-QA'd, not individually reviewed); alias
   review 0.5–1 min/alias; context-rule disposition 5–10 min/form; merge/split
   decision 3–5 min.

**Wave-1 planning estimate (estimated):** with S ≈ 4,000–7,000, A ≈ 10,000–30,000
generated aliases of which exception/sample review covers roughly a third, and
X ≈ 100–300 context forms, human review load is **40–80 hours** plus build/QA
overhead. Basis: automated pre-curation (§3.4) absorbs verbatim accepts;
review concentrates on exceptions. If the pilot shows materially higher
exception rates, the estimate is revised upward and wave-1 scope (frequency
threshold) is the lever — scope shrinks before QA does.

**Per-wave marginal cost (estimated):** wave 2+ reuses the pipeline; marginal
effort ≈ new skills × pilot rates + alias deepening from calibration mining.
Convergence cost per bump is accounted separately in §4 (runtime/upstream cost,
not curation effort).

## 7. Open items for Gate 1

1. Wave-1 frequency threshold value and form (share-of-postings vs top-N),
   frozen with W2 once the labelled set exists.
2. Coined cross-domain skills: accept option (a) gap or (b) coined set (§2.3);
   if (b), size cap and coinage record format.
3. Double-review sample threshold escalation value (draft: 2% disagreement).
4. Context-rule neighbour lists and window sizes — frozen with the extractor
   workstream; W5 supplies dispositions, extractor owns semantics.
5. Desired-vs-required mention semantics (§3.3) — binary Phase 0 draft.
6. Post-launch `dict_version` bump cadence and patch-bump policy.
7. Multilingual alias scope for wave 1 (draft: English only; multilingual
   failure class measured by V1, addressed in wave 3 unless calibration data
   shows wave-1 impact).
8. Stoplist ownership: build-artefact file format and review route for
   stoplist additions from calibration feedback.
