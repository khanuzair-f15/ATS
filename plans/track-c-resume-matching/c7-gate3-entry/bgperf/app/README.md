# Track C app-side measurement consolidation (M20)

Local/disposable only. Re-measures and extends the S11 app-side figures
(`../../s11/measure/app_results.json`) with the real loader
(`src/jobindex/skills/artifacts/loader.py`) at HEAD 49d9674.

- `app_measure.py` — harness: bundle build (same construction as S11),
  6 fresh cold subprocesses per format (raw JSON, gz), stage/RSS
  decomposition, picker linear-vs-trigram benches, VA codec bench,
  compact-bundle sizing estimates.
- `results.json` — full machine-readable results (all runs).
- `APP_SIDE_MEASUREMENTS.md` — consolidated M20 report; supersedes S11
  app-side figures where stated.

Run: `python3 app_measure.py results.json` (writes bundle to
`/tmp/trackc_app_bundle*`). Hosted / Vercel serverless behaviour is NOT
measured here.
