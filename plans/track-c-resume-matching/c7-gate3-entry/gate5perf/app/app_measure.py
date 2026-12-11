"""Track C app-side measurement consolidation (local/disposable only).

Re-measures and extends S11 app-side figures (s11/measure/app_side_measure.py)
with the real loader (src/jobindex/skills/artifacts/loader.py):

1. Cold load+verify to first lookup, raw JSON vs gz, >=5 fresh subprocesses
   each; stage split (read+SHA-256, JSON parse, real load_dictionary total,
   picker-index rebuild) and median/p95 across runs.
2. RSS delta per stage (baseline, after dictionary load, after weights,
   after trigram picker index, steady-state after benches + gc).
3. Deployment bundle gz9 per file + total; compact alternatives as SIZING
   ESTIMATES ONLY (minified JSON; columnar JSON columns), no adoption.
4. Skill picker: linear scan (LoadedDictionary.search_labels) p50/p95/p99
   over prefix/substring/typo query classes, vs an in-memory trigram
   inverted-index prototype built from the artefact's picker forms
   (labels + aliases): build time, RSS, p50/p95/p99, typo top-1 recall.
5. VA occurrence_codec encode/decode throughput on synthetic 55k-row
   corpora at both VA densities (5.911 and 8.494 skills/occurrence).
6. Cold-path composition: spawn -> worker start (interpreter+imports)
   -> artefact verified -> first lookup -> first picker query.

Hosted / Vercel serverless cold start NOT measured. Host loadavg recorded.
"""
import gc
import gzip
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
SRC = os.path.join(WT, "src")
BUILD_DIR = os.path.join(WT, "data", "skill_dictionary", "build")
S11_MEASURE = os.path.join(WT, "plans", "track-c-resume-matching",
                           "c7-gate3-entry", "s11", "measure")
sys.path.insert(0, S11_MEASURE)
sys.path.insert(0, SRC)

RUNS = 6
N_QUERIES_PER_CLASS = 100
SEED = 20261209


def rss_kb():
    for line in open("/proc/self/status"):
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return None


def pct(sorted_xs, q):
    if not sorted_xs:
        return None
    i = min(len(sorted_xs) - 1, max(0, int(q * len(sorted_xs) + 0.5) - 1))
    return sorted_xs[i]


def lat_stats(lat_ms):
    s = sorted(lat_ms)
    return {"n": len(s), "p50_ms": round(pct(s, 0.50), 3),
            "p95_ms": round(pct(s, 0.95), 3), "p99_ms": round(pct(s, 0.99), 3),
            "max_ms": round(s[-1], 3), "mean_ms": round(sum(s) / len(s), 3)}


def trigrams(text):
    padded = "  " + text + " "
    return {padded[i:i + 3] for i in range(len(padded) - 2)}


