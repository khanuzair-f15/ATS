"""M24 residual item (1), offline half: epoch-manager resolver logic.

Pins the section 4.2 safety determination (Python mirror of the 0036
definer), the resolve-then-publish ordering, bounded drift retries,
the empty-base sentinel, and idempotency — all against an in-memory
store implementing the definer semantics. The PG half
(test_epoch_manager_pg.py) proves the same flows through the real
definer functions.
"""

from __future__ import annotations

import pytest

from jobindex.skills.artifacts.epoch_manager import (
    EpochExists,
    EpochManagerError,
    EpochPublishDrift,
    PermissionRow,
    input_fingerprint,
    permission_fingerprint,
    resolve_suspects,
    safety_decision,
)
from jobindex.skills.artifacts.transitions import StagedEpoch
from jobindex.skills.artifacts.weights import df_vector_hash

SKILLS = frozenset({101, 102, 103})


def _full(df: dict[int, int]) -> dict[int, int]:
    return {sid: df.get(sid, 0) for sid in sorted(SKILLS)}


class FakeEpochStore:
    """In-memory EpochManagerStore mirroring the 0036 definer semantics."""

    def __init__(self, *, live_df: dict[int, int], live_n: int) -> None:
        self.live = (dict(live_df), live_n)
        self.epochs: dict[int, dict[str, object]] = {}
        self.published: list[StagedEpoch] = []
        self.drift_failures = 0
        self.exists_failures = 0

    def add_epoch(self, epoch: int, *, status: str, df: dict[int, int], n: int,
                  pre_suspect: str | None = None) -> None:
        self.epochs[epoch] = {
            "status": status,
            "pre_suspect_status": pre_suspect,
            "df_hash": df_vector_hash(_full(df)),
            "n": n,
            "dropped": False,
        }

    # -- EpochManagerStore -------------------------------------------------
    def suspect_epochs(self, dict_version: int) -> tuple[int, ...]:
        return tuple(sorted(
            we for we, row in self.epochs.items()
            if row["status"] == "suspect" and not row["dropped"]))

    def resolve_suspect(self, dict_version: int, weights_epoch: int) -> str:
        row = self.epochs[weights_epoch]
        if row["status"] != "suspect":
            return "not_suspect"
        live_df, live_n = self.live
        decision = safety_decision(
            epoch_df_vector_hash=str(row["df_hash"]),
            epoch_eligible_job_count=int(row["n"]),  # type: ignore[arg-type]
            live_df_vector_hash=df_vector_hash(_full(live_df)),
            live_eligible_job_count=live_n,
        )
        if decision == "clear":
            restored = str(row["pre_suspect_status"] or "superseded")
            if restored == "current" and any(
                    other["status"] == "current"
                    for we, other in self.epochs.items() if we != weights_epoch):
                restored = "superseded"
            row["status"] = restored
            row["pre_suspect_status"] = None
            return f"cleared_{restored}"
        row["status"] = "unsafe"
        row["dropped"] = True
        row["pre_suspect_status"] = None
        return "condemned_unsafe"

    def servable_current(self, dict_version: int) -> int | None:
        for we, row in self.epochs.items():
            if row["status"] == "current" and not row["dropped"]:
                return we
        return None

    def live_df(self, dict_version: int) -> tuple[dict[int, int], int]:
        return dict(self.live[0]), self.live[1]

    def all_skill_ids(self, dict_version: int) -> frozenset[int]:
        return SKILLS

    def permission_rows(self, dict_version: int) -> tuple[PermissionRow, ...]:
        return (PermissionRow("p1-t1", "approve", True, "permitted"),)

    def next_epoch(self, dict_version: int) -> int:
        return max(self.epochs, default=0) + 1

    def publish_fresh(self, dict_version: int, staged: StagedEpoch) -> int:
        if self.drift_failures:
            self.drift_failures -= 1
            raise EpochPublishDrift("df drift")
        if self.exists_failures:
            self.exists_failures -= 1
            raise EpochExists("already exists")
        artifact = staged.artifact
        live_df, live_n = self.live
        assert artifact.df_vector_hash == df_vector_hash(_full(live_df))
        assert artifact.eligible_job_count == live_n
        for row in self.epochs.values():
            if row["status"] == "current":
                row["status"] = "superseded"
        self.epochs[artifact.weights_epoch] = {
            "status": "current", "pre_suspect_status": None,
            "df_hash": artifact.df_vector_hash, "n": live_n, "dropped": False,
        }
        self.published.append(staged)
        return artifact.weights_epoch


def test_safety_decision_requires_hash_and_n() -> None:
    h = df_vector_hash(_full({101: 2}))
    assert safety_decision(epoch_df_vector_hash=h, epoch_eligible_job_count=3,
                           live_df_vector_hash=h, live_eligible_job_count=3) == "clear"
    # Same df vector, different N: weights differ -> condemn.
    assert safety_decision(epoch_df_vector_hash=h, epoch_eligible_job_count=3,
                           live_df_vector_hash=h, live_eligible_job_count=4) == "condemn"
    # Same N, different df -> condemn.
    other = df_vector_hash(_full({101: 1, 102: 1}))
    assert safety_decision(epoch_df_vector_hash=h, epoch_eligible_job_count=3,
                           live_df_vector_hash=other, live_eligible_job_count=3) == "condemn"


