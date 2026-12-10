# Per-source publication evidence — figma, boulevard, validation source

**Track F, Workstream D · JI-PROMPT-2026-12-08-04 · 2026-12-08 IST**
Base: `phase-h-2026-12-07/packets/GREENHOUSE_PUBLICATION_PACKS.md`
(prepared, no approvals). This document updates each pack item
against the current code and this workstream's kill-switch results.
**No approval is requested or implied.** U-03 remains Uzair's
per-source decision after the outstanding items attach.

Status words: pass / fail / partial / estimated / not measured /
blocked. Item states: measured / prepared / outstanding.

## 0. Supersessions since the packs were written

- **Recording mechanism (U-16):** resolved as migration 0022
  `publication_approval_record` (append-only, latest-decision-wins),
  not the packs' proposed `publication_approvals.json`. The packs'
  decision-form recording line ("approvals-as-data commit / interim
  code-change") is superseded: approval = one `record_publication_decision`
  act by the operator + the wiring change that loads records into
  the search path. Recording alone publishes nothing (measured,
  KILL_SWITCH_VERIFICATION.md F-KS-01).
- **URL policies (G-03):** platform registry now exists
  (`db/url_policies.py`, Greenhouse hosts
  `job-boards.greenhouse.io` + `boards.greenhouse.io`, HTTPS
  required) and ingestion consults it. The search path does not
  yet consume it (F-KS-02) — P3 registration is therefore
  **partial**: policy content prepared and ingestion-enforced;
  search-path population outstanding as part of the wiring change.
- **Extraction engine (G-01/G-05/G-15):** Phase H implemented the
  shared engine (completeness proof, mass-closure guard,
  per-posting rejection, claim fencing, bounded worker). The
  packs' EX-H0 blockers are largely closed in code; hosted
  activation (U-04) remains a separate decision.
- **Kill-switch (P8):** now measured on disposable infrastructure
  (this workstream) — mechanism pass with production-wiring
  partial; see §3.
- **User-Agent (G-16):** still the placeholder default
  `JobIndexBot/0.1 (+https://example.invalid/jobindex; …)` in
  `settings.py` (measured). A real contact UA remains outstanding
  before any real fetch (dry-runs included).

## 1. Pack A — `greenhouse-figma` (Figma)

Identity: platform `greenhouse`, tenant `figma`, source key
`greenhouse-figma`; hosted source ID
`32c12813-f53c-483b-a84b-4f425c54b075` (pack §2.1, measured at G1.7).

| Item | State | Evidence / gap |
|---|---|---|
| P1 Identity | measured | Pack §2.1. Live tier/`expected_min_jobs` values: **outstanding** — H0 baseline recorded counts/MD5s, not per-source tier/floor; re-read at hosted-schema gate. |
| P2 Legal/ToS + robots | **outstanding** | No ToS/robots review exists (pack §2.3 a–e). Greenhouse Job Board API is a public documented read API [dated external fact, re-verify at decision]; per-employer terms + attribution wording must be recorded; `source.robots_note`/`tos_note` unpopulated. |
| P3 URL policy | partial | Platform policy registered (hosts above, HTTPS). Per-source path-prefix verification against a fresh `absolute_url` sample: **outstanding** (needs P4 dry-run). Search-path population: outstanding (F-KS-02). |
| P4 Extraction dry-run | partial | Historical S3 (2026-11-28): 140 jobs, mandatory fields complete [measured then]. Fresh dry-run: **outstanding** — needs network egress + real UA (G-16). Current hosted figma count not measured since S3. |
| P5 Dedup | measured (same-source) | Idempotent re-run 140 unchanged (S3). Cross-platform: not applicable until a second platform is live. Dry-run sample re-check rides P4. |
| P6 Attribution | prepared | Mechanism surfaces platform/employer/source key; "via Greenhouse · Figma" + original link specified (pack §2.7). End-to-end proof: H3 V1/V5 after hosted activation — **not measured**. ToS phrasing dependency on P2. |
| P7 Refresh plan | prepared | Warm tier (12 h) proposed; storage ≈0.5 MB [estimated]. Cadence compliance depends on P2 rate-limit terms. |
| P8 Kill-switch | partial | Mechanism measured pass on synthetic sources (KILL_SWITCH_VERIFICATION.md rows 1–6); figma-specific disposable run + production-wiring re-run outstanding (pending checks 1/3 there). F-KS-04: the pending-set constant does not block a figma approval record — process discipline is the gate. |
| Operational readiness | partial | Monitoring endpoints exist; per-source failure-streak alerting is prepared (WS6 Packet 3), not live. Storage impact estimated, not measured. |
| Positive-path test | **not measured** | H3 checks require hosted 0022–0024 + wiring + approval. |

Decision readiness: **blocked** on P2, P4 (fresh), P3 sample
verification, and the wiring change. The pack §2.11 decision form
stands with the recording line superseded per §0.

## 2. Pack B — `greenhouse-boulevard` (Boulevard)

Identity: source key `greenhouse-boulevard`; hosted source ID
`882427ad-5ea0-4b78-b084-9cb99911f68e` (pack §3.1, measured at G1.7).

| Item | State | Evidence / gap |
|---|---|---|
| P1 Identity | measured | Pack §3.1. Live tier/floor: outstanding (as figma). |
| P2 Legal/ToS + robots | **outstanding** | Pack §3.3 a–e; shared Greenhouse-terms review does not substitute for the per-source record. |
| P3 URL policy | partial | Platform policy registered; `/boulevard/jobs/` sample verification outstanding (P4); search-path population outstanding (F-KS-02). |
| P4 Extraction dry-run | partial | S3: 11 jobs, refresh 11 unchanged + 1 stale [measured then]. Fresh dry-run outstanding; if listing <20, sample = full listing (pack §3.5). |
| P5 Dedup | measured (same-source) | S3 idempotency + stale handling. |
| P6 Attribution | prepared | As figma; H3 proof not measured. |
| P7 Refresh plan | prepared | Warm (12 h); ≈0.04 MB [estimated]. Small-board mass-stale caution (G-18): shadow-review first H2 diff; consider `expected_min_jobs` from dry-run count as an approve-with-conditions item. |
| P8 Kill-switch | partial | Mechanism measured (per-source independence proven: alpha revoke left beta intact — the boulevard analogue); boulevard-specific + wiring re-runs outstanding. |
| Operational readiness | partial | As figma. |
| Positive-path test | **not measured** | H3, as figma. |

Decision readiness: **blocked** on the same items as figma. The
pack §3.11 decision form stands with the recording line
superseded per §0.

## 3. What the kill-switch results change for P8

The packs required a disposable kill-switch test before approval.
This workstream ran it (48 checks, run 3): search/detail/cursor/
cache/concurrent-extraction/republication behavior measured pass
at the mechanism level, with production wiring **blocked**
(F-KS-01/02) and three guard findings (F-KS-03/04/05). P8 for
figma/boulevard therefore reads: mechanism **pass**, production
path **partial** pending (a) the wiring change, (b) a re-run
against the unmodified app, (c) H3 positive-path checks hosted.
Neither source's P8 can be signed as complete until (a)–(c) land;
the mechanism evidence removes the "untested kill-switch" risk
from the decision, it does not complete P8.

## 4. Pack C — validation source (`greenhouse-__phase5a_cloud_validation__`)

Hosted source ID `5099b176-8b91-4dcf-832f-19933f818dd1` (pack §4.1).
Disposition unchanged: **EXCLUDE from publication** (pack §4.3
form). New evidence strengthening the need for a recorded
decision: F-KS-03 measured that an approve record makes a
synthetic source visible — no code guard exists. The EXCLUDE
decision should therefore be recorded as a standing decision
(and, at wiring time, considered for a code-level denylist so
the exclusion does not rest on process alone). No URL policy
must ever be registered for it (second independent guarantee —
currently true: no per-source policy exists for it, measured).
P2–P8: not applicable (no publication candidacy).

## 5. Exact outstanding list before any U-03 decision

1. Wiring change: record-loaded policy in routes (per-request
   load, F-KS-06/07 constraints) + search-path URL-policy
   population (F-KS-01/02) — separately approved implementation.
2. Hosted 0022–0024 (own approval; backup-first gate pack is
   Workstream A/B territory).
3. Real contact User-Agent (G-16) before any dry-run fetch.
4. Per source: P2 ToS/robots review recorded (a–e), P4 fresh
   dry-run with P3 sample verification, live tier/floor read.
5. Kill-switch re-run on the wired app (pending check 1) +
   H3 positive-path checks in Preview.
6. Validation-source EXCLUDE decision recorded (§4).

Gate 0 note: preservation + operator pass (measured); fresh S1
run 47900828363 successful (both legs green); Track A final
acceptance approved 2026-12-08 01:21 IST — Gate 0 pin is
`e17b5633…`. Items 1–2 sequence from that pin.

Skipped/not checked: upstream board contents today, ToS text,
apply-link reachability — all are the outstanding items above,
to be measured at decision time, not assumed. Risk: S3 live
evidence is from 2026-11-28; citing it as current without fresh
dry-runs would overstate readiness.
