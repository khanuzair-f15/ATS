# Gate 1B quota research (B4) — vendor documentation evidence

Official-documentation research for the 78 JobIndex platforms whose numeric
quota was "not measured" or "assumed" in the Gate 1B baseline
(`../gate1b/quota_domain_evidence.md`). Read-only: no vendor contact, no
default changes, no extraction activation. Access date 2026-12-08.

## Inventory

- REPORT.md — consolidated report: coverage vs baseline, safety flags vs the
  0.5 RPS initial default, per-platform findings table, clarification
  requirements summary, method limitations
- quota_research.csv — 78 rows: finding, value+unit, scope, constraint type,
  route applicability, verification class, source URL, quote, safety flag,
  baseline numeric label, clarification-required flag
- groupA_implemented.md — 11 implemented platforms (full detail + quotes)
- groupB_wave1a.md — 11 Wave 1a live-verified platforms
- groupC_outstanding1.md — 21 outstanding ATS platforms
- groupD_outstanding2.md — 35 remaining ATS + job boards

Verification classes: verified-official (numeric limit in official docs
governing the public extraction route) · documented-official (official
throttling/limits stated; numeric/scope/route partial) · assumed ·
not-found (no official numeric limit found — never "no limit exists").
