"""Privilege hardening matrix (SEC-06/07/21, D6/M5; JI-PROMPT-2026-12-08-06 WS-C).

Runs against a disposable database migrated through
``0049_c_epoch_manager`` (INT-06 + INT-06 follow-up grants at 0047,
Track C singleton/epoch-manager at 0048/0049; INT-04 merge,
JI-PROMPT-2026-12-11-02). Every negative asserts the exact SQLSTATE 42501
(insufficient_privilege): a missing relation or function
(42P01/42883) is a failed test, never enforcement evidence.

Role context is established with SET ROLE from the owner connection;
RLS policies and grants apply to the assumed role. Direct LOGIN
connections are exercised by the INT-06 evidence harness
(``docs/track-f-security/int06_probe.py``).
"""
from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

pytestmark = pytest.mark.db

INSUFFICIENT_PRIVILEGE = "42501"


def _sqlstate(exc: DBAPIError) -> str | None:
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


async def _as_role(engine: AsyncEngine, role: str, statement: str) -> None:
    async with engine.connect() as connection:
        await connection.execute(text(f"SET ROLE {role}"))
        await connection.execute(text(statement))
        await connection.rollback()


async def _expect_42501(engine: AsyncEngine, role: str, statement: str) -> None:
    with pytest.raises(DBAPIError) as excinfo:
        await _as_role(engine, role, statement)
    assert _sqlstate(excinfo.value) == INSUFFICIENT_PRIVILEGE, (
        f"{role} executing {statement!r} raised "
        f"{_sqlstate(excinfo.value)}, expected 42501"
    )


# --- search_reader -------------------------------------------------------


async def test_reader_positive_projection(db_engine: AsyncEngine) -> None:
    await _as_role(db_engine, "search_reader", "SELECT id, title FROM job LIMIT 1")
    await _as_role(db_engine, "search_reader", "SELECT key FROM platform LIMIT 1")
    await _as_role(db_engine, "search_reader", "SELECT id, source_url FROM job_occurrence LIMIT 1")


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT config FROM source LIMIT 1",
        "SELECT origin_external_id FROM job LIMIT 1",
        "SELECT content_hash FROM job LIMIT 1",
        "SELECT external_id FROM job_occurrence LIMIT 1",
        "SELECT * FROM publication_approval_record LIMIT 1",
        "SELECT * FROM search_rate_limit_bucket LIMIT 1",
        "SELECT * FROM fetch_run LIMIT 1",
        "SELECT * FROM change_event LIMIT 1",
        "SELECT * FROM serverless_task_queue LIMIT 1",
        "UPDATE job SET title = title WHERE false",
        "INSERT INTO platform (key, display_name) VALUES ('x', 'x')",
        "SELECT dispatch_serverless_tasks(1)",
        "SELECT * FROM job_closure_candidates LIMIT 1",
    ],
)
async def test_reader_negatives_42501(db_engine: AsyncEngine, statement: str) -> None:
    await _expect_42501(db_engine, "search_reader", statement)


# --- search_limiter --------------------------------------------------------


async def test_limiter_positive_bucket(db_engine: AsyncEngine) -> None:
    await _as_role(
        db_engine,
        "search_limiter",
        "INSERT INTO search_rate_limit_bucket (key, window_start, count) "
        "VALUES ('wsc-test', now(), 1) ON CONFLICT DO NOTHING",
    )


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT id FROM job LIMIT 1",
        "SELECT * FROM publication_approval_record LIMIT 1",
        "SELECT dispatch_serverless_tasks(1)",
    ],
)
async def test_limiter_negatives_42501(db_engine: AsyncEngine, statement: str) -> None:
    await _expect_42501(db_engine, "search_limiter", statement)


# --- jobindex_worker -------------------------------------------------------


