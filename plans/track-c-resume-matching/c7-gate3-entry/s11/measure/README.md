# S11 artefact-residency measurement (disposable PG16 + PG17 + app-side)

Measures the S11 residency split on fresh disposable clusters: PG holds
the dictionary-version registry, the weights-epoch registry (weights
artefact SHA pins; weights rows artefact-resident), the skill approval
record (+`recorded_seq`, F-C7-1 fix), publication fold reuse,
occurrence/job evidence columns, extraction state and the activation
guard over manifest-pinned counts; skills/aliases/mappings/weights live
in the signed build artefact (`dictionary_v1.json` `3b9f3598…`).

Schema under measurement: workstream A's `../design/s11_schema.sql`
(@811a4d9, spec build, not a migration). Scripts:
`base_schema.sql` (pre-C5 stubs for marginal deltas),
`load_and_measure_s11.py`, `app_side_measure.py`,
`weights_artifact.py` (shared deterministic synthetic weights artefact),
`run_all.sh` (recreates `s11_full`/`s11_base` on ports 55491/55492,
loopback only). Results: `S11_MEASUREMENT_REPORT.md`,
`results_pg16.json`, `results_pg17.json`, `app_results.json`,
`MARGINAL_REDUCTION_PACKAGE.md` (W1-density decision package),
`E_HANDOFF_DRAFT.md` (M18 eight-field handoff for E G5).
Disposable only; hosted not measured.
