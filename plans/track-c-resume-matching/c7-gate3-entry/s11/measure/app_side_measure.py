"""S11 app-side measurement (local/disposable, labelled) using
workstream A's real loader (src/jobindex/skills/artifacts/loader.py).

Parent builds an S11 bundle (dictionary_v1.json + id_registry.json +
A-built manifest + A-derived weights artefacts for retained epochs
1-2), measures bundle sizes (raw + gz9), then spawns cold worker
subprocesses that load+verify via A load_dictionary/load_weights,
take a first skill lookup, and bench the picker: A's search_labels
(prefix/substring over labels+aliases) and a trigram-equivalent
inverted index over the 6,309 labels (pg_trgm padding/Jaccard),
240 seeded queries each, p50/p95. Formats: raw bundle (deployment
shape) and gz (decompress-then-load, transfer shape).
Hosted/Vercel behaviour not measured.
"""
import bisect
import gzip
import json
import os
import random
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = "/home/hatch/workspace/jobindex-q22/worktrees/track-c-resume-matching-05/src"
BUILD_DIR = ("/home/hatch/workspace/jobindex-q22/worktrees/track-c-resume-matching-05"
             "/data/skill_dictionary/build")
sys.path.insert(0, HERE)
sys.path.insert(0, SRC)


def rss_kb():
    for line in open("/proc/self/status"):
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    return None


def trigrams(text):
    padded = "  " + text + " "
    return {padded[i:i + 3] for i in range(len(padded) - 2)}


