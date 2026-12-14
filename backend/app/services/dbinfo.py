"""Which database file is this, and what is in it?

Answers the questions behind "my export came back with zero records": which file did the
command open, where did that path come from (.env, an environment variable or the
default), did the file exist before the command ran, which migration is it on, how many
rows each table holds, and which other database files sit in the repo that might be the
one the user meant.

Reads nothing secret: for the API key it only reports whether one is set and where from.
Counting rows is a plain COUNT(*) per table, so it runs on any database without spending
API quota.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..config import REPO_ROOT, Settings
from ..models import (
    Alert, Channel, ChannelProfile, ChannelRelationship, ChannelSnapshot, DiscoveryHit, DiscoveryQuery, Niche,
    Report, ResearchJob, ResearchNote, ResearchTopic, Video, VideoSnapshot,
)

SQLITE_PREFIX = "sqlite:///"
DB_SUFFIXES = (".db", ".sqlite", ".sqlite3")

# Tables whose rows the user typed in (these are what export-user-data writes).
USER_TABLES = {
    "niches": Niche, "discovery_queries": DiscoveryQuery, "channel_profiles": ChannelProfile,
    "channel_relationships": ChannelRelationship, "research_topics": ResearchTopic, "research_notes": ResearchNote,
}
# Tables filled from the YouTube API or by the app itself (never exported).
API_TABLES = {
    "channels": Channel, "channel_snapshots": ChannelSnapshot, "videos": Video, "video_snapshots": VideoSnapshot,
    "discovery_hits": DiscoveryHit, "reports": Report, "alerts": Alert, "research_jobs": ResearchJob,
}


def database_path(url: str) -> Path | None:
    """Absolute path of a SQLite database URL, or None for memory / non-SQLite URLs."""
    if not url.startswith(SQLITE_PREFIX):
        return None
    raw = url[len(SQLITE_PREFIX):]
    if raw in ("", ":memory:"):
        return None
    return Path(raw).resolve()


def _dotenv_value(env_file: Path, key: str) -> str | None:
    """The value of KEY in a .env file, or None. Mirrors the simple KEY=value form only."""
    try:
        lines = env_file.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    found = None
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        if s.lower().startswith("export "):
            s = s[7:].lstrip()
        k, v = s.split("=", 1)
        if k.strip().upper() == key.upper():
            v = v.split(" #", 1)[0].strip().strip('"').strip("'")
            found = v
    return found


def setting_source(key: str, env_file: Path | None = None) -> str:
    """Where a YTI_ setting comes from, in pydantic-settings' order of precedence."""
    env_file = env_file or (REPO_ROOT / ".env")
    if any(k.upper() == key.upper() for k in os.environ):
        return f"environment variable {key} (overrides .env)"
    if _dotenv_value(env_file, key) not in (None, ""):
        return f".env file ({env_file})"
    return "built-in default"


@dataclass
class OtherDatabase:
    path: Path
    size_bytes: int
    modified: datetime


@dataclass
class DatabaseInfo:
    url_setting: str
    url_source: str
    path: Path | None
    existed_before: bool | None
    size_bytes: int | None
    modified: datetime | None
    revision: str | None
    user_counts: dict[str, int]
    owned_channels: int
    labelled_channels: int
    api_counts: dict[str, int]
    api_key_source: str
    env_file: Path
    env_file_exists: bool
    branch: str | None
    commit: str | None
    other_databases: list[OtherDatabase] = field(default_factory=list)

    @property
    def has_user_data(self) -> bool:
        return any(self.user_counts.values()) or self.owned_channels > 0 or self.labelled_channels > 0

    @property
    def has_api_data(self) -> bool:
        return any(self.api_counts.values())


def git_head(repo: Path = REPO_ROOT) -> tuple[str | None, str | None]:
    """(branch, short commit) read from .git without running git. (None, None) if unknown."""
    git = repo / ".git"
    try:
        if git.is_file():  # worktree: "gitdir: <path>"
            git = Path(git.read_text(encoding="utf-8").split(":", 1)[1].strip())
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
    except (OSError, IndexError):
        return None, None
    if not head.startswith("ref:"):
        return None, head[:8]  # detached HEAD
    ref = head.split(":", 1)[1].strip()
    branch = ref.removeprefix("refs/heads/")
    commit = None
    try:
        commit = (git / ref).read_text(encoding="utf-8").strip()[:8]
    except OSError:
        try:
            for line in (git / "packed-refs").read_text(encoding="utf-8").splitlines():
                if line.endswith(" " + ref):
                    commit = line.split(" ", 1)[0][:8]
        except OSError:
            pass
    return branch, commit


