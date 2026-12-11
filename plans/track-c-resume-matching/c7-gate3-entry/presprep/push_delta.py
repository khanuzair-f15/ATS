#!/usr/bin/env python3
"""Track C preservation delta tooling (JI-PROMPT-2026-12-10 presprep).

Computes a push-files delta of a local HEAD tree vs a remote parent tree
cache (verify_tree.py cache format: {"commit": sha, "files": {path: blob}}),
generates a cbf5c510-schema manifest + a verify_tree-compatible verify
manifest + NUL paths file, and scans payload bytes for credentials and
restricted-data terms. Stdlib only; reads git objects, never the network.

Subcommands:
  delta    print delta summary JSON (added/changed/deleted/identical)
  manifest write manifest JSON + verify manifest + NUL paths file
  scan     credential/restricted scan over the payload set (exit 1 on hits)
  compare  dry-run: payload set vs a reference manifest, modulo manifest/
           package docs (exit 1 on any divergence)

Deletions are a hard stop: push-files cannot express them.
"""
import argparse, hashlib, json, os, re, subprocess, sys

MANIFEST_PATH = "plans/track-c-resume-matching/c7-gate3-entry/C7_GATE3C_GATE5_PRESERVATION_MANIFEST.json"
PACKAGE_PATH = "plans/track-c-resume-matching/c7-gate3-entry/C7_GATE3C_GATE5_PUSH_PACKAGE.md"
SELF_PATHS = {MANIFEST_PATH, PACKAGE_PATH}
SYNC_GLOB = ".muse-github-snapshot-sync.json"
MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_FILES = 2000
WARN_FILE_BYTES = 1024 * 1024

DEFAULT_EXCLUSIONS = [
    {"path": ".muse-github-snapshot-sync.json",
     "reason": "snapshot sync metadata; mandatory exclusion per snapshot-push guide"},
    {"path": "data/skill_dictionary/build/dictionary_v1.json",
     "reason": "build artefact exceeds 16MiB push-files cap; canonical v1 preserved remotely as .b64; dictionary v1 NOT ACTIVATED"},
    {"path": "data/skill_dictionary/upstream/esco/esco_concepts_v1.2.1.jsonl.gz",
     "reason": "binary gzip upstream source; push-files accepts UTF-8 only"},
    {"path": "data/skill_dictionary/upstream/esco/esco_skills_v1.2.1.jsonl.gz",
     "reason": "binary gzip; already remote in base64 form"},
    {"path": "data/skill_dictionary/upstream/onet/Software Skills.txt.gz",
     "reason": "binary gzip upstream source; push-files accepts UTF-8 only"},
    {"path": "data/skill_dictionary/upstream/onet/db_31_0_text.zip",
     "reason": "binary zip upstream source; push-files accepts UTF-8 only"},
]

# Same 10 pattern names as the cbf5c510 manifest secret_scan.
PATTERNS = {
    "private_key_header": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "aws_access_key": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "github_token": re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "openai_key": re.compile(rb"\bsk-[A-Za-z0-9_-]{32,}\b"),
    "bearer_token": re.compile(rb"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}"),
    "password_assignment": re.compile(rb"(?i)\bpassword\s*=\s*['\"][^'\"]{4,}['\"]"),
    "postgres_dsn_password": re.compile(rb"postgres(?:ql)?://[^:/@\s]+:[^@/\s]+@"),
    "jwt": re.compile(rb"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    "supabase_key": re.compile(rb"\bsbp_[A-Za-z0-9]{20,}\b|\bsb_secret_[A-Za-z0-9_-]{10,}\b"),
    "generic_secret_assignment": re.compile(rb"(?i)\b(?:secret|api[_-]?key|access[_-]?token)\s*=\s*['\"][A-Za-z0-9+/=_-]{16,}['\"]"),
}
SUSPICIOUS_NAME = re.compile(r"(?i)(^|/)(\.env(\..*)?|.*\.(pem|key|p12|pfx)|id_rsa.*|credentials.*|.*secret.*)$")
RESTRICTED_TERMS = [b"figma", b"boulevard"]
# figma/boulevard are permitted ONLY as restricted_no_retain policy names (M23).
RESTRICTED_ALLOWED = re.compile(rb"(?i)restricted_no_retain|restricted-no-retain|M23|policy|blocked|purge|clarification")


def git(*args, repo="."):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True).stdout


def head_tree(rev, repo="."):
    out = git("ls-tree", "-r", "-z", rev, repo=repo)
    tree = {}
    for entry in out.split(b"\0"):
        if not entry:
            continue
        meta, path = entry.split(b"\t", 1)
        tree[path.decode()] = meta.split()[2].decode()
    return tree


