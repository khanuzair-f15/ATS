# Browser-Side Resume Parsing — Research Note (Track C, C6)

**Status:** Research/design only. No frontend implementation is authorized by this note. **Date:** 2026-12-08. **Question:** if a future phase lets users derive skill IDs from their own resume in the browser, how could parsing happen entirely client-side so resume content never leaves the device and only user-confirmed skill IDs are sent?
**Frozen constraints honoured:** manual-first Phase 0 backend only; no permanent storage of resumes, resume text, or user skill arrays anywhere in the design; matching API takes POST-body skill IDs only (≤200, unknown/retired/empty → 400); dictionary is JobIndex-owned (ESCO+O*NET derived, int32 IDs, v1 built but **not activated** — alias review pending); Vercel + Supabase exclusive; deny-by-default; M23 fail-closed; no external LLM APIs.
**Evidence labels:** every substantive claim is labelled `[measured]`, `[estimated]`, `[not measured]`, or `[vendor-claimed]`. "Measured" means a cited source measured it on stated inputs/hardware, or JobIndex measured it — not that it was measured on JobIndex resumes/devices unless said so. Production V1 extraction accuracy is `[not measured]`.

## 0. Executive summary

- Client-only parsing is feasible today for born-digital PDF/DOCX with mature libraries (PDF.js, mammoth.js) and no file upload `[measured — library behaviour, §1]`.
- It is not uniformly reliable: scanned PDFs have no text layer, and multi-column/table layouts degrade reading order `[measured — §1.1]`. Any "upload → skills" flow without mandatory correction would overclaim.
- The privacy win is narrow but real: bytes/text stay in tab memory; only confirmed int32 IDs cross the network. It is lost if any log/analytics/error path captures text, so no-storage must be enforced by architecture + tests, not policy text `[estimated — design judgement]`.
- The hard cost is shipping a browser copy of the dictionary (v1: 21.6 MB JSON `[measured — JobIndex artefact]`) with exact server normalization parity inside a sane bundle budget (§2.2).
- **Recommendation (§5):** manual selection stays Phase 0; browser parsing is a later opt-in suggestion layer with mandatory confirmation, gated on dictionary activation and a measured accuracy baseline.

## 1. Client-only parsing options

All options read a `File`/`ArrayBuffer` from a picker or drag-drop; none needs a network round-trip for the document `[measured — library APIs]`. Parsing must run in a Web Worker (§1.5) so a hostile/pathological file cannot freeze the UI and can be terminated on timeout.

### 1.1 PDF — PDF.js (pdfjs-dist)

PDF.js text extraction is `page.getTextContent()`, returning positioned fragments (`str` + coordinates) that the app must reassemble into reading order `[measured]` [1][2].
- **Strength:** born-digital PDFs (Word/Docs/LaTeX exports) carry a real text layer; extraction reads stored characters rather than guessing `[measured]` [2]. Small-file tests report tens–hundreds of ms `[measured — third-party, Node, 3–4 pages]` [1]. JobIndex-device latency is `[not measured]`. Parsing already runs in PDF.js's own worker `[measured]` [1].
- **Scanned PDFs:** image-only pages return no text (or stray stamps) `[measured]` [1][2]. Per-page detection (non-whitespace count below a threshold) is required, and thresholds misfire — a scan with >20 stray characters can pass as born-digital `[measured — third-party tool]` [2]. Remedy is OCR (§1.4) or an honest "could not read — enter manually" fallback.
- **Reading order is reconstructed:** PDFs store glyphs at coordinates; line/column assembly depends on spacing thresholds and paint order ≠ reading order `[measured]` [3]. Two-column resumes, sidebars, tables, and skill tag-clouds are exactly where reassembly interleaves/drops skills `[estimated from mechanism; JobIndex failure rate not measured]`.
- **Font/encoding gaps:** text depends on ToUnicode maps/encodings/embedded tables; unexplained glyphs are unmapped, and RTL/vertical/legacy encodings are partly handled `[measured — third-party comparison]` [4]. Expect occasional garbled words in designed templates `[estimated]`. Stored form values vs redrawn appearances can also diverge `[measured]` [4] (minor for resumes).
- **Size:** pdfjs-dist 6.5.438 = 433.97 KiB minified / 129.49 KiB min+gzip (standard build) `[measured — Bundlephobia via registry]` [5]; another comparator reports 132.6 kB gzip `[measured]` [6]. Unpacked npm dist is ~36 MB (fonts/CMaps/viewer) `[measured]` [5] — ship only parser+worker (+ needed CMaps/fonts), lazy-loaded. Eager bundling is a known trap: one tool cut initial JS 97% (987 KB → 30.5 KB) via lazy `import()` `[measured — third-party]` [7]. JobIndex bundle impact is `[not measured]` until built.
- **Security config (mandatory):** `enableScripting:false`, `isEvalSupported:false`, pinned patched version, CSP without `unsafe-eval`, text-only use (no viewer/annotations). PDF.js ≤4.1.392 with default `isEvalSupported:true` let malicious PDFs run JS in the host origin (CVE-2024-34342), fixed in 4.2.67 by removing `eval` `[measured — CVE record]` [8][9].

