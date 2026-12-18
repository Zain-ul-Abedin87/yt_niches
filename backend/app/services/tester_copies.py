"""Per-tester workspaces for the interactive private beta (3-5 trusted creators).

Each tester gets:
- their own SQLite file, data/testers/<name>.db, made from a read-only snapshot of the owner's database;
- only the research groups the owner approves for them (the rest is deleted, then VACUUM so it can't be read
  back from free pages);
- none of the owner's own work or private data: owned channels, own analytics, notes, ideas, keyword lists and
  evidence, reports, alerts, history reasons, app settings and quota logs are removed;
- their own password and port, kept in data/testers/<name>.json (data/ is never committed).

The owner's database is opened read-only (SQLite mode=ro) and never written. Each copy is served by its own
process with no YouTube key, no AI key and no automation (serve_env), so nothing a tester does can spend quota
or AI budget, and one tester's process can't open another tester's file.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..config import REPO_ROOT

NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,23}")
MAX_TESTERS = 5
FIRST_PORT = 8101

# The owner's own work and private data: never copied to a tester.
WIPE_TABLES = (
    "alerts", "research_notes", "saved_briefs", "opportunities", "opportunity_events", "keyword_evidence",
    "keyword_lists", "keyword_list_items", "saved_title_reviews", "reports", "own_analytics_rows",
    "own_analytics_runs", "own_channel_authorizations", "channel_review_events", "research_jobs", "quota_usage",
    "app_settings", "channel_profiles", "channel_relationships",
)
WIPE_PREFIXES = ("ai_", "assistant_", "llm_")


class TesterCopyError(ValueError):
    pass


@dataclass
class CopyResult:
    name: str
    db: Path
    config: Path
    port: int
    password: str
    groups: list[str]
    counts: dict[str, int] = field(default_factory=dict)


def testers_dir() -> Path:
    return REPO_ROOT / "data" / "testers"


def _clean_name(name: str) -> str:
    name = (name or "").strip().lower()
    if not NAME_RE.fullmatch(name):
        raise TesterCopyError("a tester name is 2-24 lowercase letters, digits or dashes, e.g. 'sara' or 'team-2'")
    return name


def list_testers(base: Path | None = None) -> list[dict]:
    base = base or testers_dir()
    out = []
    for p in sorted(base.glob("*.json")) if base.exists() else []:
        try:
            cfg = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({k: v for k, v in cfg.items() if k != "password"})
    return out


def _owner_db_path(url: str) -> Path:
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        raise TesterCopyError("tester copies are made from a SQLite database only")
    raw = Path(url[len(prefix):])
    return raw if raw.is_absolute() else REPO_ROOT / raw


def _tables(con) -> list[str]:
    return [r[0] for r in con.execute("select name from sqlite_master where type='table' "
                                      "and name not like 'sqlite_%' and name != 'alembic_version'")]


def _cols(con, table: str) -> list[str]:
    return [r[1] for r in con.execute(f"pragma table_info('{table}')")]


def _scrub(con, groups: list[str]) -> list[str]:
    """Keep only the approved groups' public research; returns the approved group slugs found."""
    rows = con.execute("select id, slug from research_groups").fetchall()
    by_slug = {slug: gid for gid, slug in rows}
    missing = [g for g in groups if g not in by_slug]
    if missing:
        raise TesterCopyError(f"no research group {', '.join(missing)!s}; groups here: {', '.join(sorted(by_slug))}")
    keep = sorted(by_slug[g] for g in groups)
    marks = ",".join("?" * len(keep))
    tables = _tables(con)
    for t in tables:
        if t in WIPE_TABLES or t.startswith(WIPE_PREFIXES):
            con.execute(f"delete from '{t}'")
    for t in tables:
        if t != "research_groups" and "group_id" in _cols(con, t):
            con.execute(f"delete from '{t}' where group_id is null or group_id not in ({marks})", keep)
    con.execute(f"delete from research_groups where id not in ({marks})", keep)
    for t in ("discovery_hits", "topic_queries", "discovery_events"):
        if t in tables and "query_id" in _cols(con, t):
            con.execute(f"delete from '{t}' where query_id is not null and query_id not in "
                        "(select id from discovery_queries)")
    # The owner's own channels, and every channel no approved group links to or discovered.
    con.execute("delete from channels where is_owned = 1")
    from .groups import configured_owned_ids
    owned_ids = list(configured_owned_ids())
    if owned_ids:
        con.execute(f"delete from channels where youtube_channel_id in ({','.join('?' * len(owned_ids))})", owned_ids)
    linked = set()
    for tbl in ("channel_group_links", "discovery_events"):
        if tbl in tables:
            linked |= {r[0] for r in con.execute(f"select distinct channel_id from {tbl} where channel_id is not null")}
    if "discovery_hits" in tables:
        linked |= {r[0] for r in con.execute(
            "select c.id from channels c join discovery_hits h on h.youtube_channel_id = c.youtube_channel_id")}
    ids = [r[0] for r in con.execute("select id from channels")]
    drop = [i for i in ids if i not in linked]
    for i in range(0, len(drop), 500):
        part = drop[i:i + 500]
        con.execute(f"delete from channels where id in ({','.join('?' * len(part))})", part)
    # Anything left pointing at a deleted row (foreign keys), until nothing does.
    for _ in range(10):
        bad = con.execute("pragma foreign_key_check").fetchall()
        if not bad:
            break
        for table, rowid, _parent, _fk in bad:
            if rowid is not None:
                con.execute(f"delete from '{table}' where rowid = ?", (rowid,))
    return groups


