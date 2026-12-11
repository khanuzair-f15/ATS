#!/usr/bin/env python3
"""Self-check for push_delta pure functions. Run: python3 test_push_delta.py"""
import push_delta as pd

def main():
    head = {"a.py": "1" * 40, "b.py": "2" * 40, "c.py": "3" * 40,
            pd.MANIFEST_PATH: "4" * 40, ".muse-github-snapshot-sync.json": "5" * 40}
    remote = {"a.py": "1" * 40, "b.py": "9" * 40, "gone.py": "8" * 40}
    d = pd.compute_delta(head, remote, pd.DEFAULT_EXCLUSIONS)
    assert d["added"] == ["c.py"], d
    assert d["changed"] == ["b.py"], d
    assert d["deleted"] == ["gone.py"], d
    assert d["identical_count"] == 1, d
    assert d["payload"] == ["b.py", "c.py"], d  # manifest + sync json excluded

    # Fixtures assembled dynamically so the payload scan does not
    # flag this self-check file itself (final assembly triage).
    assert pd.PATTERNS["aws_access_key"].search(b"AKIA" + b"IOSFODNN7EXAMPLE")
    assert pd.PATTERNS["postgres_dsn_password"].search(b"postgresql://" + b"u:p@host/db")
    assert not pd.PATTERNS["aws_access_key"].search(b"JOBINDEX_MATCH_CURSOR_SECRET")
    assert pd.SUSPICIOUS_NAME.search("config/.env")
    assert not pd.SUSPICIOUS_NAME.search("src/jobindex/skills/sizing.py")
    print("test_push_delta: OK")

if __name__ == "__main__":
    main()
