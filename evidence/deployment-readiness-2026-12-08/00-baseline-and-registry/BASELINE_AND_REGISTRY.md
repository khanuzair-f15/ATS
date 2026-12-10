> **ERRATA (2026-12-08, JI-PROMPT-2026-12-08-06 WS-F, F-R01):**
> Gate 0 verdicts in this file were measured at 2026-12-07T19:51Z
> and are **superseded**: S1 run 47900828363 passed both legs at
> `e17b5633…`, Gate 0 is **PASS**, pin established. Read
> `GATE0_SUPERSESSION_2026-12-08.md` in this folder for the
> current verdicts. Statements below reading "S1 not measured",
> "Gate 0 is partial" or "pin blocked" describe the measurement
> instant only. Original text preserved.

# Baseline & registry verification — Track F Workstream A

**Prompt:** JI-PROMPT-2026-12-08-04 (approved by Uzair 2026-12-08
01:13 IST with 10 mandatory amendments) · **Workstream:** A (Baseline
& Registry Verification) · **Measured:** 2026-12-07T19:51Z
(2026-12-08 01:21 IST) · **Mode:** read-only verification; no repo,
remote, or hosted state was changed.

Status words only: pass / fail / partial / estimated / not measured /
blocked. Every claim below names its evidence; claims resting on
Track A evidence are labelled as such and were cross-checked live
where a read route exists.

## 1. Gate 0 read-back verification

### 1.1 Preservation at e715be2 — pass

- Remote `final-backend-integration` history read back live
  (`list_commits`, 2026-12-07T19:5xZ): `e17b5633 → e715be2 →
  c9fe125 → fb0bc62 → 9889359e` — ancestry exact, 0 intermediates
  between `e715be2cf74bd828061a1073a35eb505b3441fe6` and expected
  base `c9fe125aec96f4378d0b1a54555d7cb46de0e384` — **pass**.
- 32/32 remote blobs byte-identical to the approved manifest
  (SHA-256 `e2d7500a…36168c`), full-tree compare 384 → 386 files
  with exactly the 32 manifest paths changed, 0 unexpected —
  **pass** on Track A evidence
  (`perf-repair-2026-12-07/preservation-verification-2026-12-08/PRESERVATION_VERIFICATION_2026-12-08.md`
  §§3–5; per-file blob table + `track-b/c/d/e` JSONs). This
  workstream did not re-fetch all 32 blobs; the live ancestry
  read-back above is consistent with that evidence and no drift
  has occurred since (HEAD is the operator child, §1.2).
- Mechanism honesty preserved: the snapshot preserves file bytes,
  not the 11 local commits as ancestry — **pass** as recorded.
- Direct new-vs-local full traversal: **not measured** (GitHub MCP
  429 in the executing chat; equality derived transitively from
  complete measured sets). Unchanged by this workstream.

### 1.2 Operator commit e17b5633 — pass

Verified live in this workstream (2026-12-07T19:5xZ):

