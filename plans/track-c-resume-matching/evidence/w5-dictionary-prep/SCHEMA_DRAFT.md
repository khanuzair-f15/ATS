# Dictionary Provenance Schema — DDL Draft for Gate 1 Freeze (W5)

**Prompt:** JI-PROMPT-2026-12-08-05 · **Requirements:** M4 (dictionary + mapping
provenance), M16 (weights per `(dict_version, weights_epoch)`), M22 (revocation-safe
epochs), M17 (RLS/grants posture), M18 (storage sizing), R2/R3, O2/O3
**Status:** TEXT DRAFT ONLY — not executed, no migration authored, no revision
number claimed (M14 central reservation governs numbering at Gate 3). Table/column
names are freeze candidates; Gate 1 confirms them against the existing schema
naming conventions and checks for collisions.

Design summary:

- JobIndex-owned **immutable int32 skill IDs**, allocated by the repository
  dictionary build (append-only registry), never reused; retirement is a flag +
  version stamp, never a delete.
- Dictionary is **versioned** (`skill_dictionary_version` registry); skills and
  aliases carry introduced/retired version stamps so any pinned version's visible
  set is reconstructible (M16 session pinning).
- **Weights** live per `(dict_version, weights_epoch)` with an epoch registry
  carrying status and input fingerprint (M16/M22). Integer weights only
  (IDF×1000, frozen formula at Gate 1).
- **Upstream mapping** is the licence provenance record (M4 fields) and the
  segregation enforcement point: flagged (transversal CC BY-SA / ISCO-derived)
  concepts are recorded as excluded audit rows and can never hold a skill ID.
- **Aliases** are versioned surface forms with match modes; ambiguous forms are
  `context_required` and hand off to extractor context rules (CURATION_PLAN.md).
- Runtime app role is **read-only** on all dictionary tables; only the seed
  loader (migration/build role) writes. RLS enabled deny-by-default if the tables
  land in an exposed schema (M17).

---

## 1. Dictionary version registry

```sql
create table skill_dictionary_version (
    dict_version        integer primary key,
    status              text not null
                        check (status in ('building', 'active', 'superseded', 'retired')),
    esco_version        text,          -- e.g. '1.2.1'; null only if a version ever drops ESCO (not planned)
    onet_version        text,          -- e.g. '31.0'; pinned at download (D-3(b))
    build_manifest_sha256 text not null,  -- hash of the repository dictionary build artefact
    normalization_version smallint not null,  -- surface-form normalization spec version (see §5)
    created_at          timestamptz not null default now(),
    activated_at        timestamptz,
    superseded_at       timestamptz,
    notes               text,
    check (dict_version > 0),
    check (status <> 'active' or activated_at is not null)
);

-- exactly one active version at any time
create unique index skill_dictionary_version_one_active
    on skill_dictionary_version (status)
    where status = 'active';
```

`dict_version` values are allocated sequentially by the dictionary build and never
reused. A version moves `building → active → superseded`; `retired` is for a
version withdrawn from session pinning (cursors naming it return 400 per M16).
Superseded versions remain readable while sessions may pin them; retirement policy
(how long a superseded version stays pinnable) is a Gate 1 freeze item.

## 2. Dictionary entries (skills)

```sql
create table skill_dictionary (
    skill_id            integer primary key,          -- JobIndex-owned int32, immutable
    label               text not null,                -- canonical display label (JobIndex-curated)
    label_normalized    text not null,                -- normalized label for picker search
    domain              text not null
                        check (domain in ('technology', 'cross_domain', 'other')),
    wave_introduced     smallint not null,            -- curation wave (R2)
    introduced_in       integer not null references skill_dictionary_version (dict_version),
    retired_in          integer references skill_dictionary_version (dict_version),
    is_retired          boolean not null default false,
    retired_reason      text
                        check (retired_reason in ('merged', 'split', 'duplicate',
                                                  'out_of_scope', 'quality', 'other')),
    merged_into_skill_id integer references skill_dictionary (skill_id),
    created_at          timestamptz not null default now(),
    check (skill_id > 0),
    check (is_retired = (retired_in is not null)),
    check (retired_in is null or retired_in > introduced_in),
    check (merged_into_skill_id is null or merged_into_skill_id <> skill_id),
    check (merged_into_skill_id is null or is_retired)
);
```

