# Public Greenhouse listing fixtures

Each directory contains a request, a response and an integrity manifest. The original captures were public GETs to `https://boards-api.greenhouse.io/v1/boards/{tenant}/jobs?content=true`. The timestamps below are the operator's PowerShell capture boundaries on 2026-11-28 UTC. Curl measured the duration independently.

## Fixture Index

| Tenant | Case Name | UTC Start | UTC Finish | HTTP | cURL (s) | Posts | Raw SHA-256 |
|--------|-----------|-----------|------------|------|----------|-------|-------------|
| figma | figma_list | 07:57:12.1747447Z | 07:57:13.0584823Z | 200 | 0.716837 | 140 | `9bcf1c129dc80b51dc3fd855af2d78fd08ade02b547fe97b0aac4e41e07f014f` |
| boulevard | boulevard_list | 07:57:13.1302749Z | 07:57:13.5448031Z | 200 | 0.351556 | 11 | `7fbf47cfcd46836631ee807ae10d453d4473c8e36293a9956473bf61e01acd02` |

## Manifest Fields

| Field | Description |
|-------|-------------|
| `format_version` | Fixture format version (1.0) |
| `platform_key` | Platform identifier (`greenhouse`) |
| `case_name` | Unique case identifier (`figma_list`, `boulevard_list`) |
| `captured_at` | Operator-recorded capture finish timestamp (UTC) |
| `capture_started_at` | Operator-recorded capture start timestamp (UTC) |
| `curl_duration_seconds` | cURL-measured HTTP request duration |
| `http_status` | HTTP response status code (200) |
| `raw_body_sha256` | SHA-256 of original response bytes |
| `request_hash` | SHA-256 of normalized request envelope (sorted keys) |
| `response_hash` | SHA-256 of normalized response envelope (sorted keys) |
| `redacted` | Boolean — sensitive fields redacted per rules below |
| `original_url` | Original request URL |
| `method` | HTTP method (GET) |
| `user_agent` | Request User-Agent (null — reconstructed for replay) |
| `header_provenance` | Note: original wire headers unavailable; reconstructed for replay |
| `fixture_kind` | `capture-derived with synthetic text` |
| `previous_response_hash` | SHA-256 of prior private response envelope |
| `previous_fixture_generated_at` | Timestamp of prior private envelope generation |
| `content_bytes` | Raw response content length (bytes) |
| `normalized_description_bytes` | Connector-normalized description bytes |

## Sanitization Transformations Applied

1. **Query Parameter Redaction:** No sensitive query parameters found (`content=true` preserved)
2. **Header Redaction:** Request headers stored with lowercase keys; original wire headers unavailable, reconstructed replay headers reviewed
3. **JSON Body Redaction:** No sensitive fields (`token`, `key`, `secret`, `password`, `auth`, `access_token`, `refresh_token`, `api_key`, `client_secret`, `client_id`, `authorization`) found in response bodies
4. **Header Key Normalization:** All header keys lowercased for consistent replay matching (httpx lowercases headers)
5. **Accept Header Adjustment:** Fixture request uses `Accept: application/json` to match `ConnectorContext`'s `public_read=True` behavior
6. **Description Text Replacement:** Original employer-authored descriptions replaced with synthetic entity-encoded paragraphs (posting-specific marker + inert padding comment). Encoded content bytes and connector-normalized description bytes match the original for every posting.

Original request User-Agent and original wire headers were unavailable; replay headers were reconstructed and the User-Agent is recorded as null in the manifests. No redistribution grant was identified in capture records.

## Publication Fixtures and Retention

**Publication Restrictions:**

- **Original employer-authored raw captures remain private** — not committed to source control
- **Only derived envelopes with synthetic descriptions are published** to source control
- Public posting facts retained per row: post ID, internal job ID, company name, application URL, published/updated timestamps
- The connector derives the source URL from the board and posting ID: `https://job-boards.greenhouse.io/{board}/jobs/{id}`
- Other employer metadata, contacts, and authored copy are omitted
- Role titles, locations, office and department labels are synthetic (array counts preserved)
- Every description uses four synthetic, entity-encoded paragraphs with a posting-specific marker and an inert padding comment
- Encoded content bytes and connector-normalized description bytes match the original for every posting
- Content, compression, HTML complexity, and other JSON fields differ — benchmark results describe this derived workload only
- Source links and IDs document a dated capture — **do not establish current vacancy status**

**Retention Policy:**
- Raw response bodies and their SHA-256 values retained locally at capture locations
- No redistribution grant identified in capture records
- Keep raw bodies, backups, and earlier redacted envelopes private
- Review retention of restricted originals under project policy

## Integrity Verification

```bash
# Validate all fixture hashes match manifests
python -m tools.replay validate

# Run connector tests with fixtures
pytest tests/connectors/test_greenhouse.py -q

# Run database ingestion tests with fixtures
pytest tests/db/test_greenhouse_ingestion.py -q
```

CI checks:
- Replay integrity (SHA-256 match)
- Record uniqueness (external IDs, job IDs)
- Six required fields present (title, company, description, location, source_url, apply_url)
- Synthetic markers present in descriptions
- Encoded/normalized byte totals match manifest

## Synthetic Fixtures (Preserved)

| File | Purpose |
|------|---------|
| `atlas.json` | Synthetic example — 25 postings |
| `beacon.json` | Synthetic example — 8 postings |

These synthetic fixtures remain unchanged and continue to serve as baseline regression tests.
