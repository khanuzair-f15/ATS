# PostgreSQL verification

The S1 workflow starts disposable PostgreSQL 16, applies migrations, provisions the column-restricted search reader and runs the offline suite. The database gate compares collection with the expected count, runs every database test twice, rejects skips and compares durable table snapshots. The persistence benchmark and migration reversal checks run separately. Use the existing pull-request or manual workflow after review. All credentials in this procedure belong to the disposable service.

## Change history

- 2026-11-28 (S4-C2.1) — The expected collection is 168 cases. Search can read platform keys/names, approved source identity fields and job cluster membership. CI checks denial of private source configuration.