def test_condemned_current_replaced_by_fresh_publish() -> None:
    store = FakeEpochStore(live_df={101: 1}, live_n=1)  # post-revoke base
    store.add_epoch(1, status="suspect", df={101: 2}, n=2, pre_suspect="current")
    report = resolve_suspects(store, 11)
    assert report.resolutions == ((1, "condemned_unsafe"),)
    assert report.published_epoch == 2
    assert store.epochs[1]["status"] == "unsafe" and store.epochs[1]["dropped"]
    assert store.servable_current(11) == 2
    # Published artefact carries the post-revoke df, definer-verifiable.
    assert store.published[0].artifact.df_counts == _full({101: 1})
    assert store.published[0].trigger_kind == "skill_revoke"


def test_cleared_current_resumes_without_publish() -> None:
    # Revocation did not change the serving df (revoked source had no
    # eligible jobs in the base): proof clears, no fresh epoch needed.
    store = FakeEpochStore(live_df={101: 2, 102: 1}, live_n=2)
    store.add_epoch(1, status="suspect", df={101: 2, 102: 1}, n=2, pre_suspect="current")
    report = resolve_suspects(store, 11)
    assert report.resolutions == ((1, "cleared_current"),)
    assert report.published_epoch is None
    assert store.servable_current(11) == 1


def test_cleared_predecessor_behind_fresh_current() -> None:
    # A fresh epoch already published while epoch 1 was suspect; the
    # clear proof restores epoch 1 as superseded, never a second current.
    store = FakeEpochStore(live_df={101: 1}, live_n=1)
    store.add_epoch(1, status="suspect", df={101: 1}, n=1, pre_suspect="current")
    store.add_epoch(2, status="current", df={101: 1}, n=1)
    report = resolve_suspects(store, 11)
    assert report.resolutions == ((1, "cleared_superseded"),)
    assert report.published_epoch is None
    assert store.servable_current(11) == 2


def test_empty_base_publishes_nothing_sentinel() -> None:
    store = FakeEpochStore(live_df={}, live_n=0)
    store.add_epoch(1, status="suspect", df={101: 1}, n=1, pre_suspect="current")
    report = resolve_suspects(store, 11)
    assert report.resolutions == ((1, "condemned_unsafe"),)
    assert report.published_epoch is None and report.sentinel_empty_base
    assert store.servable_current(11) is None


def test_idempotent_noop_when_healthy() -> None:
    store = FakeEpochStore(live_df={101: 1}, live_n=1)
    store.add_epoch(1, status="current", df={101: 1}, n=1)
    report = resolve_suspects(store, 11)
    assert report.resolutions == () and report.published_epoch is None
    assert not report.changed
    # Second run after a resolution is also a no-op.
    store.add_epoch(2, status="suspect", df={101: 9}, n=9, pre_suspect="superseded")
    first = resolve_suspects(store, 11)
    assert first.resolutions == ((2, "condemned_unsafe"),)
    assert first.published_epoch is None  # healthy current untouched
    assert resolve_suspects(store, 11).resolutions == ()


def test_publish_retries_on_drift_and_epoch_race() -> None:
    store = FakeEpochStore(live_df={101: 1}, live_n=1)
    store.add_epoch(1, status="suspect", df={101: 2}, n=2, pre_suspect="current")
    store.drift_failures = 1
    store.exists_failures = 1
    report = resolve_suspects(store, 11)
    assert report.published_epoch == 2


def test_publish_gives_up_after_bounded_attempts() -> None:
    store = FakeEpochStore(live_df={101: 1}, live_n=1)
    store.add_epoch(1, status="suspect", df={101: 2}, n=2, pre_suspect="current")
    store.drift_failures = 99
    with pytest.raises(EpochManagerError):
        resolve_suspects(store, 11)


def test_epoch_state_mapping_matches_sql_authority() -> None:
    """Service epoch-state mapping mirrors skill_epoch_cursor_state:
    suspect/unsafe outrank dropped/retired (a condemned epoch is
    dropped because it is unsafe; its cursors restart EPOCH_UNSAFE)."""
    from jobindex.skills.matching.service import _epoch_state_of

    assert _epoch_state_of("unsafe", dropped=True, retired=False) == "unsafe"
    assert _epoch_state_of("suspect", dropped=True, retired=False) == "suspect"
    assert _epoch_state_of("superseded", dropped=True, retired=False) == "retired"
    assert _epoch_state_of("current", dropped=False, retired=False) == "current"
    assert _epoch_state_of("superseded", dropped=False, retired=False) == "superseded_safe"
    assert _epoch_state_of("building", dropped=False, retired=False) == "unknown"


def test_fingerprints_bind_inputs_and_permissions() -> None:
    h = df_vector_hash(_full({101: 1}))
    base = input_fingerprint(dict_version=11, df_vector_hash_hex=h, eligible_job_count=1)
    assert base != input_fingerprint(dict_version=11, df_vector_hash_hex=h,
                                     eligible_job_count=2)
    assert base != input_fingerprint(dict_version=12, df_vector_hash_hex=h,
                                     eligible_job_count=1)
    rows = (PermissionRow("p1-a", "approve", True, "permitted"),
            PermissionRow("p1-b", "revoke", True, "permitted"))
    fp = permission_fingerprint(rows)
    assert fp == permission_fingerprint(tuple(reversed(rows)))  # order-free
    assert fp != permission_fingerprint(
        (PermissionRow("p1-a", "approve", True, "permitted"),
         PermissionRow("p1-b", "approve", True, "permitted")))
    assert fp != permission_fingerprint(
        (PermissionRow("p1-a", "approve", False, "permitted"),
         PermissionRow("p1-b", "revoke", True, "permitted")))
    assert fp != permission_fingerprint(
        (PermissionRow("p1-a", "approve", True, "restricted_no_retain"),
         PermissionRow("p1-b", "revoke", True, "permitted")))
