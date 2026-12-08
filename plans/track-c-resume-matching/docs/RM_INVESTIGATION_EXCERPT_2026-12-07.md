# Resume-Matching Investigation — Excerpt (JI-PROMPT-2026-12-07-03)

Source: JI_INVESTIGATION_REPORTS_2026-12-07.md §1 (lines 58-242) + executive verdicts; copied 2026-12-08 for repo self-containment. Full report remains authoritative for §2-§4 (storage/figma).

## Executive verdicts

| Investigation | Verdict | Headline numbers |
|---|---|---|
| **Resume matching (-03)** | **FEASIBLE — Wave-1 kill-gate PASS.** A provenance-correct, fail-closed design exists within the 400 MiB budget. One live defect found (RM-19). | Recommended design **161 B/job MEASURED → ~4,850 jobs displaced (4.2%) @ 400 MiB**; matching **17 ms mixed / 97 ms common-skill** warm local @125K (MEASURED, hosted NOT MEASURED); extraction **4.81 ms/job** token-hash (MEASURED) |
| **Storage & retention (-04)** | **400 MiB budget binds; retention + admission control make the corpus adaptive.** Recommended target: source-tiered closed-job eviction with tombstones (R3) + admission Gates A–C (R4), sequenced P2-first. Nothing adopted. | 125K as-generated **435.56 MiB — MEASURED FAIL** vs 400 MiB; marginal cost **3,259.7 B/job**; triggers **T-S1 320 MiB / T-S2 360 MiB**; tombstone **287 B/row**; P2 pruning **−33.98 MiB** (MEASURED) |
| **Figma benchmark performance (Track C)** | **Root cause CONFIRMED: rate-limiter pacing, not database time — and a genuine runtime-budget defect underneath.** Five confirmed defects PERF-2026-12-07-01…05 registered; no behaviour changed. | Enrichment **21.3 s of 21.8 s**; persistence **0.78 s / 0.40 s** healthy; `DETAIL_BUDGET=0` → **0.9 s** total; retry probe **5.83 s per failing detail call** (MEASURED) |

**Cross-cutting:** RM-19 sits exactly where skill extraction would hook in, so its fix
(D-7) is a prerequisite for any resume-matching implementation. The skill-storage cost
(161 B/job) plugs directly into the storage-retention capacity model. PERF-02 and
PERF-04 must be fixed together (fixing the limiter alone makes the budget overrun
worse). None of these interactions authorizes implementation; they sequence future
decisions.

---

# 1. Resume-matching investigation (JI-PROMPT-2026-12-07-03)

## 1.1 Verdict and recommended shape

Resume-based matching is **feasible** within JobIndex's constraints. The Wave-1
kill-gate **PASSED** on both criteria: (a) storage displacement is proportional
(~4.9K jobs, 4.2%), not catastrophic, and under the -04 directive displacement alone
does not terminate the investigation; (b) a fail-closed provenance architecture exists
under today's zero-approval state.

Recommended minimal architecture (Phase 0 = smallest complete feature):

1. **Dictionary:** repository-hosted curated dictionary seeded from ESCO v1.2.1
   (13,939 skills, CC BY 4.0) alternative labels + O*NET technology skills; **own
   int32 IDs** (smallint caps at 32,767 — ESCO alone is 43% of that before merges/
   retired IDs; MEASURED: `int[]`+intarray GIN costs no more than smallint);
   immutable IDs, versioned (`dict_version`), dictionary table (≤50K rows)
   trigram-indexed for picker search. Nothing downloaded/adopted without D-3 approval.
2. **Extraction:** token/ngram hash lookup (**4.81 ms/job MEASURED** vs 224 ms/job
   per-pattern regex — 47× faster; a mega-alternation regex was pathological, >3 min,
   do not use), hooked after `normalize_posting` in both ingestion paths via one
   shared function, inside the transient description window. Skip rule:
   re-extract iff `(description_hash, dict_version)` differs from the stored pair.
   Per-run extraction budget (detail-budget pattern, 20/run precedent) with resumable
   convergence. Skill writes **never** emit `change_event` rows (RM-15).
