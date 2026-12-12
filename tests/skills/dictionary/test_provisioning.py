"""Regression tests for dictionary v1 provisioning (CI-2026-12-12-02).

Clean-checkout CI failed because build/dictionary_v1.json is excluded from
the preserved tree. Provisioning materializes it from the preserved
gz.b64 wrapper, hash-verified fail-closed; it is not activation.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = _ROOT / "scripts" / "skills" / "provision_dictionary_v1.py"
_spec = importlib.util.spec_from_file_location("provision_dictionary_v1", _SCRIPT)
assert _spec is not None and _spec.loader is not None
provision_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(provision_mod)

_PAYLOAD = b'{"skills": []}\n'


def _make_root(tmp_path: Path, payload: bytes = _PAYLOAD) -> Path:
    build = tmp_path / "data/skill_dictionary/build"
    preserved = tmp_path / "data/skill_dictionary/preserved"
    build.mkdir(parents=True)
    preserved.mkdir(parents=True)
    gz = gzip.compress(payload, mtime=0)
    (preserved / "dictionary_v1.json.gz.b64").write_bytes(base64.encodebytes(gz))
    sha = hashlib.sha256(payload).hexdigest()
    (build / "build_manifest.json").write_text(
        json.dumps(
            {"artefacts": {"dictionary_v1.json": {"bytes": len(payload), "sha256": sha}}}
        )
    )
    (preserved / "SHA256SUMS.txt").write_text(
        f"{hashlib.sha256(gz).hexdigest()}  dictionary_v1.json.gz\n"
        f"{sha}  dictionary_v1.json\n"
    )
    return tmp_path


def test_provision_materializes_verified_artefact(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    target = provision_mod.provision(root)
    assert target.read_bytes() == _PAYLOAD
    # Second run is a verified no-op.
    assert provision_mod.provision(root) == target


def test_provision_refuses_to_overwrite_drifted_target(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    target = root / "data/skill_dictionary/build/dictionary_v1.json"
    target.write_bytes(b"drifted")
    with pytest.raises(provision_mod.ProvisionError):
        provision_mod.provision(root)
    assert target.read_bytes() == b"drifted"


def test_provision_corrupt_wrapper_fails_closed(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    wrapper = root / "data/skill_dictionary/preserved/dictionary_v1.json.gz.b64"
    wrapper.write_bytes(base64.encodebytes(gzip.compress(b"other", mtime=0)))
    with pytest.raises(provision_mod.ProvisionError):
        provision_mod.provision(root)
    assert not (root / "data/skill_dictionary/build/dictionary_v1.json").exists()


def test_provision_manifest_sums_disagreement_fails_closed(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    sums = root / "data/skill_dictionary/preserved/SHA256SUMS.txt"
    sums.write_text(sums.read_text().replace("dictionary_v1.json\n", "x.json\n"))
    with pytest.raises(provision_mod.ProvisionError):
        provision_mod.provision(root)
