# C5 Schema Design — Track C Resume Matching (JI-PROMPT-2026-12-08-05)

**Status:** design specification only. **No migration is authored by this
document**; every DDL block below is specification text for Gate 3a
authoring (migration reservation at Gate 3 entry, order E 0025 → B limiter
→ C onto actual head; freeze §6). Nothing here is applied anywhere.
Disposable/local reasoning only; never live Supabase. Runtime invariants
unchanged: NullPool, pre-ping ON, read retries 0.

**Worktree:** `track-c/c5-schema-prep` @ `2b99601` (measured: branch and
HEAD read 2026-12-08).

**Inputs (measured: read in this worktree):** Gate 1 freeze §§1–14
(`../GATE1_ARCHITECTURE_FREEZE.md`); W5 `SCHEMA_DRAFT.md` and W4
`M22_EPOCH_DESIGN.md` (Gate-1 inputs, freeze §1/§3 adopt them with the
corrections in §9 below); `src/jobindex/db/models.py`,
`publication_policy.py`, `publication_recording.py`, `search.py`
(`search_reader` column discipline), migrations 0021/0022 (RLS/grant
pattern); `src/jobindex/skills/extraction/state.py` (M19 machine, Gate 2
T2); `src/jobindex/skills/matching/idf.py` (`idf1000_ln_v1`);
`data/skill_dictionary/build/RELEASE_NOTES_v1.md` +
`build_manifest.json` (dictionary v1: 6,309 skills, 32,576 aliases,
6,828 mapping rows, 11,952 registry IDs issued, **DO NOT ACTIVATE** —
32,361 aliases `auto_generated_pending`, measured);
`gate3-prep/M24_TEST_PLAN.md` (S/P/E/C/X/R test IDs referenced below);
sibling `MIGRATION_DEPENDENCY.md` in this folder (R-a/R-b split,
renumbering — adopted, not restated).

**Skills applied:** @supabase_postgres_best_practices (references read:
schema-primary-keys, schema-data-types, schema-constraints,
schema-foreign-key-indexes, query-partial-indexes, security-rls-basics,
lock-deadlock-prevention; deviations from a reference are named where
taken) and @ponytail (minimal design; every skip named in §0.2).

**Evidence labels:** `measured` = read from this worktree/artefact;
`estimated` = derived planning figure (storage model in
`STORAGE_MODEL.md`); `not measured` = requires Gate 3 disposable-PG runs.
Hosted behaviour is not measured anywhere in this document.

## 0. Design summary

### 0.1 Shape in one paragraph

Architecture D (freeze §3): per-occurrence skill evidence as **columns on
`job_occurrence`** (§1.6), a derived canonical union + provenance state as
**columns on `job`** (§1.7), dictionary/weights reference tables (§1.1–
§1.5), the skill key as a **new append-only approval record** composing
with the existing publication record as the metadata key (§1.8), and M23
permission as **columns on `source`** (§1.9). Eligibility is materialized
into row-local job columns so the partial GIN predicate is exact (§2.1,
§4.1). Every eligibility-affecting mutation stale-marks affected canonical
jobs and, in the revocation direction, suspect-marks weight epochs **in
the same transaction** (§2.4); recompute workers restore `current` under
the frozen lock order (§2.5) with epoch compare-and-swap (§2.6). Match
reads run through a security-barrier view under the existing
`search_reader` least-privilege pattern (§1.10, §5).

### 0.2 Ponytail skips (named, with the cost of adding them later)

- **No separate occurrence-evidence table** — evidence is 1:1 with the
  occurrence (§1.6); a table would add a join, an FK index and ~40 B/job
  for no second consumer.
- **No stored `metadata_approved` boolean** — the metadata key *is* the
  existing `publication_approval_record` fold (§1.8); a boolean would be a
  second source of truth that can drift.
- **No per-job/per-user weight epochs, no candidate-set snapshotting** —
  W4 §11 skips retained.
- **No alias trigram GIN, no alias/mapping skill-FK indexes, no
  occurrence claim index** — storage- or evidence-driven; each has a named
  upgrade trigger (STORAGE_MODEL ST-7, §4.3, §9 OD-3/OD-7).
- **No `skill_id` sequence backstop** (W5 draft had one) — allocation is
  registry-only (§6.1); a sequence invites allocation bypassing the
  registry. Loader inserts explicit IDs; runtime role cannot insert.
- **No admission-mechanism tables** — match admission uses
  `pg_advisory_xact_lock` (zero storage) unless Track B's limiter becomes
  the mechanism, in which case B owns its storage (freeze §5/§7
  accounting line carried in STORAGE_MODEL §6).
- **No new enum types** — new state vocabularies are `text` + CHECK,
  following the `publication_approval_record.decision` precedent in
  `models.py` (transactional CHECK changes; native enum value additions
  are not). Alias hot vocabularies are `smallint` codes for fixed-storage
  reasons (§1.3) — the one deliberate exception, artefact strings remain
  canonical.

### 0.3 Naming and type conventions

- Table/column names follow W5 §8 vocabulary (`skill_ids`,
  `skill_dict_version`, `skill_provenance_state`, …) prefixed `skill_`
  on existing tables to avoid collisions (measured: `job`/`job_occurrence`
  have no `skill_*` columns today).
- Constraint/index names follow the house naming convention
  (`base.py` NAMING_CONVENTION: `pk_`, `fk_`, `ck_`, `uq_`, `ix_`).
  Specification DDL below uses final names so Gate 3a parity tests (M24
  S2) can pin them verbatim.
