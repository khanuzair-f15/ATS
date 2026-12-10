# D5 — Multi-instance job-board systems preparation

Track D assignment D5 under JI-PROMPT-2026-12-08-07 (Wave 1b preparation).
Research/preparation only: no code, no live requests, no pushes.

Scope: the 9 outstanding S12 board-engine platforms — Artha, JBoard.io,
Job Boardly, Jobiqo, JobMount, JobBoardHQ, jobboardsoftware.com (Exenzo),
Nodex, Talenetic. Niceboard and SmartJobBoard are D3 (feeds) scope; the
D3/D5 seam is stated in `BOARD_FAMILY_PREP.md` §2. WP Job Manager, JobKit
and eJobSite were implemented in Wave 1a and are used here only as
lessons/patterns.

## Contents

- `BOARD_FAMILY_PREP.md` — per-platform engine identification, enumeration
  route, oracle + label, tenant-discovery constraints, shared-engine reuse
  plan, DEP-C-16 v1 declaration drafts, file ownership, readiness ranking
  and sequencing.

## Rules

- Every claim labelled pass / fail / partial / estimated / not measured /
  blocked; platform facts cite discovery spec paths (no invented
  endpoints).
- Frozen 10-field extraction contract v1 (DEP-C-16) field names used
  verbatim.
- Robots/ToS fail-closed; tenant slugs are never dictionary-attacked —
  tenants are sourced from discovery samples, vendor client evidence, or
  employer careers links.
- Implementation requires Uzair's approval of the Wave 3 named prompt;
  Artha's detail fetch arrangement and any JobBoardHQ employer-enumeration
  probe need their own decisions (see BOARD_FAMILY_PREP.md §7).
