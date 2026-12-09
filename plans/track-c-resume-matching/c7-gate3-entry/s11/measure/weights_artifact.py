"""Deterministic synthetic weights artefacts for S11 measurement.

df distribution replicates gate3a-s1 add_epochs (zipf-ish, seed 7+v,
N_eligible=30,000); labelled synthetic — sizes are row-count driven.
Artefact bytes/SHA/df_vector_hash use workstream A's canonical format
(src/jobindex/skills/artifacts/weights.py) so PG registry pins and
app-side loads verify against the real A code.
"""
import os
import random
import sys

sys.path.insert(0, "/home/hatch/workspace/jobindex-q22/worktrees/"
                   "track-c-resume-matching-05/src")
from jobindex.skills.artifacts.weights import derive_weights_artifact

N_ELIGIBLE = 30000


def df_by_skill(skill_ids, version=1, epoch=2):
    if epoch == 0:  # sentinel: empty-corpus artefact, all zero-df
        return {sid: 0 for sid in skill_ids}
    rng = random.Random(7 + version)
    dfs = {}
    for i, sid in enumerate(skill_ids):
        dfs[sid] = max(0, int(N_ELIGIBLE * (0.25 / (1 + (i % 500))) * rng.random() * 2))
    return {sid: min(N_ELIGIBLE, dfs[sid] + (epoch - 1)) for sid in skill_ids}


def weights_artifact(skill_ids, version=1, epoch=2):
    return derive_weights_artifact(df_by_skill(skill_ids, version, epoch),
                                   frozenset(skill_ids), dict_version=version,
                                   weights_epoch=epoch,
                                   eligible_job_count=1 if epoch == 0 else N_ELIGIBLE)
