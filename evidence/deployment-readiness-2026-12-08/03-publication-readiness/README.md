# 03 — Publication readiness (Track F, JI-PROMPT-2026-12-08-04)

Kill-switch verification and per-source publication evidence
preparation. No publication approval is requested or implied;
U-03 remains Uzair's per-source decision.

- `KILL_SWITCH_VERIFICATION.md` — disposable-database verification
  that de-publishing a source removes its jobs from: search
  results, direct detail endpoints, existing cursors, applicable
  caches, concurrent extraction, and accidental republication
  paths. Resume-matching exposure is a pending integration check
  after Track C lands (recorded pending, never passed). Missing
  interfaces are recorded as pending integration checks.
- `kill_switch_tests/` — the disposable test scripts and run logs
  (environment labelled disposable PG16 at 0024).
- `SOURCE_EVIDENCE.md` — per-source ToS/robots evidence checklists
  for the hosted Greenhouse sources (figma, boulevard) built from
  the Phase H packs, with gaps named per item.
- `ROBOTS_AND_COMEET_BRIEFS.md` — robots-policy decision brief
  (Zoho, UltiPro, Paycom, SmartRecruiters API host) and Comeet
  publisher-token acquisition brief.

## Workstream D completion (2026-12-08)

Kill-switch mechanism measured pass on disposable PG16 at 0024
(48 checks, run 3); production path partial — record-backed
policy wiring and search-path URL-policy population outstanding
(F-KS-01/02, both fail-closed today). Findings F-KS-01…07 in
`KILL_SWITCH_VERIFICATION.md` §4 cross-reference the security
register. Gate 0 pin is `e17b5633…` (S1 run 47900828363 both
legs green; Track A final acceptance approved 2026-12-08
01:21 IST).
