# 31 — VA delta-varint approval record (2026-12-09 19:20 IST)

## 1. Decision

**APPROVED (Uzair, 2026-12-09 19:20 IST):** VA delta-varint
encoding proceeds under the existing S11 + two-epoch
architecture (D-E-23). Register: **D-E-27**, superseding
D-E-26's "VA decision pending; nothing adopted" visibly in
the register, checkpoint §49 addendum, file 30 §4/§6 and
file 25 §6.4.

Binding conditions (from the approval):

- Full matching coverage preserved; **no automatic coverage
  reduction** and no budget increase authorized.
- Lossless decoding; scoring correctness, ranking, security
  and historical-epoch guarantees preserved.
- All ceilings unchanged: 400 MiB budget; fixed ≤8 MiB;
  marginal ≤200 B/job; D-2 displacement 7,900 / 8,400 /
  7,300 / 11,200; pressure thresholds 320/360 MiB; tombstone
  24/40 MiB.
- Implementation coordinated with Track C.

## 2. Evidence status (labelled)

- VA encoding delta **−44.7 B/job → 188.25 @W1**: measured
  by C on the S11 disposable measurement (file 30 §4 basis).
  This is a measured encoding delta, **not** a Gate 5
  realized-density result.
- S11 fixed 0.625/0.633 MiB: **pass** (measured disposable,
  D-E-26). Unchanged by VA.
- Marginal at measured density 196.28 B/job: **pass thin**
  (pre-VA encoding). W1 un-encoded 232.98: **fail**. VA
  realized marginal at both densities: **not measured** —
  owed by C (see §3).
- Displacement: **pass** on pre-VA measured points (D-E-26);
  VA displacement margins are arithmetic on measured inputs
  (**estimated** until C's VA set lands).
- **G5 marginal criterion (D-E-25 #2/#4): partial** until
  the final VA implementation is measured and accepted.
  G5 overall remains **partial**; E-R06 guard armed.
- Planning charge stays **233 B/job** (conservative, W1
  un-encoded) until the VA measured set lands; admission
  marginal stays 5,598. No constant changes in this record.

## 3. Owed verification (C, before freeze)

1. VA implementation under S11 + two-epoch; lossless
   decode proof (round-trip equality on the M24 corpus).
2. Physical storage cost at **both** densities (5.911 and
   W1 8.494 skills/job): heap + index overhead, update
   amplification (epoch publish / churn waves), runtime
   performance (picker latency, cold load, RSS vs the
   pre-VA measured local figures in D-E-26).
3. M24 re-verification on the VA encoding (correctness,
   ranking, security, historical-epoch behavior).
4. Gate 5 realized-density marginal + displacement set on
   the VA encoding.

Any binding-ceiling failure in the VA set stops and reports
with measured evidence; no silent relaxation.

## 4. Freeze sequence (unchanged procedure, now unblocked)

1. C delivers final VA measured set (§3).
2. E recomputes sustainable retained-job capacity on the VA
   set (file 30 §3 method).
3. E re-proves E-R01 reservation coverage on the final
   schema + realized inputs (file 30 §5 procedure; acceptance
   coverage ≥1.0× both engines — **not done**).
4. E consumes B37 staging measurements (D-E-24 envelope).
5. G5 constants frozen only after every D-E-25 criterion
   passes; E-R06 guard disarms only at that freeze.

## 5. Push #9 candidate manifest (prepared, NOT pushed)

Base: push #8 landed SHA (documentation package `ea5f83d`)
— push #9 issues only after #8 lands and its SHA is read
back. Range `feab4f0..HEAD`:

- `IMPLEMENTATION_CHECKPOINT.md` — §49 addendum (VA
  approval). Blob at new HEAD recorded in §6 below.
- Docs sync owed after #8 lands (not touched in this
  record; push #8 owns `docs/track-e-storage-retention/`):
  `06-decision-register.md` (D-E-27 + D-E-26 supersession),
  `25-phase5-preparation.md` (§6.4 VA-approved block),
  `30-g5-s11-consumption.md` (§4 status + §6 supersession),
  `31-va-approval-record.md` (new). Workspace SHA-256s in §6.

Manifest file: `PUSH9_MANIFEST.txt` beside this record
(paths + SHA-256; blob SHAs computed at issue time from the
frozen HEAD). Secret scan: run at issue time per -09-01.
Collection reference: E-only 393 (milestone, frozen
PYTHONPATH scope) — re-measure at issue if code changes;
this record changes no code.

## 6. Hashes

Recorded at commit time (see git log for the local commit;
SHA-256 of workspace files computed in the manifest).

## 7. What was not done / limits

- No VA implementation or measurement (C-owned, pending).
- No E-R01 re-proof execution (procedure only, file 30 §5).
- No B37 consumption (B-owned, pending).
- No trigger freeze; G5 partial; E-R06 armed.
- Hosted figures, W1–W17 latency, integrated storage:
  **not measured**.
- Push #9 prepared only; no push executed by this record.
