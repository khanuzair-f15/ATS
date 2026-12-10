# W2 — V1 Labelled-Set Inventory: Existing Captures Usable Without New Live Requests

**Track:** C (JI-PROMPT-2026-12-08-05) · **Workstream:** W2 (M26 + V1 inventory)
**Method:** plain-text inventory only (directory listings, file reads, JSON/XML
parsing of committed artefacts). No live requests, no repo code execution, no
git/package commands. Every count cites its file path. Counts are labelled
**measured-from-inventory** (counted in the artefacts) or **estimated**.
**Requirement context:** V1 needs a labelled corpus with per-class
precision/recall (M7/M20/M26); the investigation's V1 anchor is **≥ 300 real
descriptions hand-labelled** (`FUTURE_VERIFICATION_PLAN.md` V1). R1 directs
building the set from real captures first: Greenhouse + Ashby live captures,
discovery samples, Personio multilingual boards.

**Headline finding (measured-from-inventory):** the committed S7 connector
fixtures — the largest capture-derived corpus — carry **synthetic description
text** (sanitization replaced employer-authored copy in every platform's
fixtures). They are structurally faithful but contain **zero labellable real
skill text**. The only real description text available without new live
requests is the discovery-sample material: **23 unique descriptions** run
through the prototype (21 truncated at ~378 chars, 2 full-length), plus
truncated per-platform samples across 78 platforms. Existing material is
therefore **one to two orders of magnitude below** V1 needs, and three of the
four failure classes (negation, ambiguity, multilingual at labelling depth)
have near-zero usable coverage. §4 states the resulting Gate 2 capture
requirements. This is a material-shortage blocker for Gate 2 labelling, not
for Gate 1 design.

---

## 1. Source A — S7 connector fixtures (capture-derived, synthetic text)

Location: `~/workspace/jobindex-q22/repo-integration/tests/fixtures/<platform>/`
(11 implemented platforms: greenhouse verified; ashby, breezyhr, leverco,
manatal, personio, pinpoint, recruitee, smartrecruiters, workable
live-verified; comeet doc-derived, live-blocked — Phase H report,
`phase-h-2026-12-07/PHASE_H_EXECUTION_REPORT.md`).

Posting counts below are **measured-from-inventory** (parsed from the
committed fixture files). Description-text status is from each platform's
fixture README (cited per row).

| Platform | Fixture postings (measured) | Capture basis | Description text | Labellable for V1? |
|---|---:|---|---|---|
| Greenhouse | **151** (figma_list 140 + boulevard_list 11) | Public GETs 2026-11-28, `content=true`; raw SHA-256 in manifest | **Synthetic** — "Original employer-authored descriptions replaced with synthetic entity-encoded paragraphs"; titles/locations/departments also synthetic; raw captures private, not committed | **No** — structure/byte-lengths only |
| Ashby | **4** (3 listed) | Job 1 live-captured 2026-12-07 (board had 72 postings, 3,035,977 B); jobs 2–4 doc-derived | **Synthetic** — `descriptionHtml`/`descriptionPlain` replaced; raw capture not committed | **No** |
| Lever | **3** | Live-captured 2026-12-07 (leverdemo, 10 postings at capture), reduced to 3 | **Synthetic** — descriptions + list headings replaced | **No** |
| Personio | **4** (board.xml 3 + board-en.xml 1) | Live captures 2026-12-07: pro4all 5 positions (Dutch default, EN variant 20 sections), ottonova 10 positions (full German; EN variant 6 sections), fact-finder empty | **Synthetic HTML** bodies; tenant renamed, ids renumbered; raw captures not committed | **No** — but see §2.3: the *discovery* Personio sample retains real German text |
| Recruitee | **4** (vandebron 2 + helloprint 2) | Sanitized live captures | Sanitized; emails in descriptions replaced (README does not state full body replacement) | **Partial/uncertain** — treat as not labellable until Gate 2 verifies body fidelity per posting |
| Workable | **3+** (huggingface 3) | Sanitized derivatives of live captures | **Synthetic** — employer/job description text replaced | **No** |
| Manatal | small (page1/page2/detail) | Sanitized trimmed derivatives of a live read | **Sanitized short text** replacing descriptions | **No** |
| SmartRecruiters | small (page1/page2/detail) | Live-captured 2026-12-07, sanitized | **Synthetic** detail job-ad text | **No** |
| Breezy HR | synthetic tenants (atlas/beacon) | Live-observed shape | **All values synthetic**; no employer copy retained | **No** |
| Pinpoint | workwithus capture (2 postings at discovery) | Capture-derived | Capture-derived envelope (verify body fidelity in Gate 2) | **Uncertain** — count as 0 until verified |
| Comeet | doc-derived | **Not captured** (no publisher token) | Doc-derived shapes only | **No** |

