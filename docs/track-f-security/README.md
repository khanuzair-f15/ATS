# Track F security — integration verification

Evidence for Track F (security) verification on the integration
candidate. INT-06 (`JI-PROMPT-2026-12-11-02`) verified the candidate
tree at `9a4f44d` (migrations `0039`–`0045`, privilege hardening
`158c1d5`/`820b513`) on disposable PostgreSQL 16/17 clusters,
including a Supabase-default-ACL simulation.

- `int-06-verification-2026-12-11.md` — per-requirement verdicts
  (pass / fail / partial / estimated / not measured / blocked),
  role/grant matrix, defects found and fixed, hosted-blocked list,
  post-merge re-verification cells.
- `int06_probe.py` — adversarial authorization probe: direct LOGIN
  connections per restricted role plus definition dumps
  (roles, memberships, ACLs, RLS policies, default ACLs). Every
  probe records the executing role and observed SQLSTATE.
  Usage: `int06_probe.py <port> <db> <label> <out.json>` against a
  disposable database migrated to `0045_c_epoch_suspect_atomicity`
  with restricted roles given LOGIN + password `intf-test-pw`
  (operator-provisioning simulation; migrations create them
  NOLOGIN).
- `int-06b-0047-grants-2026-12-11.md` — INT-06 follow-up:
  migration `0047` worker grant completion (SEC-2026-12-11-02),
  B77 quarantine hardening, RLS decision for the seven non-RLS
  tables, verification record (159-probe matrix, PG16+PG17).
- `int06b_probe.py` — the 0047 probe matrix (159 probes, worker
  runtime expectations flipped to post-0047 posture).

Nothing here claims hosted acceptance. Hosted requirements stay
blocked/not measured until their own approvals execute.