- `integer` (int32) for skill IDs and versions (freeze §1; deviation from
  schema-primary-keys' bigint-identity guidance justified in §1.2);
  `bigint` identity only for surrogate row IDs on audit tables;
  `timestamptz` for all instants; `text` (never `varchar(n)`) per
  schema-data-types; `bytea` for hashes (widths in §1.6/§1.7).

---

## 1. Tables

DDL is **specification text — not a migration**. Gate 3a authors the real
migration(s) (R-a dictionary side, R-b evidence side per
`MIGRATION_DEPENDENCY.md` §2) with models + parity tests (M24 S1–S6).

### 1.1 `skill_dictionary_version` — version registry (R-a)

```sql
CREATE TABLE public.skill_dictionary_version (
    dict_version          integer NOT NULL,
    status                text    NOT NULL DEFAULT 'building',
    normalization_version smallint NOT NULL,
    esco_version          text,
    onet_version          text,
    build_manifest_sha256 text    NOT NULL,
    created_at            timestamptz NOT NULL DEFAULT now(),
    activated_at          timestamptz,
    superseded_at         timestamptz,
    retired_at            timestamptz,
    CONSTRAINT pk_skill_dictionary_version PRIMARY KEY (dict_version),
    CONSTRAINT ck_skill_dictionary_version_positive CHECK (dict_version > 0),
    CONSTRAINT ck_skill_dictionary_version_status
        CHECK (status IN ('building','active','superseded','retired')),
    CONSTRAINT ck_skill_dictionary_version_manifest_hash
        CHECK (build_manifest_sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_skill_dictionary_version_active_stamp
        CHECK (status <> 'active' OR activated_at IS NOT NULL),
    CONSTRAINT ck_skill_dictionary_version_retired_stamp
        CHECK (status <> 'retired' OR retired_at IS NOT NULL)
);
-- exactly one active version (partial unique; query-partial-indexes pattern)
CREATE UNIQUE INDEX uq_skill_dictionary_version_one_active
    ON public.skill_dictionary_version (status)
    WHERE status = 'active';
```

Lifecycle: `building → active → superseded → retired`. `dict_version`
values are build-allocated sequentially, never reused; the loader inserts
explicit values (no sequence). The manifest hash binds the whole build
artefact set (dictionary + registry + handoffs hashes live inside the
manifest, measured in `build_manifest.json`), so no per-artefact hash
columns are duplicated here.

**Activation guard (fail-closed at the DB layer).** Dictionary v1 is
DO NOT ACTIVATE because 32,361 aliases in included skills are
`auto_generated_pending` (measured). A `BEFORE UPDATE OF status` trigger
`skill_dictionary_version_activation_guard` raises when
`NEW.status='active'` and any of these is non-zero for `NEW.dict_version`
(queries are W5 §7 Q1/Q2/Q3/Q6 restated against the slim schema):

- aliases with `review_status = 0` (pending) on skills visible in the
  version;
- Q1: visible skills with a segregated/share-alike mapping row;
- Q2: visible skills with no included allowed-licence mapping row;
- Q3: included mapping rows pointing at non-visible skills;
- Q6: normalized forms mapping to >1 skill with any active row not
  `context_required`.

The guard makes "activate a pending-review dictionary" impossible even
for the loader role short of dropping the trigger. M24 S5 covers it.

### 1.2 `skill_dictionary` + `skill_label_history` (R-a)

```sql
CREATE TABLE public.skill_dictionary (
    skill_id             integer NOT NULL,  -- JobIndex-owned int32, immutable
    introduced_in        integer NOT NULL,
    retired_in           integer,
    merged_into_skill_id integer,
    wave_introduced      smallint NOT NULL,
    is_retired           boolean NOT NULL DEFAULT false,
    created_at           timestamptz NOT NULL DEFAULT now(),
    label                text NOT NULL,
    label_normalized     text NOT NULL,
    domain               text NOT NULL,
    retired_reason       text,
    CONSTRAINT pk_skill_dictionary PRIMARY KEY (skill_id),
    CONSTRAINT fk_skill_dictionary_introduced_in
        FOREIGN KEY (introduced_in) REFERENCES public.skill_dictionary_version (dict_version)
        ON DELETE RESTRICT,
    CONSTRAINT fk_skill_dictionary_retired_in
        FOREIGN KEY (retired_in) REFERENCES public.skill_dictionary_version (dict_version)
        ON DELETE RESTRICT,
    CONSTRAINT fk_skill_dictionary_merged_into
        FOREIGN KEY (merged_into_skill_id) REFERENCES public.skill_dictionary (skill_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_skill_dictionary_id_positive CHECK (skill_id > 0),
    CONSTRAINT ck_skill_dictionary_domain
        CHECK (domain IN ('technology','cross_domain','other')),
    CONSTRAINT ck_skill_dictionary_retirement_coherent
        CHECK (is_retired = (retired_in IS NOT NULL)),
    CONSTRAINT ck_skill_dictionary_retired_after_introduced
        CHECK (retired_in IS NULL OR retired_in > introduced_in),
    CONSTRAINT ck_skill_dictionary_reason_coherent
        CHECK (is_retired = (retired_reason IS NOT NULL)),
    CONSTRAINT ck_skill_dictionary_reason_known
        CHECK (retired_reason IN ('merged','split','duplicate',
                                  'out_of_scope','quality','other')),
    CONSTRAINT ck_skill_dictionary_merge_target
        CHECK (merged_into_skill_id IS NULL
               OR (merged_into_skill_id <> skill_id AND retired_reason = 'merged')),
    CONSTRAINT ck_skill_dictionary_labels_nonempty
        CHECK (btrim(label) <> '' AND btrim(label_normalized) <> '')
);
```

Column order puts fixed-width columns first (tuple packing; the storage
model assumes it). `domain` values `technology`/`cross_domain` are the
measured v1 vocabulary; `other` is the wave-2 escape hatch (W5 open item
7, default taken: keep CHECK, revisit if domains proliferate).

**int32 PK deviation, justified.** schema-primary-keys prefers
`bigint identity` for surrogate PKs. `skill_id` is not a surrogate: it is
an externally allocated, registry-owned int32 identifier (freeze §1),
stored in `int[]` evidence arrays where bigint would double array bytes,
with overflow bounds already proven for int32 (freeze §5: max weight
21,489 at N=2³¹−1; IDs issued 11,952 of 2³¹). No identity/sequence: the
loader supplies IDs from `id_registry.json` (§6.1).

**Visibility rule** (picker + match validation under pinned version `v`):
`introduced_in <= v AND (retired_in IS NULL OR retired_in > v)`.
Validation semantics (freeze §5): skill retired in pinned version → 400;
skill introduced after pinned version → 400 (unknown to that session).

```sql
CREATE TABLE public.skill_label_history (
    skill_id     integer NOT NULL,
    dict_version integer NOT NULL,
    changed_at   timestamptz NOT NULL DEFAULT now(),
    old_label    text NOT NULL,
    new_label    text NOT NULL,
    change_reason text,
    CONSTRAINT pk_skill_label_history PRIMARY KEY (skill_id, dict_version, changed_at),
    CONSTRAINT fk_skill_label_history_skill
        FOREIGN KEY (skill_id) REFERENCES public.skill_dictionary (skill_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_skill_label_history_version
        FOREIGN KEY (dict_version) REFERENCES public.skill_dictionary_version (dict_version)
        ON DELETE RESTRICT
);
```

Label renames never change identity (evidence holds IDs). The
`skill_dictionary` BEFORE UPDATE trigger (§6.2) auto-inserts the history
row on label change, stamped with the `building` version if one exists,
else the `active` version. **Pinned-version label reconstruction**
(resolves W5 open item 8, default taken): label at version `v` =
`old_label` of the earliest history row with `dict_version > v`, else the
current `label`. Picker under an old pin therefore shows the label as of
that pin. No index on `dict_version` alone: the table is rename-sized
(estimated: tens of rows), PK prefix serves per-skill reads; a seq scan
is acceptable (FK-index guidance applies to joined/filtered FKs — this
FK is neither at runtime).

### 1.3 `skill_alias` (R-a) — slim projection, coded vocabularies

The repository artefact (`dictionary_v1.json`, hash-verified by the
loader) is canonical for alias curation detail. The DB table is the
runtime projection the extractor load, picker and activation guard need.
Dropped vs the W5 draft (artefact retains them): `surface_form` (kept
only as the sparse `surface_form_case`, below), `alias_type`,
`alias_source`, `curated_by`. Storage rationale: STORAGE_MODEL §2
(fixed-ceiling pressure is measured-width-driven; these columns cost
≈1.9 MiB at v1 size for zero runtime readers).

```sql
CREATE TABLE public.skill_alias (
    alias_id                integer NOT NULL GENERATED ALWAYS AS IDENTITY,
    skill_id                integer NOT NULL,
    normalization_version   smallint NOT NULL,
    introduced_in           integer NOT NULL,
    retired_in              integer,
    match_mode              smallint NOT NULL,  -- codes below
    review_status           smallint NOT NULL DEFAULT 0,
    surface_form_normalized text NOT NULL,
    surface_form_case       text,  -- original-case form, exact_case_sensitive only
    context_rule_ref        text,
    CONSTRAINT pk_skill_alias PRIMARY KEY (alias_id),
    CONSTRAINT fk_skill_alias_skill
        FOREIGN KEY (skill_id) REFERENCES public.skill_dictionary (skill_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_skill_alias_introduced_in
        FOREIGN KEY (introduced_in) REFERENCES public.skill_dictionary_version (dict_version)
        ON DELETE RESTRICT,
    CONSTRAINT fk_skill_alias_retired_in
        FOREIGN KEY (retired_in) REFERENCES public.skill_dictionary_version (dict_version)
        ON DELETE RESTRICT,
    CONSTRAINT ck_skill_alias_match_mode CHECK (match_mode IN (0,1,2,3)),
    CONSTRAINT ck_skill_alias_review_status CHECK (review_status IN (0,1,2)),
    CONSTRAINT ck_skill_alias_form_nonempty CHECK (btrim(surface_form_normalized) <> ''),
    CONSTRAINT ck_skill_alias_retired_after_introduced
        CHECK (retired_in IS NULL OR retired_in > introduced_in),
    CONSTRAINT ck_skill_alias_context_rule
        CHECK (match_mode <> 3 OR context_rule_ref IS NOT NULL),
    CONSTRAINT ck_skill_alias_case_form
        CHECK ((match_mode = 2) = (surface_form_case IS NOT NULL))
);
-- one active row per (normalized form, skill); doubles as picker prefix index
CREATE UNIQUE INDEX uq_skill_alias_active
    ON public.skill_alias (surface_form_normalized text_pattern_ops, skill_id)
    WHERE retired_in IS NULL;
```

Codes (loader maps artefact strings ↔ codes; artefact strings are
canonical): `match_mode` 0=`token`, 1=`ngram`, 2=`exact_case_sensitive`,
3=`context_required`; `review_status` 0=`auto_generated_pending`,
1=`single_reviewed`, 2=`double_reviewed`. V1 measured distribution:
ngram 31,674 / token 673 / context_required 227 / exact_case_sensitive 2;
pending 32,361 / single-reviewed 215 / double-reviewed 0.

- `surface_form_normalized` is under `normalization_version` (v1:
  NFKC + case-fold + hyphen/underscore→space + frozen punctuation table
  preserving `c++`/`c#`/`.net`; `NORMALIZATION_SPEC.md`). A normalization
  change re-normalizes under a new `normalization_version` **and** a new
  `dict_version` (W5 §5 retained).
- `exact_case_sensitive` rows (v1: `Go`, `R` — 2 rows, measured) carry
  the original-case form in `surface_form_case`; the extractor evaluates
  them against pre-normalization tokens. All other rows store NULL
  (the CHECK enforces the equivalence).
- Ambiguity rule (build gate Q6 + activation guard): a normalized form
  mapping to >1 skill must have every active row `context_required`, or
  the form is stoplisted and its rows retired. `context_rule_ref` names
  the extractor context rule (v1 refs measured: `ambiguous-form`,
  `tech-neighbour`, `product-context`, `go-language`, `js-abbrev`,
  `r-language`).
- The active-unique index omits `normalization_version` from the key
  (W5 draft included it): a normalization bump retires old rows and
  inserts new rows in one loader transaction, so "one active row per
  (form, skill)" holds across versions and the shorter key serves both
  uniqueness and picker prefix scans (`text_pattern_ops` supports
  equality and prefix `LIKE`). Extractor load reads
  `WHERE retired_in IS NULL AND normalization_version = :v` — the partial
  index plus a heap filter on the version column; at 32K rows this is
  trivially cheap (Gate 4 verifies by EXPLAIN, M21 discipline).
- No `skill_id` FK index (deviation from schema-foreign-key-indexes,
  justified): every runtime alias query is form-first (picker prefix via
  the active-unique index, extractor full load, activation-guard
  grouping by form). Per-skill alias listing has no hot path; if Gate 4
  evidence creates one, the index is a +0.5 MiB fixed addition priced in
  STORAGE_MODEL §2.

### 1.4 `skill_upstream_mapping` (R-a) — M4 provenance, no ISCO column

```sql
CREATE TABLE public.skill_upstream_mapping (
    mapping_id          bigint NOT NULL GENERATED ALWAYS AS IDENTITY,
    skill_id            integer,
    include_in_seed     boolean NOT NULL DEFAULT true,
    source              text NOT NULL,
    source_version      text NOT NULL,
    upstream_concept_id text,
    upstream_label      text,
    modification_type   text NOT NULL,
    licence             text NOT NULL,
    segregation_flag    text NOT NULL DEFAULT 'none',
    curation_status     text NOT NULL DEFAULT 'pending_review',
    created_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_skill_upstream_mapping PRIMARY KEY (mapping_id),
    CONSTRAINT fk_skill_upstream_mapping_skill
        FOREIGN KEY (skill_id) REFERENCES public.skill_dictionary (skill_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_skill_upstream_mapping_source
        CHECK (source IN ('esco','onet','jobindex')),
    CONSTRAINT ck_skill_upstream_mapping_modification
        CHECK (modification_type IN ('verbatim_label','label_adapted','merged',
                                     'split','alias_only','coined')),
    CONSTRAINT ck_skill_upstream_mapping_licence
        CHECK (licence IN ('CC-BY-4.0','CC-BY-SA-4.0','JobIndex-original')),
    CONSTRAINT ck_skill_upstream_mapping_segregation
        CHECK (segregation_flag IN ('none','transversal_cc_by_sa',
                                    'isco08_derived','other_share_alike')),
    CONSTRAINT ck_skill_upstream_mapping_curation
        CHECK (curation_status IN ('accepted','rejected','pending_review')),
    -- provenance coherence (W5 §4, retained verbatim in effect)
    CONSTRAINT ck_skill_upstream_mapping_coined_concept
        CHECK ((source = 'jobindex') = (upstream_concept_id IS NULL)),
    CONSTRAINT ck_skill_upstream_mapping_coined_licence
        CHECK ((source = 'jobindex') = (licence = 'JobIndex-original')),
    CONSTRAINT ck_skill_upstream_mapping_coined_modification
        CHECK (modification_type <> 'coined' OR source = 'jobindex'),
    -- segregation is fail-closed at the schema level (freeze §1, D-3)
    CONSTRAINT ck_skill_upstream_mapping_segregated_excluded
        CHECK (segregation_flag = 'none' OR include_in_seed = false),
    CONSTRAINT ck_skill_upstream_mapping_segregated_no_skill
        CHECK (segregation_flag = 'none' OR skill_id IS NULL),
    CONSTRAINT ck_skill_upstream_mapping_sharealike_excluded
        CHECK (licence <> 'CC-BY-SA-4.0' OR include_in_seed = false),
    CONSTRAINT ck_skill_upstream_mapping_included_resolves
        CHECK (include_in_seed = (skill_id IS NOT NULL)),
    CONSTRAINT uq_skill_upstream_mapping_concept_skill
        UNIQUE NULLS NOT DISTINCT (source, source_version, upstream_concept_id, skill_id)
);
CREATE INDEX ix_skill_upstream_mapping_segregated
    ON public.skill_upstream_mapping (segregation_flag)
    WHERE segregation_flag <> 'none';
```

- M4 provenance fields present: source, source version, upstream concept
  ID, upstream label, JobIndex skill ID, modification type, licence —
  plus segregation flag and curation status. **No ISCO code/title column
  exists** (freeze §1); ISCO derivation is recorded only as
  `segregation_flag='isco08_derived'`.
- V1 measured: 6,828 rows (6,360 included; 468 excluded audit rows with
  `skill_id IS NULL`: 454 `transversal_cc_by_sa` + 14 `isco08_derived`);
  licences CC-BY-4.0 6,354 / CC-BY-SA-4.0 454 / JobIndex-original 20.
  Excluded concepts stay as rows — the audit trail proving what was
  excluded (Q4 must be >0 when the ESCO seed is ingested).
- Dropped vs W5 draft (artefact-canonical, storage-priced in
  STORAGE_MODEL §2): `decision_note`, `upstream_hierarchy_path`,
  `modification_note`, `decided_at`. The hierarchy path is segregation
  *evidence*; the DB stores its *outcome* (flag + licence + inclusion),
  and the artefact + build manifest retain the evidence with Q1–Q6
  results (measured: all zero/pass at v1). Restoring
  `upstream_hierarchy_path` costs ≈0.52 MiB fixed — OD-4.
- `UNIQUE NULLS NOT DISTINCT` (PG15+; both target majors support it)
  makes excluded rows (NULL `skill_id`) and coined rows (NULL concept)
  deduplicate exactly; the constraint's index doubles as the concept
  lookup index. No `skill_id` FK index: Q1/Q2 joins run at build/activation
  time over 6.8K rows (seq scan acceptable); no runtime path joins
  mapping by skill.

### 1.5 `skill_weights_epoch` + `skill_weights` (R-a)

```sql
CREATE TABLE public.skill_weights_epoch (
    dict_version          integer NOT NULL,
    weights_epoch         integer NOT NULL,
    status                text NOT NULL DEFAULT 'building',
    pre_suspect_status    text,
    formula_version       text NOT NULL DEFAULT 'idf1000_ln_v1',
    fingerprint_version   smallint NOT NULL DEFAULT 1,
    input_fingerprint     bytea NOT NULL,
    permission_fingerprint bytea NOT NULL,
    df_vector_hash        bytea NOT NULL,
    eligible_job_count    integer NOT NULL,
    trigger_kind          text NOT NULL,
    trigger_ref           text,
    computed_at           timestamptz NOT NULL DEFAULT now(),
    superseded_at         timestamptz,
    suspect_at            timestamptz,
    unsafe_at             timestamptz,
    unsafe_reason         text,
    retired_at            timestamptz,
    CONSTRAINT pk_skill_weights_epoch PRIMARY KEY (dict_version, weights_epoch),
    CONSTRAINT fk_skill_weights_epoch_dict
        FOREIGN KEY (dict_version) REFERENCES public.skill_dictionary_version (dict_version)
        ON DELETE RESTRICT,
    CONSTRAINT ck_skill_weights_epoch_number CHECK (weights_epoch >= 0),
    CONSTRAINT ck_skill_weights_epoch_status
        CHECK (status IN ('building','current','superseded','suspect','unsafe')),
    CONSTRAINT ck_skill_weights_epoch_pre_suspect
        CHECK (pre_suspect_status IN ('current','superseded')),
    CONSTRAINT ck_skill_weights_epoch_suspect_coherent
        CHECK (status <> 'suspect' OR pre_suspect_status IS NOT NULL),
    CONSTRAINT ck_skill_weights_epoch_formula
        CHECK (formula_version = 'idf1000_ln_v1'),
    CONSTRAINT ck_skill_weights_epoch_fingerprints
        CHECK (octet_length(input_fingerprint) = 32
               AND octet_length(permission_fingerprint) = 32
               AND octet_length(df_vector_hash) = 32),
    CONSTRAINT ck_skill_weights_epoch_n CHECK (eligible_job_count >= 0),
    CONSTRAINT ck_skill_weights_epoch_trigger
        CHECK (trigger_kind IN ('sentinel','skill_grant','skill_revoke',
                                'metadata_revoke','m23_change',
                                'dict_activation','freshness_refresh')),
    CONSTRAINT ck_skill_weights_epoch_unsafe_stamp
        CHECK (status <> 'unsafe' OR unsafe_at IS NOT NULL),
    CONSTRAINT ck_skill_weights_epoch_superseded_stamp
        CHECK (status <> 'superseded' OR superseded_at IS NOT NULL)
);
-- at most one current epoch per dictionary version
CREATE UNIQUE INDEX uq_skill_weights_epoch_one_current
    ON public.skill_weights_epoch (dict_version)
    WHERE status = 'current';
-- epoch-manager scans (suspect marking, retention sweeps)
CREATE INDEX ix_skill_weights_epoch_dict_status
    ON public.skill_weights_epoch (dict_version, status);

CREATE TABLE public.skill_weights (
    dict_version  integer NOT NULL,
    weights_epoch integer NOT NULL,
    skill_id      integer NOT NULL,
    df_count      integer NOT NULL,
    weight        integer NOT NULL,
    CONSTRAINT pk_skill_weights PRIMARY KEY (dict_version, weights_epoch, skill_id),
    CONSTRAINT fk_skill_weights_epoch
        FOREIGN KEY (dict_version, weights_epoch)
        REFERENCES public.skill_weights_epoch (dict_version, weights_epoch)
        ON DELETE RESTRICT,
    CONSTRAINT fk_skill_weights_skill
        FOREIGN KEY (skill_id) REFERENCES public.skill_dictionary (skill_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_skill_weights_df CHECK (df_count >= 0),
    CONSTRAINT ck_skill_weights_weight CHECK (weight >= 1)
);
```

- Epoch numbering is per-`dict_version` from 0 (W4 §1). **Epoch 0 is the
  sentinel**: created `current` at dictionary activation with
  `eligible_job_count = 0`, `trigger_kind='sentinel'`, fingerprints of
  the empty encoding (§3.4), and **no weight rows**. Page-1 under epoch 0
  returns 200 empty (freeze §3). The first real computation publishes
  epoch 1 and retires epoch 0 in the same transaction.
- Status vocabulary reconciles freeze §1 (`building/current/superseded/
  unsafe`) with W4's suspect state: `suspect` is a status with
  `pre_suspect_status` recording where to return if cleared (§3.3).
  "Audit-only" (W4) = `unsafe`, or `superseded` with `retired_at` set;
  servability is *derived* at validation time (§3.5), never trusted from
  sweeper state alone.
- Weights formula is frozen: `w = floor(1000 × ln((N+1)/(df+1))) + 1`,
  `formula_version='idf1000_ln_v1'` (freeze §5; `idf.py` measured).
  The CHECK pins the literal so a formula change requires a schema
  amendment, matching `idf.py`'s version-mismatch rejection. `weight >= 1`
  holds because `df <= N` ⇒ `ln((N+1)/(df+1)) >= 0`.
- **Zero-df rows are mandatory** (freeze §1/§5): every skill visible in
  `dict_version` has a row in every servable epoch, `df_count=0` rows
  carrying `floor(1000×ln(N+1))+1`. Epoch publish asserts
  `count(skill_weights) = visible-skill count` and `max(df_count) <= N`
  (cross-table invariants enforced by the publish transaction + M24
  tests, not CHECKs). This supersedes W4 §1's df>0-only snapshot sketch
  (conflict C-2, §9).
- No index beyond the PK: scoring does PK point lookups / prefix scans
  by `(dict_version, weights_epoch)` (W1 measured shape). An
  `INCLUDE (weight, df_count)` variant for index-only scoring is OD-9,
  decided by Gate 4 EXPLAIN evidence (+≈0.05 MiB/epoch, estimated).

### 1.6 Occurrence evidence — columns on `job_occurrence` (R-b)

**Decision: columns on `job_occurrence`, not a separate table.**
Justification: (1) evidence is 1:1 with the occurrence — `state.py`'s
`ExtractionRecord` is explicitly "for one posting occurrence" (measured);
(2) no evidence history is required — superseded evidence is inert by
hash/version freshness, and skill writes never emit `change_event`
(freeze §2); (3) recompute reads contributing occurrences through the
existing `occurrence_job_live` index — a separate table adds a join, an
FK index and ≈40 B/job (estimated) for no second consumer; (4) Track B
generation fencing (M27) governs *staged* writes, not durable shape —
the durable row is the latest fenced write either way. A separate table
becomes right only if multiple durable evidence generations per
occurrence are ever required; none is (ponytail).

```sql
ALTER TABLE public.job_occurrence
    ADD COLUMN skill_ids             integer[],
    ADD COLUMN skill_dict_version    integer,
    ADD COLUMN skill_extraction_state text NOT NULL DEFAULT 'pending',
    ADD COLUMN skill_description_hash bytea,
    ADD COLUMN skill_attempts        smallint NOT NULL DEFAULT 0,
    ADD COLUMN skill_next_retry_at   timestamptz,
    ADD COLUMN skill_last_error_code text,
    ADD COLUMN skill_purge_required  boolean NOT NULL DEFAULT false;
-- constraints (names per house convention)
--   fk_job_occurrence_skill_dict_version -> skill_dictionary_version ON DELETE RESTRICT
--   ck_job_occurrence_skill_state CHECK (skill_extraction_state IN
--     ('pending','success','success_none_recognized','failed_transient',
--      'failed_permanent','budget_deferred','unavailable_retryable',
--      'unavailable_terminal','permission_blocked','outdated'))
--   ck_job_occurrence_skill_hash CHECK (skill_description_hash IS NULL
--     OR octet_length(skill_description_hash) = 16)
--   ck_job_occurrence_skill_attempts CHECK (skill_attempts BETWEEN 0 AND 5)
--   ck_job_occurrence_skill_error_code CHECK (skill_last_error_code IS NULL
--     OR btrim(skill_last_error_code) <> '')
--   ck_job_occurrence_skill_success_shape CHECK (
--     (skill_extraction_state <> 'success' OR
--       (skill_ids IS NOT NULL AND cardinality(skill_ids) >= 1
--        AND skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL))
--     AND (skill_extraction_state <> 'success_none_recognized' OR
--       (skill_ids IS NOT NULL AND cardinality(skill_ids) = 0
--        AND skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL)))
--   ck_job_occurrence_skill_purge_shape CHECK (
--     (NOT skill_purge_required OR skill_extraction_state = 'permission_blocked')
--     AND (skill_extraction_state <> 'permission_blocked' OR skill_purge_required
--       OR (skill_ids IS NULL AND skill_description_hash IS NULL)))
```

Semantics, column by column:

- `skill_ids`: extracted skill IDs, **sorted ascending, duplicate-free**
  (extractor contract; PostgreSQL cannot FK array elements, so membership
  in the pinned dictionary version is enforced by the extractor writing
  only visible IDs + a Gate 3 validation query proving no stored ID is
  outside the dictionary, W5 §8). NULL = no retained evidence (never
  extracted, or purged). `'{}'` = extracted, none recognized (only with
  `success_none_recognized`). Non-success states may retain a prior
  `skill_ids` after a hash change — retained-but-inert: contribution
  requires hash freshness (§2.1), so stale evidence never serves.
- `skill_dict_version`: dictionary version the evidence was extracted
  under. NULL iff no evidence. No FK index (justified §4.3): no runtime
  path joins or filters occurrences by dictionary version; the dict-bump
  sweep is a rare batch scan.
- `skill_extraction_state`: the M19 machine verbatim (10 states,
  measured in `state.py`): retryable `pending`, `failed_transient`,
  `budget_deferred`, `unavailable_retryable`, `outdated`; success
  `success`, `success_none_recognized`; terminal `failed_permanent`,
  `unavailable_terminal`, `permission_blocked`. Transition rules are
  `state.py`'s table (Gate 3c implements the same table in the ingestion
  hook; M24 X1–X2 prove equivalence). Skip rule (M19): skip iff success
  state AND `(skill_description_hash, skill_dict_version)` unchanged.
