"""`doctor`: check the local setup and say exactly how to fix what's wrong.

Read-only. It changes nothing: no migrations, no backups, no API calls, no quota. The
database is opened read-only. The API key is never printed, only whether it is set and
where from. Output is safe to paste into a chat: no key, no titles, no API content.

Each check is PASS, WARN (works, but something you probably want to change) or FAIL
(something that will stop the app or the daily run from working).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import warnings
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from ..config import REPO_ROOT, Settings
from .dbinfo import database_path, git_head, setting_source

TASK_NAME = "YouTubeIntelligence-Daily"
REGISTER_CMD = '.\\scripts\\register_task.ps1 -Time "09:15" -RetryTimes "13:30","19:00"'
MCP_SERVER_NAME = "yt-intelligence"

Runner = Callable[[list[str]], tuple[int, str]]


@dataclass
class Check:
    name: str
    status: str  # PASS | WARN | FAIL | SKIP
    detail: str
    fix: str = ""


def _run(cmd: list[str]) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _age(dt: datetime, now: datetime) -> str:
    d = now - dt
    if d < timedelta(hours=1):
        return f"{int(d.total_seconds() // 60)} min ago"
    if d < timedelta(days=2):
        return f"{int(d.total_seconds() // 3600)} h ago"
    return f"{d.days} days ago"


def check_python(version: tuple = sys.version_info[:3], prefix: str = sys.prefix,
                 base_prefix: str = sys.base_prefix) -> list[Check]:
    v = ".".join(str(x) for x in version)
    out = [Check("Python version", "PASS" if version >= (3, 11) else "FAIL", v,
                 "" if version >= (3, 11) else "Install Python 3.12 and recreate .venv: py -3.12 -m venv .venv")]
    in_venv = prefix != base_prefix
    out.append(Check("Virtual environment", "PASS" if in_venv else "WARN",
                     "running inside a venv" if in_venv else "not running inside a venv",
                     "" if in_venv else "Run commands with .venv\\Scripts\\python -m backend.app.cli ..."))
    return out


PIP_FIX = ".venv\\Scripts\\python -m pip install -r requirements.txt"


def _parse_requirements(text: str) -> list[tuple[str, str | None, str]]:
    """(distribution name, pinned version or None, raw line) for each requirement that applies to this
    environment. pip options, URLs, local paths and lines that are not plain requirements are skipped."""
    try:
        from packaging.requirements import InvalidRequirement, Requirement
    except ImportError:  # packaging comes with pip/pytest; fall back to plain "name==version" lines
        Requirement = None  # type: ignore[assignment]
    out = []
    logical = ""
    for raw in text.splitlines():
        line = "" if raw.lstrip().startswith("#") else raw.split(" #", 1)[0].rstrip()
        if line.endswith("\\"):
            logical += line[:-1] + " "
            continue
        line, logical = (logical + line).strip(), ""
        if not line or line.startswith("-") or "://" in line.split(" @ ", 1)[0] \
                or line.startswith((".", "/", "\\")) or ":\\" in line[:3]:
            continue
        line = " ".join(t for t in line.split() if not t.startswith("--"))
        if Requirement is None:
            m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:==\s*([^;\s]+))?\s*(?:;.*)?$", line)
            if m:
                out.append((m.group(1), m.group(2), line))
            continue
        try:
            req = Requirement(line)
        except InvalidRequirement:
            continue
        if req.marker is not None and not req.marker.evaluate():
            continue
        pins = [sp.version for sp in req.specifier if sp.operator in ("==", "===")]
        out.append((req.name, pins[0] if pins else None, line))
    return out


def _modules_of(dist: str) -> list[str]:
    """Top-level import names of an installed distribution (e.g. SQLAlchemy -> sqlalchemy)."""
    from importlib.metadata import packages_distributions
    norm = re.sub(r"[-_.]+", "-", dist).lower()
    mods = [m for m, ds in packages_distributions().items()
            if any(re.sub(r"[-_.]+", "-", d).lower() == norm for d in ds) and not m.startswith("_")]
    return sorted(mods) or [re.sub(r"[-.]", "_", dist).lower()]


def _same_version(installed: str, pinned: str) -> bool:
    try:
        from packaging.version import Version
        return Version(installed) == Version(pinned)
    except Exception:
        return installed == pinned


def check_requirements(req_file: Path | None = None, *, importer: Callable[[str], object] | None = None
                       ) -> list[Check]:
    """Every package in requirements.txt is installed at its pinned version and can be imported.
    Each problem names the package and gives the exact Windows command that fixes it."""
    import importlib
    from importlib.metadata import PackageNotFoundError, version
    req_file = req_file or REPO_ROOT / "requirements.txt"
    importer = importer or importlib.import_module
    try:
        reqs = _parse_requirements(req_file.read_text(encoding="utf-8"))
    except OSError as exc:
        return [Check("Python packages", "FAIL", f"can't read {req_file.name}: {exc}",
                      "Run doctor from the repo folder (requirements.txt must be there)")]
    problems: list[Check] = []
    for name, pinned, _ in reqs:
        try:
            got = version(name)
        except PackageNotFoundError:
            problems.append(Check(f"Package {name}", "FAIL", f"not installed (requirements.txt wants "
                                  f"{pinned or 'any version'})", PIP_FIX))
            continue
        if pinned and not _same_version(got, pinned):
            problems.append(Check(f"Package {name}", "FAIL", f"{got} installed, requirements.txt pins {pinned}",
                                  PIP_FIX))
            continue
        bad = []
        for mod in _modules_of(name):
            try:
                with warnings.catch_warnings():  # e.g. python-multipart's old "multipart" alias warns
                    warnings.simplefilter("ignore")
                    importer(mod)
            except Exception as exc:  # a broken install fails here, not at pip
                bad.append(f"{mod}: {type(exc).__name__}: {str(exc)[:120]}")
        if bad:
            problems.append(Check(f"Package {name}", "FAIL", f"{got} installed but can't be imported ("
                                  + "; ".join(bad) + ")",
                                  ".venv\\Scripts\\python -m pip install --force-reinstall -r requirements.txt"))
    if problems:
        return problems
    return [Check("Python packages", "PASS", f"all {len(reqs)} packages in requirements.txt installed at the "
                                             "pinned version and importable")]


def check_git(repo: Path = REPO_ROOT, runner: Runner = _run) -> list[Check]:
    branch, commit = git_head(repo)
    if branch is None and commit is None:
        return [Check("Git checkout", "WARN", "no git information found", "Run this from the repo folder")]
    out = [Check("Git checkout", "PASS", f"branch {branch or '(detached)'} at {commit or '?'}")]
    code, text = runner(["git", "-C", str(repo), "status", "--porcelain"])
    if code == 0:
        changed = [ln for ln in text.splitlines() if ln.strip()]
        out.append(Check("Uncommitted changes", "PASS" if not changed else "WARN",
                         "none" if not changed else f"{len(changed)} file(s) changed or untracked",
                         "" if not changed else "Run git status to see them. A git pull can stop on these."))
    code, text = runner(["git", "-C", str(repo), "ls-files", "--error-unmatch", ".env"])
    if code == 0:
        out.append(Check(".env not in git", "FAIL", ".env is tracked by git, so your key could be pushed",
                         "git rm --cached .env, then commit. Make a new key in Google Cloud if it was ever pushed."))
    else:
        out.append(Check(".env not in git", "PASS", ".env is not tracked"))
    return out


def check_env(settings: Settings, repo: Path = REPO_ROOT) -> list[Check]:
    env_file = repo / ".env"
    out = [Check(".env file", "PASS" if env_file.exists() else "WARN",
                 "found" if env_file.exists() else "missing (defaults and environment variables are used)",
                 "" if env_file.exists() else "copy .env.example .env, then put your key in it")]
    if settings.youtube_api_key:
        src = setting_source("YTI_YOUTUBE_API_KEY", env_file)
        looks = settings.youtube_api_key.startswith("AIza") and len(settings.youtube_api_key) == 39
        out.append(Check("YouTube API key", "PASS" if looks else "WARN",
                         f"set, from {src}" + ("" if looks else "; it doesn't look like a Google API key "
                                                                "(AIza..., 39 characters)"),
                         "" if looks else "Copy the key again from Google Cloud > Credentials"))
    else:
        out.append(Check("YouTube API key", "FAIL", "not set",
                         "Put YTI_YOUTUBE_API_KEY=... in .env (Google Cloud > APIs & Services > Credentials)"))
    out.append(Check("Derived metrics flag", "PASS" if not settings.derived_metrics_approved else "WARN",
                     f"YTI_DERIVED_METRICS_APPROVED={str(settings.derived_metrics_approved).lower()}",
                     "" if not settings.derived_metrics_approved else
                     "Set it back to false unless Google approved this in writing"))
    out.append(Check("Local LLM flag", "PASS" if not settings.llm_enabled else "WARN",
                     f"YTI_LLM_ENABLED={str(settings.llm_enabled).lower()}",
                     "" if not settings.llm_enabled else "Set YTI_LLM_ENABLED=false (Qwen stays off)"))
    off = settings.local_utc_offset_hours
    out.append(Check("Local time offset", "PASS" if off else "WARN", f"YTI_LOCAL_UTC_OFFSET_HOURS={off:g}",
                     "" if off else "Set YTI_LOCAL_UTC_OFFSET_HOURS=5 in .env (Pakistan), or your own offset"))
    return out


def _head_revision(repo: Path) -> str | None:
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        cfg = Config(str(repo / "alembic.ini"))
        cfg.set_main_option("script_location", str(repo / "database" / "migrations"))
        return ScriptDirectory.from_config(cfg).get_current_head()
    except Exception:
        return None


def _ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=5)


def check_database(settings: Settings, repo: Path = REPO_ROOT,
                   now: datetime | None = None) -> list[Check]:
    now = now or datetime.now(timezone.utc)
    url = settings.resolved_database_url()
    path = database_path(url)
    src = setting_source("YTI_DATABASE_URL", repo / ".env")
    if path is None:
        return [Check("Database file", "WARN", f"not a SQLite file URL (from {src})",
                      "Use YTI_DATABASE_URL=sqlite:///data/yti.db")]
    if not path.exists():
        return [Check("Database file", "FAIL", f"{path} does not exist (path from {src})",
                      "Run .venv\\Scripts\\python -m backend.app.cli init-db, or fix YTI_DATABASE_URL "
                      "if your data is in another file (db-info lists the others)")]
    size = path.stat().st_size
    out = [Check("Database file", "PASS", f"{path} ({size / 1048576:.1f} MB, path from {src})")]
    head = _head_revision(repo)
    try:
        con = _ro(path)
    except sqlite3.Error as exc:
        return out + [Check("Database readable", "FAIL", f"can't open it read-only: {exc}",
                            "Close other programs using it, then try again")]
    try:
        try:
            rev = con.execute("SELECT version_num FROM alembic_version").fetchone()
            rev = rev[0] if rev else None
        except sqlite3.Error:
            rev = None
        if rev is None:
            out.append(Check("Migrations", "FAIL", "the database has no migration version",
                             "Run .venv\\Scripts\\python -m backend.app.cli init-db"))
        elif head and rev != head:
            out.append(Check("Migrations", "WARN", f"database at {rev}, code expects {head}",
                             "Run .venv\\Scripts\\python -m backend.app.cli init-db --apply (a backup is made first). Nothing migrates it without that, unless YTI_AUTO_MIGRATE=true"))
        else:
            out.append(Check("Migrations", "PASS", f"at {rev}"))
        try:
            # a skipped try is not a run: the last real run decides
            row = con.execute("SELECT status, started_at FROM research_jobs WHERE job_type = 'daily' "
                              "AND status != 'skipped' ORDER BY id DESC LIMIT 1").fetchone()
        except sqlite3.Error:
            row = None
        if row is None:
            out.append(Check("Last daily run", "WARN", "no daily run recorded in this database",
                             "Run .\\scripts\\run_daily.ps1 once, or check the scheduled task below"))
        else:
            status, started = row
            try:
                when = datetime.fromisoformat(str(started))
                when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
                age = _age(when, now)
                stale = now - when > timedelta(hours=36)
            except ValueError:
                age, stale = str(started), True
            ok = status == "succeeded" and not stale
            out.append(Check("Last daily run", "PASS" if ok else "WARN", f"{status}, started {age}",
                             "" if ok else "Open the Automation page for the errors; check the scheduled task "
                                           "and that the PC was on"))
    finally:
        con.close()
    return out


def _newest(folder: Path, pattern: str) -> Path | None:
    files = [p for p in folder.glob(pattern) if p.is_file()] if folder.is_dir() else []
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def check_backups(repo: Path = REPO_ROOT, now: datetime | None = None,
                  backup_dir: Path | None = None, auto_prune: bool | None = None) -> list[Check]:
    """backup_dir: where `cli backup` writes (YTI_BACKUP_DIR, else database/backups).
    auto_prune: YTI_AUTO_PRUNE_BACKUPS (None = not known: treated as off). When on, the result of
    the daily run's automatic clean-up is read from auto-prune-status.json in the backup folder."""
    now = now or datetime.now(timezone.utc)
    out = []
    bdir = backup_dir or repo / "database" / "backups"
    for name, folder, pattern in (("Database backups", bdir, "*.db"),
                                  ("User-data exports", repo / "database" / "exports", "*.json")):
        newest = _newest(folder, pattern)
        if newest is None:
            out.append(Check(name, "WARN", f"none in {folder}",
                             "Run .venv\\Scripts\\python -m backend.app.cli backup (the daily run also does it)"))
            continue
        when = datetime.fromtimestamp(newest.stat().st_mtime, tz=timezone.utc)
        recent = now - when < timedelta(days=2)
        out.append(Check(name, "PASS" if recent else "WARN", f"newest {_age(when, now)}",
                         "" if recent else "Run .venv\\Scripts\\python -m backend.app.cli backup"))
    old = [p for p in bdir.glob("*.db") if p.is_file()
           and now - datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc) > timedelta(days=30)] \
        if bdir.is_dir() else []
    manual = ("Clean them yourself: .venv\\Scripts\\python -m backend.app.cli backup --no-create --no-export "
              "--prune-old (preview), then the same with --apply")
    if auto_prune:
        from .backup import read_auto_prune_status
        st = read_auto_prune_status(bdir)
        ran = None
        if st:
            try:
                ran = datetime.fromisoformat(st.get("ran_at", ""))
                ran = ran if ran.tzinfo else ran.replace(tzinfo=timezone.utc)
            except ValueError:
                ran = None
        if st and st.get("failed"):
            out.append(Check("Backup clean-up", "WARN",
                             f"the automatic 30-day clean-up could not clean {len(st['failed'])} backup(s) "
                             f"(left untouched): " + "; ".join(f"{k}: {v}" for k, v in list(st["failed"].items())[:3]),
                             "Close any program using those files and run the daily job again. " + manual))
        elif ran is not None and now - ran < timedelta(days=2):
            out.append(Check("Backup clean-up", "PASS",
                             f"expired YouTube data is removed from backups automatically after each daily run "
                             f"(last run {_age(ran, now)}, {len(st.get('cleaned', []))} cleaned, "
                             f"{len(st.get('unchanged', []))} needed nothing)"))
        elif old or ran is not None:
            out.append(Check("Backup clean-up", "WARN",
                             "the automatic 30-day clean-up of backups has not run in the last 2 days"
                             + (f"; {len(old)} backup(s) are older than 30 days" if old else ""),
                             "Run .venv\\Scripts\\python -m backend.app.cli daily (or scripts\\run_daily.ps1). " + manual))
        return out
    if old:
        out.append(Check("Old backups", "WARN",
                         f"{len(old)} backup(s) in {bdir} older than 30 days may hold YouTube data past the 30-day limit"
                         + (" (automatic clean-up is off: YTI_AUTO_PRUNE_BACKUPS=false)" if auto_prune is False else ""),
                         "Preview: .venv\\Scripts\\python -m backend.app.cli backup --no-create --no-export --prune-old "
                         "(add --apply only when you decide to clean them)"))
    return out


