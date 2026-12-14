"""Bring the database to the latest Alembic revision."""
from __future__ import annotations

from alembic import command
from alembic.config import Config

from .config import REPO_ROOT


def upgrade_to_head() -> None:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "database" / "migrations"))
    cfg.attributes["skip_logging_config"] = True
    command.upgrade(cfg, "head")
