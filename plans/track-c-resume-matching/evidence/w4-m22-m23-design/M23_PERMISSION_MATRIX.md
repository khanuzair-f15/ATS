# M23 — Restricted-source permission matrix (Track C W4, Gate-1 input)

**Prompt:** JI-PROMPT-2026-12-08-05 (final approval 2026-12-08 01:07 IST), M23.
**Status:** draft matrix for Gate 1 freeze + Track F acknowledgement.
Documentation only — no collection, derivation, or live requests performed.
**Rule governing this draft (M23):** permission to *collect, derive, and
internally retain* description-derived skill evidence is separate from
permission to *publish or use* it. Where permission is absent or uncertain,
extraction fails closed: no derivation or retention beyond what the matrix
permits, and the coverage limitation is labelled honestly.
**Sources read:** -05 review M2, M10, M19, M23, §7; Track F review
(JI-PROMPT-2026-12-08-04) §3 items 4–5, §6 item 4, approval amendments
(6)–(8); investigation reports §1 (platform facts, §1.2 cost, blockers);
cross-track register DEP-C-17/21/22, DEP-C-15/16; Phase H coverage facts as
carried in the -05 review §1 and Track F review §1.
**Skills applied:** @ponytail (matrix classes only as fine as evidence
supports; no per-platform invention), @karpathy-guidelines (assumptions and
uncertainties explicit), @supabase (no live access; disposable-only framing).

---

## 0. How to read this matrix