3. **Provenance — Architecture D (recommended):** per-occurrence `skill_ids int[]`
   evidence (source-tied); canonical job array = derived union over **eligible** live
   occurrences only (metadata-approved AND skill-approved AND live AND apply URL),
   materialized on the job row, recomputed on liveness/approval/canonical/cluster/
   version changes. Revocation recomputes locally from surviving evidence — no
   refetch (descriptions are transient). Score is computed only over the derived set,
   so restricted skills cannot influence score, ranking, or presence. Alternatives
   rejected with measured reasons: origin-only (leaks or under-covers under cluster
   visibility), query-time aggregation (85–97 ms warm @125K before eligibility joins;
   breaks keyset simplicity), normalized relation (11–15× storage, 5× slower),
   skill tsvector (2× storage; `ts_rank` ≠ overlap count), bitset (587 B/job at
   4,096 skills, no usable index), title-only (<10% of description signal, MEASURED
   floor), embeddings/vector search (nondeterministic, unauditable, storage an order
   above arrays).
4. **Matching:** separate `POST /api/match` (own cursor domain, rate-limit scope
   `match:{client}`, 2 s statement timeout). Partial GIN `gin__int_ops`
   (`status='open' AND is_canonical`) → `&&` candidates → `cardinality(skill_ids &
   resume)` integer weighted-coverage score (rarity/IDF-weighted, low-information
   guard `min(1, job_skill_count/5)`, display "matched X of Y", never a bare %) →
   keyset cursor `(score, sort_at, id, dict_version)`. Candidate cap 5,000 with an
   explicit `bounded: true` flag — never silent truncation. Skills travel in the POST
   body, never the query string; server validates IDs (exist in pinned dictionary,
   deduped, ≤200; unknown → 400; empty → 400, never "match all"). Skills never enter
   `search_tsv_approved`.
5. **Phase 0 / Phase 1:** Phase 0 = manual skill selection (dictionary picker, no
   resume involved — smallest complete feature). Phase 1 (separate approval) =
   browser resume parsing (pdf.js + mammoth in a Web Worker; resume never leaves the
   device; fail-closed to manual selection). Server-side parsing rejected (transit +
   parser risk + 4.5 MB body cap). Skill IDs are personal data: POST-body logging
   scrubbed, cursor carries a skill-set hash not raw IDs, nothing server-side stores
   resumes or user skill arrays (stateless per request).

Sequencing note: skill extraction should land **before** initial full-extraction
activation if possible (it rides the same syncs; retrofitting later means a
dictionary-bump-style convergence cycle — feasible but wasteful). See D-8.

## 1.2 Key measured numbers

**Storage (disposable PG16 @125K jobs; realized bands mean 4.26 / 8.38 / 13.92
skills/job — a mature ESCO-scale dictionary on full descriptions is ESTIMATED to land
in the 8–15 band; conclusions are band-robust):**

| Design | MiB @125K | B/job | Jobs displaced @400 MiB |
|---|---:|---:|---:|
| job `int[]` + intarray GIN (partial) | 6.45 | 54 | ~1,650 (1.4%) |
| job `smallint[]` + GIN, mean 8.38 | 7.04 | 59 | ~1,800 |
| **both: occurrence evidence + derived job array (RECOMMENDED)** | **~19.2** | **~161** | **~4,850 (4.2%)** |
| separate skill tsvector + GIN | 13.5 | 113 | ~3,400 |
| normalized relation `job_skill` | 81.4 | 683 | ~18,050 (15.7%) |
| relation + occurrence provenance | 98.4 | 826 | ~21,150 |
| 512-byte bitset (4,096 skills), no index | 70 | 587 | ~15,900 |

Baseline: as-generated 3,655 B/job; no-skills sustainable ≈114,700 jobs @400 MiB
(pure arithmetic). At a fixed 125K corpus the recommended design totals ~442 MiB —
still over budget, but the overage is corpus size, not skills (skills = 4.2%);
retention/admission (§2) decides corpus size. Even the worst band (mean 13.92,
both-arrays ≈190 B/job ESTIMATED) stays under ~5% displacement. `smallint[]` has no
native intersection operator (per-row unnest-count 157 ms vs intarray
`cardinality(a & b)` 17 ms on identical data); installing intarray also makes
`smallint[] &&/@>` ambiguous globally until OPERATOR-qualified — a migration caution.

**Matching performance (warm local, disposable PG16 @125K, 70,378 open-canonical;
hosted NOT MEASURED):** mixed resume (10 skills, 5,854 candidates) **17 ms** full
rank; common resume {1,2,3} (31,042 candidates) **97 ms**; weighted score on capped
2,000 candidates 34 ms; deep keyset page 19 ms (GIN cannot order by score — every
page re-ranks the candidate set; cost is bounded by candidate count, not page depth).
Cold penalty is real (first-touch reads ~4,300 scattered buffers / 34 MB; cold
relation/tsvector shapes 6.1 s / 9.4 s on this VM) — the existing cold relevance
timeout stands as the cautionary precedent. Worst case (one ubiquitous skill) ≈ all
open-canonical candidates; bounded by cap + statement timeout. Scale extrapolation
(ESTIMATED): 500K ⇒ mixed ~70 ms, common ~400 ms local warm.

