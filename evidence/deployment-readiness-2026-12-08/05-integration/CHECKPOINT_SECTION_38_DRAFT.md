# Draft IMPLEMENTATION_CHECKPOINT §38 — Track F (JI-PROMPT-2026-12-08-04)

Application note: §37 (Track A closure) landed locally as commit
`4032085d77e4a8b869b514025eaa901650c515d0` and preserved remotely
under JI-PROMPT-2026-12-08-07 at branch
`track-a/perf-closure-docs-2026-12-08` @
`e736244cd1c46cf570d9f66b848a501a354838b3` (7/7 blobs verified;
checkpoint blob `189ecd65…`; final-backend-integration unchanged
at `e17b5633…`). This draft rebases onto `e736244…` and is applied
to `repo-integration/IMPLEMENTATION_CHECKPOINT.md` only under a
future preservation approval (no commits authorized under -04).

---

## §38 — Deployment readiness, security & activation preparation (2026-12-08, JI-PROMPT-2026-12-08-04)

JI-PROMPT-2026-12-08-04 approved by Uzair 2026-12-08 01:13 IST
with 10 mandatory amendments (skills; parallel subagents; baseline
separation; extended application-security scope + permanent
findings register; three-leg TLS verification; extended
kill-switch coverage; Track E storage gate; Track B limiter gate;
README/checkpoint/register documentation; registry uniqueness).
Preparation + scoped disposable testing only: no hosted mutation,
backup execution, migration, SSL change, credential creation,
publication approval, extraction activation, hosted benchmark,
commit, push, deployment or promotion performed. Evidence:
`integration/evidence/deployment-readiness-2026-12-08/` (00–05).

Gate 0: WS-A measured partial at 19:51Z (preservation + operator
pass live; S1 not measured); superseded — S1 run 47900828363 both
legs green (247×2/leg), pin `e17b5633…` established, Track A final
acceptance 01:21 IST. Registry -04 uniqueness pass (B -01, E -02,
D -03 review-only, C -05, F -04; renumbering F -02→-04, D -01→-03
preserved).

Hosted-schema pack (WS-B): run-bound S0–S5 operator pack +
verification contract; disposable simulation run
`20261207200402-ce5dffa7` 15/15 stages, 422 checks pass (simulated
class only); deliberate failures (wrong revision, corrupted
archive, stale checkpoint) stopped correctly; simulation findings
folded in (restore-target schema drop, pgcrypto extension
creation, platform-shape grants for true 42501 negatives,
collect-all crash wrapping). Post-0024 extension + Track E
addendum: 0025 reserved-by-decision, hosted adoption requires
fresh backup + clone rehearsal + quota accounting (not measured).

Security (WS-C): register SEC-2026-12-08-01…35 (0 critical, 1
high SEC-11 Track B-owned, 16 medium, 15 low, 3 info; pass 2 /
fail 4 / partial 22 / not measured 5 / blocked 2). Category
verdicts: SQL injection pass, CORS pass, resume privacy not
measured, rest partial. Fails: SEC-01 B3 pooler→DB plaintext
(measured), SEC-08 cron secret in DB GUC readable by reader roles
(`supabase/cron.sql`), SEC-26/27 publication wiring absent
(fail-closed), SEC-28 synthetic source publishable. TLS: leg 1
pass (verify-full, CA fingerprint re-measured; DSN-enforcement
gap SEC-03), leg 2 fail, leg 3 pass (operator route); end-to-end
encryption not claimed. pip-audit: project deps clean, pip 24.0
advisories build-time only; no lockfile (SEC-13).

Publication readiness (WS-D): kill-switch 48 checks disposable
PG16.15 @0024 — caches pass (0-request staleness), concurrent
extraction pass; search/detail/cursors/republication partial
(production wiring blocked, SEC-26/27); resume-matching exposure
not measured (pending Track C). Findings F-KS-01…07 → SEC-26…32.
figma/boulevard blocked on P2 ToS/robots + P4 dry-run; robots and
Comeet briefs delivered.

Activation/promotion (WS-E): benchmark pack W1–W17 + W4-COLD
(recorded fail carried) + M-W1…M-W5 matching interface (slots
blocked pending Track C Gate 1); gates G-A pass (superseded),
G-B/G-C/G-D/G-E/G-G blocked, G-F partial; promotion sheet: 10
decisions decidable now, U-06/U-07 gated.

M23 acknowledgement (Track F): framework + fail-closed defaults +
withdrawal table adopted; 0 classes permitted (QF-01(c) evidence
insufficient); per-class re-acknowledgement as evidence lands;
QF-11(b), QF-12(c), QF-13(a), QF-14(a).

Next decisions (each its own approval): publication wiring fix
prompt; SEC-08 fix; hosted backup execution; hosted 0022–0024;
SSL U-08; U-03 per-source approvals + robots/token decisions;
hosted benchmark U-06; promotion U-07; extraction U-04. Hosted
remains 0021, extraction off, zero approvals; hosted p95/500K not
measured. Readiness revalidates against the final integrated
release candidate before any activation claim.
