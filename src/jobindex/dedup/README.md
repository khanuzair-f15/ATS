# jobindex.dedup — Blocking, Scoring, Canonical Choice

**Purpose**: Pure duplicate-decision functions over `NormalizedPosting`
(contract C-3). Dedup never deletes occurrences; ingestion uses these
decisions to assign `job.cluster_id`, `job.is_canonical`, and
`job.merged_into_job_id`.

**Responsibilities**:
- `title_fingerprint(title)` — order-insensitive normalized title tokens
- `blocking_key(n)` — `company_normalized` + title fingerprint candidate key
- `match_score(a, b)` — blended duplicate likelihood in [0, 1] for ranking
- `is_duplicate(a, b, *, threshold=0.85)` — conservative merge decision
- `title_tokens(title)` / `token_similarity(a, b)` /
  `is_duplicate_with_tokens(a, b, tokens_a, tokens_b)` — V3fix
  token-cached scoring (decision-identical; ingestion tokenizes
  each title once per dedup call and scores through a
  prefix-filtered inverted index)
- `choose_canonical(candidates)` — deterministic canonical-member index
- `CanonicalCandidate` — convenience shape for `choose_canonical` input

## Decision rules

- Different `company_normalized` — or an unknown (empty) company on either
  side — is **never** a duplicate and scores 0.
- Title similarity is token-set Jaccard over fingerprints (case/accent
  folded, `Sr.`→`senior`, roman numerals `II`→`2`, remote/hybrid markers
  and stopwords dropped). Subset titles ("Software Engineer" vs
  "Software Engineer, Backend", similarity 2/3) do not merge at the default
  threshold: precision over recall.
- `is_duplicate` additionally blocks on conflicting country, employment
  type, city (waived when both postings are remote, since hub-city tags
  vary), and remote-vs-onsite status — whenever both sides are known.
- `match_score` starts from title similarity; agreeing country/city/
  employment/remote signals raise it toward 1, conflicting ones scale it
  down. It ranks candidates; `is_duplicate` makes the merge decision.
- `choose_canonical` prefers, in order: live occurrence, earliest
  `first_seen`, richest description, lowest id, lowest index. Candidates
  may be `CanonicalCandidate`, ORM `Job` rows, mappings, or any object
  exposing `id`/`job_id`, `is_live`/`live_occurrence_count`/`status`,
  `first_seen_at`/`first_seen`, and `description_text`/`description_len`.

## Interfaces

```python
from jobindex.dedup import blocking_key, choose_canonical, is_duplicate, match_score

if is_duplicate(existing, incoming):
    canonical_index = choose_canonical(cluster_members)
```

## Dependencies

- `jobindex.normalize.NormalizedPosting` — input type
- `jobindex.db.enums` — `RemoteStatus`, `EmploymentType`
- Standard library (re, unicodedata, dataclasses, datetime)

## Tests

`tests/test_dedup.py` — cross-posted jobs merge, distinct same-company jobs
do not, different companies never merge, canonical choice deterministic
(including under input shuffling). Pure: no DB, no network.