Visibility rule (used by picker and match validation under a pinned version `v`):
a skill is visible in `v` iff `introduced_in <= v and (retired_in is null or
retired_in > v)`. M16 validation: a user skill retired in the pinned version
returns 400; a skill introduced after the pinned version is unknown to that
session (400).

### 2.1 ID allocation and immutability enforcement

- **Allocation authority:** the repository dictionary build. The build maintains an
  append-only ID registry file (skill_id → concept key) in the repository; new
  skills take `max(issued) + 1` upward; IDs of retired skills stay issued forever.
  The database is loaded with explicit IDs by the seed loader. A sequence
  (`skill_id_seq`) is created as a backstop and set to `max(skill_id) + 1` after
  each load so an accidental default insert can never collide or reuse.
- **No reuse, enforced three ways:** (1) primary key + append-only registry;
  (2) `BEFORE DELETE` trigger on `skill_dictionary` raises — retirement only;
  (3) runtime app role has no INSERT/UPDATE/DELETE privilege on dictionary tables
  (§6), so only the seed loader can write, and the loader is build-artefact-driven.
- **Immutability trigger (draft):** `BEFORE UPDATE` raises if `skill_id` or
  `introduced_in` changes; raises if `retired_in` moves from non-null to null or
  to a different value (retirement is set-once; un-retiring requires a new skill
  ID); label changes write a `skill_label_history` row in the same statement.

```sql
create table skill_label_history (
    skill_id     integer not null references skill_dictionary (skill_id),
    dict_version integer not null references skill_dictionary_version (dict_version),
    old_label    text not null,
    new_label    text not null,
    change_reason text,
    changed_at   timestamptz not null default now(),
    primary key (skill_id, dict_version, changed_at)
);
```

Label renames do not change identity (stored evidence holds IDs only), but they
are versioned so picker behaviour under a pinned version is explainable.

### 2.2 Picker indexes (O2)

```sql
-- exact / prefix lookup on normalized label
create index skill_dictionary_label_norm_idx
    on skill_dictionary (label_normalized text_pattern_ops);

-- fuzzy picker search (pg_trgm, reusing existing patterns per O2)
create index skill_dictionary_label_trgm_idx
    on skill_dictionary using gin (label_normalized gin_trgm_ops);

-- visible-set scans per pinned version
create index skill_dictionary_visibility_idx
    on skill_dictionary (introduced_in, retired_in);
```

Picker query shape (contract level): normalized prefix match first, trigram
similarity fallback, restricted to the pinned version's visible set, deterministic
order (`label_normalized, skill_id`), keyset-paginated. Trigram threshold and
result cap are Gate 4 contract items; index choice is verified by
`EXPLAIN (ANALYZE, BUFFERS)` in Gate 4 (M21 discipline), not assumed here.

## 3. Rarity weights — epochs and weight rows (M16/M22)

```sql
create table skill_weights_epoch (
    weights_epoch     integer primary key,   -- globally monotonic, sequence-allocated
    dict_version      integer not null references skill_dictionary_version (dict_version),
    status            text not null
                      check (status in ('building', 'current', 'superseded', 'unsafe')),
    formula_version   text not null,         -- smoothing/IDF formula identifier frozen at Gate 1
    input_fingerprint text not null,         -- hash over eligible-set identity + dict_version (M22)
    eligible_job_count integer not null check (eligible_job_count >= 0),  -- df denominator (M16)
    computed_at       timestamptz not null default now(),
    superseded_at     timestamptz,
    unsafe_at         timestamptz,
    unsafe_reason     text,                  -- revocation/eligibility event reference (M22)
    unique (dict_version, weights_epoch)
);

create unique index skill_weights_epoch_one_current
    on skill_weights_epoch (dict_version)
    where status = 'current';

create table skill_weights (
    dict_version  integer not null,
    weights_epoch integer not null,
    skill_id      integer not null references skill_dictionary (skill_id),
    df_count      integer not null check (df_count >= 0),
    weight        integer not null check (weight >= 0),   -- IDF x 1000, integer only (M16)
    primary key (dict_version, weights_epoch, skill_id),
    foreign key (dict_version, weights_epoch)
        references skill_weights_epoch (dict_version, weights_epoch)
);
```