def check_scheduled_task(platform: str = sys.platform, runner: Runner = _run,
                         repo: Path = REPO_ROOT) -> list[Check]:
    if not platform.startswith("win"):
        return [Check("Scheduled task", "SKIP", "not Windows")]
    ps = (f"$t = Get-ScheduledTask -TaskName '{TASK_NAME}' -ErrorAction Stop; "
          "$t.Triggers | ForEach-Object { 'TRIGGER ' + $_.StartBoundary }; "
          "$t.Actions | ForEach-Object { 'ACTION ' + $_.Arguments }; "
          "'STATE ' + $t.State")
    code, text = runner(["powershell.exe", "-NoProfile", "-Command", ps])
    if code != 0:
        return [Check("Scheduled task", "FAIL", f"'{TASK_NAME}' is not registered",
                      f"In PowerShell in the repo folder: {REGISTER_CMD}")]
    times = re.findall(r"^TRIGGER \S*T(\d\d:\d\d)", text, flags=re.M)
    actions = re.findall(r"^ACTION (.*)$", text, flags=re.M)
    state = (re.findall(r"^STATE (\S+)", text, flags=re.M) or ["?"])[0]
    out = []
    if state.lower() == "disabled":
        out.append(Check("Scheduled task", "FAIL", "registered but disabled",
                         f"Enable it in Task Scheduler, or re-register: {REGISTER_CMD}"))
    elif len(times) < 2:
        out.append(Check("Scheduled task", "WARN", f"registered with one time ({', '.join(times) or '?'}), "
                                                   "no later tries if the first run fails",
                         f"Re-register with retries: {REGISTER_CMD}"))
    else:
        out.append(Check("Scheduled task", "PASS", f"registered, runs at {', '.join(times)}"))
    here = str(repo).lower()
    if actions and not any(here in a.lower() for a in actions):
        out.append(Check("Scheduled task folder", "FAIL", "the task runs a copy of the app in another folder",
                         f"Re-register from this folder: {REGISTER_CMD}"))
    elif actions and not any("-ifneeded" in a.lower() for a in actions):
        out.append(Check("Scheduled task folder", "WARN", "the task doesn't use -IfNeeded, so a retry "
                                                          "would run the whole day again",
                         f"Re-register: {REGISTER_CMD}"))
    return out


