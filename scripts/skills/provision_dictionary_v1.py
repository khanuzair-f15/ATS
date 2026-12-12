"""Provision canonical dictionary v1 artefact from its preserved wrapper.

The 21.6 MB ``dictionary_v1.json`` is deliberately excluded from the
preserved repository tree (snapshot ceiling); the byte-exact canonical
artefact is preserved as ``preserved/dictionary_v1.json.gz.b64`` with
SHA-256 records in ``preserved/SHA256SUMS.txt`` and
``build/build_manifest.json``. This script materializes the artefact into
``build/`` for clean-checkout reproducibility (CI, tests), verifying every
hash fail-closed. Provisioning is NOT activation: dictionary v1 remains
DO NOT ACTIVATE (manifest ``activation.activatable`` is untouched and the
worker only loads a dictionary when a PG version is active).

Behaviour:
- target exists and matches manifest size+SHA-256 -> no-op;
- target exists but mismatches -> error, never overwritten;
- target absent -> decode wrapper, verify gz + decompressed hashes
  against SHA256SUMS/manifest (cross-checked), atomic write, re-verify;
- any mismatch -> error, no partial artefact left behind.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

_REL_SOURCE = "data/skill_dictionary/preserved/dictionary_v1.json.gz.b64"
_REL_TARGET = "data/skill_dictionary/build/dictionary_v1.json"
_REL_MANIFEST = "data/skill_dictionary/build/build_manifest.json"
_REL_SUMS = "data/skill_dictionary/preserved/SHA256SUMS.txt"


class ProvisionError(RuntimeError):
    """Raised when provisioning cannot verify the canonical artefact."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _expected_hashes(root: Path) -> tuple[str, int, str]:
    manifest = json.loads((root / _REL_MANIFEST).read_text(encoding="utf-8"))
    entry = manifest["artefacts"]["dictionary_v1.json"]
    manifest_sha, manifest_bytes = entry["sha256"], int(entry["bytes"])
    sums: dict[str, str] = {}
    for line in (root / _REL_SUMS).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, _, name = line.partition("  ")
        sums[name.strip()] = digest.strip()
    if sums.get("dictionary_v1.json") != manifest_sha:
        raise ProvisionError(
            "manifest/SHA256SUMS disagree on dictionary_v1.json hash; refusing"
        )
    gz_sha = sums.get("dictionary_v1.json.gz")
    if not gz_sha:
        raise ProvisionError("SHA256SUMS missing dictionary_v1.json.gz entry")
    return manifest_sha, manifest_bytes, gz_sha


def provision(repo_root: Path) -> Path:
    """Materialize build/dictionary_v1.json from the preserved wrapper."""
    root = Path(repo_root)
    target = root / _REL_TARGET
    expected_sha, expected_bytes, gz_sha = _expected_hashes(root)
    if target.exists():
        data = target.read_bytes()
        if len(data) == expected_bytes and _sha256(data) == expected_sha:
            return target
        raise ProvisionError(
            f"{_REL_TARGET} exists but does not match canonical v1 "
            f"(size/sha256); refusing to overwrite"
        )
    wrapper = (root / _REL_SOURCE).read_bytes()
    try:
        gz_data = base64.b64decode(wrapper, validate=False)
    except Exception as exc:
        raise ProvisionError(f"cannot base64-decode {_REL_SOURCE}: {exc}") from exc
    if _sha256(gz_data) != gz_sha:
        raise ProvisionError("decoded dictionary_v1.json.gz hash mismatch; refusing")
    try:
        data = gzip.decompress(gz_data)
    except Exception as exc:
        raise ProvisionError(f"cannot gunzip dictionary artefact: {exc}") from exc
    if len(data) != expected_bytes or _sha256(data) != expected_sha:
        raise ProvisionError(
            "decompressed dictionary_v1.json does not match canonical v1; refusing"
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".dictionary_v1.")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_name, target)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    written = target.read_bytes()
    if len(written) != expected_bytes or _sha256(written) != expected_sha:
        target.unlink(missing_ok=True)
        raise ProvisionError("written artefact failed re-verification; removed")
    return target


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    try:
        target = provision(root)
    except ProvisionError as exc:
        print(f"provision_dictionary_v1: {exc}", file=sys.stderr)
        return 1
    print(f"provision_dictionary_v1: {target} verified canonical v1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
