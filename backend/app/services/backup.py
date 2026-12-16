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
3. auto_prune_backups() (Phase A, owner's decision 2026-12-16): the daily run applies the
   30-day rule to existing backups automatically, one verified temporary copy at a time
   (safe_prune_file). It never deletes a backup file and never touches the live database.
   YTI_AUTO_PRUNE_BACKUPS=false turns it off.

Backups are made with SQLite's online backup API, which gives a consistent copy even
while the dashboard has the database open in WAL mode (a plain file copy can miss
commits that are still in the -wal file).
"""
from __future__ import annotations

import os
import sqlite3
import time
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


# ---- automatic, verified clean-up of existing backups (Phase A, owner's decision D1) -------
# The owner chose (2026-12-16) to have the daily run remove expired YouTube API data from backups
# automatically. Each file is handled on a temporary copy; the original is replaced only when the
# copy passes SQLite's integrity check and still holds every row of the owner's own data. Old
# backup files are never deleted here (deleting beyond the newest 14 stays the manual
# `backup --prune-old --apply`).

# Tables that hold the owner's own data (typed in, or our own records about channels): their row
# counts must not change when the 30-day rule is applied to a backup.
USER_TABLES = ("niches", "channel_profiles", "channel_relationships", "discovery_queries", "research_topics",
               "topic_queries", "topic_evidence", "research_notes", "research_groups", "channel_group_links",
               "channel_labels", "channel_review_events", "discovery_events", "app_settings", "channels")
# Owner-set columns of channels (ownership, classification, labels): must be identical afterwards.
CHANNEL_USER_COLUMNS = ("youtube_channel_id", "is_owned", "classification", "tracking_status", "niche_label",
                        "category_label", "target_markets", "source_url", "candidate_niche", "candidate_subniche")
STATUS_FILE = "auto-prune-status.json"
TMP_SUFFIX = ".prune-tmp"


class SafePruneError(RuntimeError):
    """The copy failed a check; the original backup was left exactly as it was."""


def _row_key(row: tuple) -> tuple:
    return tuple((v is None, str(v)) for v in row)


def user_data_fingerprint(path: Path) -> dict:
    """Row counts of the user-data tables present in a SQLite file, plus the owner-set columns of
    every channel (sorted). Read only."""
    c = sqlite3.connect(_ro_uri(path), uri=True)
    try:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        counts = {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in USER_TABLES if t in tables}
        channels = None
        if "channels" in tables:
            have = {r[1] for r in c.execute('PRAGMA table_info("channels")')}
            cols = [col for col in CHANNEL_USER_COLUMNS if col in have]
            channels = sorted((tuple(r) for r in c.execute(
                "SELECT " + ", ".join(f'"{col}"' for col in cols) + ' FROM "channels"')), key=_row_key)
            channels = {"columns": cols, "rows": channels}
        return {"counts": counts, "channels": channels}
    finally:
        c.close()


def _integrity(path: Path) -> None:
    c = sqlite3.connect(_ro_uri(path), uri=True)
    try:
        res = c.execute("PRAGMA integrity_check").fetchall()
    finally:
        c.close()
    if [r[0] for r in res] != ["ok"]:
        raise SafePruneError(f"integrity check failed on the cleaned copy: {res[:3]}")


def _replace_retry(src: Path, dst: Path, attempts: int = 10, delay: float = 0.2) -> None:
    """os.replace, retried briefly on PermissionError: on Windows the antivirus or the search indexer
    can hold a just-written file for a moment (WinError 32). Every connection here is already closed."""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


def _remove_quietly(path: Path) -> None:
    for p in (path, Path(str(path) + "-journal"), Path(str(path) + "-wal"), Path(str(path) + "-shm")):
        try:
            p.unlink()
        except OSError:
            pass


def safe_prune_file(path: Path, retention_days: int = 30, *, live_db: Path | None = None) -> dict:
    """Apply the 30-day rule to ONE backup file, safely:
    copy -> (bring the copy to the current schema) -> apply the rule + VACUUM on the copy ->
    PRAGMA integrity_check -> user-data rows and owner-set channel columns unchanged by the clean-up,
    and none lost compared with the original -> os.replace onto the original (keeping its timestamp).
    Any failure leaves the original untouched and raises SafePruneError. Returns what was removed.
    A file that needed no change is not rewritten."""
    path = Path(path)
    if live_db is not None and path.resolve() == Path(live_db).resolve():
        raise SafePruneError("this is the live database, not a backup; it is never touched here")
    for side in ("-wal", "-journal"):
        if Path(str(path) + side).exists():
            raise SafePruneError(f"{path.name}{side} exists next to it: the backup is open in another program or "
                                 "was not closed cleanly, so it was left as it was")
    tmp = path.with_name(path.name + TMP_SUFFIX)
    _remove_quietly(tmp)
    try:
        st = path.stat()
        _copy(path, tmp)
        original = user_data_fingerprint(tmp)
        before_rev = _revision(tmp)
        upgrade_to_head(f"sqlite:///{tmp.as_posix()}")
        migrated = user_data_fingerprint(tmp)
        removed = apply_retention_to_file(tmp, retention_days)
        _integrity(tmp)
        after = user_data_fingerprint(tmp)
        if after != migrated:
            changed = sorted(t for t in set(after["counts"]) | set(migrated["counts"])
                             if after["counts"].get(t) != migrated["counts"].get(t))
            raise SafePruneError("the clean-up would have changed your own data "
                                 f"({', '.join(changed) or 'channel ownership/labels'}); nothing was replaced")
        lost = [t for t, n in original["counts"].items() if after["counts"].get(t, 0) < n]
        if lost:
            raise SafePruneError(f"rows of {', '.join(lost)} would be missing after the clean-up; nothing was replaced")
        if original["channels"] and after["channels"]:
            keep = set(original["channels"]["columns"]) & set(after["channels"]["columns"])
            def proj(fp):
                idx = [fp["columns"].index(cn) for cn in sorted(keep)]
                return sorted((tuple(r[i] for i in idx) for r in fp["rows"]), key=_row_key)
            if proj(original["channels"]) != proj(after["channels"]):
                raise SafePruneError("channel ownership or labels would differ after the clean-up; nothing was replaced")
        if not any(removed.values()) and _revision(tmp) == before_rev:
            _remove_quietly(tmp)
            return {"rewritten": False, **removed}
        os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))  # keep the backup's own date (ordering, doctor)
        _replace_retry(tmp, path)
        return {"rewritten": True, **removed}
    except SafePruneError:
        _remove_quietly(tmp)
        raise
    except Exception as exc:
        _remove_quietly(tmp)
        raise SafePruneError(f"{type(exc).__name__}: {exc}") from exc


def _revision(path: Path):
    c = sqlite3.connect(_ro_uri(path), uri=True)
    try:
        return [r[0] for r in c.execute("SELECT version_num FROM alembic_version")]
    except sqlite3.DatabaseError:
        return None
    finally:
        c.close()


@dataclass
class AutoPruneResult:
    cleaned: dict[str, dict] = field(default_factory=dict)
    unchanged: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)


def auto_prune_backups(backup_dir: Path, *, retention_days: int = 30, live_db: Path | None = None,
                       now: datetime | None = None) -> AutoPruneResult:
    """Run safe_prune_file on every backup in the folder; one failure never stops the others.
    Writes auto-prune-status.json in the folder (read by `doctor`). Deletes no backup."""
    import json
    import logging
    log = logging.getLogger(__name__)
    result = AutoPruneResult()
    backup_dir = Path(backup_dir)
    for f in _backup_files(backup_dir):
        try:
            r = safe_prune_file(f, retention_days, live_db=live_db)
        except SafePruneError as exc:
            result.failed[f.name] = str(exc)
            log.warning("backup clean-up failed; the backup was left as it was",
                        extra={"data": {"file": f.name, "error": str(exc)}})
            continue
        if r.pop("rewritten"):
            result.cleaned[f.name] = r
        else:
            result.unchanged.append(f.name)
    if backup_dir.is_dir():
        status = {"ran_at": (now or datetime.now().astimezone()).isoformat(timespec="seconds"),
                  "retention_days": retention_days, "cleaned": sorted(result.cleaned),
                  "unchanged": sorted(result.unchanged), "failed": result.failed}
        tmp = backup_dir / (STATUS_FILE + ".tmp")
        try:
            tmp.write_text(json.dumps(status, indent=2), encoding="utf-8")
            os.replace(tmp, backup_dir / STATUS_FILE)
        except OSError as exc:
            log.warning("could not write %s: %s", STATUS_FILE, exc)
    return result


def read_auto_prune_status(backup_dir: Path) -> dict | None:
    import json
    try:
        return json.loads((Path(backup_dir) / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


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
