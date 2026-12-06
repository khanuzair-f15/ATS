# certs/

Supabase CA certificate bundle for Vercel Preview (Phase G G6, decision
B1: bundle the official Supabase CA certificate and retain full
verify-full certificate and hostname verification).

## Contents

- `prod-ca-2021.crt` — the official Supabase CA certificate
  (verify-full PASS 2026-12-05 from the operator's Windows machine,
  source copy `C:\Users\khanu\Downloads\prod-ca-2021.crt`; inserted
  2026-12-06 from Supabase's official distribution
  `https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt`).
  This is a public CA certificate, not a secret; it is safe in git.

  - SHA-256: `700723581420dd1ac98fd7e9ac529f0ef210eadcaf87fc868a3ad7d114c2f3b7`
  - X.509 SHA-256 fingerprint:
    `80:70:25:AD:50:D4:ED:21:9D:2C:9C:7D:29:9C:00:4F:82:4E:B0:0C:F7:F6:5A:FE:F6:07:D0:7B:72:E6:CA:FA`
  - Subject/issuer: `CN = Supabase Root 2021 CA` (self-signed root),
    valid 2021-04-28 to 2031-04-26.

## How it is consumed

- Preview env `PGSSLROOTCERT=/var/task/certs/prod-ca-2021.crt`
  (branch `final-backend-integration`).
- Database URLs carry `?ssl=verify-full`; asyncpg reads
  `PGSSLROOTCERT` natively and enforces chain + hostname verification
  (mechanism proven 2026-12-05). No application code change is
  required; engines set only timeout `connect_args` and never override
  TLS settings.
- No downgrade to `ssl=require` is permitted.

## Scope note

This verifies the client-to-pooler TLS leg. The pooler-to-database
leg remains plaintext inside the Supabase network (blocker B3);
resolution requires SSL Enforcement under separate authorization and
is never marked PASS from client-side evidence.

## Dependencies and interfaces

- Runtime consumers are the SQLAlchemy/asyncpg engines configured by the
  `JOBINDEX_*_DATABASE_URL` Preview environment variables.
- Vercel bundles repository files under the function root; the configured
  certificate path is therefore `/var/task/certs/prod-ca-2021.crt`.
- This directory has no subdirectories and no code interface. The certificate
  is public trust material only; credentials and private keys must never be
  stored here.

## Validation and replacement

Before a deployment candidate is accepted, confirm the inserted certificate
parses as PEM/X.509, record its SHA-256, and verify the deployed Preview can
establish verify-full connections. Replace it only with a newly downloaded or
operator-verified Supabase CA bundle, then repeat the hash recording and
Preview verification. Never commit a placeholder certificate.

## Change history

- 2026-12-06 (Phase G G6, B1): Created the certificate directory and
  documented the bundled Supabase CA certificate, `PGSSLROOTCERT` interface,
  verify-full requirement, provenance, validation, replacement procedure, and
  B3 scope limitation.
- 2026-12-06 (Phase G G6, B1): Inserted `prod-ca-2021.crt` from Supabase's
  official distribution; SHA-256 and X.509 fingerprint recorded above and
  verified against the operator-verified values before commit. Bundled into
  the `app.py` function via `includeFiles` in `vercel.json`.
