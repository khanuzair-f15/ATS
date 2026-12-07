# Remaining 67 Platform Connectors — Prompt Review (2026-12-08)

Chat: Remaining 67 Platform Connectors Implementation
Status: REVIEW ONLY — no implementation authorized until Uzair approves a named final prompt.
Draft final prompt: JI-PROMPT-2026-12-08-03 (Wave 1 API connectors; see §6)
(Renumbered 2026-12-08 from -01: the Distributed Rate Limiter track proposed -01
earlier the same evening and the storage review reserved -01 for it, so this draft
takes -03. Registry: -01 limiter, -02 storage, -03 this track, -04 deployment
readiness. No approval was taken under the former label; content unchanged.)

## 1. Verified baseline (evidence-labelled)

| Claim | Status | Evidence |
|---|---|---|
| Inventory is exactly 78 platforms (58 ATS + 20 job boards) | pass | Discovery reconciliation 2026-12-07; `platform_api_matrix.csv` 78 rows re-counted 2026-12-08 |
| Implemented: 11 of 78 (Greenhouse verified + 10 S7) | pass | Checkpoint §26/§35; `src/jobindex/connectors/` contains greenhouse, ashby, breezyhr, comeet, leverco, manatal, personio, pinpoint, recruitee, smartrecruiters, workable |
| Outstanding: 67 (47 ATS + 20 boards) | pass | Matrix minus implemented set, re-counted 2026-12-08: S8=6, S10=8, S11=7, S12=20, S13=26 |
| Local HEAD `15754f5`, clean tree, branch `final-backend-integration` | pass | `git log/status` read 2026-12-08 in `repo-integration` |
| -06 preservation push execution | in progress (main chat) | Main-chat live work 2026-12-08 ~00:16 IST: post-push tree comparison running; new remote SHA, 32-blob verification, operator guard patch and fresh S1 not yet reported — Gate 0 remains not passed until those land and are re-read |
| -06 local verification: 1659 passed / 0 failed, DB collection 247, enrichment 8.304s vs 15s | pass (local disposable PG16) | Checkpoint §35 |
| Hosted: revision 0021, extraction off, zero publication approvals; hosted p95 / 500K | not measured | Checkpoint §35; unchanged by this review |
| Discovery specs exist for all 78 platforms | pass | `integration/evidence/platform-api-discovery-2026-12-07/specs/` (78 specs + README), samples + dossiers present |

Implemented 11: Greenhouse (S3, verified), Ashby, Breezy HR, Comeet (implemented, live **blocked** — no publisher token, fails closed), Lever, Manatal, Personio, Pinpoint, Recruitee, SmartRecruiters, Workable (S7; 9 live-verified + Comeet blocked).

## 2. The remaining 67 by extraction route

| Route (discovery classification) | Count | Platforms |
|---|---|---|
| Public API verified | 22 | ADP, BambooHR, HiBob, Rippling, UltiPro*, Zoho*, CSOD, Oracle, Phenom, Taleo, Workday, ApplicantPro, Eightfold, Gem, HireHive, iSolvedHire, JOIN, Polymer, Trakstar, WP Job Manager, JobKit, eJobSite |
| Public feed | 9 | HiringThing, Teamtailor, Dover, HireBridge, JazzHR, Jobvite, WeRecruit, Niceboard, SmartJobBoard |
| Public HTML / JSON-LD | 24 | Dayforce, Deel, Freshteam, Paycom*, Paylocity, iCIMS, SAP SuccessFactors, Avature, CareerPlug, FirstStage, GoHire, Hireology, PageUp, Recooty, TriNet, Job Boardly, Jobiqo, JBoard, Talenetic, JobMount, Artha, Exenzo, JobBoardHQ, Nodex |
| Blocked / gated / unverified | 12 | BrassRing (restricted), Kula (auth), Paradox (auth), Paycor (restricted), Rival (restricted), TalentReef (unverified), Job Board Fire (restricted), JobBoard.io (auth), Wiley Madgex (restricted), CareerSiteCloud (none), JobBoard.com (none), eJobBoard (none) |

55 of 67 have a verified public route. 12 cannot honestly be claimed "implemented live" today.
`*` = robots/ToS policy decision required before production crawling (Zoho, UltiPro, Paycom; SmartRecruiters API-host decision already pending for an implemented connector).

Shared-engine wins (build once, parameterise): ApplicantPro + iSolvedHire (one `/core/jobs/{domainId}` core); board sitemap-enumeration + JobPosting JSON-LD parser (most S12 boards + several HTML ATS); WP Job Manager / JobKit / eJobSite cover many instances per connector.

## 3. Mandatory corrections (reject = stated consequence)

**M1 — Sequence after the -06 pin.** No connector code until the approved -06 preservation push lands, blobs verify, the operator S1 guard patch (239→247) lands, and fresh S1 PG16+PG17 both go green; pin that remote SHA as the base. Reject: work builds on an unpreserved local HEAD, CI guard mismatch (247 vs 239) fails S1, and a drifted remote forces rework or lost commits.

