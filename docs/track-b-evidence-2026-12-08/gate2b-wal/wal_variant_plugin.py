"""Pytest plugin: swap PgRateLimiter for a WAL-candidate variant.

Usage: WAL_VARIANT=advisory|combined|pollnolock|precheck pytest -p wal_variant_plugin
Evidence harness only; product code unchanged.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.environ.get("WORKTREE_SRC", ""))

import jobindex.cloud.ratelimit as rl
import wal_bench

VARIANTS = {
    "advisory": wal_bench.AdvisoryLimiter,
    "folded": wal_bench.FoldedCounterLimiter,
    "singletxn": wal_bench.SingleTxnWaiterLimiter,
    "pollnolock": wal_bench.PollNoLockLimiter,
    "precheck": wal_bench.DeadlinePrecheckLimiter,
}

name = os.environ.get("WAL_VARIANT", "")
if name in VARIANTS:
    rl.PgRateLimiter = VARIANTS[name]
