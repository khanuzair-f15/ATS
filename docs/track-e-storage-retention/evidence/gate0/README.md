# Gate 0 — Baseline Pin Verification (JI-PROMPT-2026-12-08-02, Workstream A)

Read-only verification of the post-operator pin candidate `e17b5633cc5d720f7e91a4737274c40c62271520` on `khanuzair-f15/ATS` (`final-backend-integration`): ancestry, S1 workflow blob + guard 247, `main` integrity, migration files and lineage at 0024 (incl. retired-0018 handling), DB test collection re-measurement, fresh-S1 status, and hosted-untouched evidence.

**Verdict: partial — Gate 0 not passed.** All pin-side questions pass; fresh S1 PG16/17 at `e17b5633…` is **not measured** (no run recorded; dispatch outstanding). The draft pin record in the verification file is **NOT ESTABLISHED** until S1 reads back green on both legs. Implementation code remains blocked until then.

## Files

- `GATE0_VERIFICATION.md` — per-question verdicts (pass / fail / partial / estimated / not measured / blocked) with read-back evidence, draft pin record, single remaining blocker, skipped items, and risks.

## Reproduce

- GitHub read-backs: `/opt/hatch/bin/github call-read-tool --name list_commits` (branch + at-SHA), `get_file_contents` (`.github/workflows/s1-postgresql-verification.yml` and `migrations/versions` at `e17b5633…`). Note: `get_commit` is outside the reviewed read-only set, and the MCP server exposes no Actions run listing.
- Migration lineage: parse `revision`/`down_revision` across `migrations/versions/*.py` in repo-integration (24/24 blobs match the pin).
- DB collection (identity matters — the venv editable install points at the old `repo/src` checkout): `PYTHONPATH=$PWD/src:$PWD python -m pytest tests/db --collect-only -q` with proxy env vars unset → 247 collected, 0 errors.