### 1.2 DOCX — mammoth.js

DOCX is a ZIP of XML (OOXML). mammoth.js converts it in-browser from an `ArrayBuffer` to semantic HTML/raw text, preserving headings, lists, tables, links, basic emphasis via style maps `[measured — library docs]` [10][11].
- **Fit:** `extractRawText` gives plain text directly; headings/lists survive well enough to detect a Skills section `[estimated — no JobIndex DOCX corpus measured]`. Layout formatting is dropped; text-box content is appended after its paragraph, reordering sidebar skills `[measured]` [10].
- **Size:** ~493 KB minified in one production integration, loaded on demand `[measured — third-party]` [11]; npm install size 1.7 MB `[measured — registry]` [10]. Raw-text-only/tree-shaken builds may be smaller `[not measured]`.
- **Security:** mammoth "performs no sanitisation … used extremely carefully with untrusted user input" `[vendor-claimed — maintainer docs]` [10]. Never inject its HTML; use raw text and render via `textContent` (§3.3). Zip-bomb/XXE risks in §3.3.
- **Alternatives:** docx-preview renders a document-like view, wrong for extraction `[measured — comparison]` [12]. Hand-rolled unzip+XML (JSZip+DOMParser) is smaller but re-implements OOXML edge cases `[estimated]`. Legacy binary `.doc` has no credible maintained browser parser verified here `[not measured]` — reject `.doc` to manual entry.

### 1.3 Plain text, RTF, paste

- **`.txt` / paste textbox:** zero parser risk, zero bundle, exact fidelity `[measured — trivially]`. Paste also covers LinkedIn exports and user-OCRed scans; it is the most accessible path and should ship before file parsing (§5).
- **RTF:** small JS readers exist but quality varies and RTF resumes are rare `[not measured]`. Out of scope for v1; revisit only on measured demand.
- **Markdown/HTML files:** readable as text after tag-stripping under §3.3 rendering rules. Low priority `[estimated]`.

### 1.4 OCR — Tesseract.js (WASM), for scans only

Pipeline: PDF.js rasterizes pages → Tesseract (C++→WASM, LSTM models) recognizes text in a worker `[measured — architecture]` [13][14].

| Item | Figure | Label |
|---|---|---|
| WASM core | ~1.4 MB Brotli / ~3.8 MB unpacked (one of plain/SIMD/ext-SIMD) | `[measured]` [14] |
| English `best_int` data | 2.88 MB | `[measured]` [14] |
| EN fast/standard/best | ~4.1 / ~15.2 / ~15.4 MB gzip; ~84 / ~145 / ~218 MB peak RAM; 1.42 / 2.88 / 4.95 s per A4 (M3 Mac) | `[measured — third-party]` [13] |
| First-use total, EN only | ~4.3 MB (EN+VI ~5.7 MB) | `[measured]` [14] |
| Latency after load | ~1–3 s/page modern laptop; 2.4 s one A4 @200 DPI | `[measured — third-party]` [14][15] |
| Accuracy | 98–99% words clean 300 DPI; CER 2.14%/1.08%/0.82% (fast/std/best) | `[vendor-claimed]` [15]; `[measured — third-party]` [13] |

