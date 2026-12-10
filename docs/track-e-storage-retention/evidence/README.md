# Track E raw evidence preservation

## Purpose
Minimum reproducible raw evidence for Track E storage/retention verification, preserved so a GitHub-only clone can recover implementation rationale, measurement basis and remaining tasks (JI-TRACK-E-2026-12-10 §6/§15).

## Responsibilities
Sanitized scripts, result JSON, logs, seeds and reproduction instructions only. No secrets, database dumps, data directories or binaries. Harness clusters (pg16-fresh/pg17-fresh) are rebuilt per ../07-harness-restoration.md and ../08-pg17-harness.md, never preserved as data.

## Files and subfolders
- er01-reproof-va/ — E-R01 VA reservation re-proof (scripts, JSON incl. pre-correction runs, logs)
- change-event-measurement/ — retained change_event measurement (m_event basis)
- maintenance-feasibility/ — REINDEX/VACUUM feasibility measurement
- phase0/ — corpus anatomy (10k/125k, raw + maintained)
- phase1/ — P2 + U-09 rehearsal evidence
- phase2-w1/, phase2-w5/ — Phase 2 verification logs
- phase3/ — S-1 calibration scripts + JSON
- safeguards/ — S-1…S-6 safeguards design
- gate0/, coordination/, codebase-map/ — Gate 0 verification, cross-track coordination, codebase map
- EXECUTION_CHECKPOINT.md — storage evidence execution checkpoint

## Interfaces
Each subfolder README.md gives its reproduction entry point. Scripts target disposable PostgreSQL 16/17 harnesses (ports 55436/55437) with explicit-revision Alembic; DSN guards apply.

## Configuration
Seed 20261128 unless a subfolder states otherwise. NO_PROXY must be sanitized for local runs (bracketed IPv6 entries break httpx).

## Operation
Read-only evidence. Re-run scripts only against disposable databases; never hosted.

## Testing
Evidence supports reports 10/11/13/14/33/34/36 in the parent folder; verdicts live there, not here.

## Dependencies
Parent folder reports + IMPLEMENTATION_CHECKPOINT.md §§40–57.

## Change history
- 2026-12-10: initial preservation (push #12, JI-TRACK-E-2026-12-10 E1).
