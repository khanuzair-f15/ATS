"""Restart-safety check (Decision 5): pacing state + live reservation
survive a cluster restart; no fresh burst is granted.

Phase A (before restart): drain a 0.5 rps domain, create a live
reservation with a future slot, print state JSON.
Phase B (after restart): verify tokens/next_slot unchanged, the next
admission's slot is >= the pre-restart next_slot (no burst), and the
pre-restart reservation is still dispatchable or cleanly expired.

Usage: restart_test.py phaseA|phaseB  (JOBINDEX_DATABASE_URL set)
"""
import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.environ.get("WORKTREE_SRC", ""))

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from wal_bench import BenchLimiter, configs_n

STATE_FILE = os.path.join(os.path.dirname(__file__), "restart_state.json")


async def main() -> None:
    phase = sys.argv[1]
    engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
    factory = async_sessionmaker(engine, expire_on_commit=False)
    cfgs = configs_n(3, rate=0.5, burst=1)
    lim = BenchLimiter(factory, cfgs)
    if phase == "phaseA":
        async with factory() as s:
            await s.execute(text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE"))
            await s.commit()
        await lim.ensure_domains(cfgs)
        async with lim.acquire("https://api.example.com/jobs", deadline=time.monotonic() + 10):
            pass
        keys = sorted(c.key for c in cfgs)
        permit = await lim._admit(keys, time.monotonic() + 30)
        async with factory() as s:
            row = (await s.execute(text(
                "SELECT tokens, next_slot_at FROM rate_domain WHERE domain_key='host:api.example.com'"))).mappings().first()
        state = {"reservation_id": str(permit.reservation_id),
                 "dispatch_at": permit.dispatch_at.isoformat(),
                 "host_tokens": float(row["tokens"]),
                 "host_next_slot": row["next_slot_at"].isoformat()}
        json.dump(state, open(STATE_FILE, "w"), indent=1)
        print(json.dumps(state))
    else:
        state = json.load(open(STATE_FILE))
        async with factory() as s:
            row = (await s.execute(text(
                "SELECT tokens, next_slot_at FROM rate_domain WHERE domain_key='host:api.example.com'"))).mappings().first()
            res = (await s.execute(text(
                "SELECT state FROM rate_reservation WHERE id = CAST(:id AS uuid)"),
                {"id": state["reservation_id"]})).mappings().first()
        keys = sorted(c.key for c in cfgs)
        permit = await lim._admit(keys, time.monotonic() + 60)
        from datetime import datetime
        prev_slot = datetime.fromisoformat(state["host_next_slot"])
        result = {
            "tokens_preserved": float(row["tokens"]) == state["host_tokens"],
            "next_slot_preserved": row["next_slot_at"].isoformat() == state["host_next_slot"],
            "reservation_state_after_restart": res["state"] if res else None,
            "new_slot_not_before_prev": permit.dispatch_at >= prev_slot,
            "new_dispatch_at": permit.dispatch_at.isoformat(),
        }
        result["pass"] = (result["tokens_preserved"] and result["next_slot_preserved"]
                          and result["new_slot_not_before_prev"]
                          and result["reservation_state_after_restart"] in ("reserved", "expired"))
        json.dump(result, open(os.path.join(os.path.dirname(__file__), "restart_result.json"), "w"), indent=1)
        print(json.dumps(result, indent=1))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