**Extraction / platform cost:** 9 of 11 implemented platforms carry descriptions in
the listing (zero marginal requests); **Breezy HR and SmartRecruiters need per-job
detail** — amplification bounded today at 20/run ⇒ a 500-job board needs ~25 runs
for full skill coverage, or a budget decision (D-5). No platform offers
updated-since/webhooks (discovery, CONFIRMED), so dictionary-bump re-extraction rides
normal full-diff refresh; mixed dictionary versions are a normal transient state
(`dict_version` per job is mandatory; never fabricate skills for older-version jobs).
CPU: token-hash 4.81 ms/job ⇒ 500-posting board ≈2.4 s extraction, 125K corpus
≈10 min single-thread (ESTIMATED extrapolations); extraction must be budgeted per
run like detail fetches.

**Extraction accuracy:** prototype-measured failure classes (boilerplate false
positives — e.g. Greenhouse Account Executive → {figma, prototyping}; generic-skill
inflation; negation windows; Go/C/R ambiguity; Java≠JavaScript token boundaries;
multilingual Personio boards). Production accuracy is **NOT MEASURED** — no launch
before a labelled-set gate (V1). Failure modes are MEASURED; quality claims are not
made.

## 1.3 RM-19 — live defect (MEASURED, severity: high)

**Defect:** `ingestion.py:513` calls `_event(session, ...)` for the
`description_hash` change event, where every other call site passes `pending_events`
(a list). `_event` does `pending.append(...)`, and `AsyncSession` has no `.append`.

**Reproduction (MEASURED):** on disposable DB `rm_d1_repro` @0024
(`experiments/repro_rm19.py`): first ingest succeeds; re-ingest with a **changed
description** raises `AttributeError: 'AsyncSession' object has no attribute
'append'`. The 1630-test suite misses it because its generic re-ingest tests use
unchanged descriptions.

**Impact:** any generic-path tenant sync in which a description changed fails that
posting's run segment — today, before any resume-matching work. Skill extraction
hooks exactly this spot (the post-`normalize_posting` hash computation), so RM-19
blocks reliable description-change ingestion on the generic path and is a
prerequisite fix for the skill hook. The Greenhouse dedicated path is unaffected
(separate code).

**Fix (NOT authorized yet — D-7):** one word (`session` → `pending_events`) plus a
regression test (changed-description re-ingest). Belongs to a future implementation
prompt, not this investigation. Verification: V12 in `FUTURE_VERIFICATION_PLAN.md`.

## 1.4 Problem register RM-01…RM-19 (summary; full register in S5)

| ID | Problem | Severity | Recommendation / disposition |
|---|---|---|---|
| RM-01 | Unapproved-source influence on matching | high | Architecture D + two-key eligibility (fail-closed) |
| RM-02 | Matching-query interference with search (shared pool/CPU; cold-timeout precedent) | high | Separate `match:` quota, 2 s timeout, candidate cap; V6 before launch (hosted NOT MEASURED) |
| RM-03 | Malicious resumes (parser exploits, stuffing) | medium | Phase-0 manual; Phase-1 browser worker parsing; server validates IDs only |
| RM-04 | Skills derived from restricted descriptions | high | Skill approval distinct from metadata approval; skills never in approved tsvector |
| RM-05 | 400 MiB overflow (budget already FAIL @125K without skills) | high | Array+GIN both-evidence design; admission-first retention; ~4,850 jobs displaced (4.2%) |
| RM-06 | Detail-request amplification (Breezy/SmartRecruiters) | medium | Bounded budget + gradual convergence, or D-5 budget raise |
| RM-07 | Dictionary re-extraction (transient descriptions; no updated-since) | high | `(description_hash, dict_version)` skip rule; ride normal refresh; mixed versions normal |
| RM-08 | Extraction accuracy/ambiguity (boilerplate FP, negation, recall gaps) | high | Section weighting, stoplists, negation windows, ESCO-scale dictionary; **no launch before V1 labelled-set thresholds** |
| RM-09 | ORM drift vs future skill indexes | medium | Skill columns+indexes in models+migration together, post-Track-A parity (satisfied) |
| RM-10 | Misleading scores (low-information inflation, bare %) | medium | Coverage × confidence; "matched X of Y" display; rarity weights |
| RM-11 | Post-dedup aggregation (cluster skills from multiple occurrences) | high | Architecture D derived union over eligible occurrences |
| RM-12 | Privacy leakage (skill IDs are personal data) | high | POST body, hash-fingerprinted cursor, log scrubbing, stateless requests (V8 audit) |
| RM-13 | Ranking/cursor consistency (keyset, eviction between pages, float drift) | medium | Integer score; `(score, sort_at, id, dict_version)` cursor; version pin |
| RM-14 | Skill-ID collisions (upstream ID churn/reuse) | medium | Own int32 IDs; immutable; retired flag; mapping table |
| RM-15 | Spurious change events from re-extraction | medium | Skill writes never emit events; only `description_hash` marks employer change |
| RM-16 | Operational-record growth with matching | low | Aggregate-only match metrics; bucket pruning exists |
| RM-17 | GIN write amplification / bloat (MEASURED: full rewrite GIN 2.6→8.1 MB; VACUUM does not shrink) | medium | Skip rule bounds churn; scheduled REINDEX in maintenance windows |
| RM-18 | Valid jobs excluded without skills | medium | Matching is additive only; general search unchanged; explicit no-data state |
| **RM-19** | **Generic ingestion crashes on description change (`_event(session)` AttributeError) — live defect today** | **high** | **One-word fix + regression test in next implementation prompt (D-7); MEASURED reproduction** |