async def test_worker_positive_operations(db_engine: AsyncEngine) -> None:
    await _as_role(db_engine, "jobindex_worker", "SELECT id FROM job LIMIT 1")
    await _as_role(db_engine, "jobindex_worker", "SELECT id FROM job_closure_candidates LIMIT 1")
    await _as_role(db_engine, "jobindex_worker", "SELECT dispatch_serverless_tasks(1)")
    # Platform seed + worker record insert in one rolled-back
    # transaction so the shared test database is never polluted.
    async with db_engine.connect() as connection:
        await connection.execute(
            text(
                "INSERT INTO platform (key, display_name, family, class, wave, "
                "coverage_reason) VALUES ('wsc', 'wsc', 'ats', 'C1', 'wsc', 'wsc') "
                "ON CONFLICT DO NOTHING"
            )
        )
        await connection.execute(text("SET ROLE jobindex_worker"))
        await connection.execute(
            text(
                "INSERT INTO publication_approval_record "
                "(platform_key, tenant_key, source_key, decision, decided_by, "
                "evidence_ref, rationale) "
                "VALUES ('wsc', 'wsc', 'wsc/wsc', 'revoke', 'wsc-test', 'wsc', 'wsc')"
            )
        )
        await connection.rollback()


@pytest.mark.parametrize(
    "statement",
    [
        # Append-only: rewrite denied at privilege level.
        "UPDATE publication_approval_record SET decision = 'approve' WHERE false",
        "DELETE FROM publication_approval_record WHERE false",
        # Limiter bucket is not worker surface.
        "SELECT * FROM search_rate_limit_bucket LIMIT 1",
        # DDL denied.
        "CREATE TABLE wsc_forbidden (id int)",
        "ALTER TABLE job ADD COLUMN wsc_forbidden int",
        "DROP TABLE job",
    ],
)
async def test_worker_negatives_42501(db_engine: AsyncEngine, statement: str) -> None:
    await _expect_42501(db_engine, "jobindex_worker", statement)


# --- jobindex_readiness -----------------------------------------------------


async def test_readiness_positive(db_engine: AsyncEngine) -> None:
    await _as_role(db_engine, "jobindex_readiness", "SELECT 1")
    await _as_role(db_engine, "jobindex_readiness", "SELECT version_num FROM alembic_version")


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT id FROM job LIMIT 1",
        "SELECT key FROM platform LIMIT 1",
        "SELECT * FROM publication_approval_record LIMIT 1",
        "SELECT dispatch_serverless_tasks(1)",
    ],
)
async def test_readiness_negatives_42501(db_engine: AsyncEngine, statement: str) -> None:
    await _expect_42501(db_engine, "jobindex_readiness", statement)


# --- PUBLIC / function surface (SEC-07) ------------------------------------


async def test_no_public_execute_on_functions(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT p.proname FROM pg_proc p "
                    "JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "WHERE n.nspname = 'public' "
                    "AND has_function_privilege('public', p.oid, 'EXECUTE') "
                    # Extension-owned functions (intarray, pg_trgm, ...)
                    # carry their extension's ACL; the hardening
                    # contract covers application functions.
                    "AND NOT EXISTS (SELECT 1 FROM pg_depend d "
                    "WHERE d.objid = p.oid AND d.deptype = 'e')"
                )
            )
        ).scalars().all()
    assert rows == [], f"PUBLIC retains EXECUTE on: {rows}"


async def test_default_acl_materialized_for_migration_executor(
    db_engine: AsyncEngine,
) -> None:
    """0039's grant-first statement must materialize the executor's
    pg_default_acl entry on every cluster (CI-2026-12-12-01).

    The entry's role is whoever ran the migrations (``postgres`` on
    hosted/local clusters, ``jobindex`` in CI), so the assertion is
    executor-relative: a functions default-ACL row owned by
    ``current_user`` granting EXECUTE to ``current_user``.
    """
    async with db_engine.connect() as connection:
        acl = (
            await connection.execute(
                text(
                    "SELECT d.defaclacl::text FROM pg_default_acl d "
                    "JOIN pg_namespace n ON n.oid = d.defaclnamespace "
                    "JOIN pg_roles r ON r.oid = d.defaclrole "
                    "WHERE n.nspname = 'public' AND d.defaclobjtype = 'f' "
                    "AND r.rolname = current_user"
                )
            )
        ).scalar_one_or_none()
        executor = (
            await connection.execute(text("SELECT current_user"))
        ).scalar_one()
    assert acl is not None, "no functions default-ACL entry for the executor"
    assert f"{executor}=X/{executor}" in acl, acl


