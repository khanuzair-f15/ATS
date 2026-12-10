# Wave 1b Enterprise APIs — Prompt Review & Approval Packet

**Proposed final prompt: JI-PROMPT-2026-12-08-08** (registry verified
2026-12-08: -01 B, -02 E, -03 D Wave 1a, -04 F, -05 C, -06 F Phase 2,
-07 Track A closure; **-08 free — pass**). Status: REVIEW ONLY — no
implementation until Uzair approves this named prompt (standing
prompt-review gate). Preparation under JI-PROMPT-2026-12-08-07
reorganization, assignment D1. Skills @ponytail,
@karpathy-guidelines, @evidence_labelled_engineering_reports: all
available and read; none unavailable.

## 1. Baseline reconciliation (evidence-labelled)

| Claim | Status | Evidence |
|---|---|---|
| Wave 1a complete locally: 15 connectors, families A–F verified | pass (local) | Checkpoint Milestones 2–3 at local `5d1ddae`: family suites 140/125/207/141/185/82, DB ingestion 30/30, offline regression 2,240 passed + 1 pre-existing environmental failure, Ruff/Mypy clean |
| Wave 1a preserved remotely | pass | `ji-2026-12-08-03-remaining67` @ `200bd4c6`, 178/178 blobs (per assignment baseline; local HEAD `5d1ddae` read back this run) |
| Wave 1a outcome: 11 live-verified, 4 DOCUMENTED | pass (bounded, local) | Checkpoint: 43 live requests robots-first; DOCUMENTED = HiBob, Gem, eJobSite, JOIN with unblock paths |
| Coverage 26 implemented / 52 outstanding of 78 | pass | `docs/platforms.md` 15 rows → implemented (checkpoint) |
| A21–A24 shared security verified vs 11 existing + 15 new | pass (local) | 932 connector tests; A22 post-parse bounds **partial** (Track F review item) |
| DB collection 277 (247 + 30 parametrized) | pass (measured, local PG16) | Checkpoint; operator guard patch 247→277 **prepared** (`wave-end/OPERATOR_GUARD_PATCH.md`), not yet pushed — Step 6 integration pending |
| Step 6 integration (A→B→E queue) | blocked (queue) | Checkpoint: integration serializes onto landed S1-green head after A -07 → B B1 → E #1; migration `0026_wave1a_coverage` provisional, reparent/renumber at integration |
| PG17 parity for Wave 1a migration | not measured (local) | Binaries unavailable during run; S1 CI matrix covers PG17 at integration |
| Hosted state | pass (unchanged) | Revision 0021, extraction off, zero publication approvals; nothing in Wave 1b changes this |

Wave 1b builds on the Wave 1a template: `Connector` protocol, shared
context (deadline/limiter/A21–A24), parametrized DB ingestion tests,
registry/URL-policy/coverage machinery — all **pass** as reuse surface.

## 2. Verified Wave 1b inventory (7 enterprise APIs)