Coordination with M16/M22:

- `df_count` counts distinct canonical, open, two-key-eligible, provenance-current
  jobs whose derived union contains the skill under `dict_version`; the denominator
  is `eligible_job_count` (eligible canonical jobs with extraction success under
  that version). Restricted/closed/non-canonical/failed/outdated evidence
  contributes nothing (M16).
- Every skill visible in `dict_version` has a weight row in every servable epoch,
  including `df_count = 0` skills: zero-df user skills still count in `user_w`
  (M16), so their weight is the smoothed value defined by the Gate-1-frozen
  formula — never a missing row, never NULL.
- **Epoch invalidation (M22):** any eligibility-affecting event that would alter a
  df count or the denominator marks the affected epoch `unsafe` and a new epoch is
  computed; a live epoch is never mutated. Sessions pin `(dict_version,
  weights_epoch)`; a cursor naming an unsafe epoch fails closed with the restart
  error. New sessions pin the `current` epoch.
- **Unsafe-epoch retention:** the epoch registry row is retained permanently as
  the audit record (fingerprint + timestamps + reason). Weight rows of an unsafe
  epoch are deleted in the same maintenance transaction that marks it unsafe, so
  restricted-influenced weights cannot be served or replayed. Servable epochs:
  `current` plus superseded epochs inside the Gate-1-frozen session window.
- Weight lookup at match time is a primary-key lookup by
  `(dict_version, weights_epoch, skill_id)` for at most 200 user skills plus the
  scored candidates' skills; no additional index is drafted. Gate 4 verifies the
  scoring join shape with EXPLAIN evidence (M21).

## 4. Upstream mapping — licence provenance and segregation (M4)

```sql
create table skill_upstream_mapping (
    mapping_id         bigint generated always as identity primary key,
    source             text not null
                       check (source in ('esco', 'onet', 'jobindex')),
    source_version     text not null,        -- '1.2.1' | '31.0' | dict_version for coined
    upstream_concept_id text,                -- ESCO concept URI/id; O*NET element key; null if coined
    upstream_label     text,                 -- verbatim upstream label at pin; null if coined
    upstream_hierarchy_path text,            -- ESCO hierarchy breadcrumb at pin (segregation evidence)
    skill_id           integer references skill_dictionary (skill_id),
    include_in_seed    boolean not null default true,
    modification_type  text not null
                       check (modification_type in (
                           'verbatim_label',      -- upstream label adopted unchanged
                           'label_adapted',       -- label edited (case/disambiguation/shortening)
                           'merged',              -- this concept merged with others into skill_id
                           'split',               -- this concept split; skill_id is one part
                           'alias_only',          -- concept contributes aliases, label coined/adapted
                           'coined'               -- JobIndex-original, no upstream text
                       )),
    modification_note  text,
    licence            text not null
                       check (licence in ('CC-BY-4.0', 'CC-BY-SA-4.0', 'JobIndex-original')),
    segregation_flag   text not null default 'none'
                       check (segregation_flag in (
                           'none',
                           'transversal_cc_by_sa',
                           'isco08_derived',
                           'other_share_alike'
                       )),
    curation_status    text not null default 'pending_review'
                       check (curation_status in ('accepted', 'rejected', 'pending_review')),
    decision_note      text,
    decided_at         timestamptz,
    created_at         timestamptz not null default now(),

    -- provenance coherence
    check ((source = 'jobindex') = (upstream_concept_id is null)),
    check ((source = 'jobindex') = (licence = 'JobIndex-original')),
    check (modification_type <> 'coined' or source = 'jobindex'),
    -- segregation is fail-closed at the schema level (D-3(c)/(d)):
    -- a flagged concept can never be included and can never hold a skill ID
    check (segregation_flag = 'none' or include_in_seed = false),
    check (segregation_flag = 'none' or skill_id is null),
    check (licence <> 'CC-BY-SA-4.0' or include_in_seed = false),
    -- included rows must resolve to a skill; excluded rows must not
    check (include_in_seed = (skill_id is not null)),
    unique (source, source_version, upstream_concept_id, skill_id)
);

create index skill_upstream_mapping_skill_idx
    on skill_upstream_mapping (skill_id);
create index skill_upstream_mapping_concept_idx
    on skill_upstream_mapping (source, source_version, upstream_concept_id);
create index skill_upstream_mapping_segregated_idx
    on skill_upstream_mapping (segregation_flag)
    where segregation_flag <> 'none';
```