- **Languages multiply cost:** each adds `traineddata` (some CJK ~40 MB `[vendor-claimed]` [15]); RAM scales ~linearly `[measured — third-party]` [15]. Multilingual accuracy for JobIndex users is `[not measured]`.
- **DPI dial:** 300 DPI Letter = 2550×3300 px ≈33.7 MB RGBA/page `[measured — arithmetic in source]` [16]; halving DPI quarters pixels but risks small print `[measured]` [16]. Multi-page scans on low-end phones risk OOM `[estimated]` — page/pixel caps mandatory (§3.3).
- **Skill tokens are OCR-fragile:** `C++`, `C#`, `.NET`, `Node.js`, `CI/CD` are exactly what OCR mangles, and §2 matching is exact `[estimated — token error rate not measured]`. OCR suggestions need *more* scrutiny.
- **Handwriting:** not trained for it (<60%, "unusable") `[vendor-claimed]` [15]. Out of scope.
- **Verdict:** optional lazy enhancement only, loaded after explicit size consent; otherwise scans → manual. Shipping 4–6 MB to every visitor breaks any sane budget `[estimated — design judgement]`.

### 1.5 Workers, WASM, isolation

- Workers give thread isolation (no DOM; `postMessage` structured-clone/transferables) and `terminate()` on hang `[measured — platform]` [17][18]. They are **not** a security sandbox: a worker is same-origin and can `fetch` APIs with cookies; shadowing `self.fetch` does not remove it (prototype access restores it; IndexedDB/Cache remain) `[measured — third-party audit]` [19]. Treat the worker as trusted code handling untrusted data; assume parser RCE can reach same-origin APIs, so patch parsers, minimize worker surface, enforce CSP `connect-src`, and treat returned strings/IDs as hostile (§3.3).
- WASM (Tesseract; optional matcher §2.1) limits some corruption blast radius but is "not a complete security boundary" `[measured — guidance]` [20]. Multi-threaded WASM needs COOP/COEP cross-origin isolation `[measured]` [18]; single-thread builds avoid it `[measured]` [21]. Prefer single-thread unless measured need appears.
- Resource caps are part of isolation: file bytes, page count, pixels/page, extracted chars, wall-clock timeout `[measured — guidance]` [20][22].

### 1.6 Bundle sketch (all lazy-loaded)

| Component | Transfer | Label |
|---|---|---|
| PDF.js parser+worker (gzip) | ~130 KB + worker | `[measured — third-party]` [5][6] |
| mammoth.js minified | ~493 KB | `[measured — third-party]` [11] |
| Aho-Corasick matcher | tens-of-KB class | `[estimated — §2.1]` |
| Dictionary payload | MB class (§2.2) | `[estimated]` |
| Tesseract core+EN (optional) | ~4.3 MB | `[measured — third-party]` [14] |

### 1.7 Format support matrix (proposed, future Phase 1/2)

| Input | Phase | Path | Expected outcome |
|---|---|---|---|
| Pasted text | 1 | Direct normalize + match | Exact text; best fidelity `[measured — trivially]` |
| `.txt` | 1 | `File.text()` + match | Exact text `[measured — trivially]` |
| Born-digital PDF | 1 | PDF.js text layer | Good on single-column; layout-dependent `[estimated]` |
| Scanned PDF | 1 | Detect + manual fallback | Honest failure message `[design requirement]` |
| Scanned PDF | 2 (opt-in) | PDF.js render + Tesseract.js | Usable with confirmation; token errors `[estimated]` |
| `.docx` | 1 | mammoth raw text | Good; sidebar/text-box order caveat `[measured]` [10] |
| `.doc` (legacy) | — | Reject to manual | No verified browser parser `[not measured]` |
| `.rtf`, `.odt`, images | — | Reject to manual (v1) | Revisit only on measured demand `[not measured]` |
| Encrypted/corrupt PDF | 1 | Detect + manual fallback | Never prompt for passwords to third parties `[design requirement]` |

Detection must use magic bytes / parser success, never file extension alone `[design requirement]`:
- PDF: `%PDF-` header + PDF.js open success; encrypted PDFs (password) route to manual with an explanation, never a password field that could be phished by lookalike UI.
- DOCX: ZIP signature + presence of `word/document.xml`; otherwise reject before mammoth sees it.
- Text: strict UTF-8 decode with replacement-character accounting; binary garbage routes to manual.
- Every rejection states the reason in plain language and preserves any skills the user already picked manually.

