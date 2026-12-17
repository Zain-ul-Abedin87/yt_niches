"""Regression tests for the failures seen on the owner's Windows PC on 17 Dec (commit 6e855e2):

1. The test suite read the owner's own .env, so an AI switch or budget there changed what /assistant showed.
2. ai_finops.locked() crashed with PermissionError (Errno 13) when two threads raced on the lock file.
3. The browser suite counted buttons inside a folded <details> section as "empty text" buttons.
4. Demo topic videos had no thumbnail, so the Video Lab thumbnail check could not pass.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest

from backend.app import config as C
from backend.app.config import Settings
from backend.app.services import ai_finops as F
from backend.tests.test_e2e_browser_script import _load


def test_the_suite_never_reads_the_owners_env_file():
    assert os.environ.get("YTI_ENV_FILE") == ""
    assert Settings.model_config["env_file"] is None


def test_env_file_choice(monkeypatch, tmp_path):
    monkeypatch.delenv("YTI_ENV_FILE", raising=False)
    assert C._env_file() == C.REPO_ROOT / ".env"           # the app still reads .env by default
    monkeypatch.setenv("YTI_ENV_FILE", "")
    assert C._env_file() is None
    other = tmp_path / "other.env"
    monkeypatch.setenv("YTI_ENV_FILE", str(other))
    assert C._env_file() == other


def test_an_env_file_with_claude_on_does_not_leak_into_settings(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("YTI_AI_ASSISTANT_ENABLED=true\nYTI_AI_DAILY_LIMIT_USD=0.5\n", encoding="utf-8")
    monkeypatch.delenv("YTI_AI_ASSISTANT_ENABLED", raising=False)
    monkeypatch.delenv("YTI_AI_DAILY_LIMIT_USD", raising=False)
    read = Settings(_env_file=env)
    assert read.ai_assistant_enabled is True                  # proves the file would change Settings
    assert Settings().ai_assistant_enabled is False           # ...but the suite's default reads no file


def test_lock_waits_through_windows_permission_errors(tmp_path, monkeypatch):
    s = Settings(ai_state_dir=str(tmp_path / "ai"), _env_file=None)
    real_open = os.open
    calls = {"n": 0}

    def flaky_open(path, flags, *a):
        if str(path).endswith(".lock") and calls["n"] < 3:
            calls["n"] += 1
            raise PermissionError(13, "Permission denied")     # what Windows raised in his run
        return real_open(path, flags, *a)

    monkeypatch.setattr(F.os, "open", flaky_open)
    with F.locked(s, wait=2.0):
        pass
    assert calls["n"] == 3
    assert not (Path(s.ai_state_dir) / ".lock").exists()


def test_lock_still_gives_up_with_busy_when_permission_never_clears(tmp_path, monkeypatch):
    s = Settings(ai_state_dir=str(tmp_path / "ai"), _env_file=None)

    def always_denied(path, flags, *a):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(F.os, "open", always_denied)
    with pytest.raises(F.Busy):
        with F.locked(s, wait=0.2):
            pass


def test_lock_lets_only_one_thread_in_at_a_time(tmp_path):
    s = Settings(ai_state_dir=str(tmp_path / "ai"), _env_file=None)
    inside, most, errors = [0], [0], []
    guard = threading.Lock()

    def work():
        try:
            for _ in range(20):
                with F.locked(s, wait=10.0):
                    with guard:
                        inside[0] += 1
                        most[0] = max(most[0], inside[0])
                    with guard:
                        inside[0] -= 1
        except Exception as exc:  # noqa: BLE001 - any error is a failure here
            errors.append(repr(exc))

    ts = [threading.Thread(target=work) for _ in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert errors == [] and most[0] == 1


def test_button_check_skips_buttons_inside_folded_sections():
    js = _load().BUTTON_CONTRAST_JS
    assert 'details:not([open])' in js and 'closest("summary")' in js
    assert "!el.offsetParent" in js                             # the older hidden-element rule stays


def test_demo_topic_videos_have_local_thumbnails(tmp_path):
    import sqlite3
    from backend.tests.demo_data import DEMO_THUMBNAIL, make_demo_db
    db = tmp_path / "demo.db"
    make_demo_db(db)
    rows = sqlite3.connect(db).execute(
        "SELECT thumbnail_url FROM videos WHERE youtube_video_id LIKE 'demotopic%'").fetchall()
    assert rows and all(r[0] == DEMO_THUMBNAIL for r in rows)
    assert DEMO_THUMBNAIL.startswith("data:image/svg+xml,")     # no request leaves the computer