- Current remote HEAD of `final-backend-integration` =
  `e17b5633cc5d720f7e91a4737274c40c62271520` — **pass** (no drift
  since Track A's verification).
- Parent exactly `e715be2…`; commit message "S1 guard:
  EXPECTED_DB_TEST_COUNT 239 -> 247 (JI-PROMPT-2026-12-07-06)",
  2026-12-07T19:29:21Z — **pass**.
- S1 workflow blob at HEAD read back live (`get_file_contents`):
  SHA `3351624a7dd94eb98603381e59da7aa613d6896f` — exact expected
  blob — **pass**. Guard line extracted from the returned bytes:
  `EXPECTED_DB_TEST_COUNT: "247"` — **pass**.
- Exactly 1 file changed (+1/−1), full-tree compare 386 → 386:
  **pass** on Track A evidence
  (`operator-verification/OPERATOR_VERIFICATION_2026-12-08.md`);
  the live commit page diff (fetched 2026-12-07T19:49Z) shows the
  single guard hunk `239 → 247` and nothing else, consistent.
- `main` read back live: `58ba693eab9ca00247d7d00be57c3cf749f409ac`
  — untouched — **pass**. Open pull requests: `[]` — **pass**.

### 1.3 Vercel deployment guard outcome — pass; guard field value — not measured

Read back live in this workstream via the Vercel connector
(read-only `list_deployments` / `get_project`):

- Deployments filtered by exact SHA `e17b5633…`: count **0** —
  **pass**. Filtered by `e715be2…`: count **0** — **pass**.
- Newest 5 deployments: newest remains READY at `becb9657…`,
  followed by CANCELED records at older SHAs; no deployment
  record exists for either 2026-12-08 commit — **pass**.
- Project `jobindex-staging` (`prj_Q7Qs7Mg44tCy4RzpcaLmgjj743LC`):
  `live: false`, SSO protection enabled
  (`all_except_custom_domains`) — **pass**.
- Literal `commandForIgnoringBuildStep` value: **not measured** —
  retested 2026-12-07T19:5xZ; `get_project` response keys are
  `[accountId, createdAt, domains, framework, id,
  latestDeployment, live, name, nodeVersion, passwordProtection,
  ssoProtection, trustedIps, updatedAt]` — the field is not
  exposed by any connector read tool. The measured behavioral
  outcome (zero deployment records for both pushes) held again.
  Prior record: guard restored to `exit 0` under Phase G G8
  (API-accepted). Unblocking action: a Vercel dashboard/API read
  by Uzair, or acceptance of the behavioral evidence at the
  promotion gate (Track F Workstream E owns the retire/restore
  decision record).

### 1.4 Fresh S1 PG16/17 at e17b5633 — not measured

- No S1 run evidence exists in any sibling record as of
  2026-12-08 01:13 IST: cross-track register DEP-A-01/DEP-C-25
  ("S1 dispatch outstanding"), Track E decision register (S1
  blocked/not measured), Track C final approval 01:07 IST
  ("Uzair's fresh S1 dispatch … remains").
- This workstream attempted an independent run-existence check:
  the GitHub connector catalog contains **no Actions/workflow-runs
  tool** (`list-tools` inspected; reviewed read tools are
  `list_commits`, `list_pull_requests`, `get_file_contents`,
  `search_*` only), and the fetched commit page for `e17b5633…`
  (crawled 2026-12-07T19:49Z) carried the diff but no check-run
  status in its text. Run existence is therefore **not measured**
  by this workstream — absence is corroborated by three sibling
  records but not proven by a runs-list read.
- Prior S1 acceptance at `c9fe125…` (run 47836387341, both legs
  green, DB 239/239 ×2) does **not** transfer: the guard and code
  changed. -06 CI verification = fresh run at `e17b5633…` with
  guard 247 asserted and both PG16/PG17 legs fully green.
- **Unblocking action:** Uzair dispatches
  `s1-postgresql-verification.yml` (`workflow_dispatch`) on
  `final-backend-integration` at `e17b5633…` and reports the run
  ID/URL; Track A then records per-leg verdicts and DB counts.
  One S1 run pins the shared baseline for Tracks B/C/E
  (DEP-C-25). Until then Gate 0 is **partial** overall:
  preservation pass, operator pass, S1 not measured, pin blocked.
  *[Superseded 2026-12-08: Gate 0 PASS, pin `e17b5633…` — see banner.]*

### 1.5 Gate 0 verdict summary

| Item | Status | Evidence |
|---|---|---|
| Preservation push landed on expected base | pass | Live `list_commits` 2026-12-07T19:5xZ; PRESERVATION_VERIFICATION §§1–2 |
| 32/32 remote blobs = manifest | pass | Track A §§3–5 + track-b/c/e JSONs (not re-fetched here) |
| Ancestry e715be2→c9fe125→fb0bc62, 0 intermediates | pass | Live read-back |
| Operator commit e17b5633 landed, parent e715be2 | pass | Live read-back |
| S1 blob 3351624a… + guard "247" at HEAD | pass | Live `get_file_contents` |
| Exactly 1 file in operator commit | pass | Track A operator verification; live commit-page diff consistent |
| main 58ba693e untouched; 0 open PRs | pass | Live read-back |
| Zero Vercel deployments for e715be2 + e17b5633 | pass | Live `list_deployments` exact-SHA filters, count 0 |
| Ignored Build Step field value | not measured | `get_project` keys inspected; field not exposed |
| Fresh S1 PG16/17 at e17b5633 | not measured | No Actions read route; sibling records concur dispatch outstanding |
| Shared baseline pin | blocked | Blocked on S1 green (Uzair dispatch) |
| **Gate 0 overall** | **partial** | Preservation + operator pass; S1 + pin outstanding |

## 2. Prompt-registry uniqueness — pass

Method: `grep -rn "JI-PROMPT-2026-12-08-0N"` across all files
under `~/workspace/goals/jobindex-q22-q23-cloud-experiments/files/`
(2026-12-07T19:5xZ), cross-checked against the cross-track
dependency register's registry table.

| Track | Prompt ID | Review file | Approval status (as evidenced) |
|---|---|---|---|
| A | JI-PROMPT-2026-12-07-06 | preservation evidence (`preservation_result.json`, `PRESERVATION_VERIFICATION_2026-12-08.md`) | Approved 2026-12-08 00:02 IST (push scope); preservation + operator pass; S1 outstanding |
| B | JI-PROMPT-2026-12-08-01 | `jobindex-distributed-limiter-review-2026-12-08.md` | **Approved 2026-12-08 01:02 IST with mandatory amendments M22–M29** (review header + approval record) |
| E | JI-PROMPT-2026-12-08-02 | `jobindex-storage-retention-review-2026-12-08.md` | **Approved as amended 2026-12-08 01:09 IST, Option A** (-02 schema first, U-10a–e, P2+U-09, safeguards S-1…S-6); authoritative home Track E chat per 01:11 IST consolidation; implementation blocked on Gate 0 |
| D | JI-PROMPT-2026-12-08-03 | `jobindex-remaining67-review-2026-12-08.md` | **Review only — not approved.** File header: "REVIEW ONLY — no implementation authorized until Uzair approves a named final prompt"; decision asked at §6 (approve as drafted / with O1 S8 pilot / single-prompt alternative) |
| F | JI-PROMPT-2026-12-08-04 | `jobindex-deployment-readiness-review-2026-12-08.md` | **Approved 2026-12-08 01:13 IST with 10 mandatory amendments** (approval record in review header) |
| C | JI-PROMPT-2026-12-08-05 | `jobindex-resume-matching-implementation-review-2026-12-08.md` | **Final approval 2026-12-08 01:07 IST with named amendments** (D-2 band-acceptance gate; M21–M26); no branch/implementation until Gate 0 passes completely |

**Uniqueness verdict for -04: pass.** `JI-PROMPT-2026-12-08-04`
appears in exactly two files: the Track F review itself and the
cross-track register, which assigns -04 to Track F. No sibling
track claims -04. Each of -01/-02/-03/-05 is claimed by exactly
one track's review; cross-references in sibling files name the
owning track correctly (e.g. storage review: "-01 is the
Distributed Rate Limiter track"; limiter review references -02/-03
as siblings).

**Renumbering history (preserved):**

- Track F draft **-02 → -04**: the storage-retention review
  claimed -02 earlier the same evening (reserving -01 for the
  limiter track); the F draft took -04. "No approval was taken
  under the former label; content unchanged" (F review header).
- Track D draft **-01 → -03**: the Distributed Rate Limiter track
  proposed -01 earlier the same evening and the storage review
  reserved -01 for it; the D draft took -03. "No approval was
  taken under the former label; content unchanged" (D review
  header).