Notes:

- M4 provenance fields are all present: source, source version, upstream concept
  identifier, upstream label, JobIndex int32 ID, modification type, licence —
  plus segregation flag, hierarchy-path evidence and curation decision fields.
- **No ISCO code column exists** (D-3(d): no ISCO-08 codes/titles carried).
  ISCO derivation is recorded only as the segregation flag + hierarchy evidence +
  decision note.
- One upstream concept may map to several skills (`split`) and several concepts to
  one skill (`merged`); the unique constraint is per (concept, skill) pair.
- Excluded concepts (transversal, ISCO-derived, rejected in curation) are kept as
  rows with `include_in_seed = false, skill_id = null` — the audit trail proving
  what was excluded and why. They never reach `skill_dictionary`.
- Lifting the segregation CHECKs (e.g. a future decision to accept share-alike
  material) requires a named amendment and a deliberate constraint change —
  friction by design.
- `upstream_hierarchy_path` stores the ESCO broader-concept breadcrumb at the pin
  (concept identifiers, not ISCO titles), which is the evidence the transversal
  classification ran on (CURATION_PLAN.md §5).

## 5. Aliases / surface forms

```sql
create table skill_alias (
    alias_id        bigint generated always as identity primary key,
    skill_id        integer not null references skill_dictionary (skill_id),
    surface_form    text not null,           -- as curated, original case/punctuation
    surface_form_normalized text not null,   -- under normalization_version (see below)
    normalization_version smallint not null,
    alias_type      text not null
                    check (alias_type in ('canonical_label', 'synonym', 'abbreviation',
                                          'spelling_variant', 'inflection',
                                          'punctuation_variant', 'legacy_name')),
    match_mode      text not null default 'token'
                    check (match_mode in ('token', 'ngram',
                                          'exact_case_sensitive', 'context_required')),
    context_rule_ref text,                   -- extractor context-rule id when context_required
    alias_source    text not null
                    check (alias_source in ('esco_alt_label', 'onet', 'jobindex_curated',
                                            'v1_calibration_feedback')),
    introduced_in   integer not null references skill_dictionary_version (dict_version),
    retired_in      integer references skill_dictionary_version (dict_version),
    review_status   text not null default 'auto_generated_pending'
                    check (review_status in ('auto_generated_pending',
                                             'single_reviewed', 'double_reviewed')),
    curated_by      text,
    created_at      timestamptz not null default now(),
    check (retired_in is null or retired_in > introduced_in),
    check (match_mode <> 'context_required' or context_rule_ref is not null)
);

-- one active row per (normalized form, skill) per normalization version
create unique index skill_alias_active_unique
    on skill_alias (surface_form_normalized, skill_id, normalization_version)
    where retired_in is null;

create index skill_alias_skill_idx on skill_alias (skill_id);
create index skill_alias_norm_idx on skill_alias (surface_form_normalized);
create index skill_alias_trgm_idx
    on skill_alias using gin (surface_form_normalized gin_trgm_ops);
```