Fixture file inventory (measured-from-inventory, files per platform dir):
ashby 4, breezyhr 8, comeet 4, greenhouse 9, leverco 4, manatal 6, personio 6,
pinpoint 4, recruitee 4, smartrecruiters 6, workable 5 (60 files total under
`tests/fixtures/`). Greenhouse fixture paths:
`tests/fixtures/greenhouse/figma_list/response.json` (1,375,507 B, 140 jobs),
`tests/fixtures/greenhouse/boulevard_list/response.json` (123,551 B, 11 jobs),
provenance in `tests/fixtures/greenhouse/README.md`. Personio:
`tests/fixtures/personio/board.xml` (3 positions), `board-en.xml`
(1 position), provenance (pro4all/ottonova/fact-finder captures) in
`tests/fixtures/personio/README.md`. Ashby: `tests/fixtures/ashby/board.json`
(4 jobs), provenance in `tests/fixtures/ashby/README.md`.

**Consequence:** R1's "label Greenhouse + Ashby live captures" cannot be
executed against the committed fixtures — the live captures' real text was
deliberately not committed (publication restrictions recorded in the
Greenhouse fixture README: "No redistribution grant was identified"). The
raw captures remain private/uncommitted; whether any private raw capture is
retained outside the repo and usable for internal labelling is **not
measured** by this inventory and is a Gate 2 question for the coordinator
(see §5, blocker B1). The hosted corpus (152 jobs, 3 sources, extraction
off — Phase H report) holds no retained descriptions (descriptions are
transient since migration 0016) and contributes **0** labellable postings.

## 2. Source B — Discovery samples (78 platforms, real but truncated)

Location: `~/workspace/jobindex-q22/integration/evidence/platform-api-discovery-2026-12-07/samples/<key>/`
— **78 platform directories, 444 files total** (measured-from-inventory),
each typically `robots.txt` + `listing_sample.*` + optional `detail_sample.*`
+ `verification_log.md`. Samples are "sanitized, ~4 KB truncated"
(`samples/README.md`): listing/detail bodies are cut to bounded excerpts, so
most postings appear as fragments, not full descriptions.

### 2.1 The 23-description prototype set (the only extracted real-text corpus)

`track-d/resume-matching/experiments/extraction_samples_results.json`
(measured-from-inventory): **23 unique descriptions** with prototype
extractions, collected from discovery-sample JSON by
`experiments/extract_samples.py` (descriptions > 200 chars, de-duplicated on
first 200 chars). Composition by platform: leverco 11, manatal 3, ashby 2,
breezyhr 1, greenhouse 1, icims 1, pinpoint 1, recruitee 1, workable 1,
workday 1 (10 platforms). Text lengths: **21 truncated at raw_len 338–379**
(the ~378-char sample truncation), **2 full-length**: iCIMS educator
(raw_len 4,137; prototype skills {cpr, organization}) and Workday NVIDIA
(raw_len 3,779; {account management, bachelor's degree, communication,
driving, leadership, sales}). Mean prototype skills over the 23: 1.04
(WAVE1_REPORT.md — truncation-dominated floor, not a distribution).

These 23 are real employer text and are directly labellable, but 21/23 are
fragments: gold skill sets labelled on a 378-char prefix systematically
understate recall denominators (skills later in the full text are invisible
to both labeller and extractor). Usable as calibration seed and failure-class
exemplars; **not** usable as held-out V1 material at face value (see §4).

