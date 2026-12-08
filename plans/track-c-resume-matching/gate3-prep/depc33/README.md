# DEP-C-33 stability re-check (Track C, C7)

Re-runs λ < S_skill(1−f) against Track B Gate 4 measured freshness mechanics
(contract v1) and proposes the tiered freshness horizon H for the freeze slot.

- `STABILITY_RECHECK.md` — definitions, verdict per regime, H proposal, D-2 conclusion.
- `stability_model.py` / `stability_results.json` — reproducible model (stdlib; run `python3 stability_model.py`).
- `REGISTER_DELTA.md` — patch-ready register/checkpoint deltas for the parent single-writer.

Labels: B mechanics measured (disposable PG16); change rates assumed; S_skill
simulation/estimated pending DEP-C-32. No hosted behaviour claimed.