Normalization spec (Gate 1 freeze candidate, coordinated with the extractor
workstream — the extractor's tokenization must produce exactly these forms):
Unicode NFKC, case-folding to lowercase, whitespace collapse, hyphen/underscore
treated as space, surrounding punctuation stripped per a frozen punctuation table
that preserves intra-token `+`, `#`, `.` where they are part of the form (`c++`,
`c#`, `.net`). The spec is versioned (`normalization_version`); changing it
requires re-normalizing all rows under a new version and a `dict_version` bump.

Ambiguity rule (build-verified, §7 Q6): if one normalized form maps to more than
one skill, every active row for that form must be `context_required` (or the form
is stoplisted and all rows retired). `exact_case_sensitive` exists for forms whose
capitalisation is the signal in original text (e.g. `Go`); the extractor evaluates
those against pre-normalization tokens (CURATION_PLAN.md §3.3 handoff).

Extractor loading: the alias set for a `dict_version` is exported by the build
into the token/ngram hash structure (4.81 ms/job measured design, prompt §2.1).
Draft recommendation: repository dictionary files are canonical; these tables are
the loaded projection; at startup the extractor loads the active version's aliases
and verifies the loaded set's hash against `build_manifest_sha256`. The
canonical-source choice is a Gate 1 decision (open item).

## 6. Privileges and RLS posture (M17)

- Dictionary tables are reference data. Draft posture for Gate 1: tables live in
  the application schema; **RLS enabled with no policies** (deny-by-default) if
  that schema is API-exposed, per M17; the application role receives `SELECT`
  only; the seed-loader/migration role receives `INSERT/UPDATE` (never `DELETE`
  on `skill_dictionary` — trigger-enforced as well); `anon`/`authenticated`
  receive nothing. Hosted privilege re-proof for the new tables is Track F's
  register dependency before any hosted adoption.
- Grants/RLS are recorded in the Gate 1 architecture record; hosted posture is
  **not measured** (no hosted access under -05).

## 7. Segregation verification queries (build gate)

Run at every dictionary build; the build **fails** if Q1–Q3 or Q6 return non-zero.
Results are recorded in the build manifest and release notes (LICENCE_ARTEFACTS.md
§4). `:v` is the `dict_version` being built.

```sql
-- Q1: zero share-alike / segregated material behind any skill visible in :v
select count(*)
from skill_upstream_mapping m
join skill_dictionary s on s.skill_id = m.skill_id
where s.introduced_in <= :v and (s.retired_in is null or s.retired_in > :v)
  and (m.licence = 'CC-BY-SA-4.0' or m.segregation_flag <> 'none');
-- expected: 0

-- Q2: every skill visible in :v has at least one included provenance row
--     under an allowed licence
select count(*)
from skill_dictionary s
where s.introduced_in <= :v and (s.retired_in is null or s.retired_in > :v)
  and not exists (
      select 1 from skill_upstream_mapping m
      where m.skill_id = s.skill_id and m.include_in_seed
        and m.licence in ('CC-BY-4.0', 'JobIndex-original')
        and m.segregation_flag = 'none');
-- expected: 0

-- Q3: no included mapping row points at a skill not visible in :v
--     (provenance/visibility coherence)
select count(*)
from skill_upstream_mapping m
join skill_dictionary s on s.skill_id = m.skill_id
where m.include_in_seed
  and not (s.introduced_in <= :v and (s.retired_in is null or s.retired_in > :v));
-- expected: 0

-- Q4: transversal classification actually ran (audit evidence, must be > 0
--     when the ESCO seed is ingested; exact count recorded in the manifest)
select count(*) from skill_upstream_mapping
where segregation_flag = 'transversal_cc_by_sa' and not include_in_seed;

-- Q5: no occupation-pillar or ISCO-derived material included
select count(*) from skill_upstream_mapping
where include_in_seed and segregation_flag = 'isco08_derived';
-- expected: 0 (also enforced by CHECK)

-- Q6: no ambiguous normalized form is matchable without context
select count(*) from (
    select surface_form_normalized
    from skill_alias
    where retired_in is null
    group by surface_form_normalized
    having count(distinct skill_id) > 1
       and bool_or(match_mode <> 'context_required')
) ambiguous;
-- expected: 0
```

Q1 is the wave-1 zero-share-alike proof: every skill a user can pick or match
under the pinned version traces only to CC BY 4.0 or JobIndex-original provenance
with no segregation flag. Q4 proves the exclusion machinery engaged (a Q1 of 0
with a Q4 of 0 would mean classification never ran — treated as build failure
when the ESCO seed is present).

## 8. Interface columns owned by the Gate 3 schema workstream (coordination note)

W5 does not draft job/occurrence DDL; the following names are proposed so the
Gate 3 schema workstream and W5 freeze one vocabulary (M17/M19 fields):

- Occurrence evidence: `skill_ids int[]`, `skill_dict_version integer`,
  extraction state + attempt metadata (`attempt_count`, `last_error_class`,
  `next_retry_at`), M23 permission-basis state.
- Canonical job: derived `skill_ids int[]`, `skill_dict_version`,
  `skill_provenance_state`, provenance epoch, recompute input fingerprint.
- No occurrence skill GIN (prompt §2.3 Gate 1 default); partial GIN on the job
  derived array only.

Array elements are `skill_dictionary.skill_id` values; referential integrity for
array elements is enforced by the extractor/loader writing only IDs visible in
the occurrence's `skill_dict_version` (PostgreSQL cannot FK array elements) —
Gate 3 adds a validation test proving no stored ID is outside the dictionary.

## 9. Storage sizing inputs for M18

All figures **estimated**; M18 measures on disposable PG16/PG17 with matched
columns. Row-count envelopes:

| Table | Wave 1 (estimated) | Full ESCO-scale (estimated) | Basis |
|---|---|---|---|
| `skill_dictionary` | 4,000–7,000 | ≤13,939 + O*NET-only + coined (cap 50,000 per R3) | ESCO 13,939 total (prompt §2.1); wave-1 subset per CURATION_PLAN.md §2; O*NET distinct technologies counted at Gate 2 |
| `skill_alias` | 10,000–30,000 | 40,000–80,000 | 2–5 active forms per skill average, estimated; measured at build |
| `skill_upstream_mapping` | 6,000–10,000 (incl. excluded audit rows) | 16,000–22,000 | ~1–1.3 rows per skill + transversal/ISCO excluded rows |
| `skill_weights` | rows per epoch = visible skills (4,000–7,000) | ≤50,000 per epoch | retained servable epochs: current + session window (Gate 1) |
| `skill_label_history` | small (renames only) | small | — |
| `skill_dictionary_version` / `skill_weights_epoch` | tens | hundreds | one row per version/epoch |

Fixed-overhead estimation method (for the M18 protocol): per table,
`bytes ≈ rows × (24 B tuple header + null bitmap + Σ column widths) + Σ index
bytes`, with text widths taken from the actual build artefact (mean label/alias
lengths measured at build) and index bytes measured by `pg_relation_size` after a
disposable load — never from this model. Planning envelope from the model:
dictionary heap + btree indexes ≈ 2–4 MiB at wave-1 scale; trigram GIN indexes
≈ 1–3 MiB; weights ≈ 0.3 MiB per retained epoch at wave-1 scale. Total fixed
overhead planning range **3–8 MiB estimated**, consistent with the prompt §2.3
estimate (3–6 MiB, not measured) and the Track E interim reserve (174–182 B/job +
3–6 MiB fixed). M18 reports the realized fixed bytes separately from B/job (M8)
with amortization at 100K/125K/200K corpora (5 MiB ≈ 42 B/job equivalent at 125K,
for scale only — never folded into the marginal B/job figure).

Growth drivers M18 must capture: retained weights epochs (bounded by the M22
retention rule), alias accumulation across waves, mapping audit rows for excluded
concepts, and label-history rows. None scales with job count; all are fixed
overhead.

## 10. Open items for Gate 1

1. Confirm table/column names against existing schema conventions; check
   `skill_dictionary` etc. for collisions.
2. Superseded-version pinnability window and `retired` transition policy (M16).
3. Weights smoothing formula + zero-df weight value (M16 freeze); `formula_version`
   vocabulary.
4. Normalization spec freeze with the extractor workstream (punctuation table,
   `+`/`#`/`.` handling) and `normalization_version` bump procedure.
5. Canonical dictionary source: repository files (draft recommendation) vs
   database; extractor load + manifest-hash verification procedure.
6. Picker contract parameters: trigram threshold, prefix-first ordering, result
   cap (Gate 4 verifies with EXPLAIN evidence).
7. `domain` vocabulary beyond wave 1 (wave-2 domains) — extend CHECK or move to a
   lookup table (draft keeps CHECK; revisit if domains proliferate).
8. Whether `skill_label_history` needs per-version label snapshots for pinned
   picker reconstruction (draft: history rows suffice; picker under an old pin
   shows current label — decide explicitly).