- Collision caught in drafts before any approval (2026-12-08
  prompt-ID registry note); approvals were taken only under the
  final labels above. Follow-on D waves take dated IDs at
  proposal time, none pre-claimed (D review R2).

## 3. Baseline separation record

### (a) Initial preparation baseline — pass

Local `~/workspace/jobindex-q22/repo-integration` HEAD =
`42d1d163c591eaa254e6a152b3c6017b0e3bcbdf` (checkpoint §36 over
`15754f5…`), branch `final-backend-integration`, working tree
clean (`git status --porcelain` empty) — measured read-only
2026-12-07T19:5xZ. Note: the §36 commit message says "operator S1
patch pending"; that text predates the operator landing and is
superseded by §1.2 above — local checkpoint lag, not drift. The
local repo is one checkpoint commit ahead of the remote content
baseline (`15754f5…` files = `e715be2…` bytes; `42d1d16…` itself
is unpushed documentation).

### (b) PERF-preserved CI baseline — partial

`e17b5633cc5d720f7e91a4737274c40c62271520` on GitHub:
preservation + operator gates pass (§1.1–1.3); becomes the
**pinned** PERF-preserved CI baseline only when fresh S1 PG16/17
is green at guard 247. Status: **partial** (pin blocked on S1).
*[Superseded 2026-12-08: S1 green, status pass — see banner.]*
Per amendment 3, this baseline is **not** the permanent final
deployment candidate.