**M2 — Carry the three preserved -06 blockers into every new connector.** PERF-2026-12-07-06 (process-local limiter can exceed a source's aggregate rate across workers), large-board mandatory persistence vs task deadline, and deferred-enrichment convergence/starvation stay **blocked/unresolved** — the Figma benchmark does not resolve them. Every connector must integrate the shared monotonic deadline + persistence reserve + debt-model limiter + total-attempt retry counters, and must not claim source-wide rate enforcement. Reject: 67 new rate/deadline surfaces multiply the exact defects -06 just repaired; activation stays blocked anyway.

**M3 — Wave-gated scope, not big-bang 67.** One preservation push + one S1 cycle per wave, each wave gated on the prior wave's CI acceptance. Reject: a single 67-connector push is unreviewable, one defect blocks all 67, and the S1 collection guard cannot be re-measured incrementally.

**M4 — Completeness honesty per spec.** FULL only where the spec's count oracle holds (e.g. Workday facet-partition sums past 2,000; Oracle `TotalJobsCount` + facet-split past 10,000; eJobSite totals; WP `X-WP-Total`). PARTIAL where no oracle exists; NOT closure-eligible where enumeration is unproven (Dayforce, Paycom, BrassRing, JobBoardHQ 500-cap). Incomplete extraction closes nothing — tested per connector. Reject: false closures delete live jobs from the index.

**M5 — Robots/ToS fail-closed.** Restricted platforms (Paycor, Rival, BrassRing, Job Board Fire, Wiley Madgex) and auth-gated platforms (Kula, Paradox, JobBoard.io) get fail-closed BLOCKED registry entries with documented unblock paths — no scraping around robots, no CAPTCHA/anti-bot bypass. Zoho/UltiPro/Paycom live verification beyond spec samples waits for Uzair's policy decision. Reject: non-compliant crawling risks source bans and invalidates publication review.

**M6 — Integrated acceptance per connector (helper tests do not count).** Each connector: spec-exact listing+detail with pagination proven past caps; dedup preserving every occurrence; field honesty (salary null unless structured, `remote_class` never inferred from negative flags, first-seen labelling where `posted_at` absent); apply-URL verbatim rule; transaction boundaries (claim commits before HTTP; persist + fenced finalize atomic); sanitized fixtures + schema-drift/contract test (mandatory for undocumented endpoints: Eightfold, Dover, ApplicantPro, JOIN, GoHire); bounded live verification on ≥1 real tenant or an explicit DOCUMENTED/BLOCKED label; registry entry disabled-by-default; coverage registry updated. Reject: "implemented" claims without live or integrated evidence repeat the registry-vs-connector confusion already corrected on 2026-12-06.

**M7 — Offline only.** Disposable PG16/local verification; new connectors default disabled; deny-by-default intact. No hosted 0022–0024, extraction activation, publication approvals, Vercel changes, main/PR, frontend, paid infra, or token creation. Each remains a separate decision. Reject: unapproved hosted mutation.

## 4. Recommendations (accept = benefit; reject = cost)

**R1 — Method waves with an enterprise sub-wave.** Wave 1a simple APIs → Wave 1b enterprise APIs (Workday/Oracle/Taleo/CSOD/Phenom + ADP/UltiPro/Zoho) → Wave 2 feeds → Wave 3 HTML/JSON-LD shared engine → Wave 4 blocked/probe-first. Accept: shared parsers and proof patterns repeat within a wave; enterprise facet-split complexity is isolated. Reject (discovery-wave order S8→S10→S11→S12→S13): mixes methods per wave, slower template reuse.

**R2 — Separate prompt per wave**, each with its own dated prompt ID assigned at proposal time (no IDs pre-claimed — 2026-12-08 IDs -01/-02/-04/-05 belong to sibling tracks), each approved after the prior wave's CI acceptance, all in this chat. Accept: each push stays reviewable; a failed wave does not strand the rest. Reject (one prompt, per-wave pushes pre-authorized): fewer approvals, but scope is fixed before Wave 1 evidence exists.

**R3 — Tenant evidence pack per connector.** Record tenant slug, bounded request count, robots check, sample hashes, and completeness arithmetic in the wave evidence folder. Accept: live-verified labels are auditable. Reject: labels rest on developer assertion.

## 5. Optional suggestions

**O1 — S8 pilot (6 platforms) before Wave 1a** if Uzair wants the template proven across API+feed+HTML on the smallest set first. Cost: one extra push/CI cycle; benefit: template defects surface on 6 connectors, not 22.
**O2 — Probe TalentReef + eJobBoard from alternate egress** in Wave 4 (both were unreachable from the research VM, not proven absent). Cost: bounded requests; benefit: may move 2 platforms from "none/unverified" to verified.

## 6. Draft final prompt — JI-PROMPT-2026-12-08-03 (Wave 1a: Simple Verified APIs, 15 platforms)

> **JI-PROMPT-2026-12-08-03 — Wave 1a Verified-API Connectors**
> Gate 0 (hard): re-read remote `final-backend-integration`; confirm -06 preservation landed (32/32 blobs), operator guard patch landed, fresh S1 PG16+PG17 green; pin base SHA. If any item is not measured/pass, stop and report — do not start connector code.
> Mandatory skills: @ponytail, @karpathy-guidelines, @supabase, @supabase_postgres_best_practices (report any unavailable; never claim an invocation that did not happen). One coordinator, parallel workstreams per connector family, narrow commits, checkpoint + problem register maintained.
> Scope (15 platforms, specs are the contract): BambooHR, HiBob, Rippling, Gem, HireHive, Polymer, Trakstar, WP Job Manager, JobKit, eJobSite, ApplicantPro + iSolvedHire (one shared core), JOIN, Eightfold (dual-engine detect), ADP. Each connector meets M6 integrated acceptance, M2 deadline/limiter integration, M4 completeness labelling, M5 fail-closed robots handling, M7 offline-only.
> Verification: affected DB+offline tests per connector; full disposable-PG16 regression at wave end; Ruff + Mypy strict; collection re-measured (guard value for operator patch); benchmark: no connector may exceed the 15s task budget on its verification tenant without deadline-deferral counters proving bounded behaviour.
> Preservation: one consolidated push-files snapshot (raw bytes, explicit staging, content-level secret scan, deployment-guard check), per-file blob equality as hard stop, fresh remote checkout verification; then operator S1 guard patch + S1 dispatch (both legs green = wave CI acceptance). S4 not dispatched without separate approval.
> Prohibited: hosted migrations/activation/publication, Vercel changes, main/PR, frontend, tokens, robots bypass, scope beyond the 15 named platforms.
> Handoff: per-connector verdict table (pass/partial/blocked/not measured with evidence paths), updated coverage counts (implemented X/78), defect register updates, exact next-wave decision.

Follow-on waves (each drafted as its own dated prompt after Wave 1a evidence; IDs assigned then, not pre-claimed): Wave 1b enterprise APIs (7), Wave 2 feeds (9), Wave 3 HTML (24), Wave 4 blocked/probe-first (12). 15+7+9+24+12 = 67.

## 7. Single next action

Uzair approves JI-PROMPT-2026-12-08-03 as drafted, approves it with the O1 S8 pilot first, or directs the single-prompt alternative (R2 rejected). Execution starts at Gate 0 only; the -06 flow in the main chat is not duplicated here.

## 8. Reconciliation at Gate 0 PASS (2026-12-08 01:47 IST) — supersedes stale lines above

Track D execution home is this chat (ee70065d) per Uzair's 2026-12-08 01:41 IST
direction. Four parallel investigations reconciled this review against the
established baseline; evidence under
`integration/evidence/remaining67-2026-12-08/`:

- D1 inventory (120 lines, SHA-256 `de651a3a…`): all counts **pass** from
  primary evidence — 11 implemented modules/registry/migration key sets match
  code exactly; 67 = 47 ATS + 20 boards; routes 22/9/24/12 exact; S-waves
  6/8/7/20/26 exact; specs+dossiers+samples for all 78. Proof-strength buckets:
  20 upstream-total-oracle / 17 exhaustion / 17 provisional / 13 not-provable.
- D2 waves/feasibility (393 lines, SHA-256 `e36a9caa…`): discovery-wave design
  reconstructed (S8/S11 difficulty split inside C2; S10 enterprise facet-split;
  S12 board probing; S13 probe-first falsification promoted 8/13); all 67 mapped
  S-wave → method wave exactly once; honest ceilings **estimated**: 50/67 can
  reach live-verified, 5 cap at DOCUMENTED, 1 pending fetch arrangement
  (Artha detail 403), 11 BLOCKED; ~14 of the 50 cap at PARTIAL closures
  permanently, JobBoardHQ forbids closures.
- D3 cross-track dependencies (210 lines, SHA-256 `bc24ef4a…`): B/C/E/F
  dependencies **partial** (owners/protocols decided; B Gate 1B, C contract v1,
  F robots decisions pending at their gates); migration + preservation
  protocols **pass**; DEP-C-16 declaration drafted (8 fields); 8
  coordinator-resolvable conflicts (R-D1…R-D8), 6 Uzair decisions (U-D1…U-D6).
- D4 testing/ownership (267 lines, SHA-256 `b612e377…`): acceptance checklist
  A1–A20 with exact pass criteria; live-verification bounds (≤3 tenants,
  ≤150 requests/platform, 0.5 rps, robots-first, stop on 429/challenge/auth);
  Wave 1a families A–F with coordinator-owned shared files; guard delta
  **estimated** +30 → 277 (re-measure at wave gate).

Supersessions of §§1–7 above (visible, not silent):

1. §1 "−06 preservation push in progress / Gate 0 not passed" — **superseded**:
   Gate 0 **pass**; pin `e17b5633cc5d720f7e91a4737274c40c62271520`; S1 run
   47900828363 both legs green (247×2/leg, 988 executions, 1,412 offline/leg,
   Alembic 0024); RM-19 closed by name (Track C explicit run pass).
2. §1 local HEAD `15754f5` — **superseded**: local `42d1d16` (+ uncommitted
   Track A §37 doc edits, untouched by -03); code content = pin code.
3. §1 "9 live-verified" — **corrected**: 9 live-captured at implementation,
   hosted verification pending; machine state `implemented`; only Greenhouse
   is `verified`. §1–2 counts otherwise stand (**pass**).
4. M1 (sequence after -06 pin) — **satisfied**; replaced by M1′ below.
5. M2 blockers now registered as PERF-2026-12-07-06/07/08 under Track B;
   integration splits into now (deadline/reserve/counters) vs after B Gates
   2–3 (versioned limiter contract, claim fencing, staged persistence).
6. R1 method waves accepted **with D2's correction**: Wave 1a is not uniformly
   low-risk (Eightfold/JOIN/ApplicantPro-core are undocumented-endpoint
   platforms) — sequence documented total-oracle APIs first, undocumented trio
   last with contract tests as their gate. O1 S8 pilot **rejected as a separate
   pilot** (S8 proves nothing about facet-splits or board-scale JSON-LD); its
   intent is kept cheaper as a 3-platform first slice inside 1a (BambooHR +
   WP Job Manager + ApplicantPro core).
7. §6 draft prompt — **superseded** by §12 final prompt (adds A1–A20
   acceptance, live-verification bounds, DEP-C-16, coverage-migration protocol
   after Track E 0025, internal 1a sequencing, WS-F POST-path prerequisite).

Comeet / Recruitee / SmartRecruiters: all **out of -03 scope** (D2). Comeet
stays token-blocked under its standing decision; Recruitee's 2027-02-10 token
sunset is implemented-connector maintenance needing its own approval (may reuse
Wave 2's feed template); SmartRecruiters' wrong-identifier trap (200 +
`totalFound=0`) becomes an in-scope test obligation for CSOD/Oracle/Phenom/
Taleo/Workday tenant validation.

## 9. Mandatory corrections (updated; reject = stated consequence)

**M1′ — Build on the pin, re-verify at wave start.** Worktree
`ji-2026-12-08-03-remaining67` at `repo-ji03-connectors/` off pin tree
`e17b5633…` (collision check vs Track C/E worktrees **pass**, D3). At each wave
start re-read remote HEAD; pushes serialize onto S1-green heads only. Reject:
work forks from a drifted base and collides with sibling tracks.

**M2′ — PERF-06/07/08 bind every connector, staged with Track B.** Now:
monotonic deadline + persistence reserve + total-attempt retry counters +
deferral counters; no source-wide rate claims; large-board bounded-behaviour
proof; detail tail never starved. After B Gate 2/3: versioned limiter contract,
claim exclusion/fencing, staged persistence — connectors add no claim-path
logic; Gate C claim SQL changes once, B-sequenced. Reject: 67 new
rate/deadline surfaces multiply the defects -06 repaired; activation stays
blocked anyway.

**M3 — Wave-gated scope** (unchanged): one preservation push + one S1 cycle +
one cumulative guard operator patch per wave; each wave gated on the prior
wave's CI acceptance. Reject: unreviewable 67-connector push.

**M4 — Completeness honesty per spec** (unchanged, now with D2's per-platform
oracle table): FULL only where the count oracle holds; PARTIAL where none
exists; NOT closure-eligible where enumeration is unproven (Dayforce, Paycom,
BrassRing, JobBoardHQ 500-cap). Incomplete extraction closes nothing — tested
per connector (A4). Every "implemented" count carries its oracle split.
Reject: false closures delete live jobs.

**M5 — Robots/ToS fail-closed** (unchanged; F's M23 currently permits 0 source
classes): restricted (BrassRing, Paycor, Rival, Job Board Fire, Wiley Madgex)
and auth-gated (Kula, Paradox, JobBoard.io) get fail-closed BLOCKED entries
with unblock paths; Zoho/UltiPro live verification beyond spec samples waits
for Uzair's policy decision (Paycom's unblock is its robots-allowed sitemap
probe). Reject: non-compliant crawling risks bans and invalidates publication
review.

**M6′ — Integrated acceptance A1–A20** (D4 checklist supersedes the prose M6):
spec-exact listing with invalid-tenant ≠ empty-board; pagination past caps;
oracle arithmetic reconciled in code; incomplete-closes-nothing at connector
level **and** one DB run per platform; legit-empty; dedup preserving
occurrences; salary/remote/date/company honesty; verbatim apply-URL + URL
policy; transaction boundaries (HTTP only via context); deadline/limiter
integration; sanitized fixtures (≥2 tenants, manifest hashes); schema-drift
contract tests mandatory for undocumented endpoints; DEP-C-16 declaration;
disabled-by-default registry; coverage registry updated; live-verified or
honest DOCUMENTED/BLOCKED label; 15 s benchmark bound. Guard-counted DB tests
deliberately minimal (one parametrized module, 2 cases/platform, **estimated**
+30 → 277). Reject: helper-level passes sold as integrated proof.

**M7 — Offline only** (unchanged): disposable PG16/17 verification; connectors
disabled-by-default; deny-by-default intact. No hosted migrations, extraction
activation, publication approvals, Vercel changes, main/PR, frontend, paid
infra, or token creation — each a separate decision.

**M8 — DEP-C-16 + contract-v1 discipline (new).** Every connector spec carries
the 8-field description-availability declaration (D3 draft: description_source,
completeness evidence, detail endpoint/cost, stability, permission basis,
convergence note, contract version). Connectors built before Track C's
contract-v1 freeze are re-verified against v1 before their coverage claims
stand (M10); detail-required platforms converge under the shared 20/run detail
budget (⌈N/20⌉ runs minimum, **estimated**). Reject: skill-extraction
integration discovers description gaps after 67 connectors ship.

**M9 — Coverage-migration protocol (new).** Track E's 0025 lands first; each
-03 wave reserves exactly one coverage data migration at wave start, numbered
at creation against the actual integrated head (0026 only if nothing
intervenes; a schema-bearing B Gate 1B selection renumbers, never excepts),
`down_revision` chaining with explicit-revision PG16+PG17 verification (bare
`alembic upgrade head` unsafe — retired 0018 remains a second terminal
revision), 0023/0024 mechanics (data-only, idempotent, downgrade restores
`outstanding`, `docs/platforms.md` updated in the same changeset). Hosted
application is never authorized by a migration's existence. Reject: migration
collisions across four concurrent tracks.

**M10 — Bounded live verification (new).** ≤3 tenants/platform, ≤150
requests/platform, 0.5 rps, robots snapshot recorded before any fetch, stop
on 429/challenge/auth, never create tokens or write hosted. Tenant evidence
pack (R3 contents, D4 §3.2) is mandatory for a live-verified label. Reject:
unbounded or non-compliant live probing; unauditable labels.

**M11 — Ingestion sequencing (new).** -03 ingestion paths land after -02
tombstone lookup, -01 staged persistence, -05 extraction hook (template
contract version pinned per wave); -03 makes zero edits to `db/ingestion.py`
(coordinator-owned shared files only: registry, URL policies, parametrized DB
tests, `docs/platforms.md`, coverage migration, checkpoint/register, operator
patch prep). New connectors feed Track E admission gates — quota-deferred
postings become S-4 tombstones, never dropped; wave evidence reports measured
inflow/widths for E trigger calibration. Reject: four-track collision file
churn and admission bypass.

## 10. Recommendations and optional suggestions (updated)

**R1′ — Method waves with corrected 1a sequencing** (accept = benefit):
1a documented total-oracle APIs first (first slice BambooHR + WP Job Manager +
ApplicantPro core), undocumented trio (Eightfold, JOIN, ApplicantPro core
contract tests) gated last inside 1a; 1b enterprise facet-split; 2 feeds;
3 sitemap+JSON-LD engine; 4 fail-closed registry entries. Reject (discovery
order): S10 enterprise lands second, S13 mixes four methods.

**R2 — Separate prompt per wave** (recommended): each wave its own dated prompt
ID assigned at proposal time, approved after the prior wave's CI acceptance.
Reject (single prompt, pushes pre-authorized): scope fixed before Wave 1a
evidence exists; fewer approvals but no evidence checkpoint.

**R3 — Tenant evidence pack per connector** (adopted into M10): slug, request
ledger, robots reading, completeness arithmetic, fixture hashes, fetch_run
linkage, DEP-C-16, verdict line. Reject: labels rest on assertion.

**O2 — Probe TalentReef + eJobBoard from alternate egress** in Wave 4 (both
unreachable from the research VM, not proven absent). Cost: bounded requests;
benefit: may move 2 platforms from none/unverified to verified.

Ponytail exclusions (D4, binding in the final prompt): no ingestion forks, no
default strategy entries, no token/browser paths, no new fixture format, no
discovery automation, no re-proving engine invariants per connector.

## 11. Outstanding decisions (Uzair)

- **U-D1 Wave order:** R1′ method waves (recommended) vs discovery order vs O1
  pilot (rejected by D2 evidence; first-slice inside 1a instead).
- **U-D2 Prompt granularity:** per-wave prompts (recommended) vs single -03
  prompt covering all waves with pre-authorized pushes.
- **U-D3 Robots policy timing:** Zoho + UltiPro (+ Paycom probe scope) —
  gates Wave 1b's honest promise (5 live-verified + 2 DOCUMENTED until
  decided); Waves 1a/2/3 need no external decision.
