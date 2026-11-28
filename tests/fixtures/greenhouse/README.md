# Public Greenhouse listing fixtures

Each directory contains a request, a response and an integrity manifest. The original captures were public GETs to `https://boards-api.greenhouse.io/v1/boards/{tenant}/jobs?content=true`. The two timestamps below are the operator's PowerShell capture boundaries on 2026-11-28 UTC. Curl measured the duration independently.

| Tenant | UTC start | UTC finish | HTTP | Curl seconds | Posts |
|---|---|---|---:|---:|---:|
| figma | 07:57:12.1747447Z | 07:57:13.0584823Z | 200 | 0.716837 | 140 |
| boulevard | 07:57:13.1302749Z | 07:57:13.5448031Z | 200 | 0.351556 | 11 |

The manifests store `raw_body_sha256` over the original response bytes. They also store separate `request_hash` and `response_hash` over sorted-key JSON replay envelopes. `captured_at` is the operator-recorded finish. `previous_fixture_generated_at` is the original envelope-generation time. Original request user agent and wire headers were unavailable. The replay GET uses reconstructed lowercase user-agent and accept headers and a null request body. The response uses the recorded status and reconstructed JSON content type. Raw files are retained separately.

## Publication fixtures and retention

Local evidence includes the original HTTP response bodies and their SHA-256 values. No redistribution grant was identified in the capture records. Keep raw bodies, backups and earlier redacted envelopes private. Only the derived envelopes are proposed for source control. Public posting facts retained per row are the post ID, internal job ID, company name, application URL and published/updated timestamps. The connector derives the source URL from the board and posting ID. Other employer metadata, contacts and authored copy are omitted.

Role titles, locations, office and department labels are synthetic. Office and department array counts are preserved. Every description uses four synthetic, entity-encoded paragraphs with a posting-specific marker and an inert padding comment. Encoded content bytes and connector-normalized description bytes match the original for every posting. Content, compression, HTML complexity and other JSON fields differ, so benchmark results describe this derived workload only. Source links and IDs document a dated capture and do not establish current vacancy status.

Each manifest records the prior private response envelope hash, the derived response envelope hash, the raw-body checksum and byte totals. The prior generation timestamp refers to the private envelope. CI checks replay integrity, record uniqueness, six required fields, synthetic markers and encoded/normalized byte totals. Capture timings describe only the original GETs. Keep logs limited to counts and timing. Review retention of restricted originals under the project policy.
