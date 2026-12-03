# ADR 0007 — Transient Description Processing & Change Detection

- **Status:** Proposed (design only, not implemented)
- **Date:** 2026-12-02
- **Supersedes:** Parts of ADR 0004 §79-92, ADR 0006 §132-145 (description-based search restriction)
- **Affects:** `job.description_html`, `job.description_text`, `job.search_tsv`, `job_occurrence.raw_payload`, `job_search_tsv_gin` index
- **Prerequisites:** Migration 0015 (Tickets 1+2) applied

---

## Context

Stage I.2 plan proposed removing `description_html`, `description_text`, `search_tsv`, and `raw_payload` columns entirely, with a redesigned change detection that excludes descriptions from `content_hash` and `change_event`. This was rejected because:

1. **Previous descriptions become unreadable** — dropping `description_html` loses the ability to diff against the previous value on the next ingestion cycle.
2. **`search_tsv` depends on `description_text`** — the generated column `to_tsvector(...description_text...)` cannot exist without its source column.
3. **Audit truncation is not a guarantee** — `_audit_value()` truncates at 512 bytes but shorter descriptions would still be persisted verbatim in `change_event`.

---

## Decision

**Process descriptions transiently during extraction. Persist only a description hash for change detection. Drop the four large columns and their index.**

### 1. Transient Description Processing

In `persist_greenhouse_posts()`:

```python
# Parse and sanitize description from upstream
description_html = post.description_html          # transient, not persisted
description_text = unescape(description_html.replace("<br>", "\n"))  # transient

# Use transient values for change detection + content_hash
fields = {
    "title": post.title,
    "company": company,
    "description_html": description_html,        # included in diff + hash
    "location_raw": post.location_raw,
    "apply_urls": _json(post.apply_urls),
    "posted_at": published.isoformat() if published else None,
}
previous = {
    "title": job.title,
    "company": job.company,
    "description_html": job.description_hash,    # compare hash, not full text
    "location_raw": job.location_raw,
    "apply_urls": _json(occurrence.apply_urls or []),
    "posted_at": job.posted_at.astimezone(UTC).isoformat() if job.posted_at else None,
}
```

### 2. Separate Description Hash Column

Add one new column to `job` (in same migration that drops the four columns):

```sql
ALTER TABLE job ADD COLUMN description_hash bytea;  -- NULL = never had description; '' hash = explicitly empty
```

- **NULL** = description never observed (distinguishes from explicitly empty)
- **SHA256 hash of `description_html`** = 32 bytes fixed width
- Populated on every ingestion where description is present
- Index not required (only used for equality check in application code)

### 3. Change Detection Logic

```python
# Detect description change via hash comparison
desc_changed = False
incoming_hash = hashlib.sha256(description_html.encode()).digest() if description_html else None
stored_hash = job.description_hash

if incoming_hash != stored_hash:
    desc_changed = True
    # Emit hash-only change event (no full description persisted)
    events.append((
        job, occurrence, "description_hash",
        stored_hash.hex() if stored_hash else None,
        incoming_hash.hex() if incoming_hash else None
    ))

# Update stored hash
job.description_hash = incoming_hash
```

### 4. Content Hash Semantics

**Preserve existing `content_hash` behavior** — it continues to hash all normalized fields including the transient `description_html`. This ensures:

- Description-only changes increment `last_changed_at`
- Deduplication considers description content
- No silent drift in `content_hash` semantics

```python
fields = {
    "title": post.title,
    "company": company,
    "description_html": description_html,   # transient but included in hash
    "location_raw": post.location_raw,
    "apply_urls": _json(post.apply_urls),
    "posted_at": published.isoformat() if published else None,
}
job.content_hash = hashlib.sha256(_json(fields).encode()).digest()
```

### 5. Search Vector (`search_tsv`)

**Drop `search_tsv` column and `job_search_tsv_gin` index entirely.** 

- `search_tsv` depends on `description_text` which is being dropped
- Public search uses `search_tsv_approved` (approved fields only) exclusively
- Description-based search remains prohibited per ADR 0004/0006
- No replacement index needed

### 6. Migration Sequence (New Migration 0016)

