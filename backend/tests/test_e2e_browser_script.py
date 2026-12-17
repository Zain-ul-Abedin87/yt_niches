"""Guards for scripts/e2e_browser.py, the real-browser suite run on the owner's PC.

These are not browser tests: they only make sure the suite stays in step with the app (filter names,
pages, tables) and never points at the owner's own database. The browser run itself is
scripts/e2e_browser.py and needs Chromium.
"""
import importlib.util
import inspect
import sqlite3
from pathlib import Path

from backend.app import ui
from backend.tests.demo_data import make_demo_db

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "e2e_browser.py"


def _load():
    spec = importlib.util.spec_from_file_location("e2e_browser", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_filter_the_suite_uses_is_a_real_emerging_parameter():
    mod = _load()
    params = set(inspect.signature(ui.emerging).parameters)
    used = {k for _, p in mod.EMERGING_FILTERS for k in p}
    assert used <= params, used - params
    status_choices = {p["status"] for _, p in mod.EMERGING_FILTERS if "status" in p}
    assert status_choices <= {"discovered", "reviewed", "tracked", "ignored"}


def test_suite_sql_matches_the_schema(tmp_path):
    db = tmp_path / "demo.db"
    make_demo_db(db)
    mod = _load()
    rows = mod.db_rows(db, "SELECT c.title FROM channels c JOIN channel_group_links gc ON gc.channel_id = c.id "
                           "JOIN research_groups g ON g.id = gc.group_id WHERE g.slug = 'firearms-survival'")
    assert rows
    assert mod.db_rows(db, "SELECT COUNT(*) FROM keyword_lists WHERE name = ?", ("x",)) == [(0,)]
    assert mod.db_rows(db, "SELECT id FROM channels WHERE is_owned = 1")


def test_suite_opens_the_database_read_only(tmp_path):
    db = tmp_path / "demo.db"
    make_demo_db(db)
    mod = _load()
    try:
        mod.db_rows(db, "DELETE FROM keyword_lists")
    except sqlite3.OperationalError as exc:
        assert "readonly" in str(exc).replace(" ", "").lower()
    else:
        raise AssertionError("the suite's database reader could write")


def test_suite_starts_the_dashboard_without_the_owners_settings(tmp_path, monkeypatch):
    mod = _load()
    seen = {}

    class FakePopen:
        def __init__(self, cmd, cwd, env, stdout, stderr):
            seen.update(env=env, cmd=cmd)

        def poll(self):
            return None

        def terminate(self):
            pass

    monkeypatch.setenv("YTI_YOUTUBE_API_KEY", "owner-key-must-not-leak")
    monkeypatch.setenv("YTI_DATABASE_URL", "sqlite:///data/yti.db")
    monkeypatch.setattr(mod.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(mod.urllib.request, "urlopen", lambda *a, **k: None)
    mod.start_server(tmp_path / "demo.db", 1, tmp_path / "s.log")
    env = seen["env"]
    assert env["YTI_YOUTUBE_API_KEY"] == ""
    assert env["YTI_DATABASE_URL"].endswith("demo.db") and "yti.db" not in env["YTI_DATABASE_URL"]
    assert env["YTI_AI_ASSISTANT_ENABLED"] == "false" and env["YTI_ANTHROPIC_API_KEY"] == ""
    assert not any(k.startswith("YTI_TESTER") for k in env)


def test_every_menu_page_is_in_the_suite():
    mod = _load()
    src = SCRIPT.read_text(encoding="utf-8")
    assert "check_pages(run, browser, NAV)" in src
    assert len(ui.NAV) >= 25
    assert mod.WIDTHS == {"desktop": 1280, "phone": 375}


def test_group_picks_wait_and_never_hit_the_page_wide_picker():
    """First real browser run (owner's PC, dcbeb90): a bare select[name=group] matched the page-wide
    picker, whose change submits a form; and a goto right after picking a group cut that post off."""
    import re as _re
    src = SCRIPT.read_text(encoding="utf-8")
    assert not _re.search(r'select_option\(\s*"select\[name=group\]"', src)
    assert 'ASSISTANT_GROUP = "#content select[name=group]"' in src
    body = src.split("def pick_group", 1)[1].split("\ndef ", 1)[0]
    assert "expect_navigation" in body
    assert src.count('select_option("#group-select"') == 1  # only inside pick_group


def test_suite_checks_primary_button_contrast_in_both_themes():
    mod = _load()
    src = inspect.getsource(mod.check_button_contrast)
    assert '"light", "dark"' in src and "4.5" in src and "empty text" in src
    assert "check_button_contrast(run, browser, NAV)" in inspect.getsource(mod.main)


def test_theme_link_colour_never_outranks_button_colours():
    """A theme rule on bare links must not beat .btn.primary (0,2,0): that hid the Overview "New search" text
    in dark mode, accent text on an accent fill. Wrapping the theme part in :where() keeps it at (0,0,1)."""
    import re
    css = (Path(__file__).resolve().parents[1] / "app" / "static" / "app.css").read_text(encoding="utf-8")
    for rule in re.findall(r"([^{}]+)\{[^{}]*\bcolor\s*:", css):
        for sel in rule.split(","):
            sel = sel.strip()
            if "data-theme" in sel and re.search(r"(^|\s)a(:[\w-]+)*$", sel):
                assert sel.startswith(":where("), f"theme link rule outranks button colours: {sel}"


def test_suite_runs_the_research_journeys_against_names_the_demo_database_has(tmp_path):
    """The browser run includes the one-input research journeys, and every channel name they look for
    or rule out exists in the demo database (so a journey can't pass by matching nothing)."""
    mod = _load()
    assert "check_research_journeys" in inspect.getsource(mod.main)
    db = tmp_path / "demo.db"
    make_demo_db(db)
    titles = {t for (t,) in mod.db_rows(db, "SELECT title FROM channels")}
    names = {n for _, _, must, must_not in mod.RESEARCH_JOURNEYS for n in must + must_not if n.startswith("Demo")}
    assert names and all(any(t.startswith(n) for t in titles) for n in names), names
    journeys = {j.split()[0] for j, *_ in mod.RESEARCH_JOURNEYS}
    assert journeys >= {"A", "B", "C", "D", "E"}
