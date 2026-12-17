"""One validation run for your Windows PC, in stages, with PASS / FAIL / NOT YET on every line.

    .venv\\Scripts\\python scripts\\validate.py                 read-only stages 1-4 (the default)
    .venv\\Scripts\\python scripts\\validate.py --skip-tests    the same without pytest (faster)
    .venv\\Scripts\\python scripts\\validate.py --migrate       + stage 5: back up, then migrate your database
    .venv\\Scripts\\python scripts\\validate.py --live-check    + stage 6: Day 2 live check (uses quota)
    .venv\\Scripts\\python scripts\\validate.py --daily-run     + stage 7: one manual daily run (uses quota)

scripts\\validate.ps1 calls this with the same switches.

By default nothing here writes your database, your backups, .env or any setting, and nothing calls YouTube:
- Stages 1-2 only look (git, Python, policy flags, doctor, pytest on in-memory test databases).
- Stage 3 reads your newest backup (restore-test reads a temp copy of it), then copies data\\yti.db read-only
  into a temp folder. Everything else in stages 3-4 runs on that COPY: migration rehearsal, user-data export
  and dry-run import, the acceptance walk and every dashboard page. The copy is deleted at the end.
The switches are the only way to write your real database or spend quota, and each says what it does.
There is no option to restart the live check: Day 1 is never reset from here. This script never opens .env.

The full output is also saved to logs\\validation-<date>-<time>.txt (logs\\ is not in git) so you can paste it.
It holds no API key. Page checks print paths and status codes, not page content.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PASS, FAIL, NOT_YET, INFO = "PASS", "FAIL", "NOT YET", "INFO"
STATE_FILE = ROOT / "logs" / "validation-state.json"

# Anything that looks like a credential is replaced before it is printed or saved.
_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),                       # Google API keys
    re.compile(r"ya29\.[0-9A-Za-z_\-.]+"),                        # OAuth access tokens
    re.compile(r"1//[0-9A-Za-z_\-]{20,}"),                          # OAuth refresh tokens
    re.compile(r"GOCSPX-[0-9A-Za-z_\-]+"),                          # OAuth client secrets
    re.compile(r"(?i)((?:api[_-]?key|refresh_token|access_token|client_secret|password|token)"
               r"[\"']?\s*[:=]\s*[\"']?)([^\s\"',}]{6,})"),
]


def _secret_values() -> list[str]:
    """The configured API key itself, so it is redacted even in an unexpected format."""
    try:
        from backend.app.config import get_settings
        key = get_settings().youtube_api_key or ""
    except Exception:  # noqa: BLE001
        key = ""
    return [key] if len(key) >= 8 else []


def redact(text: str) -> str:
    for v in _secret_values():
        text = text.replace(v, "[REDACTED]")
    for pat in _SECRET_PATTERNS:
        text = pat.sub(lambda m: (m.group(1) + "[REDACTED]") if m.lastindex else "[REDACTED]", text)
    return text


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


class Report:
    def __init__(self, path: Path | None):
        self.path = path
        self.lines: list[str] = []
        self.counts = {PASS: 0, FAIL: 0, NOT_YET: 0}
        self.failed_rows: list[str] = []

    def say(self, text: str = "") -> None:
        text = redact(text)
        print(text, flush=True)
        self.lines.append(text)

    def stage(self, title: str) -> None:
        self.say("")
        self.say(f"== {title} ==")

    def row(self, status: str, name: str, detail: str = "") -> None:
        if status in self.counts:
            self.counts[status] += 1
        if status == FAIL:
            self.failed_rows.append(name)
        self.say(f"[{status}] {name}" + (f": {detail}" if detail else ""))

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def python_exe() -> str:
    return sys.executable


def run(args: list[str], env: dict | None = None, timeout: int = 1800) -> tuple[int, str]:
    """Run a command, return (exit code, stdout + stderr). Never raises on a non-zero exit."""
    full_env = dict(os.environ)
    full_env["PYTHONIOENCODING"] = "utf-8"
    if env:
        full_env.update(env)
    try:
        p = subprocess.run(args, cwd=ROOT, env=full_env, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout} s"
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def cli(args: list[str], env: dict | None = None, timeout: int = 1800) -> tuple[int, str]:
    return run([python_exe(), "-m", "backend.app.cli", *args], env=env, timeout=timeout)


def tail(text: str, n: int = 6) -> str:
    lines = [ln.rstrip() for ln in text.strip().splitlines() if ln.strip()]
    return " | ".join(lines[-n:])


def real_db_path() -> Path | None:
    """Where the app's database is, computed from settings. Does not open the file."""
    from backend.app.config import get_settings
    from backend.app.services.dbinfo import database_path
    return database_path(get_settings().resolved_database_url())