```python
# migrations/versions/0016_transient_descriptions.py
UPGRADE = [
    # 1. Add description_hash column (nullable, for backfill)
    "ALTER TABLE job ADD COLUMN description_hash bytea",
    
    # 2. Backfill description_hash from existing description_html
    #    (only for jobs where description_html != '')
    "UPDATE job SET description_hash = sha256(description_html) "
    "WHERE description_html != ''",
    
    # 3. Drop search_tsv generated column + its GIN index
    "DROP INDEX IF EXISTS job_search_tsv_gin",
    "ALTER TABLE job DROP COLUMN IF EXISTS search_tsv",
    
    # 4. Drop description columns
    "ALTER TABLE job DROP COLUMN IF EXISTS description_text",
    "ALTER TABLE job DROP COLUMN IF EXISTS description_html",
    
    # 5. Drop raw_payload from job_occurrence
    "ALTER TABLE job_occurrence DROP COLUMN IF EXISTS raw_payload",
]

DOWNGRADE = [
    # Best-effort schema rollback only — data NOT restored
    "ALTER TABLE job_occurrence ADD COLUMN IF NOT EXISTS raw_payload jsonb",
    "ALTER TABLE job ADD COLUMN IF NOT EXISTS description_html text NOT NULL DEFAULT ''",
    "ALTER TABLE job ADD COLUMN IF NOT EXISTS description_text text NOT NULL DEFAULT ''",
    "ALTER TABLE job ADD COLUMN IF NOT EXISTS search_tsv tsvector "
    "GENERATED ALWAYS AS (to_tsvector('english', "
    "coalesce(title, '') || ' ' || coalesce(company, '') || ' ' || "
    "coalesce(city_raw, '') || ' ' || coalesce(region_raw, '') || ' ' || "
    "coalesce(description_text, ''))) STORED",
    "CREATE INDEX IF NOT EXISTS job_search_tsv_gin ON job USING gin (search_tsv)",
    "ALTER TABLE job DROP COLUMN IF EXISTS description_hash",
]
```

### 7. Application Code Changes

| File | Change |
|------|--------|
| `src/jobindex/db/models.py` | Add `description_hash: Mapped[bytes | None] = mapped_column(LargeBinary)`; remove `description_html`, `description_text`, `search_tsv`, `raw_payload` |
| `src/jobindex/db/greenhouse_ingestion.py` | Implement transient processing + description_hash logic (see above) |
| `src/jobindex/db/search.py` | No change — already uses `search_tsv_approved` exclusively |
| `scripts/benchmark/generate_dataset.py` | Remove COPY columns for dropped fields; add `description_hash` to job COPY |

### 8. ADR Amendments

**ADR 0004 §79-92 (Performance impact of not using search_tsv):** Replace with:

> "The `search_tsv` generated column and its GIN index have been removed. Public keyword search uses the approved-field-only `search_tsv_approved` vector exclusively. Description-based search is unavailable pending content-policy approval and a future ADR."

**ADR 0006 §132-145 (Description-based search restriction):** Replace with:

> "Description-based keyword search (`q`) is not implemented. The `search_tsv` generated column (which included `description_text`) and its GIN index have been removed. A separate content-policy approval and ADR are required before any description text is indexed or matched. Ordinary keyword searches continue to match against approved fields only (title, company, structured location, raw location)."

---

## Consequences

### Positive
- **Storage**: ~71.6 MB synthetic savings (search_tsv 48.6 MB + job_search_tsv_gin 23 MB) + production-scale description/raw_payload elimination (~15 GB)
- **Change detection preserved**: Description changes still detected via hash comparison, `last_changed_at` updated, `content_hash` semantics unchanged
- **Audit safe**: No full descriptions in `change_event` — only 32-byte hashes
- **Distinguishes NULL vs empty**: `description_hash` NULL = never observed; hash of '' = explicitly empty

### Negative
- **One extra column**: `description_hash` (32 bytes/row) — negligible
- **Backfill required**: Existing jobs need `description_hash` populated from current `description_html`
- **Downgrade loses data**: Cannot restore descriptions from hashes

---

## Verification Plan

1. **Migration 0016** applies cleanly on disposable database
2. **Backfill** correctly populates `description_hash` for existing jobs
3. **Ingestion** detects description changes via hash comparison
4. **Change events** emit hash-only values for `description_hash` field
5. **Content hash** includes transient description_html (verify `last_changed_at` updates on description-only change)
6. **Search** continues to use `search_tsv_approved` exclusively
7. **Schema parity** test updated for new/removed columns
8. **All existing tests** pass (greenhouse ingestion, search, invariants)

---

## Capacity Projection (Corrected)

| Stage | Job Heap | Job Indexes | Occ Heap | Occ Indexes | Total | Jobs @ 400 MB |
|-------|----------|-------------|----------|-------------|-------|---------------|
| Baseline (measured) | 692 MB | 479 MB | 350 MB | 288 MB | 1,809 MB | — |
| After 0015 (T1+T2) | 675 MB | 456 MB | 286 MB | 288 MB | 1,705 MB | ~114K |
| After 0016 (T3) | ~330 MB | ~433 MB | ~286 MB | ~288 MB | ~1,337 MB | ~174K |

**Key corrections:**
- 400 MB budget = 400 MiB (not MB) — PostgreSQL reports in MiB
- Column drops don't immediately reclaim heap space — requires `VACUUM FULL` or `pg_repack` (not executed here)
- Capacity is theoretical linear extrapolation from 500K benchmark; actual measurement required