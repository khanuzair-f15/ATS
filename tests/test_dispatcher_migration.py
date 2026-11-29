import importlib.util
from pathlib import Path
from typing import Any

from jobindex.cloud import queue


def _load_migration() -> Any:
    path = (
        Path(__file__).parents[1]
        / "migrations"
        / "versions"
        / "0009_dispatcher_insert_conflict.py"
    )
    spec = importlib.util.spec_from_file_location("migration_0009", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dispatcher_upgrade_uses_row_count_and_conflict_handling() -> None:
    migration = _load_migration()
    sql = migration.DISPATCH_FUNCTION_UPGRADE
    assert "GET DIAGNOSTICS inserted_count = ROW_COUNT" in sql
    assert "ON CONFLICT (source_id) WHERE state IN ('pending', 'running') DO NOTHING" in sql
    assert "RETURNING 1 INTO inserted_count" not in sql


def test_dispatcher_downgrade_restores_original_0004_function_shape() -> None:
    migration = _load_migration()
    sql = migration.DISPATCH_FUNCTION_DOWNGRADE
    assert "CREATE OR REPLACE FUNCTION dispatch_serverless_tasks" in sql
    assert "RETURNING 1 INTO inserted_count" in sql


def _load_migration_0008() -> Any:
    path = (
        Path(__file__).parents[1]
        / "migrations"
        / "versions"
        / "0008_optimize_liveness_triggers.py"
    )
    spec = importlib.util.spec_from_file_location("migration_0008", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0008_reassignment_locks_old_and_new_jobs_sequentially() -> None:
    migration = _load_migration_0008()
    sql = migration.OCCURRENCE_TRIGGER_FUNCTION
    assert "PERFORM id FROM job WHERE id = first_job FOR UPDATE;" in sql
    assert "PERFORM id FROM job WHERE id = second_job FOR UPDATE;" in sql
    assert "id = ANY(ARRAY[first_job, second_job])" not in sql


def test_0008_downgrade_drops_optimized_function_with_uuid_array_signature() -> None:
    migration = _load_migration_0008()
    drop = [
        statement
        for statement in migration.DOWNGRADE
        if "assert_open_jobs_have_live_occurrence_optimized" in statement
    ]
    assert drop == [
        "DROP FUNCTION IF EXISTS assert_open_jobs_have_live_occurrence_optimized(uuid[])"
    ]


def test_scheduled_worker_trigger_skips_empty_and_future_queue() -> None:
    cron_path = Path(__file__).parents[1] / "supabase" / "cron.sql"
    cron_sql = cron_path.read_text(encoding="utf-8")
    assert "q.state = 'pending' AND q.next_claim_at <= clock_timestamp()" in cron_sql
    assert "q.state = 'running'" in cron_sql
    assert "q.heartbeat_at IS NULL" in cron_sql
    assert "q.heartbeat_at < clock_timestamp() - interval '15 minutes'" in cron_sql


def test_queue_claim_and_heartbeat_use_statement_timestamp_for_lease() -> None:
    claim_sql = str(queue.CLAIM_BATCH_SQL)
    refresh_sql = str(queue.REFRESH_HEARTBEAT_SQL)
    assert "heartbeat_at = clock_timestamp()" in claim_sql
    assert "claimed_at = clock_timestamp()" in claim_sql
    assert "heartbeat_at = clock_timestamp()" in refresh_sql
