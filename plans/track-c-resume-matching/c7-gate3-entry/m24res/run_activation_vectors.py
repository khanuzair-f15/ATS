"""Activation vector runner (M24 residual item 3; F re-runs at activation).

Executes the cursor vectors of ``activation_vectors.json`` against the
real cursor code with secrets injected from the environment:

  JOBINDEX_VECTOR_SECRET_CURRENT=<hex> JOBINDEX_VECTOR_SECRET_PREVIOUS=<hex> \\
      python run_activation_vectors.py [--out vector_record.json]

Without the env vars, synthetic secrets are used and the record is
labelled local-scope only — synthetic-secret passes are never
activation proof. Kill-switch vectors (KS-*) need PostgreSQL and run
through ``tests/skills/m24res/test_kill_switch_vectors_pg.py`` (same
JSON definitions); this runner reports them as not-run when no DSN
is provided, never as passed.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
WT = HERE.parents[3]
sys.path.insert(0, str(WT / "src"))

from jobindex.skills.matching.cursor import (  # noqa: E402
    CursorPosition,
    KeyBundle,
    KeyRing,
    MatchCursorError,
    MatchQuery,
    mint_cursor,
    validate_cursor,
)
from jobindex.skills.matching.idf import FORMULA_VERSION  # noqa: E402
from jobindex.skills.matching.service import session_salt_for  # noqa: E402

NOW = 1_800_000_000.0
TOKEN = "vector-session-token-0123456789abcdef"
TOKEN_OTHER = "vector-session-token-other-0123456789"


def _query(**overrides: object) -> MatchQuery:
    base: dict[str, object] = {
        "skill_ids": (101, 102), "dict_version": 11, "weight_epoch": 1,
        "formula_version": FORMULA_VERSION, "filters": {},
    }
    base.update(overrides)
    return MatchQuery(**base)  # type: ignore[arg-type]


def _position() -> CursorPosition:
    return CursorPosition(
        score=8123, sort_at=datetime(2026, 12, 10, 9, 30, tzinfo=UTC), job_id=4242)


def _validate(ring: KeyRing, salt: bytes, cursor: str, *,
              query: MatchQuery | None = None, state: str = "current",
              retained: frozenset[int] = frozenset({11}), now: float = NOW) -> str:
    try:
        validate_cursor(
            keyring=ring, session_salt=salt, query=query or _query(), cursor=cursor,
            retained_dict_versions=retained,
            epoch_state=lambda dv, we: state, now=now)  # type: ignore[arg-type]
        return "ok"
    except MatchCursorError as exc:
        return exc.code


def _tamper(cursor: str, field: str) -> str:
    prefix, body, mac = cursor.split(":")
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    payload[field] = {
        "score": 1, "dv": 12, "we": 99, "fp": "0" * 32, "fh": "0" * 64,
        "job_id": 7, "fv": "other_formula",
    }[field]
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    encoded = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    return f"{prefix}:{encoded}:{mac}"


def run_cursor_vectors(secret_current: bytes, secret_previous: bytes) -> list[dict]:
    vectors = json.loads((HERE / "activation_vectors.json").read_text())["cursor_vectors"]
    ring = KeyRing(current=KeyBundle("kid-current", secret_current),
                   previous=KeyBundle("kid-previous", secret_previous),
                   previous_valid_until=NOW + 3600)
    ring_prev_only = KeyRing(current=KeyBundle("kid-previous", secret_previous))
    salt = session_salt_for(ring, TOKEN)
    salt_prev = session_salt_for(ring_prev_only, TOKEN)
    cursor = mint_cursor(keyring=ring, session_salt=salt,
                         query=_query(), position=_position())
    cursor_prev = mint_cursor(keyring=ring_prev_only, session_salt=salt_prev,
                              query=_query(), position=_position())
    results: list[dict] = []
    for vector in vectors:
        kind = vector["kind"]
        if kind == "valid_current":
            observed = _validate(ring, salt, cursor)
        elif kind == "tamper_field":
            observed = _validate(ring, salt, _tamper(cursor, vector["field"]))
        elif kind == "kid_confusion":
            # Previous-kid payload carrying a MAC made under the current
            # key's cursor (swap MACs between the two cursors).
            confused = cursor_prev.rsplit(":", 1)[0] + ":" + cursor.rsplit(":", 1)[1]
            observed = _validate(ring, salt_prev, confused)
        elif kind == "unknown_kid":
            prefix, body, mac = cursor.split(":")
            payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
            payload["kid"] = "kid-unknown"
            raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
            forged = f"{prefix}:{base64.urlsafe_b64encode(raw).rstrip(b'=').decode()}:{mac}"
            observed = _validate(ring, salt, forged)
        elif kind == "cross_session":
            observed = _validate(ring, session_salt_for(ring, TOKEN_OTHER), cursor)
        elif kind == "skill_set_changed":
            observed = _validate(ring, salt, cursor, query=_query(skill_ids=(101, 103)))
        elif kind == "filter_changed":
            observed = _validate(
                ring, salt, cursor, query=_query(filters={"remote_status": "remote"}))
        elif kind == "epoch_state":
            observed = _validate(ring, salt, cursor, state=vector["state"])
        elif kind == "dict_retired":
            observed = _validate(ring, salt, cursor, retained=frozenset({12}))
        elif kind == "previous_kid_in_window":
            observed = _validate(ring, salt_prev, cursor_prev, now=NOW + 60)
        elif kind == "previous_kid_after_window":
            observed = _validate(ring, salt_prev, cursor_prev, now=NOW + 3601)
        elif kind == "noncanonical_encoding":
            prefix, body, mac = cursor.split(":")
            observed = _validate(ring, salt, f"{prefix}:{body}+:{mac}")
        elif kind == "mac_bitflip":
            prefix, body, mac = cursor.split(":")
            flipped = ("A" if mac[0] != "A" else "B") + mac[1:]
            observed = _validate(ring, salt, f"{prefix}:{body}:{flipped}")
        else:  # pragma: no cover - vector file is versioned with this runner
            observed = f"unknown_kind:{kind}"
        results.append({"id": vector["id"], "kind": kind,
                        "expected": vector["expect"], "observed": observed,
                        "pass": observed == vector["expect"]})
    return results


def _secret(env_name: str, synthetic: bytes) -> tuple[bytes, bool]:
    raw = os.environ.get(env_name, "").strip()
    if raw:
        return bytes.fromhex(raw), False
    return synthetic, True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    secret_current, synth_c = _secret("JOBINDEX_VECTOR_SECRET_CURRENT", b"C" * 32)
    secret_previous, synth_p = _secret("JOBINDEX_VECTOR_SECRET_PREVIOUS", b"P" * 32)
    results = run_cursor_vectors(secret_current, secret_previous)
    ks = json.loads((HERE / "activation_vectors.json").read_text())["kill_switch_vectors"]
    record = {
        "secret_source": (
            "synthetic (local-scope only, not activation proof)"
            if (synth_c or synth_p) else "environment (production re-run)"),
        "cursor_vectors": results,
        "kill_switch_vectors": [
            {"id": v["id"], "status": "not_run_by_this_runner",
             "runner": "tests/skills/m24res/test_kill_switch_vectors_pg.py"}
            for v in ks],
        "verdict": "PASS" if all(r["pass"] for r in results) else "FAIL",
    }
    text = json.dumps(record, indent=2)
    if args.out:
        Path(args.out).write_text(text)
    print(text)
    return 0 if record["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
