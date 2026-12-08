# Licensing / activation requirements checklist

Sources verified at Gate 1 (D-3): ESCO v1.2.1 under CC BY 4.0 regime;
O*NET 31.0 Database incl. Technology Skills under CC BY 4.0. Licence
snapshots: `data/skill_dictionary/upstream/provenance/licence_snapshots/`.
Credits text: `data/skill_dictionary/credits/CREDITS.md`.

## Licence conditions reviewers and the v2 build must maintain

- [ ] **ESCO attribution** retained: "This service uses the ESCO
  classification of the European Commission", CC BY 4.0 licence link,
  ESCO copyright-notice link, changes indicated (selection, IDs, label
  adaptation, merges/splits, curated aliases, rarity weights).
- [ ] **Transversal exclusion maintained**: the 454 ESCO transversal
  (CC BY-SA) concepts excluded in v1 stay excluded; no review disposition
  may reintroduce transversal text. Any future transversal use needs a
  separate share-alike decision.
- [ ] **No ISCO-08 codes/titles** carried (14 ISCO-screen-flagged concepts
  in v1 stay flagged/excluded per segregation flags).
- [ ] **ESCO occupation concepts not included** (skills only, as v1).
- [ ] **O*NET attribution** retained: USDOL/ETA credit, CC BY 4.0 link,
  modified-use statement ("JobIndex has modified all or some of this
  information. USDOL/ETA has not approved, endorsed, or tested these
  modifications"), O*NET® trademark line, licence link. Downloadable
  database files only (31.0 pinned).
- [ ] **Coined skills** (20) carry JobIndex-original provenance with no
  upstream text reproduced; review confirms each coinage note.
- [ ] Per-alias provenance (source, version, upstream id, licence,
  modification type) survives into v2 for every retained alias; retired
  aliases keep registry history (IDs append-only, never reused).

## Activation gate (all required; currently none satisfied beyond build)

1. Critical set (467 + 7 stoplist) double-reviewed per protocol, κ ≥ 0.60
   per class (or class re-reviewed until measured).
2. Routine-alias QA disposition per the resourcing option Uzair selects
   (full review, or sample-based disposition with recorded risk
   acceptance — see `../resourcing/`).
3. Dictionary v2 rebuilt from dispositioned data; build gates Q1–Q6 pass;
   activation verdict flips only when pending-review aliases in included
   skills = 0 under the selected disposition policy.
4. Credits/attribution artefacts re-verified against the v2 build;
   release notes record changes from v1.
5. Activation remains a separate approval; this checklist passing does
   not itself activate the dictionary, and extraction activation stays
   gated by V1/V6 launch criteria and M23 permissions (0 permitted real
   classes at v1).
