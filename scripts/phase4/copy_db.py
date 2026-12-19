"""Copy the owner's database to an isolated Phase 4 development copy, reading the original only.

    python scripts/phase4/copy_db.py SOURCE.db DEST.db [--replace]

Opens SOURCE read-only (SQLite URI mode=ro) and uses SQLite's online backup, so a running dashboard on port 8000 can
keep using it. Refuses to overwrite DEST unless --replace is given, and refuses when DEST is SOURCE. Prints the
integrity check and row counts of both, so you can see the original was not changed.
"""
from __future__ import annotations

import argparse
import hashlib
import sqlite3
import sys
from pathlib import Path

TABLES = ("channels", "videos", "discovery_queries", "opportunities", "alerts", "keyword_lists")


def counts(con: sqlite3.Connection) -> dict:
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES if t in have}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("dest")
    ap.add_argument("--replace", action="store_true")
    a = ap.parse_args()
    src, dst = Path(a.source).resolve(), Path(a.dest).resolve()
    if not src.is_file():
        print(f"FAIL: source database not found: {src}")
        return 2
    if src == dst:
        print("FAIL: the copy must not be the original database")
        return 2
    if dst.exists() and not a.replace:
        print(f"OK: the development copy already exists, kept as it is: {dst} (use -FreshCopy to replace it)")
        return 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    before = sha(src)
    s = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
    if dst.exists():
        dst.unlink()
    d = sqlite3.connect(dst)
    s.backup(d)
    ok = d.execute("PRAGMA integrity_check").fetchone()[0]
    c_src, c_dst = counts(s), counts(d)
    s.close()
    d.close()
    after = sha(src)
    print(f"source: {src} (sha256 {before} before, {after} after: {'unchanged' if before == after else 'CHANGED by another program'})")
    print(f"copy:   {dst} integrity {ok}")
    for t in TABLES:
        if t in c_src:
            print(f"  {t:18} original {c_src[t]:>7}  copy {c_dst.get(t, 0):>7}")
    return 0 if ok == "ok" and c_src == c_dst else 1


if __name__ == "__main__":
    sys.exit(main())
