# Gate 1B — quota-domain evidence (JI-PROMPT-2026-12-08-01, Track C → C2 revision)

Per-platform quota-domain evidence table for all 78 platforms (58 ATS + 20 job
boards) per M17/M3, produced read-only on 2026-12-08. **Revised by Track C2** per
Uzair's six pre-Gate-1B corrections: four independent evidence fields per row
(hostname / quota-domain / numeric quota / extraction authorization), 28 corrected
rows, constraint types distinguished (pacing/burst/concurrent/daily/polling), 17
NOT ACTIVATABLE routes flagged, and the 0.5 rps platform-wide default reclassified
as an unapproved Gate 1B candidate pending the throughput model. PostgreSQL
coordination benchmarks are never justification for raising upstream quotas (see
binding note in the MD). The lead coordinator owns the Gate 1B domain/mechanism
selection; this folder is the evidence it decides from.

## Files

- `quota_domain_evidence.md` — changelog, field definitions + counts, corrected
  rows, NOT ACTIVATABLE routes, decision-critical platforms, platform≠host≠quota
  flags, candidate defaults, compact table.
- `quota_domain_evidence.csv` — full 78-row table: API hosts, tenant addressing,
  documented quota + scope, robots/ToS constraints, domain assignment + keys, the
  four evidence fields with bases, `constraint_types`, extraction-authorization
  status, `previous_rolled_up_label` + `correction_note` for traceability, flags,
  decision-critical marker, unknowns + resolving evidence, verification status.

## Sources

Discovery specs/dossiers/samples and `platform_api_matrix.csv` under
`../../platform-api-discovery-2026-12-07/`; connector code under
`../../../repo-integration/src/jobindex/connectors/` (read-only). No live upstream
requests; no repo changes.

## Parent

`../README.md` (distributed-limiter evidence root) and the prompt review
`workspace/goals/jobindex-q22-q23-cloud-experiments/files/jobindex-distributed-limiter-review-2026-12-08.md` (§6, Gate 1B).

## Complete inventory (corrected 2026-12-08)

- quota_domain_evidence.md / .csv — corrected domain table (27 columns, 78 rows)
- GATE1B_SELECTION_2026-12-08.md — architecture selection presented for approval
- ENRICHMENT_FOLLOWUP_CONTRACT_DRAFT.md — draft contract (DEP-E-I6)
- COORDINATION_TRACK_C_2026-12-08.md / _D_ / _E_ / _F_ — cross-track records
- PRESERVATION_MILESTONE_B1_2026-12-08.md — B1 push record (branch track-b/gate1b-b1-2026-12-08 @ 0ccba171…; WIP evidence snapshot @ 47589c39…)
- b1_paths.bin — NUL-delimited B1 push manifest
- model/ — throughput model (see model/README.md)
