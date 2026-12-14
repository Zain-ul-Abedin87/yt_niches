"""Structured (JSON-lines) logging to stdout and logs/yti-YYYY-MM-DD.log (30-day retention)."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from .config import REPO_ROOT


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        extra = getattr(record, "data", None)
        if extra:
            payload["data"] = extra
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def purge_old_logs(log_dir, retention_days: int = 30) -> int:
    """Logs quote channel/video titles, which are API data (III.E.4.d)."""
    cutoff = datetime.now(timezone.utc).date().toordinal() - retention_days
    removed = 0
    for f in log_dir.glob("yti-*.log"):
        try:
            day = datetime.strptime(f.stem[4:], "%Y-%m-%d").date()
        except ValueError:
            continue
        if day.toordinal() <= cutoff:  # the file of day -30 can already hold 30-day-old lines
            try:
                f.unlink(missing_ok=True)
            except OSError:  # Windows: still open in a long-running dashboard; next run retries
                continue
            removed += 1
    return removed


def configure_logging(level: str = "INFO", retention_days: int = 30) -> None:
    root = logging.getLogger()
    if getattr(root, "_yti_configured", False):
        return
    root.setLevel(level.upper())
    fmt = JsonFormatter()
    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    root.addHandler(stream)
    log_dir = REPO_ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    # One file per UTC day (no rename-on-rollover, which fails on Windows when
    # the dashboard and the scheduled job hold the file open at the same time).
    purge_old_logs(log_dir, retention_days)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    file_handler = logging.FileHandler(log_dir / f"yti-{today}.log", encoding="utf-8")
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
    # httpx logs full request URLs at INFO, which include ?key=<API key>.
    # Alembic logs two INFO lines on every command even when there is nothing to migrate,
    # which buries the output people paste back. Warnings and errors still show.
    for noisy in ("httpx", "httpcore", "httpx2", "alembic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    root._yti_configured = True  # type: ignore[attr-defined]
