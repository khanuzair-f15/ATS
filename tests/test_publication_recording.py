"""Offline tests for append-only publication approval recording (U-16).

All source keys here are synthetic. No real source is approved by these
tests, and nothing touches a database: policy construction is pure, and
the record function's validation runs before any session use.
"""

from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from jobindex.db.publication_policy import default_policy
from jobindex.db.publication_recording import (
    PublicationDecision,
    build_policy_from_records,
    latest_decision_by_source,
    record_publication_decision,
)
from jobindex.db.search import source_key_for

T0 = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)

_SEQ = itertools.count(1)


_seq_counter = iter(range(1, 10_000))


def _record(
    source_key: str,
    decision: str,
    *,
    decided_at: datetime = T0,
    recorded_at: datetime | None = None,
    record_seq: int | None = None,
) -> SimpleNamespace:
    tenant_key = source_key.partition("-")[2] or source_key
    return SimpleNamespace(
        id=uuid4(),
        source_key=source_key,
        tenant_key=tenant_key,
        decision=decision,
        decided_at=decided_at,
        recorded_at=recorded_at if recorded_at is not None else decided_at,
        record_seq=record_seq if record_seq is not None else next(_seq_counter),
    )


def test_empty_records_build_empty_allowlist() -> None:
    """Deny by default: zero records approve nothing."""
    policy = build_policy_from_records([])
    assert policy.approved_keys == frozenset()
    assert not policy.is_source_approved("syntheticpub-acme-test")


def test_approve_record_approves_only_that_source() -> None:
    policy = build_policy_from_records(
        [_record("syntheticpub-acme-test", "approve")]
    )
    assert policy.is_source_approved("syntheticpub-acme-test")
    assert not policy.is_source_approved("syntheticpub-other-test")


def test_latest_decision_wins_revoke_removes() -> None:
    records = [
        _record("syntheticpub-acme-test", "approve", decided_at=T0),
        _record(
            "syntheticpub-acme-test", "revoke", decided_at=T0 + timedelta(days=1)
        ),
    ]
    assert not build_policy_from_records(records).is_source_approved(
        "syntheticpub-acme-test"
    )


def test_reapprove_after_revoke_restores() -> None:
    records = [
        _record("syntheticpub-acme-test", "approve", decided_at=T0),
        _record(
            "syntheticpub-acme-test", "revoke", decided_at=T0 + timedelta(days=1)
        ),
        _record(
            "syntheticpub-acme-test", "approve", decided_at=T0 + timedelta(days=2)
        ),
    ]
    assert build_policy_from_records(records).is_source_approved(
        "syntheticpub-acme-test"
    )


def test_decision_time_not_record_order_decides() -> None:
    """A late-recorded earlier decision must not override a later decision."""
    records = [
        _record(
            "syntheticpub-acme-test",
            "revoke",
            decided_at=T0 + timedelta(days=2),
            recorded_at=T0 + timedelta(days=2),
        ),
        _record(
            "syntheticpub-acme-test",
            "approve",
            decided_at=T0,
            recorded_at=T0 + timedelta(days=3),  # recorded last, decided first
        ),
    ]
    assert not build_policy_from_records(records).is_source_approved(
        "syntheticpub-acme-test"
    )


def test_sources_are_independent() -> None:
    records = [
        _record("syntheticpub-acme-test", "approve"),
        _record("syntheticpub-beta-test", "approve"),
        _record(
            "syntheticpub-beta-test", "revoke", decided_at=T0 + timedelta(hours=1)
        ),
    ]
    policy = build_policy_from_records(records)
    assert policy.approved_keys == frozenset({"syntheticpub-acme-test"})


def test_unknown_decision_never_approves() -> None:
    """Fail closed: an unrecognized decision value is not an approval."""
    policy = build_policy_from_records(
        [_record("syntheticpub-acme-test", "maybe")]
    )
    assert not policy.is_source_approved("syntheticpub-acme-test")


def test_latest_decision_by_source_is_deterministic() -> None:
    first = _record("syntheticpub-acme-test", "approve")
    second = _record(
        "syntheticpub-acme-test", "revoke", recorded_at=T0 + timedelta(seconds=1)
    )
    latest = latest_decision_by_source([first, second])
    assert latest["syntheticpub-acme-test"] is second
    # Input order must not matter.
    assert latest_decision_by_source([second, first])[
        "syntheticpub-acme-test"
    ] is second


def test_record_seq_breaks_stamp_ties_in_latest() -> None:
    """Same (decided_at, recorded_at): the higher record_seq is latest."""
    first = _record("syntheticpub-acme-test", "approve", record_seq=10)
    second = _record("syntheticpub-acme-test", "approve", record_seq=11)
    latest = latest_decision_by_source([second, first])
    assert latest["syntheticpub-acme-test"] is second


def test_same_stamp_conflicting_decisions_fail_closed() -> None:
    """F mf1 ambiguity: approve+revoke on one stamp never approves.

    record_seq proves write order, not operator intent, so neither
    write order rescues the source.
    """
    approve_first = [
        _record("syntheticpub-acme-test", "approve", record_seq=20),
        _record("syntheticpub-acme-test", "revoke", record_seq=21),
    ]
    assert not build_policy_from_records(approve_first).is_source_approved(
        "syntheticpub-acme-test"
    )
    revoke_first = [
        _record("syntheticpub-acme-test", "revoke", record_seq=30),
        _record("syntheticpub-acme-test", "approve", record_seq=31),
    ]
    assert not build_policy_from_records(revoke_first).is_source_approved(
        "syntheticpub-acme-test"
    )


