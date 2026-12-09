# S11 artefact-residency — design (Track C, Gate 3a follow-on)

**Authorization:** Uzair 2026-12-09 (S11 adopted from the Gate 3a S1
decision package). **Scope:** design + disposable implementation only.
No migration is authored here; `s11_schema.sql` in this directory is a
spec build in the same sense as `gate3a-s1/build_schema.sql`. Hosted
behaviour is **not measured**; nothing here touches hosted state.

**Problem (measured):** C5 as-built fixed cost is **16.727 MiB** vs the
≤ 8 MiB ceiling (PG16.16 + PG17.12 agree;
`gate3a-s1/S1_MEASUREMENT_REPORT.md` §2). The bulk is dictionary
reference data that PostgreSQL stores but never computes over at query
time: `skill_alias` 6.203 MiB, `skill_dictionary` 4.906 MiB (of which
the label trigram index alone is 3.305 MiB), `skill_upstream_mapping`
2.867 MiB, `skill_weights` 2.609 MiB @ 5 epochs. Extraction already
runs worker-side in Python over the build artefact; matching needs
only `job.skill_ids` plus per-epoch weights. S11 aligns residency with
consumption: **dictionary bulk lives in versioned build artefacts;
authorization-critical state stays in PostgreSQL.**

**Delta vs the S1 report's S11 line:** the report priced S11 at
≈ 2.8 MiB with weights retained in PG. This design additionally moves
per-epoch weights to artefacts (SHA-pinned in the PG epoch row), so PG
fixed cost falls to the slim registry + version/epoch/approval rows
only (estimate §9, to be measured by workstream B). The report's
displacement conclusion (PASS all at p=1) is unchanged or improved.

**Amendment A2 (2026-12-09, Uzair Decision 2 via Track E relay):**
weights retention is **exactly 2 epochs** per dictionary (current +
previous), replacing the freeze's current+4 servable cap and the S1
report's 5-epoch pricing assumption. §11 records the amendment and
its compatibility verdicts; §§2.6/2.7/4.2/5/6.1/7.1 are amended
inline.

## 1. Residency principles

1. **PostgreSQL is the authority for anything that can authorize,
   permit, or incriminate**: approvals, permission basis, epochs
   registry and lifecycle, provenance, occurrence evidence, extraction
   state, activation guard, and the current-version pointer.
2. **Artefacts carry only dictionary reference data**: skills, labels,
   aliases, upstream mappings, ID registry, and derived per-epoch
   weights. Artefacts contain **no source evidence, no job data, no
   permission state** (M23 boundary, §7).
3. **Every artefact byte that can affect behaviour is SHA-256-pinned
   in PostgreSQL** before it can be served. An instance serves skill
   features only when its loaded artefact SHA equals the PG pointer
   (§4); otherwise it fails closed (§5).
4. **Artefacts are immutable.** A change is a new `dict_version` (or a
   new weights epoch) with a new SHA. Nothing is edited in place; the
   C5 append-only/immutability triggers are replaced by SHA pinning
   plus build-time validation (§8).

## 2. Residency table (every C5 table/column)

Legend: **PG** stays in PostgreSQL · **ART** moves to artefact ·
**SLIM** stays in PG in reduced form · **DROP** removed (derivable).

### 2.1 `skill_dictionary_version` → PG, extended (the pointer/registry)

| Column | Residency | Rationale |
|---|---|---|
| `dict_version` (PK) | PG | Identity of the version; FK target for evidence rows. |
| `status` (`building/active/superseded/retired`) | PG | The current-version pointer *is* the single `active` row (partial unique index retained). Authorization-critical. |
| `normalization_version` | PG | Extraction behaviour depends on it; pinned per version, cross-checked against the manifest at load. |
| `esco_version`, `onet_version` | PG | Provenance of the build; cheap, kept for audit without opening the artefact. |
| `build_manifest_sha256` | PG | Retained: pins the build manifest that produced the artefact. |
| `created_at`, `activated_at`, `superseded_at`, `retired_at` | PG | Lifecycle audit. |
| **new** `artifact_sha256` | PG | SHA-256 of `dictionary_v<n>.json` bytes. The pointer instances verify against (§4). |
| **new** `id_registry_sha256` | PG | SHA-256 of the ID registry artefact the build used. |
| **new** `artifact_format_version` | PG | Manifest `format_version` at stage time; lets PG reject staging an artefact no deployed code can read. |
| **new** `skill_count`, `alias_count`, `mapping_count` | PG | Counts computed from the payload at stage time by the staging tool (§3.3); the activation guard reads them without artefact access. |
| **new** `pending_alias_count` | PG | Activation guard input (C5 guard counted `review_status = 0` aliases; S11 pins the count, §8.1). |
| **new** `gate_q1_count`, `gate_q6_count` | PG | Activation guard inputs (segregated-mapping and ambiguous-form gates), computed at stage time. |
| **new** `licence_refs` (text[]) | PG | Licence/provenance references (e.g. `CC-BY-4.0`, `CC-BY-SA-4.0`, `JobIndex-original`) present in the build; audit without artefact access. Full per-mapping licence stays in the artefact. |

### 2.2 `skill_dictionary` → split: slim registry in PG, bulk in artefact

New PG table `skill_id_registry` (the slim existence table, §2.8):

| C5 column | Residency | Rationale |
|---|---|---|
| `skill_id` (PK) | **SLIM (PG)** | Existence/identity anchor. Needed so PG can reject evidence writes naming unknown IDs and so ID immutability is DB-enforced, not merely artefact-conventional. |
| `introduced_in` | **SLIM (PG)** | Validity window start; DB-side check that evidence for dict v*n* only names IDs introduced ≤ *n*. |
| `retired_in` | **SLIM (PG)** | Validity window end; set-once (guard trigger retained on the slim table). |
| `merged_into_skill_id` | **SLIM (PG)** | Self-FK integrity + merge resolution must be checkable DB-side when validating stored `skill_ids` arrays. |
| `wave_introduced` | ART | Build provenance only; no runtime or authorization consumer. |
| `is_retired` | DROP | Pure derivation of `retired_in IS NOT NULL`; C5 already constrained them equal. |
| `created_at` | ART | Build timestamp lives in the manifest (`built_utc`). |
| `label`, `label_normalized` | ART | Display/search text. The trigram + pattern indexes over them (3.719 MiB measured) are the single largest saving; the picker moves app-side (§6.3). |
| `domain` | ART | Curation classification; no PG query filters on it. |
| `retired_reason` | ART | Curation provenance; retirement *fact* (PG) is authorization-relevant, its reason is not. |

### 2.3 `skill_label_history` → ART (table removed from PG)

All columns (`skill_id`, `dict_version`, `changed_at`, `old_label`,
`new_label`, `change_reason`) move to the artefact lineage: label
history is exactly the diff of successive `dictionary_v<n>.json`
payloads, each SHA-pinned. No runtime consumer reads label history;
the C5 append-only trigger's guarantee is replaced by artefact
immutability + SHA pinning (a rewritten history changes the SHA and
fails verification). Audit tooling diffs artefacts offline.

### 2.4 `skill_alias` → ART (table removed from PG; 6.203 MiB saved)

| C5 column | Residency | Rationale |
|---|---|---|
| `alias_id` | ART (dropped as surrogate) | Artefact aliases are identified by `(surface_form_normalized, skill_id, match_mode)`; the surrogate PK (0.711 MiB) has no consumer outside PG. |
| `skill_id` | ART | Extraction input; integrity vs the registry is verified at build/load time (§3.3), and evidence writes are validated against the slim PG registry. |
| `normalization_version` | ART (manifest-level) | One normalization version per dictionary version; carried once in the manifest, not per row. |
| `introduced_in`, `retired_in` | ART | Alias validity windows are build-time facts; a dictionary version's artefact contains exactly the aliases live for that version (retired aliases remain in the payload with `retired_in` set, for audit). |
| `match_mode` | ART | Extraction behaviour input, consumed worker-side only. |
| `review_status` | ART, count pinned in PG | Per-alias review state is curation data. The *authorization* consequence (activation blocked while pending aliases exist) is preserved by pinning `pending_alias_count` in the PG version row at stage time (§8.1). |
| `surface_form_normalized`, `surface_form_case` | ART | The extraction payload itself. |
| `context_rule_ref` | ART | Extraction input; rule definitions already live in build handoff artefacts. |

