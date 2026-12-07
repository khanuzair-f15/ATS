# 01 — Hosted-schema gate pack (Track F, JI-PROMPT-2026-12-08-04)

Run-bound operator pack for the first hosted schema step. **Pack
only — nothing here is executed against hosted Supabase.** Execution
needs its own named approval; password-bearing steps are
operator-run by Uzair.

**Verdict (2026-12-08): pack complete, simulation pass.** Disposable
end-to-end simulation run `20261207200402-ce5dffa7`: 15/15 stages
pass, 422 contract checks pass / 0 fail, deliberate failures F1–F3
all stopped as required (evidence class: simulated). Hosted stages
remain not measured until the operator run. Gate 0 pin:
`e17b5633…` (S1 run 47900828363 success; Track A final acceptance
approved 2026-12-08 01:21 IST). Final release candidate not yet
established — revalidate against it after sibling integration.

- `HOSTED_SCHEMA_PACK.md` — sequence: fresh revision-0021 backup,
  restore drill (disposable PG17), hosted 0022–0024 application,
  pre/post verification, restore-based rollback; each stage bound
  to one run ID with collect-all verification.
- `verification_contract.json` — shared contract: expected counts,
  identity-MD5 procedure, privilege-matrix assertions (incl.
  42501 negatives for `publication_approval_record`), deny-by-default
  and Data API exposure checks.
- `POST_0024_EXTENSION.md` — how the pack extends to post-0024
  migrations from Tracks B/E/C when their schemas land
  (DEP-F-03); migration numbers are reserved in landing order in
  the cross-track register, never pre-claimed.
- `TRACK_E_COORDINATION_ADDENDUM.md` — governs where it differs
  from the extension: 0025 reserved-by-decision, landing order
  decided, hosted-adoption requirements (fresh backup, clone
  rehearsal, quota accounting not measured), R-4 size-signal
  interface.
- `simulation/` — disposable end-to-end simulation of the pack
  (backup → restore → migrate → verify) with deliberate-failure
  cases, labelled simulated, never hosted acceptance.