# ---------------------------------------------------------------- worker
def worker(bundle_dir, fmt):
    from pathlib import Path
    t_worker_start = time.time()
    stages, rss = {}, {}
    rss["baseline_kb"] = rss_kb()
    bdir = Path(bundle_dir)
    if fmt == "gz":
        t = time.perf_counter()
        raw_dir = Path(bundle_dir + "_raw")
        raw_dir.mkdir(exist_ok=True)
        for f in bdir.glob("*.gz"):
            (raw_dir / f.name[:-3]).write_bytes(gzip.decompress(f.read_bytes()))
        stages["decompress_bundle_ms"] = (time.perf_counter() - t) * 1000
        bdir = raw_dir
    rss["after_decompress_kb"] = rss_kb()

    # stage decomposition (estimates of loader internals; loader total below
    # is the authoritative number)
    art = (bdir / "dictionary_v1.json").read_bytes()
    reg = (bdir / "id_registry.json").read_bytes()
    t = time.perf_counter()
    hashlib.sha256(art).hexdigest(); hashlib.sha256(reg).hexdigest()
    stages["read_sha256_dict_registry_ms"] = (time.perf_counter() - t) * 1000
    t = time.perf_counter()
    payload = json.loads(art)
    stages["json_parse_dictionary_ms"] = (time.perf_counter() - t) * 1000
    del payload
    gc.collect()

    from jobindex.skills.artifacts.loader import (EpochPointer, VersionPointer,
                                                  load_dictionary, load_weights)
    manifest = json.loads((bdir / "manifest_v1.json").read_bytes())
    pointer = VersionPointer(dict_version=1,
                             artifact_sha256=manifest["artifact_sha256"],
                             id_registry_sha256=manifest["id_registry_sha256"])
    t = time.perf_counter()
    loaded = load_dictionary(bdir, "manifest_v1.json", pointer=pointer)
    stages["load_dictionary_verify_parse_index_ms"] = (time.perf_counter() - t) * 1000
    rss["after_dictionary_kb"] = rss_kb()
    # picker-index rebuild cost alone (the index-build share of load)
    t = time.perf_counter()
    picker = [(s.label_normalized, s.skill_id) for s in loaded.skills.values()
              if s.retired_in is None]
    picker += [(a.surface_form_normalized, a.skill_id)
               for forms in loaded.aliases_by_normalized.values() for a in forms]
    picker.sort()
    stages["picker_index_rebuild_ms"] = (time.perf_counter() - t) * 1000
    assert len(picker) == len(loaded.picker_index), (len(picker), len(loaded.picker_index))
    del picker

    wmeta = json.loads((bdir / "weights_v1_e2.json").read_bytes())
    from jobindex.skills.artifacts.weights import sha256_hex
    epoch = EpochPointer(dict_version=1, weights_epoch=2,
                         weights_artifact_sha256=sha256_hex((bdir / "weights_v1_e2.json").read_bytes()),
                         df_vector_hash=wmeta["df_vector_hash"])
    t = time.perf_counter()
    weights = load_weights(bdir, "weights_v1_e2.json", dictionary=loaded, epoch=epoch)
    stages["load_weights_verify_ms"] = (time.perf_counter() - t) * 1000
    rss["after_weights_kb"] = rss_kb()

    t = time.perf_counter()
    probe = next(iter(loaded.aliases_by_normalized))
    sid = loaded.aliases_by_normalized[probe][0].skill_id
    _ = (loaded.skills[sid].label, weights.weights[sid])
    first_lookup_ms = (time.perf_counter() - t) * 1000
    first_lookup_epoch = time.time()
    load_to_first = (stages.get("decompress_bundle_ms", 0.0)
                     + stages["load_dictionary_verify_parse_index_ms"]
                     + stages["load_weights_verify_ms"] + first_lookup_ms)

    # ---- picker queries: prefix / substring / typo over picker forms
    rng = random.Random(SEED)
    forms = [f for f, _ in loaded.picker_index if len(f) >= 5]
    form_skill = {}
    for f, s in loaded.picker_index:
        form_skill.setdefault(f, s)
    sampled = [rng.choice(forms) for _ in range(3 * N_QUERIES_PER_CLASS)]
    queries = {"prefix": [], "substring": [], "typo": []}
    typo_targets = []
    for lab in sampled[:N_QUERIES_PER_CLASS]:
        queries["prefix"].append(lab[:rng.randint(3, 6)])
    for lab in sampled[N_QUERIES_PER_CLASS:2 * N_QUERIES_PER_CLASS]:
        i = rng.randint(1, max(1, len(lab) - 4))
        queries["substring"].append(lab[i:i + rng.randint(3, 5)])
    for lab in sampled[2 * N_QUERIES_PER_CLASS:]:
        i = rng.randint(1, len(lab) - 2)
        if rng.random() < 0.5:
            q = lab[:i] + lab[i + 1:]                      # deletion
        else:
            q = lab[:i] + lab[i + 1] + lab[i] + lab[i + 2:]  # transposition
        queries["typo"].append(q)
        typo_targets.append(form_skill[lab])

    def bench(fn, qs):
        lat = []
        for q in qs:
            t = time.perf_counter_ns()
            fn(q)
            lat.append((time.perf_counter_ns() - t) / 1e6)
        return lat_stats(lat)

    linear = {cls: bench(lambda q: loaded.search_labels(q), qs)
              for cls, qs in queries.items()}
    # first picker query latency (cold-ish, single shot after load)
    t = time.perf_counter_ns()
    loaded.search_labels(queries["prefix"][0])
    first_picker_linear_ms = (time.perf_counter_ns() - t) / 1e6

    # ---- trigram inverted-index prototype over labels+aliases
    rss_before_tri = rss_kb()
    t = time.perf_counter()
    tri_index, form_tris = {}, []
    for idx, (form, s) in enumerate(loaded.picker_index):
        ts = trigrams(form)
        form_tris.append(ts)
        for tg in ts:
            tri_index.setdefault(tg, []).append(idx)
    tri_build_ms = (time.perf_counter() - t) * 1000
    rss["after_trigram_index_kb"] = rss_kb()

    def trigram_search(q, k=20):
        qts = trigrams(q)
        if not qts:
            return []
        cand = {}
        for tg in qts:
            for idx in tri_index.get(tg, ()):
                cand[idx] = cand.get(idx, 0) + 1
        best = {}
        for idx, inter in cand.items():
            s = loaded.picker_index[idx][1]
            score = inter / (len(qts) + len(form_tris[idx]) - inter)
            if score > best.get(s, -1):
                best[s] = score
        return [s for s, _ in sorted(best.items(), key=lambda kv: -kv[1])[:k]]

    tri = {cls: bench(trigram_search, qs) for cls, qs in queries.items()}
    tri_typo = [trigram_search(q, k=20) for q in queries["typo"]]
    typo_top1 = sum(1 for res, tgt in zip(tri_typo, typo_targets)
                    if res[:1] == [tgt]) / len(typo_targets)
    typo_top20 = sum(1 for res, tgt in zip(tri_typo, typo_targets)
                     if tgt in res) / len(typo_targets)
    lin_typo_top20 = sum(1 for q, tgt in zip(queries["typo"], typo_targets)
                         if tgt in {s.skill_id for s in loaded.search_labels(q)}) / len(typo_targets)

    gc.collect()
    rss["steady_state_kb"] = rss_kb()
    print(json.dumps({
        "format": fmt, "worker_start_epoch": t_worker_start,
        "stages_ms": {k: round(v, 2) for k, v in stages.items()},
        "load_to_first_lookup_ms": round(load_to_first, 2),
        "first_lookup_ms": round(first_lookup_ms, 3),
        "first_picker_query_linear_ms": round(first_picker_linear_ms, 3),
        "first_lookup_epoch": first_lookup_epoch,
        "rss": rss,
        "rss_delta_dictionary_kb": rss["after_dictionary_kb"] - rss["baseline_kb"],
        "rss_delta_weights_kb": rss["after_weights_kb"] - rss["after_dictionary_kb"],
        "rss_delta_trigram_kb": rss["after_trigram_index_kb"] - rss_before_tri,
        "skills": len(loaded.skills), "picker_forms": len(loaded.picker_index),
        "aliases": sum(len(v) for v in loaded.aliases_by_normalized.values()),
        "picker_linear": linear, "picker_trigram": tri,
        "trigram_build_ms": round(tri_build_ms, 2),
        "trigram_distinct": len(tri_index),
        "typo_recall": {"trigram_top1": round(typo_top1, 3),
                        "trigram_top20": round(typo_top20, 3),
                        "linear_top20": round(lin_typo_top20, 3)},
    }))


