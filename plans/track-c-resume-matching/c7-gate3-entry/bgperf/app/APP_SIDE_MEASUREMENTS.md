# M20 — Track C app-side measurements (consolidated, local/disposable)

Fresh re-measurement at HEAD 49d9674, real loader
(`src/jobindex/skills/artifacts/loader.py`), CPython 3.12, cloud VM.
6 fresh subprocesses per format. Host loadavg 4.24 → 7.82 across the
run (contended; absolute times are upper-bound-ish, S11 ran at
loadavg ~4.3–5.8). Artefact: 6,309 skills, 32,576 aliases, 38,885
picker forms (labels + aliases). **Hosted / Vercel serverless cold
start NOT measured.** Full data: `results.json`; harness:
`app_measure.py`.

## 1. Cold load + verify to first lookup

| format | load→first lookup median | p95 | spawn→first lookup median | p95 |
|---|---|---|---|---|
| raw JSON | 3,793 ms | 5,085 ms | 7,418 ms | 8,467 ms |
| gz (decompress-then-load) | 5,066 ms | 7,578 ms | 8,608 ms | 12,572 ms |

Stage medians (raw): read+SHA-256 (dictionary+registry) 401 ms;
JSON parse of dictionary 1,327 ms; real `load_dictionary`
(verify+parse+index, authoritative) 3,712 ms; picker-index rebuild
alone 191 ms; `load_weights` verify 89 ms; first lookup <0.1 ms.
gz adds bundle decompression 494 ms median. The spawn→first-lookup
figure additionally contains interpreter start (spawn→worker median
501 ms raw / 581 ms gz) and module imports + the decomposition
stages above, which the loader-only figure excludes.

**Supersedes S11** (2.7–2.9 s load→first lookup): fresh raw median
3.79 s under heavier contention; the loader itself is unchanged in
shape — treat S11's 2.7–2.9 s and this 3.8 s as a contention band,
not a regression. JSON parse (~1.3 s) and SHA-256 (~0.4 s) are the
named shares inside `load_dictionary`; index build is minor (~0.2 s).

## 2. Memory (RSS)