- **U-D4 Token-gated platforms:** Comeet publisher token and Recruitee 2027
  continuity stay separate maintenance decisions (out of -03 scope).
- **U-D5 S4 dispatch:** remains deferred (route c); any S4 run needs its own
  approval.
- **U-D6 D-2 bands:** indirect effect only — -03 reports measured inflow;
  capacity claims state band status until bands are accepted.
- **U-D7 WS-F POST-path review ownership:** JOIN (GraphQL POST) + ADP (POST
  search) need the non-`public_read` client path with SSRF/redirect policy
  review — owned by the -03 coordinator (recommended; B reviews the limiter
  surface) or by Track B.

Coordinator-resolvable (no Uzair decision needed, D3 R-D1…R-D8): checkpoint
§38 double-claim (C's branch section keeps §38, F draft renumbers §39, -03
waves take next free numbers at push preparation), worktree naming, guard
patch cadence, register entries DEP-D-05…10 proposed for owning coordinators.

## 12. Final implementation prompt — JI-PROMPT-2026-12-08-03 (Wave 1a)

> **JI-PROMPT-2026-12-08-03 — Wave 1a Verified-API Connectors (15 platforms)**
> Baseline: pin `e17b5633cc5d720f7e91a4737274c40c62271520` (Gate 0 pass, S1
> 47900828363 green, guard 247, migration 0024). Wave-start gate: re-read
> remote `final-backend-integration`; if HEAD ≠ pin or an S1-green successor,
> stop and report. Worktree `ji-2026-12-08-03-remaining67` at
> `repo-ji03-connectors/` off the pin tree.
> Mandatory skills: @ponytail, @karpathy-guidelines, @supabase,
> @supabase_postgres_best_practices (all available 2026-12-08; report any
> unavailable, never claim an invocation that did not happen; fetch the
> Supabase changelog before implementing). One coordinator, parallel
> workstreams per family, narrow commits, checkpoint + problem register
> maintained, README in every new folder.
> Scope (15 platforms; discovery specs are the contract; internal sequencing
> per R1′): first slice — BambooHR, WP Job Manager, ApplicantPro+iSolvedHire
> shared core; then Rippling, HiBob, HireHive, Polymer, Trakstar, Gem,
> JobKit, eJobSite; undocumented trio last with contract tests as gate —
> Eightfold (dual-engine detect), JOIN, ApplicantPro core drift tests; ADP
> after the WS-F POST-path policy review. Families (D4): A template-first
> BambooHR/Rippling/HiBob; B Gem/Eightfold; C HireHive/Polymer/Trakstar;
> D WP Job Manager/JobKit/eJobSite; E ApplicantPro+iSolvedHire; F JOIN/ADP.
> File ownership: workstreams own only their connector module, offline tests,
> fixtures and evidence pack; coordinator owns registry, URL policies,
> parametrized DB tests, `docs/platforms.md`, coverage migration,
> checkpoint/register, operator patch prep; zero -03 edits to
> `db/ingestion.py`; shared engine files frozen during the wave.
> Acceptance: A1–A20 per connector (D4 checklist) incl. DEP-C-16 declaration
> and M2′ deadline/limiter integration; live verification under M10 bounds
> with R3 evidence packs; honest labels (live-verified / DOCUMENTED /
> BLOCKED) — ADP tenant discovery is the named risk, Gem/JOIN fixtures
> captured during build.
> Verification: affected suites per connector; wave-end full disposable-PG16
> regression (1659/0 floor); PG17 parity via S1 leg; Ruff + Mypy strict;
> coverage migration (one, numbered against actual head after Track E 0025)
> upgrade/downgrade/re-upgrade with explicit revision selection; collection
> re-measured (guard delta **estimated** +30 → 277); benchmark bound 15 s or
> deferral-counter proof; secret scan.
> Preservation: one consolidated push-files snapshot (raw bytes, explicit
> staging, blob-equality hard stop, fresh remote checkout verification),
> serialized onto S1-green heads; then one cumulative operator guard patch +
> S1 dispatch — both legs green = wave CI acceptance. S4 not dispatched
> without separate approval.
> Prohibited: hosted migrations/activation/publication, Vercel changes,
> main/PR, frontend, tokens, robots bypass, scope beyond the 15 named
> platforms, claim-path or ingestion-template changes owned by Tracks B/E/C.
> Handoff: per-connector verdict table (pass/partial/blocked/not measured
> with evidence paths and oracle split), coverage counts (implemented X/78,
> live-verified subset named), measured inflow/widths for Track E, defect
> register updates, exact Wave 1b decision.

