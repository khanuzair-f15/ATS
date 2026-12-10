# Register / checkpoint delta — Gate 3a schema duties + Gate 3c worker contract (2026-12-09)

Patch-ready for the shared cross-track dependency register
(single-writer via coordinator) and checkpoint §20. Evidence:
`c7-gate3-entry/gate3a-duties/` (`duties_schema.sql`,
`run_duties.py`, `GATE3A_SCHEMA_DUTIES.md`,
`GATE3C_WORKER_CONTRACT.md`). Labels: disposable PG16.16 +
PG17.12 measured; hosted not measured; integrated (Step 6 /
Gate 5) re-proof retained. No new DEP-C ID assigned here.

## Gate 3 tracker rows — update

> **Gate 3a schema duties F-3B-1/F-3B-5: CLOSED at spec-schema
> level (measured).** Same-transaction stale-mark triggers
> (approvals both keys, M23 basis, occurrence lifecycle,
> description hash, dictionary flip) exclude revoked skills from
> serving at the mutation's commit (R1); epoch guard auto-bumps
> on any stale transition and recompute write-back CASes
> epoch = OLD+1 through a definer function, so outdated
> recomputation cannot reintroduce revoked/purged skills (R2).
> 56/56 checks PASS PG16+PG17 incl. concurrent reads,
> revoke-vs-recompute races, dictionary change mid-flight,
> interrupted transactions, stale-worker retry storms.
> F-3B-2 closed (dict-currency serving predicate); F-3B-3 closed
> at spec level (skill_worker least-privilege role, definer-only
> materialization path, reader surface re-asserted post-VA).
> M24: PASS 18 / PASS-PRIOR 2 / PARTIAL 11 / NOT-RUN 10 (P2
> PARTIAL→PASS spec-schema level; overall M24 not declared PASS;
> integrated re-proof at Gate 3c/5 retained). Reserved migration
> must create these objects; migration authoring still waits on
> central reservation.

> **Gate 3c worker contract: FROZEN (document).**
> `GATE3C_WORKER_CONTRACT.md` inherits B's complete sizing logic
> (actual N at admission, touched count T, pairs coefficient
> 0.001, remaining-deadline accounting vs 15 s budget + 3.0 s
> holdback + 12 s ceiling, bounded-memory admission, fail-closed
> deferral as budget_deferred) plus C clauses (frozen lock
> order, epoch CAS, choose_segment_size sole sizing authority,
> Python-codec incremental recompute default, F-3B-6 fencing
> predicate, short serving read transactions). Oversized-pool
> liveness limitation (N≈18,298, estimated) retained separately:
> sizing compliance ≠ liveness guarantee. Fixed-500 reserve
> finding stays closed unless an adaptively sized segment
> violates its reserve (re-open condition stated in contract).

## DEP-C-32 row — no change

Locally supported under adaptive sizing (§19 / B §39.48);
segment-level re-proof at Step 6 / Gate 5 retained. The Gate 3c
contract consumes `choose_segment_size` from B's Gate 5 contract
publication; C does not fork the sizing logic.

## DEP-C-32 / Gate 3c worker contract — B Gate 5 alignment (2026-12-09, checkpoint §22)

> **B normative sizing contract pinned; C aligned.** B published
> `GATE5_CONTRACTS_V1.md` §2 (SHA-256 `e2c78dae…`, B56 `21a1948…`,
> local — rides B's next preservation batch; B1–B50 remotely
> verified @ `3bb9c3a7…`). C's `GATE3C_WORKER_CONTRACT.md` §2 is
> clause-aligned to B §2A/§2B (Appendix A, AL-1…AL-9). Two
> divergences dispositioned, none silently forked: AL-3 (C's
> stricter T clause superseded by B's conservative `T = S`
> fallback) and AL-4 (B's 64 MB memory model adopted unchanged;
> its index term flagged as a conservative proxy for C's recompute
> working set pending Gate 3c profiling via B contract revision).
> Fixed-500 confirmed not an approved mode; partitioned `N_eff`
> pricing excluded until the approved re-derivation returns;
> B36 liveness bounds + structural blocking adopted (blocked
> recompute limits freshness, never serving exclusion).
> DEP-C-32 remains locally supported; Step 6/Gate 5 segment
> re-proof + hosted re-measurement retained. Pin updates to the
> remotely verified SHA when B's batch lands.