Median RSS deltas per worker: dictionary load **+109 MB** (includes
allocator-retained arenas from the in-process parse-decomposition
stage; S11's cleaner no-prior-parse figure was +64–66 MB — the true
dictionary-only delta lies between, closer to S11's); weights load
~0 MB (≤4 KB measured, arenas reused); trigram picker index
**+98 MB**; steady-state RSS after benches + gc **228 MB** total
(process baseline ~14 MB). Dictionary + weights steady state without
the trigram prototype is ≈ S11's ~80 MB RSS.

## 3. Deployment bundle

Unchanged from S11 (byte-identical construction): total raw
24,435,756 B; **gz9 total 1,618,975 B = 1.544 MiB** (dictionary
1,277,499; id_registry 284,888; manifest 441; weights e1 28,099;
e2 28,048).

Compact alternatives — **sizing estimates only, no adoption**:
minified dictionary JSON gz9 1,258,722 B (−1.5%, negligible);
columnar JSON columns (ids/labels/normalized/domains/alias
forms+ids+modes, provenance/review metadata omitted) gz9 total
**357,057 B** — a lower bound showing the artefact's information
content is ~0.34 MiB gz9; the current 1.277 MB dictionary gz9 is
dominated by repeated JSON keys/metadata, not label text. Any format
change needs its own gate (loader contract, SHA pins, provenance).

## 4. Skill picker: linear scan vs trigram prototype

300 seeded queries (100 prefix 3–6 chars, 100 substring, 100
typo = deletion/transposition), median-run latencies; p95 across
6 runs in parentheses where it differs materially.

| class | linear p50 / p95 / p99 (ms) | trigram p50 / p95 / p99 (ms) |
|---|---|---|
| prefix | 79 / 123 (113) / 183 | 15 / 84 (81) / 100 |
| substring | 95 / 173 (151) / 196 | 9 / 82 (82) / 113 |
| typo | 97 / 178 (164) / 197 | 106 / 203 (202) / 265 |

Trigram prototype: built over all 38,885 picker forms (S11 indexed
6,309 labels only), 6,147 distinct trigrams; build median 3,915 ms
raw runs (3.9–5.8 s band, contention-labelled; S11 labels-only build
was 295–406 ms), +98 MB RSS.

Recall on typo queries (target = source skill): trigram **top-1
1.00, top-20 1.00**; linear scan **top-20 0.00** — prefix/substring
matching cannot answer typo queries at all.

**Verdict** (no picker latency target is frozen): linear scan costs
~80–100 ms p50 and ~150–200 ms p95 per keystroke-query at
6,309 skills / 38,885 forms and scales linearly with form count —
a real risk for interactive typeahead, and it returns nothing for
typos. The trigram prototype is 5–10× faster at p50 for
prefix/substring and uniquely answers typos, but this unpruned
prototype is *slower* than linear on typo queries (huge candidate
sets from short queries); a production picker needs candidate
capping/pruning (e.g. threshold on shared trigrams, length filter)
plus a decision on the +98 MB / ~4 s index build at cold start
(build lazily or ship a prebuilt index). Numbers only; no adoption.

## 5. VA occurrence codec (app-side)

Synthetic 55,000 rows per density (uniform IDs 1..6309, counts
~N(mean, 3) clipped; realized means 5.44 / 8.02 vs VA targets
5.911 / 8.494), median of 3 passes, round-trip asserted:

| density | encode rows/s (µs/row) | decode rows/s (µs/row) | encoded B/row |
|---|---|---|---|
| 5.911 | 42,516 (23.5) | 34,230 (29.2) | 10.17 |
| 8.494 | 42,582 (23.5) | 28,830 (34.7) | 14.68 |

Extraction write-path codec cost ≈ **23.5 µs per occurrence row**
(encode, density-insensitive at these sizes — per-row overhead
dominates). Full-corpus recompute decode of 55k rows ≈ 1.6–1.9 s
single-threaded Python. Codec is not a bottleneck at current scale;
decode is ~25–35k rows/s, so a 10× corpus (550k rows) would cost
~16–19 s per full recompute pass in Python (extrapolation, labelled).

## 6. Cold-start budget composition (local only)

Process spawn → first match-capable lookup, raw format, medians:
spawn→worker start 0.50 s (interpreter) + imports/decomposition
~1.9 s (imports + SHA/parse probes; in production the SHA/parse
shares sit inside the loader) + `load_dictionary` 3.71 s +
`load_weights` 0.09 s + first lookup ~0 s ≈ **7.4 s spawn→first
lookup** (loader-only 3.8 s). First picker query adds ~57 ms
(linear) once loaded. gz transfer shape adds ~0.5 s decompression
(+~1.3 s median end-to-end under contention).

**Vercel serverless cold start is NOT measured** — platform
spin-up, bundle fetch from deployment storage, and function memory
limits will change every term above. These local figures bound the
artefact's own contribution only: ~3.8 s load+verify and ~80 MB RSS
(dictionary+weights) before any platform overhead; a trigram picker
index would add ~4 s and ~98 MB if built at cold start.

## Supersession summary vs S11

- Bundle sizes: **confirmed identical** (1.544 MiB gz9).
- Cold load: S11 2.7–2.9 s → fresh 3.79 s median raw (contention
  band; loader unchanged). gz shape newly separated: +0.49 s
  decompression.
- RSS: S11 +64–86 MiB → dictionary +109 MB staged (arena-retention
  caveat above), steady state 228 MB with trigram index, ~80 MB
  without. Weights delta ~0 newly measured.
- Picker: S11 linear p95 96–284 ms, trigram p95 59–76 ms
  (labels-only index, fuzzy queries) → fresh per-class table above
  over labels+aliases; trigram typo latency is worse than S11's
  labels-only figure because the candidate space is 6× larger;
  typo recall (trigram 1.00 vs linear 0.00) newly measured.
- Codec throughput and cold-start composition: newly measured
  (no S11 app-side counterpart).