### 1.8 Worked flow (future Phase 1, design sketch)

1. User opens matching page; manual picker is the default, fully usable with zero parsing assets loaded.
2. User chooses "Fill from my resume (on this device)" — only now do parser + dictionary chunks lazy-load.
3. User picks/drops a file (or pastes text). File bytes transfer to the worker as a transferable `ArrayBuffer`; main thread keeps no copy.
4. Worker enforces caps (§3.3 T5), detects format (§1.7), extracts raw text, normalizes under the pinned `normalization_version`, runs Aho-Corasick, dedupes IDs, caps candidates.
5. Worker returns only: candidate IDs, display names, matched surface forms, and a status code. It never returns full text to the main thread unless the user explicitly asks to inspect it (and even then, render via `textContent` only).
6. Main thread renders the confirmation list (§2.4). User removes/adds skills via the manual picker.
7. On explicit send, main thread POSTs confirmed IDs + versions. Worker is terminated; all references dropped (§3.2).
8. Any failure at steps 3–5 returns an error code; UI shows the honest fallback and keeps manual state intact.
Timing budget for steps 3–5 on a reference low-end device is `[not measured]` and must be set in Phase 0.5.

## 2. Skill extraction client-side

### 2.1 Dictionary/alias matching — Aho-Corasick

Task: find all occurrences of tens of thousands of skill names+aliases in normalized text, map to int32 IDs, dedupe, present ≤200 candidates. Aho-Corasick does multi-pattern exact search in time linear in text length regardless of pattern count (after automaton build) `[measured — algorithmic, benchmarked]` [21][23]; per-skill or giant-alternation regexes degrade badly at this scale `[measured — third-party]` [23].
- **JS vs WASM:** Rust→WASM bindings (over the crate powering ripgrep) report e.g. 2.27 ms vs 69.25 ms best JS on 4.0 MB/20 terms `[measured — vendor harness]` [21] — irrelevant at resume scale (~5–20 KB `[estimated]`). Start with small audited JS; adopt WASM only on a measured bottleneck `[estimated — design judgement]`. Automaton build is linear in total pattern length `[measured]` [23]; build in worker. Full-v1 build time in-browser is `[not measured]`.
- **Semantics must be specified:** word boundaries (`Java` must not match in `JavaScript`), punctuation skills (`C++`, `.NET`), overlaps (`Machine Learning` vs `Learning`), case/diacritic folding. Each choice moves precision/recall; none is measured for JobIndex `[not measured]`.

### 2.2 Dictionary payload — the 21.6 MB problem

v1 artefact is 21.6 MB JSON `[measured — JobIndex]`. Raw shipping is not viable.
1. **Brotli precompression (build-time):** JSON typically shrinks 60–80% (gzip) / 70–85% (Brotli) `[measured — third-party]` [24]; one structured-JSON test: Brotli-11 46.6% smaller than gzip-6 (27,870 B vs 52,145 B) `[measured]` [25]. Applied here ⇒ ~3–6 MB transfer `[estimated — ratio applied; actual not measured]`. Brotli-11 compression is ~224× slower `[measured]` [25] (irrelevant at build time; browser decompression is fast `[measured]` [24][25]). Still heavy on mobile, plus 21.6 MB parse+automaton memory `[estimated]`.
2. **Browser projection (recommended first move):** ship only normalized match strings → ID plus display names; drop provenance/hierarchy/definitions/review metadata. Columnar form (delimited strings + `Int32Array` IDs) kills JSON key repetition. Post-projection size `[not measured — plausibly 30–50% of raw before compression, estimated]`; with Brotli, sub-2 MB is plausible `[estimated]`.
3. **Binary/custom encodings:** MessagePack/CBOR are 30–50% smaller than JSON pre-compression `[measured — third-party]` [24]; front-coded sorted strings + delta IDs can beat that `[estimated]`, at custom-decoder audit cost. Only on measured need.
4. **Versioned immutable assets + deltas:** version-addressed URL, long cache (§3.2); deltas for repeat visitors (size depends on alias churn `[not measured]`). Client sends `dictionary_version`; server re-validates (§2.3). Versions must be coarse release-level, never per-user (fingerprinting, §3.3).
5. **Rejected dodges:** server-side matching on text/hashes/n-grams breaks never-leaves-device (§4); sharding by first letter still downloads ~everything and leaks shard fetches `[estimated]`.