Follow-on waves (each its own dated prompt after Wave 1a evidence, per R2):
1b enterprise APIs (7; robots decisions gate Zoho/UltiPro live labels),
2 feeds (9), 3 HTML/JSON-LD (24), 4 blocked/probe-first (12).
15+7+9+24+12 = 67. Honest ceilings (estimated): 50 live-verified, 5
DOCUMENTED, 1 fetch-arrangement pending, 11 BLOCKED.

## 13. Approval ask

Uzair approves JI-PROMPT-2026-12-08-03 as drafted in §12 (R1′ + R2 per-wave),
approves it with the single-prompt alternative (U-D2), or directs changes.
Execution starts at the wave-start gate only; no implementation code exists
yet. U-D3 robots timing and U-D7 POST-path ownership can be decided with the
approval or deferred to their wave gates (1b and WS-F respectively) without
blocking Wave 1a's first slice.

## 14. Coordination updates after proposal (2026-12-08 01:46 IST)

Track B reply (record: `gate1b/COORDINATION_TRACK_D_2026-12-08.md`):

- B **concurs** with M2′/M11: PERF-06/07/08 bind every connector; connectors
  add no claim-path logic; Gate C claim SQL changes once, B-sequenced after
  Gate 1B disposition + Gate 2 fencing, jointly with Track E; ingestion order
  -02 → -01 → -05 → -03 with template contract version pinned per wave.