- `skill_description_hash`: SHA-256 of the normalized description text
  the evidence was extracted from, **truncated to 16 bytes** (128-bit).
  The full hash convention already exists on `job.description_hash`
  (32-byte SHA-256, `ingestion.py` measured); per-occurrence storage is
  truncated because the marginal ceiling cannot carry 32 B ×
  occurrences/job plus a 32 B job fingerprint (STORAGE_MODEL §3:
  full-width hashes breach ≤200 B/job in central sensitivity). Collision
  consequence is a false skip / false fingerprint match; 128-bit
  birthday resistance (~2⁶⁴ work) makes accidental or crafted collision
  negligible for posting text. This is a named decision (C-7, §9), not a
  silent narrowing.
- `skill_attempts`: attempt counter scoped per
  `(skill_description_hash, skill_dict_version)`; resets on scope change
  per `state.py` (dictionary bump: `failed_transient → pending` with
  fresh counter; content change likewise). CHECK bound 5 mirrors
  `MAX_TRANSIENT_ATTEMPTS` (measured); raising the constant is a schema
  amendment. Backoff: `min(60 × 2^(attempts-1), 3600)` s (measured in
  `state.py`), materialized as `skill_next_retry_at`.
- `skill_last_error_code`: bounded extractor error **code**, never free
  text (description content must not leak into error storage). Vocabulary
  owned by the extraction workstream (OD-7); NULL on success.
