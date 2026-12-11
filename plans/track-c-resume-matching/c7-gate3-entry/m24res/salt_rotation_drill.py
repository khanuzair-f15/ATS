"""Salt + kid rotation drill (M24 residual item 2; DEP-C-21 / F-owned ops).

Simulates a production cursor-secret rotation end to end and records
every step's outcome as JSON. F re-runs this drill at activation with
production secrets (environment variables below); locally it runs
with synthetic secrets and every result is labelled local-scope only
— a synthetic-secret drill is never activation proof.

Drill steps (rotation at T0, previous-kid deadline T0 + window):
  1. Pre-rotation: session cursor minted under kid A validates.
  2. Rotation config check: the dual-verify window must be <= 24 h
     (F-3B-8); a longer window fails the drill before any cursor work.
  3. Dual-verify: the kid-A cursor still validates at T0+1h under
     ring (B current, A previous) with the pre-rotation session salt.
  4. Window expiry: at deadline+1s the kid-A cursor is rejected
     (MATCH_CURSOR_INVALID, restart) — old-kid acceptance ends.
  5. Service salt semantics: the per-session salt derives from the
     *current* bundle (service.session_salt_for), so rotation changes
     every session's salt; a pre-rotation cursor presented through
     the service path restarts (MATCH_CURSOR_SKILL_SET_CHANGED)
     immediately, inside or outside the window. Fail-closed by
     design; clients restart pagination from page 1.
  6. Post-rotation sessions mint kid-B cursors that validate.
  7. Session-token rotation restarts cursors the same way (a new
     token derives a new salt; old cursors fail the fingerprint).

Usage:
  JOBINDEX_DRILL_SECRET_A=<hex> JOBINDEX_DRILL_SECRET_B=<hex> \\
      python salt_rotation_drill.py [--out drill_record.json]
Without the env vars, synthetic secrets are used and the record is
labelled synthetic. Secrets are never written to the record.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

WT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(WT / "src"))

from jobindex.skills.matching.cursor import (  # noqa: E402
    CODE_INVALID,
    CODE_SKILL_SET_CHANGED,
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

MAX_WINDOW_SECONDS = 24 * 3600
SESSION_TOKEN = "drill-session-token-0123456789abcdef"
SESSION_TOKEN_ROTATED = "drill-session-token-rotated-9876543210"


def _query() -> MatchQuery:
    return MatchQuery(
        skill_ids=(101, 102), dict_version=11, weight_epoch=1,
        formula_version=FORMULA_VERSION, filters={})


def _validate(ring: KeyRing, salt: bytes, cursor: str, now: float) -> str:
    try:
        validate_cursor(
            keyring=ring, session_salt=salt, query=_query(), cursor=cursor,
            retained_dict_versions=frozenset({11}),
            epoch_state=lambda dv, we: "current", now=now)
        return "ok"
    except MatchCursorError as exc:
        return exc.code


def run_drill(secret_a: bytes, secret_b: bytes, *, t0: float,
              window_seconds: float = MAX_WINDOW_SECONDS) -> dict:
    """Run the rotation drill; return the step record (no secrets)."""
    steps: list[dict[str, object]] = []

    def record(step: str, expected: str, observed: str) -> None:
        steps.append({"step": step, "expected": expected,
                      "observed": observed, "pass": expected == observed})

    ring_a = KeyRing(current=KeyBundle("kid-a", secret_a))
    salt_a = session_salt_for(ring_a, SESSION_TOKEN)
    position = CursorPosition(
        score=8123, sort_at=datetime(2026, 12, 10, 9, 30, tzinfo=UTC), job_id=4242)
    cursor_a = mint_cursor(keyring=ring_a, session_salt=salt_a,
                           query=_query(), position=position)
    record("pre_rotation_cursor_validates", "ok",
           _validate(ring_a, salt_a, cursor_a, t0))

    # Step 2: provisioning check — window must not exceed 24 h.
    record("dual_verify_window_at_most_24h", "ok",
           "ok" if 0 < window_seconds <= MAX_WINDOW_SECONDS else "window_too_long")
    if window_seconds > MAX_WINDOW_SECONDS:
        return {"t0": t0, "window_seconds": window_seconds, "steps": steps,
                "verdict": "FAIL"}

    deadline = t0 + window_seconds
    ring_b = KeyRing(current=KeyBundle("kid-b", secret_b),
                     previous=KeyBundle("kid-a", secret_a),
                     previous_valid_until=deadline)
    record("dual_verify_inside_window", "ok",
           _validate(ring_b, salt_a, cursor_a, t0 + 3600))
    record("old_kid_rejected_after_window", CODE_INVALID,
           _validate(ring_b, salt_a, cursor_a, deadline + 1))
    record("old_kid_accepted_at_deadline", "ok",
           _validate(ring_b, salt_a, cursor_a, deadline))

    # Step 5: service-path salt derivation restarts pre-rotation cursors.
    salt_b = session_salt_for(ring_b, SESSION_TOKEN)
    record("salt_changes_on_rotation", "changed",
           "changed" if salt_b != salt_a else "unchanged")
    record("service_path_restart_on_rotation", CODE_SKILL_SET_CHANGED,
           _validate(ring_b, salt_b, cursor_a, t0 + 3600))

    cursor_b = mint_cursor(keyring=ring_b, session_salt=salt_b,
                           query=_query(), position=position)
    record("post_rotation_cursor_validates", "ok",
           _validate(ring_b, salt_b, cursor_b, t0 + 3600))

    salt_rotated_token = session_salt_for(ring_b, SESSION_TOKEN_ROTATED)
    record("token_rotation_restarts_cursor", CODE_SKILL_SET_CHANGED,
           _validate(ring_b, salt_rotated_token, cursor_b, t0 + 3600))

    verdict = "PASS" if all(s["pass"] for s in steps) else "FAIL"
    return {"t0": t0, "window_seconds": window_seconds, "steps": steps,
            "verdict": verdict}


def _secret(env_name: str, synthetic: bytes) -> tuple[bytes, bool]:
    raw = os.environ.get(env_name, "").strip()
    if raw:
        return bytes.fromhex(raw), False
    return synthetic, True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument("--window-seconds", type=float, default=MAX_WINDOW_SECONDS)
    args = parser.parse_args()
    secret_a, synth_a = _secret("JOBINDEX_DRILL_SECRET_A", b"A" * 32)
    secret_b, synth_b = _secret("JOBINDEX_DRILL_SECRET_B", b"B" * 32)
    record = run_drill(secret_a, secret_b, t0=1_800_000_000.0,
                       window_seconds=args.window_seconds)
    record["secret_source"] = (
        "synthetic (local-scope only, not activation proof)"
        if (synth_a or synth_b) else "environment (production re-run)")
    text = json.dumps(record, indent=2)
    if args.out:
        Path(args.out).write_text(text)
    print(text)
    return 0 if record["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
