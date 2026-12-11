# Track C decisions packet — final-completion reconciliation (2026-12-10)

Companion to checkpoint §34 (`../PRESERVATION_CHECKPOINT_2026-12-08.md`).
Only items genuinely needing an Uzair or coordinator decision are
listed as decisions. Items closed by evidence or by an already-taken
decision are recorded as closed, with their re-open triggers, so they
are not re-asked. Independent work continues on every item below
unless stated otherwise; nothing here blocks local verification.

---

## D-1. Allocate C a third migration slot (0044) — COORDINATOR DECISION

- **Blocker:** C migration landing. The E-candidate allocation gives
  C 0042–0043, but C owns three lifecycle-verified provisional
  migrations (R-a dictionary, R-b evidence, suspect-atomicity
  security remediation from §30).
- **Why:** the suspect-atomicity migration (`0035_c_epoch_suspect_atomicity`)
  postdates the allocation. It fixes RM-C-SEC-01 (HIGH) and four
  further findings, with its own upgrade/downgrade/re-upgrade
  lifecycle PASS on PG16+PG17.
- **Options:**
  1. **Allocate 0044** (recommended). C lands 0042/0043/0044; no
     other track's numbers change (C is last in the chain).
  2. Fold suspect-atomicity into R-b. Rewrites R-b's verified
     content; invalidates R-b lifecycle evidence and the §30
     battery; requires full re-verification for zero schema benefit.
  3. Refuse. C landing blocks until re-authoring; Gate 6 cannot
     proceed.
- **Recommendation:** option 1. Exact request and head-relative
  renumber map: checkpoint §34.2.
- **Consequences:** accepting unblocks the §34.2 renumber procedure
  at landing. Refusing costs a re-authoring cycle and delays Gate 6
  with no offsetting gain.
- **Independent work continues:** yes — all local verification,
  Gate 5 perf completion, and prep proceed regardless.

## D-2. 0035→0044 renumber re-verification duty — COORDINATOR DECISION (ownership)

- **Blocker:** landing acceptance. Renumbered migrations are new
  revision ids; prior lifecycle evidence does not transfer by
  assertion.
- **Why:** the renumber touches file names, revision/down_revision
  strings, and every tree reference; the assembled chain changes
  (F head replaces `f06_mf1_publication_policy` as R-a's parent).
- **Options:**
  1. **C executes the §34.2 checklist; coordinator witnesses counts**
     (recommended — C owns the harnesses: M24 matrix, Gate 3c,
     sec battery, parity, probe-hash).
  2. Coordinator executes independently; C supplies harnesses.
     Slower, duplicates C's local setup.
- **Recommendation:** option 1, with the checklist in §34.2 as the
  acceptance definition (both engines, counts reconciled against
  §33, bound RM-C-G5I-03 unchanged).
- **Consequences:** either way the checklist is the gate; the
  decision only assigns execution ownership.
- **Independent work continues:** yes.

## D-3. Dictionary activation path — C2 reviewers — UZAIR DECISION

- **Blocker:** dictionary activation (DO NOT ACTIVATE stands).
  33,222 aliases pending review; production extraction defers
  fail-closed until activation.
- **Why:** the approved C2 path is a timed 50-alias human pilot →
  conditional Option B1 (600-sample review, 95% defect UCB ≤ 1%,
  κ ≥ 0.60). Reviewers are unconfirmed, so the pilot cannot start.
- **Options:**
  1. **Confirm reviewers and run the pilot** (recommended when
     activation is wanted). Pilot timing/defect data then sizes B1.
  2. Defer activation. Dictionary stays inactive; matching remains
     unavailable in production; all other C work continues.
  3. Bulk-accept without review. Not recommended: skips the
     residual-risk measurement the C2 design exists to produce;
     would need its own explicit residual-risk decision.
- **Recommendation:** option 1 when Uzair wants the activation path
  moving; option 2 is safe indefinitely. Bulk-accept (option 3)
  only as a separate, explicit risk decision after pilot data.
- **Consequences:** activation also triggers picker re-measurement
  (D-5) and the v2-candidate dictionary decision (separate).
- **Independent work continues:** yes.

## D-4. Quota-class activation — UZAIR DECISION (deferred to V6)

- **Blocker:** Gate 4 quota-class (200-skill) numerics and any
  activation. On the contended cell the frozen latency criteria
  (median ≤ 500 ms / p95 ≤ 1,000 ms) are unmet: max200 timed out
  11/11 on both engines; numerics remain `not_frozen`.
- **Why:** cell measurements under load 12–22 cannot freeze
  production numerics; V6 (hosted benchmark) is the production gate.
  Criteria were not relaxed to fit the cell.
- **Options:**
  1. **Approve the V6 hosted benchmark at the activation phase**
     (recommended path): freeze numerics from hosted evidence, then
     decide activation.
  2. Freeze numerics from cell data. Not recommended: contended
     timings would bake cell noise into production limits.
  3. Drop the quota class (cap inputs below 200 skills). Reduces
     the frozen D-6 surface; needs a scope decision, not assumed.
- **Recommendation:** option 1. Until then activation stays disabled
  and the 2 s timeout + ≤2/≤1 admission bounds stand as implemented.
- **Consequences:** no production matching until V6 + activation
  decision; backend remains complete and verified locally.
- **Independent work continues:** yes.

## D-5. Picker trigram — CLOSED BY EVIDENCE (no decision needed)

- **Disposition:** closed. Gate 4 measured the artefact-resident
  bisect picker on the real `dictionary_v1` (6,309 visible skills):
  p95 7.41 ms (PG16 run) / 60.75 ms (PG17 run), versus the S11
  trigram prototype at 82–84 ms with +98 MB resident and linear
  scan at 123–178 ms. The bisect prefix range beats both without
  the memory cost. Gate 4 recorded **no trigram**; typo tolerance
  remains out of Phase 0 scope.
- **Re-open trigger:** dictionary activation (entry count grows with
  approved aliases at full wave-1 scale) — re-measure then; trigram
  adoption would need a new measured decision at that point, not
  now.
- **Independent work continues:** yes.

## D-6. B53 `R_part` adoption — DECIDED 2026-12-10 (no decision needed)

- **Disposition:** decided by Uzair (recorded in B contracts V3.2
  §2B/§4B): formula + node-cap approved as preserved experimental
  research only; permanent adoption NOT approved; `partitioned_dedup`
  OFF for beta; §2A default retained. C does not adopt `R_part` and
  sizes with §2A only.
- **Re-open trigger:** a future adoption request must satisfy the
  seven V3.2 prerequisites (wall-clock reserve validation;
  fail-closed frontier handling; deadline/memory enforcement during
  expansion; component-signature memory bounds; exactness +
  interruption-safety verification; Track E storage accounting;
  integrated + hosted verification). Oversized-pool relief
  (PERF-2026-12-07-07) stays gated until then.
- **Independent work continues:** yes.

---

## Not decisions (recorded to prevent re-asking)

- **B V3.2 pin:** remotely verified @ `d659d051` (checkpoint §34.1).
  Closed.
- **S1 dispatch:** Uzair/operator action at landing (operator patch
  first; workflow targets 0024). Tracked as DEP-C-FIN-08, not a
  design decision.
- **Hosted V1:** blocked on M23-permitted real data, not on a
  decision C can take. Tracked as DEP-C-FIN-06.
- **B `0036_retry_after_quarantine` vs E 0036:** coordinator
  numbering item (DEP-C-FIN-10); C's renumber map is head-relative
  and unaffected in structure.