def copy_db_readonly(src: Path, dst: Path) -> None:
    con = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    try:
        con.backup(out)
    finally:
        out.close()
        con.close()


def fingerprint(db: Path) -> dict[str, str | None]:
    """SHA-256 of the database file and its -wal and -journal files (None when a file is absent).
    Reads bytes only; never opens the database with SQLite. -shm is left out: SQLite rebuilds it."""
    import hashlib
    out: dict[str, str | None] = {}
    for suffix in ("", "-wal", "-journal"):
        f = Path(str(db) + suffix)
        if not f.is_file():
            out[suffix] = None
            continue
        h = hashlib.sha256()
        with f.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        out[suffix] = h.hexdigest()
    return out


def describe_fingerprint(fp: dict[str, str | None]) -> str:
    text = (fp.get("") or "missing")[:16]
    extra = [f"{k} {v[:16]}" for k, v in fp.items() if k and v]
    return text + (f" (plus {', '.join(extra)})" if extra else "")


def retention_preview(copy: Path, tmp: Path) -> tuple[bool, str]:
    """Run the 30-day rule on a second throwaway copy and say what it would remove. The first copy, your
    database and your backups are not touched."""
    from backend.app.config import get_settings
    from backend.app.db import make_engine
    from backend.app.services.collection import enforce_retention
    from sqlalchemy.orm import Session
    scratch = tmp / "retention-preview.db"
    copy_db_readonly(copy, scratch)
    engine = make_engine(f"sqlite:///{scratch.as_posix()}")
    try:
        with Session(engine) as s:
            counts = enforce_retention(s, get_settings().snapshot_retention_days)
            s.rollback()
    finally:
        engine.dispose()
    scratch.unlink(missing_ok=True)
    removed = {k: v for k, v in counts.items() if isinstance(v, int) and v}
    return True, ("would remove " + ", ".join(f"{k}={v}" for k, v in removed.items()) if removed
                  else "nothing is older than the limit") + "; preview only, nothing was deleted"


def backup_prune_preview() -> str:
    """What `backup --prune-old` would do, from file names only (opens no backup and not your database)."""
    from backend.app.migrate import default_backup_dir
    from backend.app.services.backup import plan_prune
    folder = Path(default_backup_dir())
    pp = plan_prune(folder, keep=14)
    return (f"{len(pp.delete)} would be deleted (beyond the newest 14), {len(pp.clean)} would get the 30-day rule"
            + (": " + ", ".join(pp.clean[:3] + pp.delete[:3]) if pp.clean or pp.delete else "")
            + "; preview only, run `backup --prune-old --apply` only if you choose to")


PENDING_REASON = "register it only after a manual daily run passes"


def is_pending_setup(check: dict) -> bool:
    """Setup that is expected to be missing during first validation, not a failure."""
    return (check.get("name") == "Scheduled task" and check.get("status") in ("FAIL", "WARN")
            and "not registered" in str(check.get("detail", "")))


