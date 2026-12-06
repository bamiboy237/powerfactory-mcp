"""Carry forward private MCP state into a candidate release after the old server stops."""

import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import stat


def _require_plain(path: Path) -> None:
    info = path.lstat()
    if path.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("release state must not follow links or junctions")


def copy_release_state(previous: Path, candidate: Path) -> None:
    for path in (previous.parent, previous, candidate.parent, candidate):
        _require_plain(path)
    if previous.resolve() == candidate.resolve():
        raise ValueError("candidate state must be separate from active state")
    token_source = previous / "mcp-token"
    token_target = candidate / "mcp-token"
    _require_plain(token_source)
    _require_plain(token_target)
    token = token_source.read_bytes().strip()
    if not re.fullmatch(rb"[A-Za-z0-9_-]{32,128}", token):
        raise ValueError("active install has an invalid token")

    db_name = "powerfactory-agent.sqlite3"
    source_db, target_db = previous / db_name, candidate / db_name
    history = previous / "context-history.jsonl"
    target_history = candidate / history.name
    if any(path.exists() or path.is_symlink() for path in (target_db, target_history)):
        raise ValueError("candidate state must not already contain model data")
    if source_db.exists() or source_db.is_symlink():
        for component in (source_db, previous / (db_name + "-wal"), previous / (db_name + "-shm")):
            if component.exists() or component.is_symlink():
                _require_plain(component)
        uri = source_db.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as reader, closing(sqlite3.connect(target_db)) as writer:
            if reader.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("active database failed its integrity check")
            reader.backup(writer)
    if history.exists() or history.is_symlink():
        _require_plain(history)
        target_history.write_bytes(history.read_bytes())
    # Replace contents, not the ACL-protected staged token file.
    token_target.write_bytes(token + b"\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    copy_release_state(args.previous, args.candidate)


if __name__ == "__main__":
    main()