## 1.5 Decisions D-1…D-8 (from WAVE3_SYNTHESIS.md S4; none taken yet)

| ID | Decision | If accepted | If rejected / deferred |
|---|---|---|---|
| **D-1** | **Skill-approval scope:** two-key eligibility (metadata AND skill approval per source, default none)? | A source can be approved for listing but not for description-derived matching; fail-closed under today's zero-approval state | Collapses skill use into metadata approval (M6 risk: matching on description content never separately approved) |
| **D-2** | **Corpus trade:** accept ~4.9K jobs displaced (4.2%) for matching @400 MiB, under §2's retention/admission design? (Direction already approved in -04; this pins the number) | Matching cost is budgeted inside the 400 MiB cap; retention decides corpus size | Matching must shrink its footprint (e.g. job-array-only ~54 B/job, losing revocation-safe provenance) or wait for a tier decision |
| **D-3** | **Dictionary adoption:** ESCO-seeded curated dictionary (CC BY attribution) + curation effort? | Best seed (13,939 skills, 28 languages); surface-form alias curation still required | O*NET-only (weaker, US/English, coarse) or hand-built (slowest); Lightcast excluded (paid) |
| **D-4** | **Phase-0 scope:** manual selection first, browser parsing Phase-1? | Ships the matching core with zero resume-parsing risk (smallest complete feature) | Resume upload in v1 pulls in parser/privacy/frontend scope immediately |
| **D-5** | **Detail-budget raise** for Breezy/SmartRecruiters skill coverage (20/run ⇒ ~25 runs per 500-job board) vs accept slow convergence | Faster skill coverage at higher upstream request volume (robots/ToS posture must hold) | Skill coverage converges gradually over ~25 syncs per large board; matching under-covers those sources meanwhile (honest `extraction_status` labels required) |
| **D-6** | **Matching bounds:** candidate cap 5,000 + bounded flag, 2 s timeout, `match:` quota below search quota — accept or tune? | Predictable worst-case latency; search starvation bounded (not eliminated) | Tighter caps raise recall loss on common-skill resumes; looser caps raise hosted cold/concurrency risk (NOT MEASURED) |
| **D-7** | **RM-19 fix:** schedule the one-word `_event` fix + regression test in the next implementation prompt? | Removes a live generic-path ingestion crash on description change; unblocks the skill hook point | Every generic-path sync with a changed description keeps failing that posting's segment; skill extraction cannot safely hook the hash point |
| **D-8** | **Sequencing:** land skill extraction before extraction activation (recommended) or retrofit after? | Skill coverage converges during initial full extraction at zero marginal syncs | Retrofit = a dictionary-bump-style convergence cycle after activation (feasible, wasteful; detail platforms converge slowly) |

**Blockers/uncertainties (recorded, not hidden):** hosted matching performance,
cold behaviour, and concurrency NOT MEASURED (needs a separately authorized
benchmark extension, V6); production extraction accuracy NOT MEASURED (V1);
ESCO-scale skills/job distribution ESTIMATED (8–15 band — storage conclusions
band-robust, ranking calibration is not); prepared-plan GIN behaviour under asyncpg
unverified (V5); Comeet live token and SmartRecruiters robots are pre-existing
decisions that skill coverage inherits.

---

