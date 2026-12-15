"""Database backups.

Two separate operations (owner's rule, 2026-12-15):

1. create_snapshot() makes one new, independent copy of the database. It never opens,
   migrates, cleans, VACUUMs, renames or deletes any other file in the backup folder, and
   it never overwrites an existing file. If the copy can't be made and checked, it raises
   BackupFailed and removes only the half-written new file.
2. prune_backups() is the separate, explicit clean-up: it applies the 30-day API-data rule
   to existing backups (Developer Policies III.E.4: a backup is still storage of API data),
   VACUUMs them and deletes those beyond the newest `keep`. It changes old backup files, so
   it runs only when the owner asks for it (`backup --prune-old --apply`), never as a side
   effect of making a backup. plan_prune() shows what it would do without touching anything.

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


class BackupFailed(RuntimeError):
    """No usable backup was made; whatever was about to write to the database must stop."""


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
        # a WAL source gives a copy marked WAL; make it one self-contained file instead
        d.execute("PRAGMA journal_mode=DELETE")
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


def _unique_target(backup_dir: Path, label: str, now: datetime | None) -> Path:
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")  # local time, like the old PowerShell names
    base = f"{PREFIX}{label + '-' if label else ''}{stamp}"
    dst = backup_dir / f"{base}.db"
    n = 1
    while dst.exists() or Path(str(dst) + "-wal").exists() or Path(str(dst) + "-journal").exists():
        dst = backup_dir / f"{base}-{n}.db"
        n += 1
    return dst


def _verify_copy(dst: Path, src: Path) -> None:
    """The copy opens, passes SQLite's quick_check and holds the same tables and schema
    revision as the source."""
    d = sqlite3.connect(_ro_uri(dst), uri=True)
    s = sqlite3.connect(_ro_uri(src), uri=True)
    try:
        check = d.execute("PRAGMA quick_check").fetchone()
        if not check or check[0] != "ok":
            raise BackupFailed(f"the new backup failed SQLite's integrity check: {check}")
        q = "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        if [r[0] for r in d.execute(q)] != [r[0] for r in s.execute(q)]:
            raise BackupFailed("the new backup doesn't hold the same tables as the database")

        def rev(c):
            try:
                return [r[0] for r in c.execute("SELECT version_num FROM alembic_version")]
            except sqlite3.DatabaseError:
                return None
        if rev(d) != rev(s):
            raise BackupFailed("the new backup's schema revision differs from the database's")
    finally:
        d.close()
        s.close()


def create_snapshot(db_url: str, backup_dir: Path, *, label: str = "", now: datetime | None = None) -> Path:
    """Make one new, independent backup and return its path. Touches no other backup file.
    Raises BackupFailed if the database file is missing or the copy can't be made and checked."""
    db = sqlite_path(db_url)
    if not db.exists():
        raise BackupFailed(f"there is no database file at {db} to back up")
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
        dst = _unique_target(backup_dir, label, now)
        dst.open("xb").close()  # claim the name; never overwrite a file that already exists
    except OSError as exc:
        raise BackupFailed(f"could not create a backup file in {backup_dir} ({type(exc).__name__}: {exc})") from exc
    try:
        _copy(db, dst)
        _verify_copy(dst, db)
    except Exception as exc:
        for leftover in (dst, Path(str(dst) + "-journal"), Path(str(dst) + "-wal"), Path(str(dst) + "-shm")):
            try:
                leftover.unlink()  # only the file this call created
            except OSError:
                pass
        if isinstance(exc, BackupFailed):
            raise
        raise BackupFailed(f"the backup copy failed ({type(exc).__name__}: {exc})") from exc
    return dst


def _backup_files(backup_dir: Path) -> list[Path]:
    return sorted(backup_dir.glob(f"{PREFIX}*.db"), key=lambda p: p.stat().st_mtime, reverse=True) \
        if backup_dir.exists() else []


@dataclass
class PrunePlan:
    delete: list[str] = field(default_factory=list)  # beyond the newest `keep`
    clean: list[str] = field(default_factory=list)   # the 30-day rule would be applied (file is rewritten)


def plan_prune(backup_dir: Path, *, keep: int = 14) -> PrunePlan:
    """What prune_backups would do. Reads file names only; opens no backup."""
    files = _backup_files(backup_dir)
    return PrunePlan(delete=[f.name for f in files[keep:]], clean=[f.name for f in files[:keep]])


def prune_backups(backup_dir: Path, *, keep: int = 14, retention_days: int = 30) -> BackupResult:
    """Explicit clean-up of EXISTING backups (changes and deletes old backup files): delete
    all but the newest `keep`, then bring each kept one to the current schema, apply the
    30-day rule and VACUUM it. Run only on the owner's say-so."""
    result = BackupResult()
    files = _backup_files(backup_dir)
    for old in files[keep:]:
        try:
            old.unlink()
            result.removed_old.append(old.name)
        except OSError as exc:  # Windows: open in another program, or held by antivirus/indexer
            result.errors[old.name] = (f"could not delete this old backup ({type(exc).__name__}: {exc}); "
                                       "close any program using it and run it again")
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
