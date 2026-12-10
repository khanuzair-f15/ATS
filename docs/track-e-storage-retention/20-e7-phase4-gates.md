# 20 — E7: Phase 4 Verification Gate Checklist (JI-PROMPT-2026-12-08-02)

**Assignment:** JI-PROMPT-2026-12-08-07 E7. Assembles the Phase 4
gate from Decision-4 closure items (Uzair 2026-12-08 14:58 IST),
safeguards §8 test map, Gate C joint review (file 15), E4 audit
(file 18), E6 design (file 19), and cross-track inputs (C M18,
B Gate 2B/DEP-E-S5). Preparation only — Phase 4 executes after
Phase 3 close-out.
**Mandatory skills read:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices.
**Status words:** pass / fail / partial / measured / estimated /
not measured / blocked. A gate is pass only on measured evidence at
the strength claimed; partial never upgrades silently.

## 0. Phase 4 entry criteria (all must hold before G1 starts)

- E1 Phase 3 Gates A–B close-out report exists (file 14) with S-1
  measured constants, S-4 exactly-once evidence, S-2 freeze applied,
  and E4 findings F1–F3 dispositioned (fixed or explicitly carried
  with labels).
- E2 Phase 3 preservation push landed + blob-verified (push #4,
  base `33240db2`); worktree clean at the Phase 4 start commit.
- E3 B5 preservation landed (file 15 changes 1–2: 0026 down_revision
  + RLS parity) and B5 hooks H1–H9 available (file 19 §5).
- E4 Harnesses available: PG16 `pg16-fresh` :55436, PG17
  `pg17-fresh` :55437, both disposable, protected DBs untouched.
- E5 Heavy-benchmark serialization respected (shared VM): Phase 4
  DB-heavy gates run one at a time; contended results labelled.

## 1. Gates in sequence

### G1 — Constants freeze from measured values
*Entry:* E1. *Work:* freeze S-1 drift/TTL constants from Phase 3
realized-delta measurements (design starting points 900 s / 1 MiB /
300 s TTL are calibration gates, not acceptance values); S-2 caps
already frozen (U-6 Option A 24/40, λ̂≥100); S-3 controller constants
re-confirmed against Phase 1/3 batch measurements; tightening factor
×0.75 and shed ages remain **estimated** unless Phase 3 measured
them — freeze records the label, not just the value.
*Pass:* every constant in `retention.py` carries a measured basis or
an explicit estimated label with its re-derivation trigger; no
constant silently inherited from design estimates.
*Blocks:* G5 trigger finalization.

### G2 — Combined deadlock freedom (T-S1-10 + T-S3-07, cross-system)
*Entry:* E3 (B5 hooks), G1 not required. *Work:* execute file 19
matrix X1–X8 + C1–C10 on PG16+PG17 integrated schema (0025+0026),
including the E-only T-S1-10/T-S3-07 mixes (admission+eviction+
reconciliation+persist) and the static SQL-path lock-order audit
against `MERGED_LOCK_ORDER`.
*Pass:* deadlock delta 0 everywhere; I1–I6 hold; C8 residual window
measured and documented; invariant sweep clean after every test.
*Blocks:* Gate C implementation (G3), Phase 4 closure.

### G3 — Gate C fencing integration
*Entry:* G2 pass. *Work:* implement joint claim flow per file 15:
phase order rate→fetch→reserve→persist→finalize; claim-time storage
read advisory only; persist-caller finalize obligation in joint flow;
rate tables added to reconciliation relation decomposition (file 15
change 4); S-4 admission-order vs B fetch-fairness composition stated
in code/docs.
*Pass:* G2 matrix re-run green against Gate C code (not just the
pre-Gate-C composition); no orphan-reservation path (C3/C4/C9);
B5 hooks retired or kept test-only.
*Blocks:* integration (Phase 5).

### G4 — Retention invariants + lifecycle completeness
*Entry:* E1. *Work:* full invariant sweep set after destructive
steps (clusters without canonical = 0, multi-canonical = 0, orphan
occurrences = 0, dangling `merged_into` = 0, tombstone kind/state
completeness, 9 never-conflate queries); canonical promotion
regression (three ordering constraints from Phase 2 re-verified
against Phase 3/4 code); rediscovery paths (repost-rejoin stage 0/1/2,
deferred re-presentation, vanish expiry); E4-F1 expired-tombstone
prune verified (expired∧stage2 only, unexpired count unchanged);
operational record growth bounded (batch log 30 d, reservation
ledger prune, deferred audit prune — measured row growth over a
simulated 90 d run, labelled simulated).
*Pass:* all sweeps clean PG16+PG17; promotion + rediscovery suites
green; op-record growth inside its 30 d retention arithmetic.
*Blocks:* Phase 4 closure.

### G5 — Trigger finalization (M18 + S5 inputs)
*Entry:* G1; C M18 handoff received (else gate stays **blocked**,
labelled not measured — never estimated-substituted); DEP-E-S5
reservation accepted (9.28 MiB provisional @10k, range 5.2–9.28).
*Work:* replace interim skill reserve (174–182 B/job + 3–6 MiB
estimated; `SKILL_BYTES_PER_JOB = 0` placeholder) with M18 realized
measurement on one consistent basis; reconcile limiter reservation
against integrated `pg_database_size` decomposition without
double-counting (rate tables named in reconciliation per G3);
finalize T-S1 320 / T-S2 360 triggers and Gate A ceilings against
the reconciled capacity model (400 MiB binding; D-2 ceilings
unchanged); D wave inflow/width reports folded into λ̂ calibration
notes.
*Pass:* capacity restatement with every input labelled
measured/estimated; triggers frozen or explicitly carried as
provisional with the missing input named.
*Blocks:* Phase 4 closure; hosted-adoption prompt (separate).