- **U-D7:** B concurs with D's recommendation — the -03 coordinator owns the
  WS-F POST-path policy review; B reviews the limiter surface (POST endpoints
  admit through the same source/host/platform domains; POST-specific quota
  semantics enter the domain table as constraint types). B ownership not
  needed. Uzair confirms at approval.
- **Gate 1B selection is schema-bearing** (limiter state tables, one
  migration, -02 schema first, landing-order numbering): M9 renumbering
  protocol accepted; B notifies D of the migration's landing position when
  Gate 2 fixes it. Selection presented to Uzair, awaiting approval
  (per-request reservations, documented caps / 0.5 rps initial default pending
  U-03, round-robin fairness, Gate 2B bounds).
- **Reserve interface:** adopt the current 4.0 s reserve now; B Gate 3 Step 2
  publishes the re-derived reserve with evidence label. Draft enrichment
  contract published (`gate1b/ENRICHMENT_FOLLOWUP_CONTRACT_DRAFT.md`);
  versioned limiter/deadline contract at B Gate 5 with conformance tests —
  pre-Gate-5 waves pin the draft + current semantics.
- DEP-D-05…10 noted for B's register at Gate 2.

No change to the §12 final prompt's scope or gates; M2′ now reads with B's
concrete interface (4.0 s reserve now, draft-pinned contracts pre-Gate-5).

