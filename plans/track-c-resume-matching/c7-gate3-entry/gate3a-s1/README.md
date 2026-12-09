# Gate 3a S1 measurement (disposable PG16 + PG17)

Builds the C5 schema design (spec DDL, not a migration) on fresh disposable
clusters, loads dictionary v1 (canonical artefact `3b9f3598…`), measures
fixed/marginal storage vs the strict 8 MiB / 200 B-per-job ceilings, and runs
the pre-reservation M24 subset. Scripts: `build_schema.sql`, `load_and_measure.py`,
`m24_subset.sql`. Results: `S1_MEASUREMENT_REPORT.md` + `results_pg16.json` /
`results_pg17.json`. Disposable only; hosted not measured.