### G6 — Reservation reconciliation + rollback rehearsal
*Entry:* E1. *Work:* reservation ledger reconciliation under crash
injection (kill mid-reserve, mid-persist, mid-finalize; epoch
rollover with in-flight reservations); drift classification
(silent/warning/review) verified against injected drift; rollback
rehearsal on clone: 0025 (+0026 integrated) explicit-revision
downgrade/re-upgrade on PG16+PG17 with data present, parity 19/19
per cycle, per-relation before/after inventories incl. tombstone
sub-budget and accounting-table sizes inside 400 MiB.
*Pass:* zero phantom accounted bytes after every crash path;
rollback cycle clean both engines; inventories reconcile.
*Blocks:* Phase 4 closure.

### G7 — change_event audit authorization (Decision-4)
*Entry:* Phase 2 capture-and-delete decision record. *Work:* record
audit-history implications of P1 `change_event` capture-and-delete
(what history is destroyed, what the tombstone/batch-log retains,
reconstruction limits); verify the authorization basis (Phase 2
ratification evidence) before permanent adoption; if authorization
is insufficient, gate stays **blocked** pending Uzair decision —
adoption does not proceed on implementation momentum.
*Pass:* written audit record + authorization verified, or explicit
Uzair decision recorded. *Blocks:* permanent adoption (not Phase 4
test execution).

### G8 — 36 offline-failure reconciliation consumption (Decision-4)
*Entry:* E5 report (sibling assignment: reconcile the 36 reported
pre-existing offline failures against the green S1 baseline with
cause evidence). *Work:* consume E5's per-failure disposition —
each of the 36 classified with cause evidence (baseline defect /
environment / Phase 3 regression); any Phase 3-caused failure
becomes a Phase 4 fix item; "pre-existing" without cause evidence is
rejected as a disposition.
*Pass:* 36/36 dispositioned with evidence; zero unexplained;
regression-caused items fixed and re-verified.
*Blocks:* Phase 4 closure.

### G9 — W1–W17 latency acceptance boundary (Decision-4)
*Entry:* Phase 2 W1–W17 correctness PASS stands. *Work:* record
explicitly that latency acceptance remains **not measured** (S4 not
dispatched; +509 is a result-set change, not latency evidence);
define what would measure it (S4 diagnostic/full under its own
approval) without dispatching it. Phase 4 does not claim, imply, or
borrow latency acceptance from correctness results.
*Pass:* boundary recorded in Phase 4 report + register; no latency
claim anywhere in Phase 4 evidence. (This gate passes by honesty,
not by measurement.)

### G10 — Cumulative S1 guard patch procedure
*Entry:* integrated candidate exists (Phase 5 integration of
A/B/E + C/D/F as applicable). *Work:* re-measure DB collection on
the integrated head — `pytest --collect-only tests/db` count, never
summed from per-track numbers (E-only 302, D 277, F 302 are inputs,
not the answer); prepare the operator patch setting
`EXPECTED_DB_TEST_COUNT` in
`.github/workflows/s1-postgresql-verification.yml` (currently 247)
to the measured integrated count; Uzair pushes the workflow file via
the operator route (GitHub App cannot); fresh S1 dispatch PG16+PG17
by Uzair.
*Pass:* guard equals measured integrated collection; S1 run green
both legs at the integrated SHA. *Blocks:* integration closure.

## 2. Sequence summary

```
E1–E5 entry → G1 constants ─┐
              G2 deadlock ──→ G3 Gate C ─┐
              G4 invariants ────────────┤
              G6 reconciliation/rollback┤→ Phase 4 closure → Phase 5 integration → G10 guard + S1
              G5 triggers (needs M18) ──┤
              G7 audit authorization ───┤ (blocks adoption, not testing)
              G8 E5 consumption ────────┘
              G9 latency boundary (recorded throughout)
```

G2/G4/G6 run in parallel workstreams; G5 waits on C M18; G3 waits
on G2; G10 is Phase 5's exit, prepared here so integration does not
improvise it.

## 3. Phase 4 closure criteria

- G1–G6, G8 pass on measured evidence (PG16+PG17 where DB-bound);
  G5 pass or blocked-with-named-input (M18) — blocked G5 means
  Phase 4 closes **partial**, triggers provisional, stated plainly.
- G7 authorization verified or Uzair decision recorded.
- G9 boundary recorded; zero latency claims.
- 41 named safeguard tests all executed with results (T-S1-01…10,
  T-S2-01…06, T-S3-01…08, T-S4-01…09, T-S5-01…08) — complete-set
  accounting, no silent skips.
- Preservation push at Phase 4 milestone (base = push #4 landed
  SHA, re-verified before execution per the base-deviation rule).
- Register (06) + resume handoff (12) updated; hosted adoption
  remains a separate prompt (fresh 0021 backup, clone rehearsal,
  hosted quota accounting incl. WAL/backups **not measured**).

Skipped (ponytail): no new test design beyond file 19 (G2 consumes
it); no S4 dispatch (own approval); no hosted steps.
Risk to know: G5 is hostage to C's M18 timing — the checklist is
built so G5-blocked degrades Phase 4 to partial rather than stalling
G1–G4/G6, but trigger finalization must not be faked with the
interim reserve to close the phase.
