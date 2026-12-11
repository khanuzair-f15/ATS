"""Merge supplement_direct_pg{E}.json completion phases into the main
gate5_results_pg{E}.json c125_w1 corpus (the main PG16 run was killed
by a service restart after perf; the supplement rebuilt the identical
deterministic corpus and ran the missing suites).

Usage: venv python merge_supplement.py 16|17
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
engine = sys.argv[1]
main_path = HERE / f"gate5_results_pg{engine}.json"
supp_path = HERE / f"supplement_direct_pg{engine}.json"
main = json.loads(main_path.read_text())
supp = json.loads(supp_path.read_text())
c = main["corpora"]["c125_w1"]

# sanity: identical deterministic corpus
assert supp["corpus"]["achieved_density"] == c["achieved_density"], (
    supp["corpus"]["achieved_density"], c["achieved_density"])
assert supp["corpus"]["load_validation"] == c["load_validation"]

for name in ("python_reference", "concurrency", "interference",
             "timeout", "remediation"):
    c[name] = supp["suites"][name]
c["churn"] = supp["churn"]
c["epoch_publish"] = supp["epoch_publish"]
c["dict_flip"] = supp["dict_flip"]
c["dict_flip_restore"] = supp["dict_flip_restore"]
c["high_eligibility_packed"] = supp["high_eligibility_packed"]
c["high_eligibility_asgenerated_supplement"] = supp["high_eligibility_asgenerated"]
c["sql_decode_forced"] = supp["sql_decode_forced"]
c["supplement_provenance"] = (
    "python_reference/concurrency/interference/timeout/remediation/churn/"
    "epoch_publish/dict_flip/high_eligibility_packed measured by "
    f"supplement_direct.py on the identical rebuilt corpus after the main "
    f"run was killed by a service restart; variant/bound evidence in "
    f"supplement_direct_pg{engine}.json")
main_path.write_text(json.dumps(main, indent=2, default=str))
print(f"merged supplement into {main_path}")
print("c125_w1 keys:", sorted(c.keys()))