def worker(bundle_dir, fmt):
    from pathlib import Path
    t_spawn_ref = time.time()
    t0 = time.perf_counter()
    rss0 = rss_kb()
    stages = {}
    bdir = Path(bundle_dir)
    if fmt == "gz":
        t = time.perf_counter()
        raw_dir = Path(bundle_dir + "_raw")
        raw_dir.mkdir(exist_ok=True)
        for f in bdir.glob("*.gz"):
            (raw_dir / f.name[:-3]).write_bytes(gzip.decompress(f.read_bytes()))
        stages["decompress_bundle_ms"] = (time.perf_counter() - t) * 1000
        bdir = raw_dir
    from jobindex.skills.artifacts.loader import (EpochPointer, VersionPointer,
                                                  load_dictionary, load_weights)
    manifest = json.loads((bdir / "manifest_v1.json").read_bytes())
    pointer = VersionPointer(dict_version=1,
                             artifact_sha256=manifest["artifact_sha256"],
                             id_registry_sha256=manifest["id_registry_sha256"])
    t = time.perf_counter()
    loaded = load_dictionary(bdir, "manifest_v1.json", pointer=pointer)
    stages["load_dictionary_verify_ms"] = (time.perf_counter() - t) * 1000
    wmeta = json.loads((bdir / "weights_v1_e2.json").read_bytes())
    from jobindex.skills.artifacts.weights import sha256_hex
    epoch = EpochPointer(dict_version=1, weights_epoch=2,
                         weights_artifact_sha256=sha256_hex((bdir / "weights_v1_e2.json").read_bytes()),
                         df_vector_hash=wmeta["df_vector_hash"])
    t = time.perf_counter()
    weights = load_weights(bdir, "weights_v1_e2.json", dictionary=loaded, epoch=epoch)
    stages["load_weights_verify_ms"] = (time.perf_counter() - t) * 1000
    rss1 = rss_kb()
    # first skill lookup: alias -> skill -> weight
    t = time.perf_counter()
    probe = next(iter(loaded.aliases_by_normalized))
    sid = loaded.aliases_by_normalized[probe][0].skill_id
    _ = (loaded.skills[sid].label, weights.weights[sid])
    first_lookup_ms = (time.perf_counter() - t) * 1000
    first_lookup_epoch = time.time()
    # picker benches
    rng = random.Random(20261209)
    labels = sorted((s.label_normalized, s.skill_id) for s in loaded.skills.values())
    sample = [rng.choice(labels)[0] for _ in range(240)]
    prefix_q = [lab[:rng.randint(3, 6)] for lab in sample[:120]]
    fuzzy_q = []
    for lab in sample[120:]:
        if len(lab) >= 6:
            i = rng.randint(1, len(lab) - 2)
            fuzzy_q.append(lab[:i] + lab[i + 1:])
        else:
            fuzzy_q.append(lab)
    t = time.perf_counter()
    tri_index, skill_tris = {}, {}
    for lab, sid2 in labels:
        ts = trigrams(lab)
        skill_tris[sid2] = ts
        for tg in ts:
            tri_index.setdefault(tg, []).append(sid2)
    tri_build_ms = (time.perf_counter() - t) * 1000

    def trigram_search(q, k=10):
        qts = trigrams(q)
        cand = {}
        for tg in qts:
            for s3 in tri_index.get(tg, ()):
                cand[s3] = cand.get(s3, 0) + 1
        scored = sorted(((inter / (len(qts) + len(skill_tris[s3]) - inter), s3)
                         for s3, inter in cand.items()), reverse=True)
        return [s3 for _, s3 in scored[:k]]

    def bench(fn, queries):
        lat = []
        for q in queries:
            t = time.perf_counter_ns()
            fn(q)
            lat.append((time.perf_counter_ns() - t) / 1e6)
        lat.sort()
        n = len(lat)
        return {"n": n, "p50_ms": round(lat[n // 2], 3),
                "p95_ms": round(lat[min(n - 1, int(n * 0.95))], 3),
                "max_ms": round(lat[-1], 3), "mean_ms": round(sum(lat) / n, 3)}

    picker = {
        "A_search_labels_prefix_queries": bench(lambda q: loaded.search_labels(q), prefix_q),
        "A_search_labels_fuzzy_queries": bench(lambda q: loaded.search_labels(q), fuzzy_q),
        "trigram_equivalent_fuzzy_queries": bench(trigram_search, fuzzy_q),
        "trigram_index_build_ms": round(tri_build_ms, 2),
        "picker_index_entries": len(loaded.picker_index),
    }
    print(json.dumps({
        "format": fmt, "stages_ms": {k: round(v, 2) for k, v in stages.items()},
        "load_to_first_lookup_ms": round(sum(stages.values()) + first_lookup_ms, 2),
        "first_lookup_ms": round(first_lookup_ms, 3),
        "rss_before_kb": rss0, "rss_after_kb": rss1,
        "rss_delta_kb": (rss1 - rss0) if rss0 and rss1 else None,
        "proc_start_epoch": t_spawn_ref, "first_lookup_epoch": first_lookup_epoch,
        "skills": len(loaded.skills), "picker": picker}))


def median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2]


def parent(out_path):
    from weights_artifact import weights_artifact
    from jobindex.skills.artifacts.manifest import build_manifest
    d = json.load(open(f"{BUILD_DIR}/dictionary_v1.json"))
    skill_ids = [s["skill_id"] for s in d["skills"]]
    bundle = "/tmp/s11_bundle"
    shutil.rmtree(bundle, ignore_errors=True)
    shutil.rmtree(bundle + "_gz", ignore_errors=True)
    shutil.rmtree(bundle + "_gz_raw", ignore_errors=True)
    os.makedirs(bundle)
    dict_raw = open(f"{BUILD_DIR}/dictionary_v1.json", "rb").read()
    reg_raw = open(f"{BUILD_DIR}/id_registry.json", "rb").read()
    manifest = build_manifest(dict_raw, reg_raw, artifact_file="dictionary_v1.json",
                              id_registry_file="id_registry.json",
                              provenance_refs=("build_manifest.json:3b9f3598",),
                              built_utc="2026-12-08 00:15 UTC")
    files = {"dictionary_v1.json": dict_raw, "id_registry.json": reg_raw,
             "manifest_v1.json": json.dumps(manifest.to_json_dict(), indent=1).encode()}
    for ep in (1, 2):  # retained epochs at the approved 2-epoch design point
        files[f"weights_v1_e{ep}.json"] = weights_artifact(skill_ids, 1, ep).canonical_bytes()
    for name, data in files.items():
        open(f"{bundle}/{name}", "wb").write(data)
    gz_dir = bundle + "_gz"
    os.makedirs(gz_dir)
    bundle_info = {}
    tot_raw = tot_gz = 0
    for name, data in files.items():
        gz = gzip.compress(data, compresslevel=9)
        open(f"{gz_dir}/{name}.gz", "wb").write(gz)
        bundle_info[name] = {"raw_bytes": len(data), "gz9_bytes": len(gz)}
        tot_raw += len(data); tot_gz += len(gz)
    res = {"label": "app-side local/disposable (cloud VM, CPython, A loader @811a4d9); hosted not measured",
           "host_load_start": os.getloadavg(),
           "bundle": {"files": bundle_info, "total_raw_bytes": tot_raw,
                      "total_gz9_bytes": tot_gz,
                      "total_gz9_mib": round(tot_gz / 1048576, 3),
                      "note": "dictionary + id_registry + manifest + weights epochs 1-2 (2-epoch retention)"},
           "cold_runs": {}}
    env = dict(os.environ, PYTHONPATH=SRC)
    for fmt, bdir in [("raw", bundle), ("gz", gz_dir)]:
        runs = []
        for _ in range(5):
            spawn = time.time()
            p = subprocess.run([sys.executable, os.path.abspath(__file__),
                                "--worker", bdir, fmt],
                               capture_output=True, text=True, timeout=600, env=env)
            if p.returncode != 0:
                raise RuntimeError(p.stderr[-3000:])
            r = json.loads(p.stdout.strip().splitlines()[-1])
            r["cold_start_spawn_to_first_lookup_ms"] = round(
                (r["first_lookup_epoch"] - spawn) * 1000, 2)
            runs.append(r)
        res["cold_runs"][fmt] = {
            "runs": runs,
            "median_load_to_first_lookup_ms": median([r["load_to_first_lookup_ms"] for r in runs]),
            "median_cold_start_spawn_to_first_lookup_ms": median(
                [r["cold_start_spawn_to_first_lookup_ms"] for r in runs]),
            "median_rss_delta_kb": median([r["rss_delta_kb"] for r in runs]),
            "median_stages_ms": {k: median([r["stages_ms"][k] for r in runs])
                                 for k in runs[0]["stages_ms"]},
            "picker_median_run": runs[len(runs) // 2]["picker"]}
    res["host_load_end"] = os.getloadavg()
    json.dump(res, open(out_path, "w"), indent=1)
    print(json.dumps({"bundle": res["bundle"],
                      "raw": {k: v for k, v in res["cold_runs"]["raw"].items() if k != "runs"},
                      "gz": {k: v for k, v in res["cold_runs"]["gz"].items() if k != "runs"}}, indent=1))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        worker(sys.argv[2], sys.argv[3])
    else:
        parent(sys.argv[1])