def test_migrations_have_no_literal_executor_role_grants() -> None:
    """No migration may grant to/from a literal executor role name.

    CI-2026-12-12-01: 0039 granted to ``postgres``, which exists
    only where the cluster superuser is named ``postgres``; CI's
    superuser is ``jobindex`` and the upgrade died. Grant targets
    must be roles the lineage creates, PUBLIC, existence-guarded
    platform roles, or CURRENT_USER. This static scan fails on any
    executable ``TO``/``FROM``/``FOR ROLE``/``OWNER TO``/``SET ROLE``
    naming ``postgres`` in migration sources.
    """
    import re
    from pathlib import Path

    versions = Path(__file__).resolve().parents[2] / "migrations" / "versions"
    pattern = re.compile(
        r"\b(?:TO|FROM|FOR\s+ROLE|OWNER\s+TO|SET\s+ROLE)\s+postgres\b",
        re.IGNORECASE,
    )
    offenders = []
    for path in sorted(versions.glob("*.py")):
        for lineno, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if pattern.search(line):
                offenders.append(f"{path.name}:{lineno}: {line.strip()}")
    assert offenders == [], offenders


async def test_closure_view_security_invoker(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        options = (
            await connection.execute(
                text(
                    "SELECT reloptions FROM pg_class "
                    "WHERE relname = 'job_closure_candidates'"
                )
            )
        ).scalar_one()
    assert options is not None and "security_invoker=true" in options


# --- Data API roles hold nothing (SEC-2026-12-11-01) ------------------------
#
# Hosted platforms pre-grant anon/authenticated/service_role through
# pg_default_acl. On a vanilla disposable cluster those roles may not
# exist yet; create them (NOLOGIN) so the assertions below always
# execute. The default-ACL assertion is the part that bites on
# vanilla clusters; the object assertions bite on clusters carrying
# hosted-style default grants.

_DATA_API_ROLES = ("anon", "authenticated", "service_role")


async def _ensure_data_api_roles(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        await connection.execute(
            text(
                """
                DO $$
                DECLARE r text;
                BEGIN
                    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
                        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                            EXECUTE format('CREATE ROLE %I NOLOGIN', r);
                        END IF;
                    END LOOP;
                END $$
                """
            )
        )
        await connection.commit()


async def test_data_api_roles_hold_nothing(db_engine: AsyncEngine) -> None:
    await _ensure_data_api_roles(db_engine)
    async with db_engine.connect() as connection:
        tables = (
            await connection.execute(
                text(
                    "SELECT c.relname FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v')"
                )
            )
        ).scalars().all()
        for role in _DATA_API_ROLES:
            for table in tables:
                for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    granted = (
                        await connection.execute(
                            text(
                                "SELECT has_table_privilege(:role, :table, :priv)"
                            ),
                            {"role": role, "table": table, "priv": privilege},
                        )
                    ).scalar_one()
                    assert not granted, (
                        f"{role} holds {privilege} on {table} "
                        "(SEC-2026-12-11-01)"
                    )
            functions = (
                await connection.execute(
                    text(
                        "SELECT p.oid::regprocedure::text FROM pg_proc p "
                        "JOIN pg_namespace n ON n.oid = p.pronamespace "
                        "WHERE n.nspname = 'public' "
                        "AND NOT EXISTS (SELECT 1 FROM pg_depend d "
                        "WHERE d.objid = p.oid AND d.deptype = 'e')"
                    )
                )
            ).scalars().all()
            for function in functions:
                granted = (
                    await connection.execute(
                        text(
                            "SELECT has_function_privilege(:role, :fn, 'EXECUTE')"
                        ),
                        {"role": role, "fn": function},
                    )
                ).scalar_one()
                assert not granted, (
                    f"{role} holds EXECUTE on {function} "
                    "(SEC-2026-12-11-01)"
                )


async def test_default_acl_grants_nothing_to_data_api(
    db_engine: AsyncEngine,
) -> None:
    """Future objects must not re-open Data API access.

    PostgreSQL re-merges the built-in acldefault PUBLIC EXECUTE into
    every new function's ACL, so the function assertion targets
    explicit Data API entries in the probe function's ACL rather
    than PUBLIC (controlled per-function by migration REVOKEs and
    ``test_no_public_execute_on_functions``).
    """
    await _ensure_data_api_roles(db_engine)
    async with db_engine.connect() as connection:
        entries = (
            await connection.execute(
                text(
                    "SELECT defaclacl::text FROM pg_default_acl d "
                    "JOIN pg_namespace n ON n.oid = d.defaclnamespace "
                    "WHERE n.nspname = 'public'"
                )
            )
        ).scalars().all()
        for entry in entries:
            for role in _DATA_API_ROLES:
                assert f"{role}=" not in entry, (
                    f"default ACL grants {role}: {entry} "
                    "(SEC-2026-12-11-01)"
                )
    # Probe objects inside a rolled-back transaction (fresh
    # connection: the assertions above autobegan a transaction).
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.execute(text("CREATE TABLE int06_probe_t (id int)"))
            await connection.execute(text("CREATE SEQUENCE int06_probe_s"))
            await connection.execute(
                text(
                    "CREATE FUNCTION int06_probe_f() RETURNS int "
                    "LANGUAGE sql AS 'SELECT 1'"
                )
            )
            for role in _DATA_API_ROLES:
                for probe_sql, label in (
                    (
                        "SELECT has_table_privilege(:role, 'int06_probe_t', 'SELECT')",
                        "table",
                    ),
                    (
                        "SELECT has_sequence_privilege(:role, 'int06_probe_s', 'USAGE')",
                        "sequence",
                    ),
                ):
                    granted = (
                        await connection.execute(
                            text(probe_sql), {"role": role}
                        )
                    ).scalar_one()
                    assert not granted, (
                        f"new {label} grants {role} via default ACL "
                        "(SEC-2026-12-11-01)"
                    )
            proacl = (
                await connection.execute(
                    text(
                        "SELECT proacl::text FROM pg_proc "
                        "WHERE proname = 'int06_probe_f'"
                    )
                )
            ).scalar_one()
            for role in _DATA_API_ROLES:
                assert proacl is None or f"{role}=" not in proacl, (
                    f"new function grants {role} via default ACL: {proacl} "
                    "(SEC-2026-12-11-01)"
                )
        finally:
            await transaction.rollback()


# --- skill_worker / reader skill surface (0043-0045) ------------------------


async def test_skill_worker_boundaries(db_engine: AsyncEngine) -> None:
    await _as_role(
        db_engine,
        "skill_worker",
        "SELECT * FROM job_occurrence_decoded_skill_ids LIMIT 1",
    )
    await _expect_42501(
        db_engine, "skill_worker", "UPDATE job SET title = title WHERE false"
    )
    await _expect_42501(
        db_engine, "skill_worker", "SELECT * FROM scheduler_secret LIMIT 1"
    )
    await _expect_42501(
        db_engine,
        "skill_worker",
        "INSERT INTO publication_approval_record "
        "(platform_key, tenant_key, source_key, decision, decided_by, "
        "evidence_ref, rationale) "
        "VALUES ('x', 'x', 'x/x', 'approve', 'x', 'x', 'x')",
    )


async def test_reader_skill_surface(db_engine: AsyncEngine) -> None:
    await _as_role(
        db_engine, "search_reader", "SELECT id FROM match_eligible_job LIMIT 1"
    )
    await _expect_42501(
        db_engine, "search_reader", "SELECT skill_ids FROM job LIMIT 1"
    )
    await _expect_42501(
        db_engine,
        "search_reader",
        "SELECT * FROM job_occurrence_decoded_skill_ids LIMIT 1",
    )
    await _expect_42501(
        db_engine, "search_reader", "SELECT * FROM skill_approval_record LIMIT 1"
    )


async def test_worker_scheduler_secret_denied(db_engine: AsyncEngine) -> None:
    await _expect_42501(
        db_engine, "jobindex_worker", "SELECT * FROM scheduler_secret LIMIT 1"
    )


# --- escalation surface: memberships + definer search_path ------------------


async def test_no_restricted_role_memberships(db_engine: AsyncEngine) -> None:
    """No restricted role may SET ROLE into another (no memberships)."""
    async with db_engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT r.rolname, g.rolname FROM pg_auth_members m "
                    "JOIN pg_roles r ON r.oid = m.member "
                    "JOIN pg_roles g ON g.oid = m.roleid "
                    "WHERE r.rolname IN ('search_reader', 'search_limiter', "
                    "'jobindex_worker', 'jobindex_readiness', "
                    "'jobindex_scheduler', 'skill_worker', "
                    "'publication_policy_owner', 'anon', 'authenticated', "
                    "'service_role')"
                )
            )
        ).all()
    assert rows == [], f"restricted-role memberships present: {rows}"