# ---- stage 1 -----------------------------------------------------------------------------------------
def stage_setup(r: Report) -> None:
    r.stage("Stage 1. Setup (read-only)")
    code, out = run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    branch = out.strip() if code == 0 else "?"
    code, out = run(["git", "log", "-1", "--format=%h %cd", "--date=short"])
    commit = out.strip() if code == 0 else "?"
    r.row(PASS if branch == "claude/phase-a" else FAIL, "Git branch", f"{branch} at {commit}"
          + ("" if branch == "claude/phase-a" else " (expected claude/phase-a)"))
    code, out = run(["git", "ls-files", "--error-unmatch", ".env"])
    r.row(FAIL if code == 0 else PASS, ".env not tracked by git",
          "tracked: your key could be pushed" if code == 0 else "not tracked (this script never opens it)")
    v = sys.version_info
    r.row(PASS if v >= (3, 11) else FAIL, "Python", f"{v.major}.{v.minor}.{v.micro}")

    from backend.app.config import get_settings
    s = get_settings()
    flags = {"YTI_DERIVED_METRICS_APPROVED": s.derived_metrics_approved, "YTI_LLM_ENABLED": s.llm_enabled,
             "YTI_OWN_ANALYTICS_ENABLED": s.own_analytics_enabled}
    on = [k for k, val in flags.items() if val]
    r.row(PASS if not on else FAIL, "Policy flags off", "all three false" if not on else "ON: " + ", ".join(on))

    code, out = cli(["doctor", "--json"])
    try:
        checks = json.loads(out[out.index("["):]) if "[" in out else []
    except ValueError:
        checks = []
    if not checks:
        r.row(FAIL, "doctor", f"exit {code}: {tail(out)}")
        return
    pending = [c for c in checks if is_pending_setup(c)]
    fails = [c for c in checks if c.get("status") == "FAIL" and c not in pending]
    warns = [c for c in checks if c.get("status") == "WARN" and c not in pending]
    for c in pending:
        r.row(NOT_YET, f"doctor: {c.get('name')}", f"{c.get('detail')} (expected now: {PENDING_REASON})")
    for c in fails:
        r.row(FAIL, f"doctor: {c.get('name')}", f"{c.get('detail')}. Fix: {c.get('fix') or '-'}")
    for c in warns:
        r.row(INFO, f"doctor: {c.get('name')} (warning)", str(c.get("detail")))
    if not fails:
        r.row(PASS, "doctor", f"no FAIL lines ({len(warns)} warnings listed above)")


# ---- stage 2 -----------------------------------------------------------------------------------------
def failed_tests_from_junit(xml_path: Path) -> list[str]:
    """Every failed or errored test, as file::name, from pytest's JUnit XML."""
    try:
        root = ET.parse(xml_path).getroot()
    except (OSError, ET.ParseError):
        return []
    out = []
    for case in root.iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            cls = case.get("classname", "")
            path = cls.replace(".", "/") + ".py" if cls else "?"
            out.append(f"{path}::{case.get('name')}")
    return out


def stage_tests(r: Report, log_dir: Path, stamp: str) -> bool:
    """Returns True when pytest passed. On failure every failed test is listed and the full
    tracebacks go to logs\\pytest-failures-<stamp>.txt (credentials redacted)."""
    r.stage("Stage 2. Automated tests (in-memory test databases, mocked YouTube)")
    with tempfile.TemporaryDirectory(prefix="yti-pytest-", ignore_cleanup_errors=True) as tmp:
        junit = Path(tmp) / "junit.xml"
        code, out = run([python_exe(), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE", "--tb=long",
                         f"--junitxml={junit}"], timeout=3600)
        failed = failed_tests_from_junit(junit)
    summary = next((ln for ln in reversed(out.splitlines()) if " passed" in ln or " failed" in ln), tail(out, 2))
    r.row(PASS if code == 0 else FAIL, "pytest", summary.strip(" ="))
    if code == 0:
        return True
    if not failed:  # no XML (collection error, crash): fall back to the short summary lines
        failed = [ln.split(" ", 1)[1].split(" - ")[0] for ln in out.splitlines()
                  if ln.startswith(("FAILED ", "ERROR "))]
    r.say(f"    {len(failed)} failed tests (all of them):")
    for name in failed:
        r.say("    " + name)
    log_dir.mkdir(parents=True, exist_ok=True)
    diag = log_dir / f"pytest-failures-{stamp}.txt"
    diag.write_text(redact(out), encoding="utf-8")
    r.say(f"    Full tracebacks: {diag}")
    return False