# ---------------------------------------------------------------- codec
def codec_bench():
    from jobindex.skills.occurrence_codec import decode, encode
    out = {}
    for name, mean in (("density_5.911", 5.911), ("density_8.494", 8.494)):
        rng = random.Random(SEED + int(mean * 1000))
        rows = []
        for _ in range(55_000):
            n = max(0, min(60, int(rng.gauss(mean, 3.0))))
            rows.append(sorted(rng.sample(range(1, 6310), n)) if n else [])
        enc_t, dec_t, total_bytes = [], [], 0
        for _ in range(3):
            t = time.perf_counter()
            encoded = [encode(r) for r in rows]
            enc_t.append(time.perf_counter() - t)
            t = time.perf_counter()
            decoded = [decode(b) for b in encoded]
            dec_t.append(time.perf_counter() - t)
            assert decoded == rows
        total_bytes = sum(len(b) for b in encoded)
        enc_med, dec_med = sorted(enc_t)[1], sorted(dec_t)[1]
        out[name] = {
            "rows": len(rows), "mean_skills_per_row": round(sum(map(len, rows)) / len(rows), 3),
            "empty_rows": sum(1 for r in rows if not r),
            "encoded_bytes_total": total_bytes,
            "encoded_bytes_per_row": round(total_bytes / len(rows), 2),
            "encode_rows_per_s": round(len(rows) / enc_med),
            "encode_us_per_row": round(enc_med / len(rows) * 1e6, 2),
            "decode_rows_per_s": round(len(rows) / dec_med),
            "decode_us_per_row": round(dec_med / len(rows) * 1e6, 2),
            "note": "synthetic ids uniform 1..6309, counts ~N(mean,3) clipped [0,60]; "
                    "per-row encode = extraction write-path codec cost per occurrence row",
        }
    return out


