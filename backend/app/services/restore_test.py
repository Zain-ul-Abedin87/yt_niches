"""`restore-test`: prove a backup can be restored, without restoring anything.

Non-destructive by design:
- the backup is only read: its bytes are copied into a new temporary folder and every check
  runs on that copy; a SHA-256 of the backup taken before and after shows it is unchanged;
- the live database is opened strictly read-only (SQLite URI mode=ro), only to count rows,
  and is skipped when the file does not exist (mode=ro never creates a file);
- nothing is migrated, VACUUMed, renamed or deleted, and the temporary copy is removed at the end.

Checks: PRAGMA integrity_check on the copy, its Alembic revision against the code's head, and the
row count of every table in the copy next to the live database's. Counts that differ are normal
(the live database has moved on since the backup); they are listed, not treated as failures.
"""
from __future__ import annotations

import hashlib
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

PREFIX = "yti-"  # same file prefix as services.backup


@dataclass
class RestoreCheck:
    name: str
    status: str  # PASS | WARN | FAIL | SKIP
    detail: str


@dataclass
class RestoreReport:
    backup: Path | None
    checks: list[RestoreCheck] = field(default_factory=list)
    counts: list[tuple[str, int | None, int | None]] = field(default_factory=list)  # table, backup, live

    @property
    def passed(self) -> bool:
        return bool(self.checks) and not any(c.status == "FAIL" for c in self.checks)


def newest_backup(backup_dir: Path) -> Path | None:
    files = [p for p in backup_dir.glob(f"{PREFIX}*.db") if p.is_file()] if backup_dir.is_dir() else []
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _ro(path: Path) -> sqlite3.Connection:
    # as_uri() percent-encodes '#', '?' and spaces, so the right file is opened; mode=ro never creates one
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)