**Decision for Uzair (§5.2):** first-load budget (≤1/≤2/≤5 MB) determines whether projection+Brotli suffices. All figures provisional until v1 activation + alias review `[not measured]`.

### 2.3 Normalization parity

Client matching is trustworthy only under the server's exact `normalization_version`: same Unicode form, case folding (incl. Turkish-i), diacritic stripping, punctuation/whitespace collapsing, boundary rules. JS `normalize`/`toLowerCase` are spec-defined but Unicode-version-dependent across browsers `[estimated — JobIndex parity not measured]`.
- Asset carries `dictionary_version` + `normalization_version`; worker fails closed on normalizer mismatch (deny-by-default).
- **Parity tests are an acceptance gate (§5.3):** shared fixtures, browser ≡ server ID sets, across the browser matrix in CI. Without them, suggestions silently diverge into 400s or plausible-but-wrong IDs.
- Server stays authority: validate every ID (exists, not retired, ≤200) regardless of client claims `[design requirement — frozen contract]`.

### 2.4 User confirmation UX (required)

Suggestions are never auto-submitted. Confirmation is required because: (1) **accuracy** — V1 accuracy `[not measured]`; layout failures, OCR errors, alias collisions (`Go`, `R`, `C`), and context errors (desired vs possessed skills) create false positives `[estimated — from mechanism]`; (2) **consent** — user sees exactly what leaves the device (skill list) and approves *that*; (3) **contract** — UI enforces ≤200 and never silently submits empty.
Requirements: show skill names with matched surface form on inspection ("'k8s' → Kubernetes"), rendered via `textContent`; one-tap remove; search-add from same dictionary (= Phase 0 picker); explicit "Send these N skills"; honest failure states routing to manual; parsing opt-in per use with manual equally prominent; plain copy: "Read on this device only. Only confirmed skills are sent."

## 3. Privacy properties

### 3.1 What leaves, what never does