def blob_bytes(rev, path, repo="."):
    return git("cat-file", "blob", f"{rev}:{path}", repo=repo)


def load_remote_tree(cache_path, expect_commit=None):
    with open(cache_path) as f:
        data = json.load(f)
    if expect_commit and data.get("commit") != expect_commit:
        raise SystemExit(f"tree cache commit {data.get('commit')} != expected parent {expect_commit}; refetch via verify_tree.py --fetch-only")
    return data["files"]


def compute_delta(head, remote, exclusions, extra_self=()):
    excluded = {e["path"] for e in exclusions}
    self_paths = SELF_PATHS | set(extra_self)
    added, changed, deleted, identical = [], [], [], []
    for path, blob in sorted(head.items()):
        if path in self_paths or path in excluded or path.endswith(SYNC_GLOB):
            continue
        if path not in remote:
            added.append(path)
        elif remote[path] != blob:
            changed.append(path)
        else:
            identical.append(path)
    for path in sorted(remote):
        if path not in head:
            deleted.append(path)
    payload = sorted(added + changed)
    return {"added": added, "changed": changed, "deleted": deleted,
            "identical_count": len(identical), "payload": payload}


def payload_entries(rev, payload, added_set, repo="."):
    entries, total = [], 0
    for path in payload:
        data = blob_bytes(rev, path, repo=repo)
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise SystemExit(f"payload file is not valid UTF-8 (push-files rejects it): {path}")
        blob_sha = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        entries.append({"bytes": len(data),
                        "change": "added" if path in added_set else "changed",
                        "git_blob_sha1": blob_sha, "path": path,
                        "sha256": hashlib.sha256(data).hexdigest()})
        total += len(data)
    return entries, total


def scan_payload(rev, payload, repo="."):
    hits, restricted, suspicious = [], [], []
    for path in payload:
        if SUSPICIOUS_NAME.search(path):
            suspicious.append(path)
        data = blob_bytes(rev, path, repo=repo)
        for name, pat in PATTERNS.items():
            for m in pat.finditer(data):
                hits.append({"path": path, "pattern": name,
                             "offset": m.start(), "match_len": len(m.group())})
        low = data.lower()
        for term in RESTRICTED_TERMS:
            idx = 0
            while True:
                i = low.find(term, idx)
                if i < 0:
                    break
                window = data[max(0, i - 120):i + 120]
                if not RESTRICTED_ALLOWED.search(window):
                    restricted.append({"path": path, "term": term.decode(), "offset": i})
                idx = i + len(term)
    return {"files_scanned": len(payload), "patterns": sorted(PATTERNS),
            "credential_pattern_hits": hits, "suspicious_filenames": suspicious,
            "restricted_unclassified": restricted}


def check_caps(entries, total):
    problems = []
    if len(entries) + 2 > MAX_FILES:
        problems.append(f"push set {len(entries) + 2} exceeds {MAX_FILES}-file cap")
    if total > MAX_TOTAL_BYTES:
        problems.append(f"payload {total} B exceeds 16MiB cap")
    for e in entries:
        if e["bytes"] > WARN_FILE_BYTES:
            problems.append(f"payload file over 1MB (review): {e['path']} {e['bytes']} B")
    return problems


def build_manifest(rev, parent, branch, delta, entries, total, scan, exclusions, extra):
    manifest = {
        "base_remote": f"{branch}@{parent}",
        "branch": branch,
        "delta_basis": {"added": len(delta["added"]), "changed": len(delta["changed"]),
                        "deleted": len(delta["deleted"]),
                        "method": "HEAD tree blob SHAs vs remote tree cache (verify_tree cache); generated by presprep/push_delta.py"},
        "destination_parent": parent,
        "exclusions": exclusions,
        "files": entries,
        "local_head": rev,
        "payload_file_count": len(entries),
        "payload_total_bytes": total,
        "push_file_count": len(entries) + 2,
        "push_note": "push set = payload + manifest file + package doc (neither self-listed); verify with the companion verify manifest (path->blob), NOT this file directly (verify_tree.load_manifest does not parse the cbf5c510 schema)",
        "secret_scan": {**scan, "triage": "REQUIRED: human triage of every hit before approval; 0 hits expected"},
    }
    manifest.update(extra)
    return manifest