- `skill_purge_required`: set with `permission_blocked` on
  retain-withdrawal (M23, §2.4 M-17); cleared by the purge worker after
  evidence bytes are nulled. The purge-shape CHECK makes "blocked,
  purge complete, evidence still present" unrepresentable.
- No `skill_extracted_at` (ponytail skip): freshness is proven by
  hash+version, audit timing by `fetch_run`/run records; the column
  would cost ≈9 B/job (estimated) for no predicate.

**Claiming.** Extraction workers claim per source (Track B round-robin
cross-source, oldest-first within source, freeze §2): claimable iff
`is_live AND skill_extraction_state IN ('pending','outdated',
'budget_deferred','unavailable_retryable') OR (failed_transient AND
attempts < 5 AND next_retry_at <= now())`, and the source's
`skill_permission_basis` permits derivation (§1.9). Claiming uses the
existing `occurrence_source_live_order` / `occurrence_next_check`
indexes with the state predicate as a heap filter — **no new claim index
in the base design** (a partial claim index costs ≈57 B/job at p=0,
estimated, where every occurrence is pending; STORAGE_MODEL §3). If
Gate 5 claim-latency evidence demands it, the partial index is the named
upgrade (OD-7/ST-7) and s(0) is re-priced before adoption. Claims take
`FOR UPDATE SKIP LOCKED` under the §2.5 lock order; ≤1 attempt per
posting per run is enforced by the run-scoped scheduler + Track B
fencing (M27), not by schema.

### 1.7 Job derived canonical columns (R-b)

```sql
ALTER TABLE public.job
    ADD COLUMN skill_ids             integer[],
    ADD COLUMN skill_dict_version    integer,
    ADD COLUMN skill_provenance_state text NOT NULL DEFAULT 'stale',
    ADD COLUMN skill_provenance_epoch integer NOT NULL DEFAULT 0,
    ADD COLUMN skill_input_fingerprint bytea,
    ADD COLUMN skill_match_eligible  boolean NOT NULL DEFAULT false,
    ADD COLUMN job_skill_count       integer
        GENERATED ALWAYS AS (coalesce(cardinality(skill_ids), 0)) STORED;
-- constraints:
--   fk_job_skill_dict_version -> skill_dictionary_version ON DELETE RESTRICT
--   ck_job_skill_provenance_state CHECK (skill_provenance_state IN ('current','stale','failed'))
--   ck_job_skill_provenance_epoch CHECK (skill_provenance_epoch >= 0)
--   ck_job_skill_fingerprint CHECK (skill_input_fingerprint IS NULL
--     OR octet_length(skill_input_fingerprint) = 16)
--   ck_job_skill_current_shape CHECK (skill_provenance_state <> 'current' OR
--     (skill_ids IS NOT NULL AND skill_dict_version IS NOT NULL
--      AND skill_input_fingerprint IS NOT NULL))
--   ck_job_skill_eligible_implies_current CHECK
--     (NOT skill_match_eligible OR skill_provenance_state = 'current')
--   ck_job_skill_eligible_implies_canonical_open CHECK
--     (NOT skill_match_eligible OR (is_canonical AND status = 'open'))
```

- `skill_ids`: derived canonical union over **contributing occurrences
  only** (§2.1), sorted duplicate-free. NULL until first successful
  recompute; `'{}'` = recomputed, empty union (e.g. all contributing
  occurrences `none_recognized`, or no contributing occurrences).
  Non-canonical jobs keep NULL/`stale`/`false` permanently — derived
  state lives only on the canonical row (Architecture D).
- `skill_provenance_state`: `current` (union+fingerprint proven against
  current inputs), `stale` (inputs changed; recompute owed), `failed`
  (last recompute errored; fail-closed until a later mutation re-stales
  and recompute succeeds). Default `stale` makes every pre-existing and
  newly inserted job fail-closed at migration time (M24 S4).
- `skill_provenance_epoch`: per-job recompute generation, incremented on
  every stale-mark and every recompute write; the CAS guard of §2.6.
  `integer` suffices (generations are bounded by lifetime mutations per
  job, orders of magnitude below 2³¹).
- `skill_input_fingerprint`: 16-byte truncated SHA-256 over the
  canonical encoding of recompute inputs (§2.6). NULL until first
  recompute; retained (inert) while `stale`/`failed` for CAS comparison.
- `skill_match_eligible`: **materialized eligibility** — the full §2.1
  job predicate as of the last recompute. Materialization is forced by
  partial-index mechanics: a partial index predicate may reference only
  columns of the indexed table, while eligibility joins sources,
  approval records and occurrences. The recompute transaction is the
  single writer of this flag (§2.4); the CHECKs above make
  `eligible ∧ ¬current`, `eligible ∧ ¬canonical`, `eligible ∧ ¬open`
  unrepresentable even if a writer errs.
- `job_skill_count`: generated from the array (freeze §5 guard input).
  Generated, not maintained, so count/array drift is impossible by
  construction (OD-6 fallback: maintained column + equality CHECK if
  Gate 3a parity finds a generated-column issue on either major —
  `cardinality()` is immutable, so none is expected).
- `sort_at` and `search_tsv_approved` are **unchanged** (measured in
  `models.py`): match ordering reuses `sort_at DESC NULLS LAST, id ASC`
  (freeze §5); skills never enter `search_tsv_approved` (§5.3 assertion).
  `sort_at` is `NOT NULL` in the current model — the NULL-aware keyset
  requirement stands regardless (C-4, §9).

### 1.8 Two-key approval metadata (R-b)

**The metadata key is the existing publication approval state. No new
metadata table or column is created.** `metadata_approved(source_key)`
is defined as: the latest `publication_approval_record` decision for the
source key is `approve` — exactly the fold `publication_recording.py`
already implements (`build_policy_from_records` / `load_publication_policy`,
measured). Absence of records = false (deny-by-default preserved;
M24 S4's "default false" is satisfied by record absence, C-3).

**The skill key is a new append-only record table** mirroring the
publication record's shape, keying and immutability (migration 0022
pattern, measured):

```sql
CREATE TABLE public.skill_approval_record (
    id            uuid NOT NULL DEFAULT gen_random_uuid(),
    platform_key  text NOT NULL,
    tenant_key    text NOT NULL,
    source_key    text NOT NULL,  -- source_key_for(platform, tenant), search.py
    decision      text NOT NULL,
    decided_by    text NOT NULL,
    decided_at    timestamptz NOT NULL DEFAULT now(),
    evidence_ref  text NOT NULL,
    rationale     text NOT NULL,
    recorded_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_skill_approval_record PRIMARY KEY (id),
    CONSTRAINT fk_skill_approval_record_platform_key
        FOREIGN KEY (platform_key) REFERENCES public.platform (key) ON DELETE RESTRICT,
    CONSTRAINT ck_skill_approval_record_decision_known
        CHECK (decision IN ('approve','revoke')),
    CONSTRAINT ck_skill_approval_record_tenant_key_nonempty  CHECK (btrim(tenant_key) <> ''),
    CONSTRAINT ck_skill_approval_record_source_key_nonempty  CHECK (btrim(source_key) <> ''),
    CONSTRAINT ck_skill_approval_record_decided_by_nonempty  CHECK (btrim(decided_by) <> ''),
    CONSTRAINT ck_skill_approval_record_evidence_ref_nonempty CHECK (btrim(evidence_ref) <> ''),
    CONSTRAINT ck_skill_approval_record_rationale_nonempty   CHECK (btrim(rationale) <> '')
);
CREATE INDEX skill_approval_record_source_latest
    ON public.skill_approval_record (source_key, decided_at DESC, recorded_at DESC, id DESC);
-- append-only trigger + RLS/REVOKE block: verbatim 0022 pattern (§5.1)
```

`skill_approved(source_key)` := latest `skill_approval_record` decision
is `approve` (latest by `decided_at, recorded_at, id`, same ordering as
`latest_decision_by_source`). Keying by stable `source_key`
(`platform-tenant` with `%`/`-` escaping, `source_key_for` measured)
rather than `source.id` matches the publication record's survival
semantics across source-row recreation.

**Exact composition with the existing publication flow** (no duplication):

1. Publication visibility is unchanged: `PublicationPolicy.is_job_eligible`
   (open + canonical + canonical origin metadata-approved + ≥1 live
   occurrence with approved apply URL from a metadata-approved source)
   continues to govern search/detail. This schema adds nothing to that
   path and changes no existing predicate.
2. Match eligibility (§2.1) is a **strict subset**: publication-eligible
   ∧ origin skill-approved ∧ ≥1 contributing occurrence (which itself
   requires both keys + M23-permitted + live + apply URL + fresh
   successful extraction) ∧ provenance-current ∧ dictionary-current.
   A job can be publication-visible and match-invisible (skill key off);
   never the reverse.
3. Both keys are read from records in **one snapshot** wherever a
   decision depends on them (epoch computation §3.4, recompute §2.6,
   permission fingerprint §3.4). The match query itself reads only
   materialized job state + epoch servability (§1.10), so approval-record
   reads never enter the per-request hot path.
4. Recording a decision publishes/matches nothing by itself (same
   doctrine as `publication_recording.py`): the recording transaction
   additionally stale-marks affected jobs and, in the revoke direction,
   suspect-marks epochs (§2.4 M-1…M-4). Wiring record-backed policies
   into any request path remains separately approved work; this schema
   only makes the records exist and the hooks fire.
5. `source.enabled` is never an approval input (existing doctrine,
   `publication_policy.py` measured) — enumerated as a neutral mutation
   (§2.4 M-23).

### 1.9 M23 permission fields on `source` (R-b)

M23 permission is a per-source (tenant) property — figma and boulevard
are both Greenhouse tenants with different employer-layer outcomes
(freeze §12), so platform-level storage would conflate them.

```sql
ALTER TABLE public.source
    ADD COLUMN skill_permission_basis text NOT NULL DEFAULT 'restricted_no_retain',
    ADD COLUMN skill_permission_evidence_ref text,
    ADD COLUMN skill_permission_updated_at timestamptz;
-- ck_source_skill_permission_basis CHECK (skill_permission_basis IN
--   ('permitted','restricted_retain_no_use','restricted_no_retain'))
-- ck_source_skill_permission_evidence CHECK
--   (skill_permission_basis <> 'permitted'
--    OR (skill_permission_evidence_ref IS NOT NULL
--        AND btrim(skill_permission_evidence_ref) <> ''))
```

- Default `restricted_no_retain` = today's acknowledged state for every
  class (0 permitted, freeze §12): schema lands deny-by-default;
  enablement is per-source on Track F re-acknowledgement with cited
  evidence (DEP-C-34), which the evidence CHECK makes unrecordable
  without a reference.