The C5 uniqueness guarantee (`uq_skill_alias_active`: one active alias
per `(form, skill)`) and the identity-immutability guard become
**build-time validations** in the manifest builder (§3.3); a violating
payload cannot produce a stageable manifest.

### 2.5 `skill_upstream_mapping` → ART (table removed from PG; 2.867 MiB saved)

All columns (`mapping_id`, `skill_id`, `include_in_seed`, `source`,
`source_version`, `upstream_concept_id`, `upstream_label`,
`modification_type`, `licence`, `segregation_flag`, `curation_status`,
`created_at`) move to the artefact. Rationale: mappings are build
provenance (how each skill was derived from ESCO/O*NET); no runtime
path reads them. The C5 segregation CHECKs (share-alike excluded from
seed, segregated rows carry no `skill_id`, coined ⇔ JobIndex-original,
…) become build-time validations; their authorization consequence
(gate Q1: no segregated mapping resolves to a skill) is pinned as
`gate_q1_count` in PG. Licence segregation is therefore still
enforced before activation, and the artefact manifest carries the
licence/provenance references (§3.1).

### 2.6 `skill_weights_epoch` → PG, extended (epoch registry)

| Column | Residency | Rationale |
|---|---|---|
| `dict_version`, `weights_epoch` (PK) | PG | Epoch identity; cursor binding (M22) resolves against this registry. |
| `status`, `pre_suspect_status`, `superseded_at`, `suspect_at`, `unsafe_at`, `unsafe_reason`, `retired_at` | PG | Epoch lifecycle is authorization-critical (suspect/unsafe epochs must stop serving immediately, DB-side). |
| `formula_version` | PG | Pins `idf1000_ln_v1`; cross-checked against the weights artefact at load. |
| `fingerprint_version`, `input_fingerprint`, `permission_fingerprint` | PG | Provenance/permission binding of the epoch (M23: an epoch computed under a different permission fingerprint is not silently reusable). |
| `df_vector_hash` | PG | Hash of the canonical df vector (§3.2); lets any verifier confirm a weights artefact derives from the epoch's df counts without trusting the artefact. |
| `eligible_job_count` (N) | PG | Formula input; needed to re-derive/verify weights. |
| `trigger_kind`, `trigger_ref`, `computed_at` | PG | Epoch provenance audit. |
| **new** `weights_artifact_sha256` | PG | SHA-256 of the epoch's weights artefact bytes; NULL while `building`, required before `current` (§4.2). Retained permanently after drop as audit evidence (§11.4). |
| **new** `weights_format_version` | PG | Weights artefact format gate, mirroring the dictionary side. |
| **new (A2)** `dropped_at` | PG | Set-once stamp: the epoch's weights artefact is dropped (outside the 2-epoch retention window, §11). From this commit the epoch is unservable everywhere, even where bundle bytes remain; never cleared (no resurrection). The row itself is permanent. |

### 2.7 `skill_weights` → ART (table removed from PG; 2.609 MiB @ 5 epochs saved)

`(dict_version, weights_epoch, skill_id, df_count, weight)` moves to a
per-epoch weights artefact (§3.2). Rationale: weights are a pure
function of `(df, N)` under the frozen formula — derivable, verifiable
by recomputation, and consumed app-side by the scorer
(`matching/idf.py` already computes scores in Python). The C5
completeness guarantee (every dictionary skill has a row, zero-df
included — M24 E1b) becomes a load-time check: the weights artefact
must cover exactly the dictionary's skill set, and every stored weight
must recompute to the frozen formula value (§3.2). Epoch purge
(C5: delete weights only on unsafe/retired transition) becomes the
**two-epoch retention rule (A2, §11)**: per dictionary, exactly the
current epoch and the retained predecessor keep their artefacts;
publishing epoch E+2 drops epoch E in the same transaction
(`dropped_at` set; bundle removal at the next deploy). An epoch
turning `unsafe` or retired likewise drops its artefact. Dropping
makes the epoch unservable (fail-closed, §5), never silently
approximate; the PG epoch row (df-vector hash, weights SHA,
fingerprints, N) is retained permanently as audit evidence.

### 2.8 Slim skill-id existence table — included, justified, sized

`skill_id_registry(skill_id int PK, introduced_in int FK, retired_in
int FK NULL, merged_into_skill_id int FK NULL)` with the C5 coherence
CHECKs that concern identity (positive ID, retirement coherence,
merge-target rules) and a guard trigger (no DELETE, `skill_id` /
`introduced_in` immutable, `retired_in` set-once).

**Why it exists:** `job.skill_ids` / `job_occurrence.skill_ids` are
`integer[]` — PostgreSQL cannot FK array elements, in C5 or S11. C5's
integrity story for arrays was therefore already "the writer is
trusted + `skill_weights` FK proves IDs exist somewhere". S11 removes
`skill_weights`, so without a slim registry PG would lose *all*
ability to reject an evidence write naming a nonexistent, not-yet-
introduced, or already-retired skill ID. The registry restores that
ability: a validation trigger (spec in `s11_schema.sql`) checks every
element of `skill_ids` against the registry window for the row's
`skill_dict_version`. It also keeps M24 S5a/S5b (ID immutability,
delete rejection) DB-enforced.

**Size (estimate, to be measured):** 11,952 registry IDs (v1
registry; 6,309 introduced in v1, the rest allocated for later waves —
the PG table holds one row per *introduced* ID, so 6,309 rows at v1).
Row ≈ 24 B payload + tuple header ≈ 48 B → heap ≈ 0.29 MiB; PK index
≈ 0.14 MiB. **≈ 0.45 MiB at v1, ≈ 0.85 MiB at full 11,952.** This is
the price of DB-enforced ID integrity; the alternative (no registry,
integrity purely by worker discipline) was rejected because a single
buggy or compromised writer could then poison evidence arrays with
IDs no dictionary ever issued, undetectable DB-side.

### 2.9 Evidence and authorization tables → PG, unchanged

| Table / columns | Residency | Notes |
|---|---|---|
| `job_occurrence.skill_ids`, `skill_dict_version`, `skill_extraction_state`, `skill_description_hash`, `skill_attempts`, `skill_next_retry_at`, `skill_last_error_code`, `skill_purge_required` + all CHECKs | PG unchanged | Occurrence evidence and extraction state are authorization-critical (M23 purge shape included). `skill_dict_version` FK now targets the extended version table; array elements validated against the slim registry (§2.8). |
| `job.skill_ids`, `skill_dict_version`, `skill_provenance_state`, `skill_provenance_epoch`, `skill_input_fingerprint`, `skill_match_eligible`, `job_skill_count` + CHECKs | PG unchanged | Provenance/eligibility authority. GIN index on `skill_ids` unchanged (marginal cost, not fixed). |
| `skill_approval_record` (all columns) | PG, **+ `recorded_seq`** | Two-key approval authority. F-C7-1 fix: add `recorded_seq bigint GENERATED ALWAYS AS IDENTITY`; the fold orders by `recorded_seq` (total order, no timestamp/UUID tie). Index becomes `(source_key, recorded_seq DESC)`. Append-only trigger retained. |
| `source.skill_permission_basis`, `skill_permission_evidence_ref`, `skill_permission_updated_at` | PG unchanged | M23 permission basis; checked PG-side at extraction/materialization (§7). |
| `match_eligible_job` view | PG unchanged | Still exposes `skill_ids` + `skill_dict_version` only; labels never enter SQL (R3 preserved). |
| `publication_approval_record`, base tables | PG unchanged | Outside C5 skill scope. |

### 2.10 Triggers, RLS, grants

- **Version guard (rewritten):** legal status transitions as C5;
  activation additionally requires `pending_alias_count = 0`,
  `gate_q1_count = 0`, `gate_q6_count = 0`, and non-NULL
  `artifact_sha256` / `id_registry_sha256` — read from the row being
  activated, no alias/mapping scans (those tables no longer exist).
  Trust boundary documented in §8.1.
- **Registry guard (new, on `skill_id_registry`):** C5
  `skill_dictionary_guard` reduced to identity rules (no DELETE; ID
  and `introduced_in` immutable; `retired_in` set-once; merge target
  coherent). Label-history insertion disappears with the labels.
- **Array validation trigger (new):** on `job` / `job_occurrence`
  writes that set `skill_ids`, every element must exist in the
  registry with `introduced_in ≤ skill_dict_version` and
  (`retired_in IS NULL OR retired_in > skill_dict_version`).