def verify_manifest(rev, entries, manifest_rel, package_rel, repo="."):
    """verify_tree.py-compatible: JSON list of {path, sha} incl. manifest+package blobs at rev."""
    items = [{"path": e["path"], "sha": e["git_blob_sha1"]} for e in entries]
    for rel in (manifest_rel, package_rel):
        data = blob_bytes(rev, rel, repo=repo)
        items.append({"path": rel, "sha": hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()})
    return sorted(items, key=lambda d: d["path"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["delta", "manifest", "scan", "compare"])
    ap.add_argument("--head", required=True, help="local rev (post-merge HEAD works; any rev)")
    ap.add_argument("--parent", required=True, help="remote parent commit SHA (40 hex)")
    ap.add_argument("--tree-cache", required=True, help="verify_tree cache JSON for --parent")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--branch", default="track-c/c7-gate3-entry")
    ap.add_argument("--exclusions", help="JSON list overriding DEFAULT_EXCLUSIONS")
    ap.add_argument("--reference", help="compare: reference manifest JSON")
    ap.add_argument("--out-dir", help="manifest: output directory")
    ap.add_argument("--manifest-rel", default=MANIFEST_PATH)
    ap.add_argument("--package-rel", default=PACKAGE_PATH)
    ap.add_argument("--extra-self", nargs="*", default=[], help="extra self-referential paths excluded from payload")
    a = ap.parse_args()

    exclusions = json.load(open(a.exclusions)) if a.exclusions else DEFAULT_EXCLUSIONS
    head = head_tree(a.head, repo=a.repo)
    remote = load_remote_tree(a.tree_cache, expect_commit=a.parent)
    delta = compute_delta(head, remote, exclusions, extra_self=a.extra_self)
    if delta["deleted"]:
        print(json.dumps({"error": "deletions present; push-files cannot express them; coordinator decision required (delete_file cards or scope change)",
                          "deleted": delta["deleted"]}, indent=1))
        return 1

    if a.command == "delta":
        print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in delta.items()}, indent=1))
        print(json.dumps({"payload": delta["payload"]}, indent=1))
        return 0

    entries, total = payload_entries(a.head, delta["payload"], set(delta["added"]), repo=a.repo)
    caps = check_caps(entries, total)
    if caps:
        print(json.dumps({"cap_problems": caps}, indent=1))
        return 1

    if a.command == "scan":
        scan = scan_payload(a.head, delta["payload"], repo=a.repo)
        print(json.dumps(scan, indent=1))
        bad = scan["credential_pattern_hits"] or scan["suspicious_filenames"] or scan["restricted_unclassified"]
        return 1 if bad else 0

    if a.command == "compare":
        ref = json.load(open(a.reference))
        ref_map = {f["path"]: (f["git_blob_sha1"], f["sha256"], f["bytes"]) for f in ref["files"]}
        mine = {e["path"]: (e["git_blob_sha1"], e["sha256"], e["bytes"]) for e in entries}
        only_ref = sorted(set(ref_map) - set(mine))
        only_mine = sorted(set(mine) - set(ref_map))
        differ = sorted(p for p in set(ref_map) & set(mine) if ref_map[p] != mine[p])
        print(json.dumps({"reference_payload": len(ref_map), "generated_payload": len(mine),
                          "only_in_reference": only_ref, "only_in_generated": only_mine,
                          "differing": differ}, indent=1))
        return 1 if (only_ref or only_mine or differ) else 0

    # manifest
    scan = scan_payload(a.head, delta["payload"], repo=a.repo)
    manifest = build_manifest(a.head, a.parent, a.branch, delta, entries, total, scan, exclusions, {})
    os.makedirs(a.out_dir, exist_ok=True)
    mpath = os.path.join(a.out_dir, "NEXT_MANIFEST.json")
    with open(mpath, "w") as f:
        json.dump(manifest, f, indent=1, sort_keys=True)
        f.write("\n")
    vpath = os.path.join(a.out_dir, "NEXT_VERIFY_MANIFEST.json")
    with open(vpath, "w") as f:
        json.dump(verify_manifest(a.head, entries, a.manifest_rel, a.package_rel, repo=a.repo), f, indent=1, sort_keys=True)
        f.write("\n")
    ppath = os.path.join(a.out_dir, "NEXT_PUSH_PATHS.nul")
    paths = sorted([e["path"] for e in entries] + [a.manifest_rel, a.package_rel])
    with open(ppath, "wb") as f:
        f.write(b"\0".join(p.encode() for p in paths) + b"\0")
    print(json.dumps({"manifest": mpath, "manifest_sha256": hashlib.sha256(open(mpath, "rb").read()).hexdigest(),
                      "verify_manifest": vpath, "paths_file": ppath,
                      "payload": len(entries), "push_files": len(paths), "total_bytes": total,
                      "scan_hits": len(scan["credential_pattern_hits"]),
                      "restricted_unclassified": len(scan["restricted_unclassified"])}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