**Columns** (M23's four distinct questions, per source class):

- **Collect** — fetch the description (listing payload or per-job detail)
  for skill purposes. (Metadata collection for listing/search is governed
  by existing publication review; this column governs the
  description-for-skills fetch, including skill-motivated detail fetches
  under the shared 20/run budget, M5/M10.)
- **Derive** — run skill extraction over the fetched description.
- **Retain** — store per-occurrence skill evidence + derived arrays
  internally (Architecture D), beyond the transient description window.
  Descriptions themselves remain transient (migration 0016) under every cell.
- **Publish/use** — two-key eligibility for matching (M2): the evidence may
  enter derived unions, rarity weights, candidate generation, and every
  observable match output.

**Cell values:** `permitted` / `not permitted` / `uncertain`. Every
`uncertain` cell **defaults to fail-closed** (no-derive / no-retain /
no-collect-for-skills as applicable) until Track F evidence resolves it
(§5). `permitted` requires cited Track F evidence, never technical
feasibility: live-verified connectors prove fetching *works*, not that it
is *permitted* for skill derivation/retention.

**Decision owners:** Track F owns ToS/robots/publication-review evidence
and the acknowledgement of this matrix (DEP-C-22); Uzair owns per-source
publication approvals (U-03) and policy decisions (robots policy, tokens);
Track C owns the matrix draft, fail-closed implementation, and coverage
labelling; Track D owns per-connector route declarations for the remaining
67 (DEP-C-16) that this matrix's route-type classes consume.

**Current global facts (confirmed):** hosted revision 0021, extraction off,
**zero publication approvals** (deny-by-default intact) — therefore
Publish/use is `not permitted` for every class today, independent of
collect/derive/retain outcomes. Per-source ToS/robots reviews and the P8
kill-switch test are outstanding (Track F §3 item 4); Greenhouse packs for
the hosted sources (figma, boulevard) are prepared but not yet reviewed to
approval. **P2 documentary review complete 2026-12-08 (Track F WS-E, JI-PROMPT-2026-12-08-06): no cell flips for figma or boulevard — both remain `restricted_no_retain`** (see §1.1a). Robots-restricted routes (Zoho, UltiPro, Paycom, SmartRecruiters
API host question) stay disabled pending policy. Comeet is live-blocked
without a publisher token and fails closed.

**Platform facts (investigation §1, Phase H):** 11 of 78 platforms
implemented — Greenhouse verified; Ashby, Breezy HR, Lever, Manatal,
Personio, Pinpoint, Recruitee, SmartRecruiters, Workable live-verified;
Comeet implemented, live-blocked (no publisher token). 9 of 11 carry
descriptions in the listing; **Breezy HR and SmartRecruiters need per-job
detail** (20/run maximum, D-5; ~25 runs per 500-job board, best-case —
M25 governs realistic convergence). Outstanding: 67 platforms (47 ATS +
20 job boards). No platform offers updated-since/webhooks (confirmed), so
permission grants converge via normal full-diff refresh.

---

## 1. The matrix

Evidence shorthand: **[F§3.4]** Track F §3 item 4 (kill-switch + ToS/robots
before any publication approval); **[F§6.4]** Track F §6 item 4
(publication-readiness pack: P8 test, Greenhouse checklists, robots brief
for Zoho/UltiPro/Paycom/SmartRecruiters API host, Comeet token brief);
**[I§1.2]** investigation §1.2 platform cost; **[R-17]** register DEP-C-17;
**[R-22]** register DEP-C-22; **[M2]** two-key default-none; **[M10]** 20/run
maximum + source restrictions. "Owner" names who resolves the cell.

### 1.1 Listing-description ATS platforms (implemented, accessible)

Scope: Greenhouse, Ashby, Lever, Manatal, Personio, Pinpoint, Recruitee,
Workable (8 platforms; descriptions in listing payload, zero marginal
requests [I§1.2]). Comeet is listing-type by architecture but token-blocked;
it is row 1.5, not this row.

| Column | Value | Evidence / basis | Owner to resolve |
|---|---|---|---|
| Collect | **uncertain** → fail-closed (no skill-purpose reliance until resolved; listing fetches for metadata continue under existing disabled-extraction posture) | Connectors live-verified (feasibility) [I§1.2]; ToS/robots evidence outstanding [F§3.4][F§6.4][R-17]. Greenhouse (figma, boulevard) packs prepared — closest to resolvable, still unapproved | Track F (per-source checklists); Uzair (U-03 context) |
| Derive | **uncertain** → **no-derive** | No Track F derivation-rights evidence recorded for any listing platform [R-22]; M19 extract-for-all semantics are conditional on this cell [M23] | Track F acknowledgement (§4 QF-01/02) |
| Retain | **uncertain** → **no-retain** (`restricted_no_retain`) | Retention of derived evidence unaddressed by prepared packs (packs address publication) [F§6.4][R-22] | Track F acknowledgement (§4 QF-01/02) |
| Publish/use | **not permitted** | Zero approvals, two-key default-none [M2]; U-03 per-source decision outstanding [F§3.4] | Uzair per source key (U-03) |

Gate-3 consequence: until Track F acknowledges derive+retain for a named
listing source, Gate 3 must not rely on retained evidence for that source;
its occurrences carry `restricted_no_retain` (§3) and matching excludes
them (which zero approvals already guarantee — the matrix makes the
*retention* prohibition explicit so evidence is never stockpiled ahead of
rights).

#### 1.1a Greenhouse tenants figma + boulevard — P2 outcome (2026-12-08, Track F WS-E)

Documentary review complete for each tenant independently; **no M23 cell flips; both remain `restricted_no_retain`** (collect/derive/retain blocked; publish/use not permitted). Evidence: `integration/evidence/track-f-phase2-2026-12-08/ws-e-source-permission/` — `P2_RECORD_FIGMA.md` (477ce03f…), `P2_RECORD_BOULEVARD.md` (f7ef11c0…), `SHARED_GREENHOUSE_EVIDENCE.md` (e3c0962a…), `CLARIFICATION_BRIEFS.md` (08cdf0b0…), `P4_DRY_RUN_REQUEST.md` (b6c6babf…).

| Layer | Finding (record level) | Cell effect |
|---|---|---|
| Greenhouse platform | Resolved at record level: robots pass measured 2026-12-08; no published numeric rate limit; no imposed attribution phrasing | None alone — employer layer still governs |
| Figma (employer) | AUP clause (j) prohibits systematically extracting/aggregating "Figma content"; scope over Greenhouse-hosted postings ambiguous | Collect/derive/retain stay blocked (adverse/ambiguous) |
| Boulevard (employer) | Client Terms (14)/(15) + AUP §8 similarly Platform-scoped | Collect/derive/retain stay blocked (adverse/ambiguous) |
| Retention-after-withdrawal | Not measured | Purge default governs — provenance design must implement purge-on-withdrawal for these cells (QF-10 table) |

Next steps (not C-controlled): clarification/permission briefs prepared for Greenhouse, Figma, Boulevard — **sending needs Uzair approval** (Track F item; no C action); P4 dry-run request prepared, **execution separately gated**. C consequences: Gate 2 captures exclude figma/boulevard retained evidence (fixture/synthetic unaffected); V1 real-description support from Greenhouse tenants = 0 permitted (report not measured where support insufficient); Gate 3 retained-evidence scope honestly empty for both sources (schema proceeds deny-by-default; coverage labels state 0 permitted Greenhouse tenants); D-2 coverage scenarios: Greenhouse tenants contribute 0 retained-evidence volume until a future re-acknowledgement (partial-coverage scenarios exclude them).

### 1.2 Detail-required: Breezy HR

Scope: Breezy HR (live-verified; per-job detail fetch required [I§1.2]).

| Column | Value | Evidence / basis | Owner |
|---|---|---|---|
| Collect (detail) | **uncertain** → fail-closed | Detail endpoint ToS/robots + cadence/volume acceptance outstanding; 20/run is a maximum further constrained by source restrictions certified in publication review [M10][F§3.4]; skill detail fetches share the pay-enrichment budget/limiter (M5) | Track F (§4 QF-03); Track B (budget/limiter contracts) |
| Derive | **uncertain** → **no-derive** | As §1.1 derive; detail-derived evidence has no separate rights evidence [R-22] | Track F |
| Retain | **uncertain** → **no-retain** | As §1.1 retain [R-22] | Track F |
| Publish/use | **not permitted** | Zero approvals [M2] | Uzair (U-03) |

### 1.3 Detail-required: SmartRecruiters (incl. API-host robots question)

Scope: SmartRecruiters (live-verified; per-job detail required [I§1.2]).
Two distinct questions must not be conflated: (a) the API-host robots
policy (U-03, Track F robots brief), and (b) detail cadence/volume. The
Phase H wrong-identifier risk (closure-guard mitigated) is a correctness
matter for derivation quality, not a permission cell; it is recorded here
so Gate 1 does not mistake a permission grant for derivation readiness.

| Column | Value | Evidence / basis | Owner |
|---|---|---|---|
| Collect (detail) | **uncertain — blocked on named decision** → fail-closed | SmartRecruiters API-host robots decision outstanding [F§6.4][R-17]; route stays disabled for skill purposes until the brief is decided | Uzair via Track F brief (§4 QF-04) |
| Derive | **uncertain** → **no-derive** | No derivation-rights evidence; additionally derivation must wait for identifier-correctness confidence per connector verification | Track F + Track C (correctness) |
| Retain | **uncertain** → **no-retain** | As §1.1 [R-22] | Track F |
| Publish/use | **not permitted** | Zero approvals [M2] | Uzair (U-03) |

### 1.4 Robots-restricted: Zoho, UltiPro, Paycom

Scope: platforms whose extraction routes are robots-restricted and stay
disabled pending a policy decision (standing constraint, -05 §7; Track F
robots-policy brief [F§6.4]). These platforms are among the outstanding 67
for connector purposes; the matrix records their skill-permission state
now so no connector work assumes otherwise.

| Column | Value | Evidence / basis | Owner |
|---|---|---|---|
| Collect | **not permitted** (current policy) | Robots-restricted routes stay disabled pending policy [F§6.4]; no compliant route evidenced | Uzair policy decision (§4 QF-05) |
| Derive | **not permitted** | No permitted collection ⇒ no derivation; deriving from any legacy/fixtures capture for production evidence also not permitted until policy + evidence | Uzair / Track F |
| Retain | **not permitted** | As derive | Uzair / Track F |
| Publish/use | **not permitted** | Zero approvals [M2] | Uzair (U-03) |

`not permitted` (not `uncertain`) is deliberate: a standing disablement is
a decision in force, not missing evidence. Revisiting it requires the
§4 QF-05 policy decision plus fresh ToS/robots evidence; until then
fail-closed and not-permitted coincide operationally but differ in audit
meaning (policy vs evidence gap).

### 1.5 Token-blocked: Comeet

Scope: Comeet (implemented; live-blocked, no publisher token, fails
closed [I§1 blockers]; token-acquisition brief in Track F pack [F§6.4]).
Unapproved token creation is prohibited; token acquisition is itself a
decision.

| Column | Value | Evidence / basis | Owner |
|---|---|---|---|
| Collect | **not permitted** | No authorized access route exists (no publisher token); no collection without token + terms | Uzair (token decision, §4 QF-06); Track F (brief) |
| Derive | **not permitted** | No lawfully collected descriptions to derive from | — (follows Collect) |
| Retain | **not permitted** | As derive | — |
| Publish/use | **not permitted** | Zero approvals [M2] | Uzair (U-03) |

If a token is acquired, all four cells re-enter as `uncertain` and resolve
only via token-terms evidence (including whether terms permit derivation
and post-termination retention — §2 withdrawal rule depends on it).
Description availability (listing vs detail) for Comeet is to be confirmed
at that point via the Track D declaration discipline; this draft does not
assume it.

### 1.6 Remaining-67 ATS platforms, by route type

Scope: 47 outstanding ATS platforms. Per-platform facts do not exist yet;
Track D specs must declare listing-vs-detail description availability per
connector (DEP-C-16, currently a gap: Wave 1a platforms undesignated).
The matrix therefore defines route-type classes; a platform inherits its
class defaults until Track D declaration + Track F evidence move it.
Connector *implementation* (code, fixtures, disposable tests) is Track D
scope and is not governed by this matrix; live skill-purpose collection,
derivation, and retention are.

| Class | Collect | Derive | Retain | Publish/use | Resolution path |
|---|---|---|---|---|---|
| **R67-A** Listing-API (official API/feed carries description in listing) | uncertain → fail-closed | uncertain → no-derive | uncertain → no-retain | not permitted [M2] | Track D declaration (listing) + Track F per-source ToS/robots/derivation checklist (§4 QF-07) |
| **R67-B** Detail-required (official route, per-job detail fetch) | uncertain → fail-closed | uncertain → no-derive | uncertain → no-retain | not permitted [M2] | As R67-A + detail cadence/volume acceptance inside 20/run + Track B limiter (M5/M10) |
| **R67-C** HTML / robots-sensitive (no official API; web route) | uncertain → **no-collect for skills** (stricter default: collection itself needs robots/ToS evidence before any skill-purpose fetch) | uncertain → no-derive | uncertain → no-retain | not permitted [M2] | Track F robots/ToS evidence standard for web routes (§4 QF-07); Zoho/UltiPro/Paycom precedent (§1.4) applies until evidence distinguishes a platform |
| **R67-D** Auth/token-gated (partner programme, publisher token, credentialed API) | not permitted until token authorized | not permitted (follows Collect) | not permitted (follows Collect) | not permitted [M2] | Token decision + terms evidence (Comeet precedent §1.5); cells re-enter as uncertain post-token |

### 1.7 Job-board platforms

Scope: 20 outstanding job-board platforms (all outstanding). Boards
aggregate third-party employer postings; derivation/retention rights may
involve both board terms and underlying content rights. No
platform-specific evidence exists today; this class must not inherit ATS
assumptions.

| Column | Value | Evidence / basis | Owner |
|---|---|---|---|
| Collect | **uncertain** → fail-closed | No board ToS/robots evidence; aggregation model unexamined [R-22] | Track F (§4 QF-08) |
| Derive | **uncertain** → **no-derive** | Derived-data rights over aggregated postings unaddressed | Track F |
| Retain | **uncertain** → **no-retain** | As derive | Track F |
| Publish/use | **not permitted** | Zero approvals [M2] | Uzair (U-03) |

### 1.8 Headline counts

Counting classes as matrix rows (7 rows; R67 split into 4 sub-rows = 10
row-units × 4 columns = 40 cells):

- **Permitted: 0 cells.** No collect/derive/retain cell has Track F
  evidence sufficient to record `permitted` today; every Publish/use cell
  is `not permitted` under zero approvals.
- **Not permitted: 19 cells** (Publish/use ×10; §1.4 ×3 additional;
  §1.5 ×3 additional; R67-D ×3 additional).
- **Uncertain (fail-closed): 21 cells** (all remaining collect/derive/
  retain cells).

This is the honest Gate-1 starting point: the matrix's value is that every
uncertain cell names its resolver and decision question (§4), and Gate 3
relies on retained evidence only for classes Track F has acknowledged by
then. Implementation on disposable corpora (fixtures, synthetic data,
Greenhouse/Ashby captures already held for V1 labelling under R1) proceeds
without live permission because it derives/retains no production
restricted-source evidence; Gate 1 should confirm that boundary explicitly
(§4 QF-09).

---

## 2. Withdrawal rules (purge vs quarantine-to-ineligible)

Two withdrawal mechanics, frozen per class in Gate 1:

- **Quarantine-to-ineligible:** occurrence evidence rows retained, flagged
  ineligible (`restricted_retain_no_use`); derived unions recomputed
  without them; weights epoch invalidated per M22 (suspect → unsafe iff
  `df`/`N` differ); evidence may re-enter eligibility on re-grant without
  refetch (Architecture D grant semantics, M3/M19). Lawful only while
  *retain* permission survives.
- **Purge:** occurrence `skill_ids` evidence deleted; unions recomputed;
  M22 epoch invalidation as above; purge audit record written (counts,
  hashes, trigger ref — no skill content, no descriptions). Purged
  evidence never resurrects: re-grant converges by fresh permitted
  collection/derivation under M19/M25. Track E tombstones retain no skill
  evidence under either mechanic; a tombstoned posting rejoining after
  purge starts from `restricted_no_retain`/`permitted`-pending state, never
  from purged arrays.

Mechanics common to both: the withdrawal transaction stale-marks affected
canonical jobs and suspect-marks weights epochs in the same transaction
(M17 + M22 §4.2 lock order); purge execution is a fenced async worker
(idempotent, resumable; provenance `failed` until recompute succeeds,
jobs absent from matching meanwhile); completion is verified by
re-running the M22 differential oracle (D1/D3) scoped to the withdrawn
source — residual influence of any kind fails the withdrawal.

| Withdrawal event | Default mechanic | Rationale / exception |
|---|---|---|
| Skill-approval revoke (publish/use withdrawn; derive/retain permission intact) | **Quarantine** | Retain permission survives; re-grant without refetch is Architecture D's purpose (M3). M22 epoch invalidation still applies in full |
| Metadata-approval revoke (publish/use withdrawn) | **Quarantine** | As above; metadata re-grant + standing skill approval restores eligibility by recompute |
| Derive/retain permission withdrawn (ToS change, Track F evidence reversal, rights-holder objection) | **Purge** | Retention itself is no longer permitted; quarantine would perpetuate the violation |
| Collect permission withdrawn prospectively (stop fetching; retain terms silent on existing evidence) | **Quarantine existing, no new derivation**, pending Track F reading of terms | Silence ≠ retroactive retain withdrawal, but fail-closed bars new derivation; if Track F reads terms as retroactive, escalate to Purge (decision recorded) |
| Robots-policy tightening / route disablement (incl. §1.4 confirmation) | **Purge** any skill evidence derived via the route (today: none exists) | Route was never permitted for skills; retained derivatives have no basis |
| Token loss/revocation (Comeet, R67-D) | **Purge**, unless token terms explicitly permit post-termination retention (Track F evidence required) | Fail-closed default; terms, not convenience, decide |
| Job-board terms withdrawal | **Purge** | Aggregated-content rights are the fragile link (§1.7); quarantine only with explicit Track F evidence that retention survives |
| Source-class reclassification (e.g. R67-C platform gains official API → R67-A) | No withdrawal; cells re-resolve via §4 QF-07 path | Reclassification is a grant-direction event; existing `restricted_no_retain` state converges under M19/M25 from acknowledgement |

Every withdrawal also records: trigger ref, mechanic applied, affected
occurrence/job counts, epoch outcome (unsafe/cleared), oracle re-run
result. Withdrawal execution ownership: Track C implements mechanics;
Track F decides mechanic where terms interpretation is needed; Track E
confirms tombstone interaction (register proposal §6).

---

## 3. Coverage-labelling states

### 3.1 Occurrence-level: extraction state × permission basis

Each occurrence carries two orthogonal fields (Gate 3a schema):

- `extraction_state` (M19): `pending`, `success` (incl. `none_recognized`
  = success with empty array), `failed`, `budget_deferred`, `unavailable`,
  `outdated`; plus admission-deferred / tombstone-only labelling (M10,
  Track E).
- `permission_basis` (M23, frozen values): `permitted`,
  `restricted_retain_no_use`, `restricted_no_retain`.

Interaction rules:

| Permission basis | Extraction behaviour | Occurrence label (reporting) |
|---|---|---|
| `permitted` | M19 state machine runs normally; skip rule applies | M19 state as-is (`success`, `none_recognized`, `failed`, …) |
| `restricted_retain_no_use` | Derivation + retention proceed (extract/store); evidence excluded from unions/weights/candidates | `retained_ineligible` + M19 sub-state (e.g. `retained_ineligible/success`); never counted as match coverage |
| `restricted_no_retain` | **Derivation not attempted.** `extraction_state` recorded as `unavailable` with reason `permission_no_retain`; not retryable on refresh (retry only on permission change — repeated prohibited attempts must not occur); skip rule never marks it covered | `permission_blocked_no_retain` |

Transitions: permission grant moves `restricted_no_retain` →
`restricted_retain_no_use` or `permitted` and re-eligibilizes extraction
(state → `pending`, convergence under M19/M25 from the grant, riding
normal refresh since descriptions are transient). Permission withdrawal
moves occurrences per §2 (quarantine → `restricted_retain_no_use` with
evidence intact; purge → `restricted_no_retain` with evidence deleted).
Two-key approval changes move publish/use eligibility without changing
`permission_basis` derive/retain values — the fields are independent by
design (M23's core distinction).

### 3.2 Job-level coverage derivation

Canonical-job coverage derives from its live occurrences (M19: job-level
state derives from occurrence states for honest labelling; RM-18: matching
is additive, general search unchanged). Precedence (first matching rule
wins; Gate 1 freezes):

1. `match_eligible` — ≥1 occurrence contributes to a provenance-current
   derived union (two-key eligible, `permitted`, extraction `success`
   incl. non-empty, live, apply URL). Job may appear in matching.
2. `covered_no_skills` — eligible occurrences exist, all `none_recognized`
   (provenance-current empty union). Honest zero; job absent from matching
   (no skills to match), counted as covered, never as failure.
3. `retained_ineligible_only` — evidence retained but no occurrence is
   publish/use-eligible (quarantine or awaiting two-key grant).
4. `permission_blocked` — no retained evidence and ≥1 occurrence
   `permission_blocked_no_retain`, with no retryable extraction state
   outstanding. Labelled as permission limitation, never as extraction
   failure.
5. `extraction_in_progress` — any occurrence `pending` /
   `budget_deferred` / retryable `failed` / `unavailable` (detail pending)
   / `outdated`, and rules 1–4 do not apply. Sub-label carries the M19
   state mix + convergence expectation (M25 assumptions stated).
6. `no_description_route` — platform provides no description route and
   `description_hash` is null (M19 terminal-for-this-hash `unavailable`).
7. `never_match_eligible` — admission-deferred / tombstone-only (M10/Track
   E states); explicit, never silently merged into rule 5.

Matching serves only rule 1 with provenance-current (M17). Coverage
reporting (Gate 5 + final report) states counts per job-level state and
per source class, with permission-blocked share reported separately from
extraction-failure share. Presenting rules 3–7 as coverage, or rule 4 as
extraction failure, fails Gate 5 labelling review (M23 honest-labelling
requirement). Mixed-version jobs (`outdated` occurrences under a dict
bump) follow rule 5 until re-extraction converges; M16 mixed-version
semantics (pinned-version candidates only) govern matching meanwhile.

---

## 4. Track F decision questions (acknowledgement required before Gate 3)

Each question names options and consequences. **Gate-3 blocking scope:**
Gate 3 may rely on retained evidence only for source classes whose
derive+retain cells Track F has acknowledged as `permitted` (or
`restricted_retain_no_use` where retention-without-use is the acknowledged
basis). Unanswered questions leave their classes fail-closed
(`restricted_no_retain`); Gate 3 proceeds for acknowledged classes only,
with coverage labels stating the limitation. Track F acknowledgement is
recorded per question (register DEP-C-22 refinement, §6).

**QF-01 — Greenhouse hosted sources (figma, boulevard): does the prepared
pack evidence suffice for collect/derive/retain, separately from U-03
publish/use?**
Options: (a) acknowledge derive+retain permitted, publish/use still U-03 —
Gate 3 may retain Greenhouse evidence, matching stays dark until two-key
grant; (b) acknowledge collect only, derive/retain uncertain — occurrences
`restricted_no_retain`, extraction hook skips derivation for Greenhouse;
(c) evidence insufficient — all cells stay fail-closed, pack gaps listed.
Consequence: (a) enables Architecture D grant semantics for the only
hosted sources; (b)/(c) defer Greenhouse skill coverage to a later grant
convergence cycle (M25 cost stated).
**P2 outcome (2026-12-08): option (c) in effect** — documentary review
complete, evidence insufficient to flip any cell; platform layer resolved
at record level, employer layers adverse/ambiguous (§1.1a). Clarification
briefs prepared (sending needs Uzair approval); P4 dry-run prepared,
execution separately gated. QF-01 remains open pending clarification
responses / P4.

**QF-02 — Non-Greenhouse listing platforms (§1.1 remainder): evidence
route?**
Options: (a) per-platform checklists mirroring QF-01; (b) class-level
evidence standard (common ATS API terms pattern) + per-platform
exceptions; (c) defer all to post-Gate-3 waves. Consequence: (a) slowest,
strongest; (b) faster, requires Track F to state why class evidence binds
each platform; (c) Gate 3 retention scope = Greenhouse only (if QF-01(a)).

**QF-03 — Breezy HR detail route: ToS/robots + cadence acceptance?**
Options: (a) acknowledge detail collect/derive/retain within 20/run
shared budget + Track B limiter; (b) acknowledge with stricter cadence cap
(value stated; M25 convergence bound recomputed); (c) not acknowledged —
Breezy occurrences `restricted_no_retain`, coverage labelled
permission-blocked. Consequence: (b) directly lengthens Breezy convergence;
M25 model must use the acknowledged effective slots/run.

**QF-04 — SmartRecruiters API-host robots (U-03): interpretation?**
Options: (a) API host robots permit the connector's API route (evidence
cited) — cells re-resolve as QF-03; (b) robots restrict the route —
collect `not permitted`, class joins §1.4 posture; (c) ambiguous —
remain fail-closed, compliant-route investigation scoped (official API
terms, partner route). Consequence: (b)/(c) keep SmartRecruiters skill
coverage at zero with honest labels; (a) still requires detail cadence
acceptance + identifier-correctness confidence before derivation.

**QF-05 — Zoho / UltiPro / Paycom robots policy?**
Options: (a) remain disabled (confirm §1.4); (b) pursue compliant routes
per platform (official APIs/partnerships) with fresh evidence; (c)
differentiate (decide per platform). Consequence: (a) permanent honest
zero for these platforms until revisited; (b)/(c) move platforms to
R67 classes with QF-07 resolution path. No option permits scraping past
robots restrictions.

**QF-06 — Comeet token: pursue, defer, or drop?**
Options: (a) pursue publisher token (Uzair approval to engage; terms
review incl. derive/retain + post-termination clauses before any
collection); (b) defer — Comeet stays `not permitted`, coverage zero;
(c) drop Comeet from skill scope. Consequence: (a) unblocks 1 of 11
platforms at token-terms risk; token terms decide §2 withdrawal default.

**QF-07 — Remaining-67 evidence standard (R67-A/B/C/D): what flips a
cell?**
Options: (a) per-connector Track D declaration + Track F checklist
(ToS/robots/derivation/retention/cadence) acknowledged per platform;
(b) route-class standards + per-platform exception review; (c) defer
R67 skill permission to Track D waves (Gate 3 scope = implemented 11
only). Consequence: (c) is the smallest Gate-3 scope and matches Track D
sequencing; (a)/(b) require Track F capacity per wave. R67-C additionally
needs the web-route robots standard stated.

**QF-08 — Job-board derivation/retention standard?**
Options: (a) per-board ToS review addressing aggregated-content
derivation + retention explicitly; (b) class standard (board terms must
expressly permit derived-data retention) + exceptions; (c) defer boards
entirely (skill scope = ATS only). Consequence: boards are 20 of 78
platforms; (c) caps skill coverage at ATS sources with labels stating so;
(a)/(b) without aggregated-content analysis risk retaining derivatives
the board cannot license.

**QF-09 — Disposable/fixture boundary confirmation?**
Confirm: Gate 2/3 development on fixtures, synthetic corpora, and
already-held captures (V1 labelling, R1) derives/retains no production
restricted-source evidence and needs no matrix permission; any *new* live
capture for labelling follows the matrix. Options: (a) confirm as stated;
(b) restrict captures further (scope stated). Consequence: (a) keeps V1
labelling unblocked during Gate 0/1; ambiguity here would stall Gate 2.

**QF-10 — Withdrawal defaults (§2) confirmation?**
Options: (a) adopt §2 table as frozen; (b) adopt with named exceptions
(per class/event); (c) stricter: purge on any publish/use revocation
(no quarantine). Consequence: (c) destroys re-grant-without-refetch
(Architecture D benefit) and forces full reconvergence after every
revocation; (a)/(b) preserve it where retain permission survives.

**QF-11 — Kill-switch scope for skills?**
Track F amendment (6) already requires disposable kill-switch verification
extended to search/detail/cursors/caches/extraction/republication, with
resume-matching exposure checked after Track C integration. Confirm:
(a) Track F kill-switch test includes M22 behaviours (epoch restart,
weights purge, cursor fail-closed) executed against Track C Gate 5
build; (b) Track C proves M22 behaviours in Gate 3b/5, Track F re-proves
integrated kill-switch at activation prep. Consequence: either way the
test exists before activation; (b) avoids duplicating Gate 3b proof
during preparation. Missing interfaces recorded as pending integration
checks, never passed (Track F amendment (6)).

**QF-12 — Cursor-secret + epoch-retention ownership?**
Track F owns production cursor-secret separation (DEP-C-21); Track C
proposes `kid` window 24 h + bundle definition (M22 §8) and servable
bounds (24 h, current+4, dict current+1; M22 §5). Options: (a) Track F
acknowledges Track C proposals, owns secret operations; (b) Track F
freezes different values (stated; Track C tests adopt them);
(c) defer values to Gate 1 joint freeze. Consequence: values affect
cursor test matrices (E8) and M18 storage; late changes re-open Gate 4
contract tests.

**QF-13 — Suspect-window contract acknowledgement?**
M22 §6.2 proposes page-1 503 during epoch recomputation (fail-closed
interruption, proposed p95 ≤ 5 s disposable). Options: (a) acknowledge;
(b) require page-1 to serve last-safe epoch for new sessions during
suspect window — **rejected by Track C**: last-safe epoch is precisely
the suspect one; serving it violates M22. Recorded so the rejection is
explicit. (c) acknowledge with different latency budget. Consequence:
(a)/(c) keep revocation immediate; availability cost is bounded
interruption, measured in Gate 5.

**QF-14 — Hosted privilege re-proof extension (DEP-C-20)?**
Skill/epoch tables need hosted privilege-matrix re-proof before hosted
adoption (post--05). Options: (a) Track F extends its §3 item 8 re-proof
to skill tables in the hosted-application pack; (b) separate pack.
Consequence: hosted adoption (outside -05) blocks on this either way;
recording now prevents the 0022–0024-scoped pack from being mistaken as
covering skill tables.

---

## 5. Fail-closed defaults (binding until evidence resolves)

1. Every `uncertain` collect cell: no skill-purpose fetch (detail fetches
   for skills do not consume the 20/run budget for that class; metadata
   collection posture unchanged).
2. Every `uncertain` derive cell: extraction hook does not run derivation
   for the class; occurrences record `permission_blocked_no_retain` (§3.1)
   — derivation is not performed "provisionally" and discarded, because
   transient derivation over restricted text is itself the act M23 gates.
3. Every `uncertain` retain cell: `restricted_no_retain`; no occurrence
   evidence rows, no derived-array contributions, no weights influence.
4. Publish/use: `not permitted` everywhere until Uzair's per-source U-03
   two-key grants; matrix acknowledgement never substitutes for U-03.
5. New platforms/classes enter at fail-closed defaults; no cell flips on
   connector implementation, live verification, or analogy to another
   platform without Track F evidence recorded against the cell.
6. Coverage labels (§3.2) report fail-closed classes as
   `permission_blocked`, in every coverage statement, including the final
   report. Aggregate coverage percentages must state the
   permission-blocked denominator exclusion explicitly or not be reported
   as percentages.

---

## 6. Proposed register updates (for coordinator integration — not edited here)

Exact row text proposed for `jobindex-cross-track-dependency-register-2026-12-08.md`.
Track C coordinator integrates; Track F coordinator confirms F-owned rows.

**DEP-C-22 refinement (replace status):**
> DEP-C-22 | M23 permission matrix (collect/derive/retain vs publish/use) | C drafts; F acknowledges per QF-01…QF-14 | Gate 1 → Gate 3 entry | W4 draft delivered 2026-12-08 (`w4-m22-m23-design/M23_PERMISSION_MATRIX.md`): 0 permitted / 19 not-permitted / 21 uncertain-fail-closed cells across 10 row-units; Gate 3 relies on retained evidence only for Track-F-acknowledged classes; unanswered QF questions leave classes `restricted_no_retain`

**DEP-C-17 refinement (split publish/use from derive/retain):**
> DEP-C-17 | Two-key publication approvals (U-03, publish/use only) | F item 4; Uzair decides | Gate 3 eligibility; launch | Packs ready (Greenhouse figma/boulevard); ToS/robots review + P8 kill-switch outstanding. Collect/derive/retain permission is DEP-C-22, not DEP-C-17 — U-03 grants never imply derivation/retention rights

**DEP-C-21 refinement:**
> DEP-C-21 | Production cursor secret / environment separation incl. `kid` bundle (MAC + fingerprint keys) + rotation window | F correction 7; C proposes values (M22 §8: 24 h window) | Gate 4 cursor contract | F owns operations; joint freeze at Gate 1 (QF-12); emergency-rotation procedure is F-owned

**New rows:**

> DEP-C-26 | M22 epoch-retention policy: servable window + count cap + dict retention values; suspect-window contract + recomputation latency budget | C proposes (M22 §§5–6); F acknowledges (QF-12/13) | Gate 1 freeze; Gates 3b/4/5 tests | Proposed: 24 h window, current+4 epochs, dict current+1, page-1 503 during suspect; values unmeasured until Gate 5
>
> DEP-C-27 | Per-class M23 permission decisions QF-01…QF-10 (derive/retain acknowledgements) | F acknowledges; Uzair decides QF-04/05/06 policy items | Gate 3 entry per class | All outstanding; classes fail-closed until acknowledged; Gate 3 scope = acknowledged classes only
>
> DEP-C-28 | Withdrawal execution (purge/quarantine mechanics + oracle re-run) | C implements; F decides terms-interpretation cases; E confirms tombstone interaction | Gate 3b tests; activation | Defaults proposed in M23 §2 (QF-10); tombstone skill-evidence exclusion to confirm with E
>
> DEP-C-29 | Kill-switch skill-exposure verification (M22 restart/weights/cursor behaviours under de-publication) | F amendment (6); C proves in 3b/5 | Gate 5; F activation prep | Ownership split proposed QF-11; missing interfaces = pending integration checks, never passed
>
> DEP-F-04 | Matching-workload + skill-table extensions to F packs (V6 workloads DEP-C-19; privilege re-proof DEP-C-20; QF-14) | F pack; C supplies specs Gate 1 | Hosted adoption (post--05) | Recorded as F-pack extension scope; 0022–0024 pack does not cover skill tables

No migration-reservation change arises from M22/M23 design (epoch/permission
schema rides Track C's existing unreserved request; numbers allocated at
Gate 3 reservation per M14).

---

## 7. Skips and open risks (ponytail)

- No per-platform rows for the 67: route-type classes only, until Track D
  declarations exist (DEP-C-16). Inventing per-platform cells now would
  fabricate evidence.
- No legal conclusions: cells record evidence state for Track F/Uzair
  decisions, not legal advice. ToS/robots interpretation is Track F's
  evidence work.
- Risk carried to Gate 1: with 0 permitted cells today, Gate 3's retained-
  evidence scope depends entirely on QF-01…QF-08 acknowledgement pace.
  The fail-closed design keeps implementation correct at any scope, but
  coverage at launch (V1/V6 gates, outside -05) will reflect whichever
  classes remain unacknowledged — labelled, never hidden.