- Basis semantics (freeze §2/§12): `permitted` = derive + retain + use
  permitted; `restricted_retain_no_use` = extraction/retention permitted,
  contribution to union/weights/matching forbidden (quarantine);
  `restricted_no_retain` = no derivation/retention at all — occurrences
  sit in `permission_blocked` with NULL evidence (§1.6 purge shape).
- `skill_permission_updated_at` + evidence ref are the DB-resident audit
  minimum; the full acknowledgement record lives with Track F
  (`M23_ACKNOWLEDGEMENT.md`). No per-occurrence basis copy: contribution
  and extraction predicates read the source row under lock (§2.5), and
  the job fingerprint binds the permission vector (§2.6), so a basis
  change cannot hide behind a stale copy.
- Basis changes are operator transactions with mandatory hooks (§2.4
  M-15…M-17): stale-mark + suspect-mark (+ purge flagging) in the same
  transaction as the basis UPDATE.

### 1.10 `match_eligible_job` view — the reader surface (R-b)

```sql
CREATE VIEW public.match_eligible_job
WITH (security_barrier = true) AS
SELECT id, title, company, company_normalized, city_raw, region_raw,
       country_code, location_raw, remote_status, employment_type,
       salary_min, salary_max, salary_currency, salary_period,
       salary_is_estimated, posted_at, first_seen_at, sort_at,
       origin_source_id, is_canonical, status,
       skill_ids, skill_dict_version, job_skill_count
FROM public.job
WHERE skill_provenance_state = 'current'
  AND skill_match_eligible
  AND status = 'open'
  AND is_canonical;
```

The view is the only job-shaped object the match reader role can read
(§5.2): base-table skill columns are never granted to `search_reader`,
so restricted or stale evidence is invisible at the SQL level, not merely
filtered by application code (M24 R1). Display columns mirror
`_SEARCH_JOB_COLUMNS` (`search.py`, measured) so match results hydrate
exactly like search results; occurrence apply URLs hydrate through the
existing `_SEARCH_OCCURRENCE_COLUMNS` grants. The view predicate
duplicates the GIN predicate (§4.1) so the planner proves partial-index
implication from view quals; the match query additionally filters
`skill_dict_version = :active` and validates epoch servability in the
same statement snapshot (§3.6). `security_barrier` prevents
non-leakproof user predicates from being pushed below the eligibility
filter.

---

## 2. Invariants (M17)

### 2.1 Eligibility predicates (exact)

**Occurrence contribution** `C(occ)` — occurrence `occ` of source `s`
contributes its evidence to its canonical job's union iff **all** hold:

1. `occ.is_live`;
2. an approved apply URL exists: `occ.apply_urls` contains a URL passing
   the existing search-path URL approval predicate (the same predicate
   `PublicationPolicy.is_occurrence_eligible` consumes as `apply_url`;
   no new URL policy is invented here);
3. `metadata_approved(source_key(s))` (§1.8);
4. `skill_approved(source_key(s))` (§1.8);
5. `s.skill_permission_basis = 'permitted'` (M23-permitted-for-use);
6. `occ.skill_extraction_state IN ('success','success_none_recognized')`;
7. `occ.skill_dict_version = :active_dict_version`;
8. hash freshness: `occ.skill_description_hash` equals the truncated
   SHA-256 of the occurrence's current normalized description (the
   ingestion path recomputes this on every content change; a mismatch
   means the evidence describes superseded text);
9. `NOT occ.skill_purge_required`.

**Canonical resolution.** For canonical job `J`, the contributing set is
`{occ : C(occ) AND occ.job_id ∈ members(J)}` where `members(J)` = jobs
sharing `J.cluster_id` (including `J`), or `{J}` when unclustered.
Member-job `status` is not separately checked: `occ.is_live` is the
maintained liveness truth (deferred liveness trigger, migration 0011,
measured in `models.py`); a closed member's occurrences are not live.

**Job match eligibility** `E(J)` (materialized as
`J.skill_match_eligible` at recompute):

```
E(J) := J.is_canonical
     AND J.status = 'open'
     AND metadata_approved(source_key(J.origin_source))
     AND skill_approved(source_key(J.origin_source))
     AND EXISTS occ ∈ contributing set of J
     AND J.skill_dict_version = :active_dict_version
```

and match visibility additionally requires
`J.skill_provenance_state = 'current'` with fingerprint equality (§2.6).
The origin skill-key conjunct is a deliberate strictness (OD-1): a
canonical job whose origin source is skill-unapproved is match-invisible
even if a cluster sibling's skill-approved occurrence could contribute.
Rationale: two-key AND at the job level (M24 P3 single-key cases must be
ineligible), match ⊆ publication composition stays exact, and canonical
replacement (M-11) is already a recompute trigger, so the strictness
costs no correctness machinery. The lenient alternative (occurrence-keys
only) is recorded as OD-1 with its consequence (canonical-representative
choice would silently change matchability without an origin-key event).

**Weights population** (epoch computation, §3.4): base set `B` =
`{J : E(J) AND provenance-current}` under the epoch's `dict_version`;
`N = |B|`; `df(s)` = jobs in `B` whose union contains `s`. Numerator
and denominator share one base set, so `df(s) <= N` always (W4 §3.1,
frozen by freeze §3/§5). Jobs with empty unions (all
`none_recognized`) are in `N` and in no `df`.

### 2.2 Restricted skills never influence anything observable

"Restricted" = any evidence failing any conjunct of `C(occ)`/`E(J)` for
permission reasons (either key off, M23 not permitted, purge pending).
Guarantees, each enforced structurally rather than by convention:

- **Score/rank/presence:** match candidates come only from
  `match_eligible_job` (provenance-current + eligible), scored only with
  servable-epoch weights. Restricted evidence is in no union (recompute
  unions `C(occ)` only), in no `df`/`N` (epoch population is `B` only),
  and in no candidate set.
- **Metadata/counts:** `bounded`, result counts and error bodies derive
  only from the eligible set and the pinned epoch; restart bodies carry
  no counts, epoch numbers or source identities (freeze §3).
- **Weights:** historical servable epochs are grant-superseded only —
  an epoch whose weights were influenced by since-revoked evidence is
  `unsafe` with zero servable window (§3.3), so no servable epoch, current
  or historical, contains restricted influence. The differential oracle
  (M24 E3/E4, W4 D1–D4) compares responses **and** weights tables for
  current and every servable historical epoch.
