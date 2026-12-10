"""Bounded, checkpointed reconciliation sweep for stale dedup clusters.

B54 plan, priced in B61 (JI-PROMPT-2026-12-08-01): clusters whose
``dedup_version`` predates the current conflict-free policy (C-3
amendment) keep pre-amendment membership until a member is touched.
This sweep reconciles them through the ordinary ``_assign_dedup``
seam in bounded batches:

- Each batch is ONE transaction: it locks the singleton checkpoint
  row (``dedup_reconcile_sweep``, migration 0034), verifies the
  caller's claim token, selects the next ``batch_clusters``
  stale-version clusters by keyset cursor (cluster id order, no
  OFFSET), reconciles one representative per cluster, and advances
  the cursor + progress counters in the same commit. A killed
  sweep therefore resumes exactly after the last committed batch —
  no re-processing, no double effects (reconciliation itself is
  idempotent: reconciled clusters carry the current version and
  are never re-selected).
- Fencing: ``claim_sweep`` installs a claim token (takeover only
  when the previous owner's heartbeat is stale); every batch
  re-verifies the token under the checkpoint row lock, so a
  superseded worker's batch aborts with ``SweepFenced`` instead of
  advancing the cursor.
- Lock order: checkpoint row (sweep-private; no other path takes
  it) -> ``dedup:<company>`` advisory locks (sorted) -> job rows
  -> cluster rows, i.e. the merged Gate C order inside
  ``_assign_dedup``. Concurrent ingestion serializes on the same
  per-company advisory lock; the sweep never holds job/cluster
  locks while waiting on the checkpoint row, so no cycle forms.
- Batch sizing: ``batch_clusters`` bounds clusters per
  transaction; at integration the caller sizes batches with the
  approved persistence reserve (pool cardinality dominates cost —
  see ADDENDUM_SWEEP_PRICING.md) and stops between batches on
  deadline. ``run_sweep`` checks its deadline between batches,
  never mid-batch (a batch is the atomic unit).

Recurring-backstop use: claim again after ``done`` — the cursor
resets and only clusters that went stale since (version predicate)
are selected, so steady-state cost tracks churn, not corpus size.

Hosted execution is NOT authorized by this module's existence: the
sweep runs as a fenced worker task under its own activation
approval, never as an unfenced script against hosted data.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jobindex.db.ingestion import DEDUP_VERSION, _assign_dedup
from jobindex.db.models import Job

DEFAULT_BATCH_CLUSTERS = 500
DEFAULT_STALE_AFTER_S = 120.0


class SweepFenced(Exception):
    """The caller's claim token no longer owns the sweep."""


async def claim_sweep(
    session: AsyncSession, token: str, *, stale_after_s: float = DEFAULT_STALE_AFTER_S
) -> bool:
    """Install ``token`` as sweep owner; commit. Returns False if a
    live owner holds the sweep (heartbeat fresher than
    ``stale_after_s``). Claiming after ``done`` starts a new run
    (cursor reset); claiming after ``idle``/takeover keeps the
    cursor so an interrupted run resumes."""
    row = (
        await session.execute(
            text(
                "SELECT state, claim_token, "
                "EXTRACT(EPOCH FROM (now() - updated_at)) AS age_s "
                "FROM dedup_reconcile_sweep WHERE id = 1 FOR UPDATE"
            )
        )
    ).one()
    state, owner, age_s = row.state, row.claim_token, float(row.age_s or 0)
    if state == "running" and owner != token and age_s <= stale_after_s:
        await session.rollback()
        return False
    reset = state == "done"
    await session.execute(
        text(
            "UPDATE dedup_reconcile_sweep SET claim_token = :tok, "
            "state = 'running', "
            "cursor_cluster_id = CASE WHEN :reset THEN NULL "
            "ELSE cursor_cluster_id END, "
            "clusters_done = CASE WHEN :reset THEN 0 ELSE clusters_done END, "
            "batches_done = CASE WHEN :reset THEN 0 ELSE batches_done END, "
            "started_at = CASE WHEN :reset OR started_at IS NULL "
            "THEN now() ELSE started_at END, "
            "updated_at = now() WHERE id = 1"
        ),
        {"tok": token, "reset": reset},
    )
    await session.commit()
    return True


