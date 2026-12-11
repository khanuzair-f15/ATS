"""B-CAND-01 route (b) offline regression tests.

Clusterless singletons are self-canonical for C recompute/eligibility;
known duplicate losers (merge evidence) never are. PG-backed
end-to-end scenarios (singleton ingest -> eligible, loser recompute
-> ineligible, promotion transition) run in
``plans/track-c-resume-matching/c7-gate3-entry/candidate-prep/
test_singleton_recompute.py`` on disposable PG16+PG17.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

from jobindex.skills.matching.service import _ELIGIBLE
from jobindex.skills.worker import _servable, is_singleton_self_canonical


def _job(**kw):
    base = {
        "cluster_id": None,
        "merged_into_job_id": None,
        "is_canonical": False,
        "status": "open",
    }
    base.update(kw)
    return SimpleNamespace(**base)


def test_clusterless_singleton_is_self_canonical():
    assert is_singleton_self_canonical(_job())
    assert _servable(_job())


def test_duplicate_loser_with_merge_evidence_never_self_canonical():
    loser = _job(merged_into_job_id=uuid4())
    assert not is_singleton_self_canonical(loser)
    assert not _servable(loser)


def test_clustered_loser_not_servable_canonical_is():
    assert not _servable(_job(cluster_id=uuid4(), merged_into_job_id=uuid4()))
    assert _servable(_job(cluster_id=uuid4(), is_canonical=True))


def test_closed_singleton_not_servable():
    assert is_singleton_self_canonical(_job(status="closed"))
    assert not _servable(_job(status="closed"))
    assert not _servable(_job(status="stale"))


def test_matching_eligibility_sql_includes_singletons_not_losers():
    pred = "(j.is_canonical OR (j.cluster_id IS NULL AND j.merged_into_job_id IS NULL))"
    assert pred in _ELIGIBLE