def _tables(con: sqlite3.Connection) -> list[str]:
    return [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                      "AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _counts(con: sqlite3.Connection, tables: list[str]) -> dict[str, int]:
    return {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}


def _known_revisions(repo: Path) -> tuple[str | None, set[str]]:
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        cfg = Config(str(repo / "alembic.ini"))
        cfg.set_main_option("script_location", str(repo / "database" / "migrations"))
        sd = ScriptDirectory.from_config(cfg)
        return sd.get_current_head(), {r.revision for r in sd.walk_revisions()}
    except Exception:
        return None, set()


def run_restore_test(backup: Path | None, live_db: Path | None, repo: Path, *,
                     backup_dir: Path | None = None) -> RestoreReport:
    """backup: a file, or None for the newest yti-*.db in backup_dir. live_db: the database in use
    (None or missing: the comparison is skipped)."""
    if backup is None:
        backup = newest_backup(backup_dir) if backup_dir else None
        if backup is None:
            return RestoreReport(None, [RestoreCheck("Backup file", "FAIL",
                                                     f"no {PREFIX}*.db backup found in {backup_dir}")])
    rep = RestoreReport(backup)
    if not backup.is_file():
        rep.checks.append(RestoreCheck("Backup file", "FAIL", f"{backup} does not exist"))
        return rep
    if live_db is not None and live_db.exists() and backup.resolve() == live_db.resolve():
        rep.checks.append(RestoreCheck("Backup file", "FAIL", "that is the live database, not a backup"))
        return rep
    before = _sha256(backup)
    rep.checks.append(RestoreCheck("Backup file", "PASS", f"{backup} ({backup.stat().st_size / 1048576:.1f} MB)"))

    tmp = Path(tempfile.mkdtemp(prefix="yti-restore-test-"))
    try:
        copy = tmp / "restored.db"
        shutil.copyfile(backup, copy)  # reads the backup; every check below runs on the copy
        con = sqlite3.connect(copy)
        try:
            try:
                res = [r[0] for r in con.execute("PRAGMA integrity_check")]
            except sqlite3.DatabaseError as exc:
                rep.checks.append(RestoreCheck("Integrity", "FAIL", f"not a readable SQLite database: {exc}"))
                return rep
            ok = res == ["ok"]
            rep.checks.append(RestoreCheck("Integrity", "PASS" if ok else "FAIL",
                                           "PRAGMA integrity_check: ok" if ok else
                                           "PRAGMA integrity_check: " + "; ".join(res[:5])))
            tables = _tables(con)
            if not tables:
                rep.checks.append(RestoreCheck("Tables", "FAIL", "the backup holds no tables"))
                return rep
            head, known = _known_revisions(repo)
            try:
                row = con.execute("SELECT version_num FROM alembic_version").fetchone()
                rev = row[0] if row else None
            except sqlite3.Error:
                rev = None
            if rev is None:
                rep.checks.append(RestoreCheck("Migration revision", "FAIL", "no Alembic revision in the backup"))
            elif head is None:
                rep.checks.append(RestoreCheck("Migration revision", "WARN",
                                               f"backup at {rev}; the code's head could not be read"))
            elif rev == head:
                rep.checks.append(RestoreCheck("Migration revision", "PASS", f"{rev} (equals the code's head)"))
            elif rev in known:
                rep.checks.append(RestoreCheck("Migration revision", "WARN",
                                               f"backup at {rev}, code head is {head}: after a restore the app "
                                               "would migrate it (with its own backup first)"))
            else:
                rep.checks.append(RestoreCheck("Migration revision", "FAIL",
                                               f"backup at {rev}, which this code does not know (head {head}); "
                                               "it comes from a newer or different version of the app"))
            b_counts = _counts(con, tables)
        finally:
            con.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    live_counts: dict[str, int] | None = None
    if live_db is None or not live_db.exists():
        rep.checks.append(RestoreCheck("Live database comparison", "SKIP",
                                       "no live database file found, so nothing to compare"))
    else:
        try:
            lcon = _ro(live_db)
            try:
                live_counts = _counts(lcon, _tables(lcon))
            finally:
                lcon.close()
        except sqlite3.Error as exc:
            rep.checks.append(RestoreCheck("Live database comparison", "WARN",
                                           f"could not read the live database read-only: {exc}"))
    names = sorted(set(b_counts) | set(live_counts or {}))
    rep.counts = [(t, b_counts.get(t), (live_counts or {}).get(t) if live_counts is not None else None)
                  for t in names]
    if live_counts is not None:
        missing = [t for t in live_counts if t not in b_counts]
        diff = [t for t in names if t in b_counts and t in live_counts and b_counts[t] != live_counts[t]]
        if missing:
            rep.checks.append(RestoreCheck("Live database comparison", "WARN",
                                           f"{len(missing)} table(s) in the live database are not in the backup: "
                                           + ", ".join(missing[:10])))
        else:
            rep.checks.append(RestoreCheck("Live database comparison", "PASS",
                                           f"every live table is in the backup; {len(diff)} table(s) have other "
                                           "row counts (normal: the live database changed since the backup)"))
    after = _sha256(backup)
    rep.checks.append(RestoreCheck("Backup unchanged", "PASS" if after == before else "FAIL",
                                   "SHA-256 identical before and after the test" if after == before else
                                   "the backup file changed while the test ran"))
    return rep


def format_report(rep: RestoreReport) -> list[str]:
    lines = [f"Restore test of {rep.backup or '(no backup)'}", "Nothing was restored; the live database "
             "and the backup were only read.", ""]
    for c in rep.checks:
        lines.append(f"{c.status:<4}  {c.name}: {c.detail}")
    if rep.counts:
        lines += ["", f"{'table':<32} {'backup':>10} {'live':>10}"]
        for t, b, l in rep.counts:
            lines.append(f"{t:<32} {'-' if b is None else b:>10} {'-' if l is None else l:>10}")
    lines += ["", "RESULT: PASS - this backup can be restored." if rep.passed else
              "RESULT: FAIL - do not rely on this backup; see the FAIL lines above."]
    return lines
