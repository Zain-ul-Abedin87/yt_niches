"""Bring the database to the latest Alembic revision.

safe_upgrade_to_head() is what the app, the CLI and the MCP server call at startup. When a
database file that already holds data is behind the latest revision, it first makes an
independent backup (create_snapshot, labelled before-migration-<old revision>) and only then
migrates. If that backup can't be made, nothing is migrated and MigrationBlocked is raised.
A new or empty database needs no backup. A database already at the latest revision is not
touched at all.

A database that already holds data is migrated only when the owner allows it: by running
`init-db --apply`, or by setting YTI_AUTO_MIGRATE=true. Otherwise MigrationBlocked is raised and
nothing is changed, so starting the dashboard after a pull can never migrate it unasked.
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from .config import REPO_ROOT

DEFAULT_BACKUP_DIR = REPO_ROOT / "database" / "backups"


def default_backup_dir() -> Path:
    """database/backups, or YTI_BACKUP_DIR when set (tests use it to keep the repo clean)."""
    return Path(os.environ.get("YTI_BACKUP_DIR") or DEFAULT_BACKUP_DIR)


class MigrationBlocked(RuntimeError):
    """The database needs a migration but no backup could be made, so it was left as it is."""


@dataclass
class UpgradeResult:
    from_revision: str | None = None
    to_revision: str | None = None
    migrated: bool = False
    backup: Path | None = None  # the before-migration backup, when one was made


def _config(url: str | None = None) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    if url:
        cfg.attributes["url"] = url
    cfg.set_main_option("script_location", str(REPO_ROOT / "database" / "migrations"))
    cfg.attributes["skip_logging_config"] = True
    return cfg


def upgrade_to_head(url: str | None = None) -> None:
    """url: another database to upgrade (e.g. a backup file); default is the app database.
    No backup: use safe_upgrade_to_head for the owner's database."""
    command.upgrade(_config(url), "head")


def head_revision() -> str:
    return ScriptDirectory.from_config(_config()).get_current_head()


def _sqlite_file(url: str) -> Path | None:
    prefix = "sqlite:///"
    if not url.startswith(prefix) or url[len(prefix):] in ("", ":memory:"):
        return None
    return Path(url[len(prefix):])


def database_state(url: str) -> tuple[bool, str | None]:
    """(holds tables?, current revision) of a SQLite database file, read-only. A missing file
    reads as (False, None) and is not created."""
    path = _sqlite_file(url)
    if path is None or not path.exists() or path.stat().st_size == 0:
        return False, None
    from .services.backup import _ro_uri
    c = sqlite3.connect(_ro_uri(path), uri=True)
    try:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        rev = None
        if "alembic_version" in tables:
            row = c.execute("SELECT version_num FROM alembic_version").fetchone()
            rev = row[0] if row else None
        return bool(tables - {"alembic_version"}), rev
    finally:
        c.close()


def safe_upgrade_to_head(url: str | None = None, backup_dir: Path | None = None, *,
                         allow_migration: bool | None = None) -> UpgradeResult:
    """allow_migration: True for the owner's explicit `init-db --apply`; None means YTI_AUTO_MIGRATE
    (off by default). A new or empty database is always set up, since it holds nothing of the owner's."""
    from .config import get_settings
    settings = get_settings()
    real_url = url or settings.resolved_database_url()
    head = head_revision()
    res = UpgradeResult(to_revision=head)
    if _sqlite_file(real_url) is None:  # in-memory or non-SQLite (tests): nothing to back up
        upgrade_to_head(url)
        return res
    has_data, rev = database_state(real_url)
    res.from_revision = rev
    if rev == head:
        return res  # already current: not opened for writing at all
    if has_data:
        allowed = settings.auto_migrate if allow_migration is None else allow_migration
        if not allowed:
            raise MigrationBlocked(
                f"The database is at revision {rev or 'none'} and this code needs {head}. Nothing was changed. "
                f"Migrating is your decision: run `python -m backend.app.cli init-db --apply` (a backup is made "
                f"first), or set YTI_AUTO_MIGRATE=true in .env to let startup do it.")
        from .services.backup import BackupFailed, create_snapshot
        try:
            res.backup = create_snapshot(real_url, Path(backup_dir or default_backup_dir()),
                                         label=f"before-migration-{rev or 'none'}")
        except BackupFailed as exc:
            raise MigrationBlocked(
                f"The database needs a migration ({rev or 'no revision'} -> {head}), but the backup that must come "
                f"first could not be made: {exc}. Nothing was changed.") from exc
    upgrade_to_head(url)
    res.migrated = True
    return res
