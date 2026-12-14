"""Database backups that obey the same 30-day rule as the live database.

A backup is still storage of API data (Developer Policies III.E.4), so every backup
file gets the same retention pass as the live database each time this runs:
old snapshots, videos, search hits, alerts and API-based reports are deleted, stale
channel details are scrubbed, then the file is VACUUMed so deleted rows don't stay
in free pages. User-entered data (labels, profiles, notes, queries) is kept.

Backups are made with SQLite's online backup API, which gives a consistent copy even
while the dashboard has the database open in WAL mode (a plain file copy can miss
commits that are still in the -wal file).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from ..db import make_engine
from ..migrate import upgrade_to_head
from .collection import enforce_retention

PREFIX = "yti-"


def sqlite_path(url: str) -> Path:
    prefix = "sqlite:///"
    if not url.startswith(prefix) or url[len(prefix):] in ("", ":memory:"):
        raise ValueError("backups need a SQLite database file")
    return Path(url[len(prefix):])


@dataclass
class BackupResult:
    created: str | None = None
    removed_old: list[str] = field(default_factory=list)
    retention: dict[str, dict] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)


def _ro_uri(path: Path) -> str:
    """Read-only SQLite URI for a file. Path.as_uri() percent-encodes characters such as
    '#', '?', '%' and spaces; an unencoded '#' or '?' would make SQLite open (and create)
    a different, empty file and back that up instead."""
    return path.resolve().as_uri() + "?mode=ro"


def _copy(src: Path, dst: Path) -> None:
    s = sqlite3.connect(_ro_uri(src), uri=True)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def apply_retention_to_file(path: Path, retention_days: int) -> dict[str, int]:
    """Bring a backup to the current schema, run the 30-day retention on it, VACUUM it."""
    url = f"sqlite:///{path.as_posix()}"
    upgrade_to_head(url)
    engine = make_engine(url)
    try:
        with Session(engine) as s:
            out = enforce_retention(s, retention_days)
            s.commit()
        with engine.connect() as c:
            c.exec_driver_sql("VACUUM")
            c.exec_driver_sql("PRAGMA journal_mode=DELETE")  # leave a single self-contained file
    finally:
        engine.dispose()
    return out


def backup_database(db_url: str, backup_dir: Path, *, keep: int = 14, retention_days: int = 30,
                    create: bool = True, now: datetime | None = None) -> BackupResult:
    """Make a new backup (if create and the database exists), keep the newest `keep`,
    and apply the retention rule to every remaining backup."""
    result = BackupResult()
    db = sqlite_path(db_url)
    backup_dir.mkdir(parents=True, exist_ok=True)
    if create and db.exists():
        stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")  # local time, like the old PowerShell names
        dst = backup_dir / f"{PREFIX}{stamp}.db"
        _copy(db, dst)
        result.created = dst.name
    files = sorted(backup_dir.glob(f"{PREFIX}*.db"), key=lambda p: p.name, reverse=True)
    for old in files[keep:]:
        try:
            old.unlink()
            result.removed_old.append(old.name)
        except OSError as exc:  # Windows: open in another program, or held by antivirus/indexer
            result.errors[old.name] = (f"could not delete this old backup ({type(exc).__name__}: {exc}); "
                                       "close any program using it and run backup again")
    for f in files[:keep]:
        try:
            result.retention[f.name] = apply_retention_to_file(f, retention_days)
        except Exception as exc:  # one bad file must not stop the others
            result.errors[f.name] = f"{type(exc).__name__}: {exc}"
    return result


def compact_database(engine) -> dict:
    """VACUUM the live SQLite database so rows deleted by the 30-day rule don't stay readable
    in free pages, then truncate the WAL so old page images go too. Waits for other
    connections (busy_timeout); if it can't get the lock it fails and runs again next day."""
    if engine.dialect.name != "sqlite":
        return {"status": "skipped", "note": "not SQLite"}
    with engine.connect() as c:
        c.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        c.exec_driver_sql("VACUUM")
        c.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    return {"status": "succeeded"}
