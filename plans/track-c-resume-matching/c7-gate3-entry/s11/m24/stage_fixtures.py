"""Stage S11 M24 artifact fixtures (disposable; labelled).

Stages two contract-format artifact directories:

* ``v1/`` — canonical dictionary v1 (``3b9f3598…``) + its ID registry.
* ``v2/`` — determinism candidate (``f491ecea…``), rebuilt in an
  isolated tree copy with the fixed build code. UNAPPROVED test
  fixture only; never an activation candidate.

Each directory holds ``dictionary_v<n>.json``, ``id_registry.json``
and ``artifact_manifest.json`` in the workstream-A contract format
``{dict_version, artifact_sha256, id_registry_sha256, format_version}``.

Usage: stage_fixtures.py [out_dir]   (default ~/workspace/jobindex-q22/s11m24-scratch/fixtures)
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

WORKTREE = Path(__file__).resolve().parents[5]
BUILD = WORKTREE / "data/skill_dictionary/build"
V1_SHA = "3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e"
V2_SHA = "f491ecea44555f888b26e02eab13fbefe233f3df9283da81b30d558d2c40ba03"
FORMAT_VERSION = 1


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rebuild_v2(tree: Path) -> Path:
    if tree.exists():
        shutil.rmtree(tree)
    tree.mkdir(parents=True)
    for name in ("data", "scripts", "src"):
        shutil.copytree(WORKTREE / name, tree / name)
    env = {**os.environ, "SOURCE_DATE_EPOCH": "1765152000", "PYTHONHASHSEED": "0"}
    subprocess.run(
        [sys.executable, "scripts/skills/build_dictionary.py", "--dict-version", "2"],
        cwd=tree, env=env, check=True, capture_output=True, text=True,
    )
    return tree / "data/skill_dictionary/build"


def stage(out: Path, version: int, artifact: Path, registry: Path, expected: str) -> dict:
    actual = sha256(artifact)
    if actual != expected:
        raise SystemExit(f"v{version} artifact sha {actual} != expected {expected}")
    dest = out / f"v{version}"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(artifact, dest / f"dictionary_v{version}.json")
    shutil.copyfile(registry, dest / "id_registry.json")
    manifest = {
        "dict_version": version,
        "artifact_sha256": actual,
        "id_registry_sha256": sha256(registry),
        "format_version": FORMAT_VERSION,
    }
    (dest / "artifact_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def main() -> int:
    default = Path.home() / "workspace/jobindex-q22/s11m24-scratch/fixtures"
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else default
    out.mkdir(parents=True, exist_ok=True)
    v2_build = rebuild_v2(out / "_v2tree")
    manifests = {
        "v1": stage(out, 1, BUILD / "dictionary_v1.json", BUILD / "id_registry.json", V1_SHA),
        "v2": stage(out, 2, v2_build / "dictionary_v2.json", v2_build / "id_registry.json", V2_SHA),
    }
    shutil.rmtree(out / "_v2tree")
    (out / "FIXTURES.json").write_text(json.dumps({
        "manifests": manifests,
        "v2_label": "determinism candidate f491ecea... UNAPPROVED test fixture only",
    }, indent=1) + "\n")
    print(json.dumps(manifests, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
