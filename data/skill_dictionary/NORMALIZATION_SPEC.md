# Alias Normalization Spec — normalization_version 1

Frozen at Gate 1 (SCHEMA_DRAFT.md §5) and implemented identically by the
dictionary build (T1) and the extraction engine (T2). The reference
implementation is `src/jobindex/skills/dictionary/normalize.py`
(`normalize_surface`); T2 imports it rather than re-implementing. Any
change to these rules requires a new `normalization_version` and a
`dict_version` bump with all aliases re-normalized.

## Rules (applied in order)

1. Unicode NFKC normalization.
2. Case-folding (`str.casefold`).
3. Hyphen variants (`-`, U+2010–U+2015, U+2212) and underscore (`_`)
   become a space.
4. Apostrophes (`'`, U+2019) are removed (`don't` → `dont`).
5. Split on whitespace. Per token, strip leading/trailing punctuation in
   the strip set: `. , ; : ! ? ( ) [ ] { } < > " ' \`` `~` `“ ” ‘ ’ « »`
   `@ ^ & * = | \ /`.
   - Protected tokens survive intact: `c++`, `c#`, `.net`.
   - Internal `+`, `#`, `.` are preserved (`node.js`, `asp.net` stay
     single tokens; `c++17` stays one token).
   - A trailing sentence dot is stripped (`Node.js.` → `node.js`).
   - `.net`-family tokens keep the leading dot (`.net`, `.net core`).
6. Drop empty tokens; join with a single space.

## Examples

| Input | Normalized |
|---|---|
| `C++` | `c++` |
| `C#` | `c#` |
| `.NET` | `.net` |
| `front-end_developer` | `front end developer` |
| `Experience with C++, C# and .NET.` | `experience with c++ c# and .net` |
| `Node.js.` | `node.js` |
| `(ASP.NET)` | `asp.net` |

## Contract notes for T2

- `exact_case_sensitive` aliases (e.g. `Go`, `R`) are evaluated against
  pre-normalization tokens; their stored normalized form is still the
  case-folded form above.
- Token-boundary matching on normalized text: `javascript` never yields
  `java`; `java script` is a separate ngram alias for JavaScript.
- Bare lowercase `go`, `c`, `r` are stoplisted (no token-mode alias).
