# S11 artefact-residency — design (workstream A)

Gate 3a S1 measured C5 fixed cost at 16.727 MiB vs the ≤ 8 MiB
ceiling; Uzair adopted S11 (artefact-residency) on 2026-12-09. This
directory holds workstream A's deliverables; workstreams B
(measurement) and C (M24) run in parallel and own their own paths.

| File | Contents |
|---|---|
| `S11_DESIGN.md` | Residency table (every C5 table/column), artefact formats, pointer/flip/rollback semantics, fail-closed matrix, M22/M23 preservation, guard-equivalence map. §11: amendment A2 (two-epoch weights retention, Uzair Decision 2) with compatibility verdicts. §12: explicit residency matrix (A3) — every data class PG/artefact/derived/stateless, weights 2-epoch detail, contract-semantics confirmations, divergence register (D-APP-1…4 approved; STOP-1/2/3 RESOLVED by coordinator ruling, A4). |
| `s11_schema.sql` | PG-resident schema delta as a spec build (not a migration): extended version/epoch registries, slim `skill_id_registry`, F-C7-1 `recorded_seq` fix, rewritten guards, A2 retention (`dropped_at`, retention trigger, cursor-state function), STOP-2 publish-guard trigger, STOP-3 dictionary-retention check in cursor-state. Smoke-verified on disposable PG16. |

Implementation: `src/jobindex/skills/artifacts/` (manifest
build/verify, loader + currency gate, weights artefacts,
stage→verify→flip transitions). Tests: `tests/skills/artifacts/`
(offline, incl. verification over the canonical v1 artefact
`3b9f3598…`).

Status labels: design + disposable implementation only. PG fixed-cost
figure (≈ 0.8 MiB) is an estimate until workstream B measures it;
hosted behaviour not measured; no migration authored.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/c7-gate3-entry/s11/design`: S11 artefact-residency — design (workstream A).

### Files contained in this directory

- `README.md`
- `S11_DESIGN.md`
- `s11_schema.sql`

### Subdirectories and their responsibilities

- (none)

### Interfaces

Documents and evidence consumed by the Track C coordinator and Gate 6 integration; no runtime interface.

### Configuration

No configuration; contents are records. Reproduction commands, where applicable, are in the individual reports/scripts.

### Operation

Read-only records. Scripts in this tree, where present, run only against disposable local databases (loopback).

### Testing

Evidence is verified by re-running the recorded harness/script against a disposable database and comparing the recorded result files; see the folder's reports.

### Dependencies

Depends on the Track C code at the recorded commit and, for measurement folders, disposable PostgreSQL 16/17 clusters.

### Known limitations

- Contents reflect the Track C baseline at commit `69585f4`
  (2026-12-10); sibling workstream changes land through Gate 6
  integration and are not reflected here until merged.
- Hosted/production behaviour is not measured by anything in this
  directory; all database evidence is local/disposable.

### Change history

- 2026-12-10: directory record added by Track C Workstream F README
  audit (baseline `69585f4`); pre-existing content above is
  unchanged.
