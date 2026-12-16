"""Read-only report: the legacy niches (firearms, survival, ...) and what still points at them.

It never opens your database with SQLite. Even a SQLite read-only connection (mode=ro)
can create an empty -wal file and a -shm file beside the database, and it rewrites an
existing -shm file. immutable=1 avoids that but skips data still in the -wal file.

So this script:
1. Reads the database file and its -wal file (if any) as plain bytes into a temporary
   folder outside the database's folder. It never writes, renames or deletes anything
   beside your database, and it never touches -shm (SQLite rebuilds that from the WAL).
2. Copies twice and compares SHA-256 hashes, so a copy taken while the app was writing
   is rejected instead of being read half-finished. It refuses to run if a rollback
   -journal file exists (an unfinished write).
3. Opens only the temporary copy, where SQLite replays every committed WAL transaction.
   That connection has PRAGMA query_only=ON and an authorizer that allows nothing but
   reading (no INSERT, UPDATE, DELETE, schema change, PRAGMA, ATTACH or transaction).
4. Hashes your original files again at the end and says whether they are unchanged.
   The temporary folder is deleted afterwards.

Close the dashboard and stop any running collection before you run it.
Usage (Windows):  .venv\\Scripts\\python scripts\\check_legacy_niches.py [path\\to\\yti.db]
Default path: data\\yti.db
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

NAMES = ("firearms", "survival", "bushcraft", "firearms-survival", "tech", "technology")
SIDECARS = ("-wal", "-shm", "-journal")
_ALLOWED = {sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION}
_CHUNK = 1 << 20


class SnapshotError(RuntimeError):
    pass


def _sha256(path: Path) -> str | None:
    """Hash a file by reading it as bytes; None if it doesn't exist."""
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def _fingerprint(db: Path) -> dict[str, str | None]:
    return {s: _sha256(Path(str(db) + s)) for s in ("",) + SIDECARS}


def _copy(src: Path, dst: Path) -> str:
    h = hashlib.sha256()
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        for chunk in iter(lambda: fin.read(_CHUNK), b""):
            h.update(chunk)
            fout.write(chunk)
    return h.hexdigest()


def take_snapshot(db: Path, dest_dir: Path, attempts: int = 3) -> Path:
    """Copy db and its -wal into dest_dir, only when two reads in a row agree."""
    db = db.resolve()
    if dest_dir.resolve() == db.parent:
        raise SnapshotError("The temporary folder must not be the database's own folder.")
    journal = Path(str(db) + "-journal")
    if journal.is_file() and journal.stat().st_size > 0:
        raise SnapshotError(f"{journal.name} exists, so a write was left unfinished. "
                            "Start and close the app once, then run this check again.")
    wal = Path(str(db) + "-wal")
    copy = dest_dir / "snapshot.db"
    for _ in range(attempts):
        for stale in (copy, Path(str(copy) + "-wal"), Path(str(copy) + "-shm")):
            stale.unlink(missing_ok=True)
        before = _fingerprint(db)
        got = {"": _copy(db, copy)}
        got["-wal"] = _copy(wal, Path(str(copy) + "-wal")) if wal.is_file() else None
        after = _fingerprint(db)
        if before == after and got[""] == after[""] and got["-wal"] == after["-wal"]:
            return copy
    raise SnapshotError("The database kept changing while it was being copied. "
                        "Close the dashboard and stop collection, then run this check again.")


def _authorizer(denied: list):
    def check(action, *_):
        if action in _ALLOWED:
            return sqlite3.SQLITE_OK
        denied.append(action)
        return sqlite3.SQLITE_DENY
    return check


def open_snapshot(copy: Path, denied: list) -> sqlite3.Connection:
    con = sqlite3.connect(copy)
    con.execute("PRAGMA query_only=ON")
    con.set_authorizer(_authorizer(denied))
    return con


def collect(con: sqlite3.Connection) -> list[str]:
    groups = dict(con.execute("SELECT id, slug FROM research_groups"))
    rows = con.execute(
        f"SELECT id, name, group_id FROM niches WHERE lower(name) IN ({','.join('?' * len(NAMES))}) ORDER BY name",
        NAMES).fetchall()
    if not rows:
        return ["None of these niches exist: " + ", ".join(NAMES)]
    lines = []
    for nid, name, gid in rows:
        q = con.execute("SELECT count(*), sum(group_id IS NULL) FROM discovery_queries WHERE niche_id=?",
                        (nid,)).fetchone()
        t = con.execute("SELECT count(*), sum(group_id IS NULL) FROM research_topics WHERE niche_id=?",
                        (nid,)).fetchone()
        ch = con.execute("SELECT count(*) FROM channels WHERE lower(niche_label)=lower(?)", (name,)).fetchone()[0]
        lines.append(f"niche {name!r} (id {nid}): group={groups.get(gid, 'global (none)')}; "
                     f"searches={q[0]} (no group: {q[1] or 0}); topics={t[0]} (no group: {t[1] or 0}); "
                     f"channels with this niche label={ch}")
    return lines


def report(db: Path) -> int:
    if not db.is_file():
        print(f"No database file at {db}")
        return 1
    start = _fingerprint(db)
    denied: list = []
    try:
        with tempfile.TemporaryDirectory(prefix="yti-legacy-check-") as tmp:
            copy = take_snapshot(db, Path(tmp))
            con = open_snapshot(copy, denied)
            try:
                lines = collect(con)
            finally:
                con.close()
    except SnapshotError as e:
        print("Check not run:", e)
        return 2
    for line in lines:
        print(line)
    if denied:
        print(f"Warning: {len(denied)} non-read operations were attempted on the copy and blocked.")
    unchanged = _fingerprint(db) == start
    print("Read from a temporary copy. Original database and its -wal/-shm files unchanged: "
          + ("yes" if unchanged else "NO (something else changed them during the check)"))
    return 0 if unchanged and not denied else 3


if __name__ == "__main__":
    sys.exit(report(Path(sys.argv[1] if len(sys.argv) > 1 else os.path.join("data", "yti.db"))))
