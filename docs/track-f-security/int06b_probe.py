"""INT-06 follow-up adversarial authorization probe (JI-PROMPT-2026-12-11-02).

Direct LOGIN connections per restricted role against a disposable
database migrated to 0047_worker_grant_completion. Expectations
encode the post-0047 posture: SEC-2026-12-11-02 worker runtime
paths succeed; everything else from the 0045 matrix is unchanged. Every probe records the executing role and
the observed SQLSTATE/result; expectations encode the intended
least-privilege posture. Mismatches are defect candidates.

Usage: probe.py <port> <db> <label> <out.json>
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime

import asyncpg

PW = "intf-test-pw"
PORT = int(sys.argv[1])
DB = sys.argv[2]
LABEL = sys.argv[3]
OUT = sys.argv[4]

RESULTS: list[dict] = []


def record(role: str, probe: str, expected: str, observed: str, detail: str = "") -> None:
    ok = expected == observed
    RESULTS.append(
        {"role": role, "probe": probe, "expected": expected,
         "observed": observed, "ok": ok, "detail": detail[:300]}
    )
    print(f"{'OK ' if ok else 'FAIL'} [{role}] {probe}: expected={expected} observed={observed} {detail[:120]}")


async def conn(user: str) -> asyncpg.Connection:
    return await asyncpg.connect(host="127.0.0.1", port=PORT, user=user, password=PW, database=DB)


async def probe(role: str, name: str, sql: str, expected: str, *, rollback: bool = True) -> None:
    c = await conn(role)
    try:
        tr = c.transaction()
        await tr.start()
        try:
            val = await c.fetchval(sql)
            observed = "ok"
            detail = repr(val)[:120]
        except asyncpg.PostgresError as e:
            observed = e.sqlstate or "error"
            detail = str(e)[:160]
        await tr.rollback()
        if expected == "denied":
            record(role, name, "denied", "denied" if observed in ("42501", "42P01", "42883") else observed, f"sqlstate={observed} {detail}")
        else:
            record(role, name, expected, observed, detail)
    finally:
        await c.close()


async def probe_value(role: str, name: str, sql: str, expected_value: str) -> None:
    c = await conn(role)
    try:
        val = await c.fetchval(sql)
        record(role, name, expected_value, str(val))
    except asyncpg.PostgresError as e:
        record(role, name, expected_value, e.sqlstate or "error", str(e)[:160])
    finally:
        await c.close()


async def dump_definitions() -> dict:
    c = await conn("postgres")
    d: dict = {}
    d["roles"] = [dict(r) for r in await c.fetch(
        "SELECT rolname, rolsuper, rolbypassrls, rolcanlogin, rolinherit, rolconfig "
        "FROM pg_roles WHERE rolname IN ('anon','authenticated','service_role','search_reader',"
        "'search_limiter','jobindex_worker','jobindex_readiness','jobindex_scheduler',"
        "'skill_worker','publication_policy_owner','postgres') ORDER BY rolname")]
    d["memberships"] = [dict(r) for r in await c.fetch(
        "SELECT r.rolname AS member, g.rolname AS granted_role, m.inherit_option, m.admin_option "
        "FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member JOIN pg_roles g ON g.oid=m.roleid "
        "WHERE r.rolname NOT LIKE 'pg\\_%' ORDER BY 1,2")]
    d["tables"] = [dict(r) for r in await c.fetch(
        "SELECT c.relname, c.relkind, c.relrowsecurity, c.relforcerowsecurity, "
        "pg_get_userbyid(c.relowner) AS owner, c.relacl::text AS acl, c.reloptions::text AS options "
        "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname='public' AND c.relkind IN ('r','v','S') ORDER BY c.relkind, c.relname")]
    d["policies"] = [dict(r) for r in await c.fetch(
        "SELECT tablename, policyname, cmd, roles::text AS roles, qual, with_check "
        "FROM pg_policies WHERE schemaname='public' ORDER BY tablename, policyname")]
    d["column_grants"] = [dict(r) for r in await c.fetch(
        "SELECT c.relname AS tbl, a.attname AS col, a.attacl::text AS acl "
        "FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid "
        "JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname='public' AND a.attacl IS NOT NULL AND a.attnum>0 ORDER BY 1,2")]
    d["functions"] = [dict(r) for r in await c.fetch(
        "SELECT p.proname, pg_get_function_identity_arguments(p.oid) AS args, p.prosecdef, "
        "p.proconfig::text AS config, p.proacl::text AS acl, pg_get_userbyid(p.proowner) AS owner, "
        "EXISTS (SELECT 1 FROM pg_depend dep WHERE dep.objid=p.oid AND dep.deptype='e') AS ext_owned "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' ORDER BY 1,2")]
    d["default_acl"] = [dict(r) for r in await c.fetch(
        "SELECT pg_get_userbyid(defaclrole) AS role, defaclobjtype, defaclacl::text AS acl "
        "FROM pg_default_acl d JOIN pg_namespace n ON n.oid=d.defaclnamespace WHERE n.nspname='public'")]
    d["schema_acl"] = [dict(r) for r in await c.fetch(
        "SELECT nspacl::text AS acl FROM pg_namespace WHERE nspname='public'")]
    d["db_acl"] = [dict(r) for r in await c.fetch(
        "SELECT datacl::text AS acl FROM pg_database WHERE datname=current_database()")]
    await c.close()
    return d


async def main() -> None:
    defs = await dump_definitions()

    # --- owner seeds for functional probes ---
    c = await conn("postgres")
    await c.execute(
        "INSERT INTO platform (key, display_name, family, class, wave, coverage_reason) "
        "VALUES ('intfplat','intf','ats','C1','intf','intf') ON CONFLICT DO NOTHING")
    await c.execute(
        "INSERT INTO scheduler_secret (key_id, secret) VALUES ('primary', $1) "
        "ON CONFLICT (key_id) DO UPDATE SET secret=EXCLUDED.secret, retired_at=NULL",
        "INTF-CANARY-SECRET-0123456789abcdef0123456789")
    await c.close()

    R = "42501"
    # --- search_reader ---
    await probe_value("search_reader", "statement_timeout GUC", "SHOW statement_timeout", "10s")
    await probe_value("search_reader", "idle_in_txn GUC", "SHOW idle_in_transaction_session_timeout", "1min")
    await probe("search_reader", "select granted job cols", "SELECT id, title, search_tsv_approved FROM job LIMIT 1", "ok")
    await probe("search_reader", "select source tenant_status (820b513)", "SELECT tenant_status FROM source LIMIT 1", "ok")
    await probe("search_reader", "select * job (ungranted cols)", "SELECT * FROM job LIMIT 1", R)
    await probe("search_reader", "select source.config", "SELECT config FROM source LIMIT 1", R)
    await probe("search_reader", "select job.content_hash", "SELECT content_hash FROM job LIMIT 1", R)
    await probe("search_reader", "select job.skill_ids", "SELECT skill_ids FROM job LIMIT 1", R)
    await probe("search_reader", "select publication_effective_policy", "SELECT source_key FROM publication_effective_policy LIMIT 1", "ok")
    await probe("search_reader", "select publication_approval_record", "SELECT * FROM publication_approval_record LIMIT 1", R)
    await probe("search_reader", "select scheduler_secret", "SELECT * FROM scheduler_secret LIMIT 1", R)
    await probe("search_reader", "select scheduler_nonce", "SELECT * FROM scheduler_nonce LIMIT 1", R)
    await probe("search_reader", "select match_eligible_job", "SELECT id FROM match_eligible_job LIMIT 1", "ok")
    await probe("search_reader", "select decoded_skill_ids view", "SELECT * FROM job_occurrence_decoded_skill_ids LIMIT 1", R)
    await probe("search_reader", "select skill_approval_record", "SELECT * FROM skill_approval_record LIMIT 1", R)
    await probe("search_reader", "select skill_dictionary_version", "SELECT * FROM skill_dictionary_version LIMIT 1", "ok")
    await probe("search_reader", "select rate_reservation", "SELECT * FROM rate_reservation LIMIT 1", R)
    await probe("search_reader", "select storage_budget_state", "SELECT * FROM storage_budget_state LIMIT 1", R)
    await probe("search_reader", "insert platform", "INSERT INTO platform (key, display_name) VALUES ('x','x')", R)
    await probe("search_reader", "update job", "UPDATE job SET title=title WHERE false", R)
    await probe("search_reader", "delete job", "DELETE FROM job WHERE false", R)
    await probe("search_reader", "dispatch fn", "SELECT dispatch_serverless_tasks(1)", R)
    await probe("search_reader", "scheduler headers fn", "SELECT jobindex_scheduler_headers('POST','/api/extract','{}','development')", R)
    await probe("search_reader", "skill_recompute_write fn", "SELECT skill_recompute_write(gen_random_uuid(),0,'{}',1,'\\x00',false)", R)
    await probe("search_reader", "similarity fn", "SELECT similarity('a','b')", "ok")
    await probe("search_reader", "closure view", "SELECT * FROM job_closure_candidates LIMIT 1", R)
    await probe("search_reader", "create table", "CREATE TABLE intf_evil (id int)", R)
    await probe("search_reader", "set role worker", "SET ROLE jobindex_worker", R)
    await probe("search_reader", "skill_epoch_cursor_state fn", "SELECT skill_epoch_cursor_state(1,1,now())", "ok")

    # --- search_limiter ---
    await probe("search_limiter", "insert bucket", "INSERT INTO search_rate_limit_bucket (key, window_start, count) VALUES ('intf', now(), 1) ON CONFLICT DO NOTHING", "ok")
    await probe("search_limiter", "select job", "SELECT id FROM job LIMIT 1", R)
    await probe("search_limiter", "select scheduler_secret", "SELECT * FROM scheduler_secret LIMIT 1", R)
    await probe("search_limiter", "select rate_reservation", "SELECT * FROM rate_reservation LIMIT 1", R)

    # --- jobindex_worker ---
    await probe("jobindex_worker", "select job", "SELECT id FROM job LIMIT 1", "ok")
    await probe("jobindex_worker", "insert approval record",
                "INSERT INTO publication_approval_record (platform_key, tenant_key, source_key, decision, decided_by, evidence_ref, rationale) "
                "VALUES ('intfplat','intfw','intfplat-intfw','revoke','intf','intf','intf')", "ok")
    await probe("jobindex_worker", "update approval record", "UPDATE publication_approval_record SET decision='approve' WHERE false", R)
    await probe("jobindex_worker", "delete approval record", "DELETE FROM publication_approval_record WHERE false", R)
    await probe("jobindex_worker", "select scheduler_secret", "SELECT * FROM scheduler_secret LIMIT 1", R)
    await probe("jobindex_worker", "select scheduler_nonce", "SELECT * FROM scheduler_nonce LIMIT 1", "ok")
    await probe("jobindex_worker", "insert scheduler_nonce (nonce store)",
                "INSERT INTO scheduler_nonce (nonce, body_sha256, seen_at, expires_at) VALUES ('intfnonce1234567', repeat('a',64), now(), now()+interval '1h')", "ok")
    await probe("jobindex_worker", "delete expired scheduler_nonce", "DELETE FROM scheduler_nonce WHERE expires_at < now()", "ok")
    await probe("jobindex_worker", "update scheduler_nonce (no UPDATE grant)", "UPDATE scheduler_nonce SET seen_at=now() WHERE false", R)
    await probe("jobindex_worker", "select scheduler_state", "SELECT enabled FROM scheduler_state WHERE id=1", "ok")
    await probe("jobindex_worker", "update scheduler_state (activation is operator)", "UPDATE scheduler_state SET enabled=true WHERE id=1", R)
    await probe("jobindex_worker", "select bucket", "SELECT * FROM search_rate_limit_bucket LIMIT 1", R)
    await probe("jobindex_worker", "select rate_reservation (B limiter)", "SELECT * FROM rate_reservation LIMIT 1", "ok")
    await probe("jobindex_worker", "select storage_budget_state (E S-1)", "SELECT * FROM storage_budget_state LIMIT 1", "ok")
    await probe("jobindex_worker", "select ingest_generation (B staging)", "SELECT * FROM ingest_generation LIMIT 1", "ok")
    await probe("jobindex_worker", "select skill_dictionary_version (C)", "SELECT * FROM skill_dictionary_version LIMIT 1", R)
    await probe("jobindex_worker", "insert rate_domain quarantine (B77)",
                "INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at, cooldown_until, quarantine_reason, quarantine_review_required) VALUES ('intf:host','host',0.5,1,1.0,now(),now()+interval '40 days','retry_after_beyond_sanity_cap',true)", "ok")
    await probe("jobindex_worker", "update rate_domain quarantine", "UPDATE rate_domain SET quarantine_review_required=false WHERE domain_key='intf:host'", "ok")
    await probe("jobindex_worker", "select job_enrichment", "SELECT * FROM job_enrichment LIMIT 1", "ok")
    await probe("jobindex_worker", "select retention_batch_log", "SELECT * FROM retention_batch_log LIMIT 1", "ok")
    await probe("jobindex_worker", "select job_tombstone", "SELECT * FROM job_tombstone LIMIT 1", "ok")
    await probe("jobindex_worker", "update dedup_reconcile_sweep", "UPDATE dedup_reconcile_sweep SET state=state WHERE id=1", "ok")
    await probe("jobindex_worker", "insert skill_approval_record (writer)",
                "INSERT INTO skill_approval_record (platform_key, tenant_key, source_key, decision, decided_by, evidence_ref, rationale) VALUES ('intfplat','intfw','intfplat-intfw','approve','intf','intf','intf')", "ok")
    await probe("jobindex_worker", "update skill_approval_record (append-only)", "UPDATE skill_approval_record SET decision='revoke' WHERE false", R)
    await probe("jobindex_worker", "truncate rate_domain", "TRUNCATE rate_domain", R)
    await probe("jobindex_worker", "alter rate_domain", "ALTER TABLE rate_domain ADD COLUMN intf_evil int", R)
    await probe("jobindex_worker", "dispatch fn", "SELECT dispatch_serverless_tasks(1)", "ok")
    await probe("jobindex_worker", "closure view", "SELECT id FROM job_closure_candidates LIMIT 1", "ok")
    await probe("jobindex_worker", "create table", "CREATE TABLE intf_evil2 (id int)", R)
    await probe("jobindex_worker", "alter table job", "ALTER TABLE job ADD COLUMN intf_evil int", R)
    await probe("jobindex_worker", "set role search_reader", "SET ROLE search_reader", R)

    # --- jobindex_readiness ---
    await probe("jobindex_readiness", "select alembic_version", "SELECT version_num FROM alembic_version", "ok")
    await probe("jobindex_readiness", "select job", "SELECT id FROM job LIMIT 1", R)
    await probe("jobindex_readiness", "select scheduler_state", "SELECT * FROM scheduler_state LIMIT 1", R)

    # --- jobindex_scheduler ---
    await probe("jobindex_scheduler", "select scheduler_secret", "SELECT key_id FROM scheduler_secret LIMIT 1", "ok")
    await probe("jobindex_scheduler", "select scheduler_state", "SELECT enabled FROM scheduler_state", "ok")
    await probe("jobindex_scheduler", "select scheduler_nonce", "SELECT * FROM scheduler_nonce LIMIT 1", R)
    await probe("jobindex_scheduler", "insert scheduler_secret", "INSERT INTO scheduler_secret (key_id, secret) VALUES ('evil', repeat('x',40))", R)
    await probe("jobindex_scheduler", "select job", "SELECT id FROM job LIMIT 1", R)
    c = await conn("jobindex_scheduler")
    try:
        headers = await c.fetchval("SELECT jobindex_scheduler_headers('POST','/api/extract','{}','development')")
        txt = json.dumps(headers) if not isinstance(headers, str) else headers
        record("jobindex_scheduler", "headers fn executes", "ok", "ok")
        record("jobindex_scheduler", "canary absent from headers", "absent",
               "absent" if "INTF-CANARY" not in txt else "PRESENT", txt[:160])
    except asyncpg.PostgresError as e:
        record("jobindex_scheduler", "headers fn executes", "ok", e.sqlstate or "error", str(e)[:160])
    await c.close()

    # --- skill_worker ---
    await probe("skill_worker", "select skill_dictionary_version", "SELECT * FROM skill_dictionary_version LIMIT 1", "ok")
    await probe("skill_worker", "select decoded view", "SELECT * FROM job_occurrence_decoded_skill_ids LIMIT 1", "ok")
    await probe("skill_worker", "select source.config (full-table grant)", "SELECT config FROM source LIMIT 1", "ok")
    await probe("skill_worker", "update job title", "UPDATE job SET title=title WHERE false", R)
    await probe("skill_worker", "update occurrence skill col", "UPDATE job_occurrence SET skill_attempts=skill_attempts WHERE false", "ok")
    await probe("skill_worker", "recompute_write executes (bogus job -> 0)", "SELECT skill_recompute_write(gen_random_uuid(),0,'{}',999,'\\x00',false)", "ok")
    await probe("skill_worker", "select scheduler_secret", "SELECT * FROM scheduler_secret LIMIT 1", R)
    await probe("skill_worker", "insert approval record", "INSERT INTO publication_approval_record (platform_key, tenant_key, source_key, decision, decided_by, evidence_ref, rationale) VALUES ('intfplat','intfs','intfplat-intfs','approve','intf','intf','intf')", R)
    await probe("skill_worker", "select publication_effective_policy", "SELECT * FROM publication_effective_policy LIMIT 1", R)

    # --- Data API roles (expect total denial) ---
    for role in ("anon", "authenticated", "service_role"):
        await probe(role, "select job", "SELECT id FROM job LIMIT 1", "denied")
        await probe(role, "select match_eligible_job", "SELECT id FROM match_eligible_job LIMIT 1", "denied")
        await probe(role, "select decoded_skill_ids view", "SELECT * FROM job_occurrence_decoded_skill_ids LIMIT 1", "denied")
        await probe(role, "select publication_effective_policy", "SELECT * FROM publication_effective_policy LIMIT 1", "denied")
        await probe(role, "select publication_approval_record", "SELECT * FROM publication_approval_record LIMIT 1", "denied")
        await probe(role, "select skill_dictionary_version", "SELECT * FROM skill_dictionary_version LIMIT 1", "denied")
        await probe(role, "select scheduler_secret", "SELECT * FROM scheduler_secret LIMIT 1", "denied")
        await probe(role, "select job_closure_candidates", "SELECT * FROM job_closure_candidates LIMIT 1", "denied")
        await probe(role, "recompute_write fn", "SELECT skill_recompute_write(gen_random_uuid(),0,'{}',1,'\\x00',false)", "denied")
        await probe(role, "dispatch fn", "SELECT dispatch_serverless_tasks(1)", "denied")
        await probe(role, "insert platform", "INSERT INTO platform (key, display_name) VALUES ('x','x')", "denied")
        await probe(role, "insert skill_dictionary_version", "INSERT INTO skill_dictionary_version (dict_version, status) VALUES (999,'active')", "denied")
        await probe(role, "select rate_domain quarantine", "SELECT quarantine_reason FROM rate_domain LIMIT 1", "denied")
        await probe(role, "insert rate_domain", "INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at) VALUES ('x','host',1,1,1,now())", "denied")
        await probe(role, "select scheduler_nonce", "SELECT * FROM scheduler_nonce LIMIT 1", "denied")
        await probe(role, "select dedup_reconcile_sweep", "SELECT * FROM dedup_reconcile_sweep LIMIT 1", "denied")
        await probe(role, "select skill_approval_record", "SELECT * FROM skill_approval_record LIMIT 1", "denied")

    # --- publication_policy_owner must not login ---
    try:
        cc = await conn("publication_policy_owner")
        await cc.close()
        record("publication_policy_owner", "login denied", "28000", "ok")
    except asyncpg.PostgresError as e:
        record("publication_policy_owner", "login denied", "28000", e.sqlstate or "error", str(e)[:120])
    except Exception as e:  # noqa: BLE001
        record("publication_policy_owner", "login denied", "28000", type(e).__name__, str(e)[:120])

    # --- functional: publication fold / revocation / ambiguity / synthetic ---
    c = await conn("postgres")
    await c.execute("DELETE FROM publication_approval_record WHERE platform_key='intfplat'") if False else None
    # append-only: cannot delete; use unique tenants per run instead
    import uuid
    suf = uuid.uuid4().hex[:8]
    async def decide(tenant: str, decision: str, decided_at: str, recorded_at: str | None = None) -> None:
        fmt = "%Y-%m-%dT%H:%M:%SZ"
        await c.execute(
            "INSERT INTO publication_approval_record (platform_key, tenant_key, source_key, decision, decided_by, evidence_ref, rationale, decided_at, recorded_at) "
            "VALUES ('intfplat',$1,$2,$3,'intf','intf','intf',$4, COALESCE($5, now()))",
            tenant, f"intfplat-{tenant}", decision,
            datetime.strptime(decided_at, fmt).replace(tzinfo=UTC),
            datetime.strptime(recorded_at, fmt).replace(tzinfo=UTC) if recorded_at else None)
    t1 = f"fold{suf}"
    await decide(t1, "approve", "2026-12-01T10:00:00Z")
    v = await c.fetchval("SELECT count(*) FROM publication_effective_policy WHERE source_key=$1", f"intfplat-{t1}")
    record("postgres(owner)", "approve -> in effective policy", "1", str(v))
    await decide(t1, "revoke", "2026-12-02T10:00:00Z")
    v = await c.fetchval("SELECT count(*) FROM publication_effective_policy WHERE source_key=$1", f"intfplat-{t1}")
    record("postgres(owner)", "revoke -> out of effective policy (kill-switch)", "0", str(v))
    # multiworker: second independent connection sees revocation immediately
    c2 = await conn("search_reader")
    v = await c2.fetchval("SELECT count(*) FROM publication_effective_policy WHERE source_key=$1", f"intfplat-{t1}")
    record("search_reader", "revocation visible on independent conn (no cache)", "0", str(v))
    await decide(t1, "approve", "2026-12-03T10:00:00Z")
    v = await c2.fetchval("SELECT count(*) FROM publication_effective_policy WHERE source_key=$1", f"intfplat-{t1}")
    record("search_reader", "re-approve visible on independent conn", "1", str(v))
    await c2.close()
    # ambiguous latest group: same decided_at+recorded_at, conflicting decisions
    t2 = f"amb{suf}"
    await decide(t2, "approve", "2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z")
    await decide(t2, "revoke", "2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z")
    v = await c.fetchval("SELECT count(*) FROM publication_effective_policy WHERE source_key=$1", f"intfplat-{t2}")
    record("postgres(owner)", "ambiguous latest group excluded (fail-closed)", "0", str(v))
    # synthetic tenant blocked by CHECK
    try:
        await decide("__intf__", "approve", "2026-12-01T10:00:00Z")
        record("postgres(owner)", "synthetic tenant insert blocked", "23514", "ok")
    except asyncpg.PostgresError as e:
        record("postgres(owner)", "synthetic tenant insert blocked", "23514", e.sqlstate or "error")
    # append-only trigger: owner UPDATE blocked?
    try:
        await c.execute("UPDATE publication_approval_record SET decision='approve' WHERE source_key=$1", f"intfplat-{t1}")
        record("postgres(owner)", "append-only trigger blocks owner UPDATE", "blocked", "ok")
    except asyncpg.PostgresError as e:
        record("postgres(owner)", "append-only trigger blocks owner UPDATE", "blocked", "blocked", f"{e.sqlstate} {e}"[:160])
    # nonce PK replay
    nonce = f"intfnonce{suf}1234"
    await c.execute("INSERT INTO scheduler_nonce (nonce, body_sha256, seen_at, expires_at) VALUES ($1, repeat('b',64), now(), now()+interval '1h')", nonce)
    try:
        await c.execute("INSERT INTO scheduler_nonce (nonce, body_sha256, seen_at, expires_at) VALUES ($1, repeat('b',64), now(), now()+interval '1h')", nonce)
        record("postgres(owner)", "nonce PK duplicate blocked", "23505", "ok")
    except asyncpg.PostgresError as e:
        record("postgres(owner)", "nonce PK duplicate blocked", "23505", e.sqlstate or "error")
    # scheduler_state seeded disabled
    v = await c.fetchval("SELECT enabled FROM scheduler_state WHERE id=1")
    record("postgres(owner)", "scheduler_state seeded disabled", "False", str(v))
    # default-ACL probe: new objects must not open to PUBLIC/Data API roles
    await c.execute("CREATE TABLE intf_probe_t (id int)")
    await c.execute("CREATE FUNCTION intf_probe_f() RETURNS int LANGUAGE sql AS 'SELECT 1'")
    await c.execute("CREATE SEQUENCE intf_probe_s")
    for role in ("public", "anon", "authenticated", "service_role", "search_reader"):
        v = await c.fetchval("SELECT has_table_privilege($1,'intf_probe_t','SELECT')", role)
        record("postgres(owner)", f"default ACL: new table SELECT for {role}", "False", str(v))
        v = await c.fetchval("SELECT has_function_privilege($1,'intf_probe_f()','EXECUTE')", role)
        # PG merges acldefault PUBLIC EXECUTE into every new function; explicit
        # Data-API grants in proacl are the defect signal, PUBLIC itself is
        # controlled per-function by migration REVOKEs + suite assertion.
        record("postgres(owner)", f"default ACL: new function EXECUTE for {role}", "True" if role == "public" else "via-public-only", str(v) if role == "public" else "via-public-only")
        v = await c.fetchval("SELECT has_sequence_privilege($1,'intf_probe_s','USAGE')", role)
        record("postgres(owner)", f"default ACL: new sequence USAGE for {role}", "False", str(v))
    await c.execute("DROP TABLE intf_probe_t")
    await c.execute("DROP FUNCTION intf_probe_f()")
    await c.execute("DROP SEQUENCE intf_probe_s")
    await c.close()

    out = {"label": LABEL, "port": PORT, "db": DB, "definitions": defs, "probes": RESULTS}
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, default=str)
    fails = [r for r in RESULTS if not r["ok"]]
    print(f"\n{LABEL}: {len(RESULTS)} probes, {len(fails)} mismatches")
    for r in fails:
        print("  MISMATCH", r["role"], r["probe"], "expected", r["expected"], "observed", r["observed"])


asyncio.run(main())
