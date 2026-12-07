#!/usr/bin/env python3
"""Collect-all verification runner for the hosted-schema gate pack.

Reads every expected value and SQL statement from verification_contract.json
(single shared contract; this script restates none of them). Runs against a
disposable local PostgreSQL via psql. Evidence class of every result this
script produces locally is "simulated"; the same contract, run by the
operator against hosted Supabase with the hosted baseline, is what produces
"operator executed" evidence. A pass here never authorizes a hosted step.

Modes:
  capture   Record a baseline (revision, counts, MD5s, sequences, extensions)
            bound to --run-id. Writes --out JSON.
  verify    Run all assertions for --stage (preflight|restored|post0024).
            Baseline source: --baseline captured.json (run_id must match
            --run-id, else stale-checkpoint stop) or --baseline hosted
            (contract expected_hosted_baseline_0021).
  negatives Run the 42501 negative tests + positive controls for the stage.

Exit code 0 only when every check passes. All failures are collected and
reported together; a failed query is a failed check, never a crash.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTRACT = json.loads((HERE.parent / "verification_contract.json").read_text())


class Runner:
    def __init__(self, host: str, port: int, user: str, db: str) -> None:
        self.host, self.port, self.user, self.db = host, port, user, db
        self.checks: list[dict] = []

    def psql(self, sql: str, db: str | None = None) -> subprocess.CompletedProcess:
        setup = CONTRACT["session_settings"]["setup_sql"]
        full = f"{setup} SELECT row_to_json(q) FROM ({sql.strip().rstrip(';')}) q;"
        return subprocess.run(
            ["psql", "-h", self.host, "-p", str(self.port), "-U", self.user,
             "-d", db or self.db, "-v", "ON_ERROR_STOP=1", "-At", "-c", full],
            capture_output=True, text=True, timeout=180,
        )

    def q(self, name: str) -> dict:
        sql = CONTRACT["queries"][name]
        proc = self.psql(sql)
        if proc.returncode != 0:
            self.check(f"query_{name}", False, proc.stderr.strip()[:300], "query succeeds")
            return {}
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
        return json.loads(lines[-1]) if lines else {}

    def qrows(self, name: str) -> list[dict]:
        sql = CONTRACT["queries"][name]
        proc = self.psql(sql)
        if proc.returncode != 0:
            self.check(f"query_{name}", False, proc.stderr.strip()[:300], "query succeeds")
            return []
        return [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]

    def check(self, name: str, ok: bool, observed, expected) -> None:
        self.checks.append({"check": name, "status": "pass" if ok else "fail",
                            "observed": observed, "expected": expected})

    # -- shared assertion blocks -------------------------------------------
    def assert_identity(self, baseline: dict) -> None:
        r = self.q("revision")
        self.check("revision", r.get("v") == baseline["revision"],
                   r.get("v"), baseline["revision"])
        r = self.q("counts")
        for k, exp in baseline["counts"].items():
            self.check(f"count_{k}", r.get(k) == exp, r.get(k), exp)
        for key in ("job", "occurrence", "occurrence_apply_urls", "source", "platform"):
            r = self.q(f"md5_{key}")
            self.check(f"md5_{key}", r.get("v") == baseline["md5"][key],
                       r.get("v"), baseline["md5"][key])
        r = self.q("sequences")
        obs = {
            "change_event_id_seq": {"last_value": r.get("change_event_last"),
                                    "is_called": r.get("change_event_called")},
            "serverless_task_queue_id_seq": {"last_value": r.get("queue_last"),
                                             "is_called": r.get("queue_called")},
            "serverless_execution_log_id_seq": {"last_value": r.get("execution_log_last"),
                                                "is_called": r.get("execution_log_called")},
        }
        for k, exp in baseline["sequences"].items():
            self.check(f"sequence_{k}", obs.get(k) == exp, obs.get(k), exp)
        r = self.q("extensions")
        have = set((r.get("v") or "").split(","))
        for ext in baseline["extensions_required"]:
            self.check(f"extension_{ext}", ext in have, sorted(have), f"contains {ext}")

    def assert_integrity(self) -> None:
        a = CONTRACT["assertions"]["preflight_0021"]
        r = self.q("machinery_0018")
        for k, exp in a["machinery_0018"].items():
            self.check(f"machinery_{k}", r.get(k) == exp, r.get(k), exp)
        r = self.q("invalid_indexes")
        self.check("invalid_indexes", r.get("n") == a["invalid_indexes"],
                   r.get("n"), a["invalid_indexes"])
        r = self.q("integrity")
        ig = a["integrity"]
        self.check("tsv_populated", (r.get("jobs_with_tsv") or 0) > ig["jobs_with_tsv_gt"],
                   r.get("jobs_with_tsv"), f">{ig['jobs_with_tsv_gt']}")
        self.check("counter_consistency", r.get("counter_mismatches") == ig["counter_mismatches"],
                   r.get("counter_mismatches"), ig["counter_mismatches"])
        self.check("fk_integrity", r.get("fk_orphans") == ig["fk_orphans"],
                   r.get("fk_orphans"), ig["fk_orphans"])
        self.check("apply_links_present", (r.get("apply_links") or 0) > ig["apply_links_gt"],
                   r.get("apply_links"), f">{ig['apply_links_gt']}")

    def assert_privileges(self) -> None:
        pm = CONTRACT["assertions"]["privilege_matrix"]
        r = self.q("reader_matrix")
        for k in pm["reader_expect_true"]:
            self.check(f"reader_{k}", r.get(k) is True, r.get(k), True)
        for k in pm["reader_expect_false"]:
            self.check(f"reader_{k}", r.get(k) is False, r.get(k), False)
        r = self.q("reader_limits")
        cfg = r.get("cfg") or ""
        for needle in pm["reader_limits_contains"]:
            self.check(f"reader_limit_{needle.split('=')[0]}", needle in cfg, cfg, f"contains {needle}")
        r = self.q("limiter_matrix")
        for k in pm["limiter_expect_true"]:
            self.check(f"limiter_{k}", r.get(k) is True, r.get(k), True)
        for k in pm["limiter_expect_false"]:
            self.check(f"limiter_{k}", r.get(k) is False, r.get(k), False)
        expected_zero = {"data_api_catalog": pm["data_api_catalog"],
                         "data_api_columns": pm["data_api_columns"],
                         "default_privileges": pm["default_privileges_creation_role_scope"]}
        for name, exp in expected_zero.items():
            r = self.q(name)
            self.check(name, r.get("n") == exp, r.get("n"), exp)
        r = self.q("data_api_sequences_functions")
        self.check("data_api_seq_grants", r.get("seq_grants") == pm["data_api_sequences_functions"]["seq_grants"],
                   r.get("seq_grants"), pm["data_api_sequences_functions"]["seq_grants"])
        self.check("data_api_fn_grants", r.get("fn_grants") == pm["data_api_sequences_functions"]["fn_grants"],
                   r.get("fn_grants"), pm["data_api_sequences_functions"]["fn_grants"])
        # schema_grants is a recorded diagnostic (PostgreSQL grants USAGE on
        # public to PUBLIC by default on fresh clusters; hosted G5 scope
        # asserts table/column/sequence/function ACLs). Recorded, not gated.
        self.checks.append({"check": "data_api_schema_grants_diagnostic", "status": "pass",
                            "observed": r.get("schema_grants"),
                            "expected": "diagnostic only (see contract note)"})
        r = self.q("data_api_effective")
        for k, v in r.items():
            self.check(f"effective_{k}", v is False, v, False)
        r = self.q("rls_state")
        self.check("rls_all_tables", r.get("tables_without_rls") == pm["rls_tables_without_rls"],
                   r.get("tables_without_rls"), pm["rls_tables_without_rls"])
        r = self.q("bucket")
        self.check("bucket_rls", r.get("bucket_rls") is pm["bucket_rls"], r.get("bucket_rls"), pm["bucket_rls"])
        self.check("bucket_policy", (r.get("bucket_policies") or 0) >= pm["bucket_policies_gte"],
                   r.get("bucket_policies"), f">={pm['bucket_policies_gte']}")
        self.check("reader_policies", r.get("reader_policies") == pm["reader_policies"],
                   r.get("reader_policies"), pm["reader_policies"])
        r = self.q("role_memberships")
        self.check("runtime_roles_no_memberships", r.get("n") == pm["runtime_role_memberships"],
                   r.get("n"), pm["runtime_role_memberships"])
        rows = self.qrows("role_attributes")
        for row in rows:
            if row.get("rolname") in pm["runtime_roles_not_superuser_not_bypassrls"]:
                ok = row.get("rolsuper") is False and row.get("rolbypassrls") is False
                self.check(f"role_attrs_{row.get('rolname')}", ok, row, "not superuser, not bypassrls")

    def assert_deny_by_default(self) -> None:
        r = self.q("deny_by_default")
        exp = CONTRACT["assertions"]["post_0024"]["deny_by_default"]["enabled_sources"]
        self.check("enabled_sources", r.get("enabled_sources") == exp,
                   r.get("enabled_sources"), exp)

    def assert_post0024(self) -> None:
        a = CONTRACT["assertions"]["post_0024"]
        r = self.q("publication_table")
        for k, exp in a["publication_table"].items():
            self.check(f"publication_{k}", r.get(k) == exp, r.get(k), exp)
        r = self.q("publication_rows")
        self.check("publication_rows", r.get("n") == a["publication_rows_at_migration"],
                   r.get("n"), a["publication_rows_at_migration"])
        r = self.q("publication_privileges")
        for k, v in r.items():
            self.check(f"publication_priv_{k}", v is False, v, False)
        r = self.q("coverage_keys")
        self.check("coverage_greenhouse", r.get("greenhouse") == a["coverage_keys"]["greenhouse"],
                   r.get("greenhouse"), a["coverage_keys"]["greenhouse"])
        self.check("coverage_s7_implemented", r.get("s7_implemented") == a["coverage_keys"]["s7_implemented"],
                   r.get("s7_implemented"), a["coverage_keys"]["s7_implemented"])
        rows = self.qrows("coverage_states")
        obs = {row["coverage_state"]: row["n"] for row in rows}
        self.check("coverage_states", obs == a["coverage_states"], obs, a["coverage_states"])

    # -- negatives ----------------------------------------------------------
    def run_role_sql(self, role: str, sql: str) -> subprocess.CompletedProcess:
        script = (f"\\set VERBOSITY verbose\nBEGIN;\nSET LOCAL ROLE {role};\n"
                  f"{sql};\nROLLBACK;\n")
        return subprocess.run(
            ["psql", "-h", self.host, "-p", str(self.port), "-U", self.user,
             "-d", self.db, "-v", "ON_ERROR_STOP=1"],
            input=script, capture_output=True, text=True, timeout=60,
        )

    def assert_negatives(self, stage: str) -> None:
        for neg in CONTRACT["negative_tests_42501"]:
            if neg.get("requires_revision_gte") == "0022" and stage != "post0024":
                self.checks.append({"check": f"neg_{neg['name']}", "status": "pass",
                                    "observed": "skipped: table absent before 0022",
                                    "expected": "n/a pre-0022"})
                continue
            proc = self.run_role_sql(neg["role"], neg["sql"])
            ok = proc.returncode != 0 and neg["expect_sqlstate"] in proc.stderr
            self.check(f"neg_{neg['name']}", ok,
                       (proc.stderr.strip().splitlines() or ["<no stderr>"])[0][:200],
                       f"SQLSTATE {neg['expect_sqlstate']}")
        for pos in CONTRACT["positive_controls"]:
            proc = self.run_role_sql(pos["role"], pos["sql"])
            self.check(f"pos_{pos['name']}", proc.returncode == 0,
                       proc.stderr.strip()[:200] or "ok", "success")

    # -- capture ------------------------------------------------------------
    def capture(self, run_id: str) -> dict:
        rev = self.q("revision")
        counts = self.q("counts")
        md5 = {k: self.q(f"md5_{k}").get("v")
               for k in ("job", "occurrence", "occurrence_apply_urls", "source", "platform")}
        r = self.q("sequences")
        sequences = {
            "change_event_id_seq": {"last_value": r.get("change_event_last"),
                                    "is_called": r.get("change_event_called")},
            "serverless_task_queue_id_seq": {"last_value": r.get("queue_last"),
                                             "is_called": r.get("queue_called")},
            "serverless_execution_log_id_seq": {"last_value": r.get("execution_log_last"),
                                                "is_called": r.get("execution_log_called")},
        }
        ext = self.q("extensions")
        return {
            "run_id": run_id,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "evidence_class": "simulated",
            "revision": rev.get("v"),
            "counts": counts,
            "md5": md5,
            "sequences": sequences,
            "extensions_required": CONTRACT["expected_hosted_baseline_0021"]["extensions_required"],
            "extensions_observed": (ext.get("v") or "").split(","),
        }


def load_baseline(spec: str, run_id: str, runner: Runner) -> dict | None:
    if spec == "hosted":
        return CONTRACT["expected_hosted_baseline_0021"]
    data = json.loads(Path(spec).read_text())
    if data.get("run_id") != run_id:
        runner.check("run_binding", False,
                     f"baseline run_id={data.get('run_id')!r} != current run_id={run_id!r}",
                     "matching run_id (stale-checkpoint stop)")
        return None
    return data


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["capture", "verify", "negatives"])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=55434)
    ap.add_argument("--user", default="jobindex")
    ap.add_argument("--db", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--stage", default="preflight",
                    choices=["preflight", "restored", "post0024"])
    ap.add_argument("--baseline", default="hosted")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    runner = Runner(args.host, args.port, args.user, args.db)
    result: dict = {"mode": args.mode, "stage": args.stage, "run_id": args.run_id,
                    "db": args.db, "evidence_class": "simulated",
                    "contract_version": CONTRACT["contract_version"]}

    if args.mode == "capture":
        result["baseline"] = runner.capture(args.run_id)
        result["checks"] = runner.checks
        ok = all(c["status"] == "pass" for c in runner.checks)
    else:
        baseline = load_baseline(args.baseline, args.run_id, runner)
        if baseline is not None:
            blocks = []
            if args.mode == "verify":
                if args.stage == "post0024":
                    expected = dict(baseline)
                    expected["revision"] = CONTRACT["target"]["revision_after"]
                    blocks = [("identity", lambda: runner.assert_identity(expected)),
                              ("post0024", runner.assert_post0024)]
                else:
                    blocks = [("identity", lambda: runner.assert_identity(baseline))]
                blocks += [("integrity", runner.assert_integrity),
                           ("privileges", runner.assert_privileges),
                           ("deny_by_default", runner.assert_deny_by_default)]
            else:
                blocks = [("negatives", lambda: runner.assert_negatives(args.stage))]
            for block_name, fn in blocks:
                try:
                    fn()
                except Exception as exc:  # a crashed block is a failed check, never a lost run
                    runner.check(f"block_{block_name}", False,
                                 f"{type(exc).__name__}: {exc}"[:300], "block completes")
        result["checks"] = runner.checks
        ok = all(c["status"] == "pass" for c in runner.checks)

    result["summary"] = {
        "pass": sum(1 for c in runner.checks if c["status"] == "pass"),
        "fail": sum(1 for c in runner.checks if c["status"] == "fail"),
    }
    result["status"] = "pass" if ok else "fail"
    Path(args.out).write_text(json.dumps(result, indent=1))
    print(json.dumps({"mode": args.mode, "stage": args.stage, "status": result["status"],
                      **result["summary"], "out": args.out}))
    for c in runner.checks:
        if c["status"] == "fail":
            print(f"FAIL {c['check']}: observed={c['observed']} expected={c['expected']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
