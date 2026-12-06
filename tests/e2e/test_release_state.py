import sqlite3
import subprocess
import sys


def test_upgrade_carries_wal_and_credentials_into_separate_release(tmp_path):
    prior = tmp_path / "prior release" / "state"
    candidate = tmp_path / "next release" / "state"
    for path in (prior, candidate):
        path.mkdir(parents=True)
    token = b"previous-test-credential-is-long-enough\n"
    (prior / "mcp-token").write_bytes(token)
    (candidate / "mcp-token").write_bytes(b"candidate-test-credential-is-long-enough\n")
    history = b'{"study_case":"Independent example"}\n'
    (prior / "context-history.jsonl").write_bytes(history)

    name = "powerfactory-agent.sqlite3"
    conn = sqlite3.connect(prior / name)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute("CREATE TABLE runs (id TEXT)")
        conn.execute("INSERT INTO runs VALUES ('old-run')")
        conn.commit()
        assert (prior / (name + "-wal")).stat().st_size > 32

        args = [sys.executable, "-m", "powerfactory_agent.mcp.install_state", str(prior), str(candidate)]
        result = subprocess.run(args, check=True, capture_output=True, timeout=10)
        assert token.strip() not in result.stdout + result.stderr
        assert (candidate / "mcp-token").read_bytes() == token
        assert not (candidate / "context-history.jsonl").exists()
        assert (prior / "context-history.jsonl").read_bytes() == history
        cloned = sqlite3.connect(candidate / name)
        try:
            assert cloned.execute("SELECT id FROM runs").fetchall() == [("old-run",)]
            cloned.execute("INSERT INTO runs VALUES ('new-run')")
            cloned.commit()
        finally:
            cloned.close()
        assert conn.execute("SELECT id FROM runs").fetchall() == [("old-run",)]
        assert (prior / "mcp-token").read_bytes() == token
        # Reusing an already-populated promotion target must fail closed.
        result = subprocess.run(args, capture_output=True, timeout=10)
        assert result.returncode != 0
        assert token.strip() not in result.stdout + result.stderr
    finally:
        conn.close()