## 15. Coordination updates — Track C DEP-C-16 confirmation (2026-12-08 01:46 IST)

Track C confirms D3's 8-field DEP-C-16 declaration as the contract-v1 base and
extends it to **10 fields** (M8/A16 now read with this set):

- Base 8: `description_source`, `listing_description_completeness`,
  `detail_endpoint`, `detail_cost_class`, `description_stability`,
  `permission_basis`, `convergence_note`, `contract_version`.
- NEW `extraction_state_mapping`: how description availability maps onto the
  shared eligibility states (needs_detail / enriched / stale_detail /
  transient / permanent / closed), incl. permanent-unavailable reason codes.
- NEW `description_languages`: observed languages + detection basis
  (per-language V1 threshold planning).
- TIGHTENED `description_stability`: must name the change-detection basis
  (content hash / etag / none) and the re-fetch trigger on change.
- TIGHTENED `permission_basis`: must cite the M23 class ID, the F
  acknowledgement state, and the per-platform checklist reference (aligns
  DEP-D-10; derivation flips only on F re-acknowledgement).

Contract v1 (hook after `normalize_posting`, shared 20/run counter, M19/M23
states, CPU charging, this 10-field declaration) freezes at Track C's Gate 1
acceptance (V1 thresholds + D-2 bands package is with Uzair); the freeze §11
addendum publishes the final field table and -03 adopts v1's fields verbatim.
Wave 1a is blocked only on -03 approval, not on C; pre-freeze (v0) connectors
re-verify against v1 before coverage claims stand (M10); ⌈N/20⌉ convergence
accepted as planning basis (**estimated**). DEP-D-06/DEP-D-10 consumption
confirmed by C; D2's per-platform evidence accepted as the DEP-C-16 register
input; promotion→recompute remains C-owned.