# ---------------------------------------------------------------- bundle
def bundle_and_estimates():
    from weights_artifact import weights_artifact
    from jobindex.skills.artifacts.manifest import build_manifest
    d = json.load(open(f"{BUILD_DIR}/dictionary_v1.json"))
    skill_ids = [s["skill_id"] for s in d["skills"]]
    bundle = "/tmp/trackc_app_bundle"
    for p in (bundle, bundle + "_gz", bundle + "_gz_raw"):
        shutil.rmtree(p, ignore_errors=True)
    os.makedirs(bundle)
    dict_raw = open(f"{BUILD_DIR}/dictionary_v1.json", "rb").read()
    reg_raw = open(f"{BUILD_DIR}/id_registry.json", "rb").read()
    manifest = build_manifest(dict_raw, reg_raw, artifact_file="dictionary_v1.json",
                              id_registry_file="id_registry.json",
                              provenance_refs=("build_manifest.json:3b9f3598",),
                              built_utc="2026-12-08 00:15 UTC")
    files = {"dictionary_v1.json": dict_raw, "id_registry.json": reg_raw,
             "manifest_v1.json": json.dumps(manifest.to_json_dict(), indent=1).encode()}
    for ep in (1, 2):
        files[f"weights_v1_e{ep}.json"] = weights_artifact(skill_ids, 1, ep).canonical_bytes()
    for name, data in files.items():
        open(f"{bundle}/{name}", "wb").write(data)
    gz_dir = bundle + "_gz"
    os.makedirs(gz_dir)
    info, tot_raw, tot_gz = {}, 0, 0
    for name, data in files.items():
        gz = gzip.compress(data, compresslevel=9)
        open(f"{gz_dir}/{name}.gz", "wb").write(gz)
        info[name] = {"raw_bytes": len(data), "gz9_bytes": len(gz)}
        tot_raw += len(data); tot_gz += len(gz)
    bundle_info = {"files": info, "total_raw_bytes": tot_raw, "total_gz9_bytes": tot_gz,
                   "total_gz9_mib": round(tot_gz / 1048576, 3),
                   "note": "dictionary + id_registry + manifest + weights epochs 1-2"}

    # compact sizing ESTIMATES only (no adoption, no format change)
    minified = json.dumps(d, separators=(",", ":"), ensure_ascii=False).encode()
    skills = d["skills"]; aliases = d["aliases"]
    columns = {
        "skill_ids": [s["skill_id"] for s in skills],
        "labels": [s["label"] for s in skills],
        "labels_normalized": [s["label_normalized"] for s in skills],
        "domains": [s.get("domain", "other") for s in skills],
        "alias_forms": [a["surface_form_normalized"] for a in aliases],
        "alias_skill_ids": [a["skill_id"] for a in aliases],
        "alias_match_modes": [a["match_mode"] for a in aliases],
    }
    col_gz = {k: len(gzip.compress(json.dumps(v, separators=(",", ":"),
                                              ensure_ascii=False).encode(), 9))
              for k, v in columns.items()}
    estimates = {
        "label": "SIZING ESTIMATE ONLY - no adoption, no format decision",
        "dictionary_minified_json": {"raw_bytes": len(minified),
                                     "gz9_bytes": len(gzip.compress(minified, 9))},
        "dictionary_columnar_json_columns_gz9": {"per_column_gz9_bytes": col_gz,
                                                 "total_gz9_bytes": sum(col_gz.values()),
                                                 "note": "columns omit some artefact fields "
                                                         "(provenance/review metadata); "
                                                         "lower bound, not a drop-in format"},
        "current_dictionary_gz9_bytes": info["dictionary_v1.json"]["gz9_bytes"],
    }
    return bundle, gz_dir, bundle_info, estimates