- **Weights guard (replaced):** `weights_artifact_sha256` is set-once
  per epoch row and immutable once the epoch leaves `building`;
  an epoch cannot become `current` with a NULL weights SHA.
  **(A2)** `dropped_at` is set-once and never cleared; a dropped
  epoch cannot become `current`; a retention trigger drops every
  epoch outside {current, retained predecessor} in the publish
  transaction, and drops an epoch's artefact at its `unsafe`
  transition (§11).
- **Alias/dictionary/mapping guards:** removed from PG; enforced at
  artefact build time (§3.3). A payload violating them cannot be
  staged, so the PG-side absence is not a weakening of the *served*
  guarantee — only of ad-hoc SQL audit, which moves to artefact
  tooling (accepted cost, S1 report §7).
- **RLS/grants:** RLS enabled on all remaining skill tables.
  `search_reader` gets SELECT on `skill_dictionary_version`,
  `skill_id_registry`, `skill_weights_epoch` (pointer/epoch reads for
  matching), and `match_eligible_job` as before. It gets **no** access
  to `skill_approval_record` or mapping data (mappings no longer exist
  in PG at all). Column-level `job` grants unchanged (no skill
  columns beyond the view's). Weights reach the scorer as a loaded
  artefact in the API/worker process, never via `search_reader` SQL.

## 3. Artefact formats

### 3.1 Dictionary artefact bundle

A dictionary version ships as a bundle directory (bundled at
build/deploy time, §6.1):

```
dictionary/
  dictionary_v<n>.json     # payload: skills, aliases, mappings, stoplist, counts, gates
  id_registry.json         # append-only ID allocation (11,952 IDs at v1)
  manifest_v<n>.json       # S11 manifest (below)
  weights/
    weights_v<n>_e<e>.json # per-epoch weights artefacts (§3.2)
```

Manifest JSON (format_version 1):

```json
{
  "format_version": 1,
  "dict_version": 1,
  "artifact_file": "dictionary_v1.json",
  "artifact_sha256": "3b9f3598…",
  "id_registry_file": "id_registry.json",
  "id_registry_sha256": "dabc0546…",
  "normalization_version": 1,
  "esco_version": "1.2.1",
  "onet_version": "31.0",
  "counts": {"skills": 6309, "aliases": 32576, "mappings": 6828,
             "pending_aliases": 32361, "registry_ids": 11952},
  "gates": {"q1_segregated_resolved": 0, "q6_ambiguous_forms": 0},
  "licence_refs": ["CC-BY-4.0", "CC-BY-SA-4.0", "JobIndex-original"],
  "provenance_refs": ["build_manifest.json:…", "RELEASE_NOTES_v1.md"],
  "built_utc": "2026-12-08 00:15 UTC"
}
```

Rules:

- `artifact_sha256` / `id_registry_sha256` are SHA-256 over the exact
  file bytes. The canonical v1 values are
  `3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e`
  and `dabc05461676b589e5b17bcb6d7aa774d0c972a4392c6eca6b1098536e6f8d8e`
  (verified against `data/skill_dictionary/build/`).
- `counts` and `gates` are **computed from the payload by the manifest
  builder**, never copied from payload self-reports; verification
  recomputes them and rejects on mismatch. (The v1 payload's own
  `counts`/`gates` blocks agree with recomputation — checked in
  tests — but S11 does not trust them.)
- `format_version` is an integer; code declares the set it supports
  (`{1}`). Unknown format → fail closed (§5).
- The manifest itself is not SHA-pinned in PG directly; PG pins
  `artifact_sha256` + `id_registry_sha256` + the counts/gates. A
  tampered manifest therefore fails either the SHA check or the
  count-recomputation check. `build_manifest_sha256` (the C5 column)
  continues to pin the upstream build manifest for provenance.

### 3.2 Weights artefact (per epoch)

Canonical JSON, keys sorted, compact separators — byte-stable so its
SHA-256 is reproducible:

```json
{
  "format_version": 1,
  "dict_version": 1,
  "weights_epoch": 3,
  "formula_version": "idf1000_ln_v1",
  "eligible_job_count": 30000,
  "df_vector_hash": "<hex sha256>",
  "weights": {"1": [df, w], "3": [df, w], …}
}
```

- Derivation reuses `matching/idf.py` (`idf_weight` /
  `weights_for`): `w = floor(1000·ln((N+1)/(df+1))) + 1`. No second
  implementation of the formula exists in S11 code.
- The artefact covers **every** skill in the dictionary version
  (zero-df skills carry `[0, w(0,N)]`), preserving M24 E1b
  completeness as a load-time check.
- `df_vector_hash` = SHA-256 over the canonical df vector: for skill
  IDs ascending, the ASCII record `"<skill_id>:<df>;"` concatenated.
  The same value is stored in the PG epoch row; verification
  recomputes it from the artefact and compares.
- Verification recomputes **every** weight from `(df, N)` (6,309
  evaluations — trivial) and rejects any mismatch: a weights artefact
  cannot smuggle non-formula weights past the loader.

### 3.3 Build-time validations (replacing removed PG guards)

The manifest builder refuses to emit a manifest when any of these
fail (each mirrors a C5 constraint/guard):

1. Payload SHAs computed; `dict_version` in payload == manifest's.
2. ID stability vs registry: every payload skill ID exists in the
   registry with the same `concept_key`; registry IDs unique; payload
   skill IDs unique and positive; every alias/mapping `skill_id`
   resolves to a payload skill (or is NULL only where C5 allowed it:
   segregated mappings).
3. Append-only registry: if a previous registry is supplied, every
   previous `(skill_id, concept_key)` pair is preserved verbatim
   (no renumbering, no reuse, no deletion).
4. Alias rules: `(surface_form_normalized, skill_id)` unique among
   non-retired aliases; `match_mode = context_required` ⇒
   `context_rule_ref` present; `exact_case_sensitive` ⇒ case form
   present (and vice versa); non-empty normalized forms.
5. Mapping segregation rules: the C5 CHECK set (segregated ⇒
   `include_in_seed = false` and `skill_id IS NULL`; CC-BY-SA ⇒
   excluded; coined ⇔ source `jobindex` ⇔ licence
   `JobIndex-original`; included ⇔ resolves to a skill).
6. Gate counts computed: `pending_aliases` (review_status not in
   {single_reviewed, double_reviewed}), Q1 (segregated mappings with
   a skill), Q6 (normalized forms resolving to >1 skill with any
   non-context match mode).
7. Skill coherence: `retired_in > introduced_in` when set; merge
   targets exist and differ from self.

## 4. Version consistency and atomic transitions

### 4.1 The PG pointer is the authority

The current dictionary version is the single `active` row of
`skill_dictionary_version`; the current epoch per dictionary is the
single `current` row of `skill_weights_epoch`. Every worker/API
instance, before serving skill features, reads the pointer
`(dict_version, artifact_sha256, id_registry_sha256, skill_count,
alias_count, mapping_count, pending_alias_count, gate_q1_count,
gate_q6_count)` and the epoch pointer `(weights_epoch,
weights_artifact_sha256)` from PG and compares them to what it has
loaded. The pinned counts/gates in the pointer are cross-checked
against counts/gates recomputed from the artefact bytes at load
(F-S11-2, §8.1(a)); any mismatch fails closed:

- Loaded SHA == pointer SHA → serve.
- Loaded SHA != pointer SHA (stale instance, newer pointer, or
  mismatch) → **fail closed for skill features** (§5) and attempt a
  reload of the pointed artefact from the local bundle. The instance
  never serves a version PG does not currently point at, except for
  operations already pinned (§4.3) and historical-epoch cursor
  serving under M22 (§7.1).

**Fresh-read rule (STOP-1 ruling, §12.4).** Servability and
epoch-state checks read PG **fresh at validation time**: epoch
status (`suspect`/`unsafe`/`dropped_at`/`retired_at`), the 24 h
superseded cap, and dictionary retention are evaluated from PG state
read at the serving/cursor-validation gate, never from a TTL cache —
suspect/unsafe stop-serving and dict-retired restarts take effect
from the revocation commit (zero window, M22). A pointer TTL, if used
at all, applies **only** to dictionary-version propagation for
staging — noticing a newer `VersionPointer` so an instance reloads —
and never to servability. Within that scope the TTL merely bounds
how long a stale instance serves the *previous* dictionary version
before noticing the flip; that version is still fully verified
(never partial), and epoch servability under it is still decided
fresh. The disposable code implements no cache at all
(`ArtifactGate.ensure_current`, `classify_epoch_state`, and
`load_weights` take caller-supplied PG pointers); callers must supply
freshly read pointers on every servability path.

### 4.2 Transitions: stage → verify → flip

Dictionary activation:

1. **Stage:** insert the version row with `status='building'`, all
   SHAs/counts/gates computed by the staging tool from the artefact
   bytes (§3.3). Insert any new `skill_id_registry` rows
   (`introduced_in = <new version>`). The artefact bundle must already
   be present in the deployment bundle (§6.1) — staging a version
   whose artefact is not deployed is permitted but activation will
   fail closed on instances lacking it; the runbook order is
   deploy-then-flip.
2. **Verify:** staging tool re-reads the artefact, recomputes SHAs,
   counts, gates, ID stability; any mismatch aborts before the row is
   written (the row is written only from verified values).
3. **Flip:** one transaction: `UPDATE … SET status='superseded'`
   on the old active row; `UPDATE … SET status='active',
   activated_at=now()` on the new row. The version guard trigger
   enforces `pending_alias_count = 0 ∧ gate_q1 = 0 ∧ gate_q6 = 0`
   and legal transitions inside the same transaction. The partial
   unique index guarantees at most one `active` row at every instant,
   including mid-transaction visibility to other sessions (they see
   the old pointer until commit, then the new one — never neither,
   never both).

Epoch publish is the same shape: insert epoch row `building` with
fingerprints + `df_vector_hash` + N; stage the weights artefact
(derived and verified, §3.2); set `weights_artifact_sha256`; flip
`current` in one transaction (old epoch → `superseded`). **The flip
transaction also applies two-epoch retention (A2):** every epoch
outside {new current, retained predecessor} gets `dropped_at` set in
the same commit — publish E+2 ⇒ drop E, atomically; there is no
committed state with three retained artefacts. The retained
predecessor is the most recently superseded epoch; a `suspect` epoch
that was current when marked holds the predecessor slot until M22
§4.2 resolution (cleared → predecessor; unsafe → dropped at the
unsafe transition). The spec-SQL retention trigger is the authority;
`transitions.retention_drops` mirrors it for offline verification.
**Publish guard (STOP-2 ruling, §12.4):** because suspects are never
dropped while unresolved, a publish landing under unresolved
multi-suspect could leave 3 retained artefacts; the flip is therefore
**blocked pre-flip** while unresolved suspects would leave more than
2 retained artefacts after it (retained-after = new current + every
unresolved suspect + the retained predecessor when it is not itself
a suspect). Enforcement is the spec-SQL BEFORE-trigger
`skill_weights_epoch_publish_guard` (a cross-row CHECK cannot
express it), mirrored by `transitions.publish_blocking_suspects`
raising `PublishBlocked` with the suspect list before the flip is
attempted; the staged `building` row survives, so resolving one
suspect (clear → superseded, or unsafe → dropped) unblocks the same
publish. Rollback flips are unguarded (retained set unchanged), and
suspect slot-holder semantics are unchanged.

**Rollback** is a pointer flip back: version/epoch rows are retained
(`superseded`, never deleted) and retained artefacts remain in the
bundle, so rollback = the same one-transaction flip in reverse. No
data migration, no artefact rebuild. For epochs, rollback is bounded
by the retention window (A2): the target must be the retained
predecessor (`superseded`, `dropped_at IS NULL`); rollback to a
dropped epoch is refused by the guard — recovery beyond the window
is publishing a fresh epoch, never resurrecting dropped bytes.
Rollback changes no retention set (the former current becomes the
predecessor). Rollback past a `retired` version is not permitted
(retirement is the deliberate point of no return; the guard's
transition table enforces it).

### 4.3 In-flight pinning

An operation (extraction batch, match request, cursor page) captures
an immutable snapshot handle at start: `(dict_version,
artifact_sha256, weights_epoch, weights_artifact_sha256)` plus the
loaded in-memory structures. A pointer flip mid-operation does not
change what the operation sees; it completes against its pinned
version and stamps its outputs with that version
(`skill_dict_version` on evidence rows, epoch binding in cursors —
unchanged from C5/C6). New operations pick up the new pointer. There
is no mixed-version operation.

## 5. Fail-closed matrix

Skill features = extraction, skill-filtered matching/scoring, skill
picker. **Plain search (title/company/location FTS) never depends on
skill artefacts and is unaffected in every row below.**

| Condition | Detection | Behaviour |
|---|---|---|
| Artefact file missing | loader open fails | Skill features unavailable; error surfaced as `unavailable_retryable` for extraction (C5 state vocabulary), match requests without skill criteria still served by plain search path. No partial serving. |
| SHA mismatch (corrupt/tampered/stale bytes) | recomputed SHA != manifest or != PG pointer | Refuse to load; skill features unavailable; alert. Never serve unverified bytes. |
| Manifest counts/gates mismatch payload | recomputation at load | Refuse to load (treated as corruption). |
| ID-stability violation | registry cross-check at load | Refuse to load. |
| `format_version` unsupported | manifest/weights format gate | Refuse to load; skill features unavailable until code supporting the format deploys. PG-side `artifact_format_version` lets staging reject early. |
| Pointer newer than loaded (outdated instance) | pointer read != loaded SHA | Stop serving skill features from the stale load; reload pointed artefact; if reload fails → unavailable (above rows). In-flight pinned ops finish on their snapshot (§4.3). |
| Weights artefact missing/corrupt for current epoch | epoch pointer SHA check | Scoring unavailable; extraction may continue (it needs only the dictionary), but no match scores are produced from unverified weights. |
| Historical epoch dropped (2-epoch retention, A2) | PG epoch row `dropped_at` set (or retired, or superseded > 24 h) at cursor validation | Cursor fails closed: `MATCH_CURSOR_EPOCH_RETIRED`, client restarts pagination from page 1 under the current epoch (M22, §7.1). Never re-score old pages under new weights silently. Loader likewise refuses to load a dropped epoch even if its bytes are still in the bundle. |
| PG pointer unreadable (DB down) | pointer read fails | Skill features unavailable (cannot prove currency); plain search already depends on PG and fails independently. |

No row degrades to "serve approximately": every failure is
unavailable-or-restart, never wrong-weights or wrong-dictionary
serving.

## 6. Deployment and consumption

### 6.1 Bundling

Artefacts ship **inside the deployment bundle** (repo `data/` tree →
Vercel bundle / worker image), built and verified at build time. There
is **no request-time fetch** from GitHub or any upstream: an instance
can only ever load bytes that were present at deploy time, and PG
pointers can only flip to versions whose artefacts were deployed
first (runbook order §4.2). Preserved copies remain under
`data/skill_dictionary/preserved/` (gz+b64) as the cold archive.

Bundle size (measured): `dictionary_v1.json` 21,661,302 B raw,
**1,301,273 B gzip**; `id_registry.json` 2,558,410 B raw (≈ 0.3 MiB
gzip). A weights artefact is ≈ 6,309 × ~14 B ≈ 90 KiB raw per epoch.
Retaining current + previous dictionary and, per dictionary, exactly
2 epochs of weights (A2) keeps the skill bundle ≈ **2.7 MiB
gzipped** — recorded here as the bundle budget line; workstream B
re-measures at integration. A dropped epoch's artefact is removed
from the bundle at the first deploy after its `dropped_at` commit;
until then it is inert (loader currency check, §11.5).

### 6.2 Extraction and matching

Extraction workers load the dictionary artefact once per version
(aliases indexed by normalized form in memory — the existing
`skills/dictionary/loader.py` pattern), verify against the PG
pointer, and stamp `skill_dict_version` per occurrence. Matching
reads `job.skill_ids` via `match_eligible_job` (PG, GIN) and scores
app-side with the loaded weights artefact (`matching/idf.py` score —
unchanged). No label or alias text crosses SQL at any point.

### 6.3 Skill picker (app-side index)

The picker (typeahead over skill labels) runs over an **in-memory
index built from the loaded artefact**: normalized labels + alias
surface forms in a sorted array, prefix matches first, then substring
matches, both over `normalize_surface` output. 6,309 labels + 32,576
aliases is trivially in-memory; no PG trigram index, no `pg_trgm`
dependency for skills. Behaviour change vs C5 is deliberate and
bounded: picker ranking is prefix/substring rather than trigram
similarity — a UX-only difference (matching/extraction unaffected),
accepted in the S1 package (option S3 already priced losing the
trigram index; S11 keeps the capability app-side).

## 7. M22 / M23 preservation

### 7.1 M22 — historical epochs

Cursor epoch binding is unchanged (cursors name
`(dict_version, weights_epoch)`; C6 keyset/cursor code untouched). A
historical epoch is servable **iff** its PG epoch row exists with a
servable state **and** its weights artefact is retained and verifies
against the row's `weights_artifact_sha256`. Servability (A2): the
current epoch always; the retained predecessor while it is
`superseded`-safe — not dropped, not retired, dict retained, and
superseded ≤ 24 h ago (the freeze age cap, evaluated at cursor
validation time, never sweeper-dependent). `suspect`/`unsafe` keep
their zero window. The servable-count cap is now **current + 1**
(two-epoch retention, §11) — a narrowing of the freeze's current+4,
approved by Uzair Decision 2; S11 changes *where the bytes live* and
A2 changes *how many epochs keep bytes*. When an epoch is dropped,
retired, or ages out, cursors bound to it fail closed with the
retired-epoch restart (§5) — the same M22 semantics as a C5 weights
purge, with artefact-drop replacing row-delete. Dictionary-version
retirement likewise requires its epochs to be unservable first
(guard-enforced ordering in the spec SQL); retention applies per
dictionary chain, so a superseded dictionary's last two epochs stay
retained until that dictionary retires.

### 7.2 M23 — permission checks stay PG-side

Extraction and materialization check `source.skill_permission_basis`
and the two-key `skill_approval_record` fold **in PostgreSQL, at the
moment of the write**, exactly as C5. Artefacts contain only
dictionary data (skills/aliases/mappings/weights) — no source
evidence, no job text, no permission state — so artefact residency
cannot leak restricted source material and cannot bypass a revoke: a
revoke changes PG state, the next extraction/materialization sees it,
and `skill_purge_required` flows are untouched. Epoch
`permission_fingerprint` remains PG-resident, so an epoch computed
under a since-revoked permission set is detectable and markable
`suspect`/`unsafe` DB-side, which immediately stops its serving
regardless of artefact presence.

## 8. Trust boundaries and guard equivalence

### 8.1 What PG can and cannot prove after S11

PG proves: which version/epoch is current; the SHAs of the bytes that
*should* be served; the pinned counts/gates those bytes had at stage
time; ID existence/windows; all authorization state. PG cannot
recompute alias-level gates from artefact bytes — that computation
happens in the staging tool, whose output (counts + SHAs) is written
in the same transaction that creates the `building` row. The residual
trust is therefore: *the staging tool computed counts honestly from
the bytes whose SHA it recorded*. This is mitigated, not eliminated:
(a) every instance recomputes counts/gates/SHAs at load and refuses
to serve on mismatch with the PG-pinned values — a dishonest staging
write produces a version no honest instance will serve. **Enforced
as built (F-S11-2 closure, A4):** the pointer read carries the
pinned counts/gates (`VersionPointer` pins), `load_dictionary` and
`ArtifactGate.ensure_current` compare them against recomputation,
and `stage_and_activate` flip verification reads the staged row's
pins back and refuses the flip on mismatch — the PG guard trusting
pins is no longer the only line of defence. (b) staging
is an operator action under the same approval discipline as C5
activation. C5's in-DB guard computed gates from rows the DB itself
held; S11 trades that for load-time recomputation against pinned
values. The served guarantee ("no pending-alias dictionary ever
serves") is preserved; the locus of computation moves.

### 8.2 Guard equivalence map (C5 → S11)

| C5 guarantee | S11 mechanism |
|---|---|
| Activation blocked by pending aliases (S5c) | `pending_alias_count` pinned at stage; version guard rejects activation when > 0; instances recompute at load. |
| Q1 segregated mapping resolves to skill | `gate_q1_count` pinned; build validation; load recomputation. |
| Q6 ambiguous forms | `gate_q6_count` pinned; build validation; load recomputation. |
| ID immutability / delete rejection (S5a/b) | Slim registry guard trigger (PG) + registry append-only check (build). |
| FK integrity (S5d) | Registry FKs + array validation trigger (§2.8). |
| Weights immutability | Artefact immutability + set-once SHA on epoch row; load recomputes every weight. |
| Zero-df completeness (E1b) | Weights artefact covers full skill set; load-time check. |
| Single current epoch (E1a/E6) | Partial unique index on epoch registry (PG, unchanged). |
| Two-key fold (P3) | PG, **both keys** fold by `recorded_seq` (F-C7-1 fix completed in spec, F-S11-3): `skill_approval_record` and `publication_approval_record` carry identity `recorded_seq` + fold index. Production 0022 publication table unchanged here — adding `recorded_seq` there is a reserved-migration-scope fix (backfill in recorded order, fold switch); no migration authored in S11. |
| Reader cannot read skill data (R1) | Grants unchanged; labels/aliases no longer exist in PG to leak. |
| Labels absent from search TSV (R3) | Unchanged (labels never in PG). |

## 9. Expected fixed cost (estimate — workstream B measures)

PG fixed after S11 ≈ slim registry ≈ 0.45 MiB (v1) + version/epoch/
approval rows + indexes ≈ 0.15 MiB + schema-only overhead ≈ 0.2 MiB
≈ **0.8 MiB** (vs 16.727 measured C5, ceiling 8). Two-dictionary
coexistence adds only registry growth for new IDs (artefacts coexist
in the bundle, not in PG) — the C5 two-dictionary penalty
(+9.695 MiB) effectively disappears. Marginal s(p) is unchanged
(evidence columns untouched). These are estimates labelled as such;
Gate 3a re-measurement is workstream B's deliverable.

## 10. Implementation map

`src/jobindex/skills/artifacts/` (stdlib only; reuses
`matching/idf.py` and `dictionary/normalize.py`):

- `manifest.py` — manifest build/verify, SHA pinning, ID-stability
  check, format-version gate, build-time validations (§3.3).
- `loader.py` — bundle load + verify, fail-closed exceptions,
  pointer-currency gate, in-memory indexes incl. picker search.
- `weights.py` — weights artefact derivation from df counts (frozen
  formula via `idf.py`), canonical serialization, verification by
  recomputation.
- `transitions.py` — stage → verify → flip state machine and
  rollback against a thin `PointerStore` protocol (PG calls behind
  the protocol so tests run offline; the SQL spec in
  `s11_schema.sql` is the PG side of that protocol).

Offline tests in `tests/skills/artifacts/` cover manifest
verify (good/corrupt/missing/incompatible), ID stability,
transition/rollback, fail-closed paths, and weights derivation vs
the frozen formula, including a verification pass over the real
canonical v1 artefact. Amendment A2 adds `test_retention.py`
(rotation, rollback window, cursor expiry incl. the real
`matching/cursor.py` restart path, loader refusal of dropped
epochs, audit-evidence survival).

## 11. Amendment A2 — two-epoch weights retention (Decision 2)

**Decision:** Uzair, 2026-12-09 (Decision 2, relayed via Track E):
weights retention is **exactly 2 epochs** per dictionary — current +
previous. This section is the design-change record. It supersedes:
the Gate-1 freeze servable-count cap "current + at most 4
superseded-safe epochs per `dict_version`" (freeze §3 / M22 §5.1),
and the S1 report's 5-epoch retention pricing assumption (its S5/S7
options already contemplated 3- and 2-epoch retention under the same
M22 restart cover). Everything else in the freeze retention contract
is retained unchanged: current always servable; superseded-safe age
cap ≤ 24 h; suspect/unsafe zero window; expiry evaluated at cursor
validation time; dictionary retention current+1; audit records
retained indefinitely.

### 11.1 The rule

Per `dict_version` epoch chain, the retained set (artefact bundled,
`dropped_at IS NULL`) is at most {current epoch, retained
predecessor}. The predecessor is the most recently superseded epoch
that is not unsafe; a `suspect` epoch that was current when marked
holds the slot until M22 §4.2 resolution. Publishing epoch E+2 drops
epoch E **in the publish transaction** (spec-SQL retention trigger;
`transitions.retention_drops` mirrors it). An epoch turning `unsafe`
or retired drops its artefact at that transition. Epoch 0 (sentinel)
is treated uniformly. Rollback flips current ↔ predecessor and
changes no retention set. Retention is per dictionary chain: a
superseded dictionary keeps its last two epochs until it retires.

### 11.2 Cursor validity — COMPATIBLE

Cursors bind `(dict_version, weights_epoch)` in the MAC'd payload
(`matching/cursor.py`, untouched). A cursor under epoch E is valid
while E is servable (§7.1): E current, or E the retained predecessor
inside its 24 h age cap. E rotated out (dropped) ⇒ the epoch-state
classification returns `retired` ⇒ `MATCH_CURSOR_EPOCH_RETIRED`
fail-closed pagination restart from page 1 under the current epoch.
No path re-scores a pinned page under newer weights: validation runs
before any candidate query, and the restart codes are the frozen W4
contract. In-flight pinning (§4.3) is per operation: an operation
that pinned E before the drop commit completes on its verified
in-memory snapshot; the next page is a new operation and restarts.
Publish cadence consequence (operational, not an incompatibility):
T5 freshness publishes (≥ 24 h or ≥ 10% df drift) normally keep the
window ≥ 24 h; revocation-driven publish bursts can shorten it —
absorbed by the same restart semantics the freeze already specifies
for count-cap expiry.

### 11.3 Historical-epoch guarantees — NARROWED BY DECISION, COMPATIBLE

The servability window is now **2 epochs** (current + previous),
explicitly replacing the prior 5-epoch assumption (freeze current+4;
S1 fixed-cost pricing at 5 epochs retained). No consumer requires
more: M22 semantics are window-parameterized (expiry ⇒ restart), the
differential-leakage oracle's scope is "current and every *servable*
historical epoch" and follows servability, and `job` provenance
epochs (M17 recompute generations) are a different counter with no
FK to the weights-epoch registry. Historical serving beyond the
window was never a correctness guarantee — only a session-continuity
convenience — and its loss is exactly the restart behaviour M22
already defines.

### 11.4 Rollback and epoch-drop procedure — COMPATIBLE

Within the window, flip-back works unchanged (predecessor artefact
retained and SHA-verified at load). Beyond the window, rollback
fails closed: the PG guard refuses `current` for a dropped epoch
and `rollback_epoch` raises before flipping; recovery is publishing
a fresh epoch recomputed from the live base set. **Drop procedure:**
(1) publish/unsafe/retire transaction sets `dropped_at` in PG — the
epoch is unservable from that commit; (2) the artefact file is
removed from the bundle at the next deploy; (3) any instance still
holding the bytes fails its currency check (`load_weights` refuses
dropped epochs; cursor classification reads the PG row), so stale
bundles and in-memory caches cannot serve it. Dictionary retirement
ordering is unchanged (epochs unservable first); retirement stamps
require `dropped_at` (spec-SQL CHECK).

### 11.5 Reproducibility and audit evidence

Retained epochs recompute exactly: the artefact embeds the df vector
and verification recomputes every weight from `(df, N)` under the
frozen formula, cross-checked against the PG `df_vector_hash`.
**Dropped epochs: reproducibility from PG alone ends at the drop** —
the df vector itself is gone. What survives permanently in the
append-only PG epoch row: `df_vector_hash` (32 B), `weights_artifact_sha256`,
`eligible_job_count` (N), `formula_version`, `input_fingerprint`,
`permission_fingerprint`, trigger provenance and lifecycle stamps.
That evidence lets an auditor (a) prove which weights an epoch served
(any recovered byte copy — e.g. cold archive — verifies or fails
against the pinned SHA), (b) prove the epoch's df vector identity
without the vector, and (c) run M22 §4.2 safety determinations
(hash comparison + recompute over the live base set; the dropped
vector is never needed). It does not let anyone re-derive the
dropped weights table from PG alone; that is the accepted cost of
the 2-epoch window, consistent with M22 §5.2 (audit records outlive
servability; weights rows do not).

### 11.6 Security — COMPATIBLE, posture unchanged or improved

No resurrection: `dropped_at` is set-once in the PG guard (clearing
it raises), a dropped epoch cannot become `current`, the loader
refuses dropped epochs regardless of bundle contents, and cursor
servability reads PG state at validation time — stale caches,
stale bundles and cold-archive copies confer no serving authority.
Re-bundling dropped bytes is inert; the only path back to serving
those weights is a fresh epoch publish (new epoch number, recomputed
fingerprints). Restricted-evidence posture is unchanged: weights
artefacts carry only `(skill_id, df, weight)` aggregates — no source
evidence, no permission state — and dropping reduces retained
derived data. M23 checks remain PG-side at write time; an epoch
computed under a since-revoked permission set is still detectable
via the retained `permission_fingerprint` and markable
suspect/unsafe DB-side, which drops its artefact immediately.

### 11.7 Implementation

- `transitions.py`: `RETENTION_EPOCHS = 2`, pure
  `retention_drops`/`retained_predecessor`, `PointerStore` contract
  (flip drops in the same tx; `epoch_dropped`/`retained_epochs`),
  publish-time retention verification, rollback refusal for dropped
  targets. A4: STOP-2 pre-flip publish guard
  (`publish_blocking_suspects`/`PublishBlocked`, `epoch_records`
  read fresh per STOP-1).
- `loader.py`: `EpochPointer` carries PG status/dropped/retired/
  superseded_at; `classify_epoch_state` implements the servability
  rule (incl. the 24 h cap) returning the M22 cursor states;
  `load_weights` refuses dropped/retired/suspect/unsafe epochs.
  A4: STOP-1 fresh-read contract pinned (TTL = dict-version
  propagation only, never servability).
- `s11_schema.sql`: `dropped_at` + CHECKs, guard set-once/no-resurrect
  rules, retention trigger (publish + unsafe), `skill_epoch_cursor_state`
  SQL mirror of the classification. Smoke-verified on disposable
  PG16 (rotation, rollback window, resurrection block, suspect
  slot-holding, unsafe drop, 24 h expiry, audit survival). A4:
  STOP-2 publish-guard trigger; STOP-3 dictionary-retention check
  in `skill_epoch_cursor_state`, parity smoke-tested on PG16.
- Tests: `tests/skills/artifacts/test_retention.py` (11 tests),
  including a `matching/cursor.py` end-to-end restart on drop.
  PG fixed cost is unchanged by A2 (epoch rows were already
  permanent; weights already lived in artefacts) — the saving is
  bundle size and a smaller retained-weights surface, not PG MiB.

**Incompatibility scan result:** none found that blocks the
amendment. Two downstream notes for sibling workstreams (not touched
here): workstream C's M24 proof fixtures stage 5 epochs — under A2,
epochs 1–3 of such a fixture represent dropped state and proofs
should assert the dropped classification; workstream B already
measures 2-epoch retention alongside 5.

## 12. Residency matrix (A3 confirmation, 2026-12-09)

**Directive:** Uzair 2026-12-09 18:19 IST (via Track E): make the
residency of every data class explicit in one matrix, confirm the
approved-contract semantics per class, and flag any divergence
STOP-AND-REPORT style rather than reconciling it silently. This
section is that confirmation. §2 remains the column-level detail;
where this matrix and earlier sections appear to differ, the
divergence register (§12.4) governs — nothing below silently
overrides §§1–11.

**Approved S11 residency set (the boundary this matrix is checked
against):** PostgreSQL retains all authorization-critical state;
artefacts carry only dictionary bulk (skills/labels/domains,
aliases, upstream mappings, label history, ID-allocation bulk,
manifest) plus per-epoch weights data (weights + df vectors).
Anything else found outside PostgreSQL would be a divergence.

**Confirmation key:** `UNCHANGED` = semantics identical to the
approved contract (Gate-1 freeze / M22 / M23 / C5–C6 behaviour as
adopted into S11) · `APPROVED` = divergence covered by a named
decision (Uzair Decision 2, S11 adoption, S1 package) ·
`STOP-AND-REPORT` = divergence or underspecification needing a
coordinator ruling before integration relies on it (§12.4).

### 12.1 The matrix

| # | Data class | Residency | Authority / pin | Confirmation |
|---|---|---|---|---|
| 1 | Skills: labels, `label_normalized`, domain (+ wave, retired reason) | **Artefact** `dictionary_v<n>.json` | `artifact_sha256` in PG version row; verified at load | `UNCHANGED` — labels never enter SQL (R3); picker reads the loaded artefact (§6.3). Identity windows are row 7, not here. |
| 2 | Aliases (forms, match mode, context refs, review status, validity windows) | **Artefact**; `pending_alias_count` pinned in PG | `artifact_sha256`; count recomputed at build + load | `APPROVED` locus change (D-APP-3): C5 uniqueness/guard checks become build-time validations (§3.3); activation still blocked while pending aliases exist (PG guard on pinned count). Served guarantee unchanged. |
| 3 | Upstream mappings (ESCO/O*NET provenance, licence, segregation) | **Artefact**; `gate_q1_count` + `licence_refs` pinned in PG | `artifact_sha256`; segregation CHECKs at build (§3.3) | `APPROVED` locus change (D-APP-3): licence segregation enforced before activation via pinned gate count; no runtime path read mappings in C5 either. |
| 4 | Label history | **Artefact lineage** (diff of successive SHA-pinned payloads); no PG table | Successive `artifact_sha256` pins | `APPROVED` (D-APP-3): append-only guarantee replaced by artefact immutability + SHA pinning; audit diffs artefacts offline. Ad-hoc SQL audit of history is lost (accepted S1 cost). |
| 5 | Per-epoch weights **data** `(skill_id, df, weight)` | **Artefact** `weights_v<n>_e<e>.json`; **exactly 2 epochs retained** per dictionary chain (current + predecessor, §12.2) | `weights_artifact_sha256` (set-once) in PG epoch row; every weight recomputed at load | `APPROVED` divergence D-APP-1 (window narrowed, Decision 2); within the window, scoring semantics `UNCHANGED`. |
| 6 | df vectors (**data**) | **Artefact** (embedded `[df, w]` per skill in row 5's file); PG holds **only** `df_vector_hash` | Hash in PG epoch row; recomputed from artefact at load | `UNCHANGED` for retained epochs (exact recompute). Dropped epoch: vector gone, hash remains — `APPROVED` consequence D-APP-4. |
| 7 | `skill_id_registry` | **Split.** PG slim table: `skill_id`, `introduced_in`, `retired_in`, `merged_into_skill_id` (+ guard + array-validation triggers). Artefact `id_registry.json`: full allocation (concept keys, wave provenance) | PG rows are the DB-enforced identity authority; artefact pinned by `id_registry_sha256` | `UNCHANGED` — ID immutability, delete rejection, validity windows and evidence-array validation stay DB-enforced (§2.8). Only non-authorization allocation bulk is artefact-resident. |
| 8 | Dictionary-version registry + current-version pointer | **PG** `skill_dictionary_version`; pointer = the single `active` row | Row carries `artifact_sha256`, `id_registry_sha256`, format, counts, gates, licence refs, lifecycle stamps | `UNCHANGED` — one-transaction flip, partial unique index, activation guard on pinned counts (§4.2). Instances serve only bytes matching this pointer (§4.1; STOP-1 resolved — TTL covers this propagation signal only, never servability). |
| 9 | Epoch registry + servability state | **PG** `skill_weights_epoch`, **permanent** (rows never deleted): status lifecycle, `dropped_at` (set-once), superseded/suspect/unsafe/retired stamps, `df_vector_hash`, `weights_artifact_sha256`, N, formula, fingerprints, trigger provenance | Servability derived at validation time from this row (+ 24 h cap); bundle presence confers no authority | `APPROVED` D-APP-1 for the count cap; state semantics otherwise `UNCHANGED` (suspect/unsafe zero window, expiry at validation time). Enforcement parity: STOP-3 resolved (SQL cursor-state includes dictionary retention). |
| 10 | Approvals | **PG** `skill_approval_record` (append-only; fold by `recorded_seq`) + `publication_approval_record` unchanged | Two-key fold in PG at write time | `UNCHANGED` — no approval state in any artefact. |
| 11 | Occurrence evidence (`job_occurrence.skill_ids`, `skill_dict_version`, description hash; `job.skill_ids`, provenance, eligibility) | **PG**, unchanged (+ GIN, `match_eligible_job` view) | Array elements validated against PG registry (row 7) | `UNCHANGED` — evidence authority never leaves PG. |
| 12 | Extraction state (state machine, attempts, retry, error code, purge flag) | **PG** `job_occurrence` columns + CHECKs, unchanged | State vocabulary incl. `unavailable_retryable` for artefact failures (§5) | `UNCHANGED` — artefact absence degrades to the existing retryable state, never to partial evidence. |
| 13 | Permission basis | **PG** `source.skill_permission_basis` / evidence ref / updated-at, + epoch `permission_fingerprint` (row 9) | Checked PG-side at extraction/materialization write (§7.2) | `UNCHANGED` — artefacts contain no permission state and no source evidence (M23 boundary intact); revoke takes effect at the next PG-checked write regardless of artefact residency. |
| 14 | Cursors | **Stateless** — client-held MAC'd payload binding `(dict_version, weights_epoch)`; no PG table, no artefact | Validity decided per validation against PG rows 8–9; `matching/cursor.py` untouched | `UNCHANGED` except D-APP-1 window: dropped/expired epoch ⇒ `MATCH_CURSOR_EPOCH_RETIRED` restart, never a silent re-score (§11.2). |
| 15 | Picker index | **Derived in-memory** from the loaded, verified artefact (sorted normalized label + alias forms); no durable residency | Rebuilt on every artefact load; dies with the snapshot | `APPROVED` UX divergence D-APP-2 (prefix/substring ranking replaces trigram similarity; matching/extraction unaffected). Residency itself introduces no new durable store. |
| 16 | Manifest (`manifest_v<n>.json`) | **Artefact bundle file**; not itself SHA-pinned in PG | Authority = PG `artifact_sha256` + `id_registry_sha256` + counts/gates, all recomputed from payload bytes at build and load; upstream build manifest pinned by PG `build_manifest_sha256` | `UNCHANGED` — a tampered manifest fails the SHA or recomputation check (§3.1); the manifest asserts nothing PG does not independently pin. |

**Boundary verdict (explicit):** no data class resides outside
PostgreSQL beyond the approved S11 set. Artefact-resident classes
are exactly rows 1–6 (dictionary bulk + weights/df data), the
non-authorization bulk of row 7, and row 16 (bundle metadata for
rows 1–7). Rows 14–15 are not durable stores (stateless payload;
derived memory). **All authorization-critical state is
PG-resident:** approvals (10), permission basis (13), version
pointer and activation gates (8), epoch servability incl.
`dropped_at` (9), ID validity windows (7 PG half), occurrence
evidence (11), and extraction state (12). No artefact byte can
authorize, permit, or resurrect anything: serving requires PG
pointer equality plus PG servability at validation time.

### 12.2 Weights residency in detail (rows 5–6 vs row 9)

- **Weight DATA** lives only in the per-epoch artefact
  `weights_v<n>_e<e>.json` (canonical bytes; embeds the df vector
  and every `(df, weight)` pair, zero-df skills included). The
  artefact's SHA-256 is pinned set-once in the PG epoch row
  (`weights_artifact_sha256`) before the epoch can become
  `current`; the loader recomputes the SHA, the df-vector hash,
  and every weight from `(df, N)` under `idf1000_ln_v1` before
  serving (§3.2).
- **Retained set:** per `dict_version` chain, exactly **2 epochs**
  retain artefacts — the current epoch and the retained
  predecessor (most recently superseded, not unsafe; a
  was-current `suspect` holds the slot until M22 §4.2 resolution).
  Publishing E+2 drops E in the publish transaction (`dropped_at`
  set in PG); an epoch turning `unsafe` or retired drops at that
  transition. `building` epochs are unpublished and unservable.
  The one corner where the retained-artefact count could exceed 2
  (publish under unresolved multi-suspect) is closed by the STOP-2
  publish guard (§4.2): the flip is blocked pre-flip while
  unresolved suspects would leave >2 retained, so the retained
  count never exceeds 2 in any committed state; the **servable**
  count likewise never exceeds 2 (suspects are zero-window).
- **Epoch registry / servability state** lives only in PG and is
  permanent: `dropped_at`, lifecycle stamps, `df_vector_hash`,
  `weights_artifact_sha256`, `eligible_job_count`,
  `formula_version`, input/permission fingerprints, trigger
  provenance. Servability is computed from this row at cursor
  validation time: current ⇒ servable; predecessor ⇒ servable
  while retained, dict retained, and superseded ≤ 24 h (freeze
  age cap, retained unchanged); suspect/unsafe/dropped/retired/
  expired ⇒ unservable, fail-closed restart.
- **Dropped-epoch audit residue (permanent, PG):** the full epoch
  row above. It proves which weights the epoch served (any
  recovered byte copy verifies or fails against the pinned SHA),
  proves df-vector identity without the vector (hash), and
  supports M22 §4.2 determinations (hash comparison + recompute
  over the live base set). It does **not** permit re-deriving the
  dropped weights table from PG alone (D-APP-4). The dropped
  artefact file leaves the bundle at the next deploy; until then
  it is inert — loader and cursor paths refuse dropped epochs
  regardless of bundle contents, and `dropped_at` can never be
  cleared (no resurrection).

### 12.3 Contract-semantics confirmation

- **Cursor validity — `UNCHANGED` (within D-APP-1).** Binding,
  MAC, keyset code, validation-before-candidate-query, and the
  frozen restart codes are untouched. In-flight operations
  complete on their pinned snapshot (§4.3); the next page is a
  new operation and restarts if its epoch dropped meanwhile.
- **M22 historical-epoch guarantees — `APPROVED` divergence
  D-APP-1.** Servable window narrowed from the freeze's
  current + 4 superseded-safe to exactly current + 1 predecessor
  (Uzair Decision 2). Retained unchanged: 24 h age cap evaluated
  at validation time, suspect/unsafe zero window, dictionary
  retention current + 1 as the outer bound (M22 §5.3), audit
  records indefinite. Historical serving beyond the window was
  session continuity, never a correctness guarantee; its loss is
  the restart M22 already defines.
- **Rollback — `UNCHANGED` within the window.** Dictionary and
  epoch rollback are pointer flips to retained predecessors
  (artefacts present, SHA-verified at load); rollback changes no
  retention set. Beyond the window (dropped epoch, retired
  dictionary) rollback is refused fail-closed and recovery is a
  fresh publish — `APPROVED` consequence of D-APP-1, not a silent
  behaviour change.
- **Reproducibility — `UNCHANGED` for retained epochs;
  `APPROVED` narrowing for dropped epochs (D-APP-4).** Retained
  epochs recompute exactly from the artefact df vector,
  cross-checked against the PG hash. Dropped epochs are
  identity-provable but not PG-alone re-derivable (§12.2).
- **Security semantics — served guarantees `UNCHANGED`;
  enforcement locus `APPROVED`-moved (D-APP-3).** Fail-closed
  serving, SHA pinning, PG-side permission checks, zero-window
  suspect/unsafe handling, and no-resurrection all hold as
  specified in §§5/7/11.6. Dictionary gate computation moves
  from in-DB scans to build-time validation + load-time
  recomputation against PG-pinned counts (§8.1): a dishonest
  staging write yields a version no honest instance serves.
  The three enforcement details flagged STOP-AND-REPORT in A3
  (STOP-1/2/3) are **resolved** by coordinator ruling in §12.4
  (A4) and implemented in code + spec SQL; integration may rely
  on the ruled readings.

### 12.4 Divergence register

Approved divergences (recorded, not STOP):

- **D-APP-1 (Uzair Decision 2, 2026-12-09):** servability window
  current+4 → exactly 2 epochs (current + predecessor); freeze
  24 h cap retained. Rows 5, 9, 14.
- **D-APP-2 (S1 package):** picker ranking trigram similarity →
  prefix/substring over the in-memory index. UX-only. Row 15.
- **D-APP-3 (S11 adoption):** dictionary guard enforcement locus
  PG scans → build-time validation + load-time recomputation
  against PG-pinned counts/gates; ad-hoc SQL audit of dictionary
  bulk moves to artefact tooling. Served guarantees preserved.
  Rows 2–4.
- **D-APP-4 (consequence of D-APP-1):** dropped epochs are not
  re-derivable from PG alone; rollback beyond the 2-epoch window
  is refused (fresh publish instead). Rows 5–6, 9.

STOP-AND-REPORT items — **all RESOLVED** by coordinator ruling
(A4, 2026-12-09), implemented in design + code + spec SQL:

- **STOP-1 — Pointer-TTL scope vs zero-window immediacy:
  RESOLVED.** Ruling: servability/epoch-state checks read PG
  fresh at validation time; a pointer TTL, if used at all,
  applies only to dictionary-version propagation for staging,
  never to servability. §4.1 now states the fresh-read rule
  explicitly; `loader.py` pins it in the module contract and on
  `classify_epoch_state`/`load_weights`/`ArtifactGate` (the gate's
  `VersionPointer` is the only TTL-eligible signal), and
  `transitions.PointerStore.epoch_records` must be served fresh.
  Suspect/unsafe stop-serving and dict-retired restarts therefore
  take effect from the revocation commit, preserving the M22
  zero window. Tests pin fresh-pointer immediacy
  (`test_stop_rulings.py`).
- **STOP-2 — Retained-artefact count under unresolved
  multi-suspect: RESOLVED (option a, conservative).** Ruling:
  publish is **blocked** while unresolved suspects would leave
  retained artefacts > 2 after the flip; suspects are never
  dropped while unresolved, preserving the M22 §4.2 clearing
  path (option b rejected). Implemented pre-flip in both layers:
  spec-SQL BEFORE-trigger `skill_weights_epoch_publish_guard`
  (the cross-row enforcement equivalent of a CHECK) raises with
  the suspect list, and `transitions.stage_and_publish_epoch`
  raises `PublishBlocked` (carrying the suspect epochs) via
  `publish_blocking_suspects` before attempting the flip; the
  post-flip retained-count check remains as defence in depth.
  Suspect slot-holder semantics are unchanged (a lone was-current
  suspect holds the predecessor slot and does not block), and
  rollback flips are unguarded. Tests: 2 suspects → blocked with
  nothing flipped; resolve one (clear or unsafe) → the same
  staged publish proceeds with exactly 2 retained.
- **STOP-3 — Spec-SQL cursor-state omits dictionary retention:
  RESOLVED.** `skill_epoch_cursor_state` in `s11_schema.sql` now
  reads `skill_dictionary_version`: a retired dictionary
  (`status='retired'` or `retired_at` set; a missing row fails
  closed) classifies its epochs `retired`, matching Python
  `classify_epoch_state(..., dict_retained=False)` including
  check order (suspect/unsafe outrank retired/dropped/
  dict-retired). A PG16 smoke test asserts Python↔SQL parity
  across current / predecessor (`superseded_safe`) / dropped /
  suspect / unsafe / retired-dict states
  (`test_stop_rulings.py`, disposable cluster only). Residency
  is unaffected (both checks are PG state).

Workstream-C findings (M24 proofs, `b80b2bb`) — dispositioned in A4:

- **F-S11-2 — pinned counts not cross-checked: CLOSED (A4).**
  C measured a forced-zero `pending_alias_count` staging flipping
  and serving 33,222 pending aliases (§8.1(a) claimed but not
  enforced). Fix: pointer reads carry pinned counts/gates;
  loader + gate compare them against recomputation at load;
  flip verification refuses a drifted/dishonest staged row
  pre-flip. Tests: forced-zero pending, count drift ±1, gate
  mismatch (`test_pinned_counts.py`), plus a PG16 end-to-end
  replication of C's probe shape in the smoke test. Store
  contract: `PointerStore` implementations must populate pins
  (C's `PgPointerStore` pointer SELECT needs the pin columns —
  C-owned harness change, flagged for integration).
- **F-S11-3 — publication fold lacks `recorded_seq`: CLOSED in
  spec (A4), migration-scope for production.** The spec SQL now
  gives `publication_approval_record` identity `recorded_seq`,
  uniqueness, fold index `(platform_key, tenant_key, source_key,
  recorded_seq DESC)`, and the append-only guard; both fold keys
  fold by `recorded_seq`. The production 0022 table is unchanged
  by S11 — the reserved migration must add the column, backfill
  in recorded order, and switch the publication fold (flagged in
  `s11_schema.sql`; no migration authored here). PG16 smoke
  asserts the tied-stamp adversarial-UUID case folds to the
  latest-recorded decision.

No other divergence was found: every remaining row confirms
`UNCHANGED` against the approved contract, and the boundary
verdict in §12.1 (nothing outside PG beyond dictionary bulk +
weights; all authorization-critical state in PG) holds as
designed, with STOP-1/2/3 enforcement now ruled and implemented.