def find_other_databases(current: Path | None, repo: Path = REPO_ROOT, max_depth: int = 3) -> list[OtherDatabase]:
    """SQLite files in the repo other than the one in use, newest first. Skips the backup
    folder's yti-*.db copies (those are backups, listed by `backup`) and .venv."""
    skip_dirs = {".git", ".venv", "venv", "node_modules", "__pycache__", "backups"}
    out: list[OtherDatabase] = []

    def walk(d: Path, depth: int) -> None:
        try:
            entries = list(d.iterdir())
        except OSError:
            return
        for p in entries:
            try:
                if p.is_dir():
                    if depth < max_depth and p.name not in skip_dirs:
                        walk(p, depth + 1)
                elif p.suffix.lower() in DB_SUFFIXES:
                    rp = p.resolve()
                    if current is not None and rp == current:
                        continue
                    st = p.stat()
                    out.append(OtherDatabase(rp, st.st_size,
                                             datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)))
            except OSError:
                continue

    walk(repo, 0)
    return sorted(out, key=lambda o: o.modified, reverse=True)


def _count(session: Session, model) -> int:
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def collect_info(session: Session, settings: Settings, *, existed_before: bool | None = None,
                 repo: Path = REPO_ROOT) -> DatabaseInfo:
    url = settings.resolved_database_url()
    path = database_path(url)
    size = modified = None
    if path is not None and path.exists():
        st = path.stat()
        size = st.st_size
        modified = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
    try:
        revision = session.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # table missing: never migrated
        revision = None
    owned = int(session.scalar(select(func.count()).select_from(Channel).where(Channel.is_owned.is_(True))) or 0)
    labelled = int(session.scalar(select(func.count()).select_from(Channel).where(
        (Channel.is_owned.is_(False)) & ((Channel.tracking_status != "discovered")
                                         | (Channel.classification != "unclassified")))) or 0)
    env_file = repo / ".env"
    if not settings.youtube_api_key:
        key_source = "not set"
    else:
        key_source = "set, from " + setting_source("YTI_YOUTUBE_API_KEY", env_file)
    branch, commit = git_head(repo)
    return DatabaseInfo(
        url_setting=settings.database_url, url_source=setting_source("YTI_DATABASE_URL", env_file),
        path=path, existed_before=existed_before, size_bytes=size, modified=modified, revision=revision,
        user_counts={k: _count(session, m) for k, m in USER_TABLES.items()},
        owned_channels=owned, labelled_channels=labelled,
        api_counts={k: _count(session, m) for k, m in API_TABLES.items()},
        api_key_source=key_source, env_file=env_file, env_file_exists=env_file.exists(),
        branch=branch, commit=commit, other_databases=find_other_databases(path, repo),
    )


def _size(n: int | None) -> str:
    if n is None:
        return "?"
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def format_info(info: DatabaseInfo) -> list[str]:
    """Plain lines for the console. Safe to paste into a chat: no key, no API content."""
    lines = [
        f"Database file:   {info.path or info.url_setting}",
        f"  path setting:  YTI_DATABASE_URL={info.url_setting}  (from {info.url_source})",
    ]
    if info.existed_before is False:
        lines.append("  NOTE: this file did not exist before this command. It was just created, empty.")
    if info.path is not None:
        when = f"{info.modified:%Y-%m-%d %H:%M} UTC" if info.modified else "?"
        lines.append(f"  size:          {_size(info.size_bytes)}, last modified {when}")
    lines.append(f"  migration:     {info.revision or 'none (not migrated)'}")
    lines.append(f"Code:            branch {info.branch or '?'}, commit {info.commit or '?'}")
    lines.append(f".env file:       {info.env_file} ({'found' if info.env_file_exists else 'NOT FOUND'})")
    lines.append(f"YouTube API key: {info.api_key_source}")
    lines.append("Your own data (what export-user-data writes):")
    for k, v in info.user_counts.items():
        lines.append(f"  {k:<24}{v}")
    lines.append(f"  {'owned channels':<24}{info.owned_channels}")
    lines.append(f"  {'other labelled channels':<24}{info.labelled_channels}")
    lines.append("YouTube API data and app records (never exported; 30-day rule):")
    for k, v in info.api_counts.items():
        lines.append(f"  {k:<24}{v}")
    if info.other_databases:
        lines.append("Other database files in this repo (not the one in use):")
        for o in info.other_databases:
            lines.append(f"  {o.path}  {_size(o.size_bytes)}, modified {o.modified:%Y-%m-%d %H:%M} UTC")
        lines.append("  If one of these holds your data, point YTI_DATABASE_URL in .env at it "
                     "(e.g. sqlite:///data/yti.db) and run this again.")
    else:
        lines.append("Other database files in this repo: none")
    if not info.has_user_data:
        lines.append("")
        lines.append("WARNING: this database holds none of your own data (no niches, searches, channel labels, "
                     "profiles, topics or notes).")
        if not info.has_api_data:
            lines.append("  It is empty. Run `seed-profiles` (needs your API key) and `add-query` first"
                         + (", or point YTI_DATABASE_URL at the database above that holds your data."
                            if info.other_databases else "."))
    return lines