- **Picker:** picker reads dictionary tables only (labels/aliases under
  the pinned version's visibility rule) — job evidence never enters it,
  so restricted corpora cannot shift picker output (W4 D4).
- **Search:** skills never enter `search_tsv_approved` (§5.3); ordinary
  search cannot observe skill evidence at all.

### 2.3 Fail-closed predicates

- Every match read requires `skill_provenance_state = 'current'`
  (view predicate + GIN predicate + query predicate — three layers, any
  one sufficient, all three present).
- `stale`/`failed` jobs, `suspect`/`unsafe`/`building` epochs, retired
  dictionary versions and missing/corrupt provenance rows all resolve
  to exclusion or restart, never to partial service (M24 P10, E6).
- Defaults are fail-closed everywhere: new jobs `stale`, new sources
  `restricted_no_retain`, absent approval records = key false, new
  epochs `building` (unservable until published current).
- Epoch/dictionary servability is evaluated **in the match query's
  snapshot** (§3.6): there is no check-then-query gap for a revocation
  to slip through.

### 2.4 Mutation paths — every path, its same-transaction hook

Hook vocabulary: **stale-mark(J)** =
`UPDATE job SET skill_provenance_state='stale', skill_match_eligible=false,
skill_provenance_epoch=skill_provenance_epoch+1 WHERE id=J AND
skill_provenance_state <> 'stale'` (idempotent; already-stale jobs keep
their generation — recompute CAS still guards, §2.6).
**Affected canonical set** for source `s`:
`A(s)` = canonical jobs of clusters containing ≥1 occurrence from any
source row resolving to `source_key(s)`, ∪ canonical jobs whose origin
resolves to `source_key(s)`. Resolution runs under the §2.5 lock order.
**Suspect-mark(D)** = §3.3 revocation-direction epoch marking for
dictionary `D` (all servable epochs). Recompute itself is asynchronous
(worker, §2.6); the *stale-mark* is the synchronous safety act —
exclusion is effective at commit, restoration waits for recompute.

| ID | Mutation path | Same-transaction hook | Epoch effect |
|---|---|---|---|
| M-1 | Skill grant (`skill_approval_record` approve) | Insert record; stale-mark `A(s)` | T1 recompute enqueued (grant direction, no suspect) |
| M-2 | Skill revoke | Insert record; stale-mark `A(s)`; suspect-mark(active dict) | T1; suspect → unsafe/cleared per §3.3 |
| M-3 | Metadata grant (`publication_approval_record` approve) | Insert record; stale-mark `A(s)` (eligibility may newly hold where skill key already on) | No bump (W4 T2: grant alone adds no skill evidence); T1 fires when/if skill grant lands. Stale-mark still required because `E(J)` includes the metadata conjunct |
| M-4 | Metadata revoke | Insert record; stale-mark `A(s)`; suspect-mark | T2 (revoke direction) |
| M-5 | Extraction write (success / none / transient / permanent / deferred / unavailable) | Occurrence `skill_*` update under job-first lock (§2.5 note); stale-mark canonical job of the occurrence | Corpus class: T5 drift accounting only |
| M-6 | Description/content hash change (ingestion detects new normalized text) | Occurrence → `pending`, attempts reset, hash updated at re-extraction; stale-mark canonical. Old `skill_ids` retained-but-inert (freshness conjunct 8 fails) | Corpus class |
| M-7 | Apply-URL or liveness change (`apply_urls` update, `is_live` flip, verification outcome) | Stale-mark canonical job | Corpus class |
| M-8 | Job closure (`status → closed`, occurrence closure cascade) | Status write + stale-mark (status conjunct already excludes via view/GIN/CHECK; stale-mark forces recompute before any reopen can serve) | Corpus class |
| M-9 | Reopening (`closed/stale → open`, occurrence relive) | Stale-mark (job is already stale from M-8; hook re-asserts + occurrence → extraction re-eligibility per M19) | Corpus class |
| M-10 | Replacement / new occurrence (same identity re-observed, new occurrence row) | Insert (state `pending`, or `permission_blocked` if basis forbids); stale-mark canonical; superseded occurrence `is_live=false` stale-marks via M-7 | Corpus class |
| M-11 | Cluster merge / canonical replacement (`canonical_job_id` change, `merged_into_job_id` set) | Lock clusters by id, jobs by id; stale-mark **old and new** canonical jobs | Corpus class |
| M-12 | Cluster split | As M-11: stale-mark every resulting canonical job | Corpus class |
| M-13 | Dictionary activation (`building → active`) | Version flip under activation guard (§1.1); create epoch-0 sentinel `current` for new dict; enqueue batched sweeps (below) | T4 |
| M-14 | Dictionary retirement (`superseded → retired`) | Version flip; retire its epochs (weights purged, §3.5) in same txn | Dict-retired restarts (§3.6) |
| M-15 | M23 grant (basis → `permitted`, or `no_retain → retain_no_use`) | Basis UPDATE + evidence ref; occurrences `permission_blocked → pending` (M19 grant rule, only when derivation becomes permitted); stale-mark `A(s)` | T3 grant direction (recompute enqueued; publishes per §3.2) |
| M-16 | M23 use-withdrawal (`permitted → restricted_retain_no_use`) | Basis UPDATE; stale-mark `A(s)`; suspect-mark. Evidence retained; occurrence states unchanged (contribution ends via conjunct 5) | T3 revoke direction |
| M-17 | M23 retain-withdrawal (→ `restricted_no_retain`) | Basis UPDATE; occurrences of `s` → `permission_blocked` + `purge_required=true`; stale-mark `A(s)`; suspect-mark. Exclusion is immediate (conjuncts 5/6/9); purge worker later nulls evidence bytes + clears flag + stale-marks again | T3 revoke direction |
| M-18 | Track E retention eviction / tombstone (job evicted, occurrence tombstoned) | Eviction write; stale-mark surviving canonical siblings (contributing set changed). An evicted job row's derived columns die with the row; tombstone semantics per E S-5 kinds (M24 P9) | Corpus class (eviction *caused by* M23 withdrawal is classified M-17, not here) |
| M-19 | Track E rejoin / promotion (tombstoned job returns) | Rejoin write; stale-mark canonical (provenance must re-prove; returning evidence re-enters only via `C(occ)`) | Corpus class |
| M-20 | Provenance recompute write (success or failure) | §2.6 CAS write (`current`+eligible recomputed, or `failed`); never emits `change_event` | None (weights axis independent) |
| M-21 | Epoch publish / unsafe / retire transitions | Epoch-manager CAS transitions (§3); weights purge on unsafe/retire in same txn | — |
| M-22 | Pure metadata edit (title/company/location/salary, no hash/URL/liveness/status change) | **No skill hook** — enumerated neutral: no conjunct of `C(occ)`/`E(J)` reads these fields; `search_tsv_approved` regeneration is the existing generated-column path | None |
| M-23 | Source `enabled`/health/rate changes | **No skill hook** — enumerated neutral: `enabled` is never a publication input (existing doctrine); extraction scheduling effects flow through M-5/M-10 | None |
| M-24 | Skill retirement/merge inside a dictionary build | Takes effect only at M-13 (retirement is part of the version snapshot; no mid-session effect, W4 §2.2) | Via T4 |

**Dictionary-activation sweeps (M-13).** A single-transaction rewrite of
every occurrence state would hold locks over the whole corpus; instead
activation is *logically* immediate and *physically* lazy:

- Match safety does not wait for the sweep: the match query requires
  `job.skill_dict_version = :active` in its snapshot, so pre-bump unions
  are excluded from the activation commit onward.
- Occurrence re-eligibility follows M19 exactly as a *claim-time*
  evaluation: `success`/`success_none_recognized` with
  `skill_dict_version < active` is claimable as `outdated`;
  `failed_transient` with old version is claimable as `pending` with a
  fresh attempt scope; `failed_permanent` stays terminal;
  `permission_blocked` unchanged. A batched sweep worker materializes
  these states (`SKIP LOCKED`, bounded batches) so stored state converges
  to the logical state; M24 P4/X1 assert the equivalence.
- Job stale-marking sweeps in batches (`skill_dict_version < active AND
  is_canonical`); epoch T4 computation reads only jobs already recomputed
  under the new version (initially `N=0`, sentinel serves).

**Ingestion lock integration (M-5/M-6/M-10).** The extraction hook runs
inside the transient description window in Track B's claim-exclusion/
fencing context (freeze §2). The skill write must acquire the canonical
job row lock **before** writing occurrence skill columns (§2.5 order);
Gate 3c wires the hook so the job lock precedes the occurrence write
within the ingestion transaction. Where existing ingestion code already
holds occurrence locks earlier in the transaction, the bounded
`40P01`/`40001` retry discipline (§2.5) is the backstop and M24 P1/P11
prove no torn state escapes.

### 2.5 Lock order (global, deadlock-free by construction)

Every transaction touching skill state acquires locks in this order
(extends freeze §3 with the approval-record advisory lock first;
lock-deadlock-prevention: one global order everywhere, rows locked in ID
order before update):

1. **Approval/source:** `pg_advisory_xact_lock(20261208, hashtext(source_key))`
   (namespace `20261208` per the Gate 3 lock inventory) + `source` row
   `FOR UPDATE` when a source row exists. The advisory lock serializes
   approval-record inserts per source key even when no source row exists
   yet (records survive recreation, §1.8).
2. **Cluster rows** `ORDER BY id FOR UPDATE`.
3. **Job rows** `ORDER BY id FOR UPDATE`.
4. **Occurrence rows** `ORDER BY id FOR UPDATE`.
5. **Epoch rows** `(dict_version, weights_epoch) FOR UPDATE` — last,
   because epoch state derives from approval state.
6. Dictionary-version row lock (activation/retirement operator
   transactions only) precedes step 5; activation sweeps run as separate
   batched transactions under steps 3–4.

Rules: `pg_advisory_xact_lock` only — never session advisory locks
(NullPool + pre-ping: session state does not survive pooling discipline,
and xact locks release at commit by construction). Worker claiming uses
`FOR UPDATE SKIP LOCKED` at its step. Transactions stay short: no HTTP,
no extraction compute, no epoch aggregate inside approval transactions
(lock-short-transactions). Deadlock/serialization failures (`40P01`,
`40001`) retry with bounded attempts; zero unhandled escapes (M24 E-series
criteria). Match queries take no row locks: epoch servability and
candidates are read in one statement snapshot (§3.6).

### 2.6 Recompute procedure + epoch CAS + fingerprints

Recompute worker (single logical writer per job via row lock):

1. Claim: `SELECT id, skill_provenance_epoch FROM job WHERE
   skill_provenance_state='stale' AND is_canonical ORDER BY id FOR
   UPDATE SKIP LOCKED LIMIT :batch`.
2. Lock contributing-set occurrence rows `ORDER BY id FOR UPDATE`
   (cluster members resolved first, steps 2–3 of §2.5 already held).
3. Read both approval folds + permission bases for involved sources in
   the same transaction snapshot.
4. Compute `C(occ)` set, union (sorted distinct), `E(J)`, fingerprint.
5. CAS write:
   `UPDATE job SET skill_ids=:union, skill_dict_version=:active,
   skill_input_fingerprint=:fp, skill_match_eligible=:E,
   skill_provenance_state='current',
   skill_provenance_epoch=skill_provenance_epoch+1
   WHERE id=:id AND skill_provenance_epoch=:claimed_epoch
   AND skill_provenance_state='stale'`.
   Zero rows updated = a concurrent stale-mark won the race; discard and
   re-claim (bounded). The CAS predicate is retained even though the row
   lock is held: it catches lock-order violations by construction and
   makes the generation guard explicit (M24 P1/P5/P11).
6. On recompute error: CAS write `skill_provenance_state='failed',
   skill_match_eligible=false, epoch+1` (union/fingerprint retained
   inert). `failed` jobs re-enter only via a later stale-mark (any
   §2.4 hook sets `stale` from `failed` too — stale-mark predicate is
   `state <> 'stale'`).

**Fingerprint encoding v1** (`fingerprint_version=1` on epoch rows;
job fingerprints use the same versioning discipline). All hashes
SHA-256; job fingerprint stored truncated to 16 bytes (§1.7), epoch
fingerprints full 32 bytes (§1.5). Canonical encoding: domain-separation
label + length-prefixed fields, integers big-endian fixed-width,
collections sorted:

- Job input fingerprint: `H("jobindex.skill.fingerprint.v1" ‖
  dict_version:u64 ‖ ∀ contributing occ sorted by occ id: occ_id:16B ‖
  len(source_key)‖source_key ‖ count:u32 ‖ skill_ids:u32… ‖
  occ_dict_version:u32 ‖ occ_hash:16B ‖ ∀ involved source sorted by
  source_key: len‖source_key ‖ metadata:u8 ‖ skill:u8 ‖ basis_code:u8)`,
  truncated to 16 B. "Involved sources" = sources of all cluster
  occurrences + origin source (so a key flip on a non-contributing
  sibling still changes the fingerprint and forces re-proof).
- Epoch eligible-set hash: `H(∀ J ∈ B sorted by job id: job_id:16B ‖
  J.skill_input_fingerprint:16B)`.
- Epoch permission fingerprint: `H(∀ source_key in (source rows ∪
  approval-record source_keys) sorted: len‖source_key ‖ metadata:u8 ‖
  skill:u8 ‖ basis_code:u8)`.
- Epoch df-vector hash: `H(N:u64 ‖ ∀ (skill_id, df) with df>0 sorted:
  skill_id:u32 ‖ df:u32)`.
- Epoch input fingerprint: `H("jobindex.epoch.input.v1" ‖
  dict_version:u64 ‖ formula_version ‖ computed_at_micros:u64 ‖
  eligible_set_hash ‖ permission_fingerprint)`.

Byte-layout freeze is OD-8 (default: this section verbatim); any change
bumps `fingerprint_version`.

---

## 3. Weight epochs (M22)

### 3.1 Population and formula

Population `B`, `N`, `df` as §2.1. Weights:
`w = floor(1000 × ln((N+1)/(df+1))) + 1` per skill, zero-df rows
mandatory (§1.5). Score arithmetic is query-side (freeze §5, `idf.py`);
schema stores only integers. `N=0` ⇒ sentinel only (no weights defined).

### 3.2 Creation triggers T1–T5 (frozen values, freeze §3)

- **T1** skill-approval grant or revoke.
- **T2** metadata-approval **revoke** (grant alone cannot change `df`/`N`
  — no skill evidence added without the skill key; audit-recorded only).
- **T3** M23 permission-basis change (either direction; §2.4 M-15…M-17).
- **T4** dictionary activation (sentinel first, then computed epochs).
- **T5** freshness refresh: any skill's `df` relative change ≥10% since
  the current epoch, **or** epoch age ≥24 h, whichever first. T5
  supersedes; it never marks predecessors unsafe.

Triggers coalesce: multiple triggers inside one computation window
produce one epoch over the latest committed permission state. Every
trigger publishes a new epoch (including grant triggers whose `df` is
unchanged — the permission fingerprint must advance so future suspect
comparisons compare against the right vector; retention caps bound the
storage, STORAGE_MODEL §2). Epoch creation never runs inside a match
request.

### 3.3 Unsafe definition + suspect marking

An epoch `E` is **unsafe** iff recomputing `df`/`N` over the currently
permission-eligible base set (same dict, same formula) yields a different
`df` vector or `N` than `E`'s, **and** the permission delta between
`E.permission_fingerprint` and the current permission vector contains a
revocation-direction change (skill revoke, metadata revoke, M23
use/retain withdrawal, or any mixed delta containing one). Corollaries:
grant-only deltas never unsafe; corpus-only deltas never unsafe;
zero-contribution revocations (recomputed `df`/`N` identical) never
unsafe.

**Suspect marking (same transaction as the revocation):** M-2/M-4/M-16/
M-17 transactions set every servable epoch of the active dict
(`current`/`superseded` with `retired_at IS NULL`) to
`status='suspect', pre_suspect_status=<prior>, suspect_at=now()` under
the epoch-row lock (§2.5 step 5), and enqueue recomputation at highest
priority. No committed revocation is ever visible alongside a servable
tainted epoch.

**Resolution:** recomputation (§3.4) compares candidate `df_vector_hash`
+ `N` per suspect epoch: identical ⇒ restore `pre_suspect_status`
(audit event recorded via `unsafe_reason='suspect_cleared_df_identical'`
on the recomputation record — the epoch row's fingerprints are never
rewritten, §6.2); different ⇒ `status='unsafe', unsafe_at=now()`,
weight rows **deleted in the same transaction**, candidate becomes
`current`. A `building` epoch whose computation raced a revocation is
born into the same check before it may flip to `current` (§3.4 step 5).
During suspect, paged requests restart `MATCH_CURSOR_EPOCH_UNSAFE` and
page-1 returns 503 (§3.6) — spurious restarts after a df-identical
clearing are the accepted fail-closed cost (M24 E5/E10 measure them).

### 3.4 Computation transaction

Epoch manager (single writer, serialized by
`pg_advisory_xact_lock(20261208, hashtext('skill-epoch-manager'))`):

1. `REPEATABLE READ` transaction (OD-5 default; per-statement READ
   COMMITTED across multiple statements is rejected — it can mix
   pre/post-revocation state inside one epoch). `SET LOCAL
   statement_timeout` to the Gate 1 computation budget.
2. Read permission vector (both folds + bases), compute `df`/`N` over
   `B`, compute the three fingerprints — all from the one snapshot.
3. Insert epoch row `building` + full weight rows (zero-df included);
   assert row count = visible skills, `max(df) <= N`.
4. Safety recheck: lock epoch rows (§2.5 step 5); re-read permission
   fingerprint. If a revocation committed after the snapshot, run §3.3
   resolution against the candidate before publishing (candidate may be
   born suspect, then cleared or superseded — never published tainted).
5. Publish atomically: predecessor `current → superseded`
   (`superseded_at=now()`), candidate `building → current`; apply
   retention (§3.5) retirements + weight purges in the same transaction.
6. Commit. Bounded retry on `40P01`/`40001`.

Suspect-window latency budget: recompute p95 ≤5 s on the disposable
corpus (proposed, freeze §3; Gate 5 measures — an availability property,
never a safety relaxation).

### 3.5 Servable retention (frozen bounds)

- `current`: always servable (epoch 0 counts while `N=0`).
- `superseded`: servable iff **all** of: dict retained (below);
  `now() - superseded_at <= 24 h`; rank within current+4 for its dict
  (at most 4 superseded servable per dict, newest first);
  `retired_at IS NULL`.
- `suspect` / `unsafe`: **zero** servable window.
- Dictionary retention: active dict + 1 predecessor. Retiring a dict
  (M-14) retires all its epochs in the same transaction.
- Expiry is **evaluated at cursor-validation time** against stored
  timestamps/rank in the query snapshot; the sweeper (setting
  `retired_at` + deleting weight rows) is storage hygiene only — an
  expired-but-unswept epoch still restarts. Audit rows (epoch registry)
  are retained indefinitely; weight rows exist only while servable.

### 3.6 Cursor contract (schema-relevant parts; freeze §3)

- Restart: HTTP 400 `{"error":{"code":<CODE>,"restart":true}}` with
  `<CODE>` ∈ `MATCH_CURSOR_EPOCH_UNSAFE` (unsafe or suspect),
  `MATCH_CURSOR_EPOCH_RETIRED` (window/count expiry),
  `MATCH_CURSOR_DICT_RETIRED`, `MATCH_CURSOR_SKILL_SET_CHANGED`,
  `MATCH_CURSOR_INVALID`. Bodies byte-identical per code; no counts,
  epoch numbers, timestamps or echoed skill IDs.
- Page-1 during suspect recomputation: HTTP 503
  `MATCH_EPOCH_RECOMPUTING` + `Retry-After`; never serve suspect weights,
  never fall back to a superseded epoch for a new session.
- Joint validation order (frozen): structure → `kid` → MAC →
  fingerprint + skill validation → dict servability → epoch
  servability/safety **read in the match query snapshot** → keyset
  query. Steps epoch+query share one statement snapshot, closing the
  check/use gap (M24 E2).
- Cursor cryptography (HMAC-SHA256, domain-separated fingerprint key,
  per-session salt, `kid` rotation) is freeze §3 / Track F provisioning;
  schema stores no key material and no raw user skill arrays anywhere.

---

## 4. Indexes

### 4.1 Job partial GIN (the match index)

```sql
CREATE INDEX job_skill_ids_gin
    ON public.job USING gin (skill_ids gin__int_ops)
    WHERE skill_provenance_state = 'current'
      AND skill_match_eligible
      AND status = 'open'
      AND is_canonical;
```

Predicate is exact and row-local (§1.7 materialization exists for this
reason). `gin__int_ops` (intarray) supports `&&` candidate generation
and `&` intersection scoring — the W1 measured shape (partial GIN
`&&` → bitmap heap → intersection unnest → weights join; freeze §5).
The match query repeats every predicate conjunct plus
`skill_dict_version = :active` (the index is version-agnostic so a dict
bump needs no index rebuild for correctness; churn is priced in
STORAGE_MODEL §5). `skill_dict_version` gets no btree: GIN bitmap +
heap filter covers it, and epoch computation aggregates over `B` by
design (one scan per epoch, §3.4).

Recompute claiming index:
`CREATE INDEX job_skill_stale ON public.job (id) WHERE
skill_provenance_state = 'stale' AND is_canonical;` — partial, so its
steady-state size tracks the stale backlog (≈0 after drain), not the
corpus (STORAGE_MODEL §3).

### 4.2 Dictionary / alias / mapping / epoch indexes

| Index | Definition | Serves |
|---|---|---|
| `uq_skill_dictionary_version_one_active` | unique `(status) WHERE status='active'` | one-active invariant (§1.1) |
| `skill_dictionary_label_norm_idx` | `(label_normalized text_pattern_ops)` | picker prefix (O2) |
| `skill_dictionary_label_trgm_idx` | GIN `(label_normalized gin_trgm_ops)` | picker fuzzy fallback (O2) |
| `uq_skill_alias_active` | unique `(surface_form_normalized text_pattern_ops, skill_id) WHERE retired_in IS NULL` | alias uniqueness + picker alias-prefix + extractor lookup |
| `uq_skill_upstream_mapping_concept_skill` | unique NULLS NOT DISTINCT `(source, source_version, upstream_concept_id, skill_id)` | loader upsert + concept lookup |
| `ix_skill_upstream_mapping_segregated` | `(segregation_flag) WHERE segregation_flag <> 'none'` | Q4/Q5 audit queries |
| `uq_skill_weights_epoch_one_current` | unique `(dict_version) WHERE status='current'` | one-current invariant |
| `ix_skill_weights_epoch_dict_status` | `(dict_version, status)` | suspect marking, retention sweeps |
| `skill_approval_record_source_latest` | `(source_key, decided_at DESC, recorded_at DESC, id DESC)` | latest-decision fold (mirrors 0022 index) |
| PKs | as §1 | point lookups; `skill_weights` PK prefix serves per-epoch scans |

Picker query shape (contract level): normalized-prefix first (label
pattern index + alias active-unique), trigram fallback on labels,
restricted to the pinned version's visible set, order
`(label_normalized, skill_id)`, keyset-paginated. Trigram threshold and
result cap are Gate 4 contract items verified by EXPLAIN (M21
discipline), not assumed here.

### 4.3 FK-index discipline (schema-foreign-key-indexes, applied with named exceptions)

Indexed FKs: every FK whose column is joined or filtered at runtime —
`skill_alias` form-first access via `uq_skill_alias_active` (skill_id is
its second column and an index-only output for the picker join);
`skill_weights` composite FK via PK prefix; approval-record platform FK
is write-time only (tiny table, no index needed beyond the latest index).
Named exceptions (FK column neither joined nor filtered at runtime;
tables small or delete-forbidden, so FK delete-checks never scan):
`skill_dictionary.introduced_in/retired_in/merged_into_skill_id`,
`skill_label_history.dict_version`, `skill_alias.skill_id` (§1.3),
`skill_alias.introduced_in/retired_in`, `skill_upstream_mapping.skill_id`
(§1.4), `job_occurrence.skill_dict_version`, `job.skill_dict_version`.
Each exception is a deliberate storage trade priced in STORAGE_MODEL §2;
Gate 4 EXPLAIN evidence can reinstate any of them as a priced addition.

### 4.4 `intarray` extension ordering

`CREATE EXTENSION intarray` lands in **R-a** (before any GIN consumer in
R-b), per `MIGRATION_DEPENDENCY.md` §3.3: extension install precedes
`job_skill_ids_gin` creation, and R-a remains standalone-safe.
OPERATOR-qualification caution (freeze §6): intarray defines `int[]`
operators (`&&`, `&`, `@>`, …) in the extension schema. Measured: the
codebase has **no `smallint[]` columns today** (grep, §9), so no
pre-existing operator resolution changes; any future `smallint[]` use
must qualify operators (`OPERATOR(pg_catalog.&&)`) where intarray
semantics would otherwise shadow array semantics. M24 S3 proves fresh-DB
ordering + unchanged existing search behaviour on PG16+PG17.
`pg_trgm` is already in use (`job_company_trgm`, measured in
`models.py`) — no new extension for picker trigram indexes.

---

## 5. Security (M17, QF-14)

### 5.1 Grants + RLS pattern (house pattern, migrations 0021/0022 measured)

Every new table: `ENABLE ROW LEVEL SECURITY` (no FORCE — house pattern;
the owner/app connection bypasses RLS, reader roles do not), `REVOKE ALL
FROM PUBLIC`, and the conditional `DO $$ … pg_roles … $$` revoke block
for `anon` / `authenticated` / `search_reader` where those roles exist.
Then targeted grants only:

| Object | `search_reader` (match/search reader) | App/ingestion connection (owner) | Seed loader (migration/build role) |
|---|---|---|---|
| `skill_dictionary_version`, `skill_dictionary`, `skill_label_history`, `skill_alias`, `skill_weights_epoch`, `skill_weights` | `SELECT` + RLS `FOR SELECT USING (true)` policy | SELECT (runtime is read-only on dictionary tables) | INSERT/UPDATE (never DELETE, §6) |
| `skill_upstream_mapping` | **none** (revoked; no policy) | SELECT | INSERT/UPDATE (never DELETE) |
| `skill_approval_record`, `publication_approval_record` | **none** (0022 posture retained) | SELECT/INSERT (recording path) | — |
| `match_eligible_job` view | `SELECT` | SELECT | — |
| `job` / `job_occurrence` skill columns | **never granted** (column-grant discipline, §5.2) | UPDATE (ingestion/recompute paths) | — |
| `source` skill columns | not granted (existing source grants unchanged: id/platform/tenant/display/entry only) | UPDATE (operator permission path) | — |

Runtime SELECT-only on dictionary tables is enforced by grant, not by
code review: the application connection cannot INSERT/UPDATE dictionary
rows even if application code errs; only the loader role writes, driven
by hash-verified artefacts.

### 5.2 Reader-role non-bypass (SEC-08 lesson, M24 R1–R3)

- `search_reader` is a non-owner LOGIN role without BYPASSRLS (measured:
  `provision_search_reader` creates it without bypass attributes) with
  **column-level** SELECT grants (`search.py` `_SEARCH_JOB_COLUMNS`
  discipline). New skill columns are simply absent from its grants; its
  only skill-shaped read surface is `match_eligible_job` +
  dictionary/weights SELECT policies. Direct base-table reads of
  restricted evidence by the reader role are permission errors, proven
  by M24 R1 assertions.
- **No provenance-critical state in GUCs:** epoch servability, approval
  folds and provenance state are read from tables inside query
  snapshots. The only `SET LOCAL` in the match path is
  `statement_timeout='2s'` (freeze §5). M24 R2 inventories GUCs.
- Epoch/approval tables carry no secret material; cursor keys live in
  Track F provisioning (DEP-C-21), never in DB rows, logs or evidence.
- Hosted privilege re-proof for the new tables is Track F's register
  dependency (QF-14(a)); hosted posture is not measured here.

### 5.3 `search_tsv_approved` assertion

The generated-column expression (title/company/location only, measured
in `models.py`) is **not modified** by this schema. Gate 3a parity (M24
S2) pins the expression definition; M24 R3 asserts tsvector content of
approved jobs with skills contains no skill labels/aliases. Any future
proposal to add skill text to the vector is a freeze amendment, not a
schema tweak.

---

## 6. Immutability

### 6.1 ID allocation authority

`data/skill_dictionary/build/id_registry.json` is the append-only
allocation authority (11,952 IDs issued at v1, measured; SHA-256 in the
manifest). The DB mirrors it: loader validation asserts (a) every
`skill_dictionary.skill_id` exists in the registry; (b) every registry
entry is either a DB skill or explained by an excluded/deferred artefact
record (mapping audit row with NULL skill, or wave-2 deferral list);
(c) loaded dictionary hash = manifest `dictionary_v1.json` hash. IDs are
never reused or renumbered; excluded concepts keep their issued IDs
forever (release-notes policy, measured).

### 6.2 Triggers (specification)

- `skill_dictionary`: BEFORE DELETE → raise (retirement only). BEFORE
  UPDATE → raise if `skill_id`/`introduced_in` changes; raise if
  `retired_in` moves non-NULL→NULL or to a different value (set-once);
  on `label` change, auto-insert `skill_label_history` row (§1.2) and
  recompute `label_normalized` is **not** done by trigger — the loader
  supplies both (normalization is versioned build logic, not DB logic);
  trigger raises if `label` changes without `label_normalized` changing
  in the same UPDATE (drift guard).
- `skill_dictionary_version`: BEFORE DELETE → raise; activation guard
  (§1.1); status transitions restricted to the §1.1 lifecycle
  (`building→active→superseded→retired`; no backward moves).
- `skill_alias`: BEFORE DELETE → raise (retire via `retired_in`).
  BEFORE UPDATE → raise if `skill_id`/`surface_form_normalized`/
  `normalization_version`/`introduced_in` changes; `retired_in`
  set-once; `review_status` forward-only (0→1→2, no regression).
- `skill_upstream_mapping`: BEFORE DELETE → raise (audit trail). BEFORE
  UPDATE → raise if identity/provenance fields change
  (`source, source_version, upstream_concept_id, skill_id, licence,
  segregation_flag` immutable); `curation_status`/`include_in_seed`
  transitions allowed only `pending_review → accepted/rejected` with
  segregation CHECKs still enforced.
- `skill_weights_epoch`: BEFORE DELETE → raise (audit records retained
  indefinitely). BEFORE UPDATE → raise if fingerprints,
  `eligible_job_count`, `trigger_kind/ref`, `formula_version`,
  `computed_at` change; status transitions only via §3 lifecycle
  (manager CAS updates `WHERE status=:expected`).
- `skill_weights`: BEFORE UPDATE → raise (snapshots immutable while
  servable). BEFORE DELETE → raise unless the parent epoch's status is
  `unsafe` or `retired_at IS NOT NULL` in the same transaction
  (purge-on-transition is the only delete path).
- `skill_label_history`, `skill_approval_record`: append-only BEFORE
  UPDATE OR DELETE → raise (0022 trigger pattern).
- `job`/`job_occurrence` skill columns: no immutability triggers
  (operational state); integrity via CHECKs (§1.6/§1.7) + writer
  discipline (§2.4/§2.6) + M24 P-series proofs.

### 6.3 What "immutable" does not mean

Retirement, label renames, alias review progression and epoch
transitions are all *forward* state changes on retained rows — nothing
in this section prevents curation; it prevents rewriting history.

---

## 7. Migration split alignment (no authoring here)

Per `MIGRATION_DEPENDENCY.md` §2 (adopted): **R-a** = §1.1–§1.5 tables +
indexes + triggers + `intarray` extension + RLS/grants (standalone-safe,
touches no hot table). **R-b** = §1.6/§1.7/§1.9 columns + §1.8 record
table + §1.10 view + §4.1 indexes + grants. R-b depends on R-a
(`skill_dict_version` FKs, GIN opclass). Models + migration land
together with definition-level parity (M24 S2) on PG16+PG17; explicit-
revision upgrade/downgrade/re-upgrade with applied-set assertions;
retired `0018` terminal untouched. Downgrade of R-b drops view, indexes,
columns, record table; downgrade of R-a drops dictionary tables and
triggers (extension drop only if no other consumer — Gate 3a decides
with S3/S6 evidence).

---

## 8. M24 test mapping (design → proof obligations)

| M24 ID | Design element proven |
|---|---|
| S1/S6 | §7 split, explicit-revision cycle, clean downgrade |
| S2 | Every DDL definition in §1/§4 incl. GIN predicate + `search_tsv_approved` expression pin (§5.3) |
| S3 | §4.4 extension ordering + operator qualification |
| S4 | §1.7 `stale` default, §1.9 `restricted_no_retain` default, record-absence = key false (§1.8) |
| S5 | §6.2 immutability triggers + activation guard (§1.1) |
| P1–P12 | §2.4 mutation table (one scenario per path family) + §2.5 lock order + §2.6 CAS |
| E1–E8 (M24) / E1–E11 (W4) | §3.3 suspect/unsafe, §3.5 retention, §3.6 restart contract, differential oracle §2.2 |
| C1–C8 | §3.6 validation order; keyset over `sort_at DESC NULLS LAST, id ASC` (C-4 note) |
| X1–X4 | §1.6 M19 states + claim rules + M-13 lazy materialization equivalence |
| R1–R3 | §5.2 reader non-bypass, GUC inventory, tsvector assertion |

---

## 9. Conflicts found + open decisions

### 9.1 Conflicts / supersessions (visible, per freeze discipline)

- **C-1 (storage, decision required).** Freeze §7/§8 fixed reserve
  3–6 MiB (ceiling ≤8 MiB) and W5 §9's 3–8 MiB envelope are inconsistent
  with bottom-up sizing at **measured** v1 artefact widths: the
  floor-slim fixed total is ≈10.9 MiB estimated, breaching the fixed
  ceiling and, at full coverage, all four displacement ceilings under
  Option A (STORAGE_MODEL §4). This is an estimate supersession by
  measured inputs, not a freeze-text contradiction — but it arms
  M18 stop-and-report. Decision options S1–S4 with numbers:
  STORAGE_MODEL §4.3. Gate 3a measures fixed exactly at dictionary load,
  before any job-side work depends on it.
- **C-2.** W4 §1 sketched df>0-only weight rows; freeze §1/§5 mandates
  zero-df rows. **Freeze wins** (§1.5); W4's smoothing-at-score-time
  reading is superseded. Storage priced with mandatory rows.
- **C-3.** M24 S4 wording ("approval flags default false") vs
  record-derived keys (§1.8): reconciled — absence of records *is* the
  false default; S4 must assert record-absence semantics + §1.7/§1.9
  column defaults. No freeze change needed; test-authoring note.
- **C-4.** `job.sort_at` is `NOT NULL` (measured, `models.py`) while
  freeze §5 requires NULL-aware keyset tests: no schema conflict — the
  keyset predicate is written NULL-aware regardless; the M24 C4 NULL
  block is exercisable only synthetically unless `sort_at` ever becomes
  nullable. Recorded so Gate 3b does not report a phantom failure.
- **C-5.** W5 draft full-width alias/mapping columns + alias trigram GIN
  cannot fit the fixed ceiling at measured widths. This design slims
  within freeze §1 (table set + key properties frozen; W5 column detail
  was a draft): coded alias vocabularies, artefact-canonical column
  drops, label-only trigram, named FK-index exceptions. Each deviation
  is listed where taken (§1.3/§1.4/§4.2) with its re-add price.
- **C-6.** Freeze §3 lists epoch statuses `building/current/superseded/
  unsafe` "+ suspect marking"; §1.5 implements suspect as a status with
  `pre_suspect_status` (W4 semantics). Within freeze wording; recorded
  for Gate 3a parity.
- **C-7.** Hash widths: existing `job.description_hash` is 32 B;
  §1.6/§1.7 truncate occurrence hash + job fingerprint to 16 B. Freeze
  does not specify these widths. Full-width variant breaches the
  marginal ceiling in central sensitivity (STORAGE_MODEL §3) — the
  truncation is load-bearing and named for Gate 3 review.

### 9.2 Open decisions (genuine only; default taken stated)

| ID | Decision | Default taken | Consequence of the alternative |
|---|---|---|---|
| OD-1 | Canonical-origin skill-key strictness (§2.1) | Strict: origin must hold both keys | Lenient (occurrence-keys only): canonical-representative changes alter matchability without an origin-key event; M24 P3 expectations change |
| OD-2 | Fixed-ceiling path (C-1) | S1: build floor-slim design, measure at Gate 3a, stop-and-report; Uzair decision before full-coverage activation | S2/S3 freeze amendments (mapping artefact-only; drop label trigram) or S4 ceiling amendment — STORAGE_MODEL §4.3 |
| OD-3 | Alias trigram GIN re-add | No (label trigram + alias prefix) | +≈6.5 MiB fixed (estimated); picker alias-typo tolerance; forces OD-2 S4 |
| OD-4 | Mapping `upstream_hierarchy_path`/`decision_note` DB residency | Artefact-only (§1.4) | +≈1.0 MiB fixed; DB-resident segregation evidence text |
| OD-5 | Epoch computation snapshot (§3.4) | REPEATABLE READ transaction | Single-statement CTE under READ COMMITTED: equivalent safety, more complex SQL |
| OD-6 | `job_skill_count` generated vs maintained (§1.7) | Generated STORED | Maintained + equality CHECK if Gate 3a parity objects |
| OD-7 | Occurrence claim index (§1.6) + `skill_last_error_code` vocabulary | No claim index; codes owned by extraction workstream | Claim index +≈57 B/job at p=0 (estimated), re-priced before adoption |
| OD-8 | Fingerprint byte layout (§2.6) | v1 layout as specified; freeze at Gate 3a | Any change bumps `fingerprint_version`; old epochs' hashes stay comparable only within version |
| OD-9 | `skill_weights` PK `INCLUDE (weight, df_count)` (§1.5) | No; Gate 4 EXPLAIN decides | +≈0.05 MiB/epoch (estimated) for index-only scoring |
| OD-10 | Pinned-version picker labels (§1.2) | History reconstruction | Current-label-always: simpler, picker under old pin shows renamed labels (W5 open item 8) |

**Skipped / not checked (ponytail):** no DDL was executed and no
disposable-PG measurement was run for this design (Gate 3a owns S1–S6
execution); picker trigram thresholds, epoch-computation latency and
claim-scan costs are Gate 4/5 measurements, not assumed here. Risk
carried: C-1 — the fixed-storage ceiling is predicted breached at
measured artefact widths; the design is buildable and measurable at
Gate 3a, but full-coverage activation needs the OD-2 decision.
