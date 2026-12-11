"""B-CAND-01 route (b) + epoch manager: overlay C onto the candidate.

Verification-only overlay (candidate tree stays uncommitted; revert
with ``git -C <candidate> checkout -- .`` and delete the 0046/0047
files):

- migrations: C worktree 0036 renumbered to candidate 0046, and
  0037 (epoch manager, renumbered from 0036 at final assembly
  2026-12-11) to candidate 0047;
- src: C-owned files copied where candidate == C base
  (skills/worker.py, skills/matching/service.py,
  skills/artifacts/__init__.py, skills/artifacts/epoch_manager.py),
  targeted Gate 3c seam edits where candidate diverged
  (db/ingestion.py, db/greenhouse_ingestion.py, db/models.py
  constraint/index text).
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
WT = HERE.parents[3]
CAND = WT.parents[1] / "repo-integration-candidate"


def replace(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text, f"{path}: pattern missing: {old[:60]}"
    path.write_text(text.replace(old, new, 1))


def main() -> None:
    # Migration 0046 (pure renumber of C 0036).
    mig = (WT / "migrations/versions/0036_c_singleton_self_canonical.py").read_text()
    mig = mig.replace('"0036_c_singleton_self_canonical"', '"0046_c_singleton_self_canonical"')
    mig = mig.replace('"0035_c_epoch_suspect_atomicity"', '"0045_c_epoch_suspect_atomicity"')
    (CAND / "migrations/versions/0046_c_singleton_self_canonical.py").write_text(mig)

    # Migration 0047 (pure renumber of C 0037 epoch manager).
    mig = (WT / "migrations/versions/0037_c_epoch_manager.py").read_text()
    mig = mig.replace('"0037_c_epoch_manager"', '"0047_c_epoch_manager"')
    mig = mig.replace('"0036_c_singleton_self_canonical"', '"0046_c_singleton_self_canonical"')
    (CAND / "migrations/versions/0047_c_epoch_manager.py").write_text(mig)

    # C-owned src files identical at base: copy fixed versions.
    for rel in ("src/jobindex/skills/worker.py", "src/jobindex/skills/matching/service.py",
                "src/jobindex/skills/artifacts/__init__.py",
                "src/jobindex/skills/artifacts/epoch_manager.py"):
        (CAND / rel).write_text((WT / rel).read_text())

    # Generic ingestion Gate 3c firing seam (candidate-diverged file).
    ing = CAND / "src/jobindex/db/ingestion.py"
    replace(ing, "    recompute_jobs,\n)", "    is_singleton_self_canonical,\n    recompute_jobs,\n)")
    replace(
        ing,
        "                elif job.is_canonical:\n                    canonical_ids.add(job.id)",
        "                elif job.is_canonical or is_singleton_self_canonical(job):\n"
        "                    canonical_ids.add(job.id)",
    )

    # Greenhouse Gate 3c firing seam.
    gh = CAND / "src/jobindex/db/greenhouse_ingestion.py"
    replace(
        gh,
        "from jobindex.skills.worker import extract_occurrences, load_runtime, recompute_jobs",
        "from jobindex.skills.worker import (\n"
        "    extract_occurrences,\n"
        "    is_singleton_self_canonical,\n"
        "    load_runtime,\n"
        "    recompute_jobs,\n"
        ")",
    )
    replace(
        gh,
        "from jobindex.db.models import ChangeEvent, FetchRun, Job, JobOccurrence, Source",
        "from jobindex.db.models import ChangeEvent, FetchRun, Job, JobCluster, JobOccurrence, Source",
    )
    # The candidate's conditional local JobCluster import would
    # shadow the new module-level import (UnboundLocalError when the
    # branch is not taken); the module import covers both uses.
    replace(gh, "        from jobindex.db.models import JobCluster\n", "")
    replace(
        gh,
        "        canonical_ids = {\n"
        "            job.id for job in skill_touched if job.is_canonical and job.status == JobStatus.OPEN\n"
        "        }",
        "        canonical_ids = set()\n"
        "        for job in skill_touched:\n"
        "            if job.cluster_id is not None:\n"
        "                cluster = await session.get(JobCluster, job.cluster_id)\n"
        "                if cluster is not None:\n"
        "                    canonical_ids.add(cluster.canonical_job_id)\n"
        "            elif job.is_canonical or is_singleton_self_canonical(job):\n"
        "                canonical_ids.add(job.id)",
    )

    # ORM parity: C constraint + C skill index predicates.
    models = CAND / "src/jobindex/db/models.py"
    replace(
        models,
        '"NOT skill_match_eligible OR (is_canonical AND status = \'open\')"',
        '"NOT skill_match_eligible OR ((is_canonical OR "\n'
        '            "(cluster_id IS NULL AND merged_into_job_id IS NULL)) AND status = \'open\')"',
    )
    replace(
        models,
        '"AND status = \'open\' AND is_canonical"\n            ),',
        '"AND status = \'open\' AND (is_canonical OR "\n'
        '                "(cluster_id IS NULL AND merged_into_job_id IS NULL))"\n            ),',
    )
    replace(
        models,
        'postgresql_where=text("skill_provenance_state = \'stale\' AND is_canonical")',
        'postgresql_where=text(\n'
        '                "skill_provenance_state = \'stale\' AND (is_canonical OR "\n'
        '                "(cluster_id IS NULL AND merged_into_job_id IS NULL))"\n'
        "            )",
    )
    print("overlay applied to", CAND)


if __name__ == "__main__":
    main()