def _claude_config(home: Path) -> dict | None:
    try:
        return json.loads((home / ".claude.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def check_mcp(repo: Path = REPO_ROOT, home: Path | None = None) -> list[Check]:
    try:
        import mcp  # noqa: F401
        out = [Check("MCP package", "PASS", "installed")]
    except ImportError:
        out = [Check("MCP package", "WARN", "not installed (only needed for Claude Code access)",
                     PIP_FIX)]
    cfg = _claude_config(home or Path.home())
    if cfg is None:
        out.append(Check("MCP registration", "SKIP", "no Claude Code config found for this user"))
        return out
    here = os.path.normcase(str(repo.resolve()))
    found = False
    for proj, data in (cfg.get("projects") or {}).items():
        if os.path.normcase(str(Path(proj))) == here and MCP_SERVER_NAME in (data.get("mcpServers") or {}):
            found = True
    if MCP_SERVER_NAME in (cfg.get("mcpServers") or {}):
        found = True
    out.append(Check("MCP registration", "PASS" if found else "WARN",
                     f"'{MCP_SERVER_NAME}' is registered" if found else
                     f"'{MCP_SERVER_NAME}' is not registered for this folder (optional)",
                     "" if found else "See docs/MCP_SETUP.md step 3 (decide on the data question there first)"))
    return out


def run_doctor(settings: Settings, *, repo: Path = REPO_ROOT, platform: str = sys.platform,
               runner: Runner = _run, home: Path | None = None, now: datetime | None = None) -> list[Check]:
    checks: list[Check] = []
    checks += check_python()
    checks += check_requirements(repo / "requirements.txt")
    checks += check_git(repo, runner)
    checks += check_env(settings, repo)
    checks += check_database(settings, repo, now)
    if repo == REPO_ROOT:
        from ..migrate import default_backup_dir
        checks += check_backups(repo, now, default_backup_dir(), settings.auto_prune_backups)
    else:
        checks += check_backups(repo, now, auto_prune=settings.auto_prune_backups)
    checks += check_scheduled_task(platform, runner, repo)
    checks += check_mcp(repo, home)
    return checks


def format_checks(checks: list[Check]) -> list[str]:
    lines = []
    for c in checks:
        lines.append(f"{c.status:<4}  {c.name}: {c.detail}")
        if c.fix and c.status in ("WARN", "FAIL"):
            lines.append(f"      Fix: {c.fix}")
    fails = sum(c.status == "FAIL" for c in checks)
    warns = sum(c.status == "WARN" for c in checks)
    lines.append("")
    if not fails and not warns:
        lines.append("All checks passed.")
    else:
        lines.append(f"{fails} FAIL, {warns} WARN." + (" Fix the FAIL lines first." if fails else ""))
    return lines


def checks_json(checks: list[Check]) -> str:
    return json.dumps([asdict(c) for c in checks], indent=2)
