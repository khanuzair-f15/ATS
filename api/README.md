# api — Extraction API surface

## 1. Purpose and responsibilities
This directory contains the extraction API surface used by the backend acquisition
workers. `extract.py` is the entrypoint for controlled extraction runs. This directory
is part of the extraction path, which is separate from and unchanged by the public
read-only search contract (`docs/openapi.yaml`).

## 2. Files contained in this directory
- `extract.py` — Extraction entrypoint used by workers for controlled, credentialed
  extraction runs.

## 3. Subdirectories and their responsibilities
None. This directory contains files only.

## 4. How the directory's components work
- `extract.py` is invoked by the backend worker fleet (scheduler/scheduler concerns),
  not by the public search API.
- It is intentionally separate from the read-only search path: the public API
  (`GET /v1/*`) never calls into this directory.

## 5. Dependencies and interfaces
- Depends on extraction credentials resolved from the environment (ADR 0005), never
  committed to the repository.
- No interface is exposed to the frontend or to public search.

## 6. Relevant configuration
- Credentials are resolved from the environment keyed by `source.id` (ADR 0005); no
  secrets are committed.

## 7. Usage, development and testing instructions
- Extraction runs are backend/worker concerns; they are out of scope for this contract
  phase.
- CI never touches the network; connector tests replay recorded fixtures
  (`plans/jobindex-blueprint.md` invariant 7).

## 8. Known limitations and useful maintenance information
- This directory is part of the extraction/write path. The public search contract
  requires a read-only search database role with no access to extraction credentials or
  write functionality (ADR 0006 §7).
- No deployment or infrastructure configuration changes are made in this phase.

## 9. Dated change history
- 2026-11-28: Documented as part of S4-B2 contract corrections (folder documentation
  rule, issue 12). No content change to `extract.py`.