def test_same_stamp_agreeing_decisions_approve() -> None:
    records = [
        _record("syntheticpub-acme-test", "approve", record_seq=40),
        _record("syntheticpub-acme-test", "approve", record_seq=41),
    ]
    assert build_policy_from_records(records).is_source_approved(
        "syntheticpub-acme-test"
    )


def test_later_stamp_group_supersedes_ambiguous_group() -> None:
    """Ambiguity is judged on the latest stamp group only."""
    records = [
        _record("syntheticpub-acme-test", "approve", record_seq=50),
        _record("syntheticpub-acme-test", "revoke", record_seq=51),
        _record(
            "syntheticpub-acme-test",
            "approve",
            decided_at=T0 + timedelta(days=1),
            record_seq=52,
        ),
    ]
    assert build_policy_from_records(records).is_source_approved(
        "syntheticpub-acme-test"
    )


def test_default_policy_unchanged_by_recording_module() -> None:
    """Hosted default stays empty: recording never activates publication."""
    assert default_policy().approved_keys == frozenset()


def test_ambiguous_latest_group_fails_closed() -> None:
    """Approve+revoke at identical timestamps: no invented order (M2)."""
    records = [
        _record("syntheticpub-acme-test", "approve", record_seq=1),
        _record("syntheticpub-acme-test", "revoke", record_seq=2),
    ]
    assert not build_policy_from_records(records).is_source_approved(
        "syntheticpub-acme-test"
    )
    # Reverse insertion order fails closed too (never reactivates).
    records = [
        _record("syntheticpub-acme-test", "revoke", record_seq=1),
        _record("syntheticpub-acme-test", "approve", record_seq=2),
    ]
    assert not build_policy_from_records(records).is_source_approved(
        "syntheticpub-acme-test"
    )


def test_record_seq_breaks_same_decision_ties() -> None:
    """Same-timestamp, same-decision records: latest seq is the latest."""
    first = _record("syntheticpub-acme-test", "approve", record_seq=1)
    second = _record("syntheticpub-acme-test", "approve", record_seq=2)
    assert latest_decision_by_source([first, second])[
        "syntheticpub-acme-test"
    ] is second
    assert build_policy_from_records([first, second]).is_source_approved(
        "syntheticpub-acme-test"
    )


def test_backdated_approve_cannot_supersede_newer_revoke() -> None:
    records = [
        _record("syntheticpub-acme-test", "approve", decided_at=T0),
        _record(
            "syntheticpub-acme-test", "revoke", decided_at=T0 + timedelta(days=2)
        ),
        _record(
            "syntheticpub-acme-test",
            "approve",
            decided_at=T0 + timedelta(days=1),
            recorded_at=T0 + timedelta(days=3),
        ),
    ]
    assert not build_policy_from_records(records).is_source_approved(
        "syntheticpub-acme-test"
    )


def test_synthetic_record_never_approves() -> None:
    """An erroneous synthetic approval record cannot publish (SEC-28)."""
    record = _record(
        "greenhouse-__phase5a_cloud_validation__", "approve"
    )
    policy = build_policy_from_records([record])
    assert policy.approved_keys == frozenset()


async def test_record_rejects_synthetic_tenant() -> None:
    session = AsyncMock()
    with pytest.raises(ValueError, match="synthetic"):
        await record_publication_decision(
            session,
            platform_key="greenhouse",
            tenant_key="__phase5a_cloud_validation__",
            decision="approve",
            decided_by="op",
            evidence_ref="ev",
            rationale="x",
        )


async def test_record_computes_source_key_and_flushes() -> None:
    session = AsyncMock()
    session.add = lambda obj: None

    record = await record_publication_decision(
        session,
        platform_key="syntheticpub",
        tenant_key="acme-test",
        decision=PublicationDecision.APPROVE,
        decided_by="test-operator",
        evidence_ref="integration/evidence/publication/synthetic.md",
        rationale="synthetic test approval",
        decided_at=T0,
    )

    assert record.source_key == source_key_for("syntheticpub", "acme-test")
    assert record.decision == "approve"
    assert record.decided_at == T0
    session.flush.assert_awaited_once()
    session.refresh.assert_awaited_once()


@pytest.mark.parametrize(
    "field",
    ["platform_key", "tenant_key", "decided_by", "evidence_ref", "rationale"],
)
async def test_record_rejects_blank_audit_fields(field: str) -> None:
    kwargs = {
        "platform_key": "syntheticpub",
        "tenant_key": "acme-test",
        "decision": PublicationDecision.APPROVE,
        "decided_by": "test-operator",
        "evidence_ref": "evidence/synthetic.md",
        "rationale": "synthetic",
    }
    kwargs[field] = "   "
    with pytest.raises(ValueError, match=field):
        await record_publication_decision(AsyncMock(), **kwargs)  # type: ignore[arg-type]


async def test_record_rejects_unknown_decision() -> None:
    with pytest.raises(ValueError, match="decision"):
        await record_publication_decision(
            AsyncMock(),
            platform_key="syntheticpub",
            tenant_key="acme-test",
            decision="maybe",
            decided_by="test-operator",
            evidence_ref="evidence/synthetic.md",
            rationale="synthetic",
        )


async def test_record_rejects_naive_decided_at() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        await record_publication_decision(
            AsyncMock(),
            platform_key="syntheticpub",
            tenant_key="acme-test",
            decision=PublicationDecision.REVOKE,
            decided_by="test-operator",
            evidence_ref="evidence/synthetic.md",
            rationale="synthetic",
            decided_at=datetime(2026, 12, 7, 9, 0),  # naive: never guessed
        )
