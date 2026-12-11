# skills/artifacts — S11 artefact-residency

Dictionary bulk (skills, aliases, mappings, per-epoch weights) lives
in versioned build artefacts; PostgreSQL keeps authorization-critical
state plus the SHA-pinned current-version pointer. Design and spec
SQL: `plans/track-c-resume-matching/c7-gate3-entry/s11/design/`.

| Module | Role |
|---|---|
| `manifest.py` | Manifest build/verify: SHA-256 pinning, counts/gates computed from payload, ID-stability vs the append-only registry, format-version gate, build-time validations replacing the removed PG guards. |
| `loader.py` | Bundle load + full verification, fail-closed exceptions, PG-pointer currency gate (`ArtifactGate`), epoch servability classification for M22 cursors, in-memory indexes incl. the app-side skill picker. |
| `weights.py` | Per-epoch weights artefacts: derivation via the frozen formula in `matching/idf.py`, canonical bytes, verification by recomputation. |
| `transitions.py` | Stage → verify → flip state machine and rollback against the `PointerStore` protocol (PG calls behind the protocol; tests run offline). Two-epoch retention (A2): publish drops every epoch outside {current, predecessor} in the same transaction. STOP-2: publish is blocked pre-flip (`PublishBlocked`) while unresolved suspects would leave >2 retained artefacts. |
| `epoch_manager.py` | M22 §4.2 suspect-resolution automation: safety determination (stored `(df_hash, N)` vs live serving-base recomputation — clear on proof, condemn `unsafe` otherwise), then a fresh epoch publish over the post-revoke df when no servable current remains. Decisions execute through the migration-0037 definer functions, which re-derive the live df in SQL (worker proposes, definer decides); `safety_decision` mirrors the definer rule for offline Python≡SQL pinning. |

Rules that must not regress:

- Unverified bytes are never served. Any `ArtifactError` means skill
  features unavailable; plain search is unaffected.
- Weights retention is exactly 2 epochs per dictionary (current +
  predecessor). A dropped epoch is unservable even if its bytes are
  still in the bundle, and can never become current again; cursors
  pinned to it restart (M22), never re-score.
- An instance serves only the version the PG pointer names
  (`ArtifactGate.ensure_current`); in-flight operations pin an
  immutable snapshot at start.
- Servability/epoch-state checks read PG fresh at validation time
  (STOP-1): a pointer TTL may cover dictionary-version propagation
  for staging only, never servability — suspect/unsafe and
  dict-retired take effect from their commit.
- PG-pinned counts/gates are cross-checked against recomputation
  at load and at flip verification (F-S11-2): pointer reads carry
  the pins; a dishonest staging write (forced-zero pending,
  drifted counts) is refused fail-closed, never served.
- Artefacts contain dictionary data only — no source evidence, no
  permission state (M23 checks stay PG-side).
- Artefacts ship in the deployment bundle; nothing is fetched at
  request time.

Tests: `tests/skills/artifacts/` (offline; includes a verification
pass over the canonical v1 artefact).

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

S11 artefact-residency implementation: dictionary bulk lives in versioned build artefacts; PostgreSQL keeps authorization-critical state plus the SHA-pinned current-version pointer.

### Files contained in this directory

- `README.md`
- `__init__.py`
- `loader.py`
- `manifest.py`
- `transitions.py`
- `weights.py`

### Subdirectories and their responsibilities

- (none)

### Interfaces

Python package modules imported by `jobindex.skills` consumers; see module docstrings and `src/jobindex/skills/README.md`.

### Configuration

No directory-local configuration files; runtime settings come from `jobindex.settings` (environment variables).

### Operation

Library code only; nothing in this directory is run as a standalone process in production.

### Testing

Offline tests under `tests/skills/` (see `FINAL_REGRESSION_BASELINE.md` for the 69585f4 baseline counts).

### Dependencies

Standard library plus project dependencies declared in `pyproject.toml`; PostgreSQL access goes through the `jobindex.db` layer.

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