**Leaves (exhaustive):** POST body of confirmed int32 IDs (≤200) over HTTPS + `dictionary_version`/`normalization_version`; plus only such telemetry as the manual flow already collects, audited to exclude resume-derived data.
**Never leaves:** file bytes, extracted text, matched snippets, file name (often contains the user's name — PII), OCR buffers, error details embedding text.
**Server prohibitions (code + tests):** stateless match→respond→discard; no permanent skill-array storage `[frozen]`; log redaction for the matching endpoint verified by test; no analytics/APM/error payload may contain resume-derived strings. Client error reporting is a classic exfiltration channel (exception messages embedding fragments) — parsing-path errors report **codes only**. No third-party scripts (tag managers, replay, chat) on the parsing route; CSP enforces it `[design requirement]`.

### 3.2 Browser-side residue

- **Memory only:** bytes/text/candidates live in worker+tab memory; close/navigate discards them `[measured — platform]`. Never write them to localStorage/sessionStorage/IndexedDB/Cache/cookies. (Persisting confirmed IDs is separately unauthorized under frozen constraints.)
- **Dictionary cache is the sole exception:** public versioned assets cached immutably (`Cache-Control: public, max-age=31536000, immutable` class); keys contain version only, never user data `[design requirement]`.
- **Clear affordance:** terminate worker, drop references, reset UI; auto-clear on submit. Do not base privacy claims on `beforeunload`.
- **Out of scope, say so:** malicious extensions, OS swap, crash dumps, screenshots `[estimated — honesty bound]`.

### 3.3 Threat model

| # | Threat | Mitigation |
|---|---|---|
| T1 | Malicious PDF script/actions; PDF.js eval (CVE-2024-34342) | Scripting/eval off, patched pinned PDF.js, CSP, text-only extraction `[measured]` [8][9] |
| T2 | Parser exploit → RCE | Patched pins + audits; worker+timeout; assume worker can reach same-origin APIs (§1.5); keep privileged tokens off parsing route where feasible `[measured — guidance]` [19][20] |
| T3 | DOCX zip bomb (header lies; >28M:1 ratios shown) | Stream-count **actual** inflated bytes; caps on total/per-entry bytes + entry count `[measured]` [22][26] |
| T4 | XML DTD/XXE/entity expansion; external rels | Reject DTDs (ECMA-376 forbids in package markup); no external entities; never fetch document URLs `[measured — guidance]` [22] |
| T5 | Resource exhaustion (page/pixel/text bombs) | Caps on bytes/pages/pixels/chars/time; linear-time matcher avoids regex-backtracking classes `[measured]` [20][22] |
| T6 | XSS via parsed text / mammoth HTML | Raw text only; `textContent`-only rendering; worker output hostile; CSP defence-in-depth `[measured — no-sanitisation warning]` [10][17] |
| T7 | Accidental exfiltration (logs/analytics/errors) | Error codes only; no third-party scripts; server redaction tests; CI egress test allowlisting requests `[design requirement]` |
| T8 | Fingerprinting via dictionary version | Coarse release versions; identical asset for all users `[estimated]` |
| T9 | Shared-device residue | Memory-only (§3.2); Clear + auto-clear; cache holds no user data |
| T10 | Shoulder-surfing | Hide/clear control; skill names by default, raw text on demand `[estimated]` |
| T11 | Skill-stuffing / hidden white-text keywords | Confirmation makes claims explicit user assertions; invisible-glyph detection exists `[measured]` [4] but JobIndex anti-gaming is `[not measured]` — promise none in v1 |
| T12 | Supply-chain tampering | Self-host pinned assets (Vercel), SRI where applicable, lockfile+audit CI, dictionary hash check `[design requirement]` |

### 3.4 User-facing copy requirements

Privacy copy is part of the security design; overclaiming destroys the trust the architecture earns.

- **Allowed (true by design, once §5.3 tests pass):** "Your resume is read on this device. It is not uploaded." / "Only the skills you confirm are sent to JobIndex." / "Suggestions can be wrong — please check them."
- **Forbidden:** "100% private/secure" (ignores device/extension scope, §3.2); "We never see your data" without the skill-ID qualifier (IDs *are* sent, with consent); any accuracy percentage not measured under §5.3; "AI-powered" (extraction is dictionary matching, §4).
- **Failure copy must be specific:** "This looks like a scanned PDF, so we couldn't read its text. Add your skills manually — it takes a minute." beats "Something went wrong."
- **OCR consent copy (Phase 2):** state download size before loading ("~4 MB, saved for next time on this browser") `[measured — third-party size, §1.4]`; never load OCR silently.
- **Shared-device nudge:** after submit, confirm "Your resume text was cleared from this page" and offer the Clear action proactively (T9/T10).

## 4. Alternatives rejected

- **Server-side parsing (incl. "transient, never stored"):** mature parsers, no bundle cost — but resume bytes enter JobIndex infra (logs, dumps, APM, future misconfig) and users must trust unverifiable retention claims; it also creates a high-value ingestion endpoint needing full sandbox hardening `[measured — guidance]` [22]. Frozen Phase 0 forbids this posture; any transient design needs its own prompt/threat model/approval. **Rejected for Phase 0; not a fallback.**
- **Third-party parsing APIs:** vendor accuracy is `[vendor-claimed]`, unverifiable without sending real resumes; content leaves to vendor retention/subprocessors — contradicts never-leaves-device + no-storage. **Rejected.**
- **LLM APIs:** prohibited by project constraints; cloud sends text off-device, local browser VLMs are ~230 MB class `[measured — third-party]` [27]; non-determinism breaks parity (§2.3). Dictionary matching to JobIndex IDs is the auditable path. **Rejected.**
- **Manual-only forever:** not rejected — it is the Phase 0 baseline and universal fallback. Parsing must *measurably* beat it on time-to-confirmed-skills without hurting confirmation quality `[not measured — §5.3 evaluation]`.

## 5. Recommendation

### 5.1 Phased path

- **Phase 0 (frozen):** manual selection only; dictionary v1 **not activated** pending alias review. Browser parsing must not become a back-door activation.
- **Phase 0.5 (prerequisites):** activate v1 via its own gate; build+measure the browser projection (§2.2); freeze `normalization_version` spec + parity fixtures; ship manual picker (reused by confirmation UI).
- **Phase 1 (separate JI-PROMPT):** opt-in parsing for paste + `.txt` + born-digital PDF + DOCX; worker-isolated; confirmation-mandatory. Scans → manual fallback. No OCR.
- **Phase 2 (only on Phase 1 evidence):** opt-in OCR with size consent, English first; more languages only with measured demand+accuracy.
This note authorizes none of these phases; each needs its own prompt under the standing review gate.

### 5.2 Open questions for Uzair

1. First-load budget for opt-in parsing (≤1/≤2/≤5 MB)? Decides §2.2 encoding depth.
2. Sequencing: manual picker before/with dictionary activation, given parsing is blocked on alias review?
3. OCR at all (Phase 2), given 4–6 MB lazy download + token fragility, or scans→manual permanently?
4. Language scope v1: English-only, or Hindi/Hinglish/others required? (Dictionary + OCR packs hinge on this; coverage `[not measured]`.)
5. Confirmation pattern: per-skill review vs "confirm all + edit"? (Recommend review list, one-tap removes, explicit send; never auto-submit.)
6. Confirm zero third-party scripts/replay on parsing route + error-code-only reporting (§3.1)?
7. Minimum device/browser floor (low-end Android memory affects PDF.js+automaton+OCR) `[not measured]`?

### 5.3 Acceptance criteria for a future implementation prompt

Reject any Phase 1 JI-PROMPT lacking any of the following:

1. **Parity tests (release-blocking).**
   - Shared fixture corpus (text → expected ID set) executed against both server extractor and browser extractor.
   - Browser matrix: current Chrome, Firefox, Safari (desktop + iOS Safari, given Unicode/Intl skew risk §2.3).
   - Fixtures must cover: punctuation skills (`C++`, `.NET`), boundary cases (`Java`/`JavaScript`), diacritics, case variants, overlapping aliases, retired-ID exclusion.
   - Any divergence fails the build; no "close enough" tolerance.
2. **Measured accuracy baseline.**
   - Consented, representative corpus: single-column, multi-column, table-heavy, designed templates, DOCX + PDF.
   - Report suggestion precision/recall *and* post-confirmation correction rate (removals + additions per resume).
   - Thresholds set by Uzair before the run; results labelled `[measured]` with corpus size/composition stated.
   - No vendor or third-party accuracy number may substitute (§4).
3. **Bundle + performance gate.**
   - CI-enforced transfer budget (real Brotli bytes for dictionary projection + parser chunks).
   - Reference low-end device timing: cold load, warm (cached) load, parse+match p50/p95 `[not measured until run]`.
   - Worker memory ceiling verified with the full v1 automaton.
4. **Parser security review.**
   - Pinned patched PDF.js/mammoth versions; scripting/eval off asserted in code + test.
   - Hostile fixtures: scripted PDF, eval-path PDF, zip bomb (lying header), DTD/XXE DOCX, page/pixel bombs, XSS-text DOCX/PDF — each must fail closed to manual entry (T1–T6).
   - CSP verified by test; `textContent`-only rendering verified (no `innerHTML` sinks on parsing path).
   - Dependency audit + lockfile in CI; dictionary hash verification (T12).
5. **No-egress + no-residue proof.**
   - Network-interception test over parse → confirm → submit: only allowlisted requests; assert no payload contains fixture resume strings or file name.
   - Log/error audit: trigger parser failures with canary strings; assert canaries appear in no log, error report, or analytics payload.
   - Storage audit: assert zero writes of user content to localStorage/sessionStorage/IndexedDB/Cache/cookies during the cycle.
   - Server-side: matching-endpoint logs redacted; no skill-array persistence (schema + code review evidence).
6. **Failure-mode UX tests.** Scanned, corrupt, encrypted, zero-match, and >200-match inputs each land on manual entry with an honest, specific message and prior manual picks preserved.
7. **Server contract unchanged.** ID validation, ≤200 cap, empty/unknown/retired → 400, `dictionary_version` mismatch behaviour specified and tested; stateless handling evidenced.
8. **Accessibility + copy review.** Full keyboard/screen-reader completion of picker + confirmation; privacy copy (§2.4, §3.4) reviewed against §3.4 rules; parsing never the only route to matching.

### 5.4 Honest limits

Scanned resumes unsupported in Phase 1; OCR + multilingual accuracy `[not measured]`; designed templates will lose/scramble some skills (confirmation mitigates, not cures) `[estimated]`; client privacy does not defeat compromised devices/extensions or user overclaiming; all sizes/latencies are third-party measurements unless labelled JobIndex-measured, and JobIndex-device performance is `[not measured]` until Phase 0.5/1 benchmarks exist.

## Sources

[1] PDF to Text in Your Browser: pdf.js Can — http://dev.to/shayanali/pdf-to-text-in-your-browser-pdf-lib-cant-extract-text-but-pdfjs-can-47i9
[2] Extract text from a PDF without uploading — https://www.leanimg.com/learn/extract-text-from-pdf
[3] Where the Line Breaks Decide What You Get — https://toolz.dev/blog/pdf-to-text-guide
[4] Where is the text? — https://sharadbapat.com/experiments/where-is-the-text/
[5] pdfjs-dist 6.5.438 size — https://JavaScriptlibraries.com/package/pdfjs-dist
[6] pdfjs-dist vs puppeteer — https://devpick.co/pdfjs-dist-vs-puppeteer
[7] 100% client-side PDF redactor, 30KB — https://dev.to/yyf13653461193design/why-free-online-pdf-redactors-leak-your-data-and-how-i-built-a-100-client-side-one-in-30kb-of-41a7
[8] CVE-2024-34342 — https://www.cloudanix.com/vulndb/cve/CVE-2024-34342
[9] Prevent XSS by disabling PDF JS — https://iifx.dev/en/articles/460136247/how-to-prevent-xss-attacks-by-disabling-javascript-in-file-previews
[10] mammoth (npm) — https://npmx.dev/package/mammoth
[11] DOCX to Markdown (mammoth.js) — https://ultimatedesigntools.com/tools/docx-to-markdown
[12] Mammoth.js vs docx-preview — https://macmyths.com/how-to-preview-docx-files-in-javascript/
[13] Tesseract.js WASM offline guide — https://localdocprivacy.pages.dev/in-browser-ocr-tesseract-wasm-guide/
[14] Tesseract in the page, 5.7 MB — https://mxformula.vercel.app/en/blog/tesseract-without-command-line-5-7-mb-ocr-in-the-page
[15] Tesseract browser OCR, zero uploads — https://www.zro7.com/blog/tesseract-browser-ocr-zero-uploads/
[16] OCR PDF, no upload — https://toolaspect.com/ocr-pdf/
[17] Secure worker communication — https://grasp.study/courses/53fd4670-4a00-4fa6-85be-7cfa85740b69/modules/d3ae37d5-f363-4a94-af68-111292993845/lessons/d769d473-3961-420e-bc9f-8f8a197f944e
[18] Web Workers masterclass — https://academy.aniui.dev/courses/javascript/web-workers
[19] Pyodide worker sandbox holes — https://www.tablepad.dev/blog/pyodide-sandbox-holes
[20] Render untrusted PDFs safely — https://pcnmobile.com/safe-pdf-rendering-without-ghostscript-browser-isolation-and-sandboxed-workers/
[21] @stll/aho-corasick — https://socket.dev/npm/package/@stll/aho-corasick
[22] Convert untrusted DOCX/XLSX/PDF safely — https://softwaresecurity.com/domains/appsec/secure-features/untrusted-document-conversion/
[23] Aho-Corasick JS vs WASM — https://charlycst.github.io/posts/speeding-up-pattern-matching/
[24] JSON compression benchmarks — https://jsonic.io/guides/json-compression
[25] Gzip vs Brotli vs LZ4 measured — https://hcatree.com/en/blog/gzip-brotli-lz4
[26] Decompression bombs hardening — https://officeparser.harshankur.com/blog/security-war-stories-zip-bombs-and-ssrf.html
[27] Tesseract.js vs Florence-2 in browser — https://mograblog.com/2026/11/in-browser-ocr-tesseract-vs-vision-llms

*JobIndex-internal facts (21.6 MB v1 artefact, API contract, frozen constraints) come from Track C task context, not web sources.*
