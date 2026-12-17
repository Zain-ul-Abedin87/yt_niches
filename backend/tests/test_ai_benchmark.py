"""The free AI benchmark: works on a COPY of the database, makes no AI or YouTube call, labels measured,
estimate and projection apart. MOCKED data from the test fixtures; no network."""
from __future__ import annotations

import importlib.util
import json
import sqlite3

from backend.app.config import REPO_ROOT, get_settings
from backend.tests.test_research_brief import _setup

_spec = importlib.util.spec_from_file_location("ai_benchmark", REPO_ROOT / "scripts" / "ai_benchmark.py")
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)


def test_benchmark_runs_on_a_copy_with_zero_ai_calls(session, client, fake, engine, tmp_path, monkeypatch, capsys):
    import backend.app.main as main_mod
    import backend.app.ui as ui
    from backend.app.services import ai_assistant as AI
    _setup(session, client, fake)
    src = tmp_path / "src.db"
    raw = engine.raw_connection()
    dst = sqlite3.connect(src)
    raw.driver_connection.backup(dst)
    dst.close()
    raw.close()
    before = src.read_bytes()
    # registered here so the benchmark's own environment changes are undone after the test
    for k, v in (("YTI_DATABASE_URL", f"sqlite:///{src.as_posix()}"), ("YTI_AI_STATE_DIR", str(tmp_path / "real-ai")),
                 ("YTI_AI_ASSISTANT_ENABLED", "false"), ("YTI_AI_PROVIDER", "rules"),
                 ("YTI_ANTHROPIC_API_KEY", ""), ("YTI_YOUTUBE_API_KEY", ""), ("YTI_TESTER_PASSWORD", "")):
        monkeypatch.setenv(k, v)
    for mod, name in ((ui, "build_client"), (main_mod, "build_client"), (AI, "make_client")):
        monkeypatch.setattr(mod, name, getattr(mod, name))
    try:
        assert B.main(["--db", str(src), "--repeats", "2", "--json", "--briefs-per-user", "2",
                       "--cache-hit-rate", "0.25"]) == 0
    finally:
        get_settings.cache_clear()
    rep = json.loads(capsys.readouterr().out)
    assert src.read_bytes() == before  # the original is never written
    m = rep["measured"]
    assert m["copy_used"] and m["ai_calls_during_benchmark"] == 0
    assert {t["task"] for t in m["tasks"]} == {t[0] for t in B.TASKS}
    assert all(t["status"] == [200] and t["ai_calls"] == 0 for t in m["tasks"]), m["tasks"]
    mcp = {t["tool"]: t for t in m["mcp_answers"]}
    bad = {k: v for k, v in mcp.items() if not (v.get("ok") and v["bytes"] > 0)}
    assert set(mcp) == set(B.MCP_TOOLS) and not bad, bad
    e = rep["estimate"]
    assert e["group"] == "firearms-survival" and e["input_tokens_estimate"] > 0
    assert e["output_tokens_low"] < e["output_tokens_high"]
    assert set(e["cost_per_brief"]) == {"claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"}
    rows = rep["projection"]["rows"]
    assert [r["daily_users"] for r in rows] == [10, 100, 500, 1000]
    assert rows[0]["api_calls_per_month"] == int(10 * 2 * 30 * 0.75)