### (c) Final integrated release candidate — not measured (future)

Does not exist yet. Per the cross-track dependency register it
must integrate, in dependency order:

- Track B (-01): distributed limiter disposition, persistence
  deadline contract, enrichment convergence (DEP-F-01) — gates
  extraction activation.
- Track E (-02): storage capacity policy, retention/admission
  safeguards, tombstone schema (0025 = -02 by 01:09 IST decision;
  register table still shows 0025 unreserved — refresh pending
  before Phase 2 authoring, per Track E decision register).
- Track C (-05): resume matching Phase-0 (skill schema renumbered
  after -02; D-2 band acceptance + V1 thresholds gate its
  schema; V1/V6 launch gates retained).
- Track D (-03): remaining-67 connector waves (Wave 1a proposed,
  unapproved; per-wave S1 guard re-measurement via Track A
  route).
- Track F (-04): hosted application packs extended to post-0024
  migrations (DEP-F-03), benchmark incl. matching workloads
  (DEP-F-02), privilege re-proof for skill tables (DEP-C-20).

Track F readiness conclusions must be **revalidated against the
exact approved final release candidate** after sibling
integration (amendment 3); conclusions drawn at baselines (a)/(b)
carry their baseline label and do not silently transfer.

### (d) Deployed revision — pass (as recorded; not re-measured hosted)

Hosted Supabase revision **0021**, 152 jobs, extraction off, zero
publication approvals; Vercel Preview READY at `becb9657…`
(`dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP`), SSO-protected, `live:
false`. Preview state re-confirmed live in §1.3 (newest
deployment still `becb9657…` READY). Hosted database state was
**not** re-measured by this workstream (no live Supabase access
by design); 0021/152-jobs rests on H0 + 2026-12-07 re-verification
evidence.

### Baseline-dependence of Track F conclusions

**Baseline-dependent** (blocked or revalidated when the baseline
moves; remote drift blocks these, not offline preparation):

- Gate 0 pin and every conclusion citing "CI-verified at 247".
- Hosted-schema pack sequencing (0022–0024 application assumes
  the pinned code; post-0024 packs assume sibling schemas).
- Kill-switch and security test results: valid for the code
  tested; re-run or delta-review at the final release candidate.
- Benchmark pack numbers: tied to the candidate measured.
- Activation checklist gates consuming B/E/C/D outputs
  (DEP-F-01/02/03).

**Baseline-independent** (proceed now; unaffected by S1 timing):

- Prompt-registry record (§2) and renumbering history.
- Decision-pack structure: promotion options, env matrix shape,
  CRON-secret options, domain/SSO options, rollback routes.
- Security findings register structure and code-level findings
  against preparation baseline (a), each labelled with the
  baseline it was measured on.
- Backup/restore procedure design (execution pack content;
  timings re-measured at execution).
- Publication evidence checklists (ToS/robots content per source;
  approval itself remains Uzair's per-source decision).

## 4. Single next action

Uzair dispatches fresh S1 at `e17b5633…` (workflow_dispatch,
`final-backend-integration`); Track A records run ID, per-leg
verdicts and DB counts, and the shared pin is recorded for Tracks
B/C/E/F. All Track F preparation workstreams continue in parallel
meanwhile; only baseline-dependent conclusions wait.

## 5. Skipped / not checked

- 32 preservation blobs not re-fetched individually here (Track A
  evidence + live ancestry consistency relied on; re-fetch would
  duplicate a passed gate).
- S1 run existence not proven absent — no Actions read route in
  the connector; recorded not measured, not "no run".
- Hosted Supabase state not re-measured (no live access by
  design); Vercel guard field value not measurable via connector
  (retested, keys listed in §1.3).
- Risk to know: Gate 0 remains partial until S1 lands; any
  Track F statement that needs "CI-verified" must wait for the
  pin, while offline preparation is unaffected.
