# Combined regression evidence — Track F Phase 2 (2026-12-08)

Integrated tree local HEAD `495599b0c1722cd006eb1790bfea9d1d96018e69`
(push #4 content). Disposable clusters, migration-built via
explicit revision `alembic upgrade f06_mf1_publication_policy`.

- DB suite (`tests/db`): **302 passed, 0 failed on PG16**;
  **302 passed, 0 failed on PG17** (PASS both legs).
- Offline suite (`tests/` excluding `tests/db`, proxies
  unset, `PYTHONPATH=src`): **1439 passed, 1 failed**.
  Failure: `tests/test_search_routes.py::test_deployment_entrypoint_rejects_local_opt_in`
  (500 vs 503), reproduced identically on unmodified
  baseline `4032085…` and the integrated tree — pre-existing,
  VM-environment-dependent; S1 CI at pin `e17b5633…` passed
  the suite. Reproduction:
  `env -u HTTP_PROXY -u HTTPS_PROXY -u http_proxy -u https_proxy -u NO_PROXY -u no_proxy PYTHONPATH=src python -m pytest tests/test_search_routes.py::test_deployment_entrypoint_rejects_local_opt_in -q`
- Ruff + Mypy clean on integrated tree (per workstream
  records + coordinator re-runs).
- Environment note: disposable clusters must live on
  disk-backed storage (tmpfs /tmp is 512M; a full /tmp
  killed a PG17 cluster mid-run with WAL write failure —
  infrastructure artifact, re-run clean after relocation).
