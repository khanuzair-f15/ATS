# 55 — Candidate preservation package (one approval card)

Status: LANDED 2026-12-10. Branch created from pin; 17
push-files batches (connector size limits); remote head
`e26c5206ceb6557108f203619df214b9093f1007`, sync record at
`40d532e4f60c6442ad2a9293443e674e3fe7a2e5`. Verification:
1616/1616 blobs (1615 manifest-parsed + space-path blob
confirmed equal). Five exclusions (dictionary_v1.json +
4 upstream archives; connector size/UTF-8 limits),
reproducible from pinned downloads + build script.
`main` and `final-backend-integration` unchanged.

## Identity

- Repository: `khanuzair-f15/ATS` (private).
- Target branch: `integration-candidate-2026-12-10` (new
  preservation branch; no merge, no protected-branch change).
- Base: Gate 0 pin `e17b5633cc5d720f7e91a4737274c40c62271520`
  (remote tree fetched and cached: 386 files).
- Candidate local head: recorded at push time in the card
  request (branch `integration-candidate-2026-12-10`).
- Scope: 1,620 files vs pin (1,539 added, 81 modified,
  0 deleted): integrated candidate tree (E+B+D+F+C merges,
  migration chain head 0045, Step 2 verification fixes,
  checkpoint §§63-64, files 49-55).
- Manifest: `CANDIDATE_MANIFEST.txt` in goal files
  (blob SHA per file, computed from local HEAD tree vs pin
  tree; manifest file itself external to the push set).
  Manifest SHA-256 recorded in the card request.
- Secret scan: 12 hits, all explicit test-fixture values
  (test tokens/secrets, fixture api_key, evidence script
  test secret) — no production credentials. Scan pattern:
  password/api_key/secret/token assignments in changed files.

## Verification basis (file 52)

Offline 4,503/4,503; DB PG16 775/776 + PG17 773/776 with all
failures passing quiet targeted re-runs (contended timing);
Gate C 23/23 both engines; E3/E4/E5/DEP-E-I7 pass both
engines; ruff+mypy clean; chain cycle + RLS parity pass.
Verdict: IMPLEMENTATION COMPLETE / INTEGRATION PENDING
(file 54). G5 partial (Gate 5 handoff blocker); S1 not
dispatched.

## Push procedure

1. Re-verify remote HEADs (main `58ba693e…`,
   final-backend-integration `e17b5633…`) and pending-card
   register; no duplicate card.
2. One `push-files` call (raw bytes) creating branch
   `integration-candidate-2026-12-10` from pin base with the
   manifest file set.
3. Verify 100% blobs via `verify_tree.py --ref <new sha>
   --manifest CANDIDATE_MANIFEST.txt`; confirm main and
   final-backend-integration unchanged; record snapshot sync.
4. No merge, PR, workflow dispatch, or deployment.