All 7 classified "Public API available and verified" in discovery
(2026-12-07 specs) — **pass** as spec evidence; endpoint liveness today
**not measured** (each connector's bounded live check re-proves).

| Platform (key) | Route | Completeness oracle | Cap / split | Description | Tenant-key trap |
|---|---|---|---|---|---|
| CSOD (`csod`) | Anon-JWT bootstrap GET + POST `rec-job-search/external/jobs` | `totalCount` equality — FULL-capable | pageSize 25; robots crawl-delay ≥10 s on csod.com | **Listing-inline** (`externalDescription`) — 0 detail budget | Missing bootstrap token = hard failure, never silent empty; regional cloud base from bootstrap, never hardcoded |
| Workday (`workday`) | CXS POST `/wday/cxs/{tenant}/{site}/jobs` (limit 20) + GET detail | `total` + facet-partition sums — FULL-capable | **2,000 cap** → facet-split | Detail-required (GET detail verified) | 3 unknowns (tenant/wdN/site) from real posting URL only; plausibility check on titles/company |
| Oracle Recruiting (`oraclerecruiting`) | GET `recruitingCEJobRequisitions` findReqs | `TotalJobsCount` + facet-split — FULL-capable | **10,000 cap** → facet-split | Detail-required; detail endpoint **not verified** (connection resets at discovery) | Unknown siteNumber → 200 with **default site's jobs** — validate via `recruitingCESites` first (SmartRecruiters-trap class) |
| Phenom People (`phenompeople`) | POST `/widgets` refineSearch + job-page JSON-LD | `totalHits` + facet country sums — FULL only with stable totals | size ≤100; unstable totals → country-split union, else INCOMPLETE | Detail-required via JSON-LD page (teaser only in listing) | 0-results host ≠ empty board (widgets host may differ from page host); geo guard on facet sums |
| Taleo (`taleo`) | Session POST `searchjobs` + section sitemap + `jobdetail.ftl` | `totalCount` loop + **sitemap-union** cross-check — weakest oracle of the 7 | pageSize 25; max pages ⌈total/25⌉+5 | Detail-required; description in hidden `initialHistory` input (decode) | portalNo scraped per section; tz headers mandatory (missing → 500); TBE tenants need separate adapter (out of scope) |
| Zoho Recruit (`zohorecruit`) | GET `/recruit/v2/public/Job_Openings` + detail | Listing count vs facets — FULL-capable pending proof | — | **Listing-inline** (`Job_Description` in listing payload) | **Robots-gated JSON path** — live label blocked on U-D3 |
| UltiPro (`ultipro`) | POST `LoadSearchResults` (Top/Skip) + detail | `totalCount` equality — FULL-capable | Top 50 | Detail-required (`Description` HTML; list carries brief only) | **Robots-gated search path** — live label blocked on U-D3; `JobLocationType` is not a reliable remote flag |

Honest ceilings (**estimated**, D2): 5 live-verified (CSOD, Workday,
Oracle, Phenom, Taleo) + 2 DOCUMENTED (Zoho, UltiPro) until U-D3.
Oracle's live-verified label additionally depends on its detail
endpoint answering within live-verification bounds (**not measured**).

## 3. Ranking (directive priorities applied)

Priorities: verified public routes → strong completeness proofs →
lower complexity → shared infrastructure → attribution → description
compatibility.

1. **CSOD** — strongest package: total-oracle, listing-inline
   descriptions (zero detail-budget cost, best Track C compatibility),
   verified bootstrap. Costs: JWT re-bootstrap per run, 10 s crawl-delay
   (limiter domain must encode it), POST read-only semantics to verify.
2. **Workday** — total + facet-split proof, detail verified, largest
   enterprise value. Costs: facet-split engine (shared with Oracle),
   3-part tenant key, POST listing.
3. **Oracle** — GET-only transport (simplest), `TotalJobsCount` +
   facet-split reuses Workday's engine. Ranked below Workday only
   because its detail endpoint is unverified.
4. **Phenom** — facet-sum proof is strong but totals can be unstable;
   detail via JSON-LD pages; attribution complexity: Phenom is a
   discovery layer over downstream ATSs (applyUrl host may be Workday
   etc.) — dedup must prefer the downstream ATS as system of record.
5. **Taleo** — weakest oracle (sitemap-union), session/cookie state,
   hidden-input detail decode, per-section config parsing. Highest
   complexity per unit of proof.
6. **Zoho** — technically simple and description-inline, but the route
   is robots-gated: buildable to DOCUMENTED now, live-verified only
   after U-D3.
7. **UltiPro** — total-oracle + detail-required, robots-gated; ranked
   last on description cost + policy gate combined.

## 4. Mandatory corrections (reject = stated consequence)

**W1B-M1 — Integration sequencing.** Wave 1b code develops on
`ji-2026-12-08-03-remaining67` (or a successor worktree off its head);
the coverage migration is created only after Step 6 lands Wave 1a and
the central allocator assigns the number against the actual head
(E 0025 first; B's schema-bearing limiter migration and C's Gate 3
schema may intervene — renumber, never except; M9 protocol). Reject:
migration collision across four concurrent tracks.

**W1B-M2 — Facet-split arithmetic is exact or INCOMPLETE.** Partition
sums must equal the platform total, partitions must be disjoint by
posting ID (dedup across partitions counted once), and unstable
totals (Phenom) downgrade to INCOMPLETE — never closure-eligible.
Arithmetic shown in the tenant evidence pack. Reject: false closures
on the largest employers in the index.

**W1B-M3 — Tenant validation (SmartRecruiters trap).** Every
connector proves invalid-tenant ≠ empty-board with a platform-specific
test: Oracle site validated via `recruitingCESites` (unknown site
returns another site's jobs with 200); Phenom host requires
`totalHits>0` plausibility or host-variant resolution; Workday
titles/company plausibility; CSOD missing token hard-fails; Taleo
portalNo scoped by host. Reject: wrong-tenant data indexed as an
employer's jobs, or live boards declared empty.

**W1B-M4 — POST read-only semantics verified per platform.** CSOD,
Workday, Phenom, Taleo, UltiPro listings are POSTs: single-attempt
unless read-only semantics are verified and recorded (`post_read_only`
per Wave 1a A23); Gate 1B verification applies — actual request-host
attribution, redirects, shared cooldowns, every retry path checked
against quota domains (A13). Reject: retry-amplified quota breaches
against enterprise hosts.

**W1B-M5 — Robots fail-closed.** Zoho/UltiPro live verification beyond
discovery samples waits for Uzair's U-D3 decision; until then both cap
at DOCUMENTED with fixtures from discovery samples. CSOD's ≥10 s
crawl-delay is encoded as a limiter domain constraint, not a sleep
hack. No robots bypass, no alternate-UA tricks. Reject:
non-compliant crawling invalidates publication review (M5/M23).

**W1B-M6 — Detail-budget honesty.** Phenom, Oracle, Taleo, UltiPro
are detail-required: 10-field DEP-C-16 v1 declarations
(`detail_budget_class`, convergence ⌈N/20⌉ runs minimum **estimated**)
mandatory; Oracle's declaration states detail endpoint unverified
until its bounded live probe succeeds. CSOD/Zoho declare
listing-inline with sample evidence. Reject: Track C extraction
discovers description gaps after shipment.

**W1B-M7 — Session state containment (Taleo).** Cookies host-scoped,
session bootstrapped per run, no credential/token persistence, CSOD
JWT never logged/stored (redaction A24). Reject: credential leakage
into logs/evidence.

**W1B-M8 — Acceptance A1–A24 unchanged, facet additions.** A3 oracle
arithmetic includes facet-sum reconciliation; A2 pagination proves
past-cap enumeration on a synthetic >cap fixture; A15 contract tests
mandatory for CSOD bootstrap shape, Workday CXS, Phenom `/widgets`,
Taleo session flow (undocumented surfaces). Guard-counted DB tests:
parametrized module +2/platform (**estimated** +14 → 291; re-measure,
cumulative operator patch per cycle — the prepared 247→277 patch is
Wave 1a's and lands at Step 6 first).

**W1B-M9 — Preservation cadence.** Milestone pushes to the dedicated
branch at each independently verified slice (secret scan, blob
verification, labelled WIP until verified); integration push only
after Step 6 queue clears and wave gates pass; S1 dispatched by
Uzair only. Reject: unpreserved enterprise work under token pressure.

## 5. Recommendations (accept = benefit; reject = cost)

**W1B-R1 — Two-template sequencing.** Slice 1: CSOD (total-oracle
enterprise template) + Workday (facet-split template). Slice 2:
Oracle (reuses facet-split) + Phenom (facet-sum + JSON-LD detail).
Slice 3: Taleo (session template, isolated). Zoho/UltiPro code +
fixtures in parallel with Slice 2, live labels gated. Accept:
template defects surface on 2 connectors, not 7. Reject (all-parallel):
facet-split bugs replicated 3× before detection.

**W1B-R2 — Phenom system-of-record rule.** Where `applyUrl` host is a
covered downstream ATS, Phenom occurrences dedup under the downstream
connector's canonical job (discovery-layer attribution recorded).
Accept: no double-counted employers. Reject: duplicate canonical jobs
for Phenom-fronted Workday tenants.

**W1B-R3 — Large-tenant benchmark tenants.** Pick one >2,000-posting
Workday tenant and one >10,000-posting Oracle tenant (or synthetic
>cap fixtures if no public tenant qualifies) for facet-split proof +
15 s budget measurement. Accept: cap behaviour measured, not assumed.
Reject: facet-split ships unproven at exactly the scale it exists for.

## 6. Optional suggestions

**W1B-O1 — Taleo TBE probe.** One bounded probe of a
`{slug}.tbe.taleo.net` tenant to size the separate-adapter question.
Cost: ≤10 requests; benefit: Wave 3 scoping evidence. Not required
for Wave 1b acceptance.

**W1B-O2 — Oracle detail retry window.** If the detail endpoint resets
again under live bounds, ship Oracle DOCUMENTED for detail (listing
live-verified) rather than blocking the wave. Cost: delayed
description coverage; benefit: wave not hostage to one endpoint.

## 7. Family assignments & file ownership

Coordinator owns: registry, URL policies, parametrized DB tests,
`docs/platforms.md`, coverage migration, checkpoint/register,
operator patch prep, integration. Zero edits to `db/ingestion.py`
(M11). Families own only their connector module, offline tests,
fixtures, evidence pack:

- **G1 (total-oracle enterprise):** CSOD, Oracle.
- **G2 (facet POST):** Workday, Phenom.
- **G3 (session):** Taleo.
- **G4 (robots-gated pair):** Zoho, UltiPro (code/fixtures now; live
  verification gated on U-D3).

Shared facet-split helper lands in Slice 1 (Workday) as coordinator-
reviewed shared code before Oracle reuses it (ponytail: one engine,
two parameterisations; no per-platform forks).

## 8. Verification & preservation plan

Per connector: A1–A24 (W1B-M8 additions), live verification under M10
bounds (≤3 tenants, ≤150 requests/platform, robots-first, stop on
429/challenge/auth) with R3 evidence packs incl. facet arithmetic.
Wave end: full disposable-PG16 regression, PG17 parity via S1 leg,
Ruff/Mypy strict, coverage migration upgrade/downgrade/re-upgrade
(explicit revisions), collection re-measured (**estimated** 291),
benchmark bound (15 s or deferral-counter proof; large-tenant facet
walks measured). Preservation: milestone snapshot pushes to
`ji-2026-12-08-03-remaining67` (blob-equality hard stop); integration
after Step 6 (A→B→E queue) with one cumulative operator guard patch;
S1 both legs green = wave acceptance. Rollback: disabled-by-default —
registry removal + migration downgrade + guard patch back.

## 9. Outstanding decisions

- **U-D3 (gating):** Zoho + UltiPro robots/ToS policy. Options:
  (a) permit bounded live verification on the public JSON/search paths
  with recorded robots reading → both can reach live-verified;
  (b) defer → both ship DOCUMENTED, wave completes 5 LV + 2 DOC;
  (c) restrict to sitemap/HTML routes → re-scope G4 (complexity up,
  proof down). Recommendation: (b) now, decide (a)/(c) with F's M23
  per-platform checklist evidence — Wave 1b is not blocked either way.
- **U-D8 (new):** Wave 1b start timing vs Step 6. Recommendation:
  approve now; code develops in parallel on the D branch;
  coverage-migration creation + integration wait for Step 6 (W1B-M1).
  Alternative: start only after Step 6 lands (serial, slower).
- **U-D9 (new):** Phenom system-of-record rule (W1B-R2) — accept as
  stated, or treat Phenom as independent source (duplicate-canonical
  risk accepted). Coordinator recommends accept R2.

Coordinator-resolvable: checkpoint section numbers at integration,
facet-helper placement, tenant selection within M10 bounds.

## 10. Final prompt — JI-PROMPT-2026-12-08-08

> **JI-PROMPT-2026-12-08-08 — Wave 1b Enterprise-API Connectors (7
> platforms)**
> Baseline: Wave 1a preserved @ `200bd4c6` (local `5d1ddae`); Step 6
> integration state re-read at wave start. Worktree
> `repo-ji03-connectors`, branch `ji-2026-12-08-03-remaining67`.
> Mandatory skills: @ponytail, @karpathy-guidelines, @supabase,
> @supabase_postgres_best_practices (report any unavailable; fetch
> Supabase changelog before implementing). One coordinator, families
> G1–G4, narrow commits, checkpoint + register maintained, README in
> every new folder.
> Scope (7 platforms; discovery specs are the contract; sequencing
> W1B-R1): Slice 1 CSOD + Workday; Slice 2 Oracle + Phenom; Slice 3
> Taleo; G4 Zoho + UltiPro code/fixtures in parallel, live labels
> gated on U-D3. Acceptance A1–A24 with W1B-M2 facet arithmetic,
> W1B-M3 tenant validation, W1B-M4 POST semantics + Gate 1B limiter
> verification, W1B-M6 DEP-C-16 v1 declarations, M10 live bounds.
> Verification: per-connector suites; wave-end PG16 regression; PG17
> via S1; coverage migration centrally allocated after Step 6
> (W1B-M1); collection re-measured; benchmark bound incl. >cap facet
> walks. Preservation: milestone pushes to the dedicated branch
> (blob-verified); integration serialized after Step 6; one
> cumulative operator guard patch; S1 by Uzair only.
> Prohibited: hosted migrations/activation/publication, Vercel
> changes, main/PR, frontend, tokens, robots bypass, scope beyond
> the 7 named platforms, Taleo TBE adapter, claim-path/ingestion
> changes owned by Tracks B/E/C.
> Handoff: per-connector verdict table with oracle split and facet
> arithmetic, coverage counts (implemented X/78, live-verified subset
> named), measured inflow for Track E, defect register updates,
> Wave 2 decision.

## 11. Approval ask

Uzair approves JI-PROMPT-2026-12-08-08 as drafted (with U-D8 parallel
start and W1B-R2), approves with U-D3 option (a) or (c), or directs
changes. Execution starts at the wave-start gate (Step 6 state
re-read); no Wave 1b code exists yet.

## Skipped / not checked

- No live requests made; endpoint liveness, Oracle detail endpoint,
  and tenant availability today are **not measured**.
- Specs read at summary level for this packet; line-by-line spec
  audit happens per family at build time (A1 spec-exactness).
- Wave 1a remote blob state taken from the assignment baseline
  (`200bd4c6`, 178/178); not independently re-fetched this run.
- Risks: facet-split defects at scale (mitigated W1B-R3); Phenom
  unstable totals downgrading FULL claims; Taleo session fragility
  across tenants; CSOD crawl-delay vs 15 s budget on large tenants
  (deferral counters must prove bounded behaviour); B limiter
  migration landing position may renumber the Wave 1b coverage
  migration (protocol handles it).