The companion `extraction_prototype_results.json` (151 synthetic "Sample
role" texts, all zero-skill) is a speed/storage probe over synthetic text —
**0 labellable postings**.

### 2.2 Per-platform discovery samples beyond the 23

All 78 platforms have bounded samples; verification logs record board sizes
at capture time (measured-from-inventory excerpts): greenhouse figma
**132 jobs** (1,542,241 B listing response), ashby **72 jobs**
(3,035,977 B), breezyhr reiss **224 positions**, manatal **32 / 766**
(two boards), personio ottonova **10 positions** (×2 language variants),
workable huggingface **9 jobs**, smartrecruiters **totalFound=2**,
deel **170**, eightfoldai **336 / 2,023**, paylocity **120**, rippling
**421**, trakstar **365**, adp **36**, bamboohr **9**, ultipro **16**,
zohorecruit **52** (paths: `samples/<key>/verification_log.md`). These
counts describe the live boards at capture time, **not** retained text: the
committed sample files are ~2–10 KB excerpts (e.g. greenhouse
`listing_sample.json` 3,554 B; ashby `listing_sample.json` 10,064 B;
personio `listing_sample.xml` 3,550 B). Labellable full descriptions
recoverable from the committed excerpts: **estimated** low tens across all
78 platforms (mostly detail samples), each requiring per-file fidelity
checks in Gate 2. The 23-set in §2.1 already harvested the JSON-embedded
descriptions > 200 chars; HTML/XML detail samples (e.g. icims, workday,
personio) are the remaining pool.

Platform coverage of discovery: 78 platforms (58 ATS + 20 boards;
`INVENTORY_RECONCILIATION.md`), with per-platform research docs
(`platforms/<key>.md`, 79 files incl. README) and connector specs
(`specs/<key>.md`). Description availability per platform is catalogued in
`PLATFORM_SKILL_AVAILABILITY_MATRIX.csv`: 9 of 11 implemented platforms carry
descriptions in the listing; breezyhr + smartrecruiters need per-job detail.

### 2.3 Personio multilingual material

The strongest multilingual evidence in the inventory:

- Discovery sample `samples/personio/listing_sample.xml` retains **real
  German text** (ottonova, München/Köln; sections DEIN TEAM / DEIN
  WIRKUNGSBEREICH / DEIN PROFIL …) — truncated excerpt of a 274,275 B feed
  with **10 positions** (verification log). The `?language=en` variant
  (34,149 B, same 10 ids, sparser English descriptions) is documented in
  `platforms/personio.md` but its full text is **not** in the committed
  sample excerpt.
- Fixture provenance (`tests/fixtures/personio/README.md`) records three
  live boards captured 2026-12-07: **ottonova** (10 positions, full German;
  EN variant 6 sections), **pro4all** (5 positions, Dutch default with empty
  descriptions; EN variant 20 sections), **fact-finder** (empty). Raw
  captures not committed; committed fixtures synthetic (§1).
- Languages evidenced: **German** (ottonova, real text in discovery sample),
  **Dutch** (pro4all, provenance only — no retained Dutch text),
  **English** (EN variants, provenance + sparse sample presence).

Net labellable multilingual material without new requests: **1 truncated
German posting** (discovery excerpt) plus whatever Gate 2 can recover from
the excerpt file — **measured-from-inventory: effectively 1 posting,
1 language (DE)**. The Ashby sample includes one French-speaking-role posting
("Mid Market Account Executive - EMEA (French Speaking)") whose text is
English — role language ≠ description language; it does not count as
French-language material.

## 3. Failure-class mapping of available material

Prototype-measured failure classes (WAVE2_REPORT.md WS-RM-04) mapped against
what the inventory actually contains. Class-presence probes below are
text searches over the 263 discovery-sample content files
(measured-from-inventory, method stated so Gate 2 can reproduce):

| Failure class | Available material (measured) | Verdict |
|---|---|---|
| **Boilerplate** | Direct exemplars in the 23-set: greenhouse Account Executive → prototype {figma, prototyping} (employer/product text, not requirements); pinpoint PMM → {recruiting} ("we are recruiting…"). Lever list-section fragments (11 leverco items incl. "What We Value"/"What We Require") exercise section structure. | **Seed only.** 2–3 exemplars; per-source boilerplate rates (V2 hypothesis: skill in >60% of a source's jobs) need multi-posting boards with real text — the 140-posting Figma board exists only as synthetic text. **Insufficient for V1.** |
| **Negation** | WAVE2 records negation windows ("no experience required" adjacent to skill mentions) as measured in samples. Inventory probe: negation pattern `(no/not/without) … (required/necessary/experience/needed)` matches in **1 of 263** sample files (`icims/detail_jsonld.json`). The 23-set contains no confirmed negation exemplar with a gold-negated skill. | **Insufficient.** ~1 candidate file; V1 needs ≥30 held-out negation-tagged postings (VALIDATION_DESIGN §2.1). |
| **Ambiguity — Go/C/R** | Probe: Golang/Go-language contexts **0 files**; `C++` **0**; `C#` **0**; R-language contexts **0** across discovery samples. The prototype handled Go/C/R via case-sensitive patterns (WAVE2), but no retained real text exercises them. | **Absent.** Zero usable postings. Gate 2 must capture engineering-heavy boards. |
| **Ambiguity — Java ≠ JavaScript** | Probe: `JavaScript` in **12 files**; standalone `Java` (not JavaScript) in **1 file** (`freshteam/detail_jsonld_sample.json`). No posting pair exercising the boundary contrast in one text. | **Insufficient.** JavaScript mentions exist; Java-vs-JavaScript discrimination is essentially untested by retained material. |
| **Multilingual** | DE: 1 truncated real posting (Personio/ottonova). NL: provenance only (pro4all). FR: 0 description texts (1 French-speaking role, English text). German-marker probe: 4 files (personio, joincom ×2, recooty). | **Insufficient.** 1 language, 1 posting vs ≥20 postings/language minimum. |
| **General (overall required skills)** | 23 descriptions (2 full-length) + low-tens estimated detail-sample fragments across 78 platforms. | **Insufficient.** V1 anchor is ≥300 labelled descriptions; inventory offers ~25 usable, 90% truncated. |

Platform coverage of labellable material: the 23-set spans 10 platforms
(leverco-heavy); detail-sample fragments span more, but no platform —
including greenhouse and ashby, R1's named starting points — has a retained
real-text board of labelling depth. Languages: English dominates; German 1
posting; all other languages 0 retained postings.

## 4. Gap analysis → Gate 2 capture requirements (stated, not executed)

Gate 2 labelling is blocked until captures satisfying these requirements
exist. Requirements are sized from VALIDATION_DESIGN §1.4/§2.1 (60/40
group split; ≥30 held-out postings + ≥100 gold instances per class; ≥20
held-out postings per language) and the ≥300-description V1 anchor:

- **R-G2-1 (volume):** ≥ 300 full (untruncated) real descriptions retained
  for labelling, yielding ≥ 120 held-out postings after the 60/40 group
  split. Full text is mandatory: 378-char fragments cannot carry gold
  recall denominators.
- **R-G2-2 (boilerplate):** ≥ 3 boards with ≥ 20 postings each from single
  employers (to measure per-source boilerplate frequency, V2), including at
  least one Greenhouse and one Ashby board captured in full (the R1 starting
  points), retained under a labelling-use retention basis recorded per
  M23's permission matrix (collect/derive/retain vs publish/use).
- **R-G2-3 (negation):** ≥ 75 negation-tagged postings in the full set
  (≥ 30 held-out), sourced by targeting boards/roles with "no experience
  required"-style phrasing; capture-time proxy screening (negation-marker
  regex) to confirm yield before labelling.
- **R-G2-4 (ambiguity):** ≥ 75 ambiguity-tagged postings (≥ 30 held-out)
  covering Go, C, C++, C#, R, Java, and JavaScript in real contexts,
  including postings where Java and JavaScript co-occur and where `go`/`c`/
  `r` appear as non-skills (verbs, grades, single letters) for precision
  measurement. Engineering-heavy boards (Ashby/Greenhouse/Lever tech
  tenants) are the natural source.
- **R-G2-5 (multilingual):** ≥ 50 postings per language (≥ 20 held-out) for
  at least German and Dutch via Personio boards with per-language variants
  captured as separate records (ottonova-class DE boards; pro4all-class NL
  boards), plus French if a Personio/WeRecruit-class source is captured.
  Each language variant of the same posting id stays in one split group
  (VALIDATION_DESIGN §1.1).
- **R-G2-6 (platform spread):** captures span ≥ 6 platforms including at
  least one detail-required platform (Breezy HR or SmartRecruiters) so
  section-structure differences (JSON-LD detail vs listing sections) are
  represented; no platform contributes > 40% of held-out postings.
- **R-G2-7 (near-duplicate yield):** capture deliberately includes reposts/
  cross-posted jobs (same role on ≥ 2 platforms, template variants) so the
  §1.2 grouping and leakage check are exercised on real duplicates, not
  only singletons — target ≥ 15 multi-posting groups.
- **R-G2-8 (retention basis):** every capture records its M23 permission
  basis (collect/derive/retain) at capture time; captures whose basis does
  not permit retention for labelling are excluded. Capture mechanics
  (robots/ToS posture, rate limits) follow Track F publication-review
  evidence; this inventory authorizes no capture by itself.

Estimated capture effort (**estimated**): 8–12 board captures across
6+ platforms, ~400–500 postings retained to yield 300+ labellable after
grouping/dedup. The 23-set and Personio DE excerpt seed calibration and
labelling-guideline development immediately; they do not reduce the held-out
requirements.

## 5. Blockers and open questions

- **B1 (raw-capture retention):** Greenhouse/Ashby/Personio raw captures were
  not committed (publication restrictions; "No redistribution grant was
  identified" — Greenhouse fixture README). Whether private raw captures
  survive outside the repo and may be used for internal labelling under an
  M23 retain basis is **not measured** here. If they do, R-G2-2 is partly
  satisfiable without new requests (Figma 140 + Boulevard 11 + Ashby 72 at
  capture time); if not, Gate 2 captures fresh boards. Coordinator decision
  needed before Gate 2 planning.
- **B2 (truncation):** discovery samples are ~4 KB sanitized excerpts;
  labelling truncated text as held-out gold would bias recall. Held-out
  material must be full text (R-G2-1).
- **B3 (class absence):** ambiguity (Go/C/R) has zero retained exemplars and
  negation ~one; no labelling-guideline calibration for these classes is
  possible from current material beyond the WAVE2 descriptions.
- **B4 (Comeet):** no captured material exists (publisher token absent);
  Comeet contributes nothing to V1 until Track D/F resolve access — V1
  platform spread (R-G2-6) must not depend on it.

## 6. Artefact index (paths cited above)

- Investigation: `~/workspace/your_files/jobindex-q22/JI_INVESTIGATION_REPORTS_2026-12-07.md` (§1.2 failure classes, §1.4 RM-08);
  `integration/evidence/phase-h-preservation-2026-12-07/track-d/resume-matching/`
  (`WAVE1_REPORT.md`, `WAVE2_REPORT.md`, `WAVE3_SYNTHESIS.md`,
  `FUTURE_VERIFICATION_PLAN.md` V1/V2, `RESUME_MATCHING_PROBLEM_REGISTER.csv`,
  `PLATFORM_SKILL_AVAILABILITY_MATRIX.csv`, `experiments/extraction_samples_results.json`,
  `experiments/extraction_prototype_results.json`, `experiments/extract_samples.py`).
- Discovery: `integration/evidence/platform-api-discovery-2026-12-07/`
  (`samples/<key>/` ×78, `platforms/personio.md`, `INVENTORY_RECONCILIATION.md`).
- Fixtures: `~/workspace/jobindex-q22/repo-integration/tests/fixtures/<platform>/`
  (+ per-platform `README.md` provenance).
- Phase H: `integration/evidence/phase-h-2026-12-07/PHASE_H_EXECUTION_REPORT.md`
  (152 hosted jobs; S7 coverage).