def agg(runs, key_path):
    vals = []
    for r in runs:
        v = r
        for k in key_path:
            v = v[k]
        vals.append(v)
    s = sorted(vals)
    return {"median": round(pct(s, 0.5), 2), "p95": round(pct(s, 0.95), 2),
            "min": round(s[0], 2), "max": round(s[-1], 2)}


def parent(out_path):
    bundle, gz_dir, bundle_info, estimates = bundle_and_estimates()
    res = {"label": "Track C app-side local/disposable (cloud VM, CPython 3.12, "
                    "real loader @HEAD 49d9674); hosted/Vercel NOT measured",
           "host_load_start": os.getloadavg(), "runs_per_format": RUNS,
           "bundle": bundle_info, "compact_estimates": estimates, "cold_runs": {}}
    env = dict(os.environ, PYTHONPATH=SRC)
    for fmt, bdir in [("raw", bundle), ("gz", gz_dir)]:
        runs = []
        for _ in range(RUNS):
            spawn = time.time()
            p = subprocess.run([sys.executable, os.path.abspath(__file__),
                                "--worker", bdir, fmt],
                               capture_output=True, text=True, timeout=900, env=env)
            if p.returncode != 0:
                raise RuntimeError(p.stderr[-3000:])
            r = json.loads(p.stdout.strip().splitlines()[-1])
            r["spawn_to_worker_start_ms"] = round((r["worker_start_epoch"] - spawn) * 1000, 2)
            r["spawn_to_first_lookup_ms"] = round((r["first_lookup_epoch"] - spawn) * 1000, 2)
            runs.append(r)
        summary = {
            "load_to_first_lookup_ms": agg(runs, ["load_to_first_lookup_ms"]),
            "spawn_to_first_lookup_ms": agg(runs, ["spawn_to_first_lookup_ms"]),
            "spawn_to_worker_start_ms": agg(runs, ["spawn_to_worker_start_ms"]),
            "stages_ms": {k: agg(runs, ["stages_ms", k]) for k in runs[0]["stages_ms"]},
            "rss_delta_dictionary_kb": agg(runs, ["rss_delta_dictionary_kb"]),
            "rss_delta_weights_kb": agg(runs, ["rss_delta_weights_kb"]),
            "rss_delta_trigram_kb": agg(runs, ["rss_delta_trigram_kb"]),
            "rss_steady_state_kb": agg(runs, ["rss", "steady_state_kb"]),
            "trigram_build_ms": agg(runs, ["trigram_build_ms"]),
            "picker_linear_median_run": runs[len(runs) // 2]["picker_linear"],
            "picker_trigram_median_run": runs[len(runs) // 2]["picker_trigram"],
            "picker_linear_p95_across_runs": {
                cls: agg(runs, ["picker_linear", cls, "p95_ms"]) for cls in runs[0]["picker_linear"]},
            "picker_trigram_p95_across_runs": {
                cls: agg(runs, ["picker_trigram", cls, "p95_ms"]) for cls in runs[0]["picker_trigram"]},
            "typo_recall_median_run": runs[len(runs) // 2]["typo_recall"],
            "first_picker_query_linear_ms": agg(runs, ["first_picker_query_linear_ms"]),
        }
        res["cold_runs"][fmt] = {"runs": runs, "summary": summary}
    res["codec"] = codec_bench()
    res["host_load_end"] = os.getloadavg()
    json.dump(res, open(out_path, "w"), indent=1)
    print(json.dumps({"bundle": bundle_info, "estimates": estimates,
                      "raw": res["cold_runs"]["raw"]["summary"],
                      "gz": res["cold_runs"]["gz"]["summary"],
                      "codec": res["codec"]}, indent=1))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        worker(sys.argv[2], sys.argv[3])
    else:
        parent(sys.argv[1])