async def test_definer_functions_pin_search_path(
    db_engine: AsyncEngine,
) -> None:
    async with db_engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT p.proname, p.proconfig::text FROM pg_proc p "
                    "JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "WHERE n.nspname = 'public' AND p.prosecdef "
                    "AND NOT EXISTS (SELECT 1 FROM pg_depend d "
                    "WHERE d.objid = p.oid AND d.deptype = 'e')"
                )
            )
        ).all()
    assert rows, "expected SECURITY DEFINER functions in the skill seam"
    for proname, config in rows:
        assert config is not None and "search_path=" in config, (
            f"SECURITY DEFINER function {proname} does not pin search_path"
        )


async def test_rls_enabled_with_policies(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT c.relname, c.relrowsecurity, "
                    "(SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind = 'r'"
                )
            )
        ).all()
    by_table = {row[0]: (row[1], row[2]) for row in rows}
    for table in ("platform", "source", "job", "job_occurrence"):
        enabled, policies = by_table[table]
        assert enabled, f"RLS not enabled on {table}"
        assert policies >= 2, f"{table} missing reader+worker policies"


# --- worker-DSN runtime completion (SEC-2026-12-11-02, migration 0047) -----
#
# Pre-0047 every positive below raises 42501 as jobindex_worker; the
# B/E/C runtime paths only worked on the owner DSN. One rolled-back
# transaction: owner seeds FK parents, then SET ROLE worker exercises
# the runtime writes (limiter incl. B77 quarantine columns, E
# storage, B staging, enrichment, dedup sweep).