# ---- stage 3 -----------------------------------------------------------------------------------------
def stage_copy(r: Report, tmp: Path) -> dict | None:
    r.stage("Stage 3. Your data, read-only (newest backup + a temporary copy of your database)")
    code, out = cli(["restore-test"])
    r.row(PASS if code == 0 else FAIL, "Restore test of the newest backup", tail(out, 3))

    src = real_db_path()
    if src is None or not src.exists():
        r.row(FAIL, "Database file", f"not found at {src}")
        return None
    before = src.stat().st_mtime_ns
    code, out = run([python_exe(), str(ROOT / "scripts" / "check_legacy_niches.py"), str(src)])
    r.row(PASS if code == 0 else FAIL, "Read-only legacy niche check", "lines below" if code == 0
          else f"exit {code}: {tail(out)}")
    for ln in out.splitlines():
        if ln.strip():
            r.say("    " + ln.rstrip())
    copy = tmp / "copy.db"
    copy_db_readonly(src, copy)
    env = {"YTI_DATABASE_URL": f"sqlite:///{copy.as_posix()}", "YTI_BACKUP_DIR": str(tmp / "backups")}
    r.row(PASS, "Copied your database", f"{src.name} -> temporary copy (the original was opened read-only)")

    # The copy is migrated explicitly: startup no longer migrates a database that holds data (audit F1).
    code, out = cli(["init-db", "--apply"], env=env)
    migrated = [ln for ln in out.splitlines() if ln.startswith("Migrated the database")]
    r.row(PASS if code == 0 else FAIL, "Migration rehearsal on the copy",
          (migrated[0] if migrated else "the copy was already at the latest migration") if code == 0
          else f"exit {code}: {tail(out)}")

    exp_dir = tmp / "exports"
    code, out = cli(["export-user-data", "--dir", str(exp_dir)], env=env)
    files = sorted(exp_dir.glob("*.json"), key=lambda f: f.stat().st_mtime) if exp_dir.exists() else []
    export = files[-1] if files else None
    if code != 0 or export is None:
        r.row(FAIL, "User-data export from the copy", f"exit {code}: {tail(out)}")
    else:
        data = json.loads(export.read_text(encoding="utf-8"))
        want = ("saved_briefs", "keyword_evidence", "opportunities", "keyword_lists")
        kinds = [k for k in want if k in data.get("data", {})]
        r.row(PASS if data.get("version") == 3 and len(kinds) == len(want) else FAIL, "User-data export (version 3)",
              f"version {data.get('version')}; includes saved briefs, keyword evidence, opportunities and "
              "keyword lists" if len(kinds) == len(want) else f"version {data.get('version')}; missing sections")
        code, out = cli(["import-user-data", str(export), "--dry-run"], env=env)
        r.row(PASS if code == 0 else FAIL, "Dry-run import of that export into the same copy",
              tail(out, 3) if code == 0 else f"exit {code}: {tail(out)}")

    code, out = cli(["providers"], env=env)
    r.row(PASS if code == 0 else FAIL, "Research providers listed", "see the provider lines below" if code == 0
          else f"exit {code}: {tail(out)}")
    for ln in out.splitlines()[:20]:
        if ln.strip():
            r.say("    " + ln.rstrip())

    code, out = run([python_exe(), str(ROOT / "scripts" / "acceptance.py"), "--db", str(copy)], env=env)
    r.row(PASS if code == 0 else FAIL, "Acceptance walk on the copy", "stage lines below" if code == 0
          else f"exit {code}")
    for ln in out.splitlines():
        if ln.startswith(("[", "  [", "==", "Group", "  ")) and ln.strip():
            r.say("    " + ln.rstrip())

    try:
        ok, detail = retention_preview(copy, tmp)
        r.row(PASS if ok else FAIL, "30-day rule preview on a temporary copy", detail)
    except Exception as exc:
        r.row(FAIL, "30-day rule preview on a temporary copy", f"{type(exc).__name__}: {exc}")
    try:
        r.row(PASS, "Backup clean-up preview", backup_prune_preview())
    except Exception as exc:
        r.row(FAIL, "Backup clean-up preview", f"{type(exc).__name__}: {exc}")

    after = src.stat().st_mtime_ns
    r.row(PASS if after == before else FAIL, "Your database was not changed by stages 1-3",
          "file unchanged" if after == before else "the file's modified time changed (another program, "
          "such as an open dashboard or the scheduled task, may have written it)")
    return env


# ---- stage 4 -----------------------------------------------------------------------------------------
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(url: str, timeout: int = 60) -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(url), timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa: BLE001 - connection refused while starting, etc.
        return 0