async def run_sweep_batch(
    session: AsyncSession, token: str, *, batch_clusters: int = DEFAULT_BATCH_CLUSTERS
) -> dict[str, Any]:
    """One atomic batch. Raises SweepFenced if ``token`` lost the
    sweep. Returns progress; ``done`` True when no stale clusters
    remain beyond the cursor (state flips to done in the same
    transaction)."""
    row = (
        await session.execute(
            text(
                "SELECT claim_token, state, cursor_cluster_id "
                "FROM dedup_reconcile_sweep WHERE id = 1 FOR UPDATE"
            )
        )
    ).one()
    if row.state != "running" or row.claim_token != token:
        await session.rollback()
        raise SweepFenced(f"sweep owned by state={row.state!r}, token mismatch")
    reps = (
        await session.execute(
            text(
                "SELECT DISTINCT ON (j.cluster_id) j.id AS job_id, "
                "j.cluster_id AS cluster_id "
                "FROM job j JOIN job_cluster c ON c.id = j.cluster_id "
                "WHERE c.dedup_version <> :ver "
                "AND (CAST(:cursor AS uuid) IS NULL "
                "OR j.cluster_id > CAST(:cursor AS uuid)) "
                "ORDER BY j.cluster_id, j.first_seen_at LIMIT :lim"
            ),
            {"ver": DEDUP_VERSION, "cursor": row.cursor_cluster_id,
             "lim": batch_clusters},
        )
    ).all()
    if not reps:
        await session.execute(
            text(
                "UPDATE dedup_reconcile_sweep SET state = 'done', "
                "updated_at = now() WHERE id = 1"
            )
        )
        await session.commit()
        return {"clusters": 0, "done": True}
    jobs = list(
        await session.scalars(
            select(Job)
            .where(Job.id.in_([r.job_id for r in reps]))
            .execution_options(populate_existing=True)
        )
    )
    await _assign_dedup(session, jobs)
    await session.execute(
        text(
            "UPDATE dedup_reconcile_sweep SET cursor_cluster_id = :cur, "
            "clusters_done = clusters_done + :n, "
            "batches_done = batches_done + 1, updated_at = now() "
            "WHERE id = 1"
        ),
        {"cur": reps[-1].cluster_id, "n": len(reps)},
    )
    await session.commit()
    return {"clusters": len(reps), "done": False,
            "cursor": str(reps[-1].cluster_id)}


async def run_sweep(
    maker: async_sessionmaker[AsyncSession],
    token: str,
    *,
    batch_clusters: int = DEFAULT_BATCH_CLUSTERS,
    max_batches: int | None = None,
    deadline_s: float | None = None,
) -> dict[str, Any]:
    """Claim and run batches until done, ``max_batches`` reached, or
    the deadline passes (checked between batches). Returns totals;
    ``done`` False means a later invocation resumes from the
    durable cursor."""
    async with maker() as session:
        if not await claim_sweep(session, token):
            return {"claimed": False, "done": False, "clusters": 0, "batches": 0}
    started = time.perf_counter()
    clusters = batches = 0
    done = False
    while max_batches is None or batches < max_batches:
        if deadline_s is not None and time.perf_counter() - started >= deadline_s:
            break
        async with maker() as session:
            result = await run_sweep_batch(
                session, token, batch_clusters=batch_clusters
            )
        batches += 1
        clusters += result["clusters"]
        if result["done"]:
            done = True
            break
    return {"claimed": True, "done": done, "clusters": clusters,
            "batches": batches, "seconds": time.perf_counter() - started}
