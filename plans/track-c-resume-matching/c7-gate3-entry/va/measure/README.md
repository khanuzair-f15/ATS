# VA measurement

`load_and_measure_va.py` + `run_va.sh` (disposable clusters
55491 PG16.16 / 55492 PG17.12, loopback only; hosted not measured).
Three DBs per engine: `va_full` (S11 + VA delta), `va_old` (S11 only,
A/B), `va_base`. Outputs `va_results_pg16.json` / `va_results_pg17.json`,
summarized in `VA_MEASUREMENT_REPORT.md`; `E_HANDOFF_FINAL.md` is the
final M18 eight-field handoff for Track E (patch-ready).
`va_schema_delta_DEBUG_LOCAL.sql` is a labelled harness-debug fallback
only — reported results used the real `../schema/va_schema_delta.sql`
(SHA-256 recorded in the results JSON).
