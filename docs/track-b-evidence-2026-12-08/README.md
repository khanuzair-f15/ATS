# Track B evidence (JI-PROMPT-2026-12-08-01, 2026-12-08/09)

Start here: **[GATE5_CONTRACTS_V3.md](GATE5_CONTRACTS_V3.md)** —
versioned Gate 5 contracts (B70; supersedes V2/V1): limiter
(incl. B60 poll-token semantics), adaptive segment sizing
(+ B53 experimental `R_part`, adoption pending), persistence,
dedup (+ B61 reconciliation sweep), enrichment, storage
admission (B64 lifecycle semantics), and the §2.6 conformance
matrix. Then **[ACCEPTANCE_MATRIX.md](ACCEPTANCE_MATRIX.md)** —
42-row cumulative acceptance matrix (25 PASS local / 11 PARTIAL /
3 BLOCKED / 3 NOT MEASURED hosted). Then
**[TRACK_B_HANDOFF.md](TRACK_B_HANDOFF.md)** — final Track B
implementation handoff through B70 (milestones, contracts, PERF
register, test inventory, Step 6 + hosted acceptance
requirements, continuation instructions).

Subdirectories: `gate1b-quota-research/` (B7), `gate2/` (Gate
2/2B), `gate2b-spacing/` (B6), `gate2b-wal/` (B10),
`gate2b-wal-opt/` (B14), `gate3-profiling/` (B12), `gate3-opa/`
(B15), `gate3-phased/` (B19/B20/B25), `gate4/` (B9/B11),
`step6-perf-rerun/` (B23/B24). Earlier gates (0/1A/1B/3 Step 1):
`integration/evidence/distributed-limiter-2026-12-08/`.
Preservation manifests: `PRESERVATION_MANIFEST_B18_B20.txt`
(superseded), `PRESERVATION_MANIFEST_B18_B26.txt` (landed
`0ce1f427…`), `PRESERVATION_MANIFEST_B28_B34.txt` (landed
`ebc1db70…`), `PRESERVATION_MANIFEST_B35.txt` (landed
`701eb73c…`), `PRESERVATION_MANIFEST_B36_B43.txt` (landed
`227dd2be…`), `PRESERVATION_MANIFEST_B46_B49.txt` (landed
`3bb9c3a7…`), `PRESERVATION_MANIFEST_B51_B59.txt` (landed
`734b22b9…`, 32/32). Approved prompt (verbatim):
`APPROVED_PROMPT_JI-PROMPT-2026-12-08-01.md`. Running record:
`IMPLEMENTATION_CHECKPOINT.md` §39 at the worktree root.