def stage_pages(r: Report, env: dict) -> None:
    r.stage("Stage 4. Dashboard pages, served from the temporary copy")
    from backend.app.ui import NAV
    port = _free_port()
    full_env = dict(os.environ)
    full_env.update(env)
    proc = subprocess.Popen([python_exe(), "-m", "backend.app.cli", "serve", "--port", str(port)], cwd=ROOT,
                            env=full_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(60):
            if _get(base + "/privacy", timeout=2) == 200:
                break
            time.sleep(1)
        else:
            r.row(FAIL, "Start the dashboard on the copy", "it did not answer within 60 s")
            return
        req = urllib.request.Request(base + "/ui/privacy/accept", data=b"", method="POST",
                                     headers={"Origin": base, "Content-Type": "application/x-www-form-urlencoded"})
        try:
            urllib.request.urlopen(req, timeout=30)
        except urllib.error.HTTPError:
            pass  # a redirect after accepting is fine; the copy now has the acceptance
        paths = [p for p, _ in NAV] + ["/privacy", "/start"]
        bad = []
        for p in dict.fromkeys(paths):
            code = _get(base + p)
            if code != 200:
                bad.append(f"{p} ({code})")
        r.row(PASS if not bad else FAIL, f"{len(dict.fromkeys(paths))} pages load",
              "every page answered 200" if not bad else "failed: " + ", ".join(bad))
        r.row(NOT_YET, "Pages looked at in your browser",
              "open them yourself after stage 5 (cli serve); this check reads status codes only")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()


# ---- stages 5-7: only behind a switch ----------------------------------------------------------------
def stage_migrate(r: Report) -> None:
    r.stage("Stage 5. Back up, then migrate YOUR database (you asked with --migrate)")
    code, out = cli(["backup"])
    r.row(PASS if code in (0, 2) else FAIL, "cli backup (backup first, then any migration)", tail(out, 4))
    code, out = cli(["restore-test"])
    r.row(PASS if code == 0 else FAIL, "Restore test of the new backup", tail(out, 3))


def stage_live(r: Report, query: str | None) -> None:
    r.stage("Stage 6. Live check against YouTube (you asked with --live-check; uses quota)")
    args = ["live-check", "--no-seed"]  # never --restart: Day 1 stays as it is
    if query:
        args += ["--query", query]
    code, out = cli(args, timeout=3600)
    status = {0: PASS, 2: FAIL, 4: NOT_YET}.get(code, FAIL)
    detail = {0: "every check passed", 2: "some checks failed: see the [FAIL] lines",
              4: "nothing was run now (Day 2 needs 20+ hours after Day 1 and a later local day; the Day lines below say when)"}.get(code, f"could not run (exit {code})")
    r.row(status, "Live check", detail)
    if code not in (0, 2, 4):
        r.say("    last lines (check them for anything private before pasting): " + tail(out, 4))
    for ln in out.splitlines():
        if ln.lstrip().startswith(("[PASS]", "[FAIL]", "[SKIP]", "[WARN]", "Day ")):
            r.say("    " + ln.rstrip())


def stage_daily(r: Report) -> None:
    r.stage("Stage 7. One manual daily run (you asked with --daily-run; writes your database, uses quota)")
    code, out = cli(["backup"])
    if code not in (0, 2):
        r.row(FAIL, "Backup before the daily run", f"exit {code}; the daily run was not started")
        return
    r.row(PASS, "Backup before the daily run", tail(out, 2))
    code, out = cli(["daily"], timeout=7200)
    if code == 0:
        state = load_state()
        state["daily_run_passed"] = f"{datetime.now():%Y-%m-%d %H:%M}"
        save_state(state)
    r.row({0: PASS, 2: FAIL, 3: NOT_YET}.get(code, FAIL), "Daily run",
          {0: "succeeded", 2: "partial (quota stop or some channels failed)",
           3: "another run was in progress"}.get(code, f"failed (exit {code})"))
    code, out = cli(["daily", "--check"])
    r.row(INFO, "Today's runs", tail(out, 3))


def stage_reminders(r: Report, args, state: dict) -> None:
    r.stage("Still to do by hand")
    if state.get("daily_run_passed"):
        r.row(NOT_YET, "Task Scheduler", f"a manual daily run passed on {state['daily_run_passed']}; you can now "
              "register it: .\\scripts\\register_task.ps1 -Time \"09:15\" -RetryTimes \"13:30\",\"19:00\"")
    else:
        if not args.daily_run:
            r.row(NOT_YET, "Manual daily run", "run again with -DailyRun when you're ready (uses quota)")
        r.row(NOT_YET, "Task Scheduler", "blocked until a manual daily run passes; don't register it yet")
    r.row(NOT_YET, "MCP in Claude", "ask Claude to list research groups and get one research workflow")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Staged validation; read-only unless you add a switch.")
    ap.add_argument("--skip-tests", action="store_true", help="skip pytest (stage 2)")
    ap.add_argument("--migrate", action="store_true", help="stage 5: back up, then migrate your real database")
    ap.add_argument("--live-check", action="store_true", help="stage 6: live check (Day 2); uses quota")
    ap.add_argument("--query", help="search for the live check (default: your first saved search)")
    ap.add_argument("--daily-run", action="store_true", help="stage 7: one manual daily run; uses quota")
    ap.add_argument("--out", help="where to save the report (default logs\\validation-<date>-<time>.txt)")
    ap.add_argument("--no-save", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    out = None if args.no_save else Path(args.out) if args.out else \
        ROOT / "logs" / f"validation-{datetime.now():%Y%m%d-%H%M}.txt"
    r = Report(out)
    mode = [m for m, on in (("migrate", args.migrate), ("live check", args.live_check),
                            ("daily run", args.daily_run)) if on]
    r.say(f"yt_niches validation, {datetime.now():%Y-%m-%d %H:%M} local time")
    r.say("Mode: " + ("read-only" if not mode else "read-only stages, then " + ", ".join(mode)))
    r.say("Mocked tests and page status codes are not live validation; stages 6-7 are the live part.")

    stamp = f"{datetime.now():%Y%m%d-%H%M}"
    src = real_db_path()
    fp_before = fingerprint(src) if src is not None and src.exists() else None
    if fp_before is not None:
        r.row(INFO, "SHA-256 of your database before", describe_fingerprint(fp_before))
    stage_setup(r)
    if not args.skip_tests:
        stage_tests(r, ROOT / "logs", stamp)
    with tempfile.TemporaryDirectory(prefix="yti-validate-", ignore_cleanup_errors=True) as tmp:
        env = stage_copy(r, Path(tmp))
        if env is not None:
            stage_pages(r, env)
    if fp_before is not None:
        fp_after = fingerprint(src)
        same = fp_after == fp_before
        r.row(PASS if same else FAIL, "SHA-256 of your database after stages 1-4",
              describe_fingerprint(fp_after) + (" (same as before)" if same else
              " (CHANGED: another program, such as an open dashboard or the scheduled task, wrote to it)"))

    # Writing or quota-using stages run only when every read-only check passed.
    blockers = list(r.failed_rows)
    if args.skip_tests and (args.migrate or args.live_check or args.daily_run):
        last = load_state().get("tests_passed_commit")
        head = run(["git", "rev-parse", "--short", "HEAD"])[1].strip()
        if last != head:
            blockers.append(f"pytest has not passed on this commit ({head}); run once without -SkipTests")
    elif not args.skip_tests and not blockers:
        state = load_state()
        state["tests_passed_commit"] = run(["git", "rev-parse", "--short", "HEAD"])[1].strip()
        save_state(state)

    def gate(title: str) -> bool:
        if blockers:
            r.stage(title)
            r.row(NOT_YET, title.split(". ", 1)[-1], "not started, because these need fixing first: "
                  + "; ".join(blockers))
            return False
        return True

    if args.migrate and gate("Stage 5. Back up, then migrate YOUR database"):
        stage_migrate(r)
        blockers += [n for n in r.failed_rows if n not in blockers]
    if args.live_check and gate("Stage 6. Live check"):
        stage_live(r, args.query)
    if args.daily_run and gate("Stage 7. Manual daily run"):
        stage_daily(r)
    stage_reminders(r, args, load_state())

    c = r.counts
    r.say("")
    r.say(f"Result: {c[PASS]} PASS, {c[FAIL]} FAIL, {c[NOT_YET]} NOT YET")
    if r.failed_rows:
        r.say("FAIL lines: " + "; ".join(r.failed_rows))
    if out is not None:
        r.say(f"Saved to {out} (credentials are redacted). Paste that file's text back.")
    r.save()
    return 1 if c[FAIL] else 0


if __name__ == "__main__":
    sys.exit(main())