def _dispose_engines(db: Path) -> None:
    """Let go of any handle the migration left on the half-made copy, so Windows can delete it."""
    import gc
    gc.collect()


def _counts(con) -> dict[str, int]:
    return {t: con.execute(f"select count(*) from '{t}'").fetchone()[0] for t in _tables(con)}


def create_copy(name: str, groups: list[str], *, source_url: str, base: Path | None = None,
                port: int | None = None, password: str | None = None, hosts: str = "") -> CopyResult:
    """Make data/testers/<name>.db from the owner's database (read only) and its config. Refuses to overwrite."""
    from ..migrate import upgrade_to_head
    name = _clean_name(name)
    groups = sorted({g.strip().lower() for g in groups if g and g.strip()})
    if not groups:
        raise TesterCopyError("name at least one research group to share, e.g. --groups technology")
    base = base or testers_dir()
    base.mkdir(parents=True, exist_ok=True)
    existing = list_testers(base)
    if len(existing) >= MAX_TESTERS and name not in {t["name"] for t in existing}:
        raise TesterCopyError(f"at most {MAX_TESTERS} tester copies; remove one first")
    db, cfg_path = base / f"{name}.db", base / f"{name}.json"
    if db.exists() or cfg_path.exists():
        raise TesterCopyError(f"tester {name} already exists; remove it first (tester-remove {name})")
    src = _owner_db_path(source_url)
    if not src.exists():
        raise TesterCopyError(f"no database at {src}")
    used = {t.get("port") for t in existing}
    if port is None:
        port = next(p for p in range(FIRST_PORT, FIRST_PORT + 100) if p not in used)
    elif port in used:
        raise TesterCopyError(f"port {port} is already given to another tester")
    if password is not None and len(password) < 12:
        raise TesterCopyError("a tester password needs at least 12 characters")
    password = password or secrets.token_urlsafe(12)
    # Read-only snapshot: the owner's file is opened with mode=ro, so this can't write to it.
    owner = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
    try:
        out = sqlite3.connect(db)
        owner.backup(out)
        out.close()
    finally:
        owner.close()
    con = None
    try:
        upgrade_to_head(f"sqlite:///{db.as_posix()}")  # the copy gets this version's tables
        con = sqlite3.connect(db)
        con.execute("pragma foreign_keys = on")
        _scrub(con, groups)
        con.commit()
        counts = _counts(con)
        con.execute("vacuum")  # deleted rows can't be read back from free pages
    except Exception:
        if con is not None:
            con.close()
            con = None
        _dispose_engines(db)
        for suffix in ("", "-wal", "-shm"):
            Path(f"{db}{suffix}").unlink(missing_ok=True)
        raise
    finally:
        if con is not None:
            con.close()
    cfg = {"name": name, "port": port, "groups": groups, "hosts": hosts.strip(), "password": password,
           "db": db.name, "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return CopyResult(name, db, cfg_path, port, password, groups, counts)


def remove_copy(name: str, base: Path | None = None) -> bool:
    name = _clean_name(name)
    base = base or testers_dir()
    gone = False
    for suffix in (".db", ".db-wal", ".db-shm", ".json"):
        p = base / f"{name}{suffix}"
        if p.exists():
            p.unlink()
            gone = True
    return gone


def load_config(name: str, base: Path | None = None) -> dict:
    name = _clean_name(name)
    p = (base or testers_dir()) / f"{name}.json"
    if not p.exists():
        raise TesterCopyError(f"no tester {name}; make one with tester-create")
    return json.loads(p.read_text(encoding="utf-8"))


def serve_env(cfg: dict, base: Path | None = None) -> dict[str, str]:
    """Environment for one tester's server: their copy, their password, and every paid or private path off."""
    db = (base or testers_dir()) / cfg["db"]
    return {
        "YTI_DATABASE_URL": f"sqlite:///{db.as_posix()}",
        "YTI_TESTER_PASSWORD": cfg["password"],
        "YTI_TESTER_CAN_SAVE": "true",
        "YTI_TESTER_NAME": cfg["name"],
        "YTI_TESTER_HOSTS": cfg.get("hosts", ""),
        "YTI_YOUTUBE_API_KEY": "",
        "YTI_ANTHROPIC_API_KEY": "",
        "YTI_AI_ASSISTANT_ENABLED": "false",
        "YTI_AI_PROVIDER": "rules",
        "YTI_LLM_ENABLED": "false",
        "YTI_OWN_ANALYTICS_ENABLED": "false",
        "YTI_AUTOMATION_DISCOVERY_ENABLED": "false",
    }


def apply_retention(days: int) -> dict:
    """Developer Policies III.E.4.d in a tester's copy: its YouTube data came from the owner's research and must be
    deleted or refreshed within 30 days too. The copy has no key, so nothing is refreshed: old data is deleted."""
    from ..db import session_scope
    from .collection import enforce_retention
    with session_scope() as s:
        return enforce_retention(s, days)


def start_retention_loop(days: int, every_hours: float = 12) -> threading.Thread:
    """Run apply_retention every `every_hours` while the tester server runs (daemon thread). The caller runs it
    once at start."""
    stop = threading.Event()

    def loop():
        while not stop.wait(every_hours * 3600):
            try:
                apply_retention(days)
            except Exception:  # noqa: BLE001 - a failed run must not stop the tester's server; next run retries
                import logging
                logging.getLogger(__name__).exception("tester copy retention failed")

    t = threading.Thread(target=loop, name="tester-retention", daemon=True)
    t.stop = stop  # type: ignore[attr-defined]
    t.start()
    return t