_WORKER_RUNTIME_TABLES = (
    "rate_domain",
    "rate_reservation",
    "rate_waiter",
    "storage_budget_state",
    "storage_admission_reservation",
    "job_tombstone",
    "retention_state",
    "retention_batch_log",
    "ingest_generation",
    "ingest_staged_posting",
    "job_enrichment",
    "dedup_reconcile_sweep",
)


async def test_worker_runtime_paths_sec02(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as connection:
        await connection.execute(
            text(
                "INSERT INTO platform (key, display_name, family, class, wave, "
                "transport, auth_kind, coverage_state, coverage_reason, notes) "
                "VALUES ('sec02', 'sec02', 'ats', 'C1', 'S3', 'api_json', "
                "'none', 'outstanding', 'test', 'test') ON CONFLICT DO NOTHING"
            )
        )
        source_id = (
            await connection.execute(
                text(
                    "INSERT INTO source (id, platform_key, tenant_key, "
                    "display_name, entry_url, transport_class, connector, "
                    "tenant_status) VALUES (gen_random_uuid(), 'sec02', "
                    "'sec02-tenant', 'sec02', 'https://sec02.example.com/', "
                    "'api_json', 'sec02', 'validated') RETURNING id"
                )
            )
        ).scalar_one()
        job_id = (
            await connection.execute(
                text(
                    "INSERT INTO job (id, origin_source_id, origin_external_id, "
                    "title, company, company_normalized, content_hash, status) "
                    "VALUES (gen_random_uuid(), :sid, 'sec02-1', 'Role', 'Co', "
                    "'co', '\\x01'::bytea, 'open') RETURNING id"
                ),
                {"sid": source_id},
            )
        ).scalar_one()
        await connection.execute(text("SET ROLE jobindex_worker"))
        # B limiter + B77 quarantine columns (0046).
        await connection.execute(
            text(
                "INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, "
                "tokens, updated_at, cooldown_until, quarantine_reason, "
                "quarantine_review_required) VALUES ('sec02:host', 'host', "
                "0.5, 1, 1.0, now(), now() + interval '40 days', "
                "'retry_after_beyond_sanity_cap', true)"
            )
        )
        await connection.execute(
            text(
                "UPDATE rate_domain SET quarantine_review_required = false "
                "WHERE domain_key = 'sec02:host'"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO rate_reservation (id, fencing_token, domain_keys, "
                "dispatch_at, expires_at, state) VALUES (gen_random_uuid(), "
                "gen_random_uuid(), ARRAY['sec02:host'], now(), "
                "now() + interval '1 minute', 'reserved')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                "VALUES (gen_random_uuid(), :sid, ARRAY['sec02:host'])"
            ),
            {"sid": source_id},
        )
        await connection.execute(
            text("DELETE FROM rate_waiter WHERE source_id = :sid"),
            {"sid": source_id},
        )
        # E storage.
        await connection.execute(
            text(
                "UPDATE storage_budget_state SET reserved_bytes = reserved_bytes "
                "WHERE id = 1"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO storage_admission_reservation (source_id, "
                "worker_id, state, epoch, est_new_jobs, est_new_occurrences, "
                "est_bytes, expires_at) VALUES (:sid, 'sec02', 'active', 1, "
                "1, 1, 100, now() + interval '1 minute')"
            ),
            {"sid": source_id},
        )
        await connection.execute(
            text(
                "INSERT INTO job_tombstone (origin_source_id, "
                "origin_external_id, kind, content_hash, deferred_reason, "
                "first_deferred_at, last_seen_at, quota_snapshot, expires_at) "
                "VALUES (:sid, 'sec02-1', 'quota_deferred', '\\x01'::bytea, "
                "'source_quota', now(), now(), '{}'::jsonb, "
                "now() + interval '1 day')"
            ),
            {"sid": source_id},
        )
        await connection.execute(
            text(
                "INSERT INTO retention_state (task_kind) VALUES ('p1_evict') "
                "ON CONFLICT (task_kind) DO UPDATE SET batch_seq = "
                "retention_state.batch_seq"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO retention_batch_log (task_kind, run_id, batch_seq, "
                "batch_size_before, batch_size_after, duration_ms) VALUES "
                "('p1_evict', gen_random_uuid(), 1, 50, 50, 1)"
            )
        )
        # B staging.
        generation_id = (
            await connection.execute(
                text(
                    "INSERT INTO ingest_generation (id, source_id, generation_no) "
                    "VALUES (gen_random_uuid(), :sid, 1) RETURNING id"
                ),
                {"sid": source_id},
            )
        ).scalar_one()
        await connection.execute(
            text(
                "INSERT INTO ingest_staged_posting (generation_id, external_id, "
                "seq, payload, content_hash) VALUES (:gid, 'sec02-1', 1, "
                "'{}'::jsonb, '\\x01'::bytea)"
            ),
            {"gid": generation_id},
        )
        await connection.execute(
            text(
                "DELETE FROM ingest_staged_posting WHERE generation_id = :gid"
            ),
            {"gid": generation_id},
        )
        # Enrichment + dedup sweep.
        await connection.execute(
            text(
                "INSERT INTO job_enrichment (job_id, state) "
                "VALUES (:jid, 'needs_detail')"
            ),
            {"jid": job_id},
        )
        await connection.execute(
            text(
                "UPDATE dedup_reconcile_sweep SET state = state WHERE id = 1"
            )
        )
        await connection.rollback()


async def test_worker_scheduler_nonce_and_state(db_engine: AsyncEngine) -> None:
    # record_nonce path: INSERT (conflict-safe), SELECT back, prune DELETE.
    await _as_role(
        db_engine,
        "jobindex_worker",
        "INSERT INTO scheduler_nonce (nonce, body_sha256, seen_at, expires_at) "
        "VALUES ('sec02nonce123456', repeat('a', 64), now(), "
        "now() + interval '1 hour') ON CONFLICT (nonce) DO NOTHING",
    )
    await _as_role(
        db_engine, "jobindex_worker", "SELECT nonce FROM scheduler_nonce LIMIT 1"
    )
    await _as_role(
        db_engine,
        "jobindex_worker",
        "DELETE FROM scheduler_nonce WHERE expires_at < now()",
    )
    # scheduler_state_enabled path: SELECT only; activation stays operator.
    await _as_role(
        db_engine,
        "jobindex_worker",
        "SELECT enabled FROM scheduler_state WHERE id = 1",
    )
    await _expect_42501(
        db_engine,
        "jobindex_worker",
        "UPDATE scheduler_nonce SET seen_at = now() WHERE false",
    )
    await _expect_42501(
        db_engine,
        "jobindex_worker",
        "UPDATE scheduler_state SET enabled = true WHERE id = 1",
    )


async def test_worker_skill_approval_writer(db_engine: AsyncEngine) -> None:
    """Worker is the skill-approval writer (0047 determination), append-only."""
    async with db_engine.connect() as connection:
        await connection.execute(
            text(
                "INSERT INTO platform (key, display_name, family, class, wave, "
                "transport, auth_kind, coverage_state, coverage_reason, notes) "
                "VALUES ('sec02', 'sec02', 'ats', 'C1', 'S3', 'api_json', "
                "'none', 'outstanding', 'test', 'test') ON CONFLICT DO NOTHING"
            )
        )
        await connection.execute(text("SET ROLE jobindex_worker"))
        await connection.execute(
            text(
                "INSERT INTO skill_approval_record (platform_key, tenant_key, "
                "source_key, decision, decided_by, evidence_ref, rationale) "
                "VALUES ('sec02', 'sec02-tenant', 'sec02/sec02-tenant', "
                "'approve', 'sec02-test', 'sec02', 'sec02')"
            )
        )
        await connection.rollback()
    await _expect_42501(
        db_engine,
        "jobindex_worker",
        "UPDATE skill_approval_record SET decision = 'revoke' WHERE false",
    )
    await _expect_42501(
        db_engine,
        "jobindex_worker",
        "DELETE FROM skill_approval_record WHERE false",
    )


@pytest.mark.parametrize(
    "statement",
    [
        # No DDL / TRUNCATE on the newly granted operational tables.
        "ALTER TABLE rate_domain ADD COLUMN sec02_forbidden int",
        "TRUNCATE rate_domain",
        "TRUNCATE storage_budget_state",
        # Surfaces that stay outside the worker role.
        "SELECT * FROM skill_dictionary_version LIMIT 1",
        "INSERT INTO skill_dictionary_version (dict_version, status) "
        "VALUES (999, 'active')",
    ],
)
async def test_worker_sec02_negatives_42501(
    db_engine: AsyncEngine, statement: str
) -> None:
    await _expect_42501(db_engine, "jobindex_worker", statement)


async def test_rls_operational_tables_and_approval_policies(
    db_engine: AsyncEngine,
) -> None:
    """0047 RLS decision: all seven former non-RLS tables now carry RLS."""
    async with db_engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT c.relname, c.relrowsecurity FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind = 'r'"
                )
            )
        ).all()
        # Gate C harness tables (e_*) are test-built fixtures in the
        # public schema, not application tables; excluded by name.
        non_rls = sorted(
            name for name, enabled in rows
            if not enabled and not name.startswith("e_")
        )
        assert non_rls == [], f"tables without RLS: {non_rls}"
        # Worker policies exist on every SEC-02 runtime table.
        policy_tables = (
            await connection.execute(
                text(
                    "SELECT DISTINCT tablename FROM pg_policies "
                    "WHERE schemaname = 'public' "
                    "AND 'jobindex_worker' = ANY (roles)"
                )
            )
        ).scalars().all()
        for table in _WORKER_RUNTIME_TABLES:
            assert table in policy_tables, f"no worker policy on {table}"
        # Publication approval: SELECT+INSERT policies only, no FOR ALL.
        approval_cmds = (
            await connection.execute(
                text(
                    "SELECT cmd FROM pg_policies WHERE schemaname = 'public' "
                    "AND tablename = 'publication_approval_record' "
                    "AND 'jobindex_worker' = ANY (roles)"
                )
            )
        ).scalars().all()
        assert sorted(approval_cmds) == ["INSERT", "SELECT"], approval_cmds


async def test_data_api_quarantine_columns_denied(
    db_engine: AsyncEngine,
) -> None:
    """B77 quarantine state: Data API + PUBLIC hold nothing (0047 (a)/(d))."""
    await _ensure_data_api_roles(db_engine)
    async with db_engine.connect() as connection:
        for role in (*_DATA_API_ROLES, "public"):
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                granted = (
                    await connection.execute(
                        text(
                            "SELECT has_table_privilege(:role, 'rate_domain', :priv)"
                        ),
                        {"role": role, "priv": privilege},
                    )
                ).scalar_one()
                assert not granted, f"{role} holds {privilege} on rate_domain"
            for column in ("quarantine_reason", "quarantine_review_required"):
                granted = (
                    await connection.execute(
                        text(
                            "SELECT has_column_privilege(:role, 'rate_domain', "
                            ":col, 'SELECT')"
                        ),
                        {"role": role, "col": column},
                    )
                ).scalar_one()
                assert not granted, f"{role} holds SELECT on rate_domain.{column}"


async def test_c_epoch_manager_surface_0049(db_engine: AsyncEngine) -> None:
    """0048/0049 C surface: F posture holds at the merged head.

    0048 replaces job_canonical_seam/skill_recompute_write and the
    match_eligible_job view; 0049 adds skill_live_df, the two
    skill_worker definer functions, and the match_candidate_job
    reader view, closing with the 0047-pattern sweeps. Generic
    PUBLIC/Data-API tests above cover every object; this test pins
    the intended per-object grants so a replace/sweep regression
    cannot silently widen or narrow the C surface.
    """
    await _ensure_data_api_roles(db_engine)
    # Reader surface: candidate view readable, definer/live-df denied.
    await _as_role(
        db_engine, "search_reader", "SELECT id, skill_ids FROM match_candidate_job LIMIT 1"
    )
    await _expect_42501(
        db_engine, "search_reader", "SELECT * FROM skill_live_df(1)"
    )
    await _expect_42501(
        db_engine, "search_reader", "SELECT skill_epoch_resolve_suspect(1, 1)"
    )
    async with db_engine.connect() as connection:
        async def fn_priv(role: str, signature: str) -> bool:
            return bool(
                (
                    await connection.execute(
                        text("SELECT has_function_privilege(:role, :fn, 'EXECUTE')"),
                        {"role": role, "fn": signature},
                    )
                ).scalar_one()
            )

        resolve = "public.skill_epoch_resolve_suspect(integer, integer)"
        publish = (
            "public.skill_epoch_publish_fresh"
            "(integer, integer, text, bytea, bytea, bytea, text, text)"
        )
        live_df = "public.skill_live_df(integer)"
        recompute = (
            "public.skill_recompute_write"
            "(uuid, integer, integer[], integer, bytea, boolean)"
        )
        # Intended grants: worker drives the definers, never live_df.
        assert await fn_priv("skill_worker", resolve)
        assert await fn_priv("skill_worker", publish)
        assert not await fn_priv("skill_worker", live_df)
        # 0048 CREATE OR REPLACE preserved the 0044 worker grant.
        assert await fn_priv("skill_worker", recompute)
        # PUBLIC holds nothing on replaced or new functions.
        for signature in (
            resolve,
            publish,
            live_df,
            recompute,
            "public.job_canonical_seam()",
        ):
            assert not await fn_priv("public", signature), signature
        # Data API roles hold nothing on the 0049 objects/views.
        for role in _DATA_API_ROLES:
            for signature in (resolve, publish, live_df):
                assert not await fn_priv(role, signature), (role, signature)
            for view in ("match_candidate_job", "match_eligible_job"):
                granted = (
                    await connection.execute(
                        text("SELECT has_table_privilege(:role, :tbl, 'SELECT')"),
                        {"role": role, "tbl": view},
                    )
                ).scalar_one()
                assert not granted, f"{role} holds SELECT on {view}"
        # Candidate view keeps the security_barrier serving pattern.
        options = (
            await connection.execute(
                text(
                    "SELECT reloptions FROM pg_class "
                    "WHERE relname = 'match_candidate_job'"
                )
            )
        ).scalar_one()
        assert options is not None and "security_barrier=true" in options
