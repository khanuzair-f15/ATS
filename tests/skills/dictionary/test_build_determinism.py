"""Dictionary build determinism regression tests (C1 follow-up).

The v1 build was hash-seed dependent: set iteration order fed seeded
sampling. These tests pin the fix: synthetic frequencies and ID
allocation must be byte-identical across PYTHONHASHSEED values and
across input insertion orders, on a reduced fixture.
"""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BUILD_SCRIPT = ROOT / "scripts" / "skills" / "build_dictionary.py"


def _load_build_module():  # type: ignore[no-untyped-def]
    # The build script imports jobindex.skills... from this checkout's
    # src/; make sure an already-imported jobindex package (e.g. from
    # an editable install of another checkout) can see it.
    src = str(ROOT / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    jobindex = sys.modules.get("jobindex")
    if jobindex is not None and hasattr(jobindex, "__path__"):
        pkg_dir = str(ROOT / "src" / "jobindex")
        if pkg_dir not in jobindex.__path__:
            jobindex.__path__.append(pkg_dir)
    spec = importlib.util.spec_from_file_location("build_dictionary", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture_weights() -> dict[str, float]:
    return {f"esco:uri-{i:04d}": 1.0 + (i % 7) for i in range(300)} | {
        f"onet:tech-{i:04d}": 1.0 + (i % 5) for i in range(120)
    }


def _fixture_concept_keys() -> dict[str, dict]:
    keys: dict[str, dict] = {}
    for i in range(60):
        # Duplicate normalized labels across keys exercise the final
        # tiebreaker in order_concept_keys.
        keys[f"esco:uri-{i:04d}"] = {"label": f"Skill {i % 9}", "domain": "x"}
    for i in range(30):
        keys[f"onet:tech-{i:04d}"] = {"label": f"Tech {i % 4}", "domain": "x"}
    keys["jobindex:coined"] = {"label": "Coined", "domain": "x"}
    return keys


_SNIPPET = """
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("build_dictionary", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
weights = {f"esco:uri-{i:04d}": 1.0 + (i % 7) for i in range(300)}
weights.update({f"onet:tech-{i:04d}": 1.0 + (i % 5) for i in range(120)})
df = module.synthetic_frequencies(weights)
keys = {}
for i in range(60):
    keys[f"esco:uri-{i:04d}"] = {"label": f"Skill {i % 9}", "domain": "x"}
for i in range(30):
    keys[f"onet:tech-{i:04d}"] = {"label": f"Tech {i % 4}", "domain": "x"}
keys["jobindex:coined"] = {"label": "Coined", "domain": "x"}
registry = {"onet:tech-0000": {"skill_id": 7, "concept_key": "onet:tech-0000",
                               "allocated_in": 1, "allocation_basis": "fixture"}}
ids = module.allocate_ids(keys, registry, 2)
print(json.dumps({"df": dict(df), "ids": ids}, sort_keys=True))
"""


def _run_snippet(hashseed: str) -> bytes:
    env = dict(os.environ, PYTHONHASHSEED=hashseed)
    result = subprocess.run(  # noqa: S603 - fixed interpreter + in-repo script, test-only
        [sys.executable, "-c", _SNIPPET, str(BUILD_SCRIPT)],
        capture_output=True,
        env=env,
        check=True,
    )
    return result.stdout


def test_sampling_and_allocation_hash_seed_independent() -> None:
    outputs = {_run_snippet(seed) for seed in ("0", "42", "12345")}
    assert len(outputs) == 1, "build outputs differ across PYTHONHASHSEED values"


def test_allocation_insertion_order_independent() -> None:
    module = _load_build_module()
    keys = _fixture_concept_keys()
    reversed_keys = dict(reversed(list(keys.items())))
    registry_a = {"onet:tech-0000": {"skill_id": 7, "concept_key": "onet:tech-0000"}}
    registry_b = {"onet:tech-0000": {"skill_id": 7, "concept_key": "onet:tech-0000"}}
    ids_a = module.allocate_ids(keys, registry_a, 2)
    ids_b = module.allocate_ids(reversed_keys, registry_b, 2)
    assert ids_a == ids_b
    assert ids_a["onet:tech-0000"] == 7  # existing ID never remapped


def test_synthetic_frequencies_repeatable() -> None:
    module = _load_build_module()
    first = module.synthetic_frequencies(_fixture_weights())
    second = module.synthetic_frequencies(_fixture_weights())
    assert json.dumps(dict(first), sort_keys=True) == json.dumps(dict(second), sort_keys=True)