No change to the §12 prompt's scope or gates; A16 now requires the 10-field
declaration.

## 16. Track A §37 closure commit (2026-12-08 01:47 IST)

Track A's attributed documentation-only commit landed in `repo-integration`:
`4032085d77e4a8b869b514025eaa901650c515d0` (parent `42d1d16…`), exactly
`IMPLEMENTATION_CHECKPOINT.md` §37 + `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`,
working tree clean, no push. Remote baseline remains pin `e17b5633…`
unchanged. The brief edit hold on those two files is released. -03 impact:
none on scope; checkpoint §37 is now committed (section allocation per D3:
§38 = Track C branch section, F draft renumbers §39, -03 waves take next free
numbers at push preparation); the Wave 1a worktree builds off the pin tree,
not `repo-integration` HEAD.

## 17. Track F Phase 2 SEC items — shared connector acceptance requirements (2026-12-08 01:55 IST)

Track F's Phase 2 review (JI-PROMPT-2026-12-08-06 proposed; review
`jobindex-track-f-phase2-review-2026-12-08.md` §§2/10) classifies four SEC
items as Track D-owned **shared connector acceptance requirements**, to be
implemented as common connector infrastructure — not 67 per-connector
workarounds. F retains security review of the shared requirements; no F
action until -06 approval. Adopted into -03 acceptance as A21–A24 (extending
D4's A1–A20), coordinator-owned, implemented once at context level in Wave
1a's shared-infrastructure step before families fan out:

- **A21 (SEC-12) Response-byte + decompression limits:** bounded response
  size and decompressed-size caps enforced in `ConnectorContext` for every
  fetch; oversized responses fail as classified errors, never truncated into
  a "complete" listing.
- **A22 (SEC-16) Parser-depth bounds:** JSON/XML/HTML parsing depth and
  node-count bounds in shared parse paths; pathological payloads raise
  `ConnectorParseError`, never recurse unbounded.
- **A23 (SEC-20) Authenticated-redirect policy:** redirects never carry
  credentials/headers across origins; redirect chains bounded and
  host-validated — reviewed jointly with the WS-F POST-path policy review
  (U-D7, -03 coordinator owns, B reviews limiter surface).
- **A24 (SEC-17) Logging redaction + private-IP/DNS-rebinding guard:**
  existing context secret-redaction coverage verified and extended to
  connector logs/evidence packs; private-IP/DNS-rebinding guard adopted as
  defense-in-depth (F recommendation), not an accepted limitation.

Sequencing: A21–A24 land as one shared-infrastructure change set at Wave 1a
start (template-first slice inherits them); per-connector obligation is only
to route all fetches/parsing through the shared paths (A12 already requires
this). F's security review of the shared requirements executes under -06
when approved; -03 does not wait on -06 to implement them. No change to the
§12 prompt's platform scope; its acceptance line now reads A1–A24.

## 18. Approval record (2026-12-08 01:59 IST, main chat)

Uzair approved **JI-PROMPT-2026-12-08-03** (Wave 1a, 15 platforms, acceptance
A1–A24) as amended through §17, and directed implementation to begin
immediately. Decisions: **U-D1** R1′ method waves; **U-D2** separate prompt
per wave; **U-D3** robots decisions deferred to wave gates; **U-D4** token
maintenance separate; **U-D5** S4 separately gated; **U-D6** Track C owns
displacement bands; **U-D7** Track D coordinator owns JOIN/ADP POST-path
review, Track B reviews limiter integration.

Seven mandatory corrections recorded with the approval:

1. First slice = 4 platforms / 3 units (BambooHR, WP Job Manager,
   ApplicantPro+iSolvedHire shared core); ApplicantPro and iSolvedHire
   independently accepted.
2. ApplicantPro core contract + drift tests in the first slice.
3. Distinguish bounded live-verification permission vs production extraction
   vs publication approval vs skill-derivation permission — four separate
   permissions, never conflated in labels or evidence.
4. A21–A24 shared security verified against all 11 existing + 15 new
   connectors.
5. DNS-rebinding validation on actual connection destinations (IPv4/IPv6,
   redirects); POST retries only with verified read-only semantics.
6. 277 DB-test estimate provisional — re-measure the integrated candidate.
7. Independent connector development continues while sibling dependencies
   mature, gating only shared-contract acceptance, migration creation and
   preservation pushes.

Execution runs under a main-chat coordinator with parallel family subagents
A–F from pin `e17b5633…`, worktree `repo-ji03-connectors`; shared security
infrastructure (A21–A24) first, coordinated with Tracks B/F via records;
4.0 s persistence reserve; 10-field DEP-C-16; 0025 reserved for Track E,
later migrations allocated centrally at the integrated head. This chat
(ee70065d) remains Track D's coordination/review home — no duplicate Wave 1a
implementation here; it reviews the coordinator's evidence and the Wave 1b
decision when the handoff arrives. Not authorized: hosted mutations,
extraction activation, publication, frontend, deployment, subsequent waves.

## 19. Track C contract v1 frozen (2026-12-08 02:03 IST)

Track C's extraction contract v1 field set is **frozen** (Gate 1 partial
acceptance; freeze §11, worktree `track-c-resume-matching-05` commit
`6098707`; register DEP-C-15/16, DEP-D-02). The final 10-field DEP-C-16
declaration — field names supersede D3's draft names; Wave 1a specs adopt
these verbatim:

1. `description_availability`
2. `description_format`
3. `detail_fetch_route`
4. `detail_budget_class`
5. `rate_domain`
6. `extraction_state_mapping` (connector outcomes → M19 states incl.
   retryable/terminal)
7. `description_languages`
8. `description_stability` (change-detection basis / hash input definition)
9. `permission_basis` (M23 class + Track F acknowledgement state + checklist
   reference)
10. `coverage_claim_basis`

Changes version-bump with a register entry. Note: figma/boulevard are
`restricted_no_retain` under M23 (QF-01 zero documentary evidence) —
`permission_basis` for Greenhouse tenants must state that (implemented-
connector record, not -03 scope, but binding on any Greenhouse re-verification
under M10). C Gate 3 remains blocked until Uzair accepts revised D-2 bands;
that does not block D connector work. Pre-freeze (v0) connectors re-verify
against v1 before coverage claims stand (M10) — with v1 now frozen, Wave 1a
specs are authored directly against v1.

## 20. DEP-C-16 draft→v1 field mapping (Track C supersession note, 2026-12-08 02:13 IST)

Frozen v1 names (§19) govern; D3 draft names are superseded — Wave 1a
declarations use v1 names only, no duplicates under draft names. Mapping:
`description_source` → `description_availability`;
`listing_description_completeness` → completeness qualifier inside
`description_availability` (sample evidence cited under
`coverage_claim_basis`); `detail_endpoint` → `detail_fetch_route`;
`detail_cost_class` → `detail_budget_class`; `description_stability` →
retained, tightened (change-detection basis + re-fetch trigger);
`permission_basis` → retained, tightened (M23 class ID + F acknowledgement
state + checklist reference); `extraction_state_mapping`,
`description_languages` → retained; `convergence_note` → dropped as a
declaration field (Track B contract + M25 govern; spec narrative);
`contract_version` → dropped as a field (contract-level, spec header).
New in v1 final: `description_format`, `rate_domain`,
`coverage_claim_basis`. Recorded in Track C freeze §11 + register DEP-C-16.

## 21. U-D6 resolved — D-2 Option A accepted (2026-12-08 02:15 IST)

Uzair accepted D-2 Option A bands (independent maxima 7,900 / 8,400 / 7,300 /
11,200; Gate 5 measured capacity difference final). Track C's Gate 3 D-2
blocker is removed; remaining C prerequisites (B contracts, M24, reservation
after E 0025) do not block D Wave 1a. U-D6 closes with Track C owning the
bands per the approval; -03 capacity claims may now cite accepted bands.
M23: figma/boulevard remain `restricted_no_retain` (P2 complete, no flips) —
`permission_basis` declarations reflect per-platform F acknowledgement state.
