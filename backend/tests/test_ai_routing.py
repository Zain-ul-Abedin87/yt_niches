"""Model routing, per-size token limits and the owner's AI settings page (17 Dec routing directive).

Every Claude call here goes to a FAKE client. Nothing contacts Anthropic or spends money.
"""
from __future__ import annotations

import json

import pytest

from backend.app.services import ai_assistant as AI
from backend.app.services import ai_finops as F
from backend.tests.test_ai_assistant import NOW, FakeClient, ui_env  # noqa: F401  (fixture)
from backend.tests.test_ai_review_fixes import _ctx, _on, no_wait, sdk  # noqa: F401  (fixtures)
from backend.tests.test_tester_access import tester_env  # noqa: F401  (fixture)


def test_defaults_match_the_owner_directive(tmp_path):
    s = _on(tmp_path)
    assert F.model_for(s, "economy") == "claude-haiku-5-5" and F.effort_for(s, "economy") == "low"
    assert F.model_for(s, "standard") == "claude-sonnet-5-5" and F.effort_for(s, "standard") == "medium"
    assert not s.ai_allow_premium and s.ai_daily_limit_usd == 5.0 and s.ai_monthly_limit_usd == 20.0
    assert s.ai_max_concurrent == 1 and s.ai_cache_hours == 72
    sizes = {z: (getattr(s, f"ai_{z}_input_tokens"), getattr(s, f"ai_{z}_output_tokens")) for z in F.SIZES}
    assert sizes == {"simple": (1500, 500), "standard": (3000, 1200), "advanced": (6000, 2500)}
    # any task not listed is economy (Haiku 5.5) with the simple limits
    assert F.task_tier(s, "classify_keywords") == "economy" and F.max_output(s, "classify_keywords") == 500
    assert "xhigh" not in F.EFFORTS and "max" not in F.EFFORTS


def test_routing_is_deterministic_and_never_steps_up(tmp_path):
    s = _on(tmp_path)
    picks = {F.route(s, "brief", 1200, NOW).model for _ in range(5)}
    assert picks == {"claude-sonnet-5-5"}
    assert F.route(s, "summary", 300, NOW).model == "claude-haiku-5-5"
    # opus is only a premium-tier model; no other tier may be set to it
    for tier in ("economy", "standard"):
        assert "claude-opus-5-5" not in F.TIER_MODELS[tier]


def test_disabled_task_sends_nothing(session, client, fake, tmp_path, sdk):
    from backend.tests.test_research_brief import _setup
    _setup(session, client, fake)
    s = _on(tmp_path)
    assert F.save_admin(s, {"model_standard": "claude-sonnet-5-5"}) == []   # every task box unticked: all off
    fc = FakeClient()
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert fc.calls == [] and r.provider == "rules" and "switched off on the AI settings page" in r.note
    with pytest.raises(F.BudgetError, match="switched off"):
        F.route(F.effective(s), "brief", 1000, NOW)


def test_admin_overrides_are_checked_and_can_only_lower_budgets(tmp_path):
    s = _on(tmp_path)
    ok = {"task_brief": "on", "model_standard": "claude-haiku-5-5", "effort_standard": "low",
          "ai_advanced_output_tokens": "3500", "daily_limit_usd": "0.40", "monthly_limit_usd": "4"}
    assert F.save_admin(s, ok) == []
    e = F.effective(s)
    assert F.model_for(e, "standard") == "claude-haiku-5-5" and F.effort_for(e, "standard") == "low"
    assert F.max_output(e, "brief") == 3500 and e.ai_daily_limit_usd == 0.40 and e.ai_monthly_limit_usd == 4.0
    bad = {"task_brief": "on", "model_standard": "claude-opus-5-5", "effort_economy": "max",
           "daily_limit_usd": "9", "ai_simple_output_tokens": "999999"}
    problems = F.save_admin(s, bad)
    assert len(problems) == 4 and any("can't raise it" in p for p in problems)
    assert F.effective(s).ai_daily_limit_usd == 0.40          # nothing from the bad form was stored
    # a hand-edited file can't get past the same limits either
    (tmp_path / "ai" / "admin.json").write_text(json.dumps(
        {"model_standard": "claude-opus-5-5", "daily_limit_usd": 50, "ai_advanced_output_tokens": 99999,
         "allow_premium": True}), encoding="utf-8")
    e = F.effective(s)
    assert F.model_for(e, "standard") == "claude-sonnet-5-5" and e.ai_daily_limit_usd == 5.0
    assert F.max_output(e, "brief") == s.ai_max_output_tokens and not e.ai_allow_premium  # no approval stamp
    F.reset_admin(s)
    assert F.effective(s) is s


def test_opus_page_can_never_turn_it_on(tmp_path):
    """Audit F3 / owner rule "Keep Claude Opus disabled": .env is the only switch; the page can only turn it off."""
    s = _on(tmp_path)
    for form in ({"allow_premium": "on"}, {"allow_premium": "on", "premium_confirm": "APPROVE OPUS"}):
        problems = F.save_admin(s, dict(form, task_brief_deep="on"))
        assert any("can't turn it on" in p for p in problems)
        assert not F.effective(s).ai_allow_premium
    # a hand-edited approval stamp doesn't turn it on either
    (tmp_path / "ai").mkdir(exist_ok=True)
    (tmp_path / "ai" / "admin.json").write_text(json.dumps(
        {"allow_premium": True, "premium_approved_at": NOW.isoformat()}), encoding="utf-8")
    e = F.effective(s)
    assert not e.ai_allow_premium
    with pytest.raises(F.BudgetError, match="Opus"):
        F.route(e, "brief_deep", 2000, NOW)
    F.reset_admin(s)


def test_opus_allowed_in_env_and_page_can_switch_it_off(tmp_path):
    s = _on(tmp_path, ai_allow_premium=True)
    assert F.save_admin(s, {"allow_premium": "on", "task_brief_deep": "on", "task_brief": "on"}) == []
    e = F.effective(s)
    assert e.ai_allow_premium and F.route(e, "brief_deep", 2000, NOW).model == "claude-opus-5-5"
    assert F.route(e, "brief", 2000, NOW).model == "claude-sonnet-5-5"   # never for the ordinary brief
    assert F.save_admin(s, {"task_brief": "on"}) == [] and not F.effective(s).ai_allow_premium  # unticking


def test_effort_and_limits_reach_the_request(tmp_path, sdk):
    s = _on(tmp_path)
    F.save_admin(s, {"task_brief": "on", "effort_standard": "high", "ai_advanced_output_tokens": "4000"})
    fc = FakeClient()
    AI.claude_brief(F.effective(s), _ctx(), client=fc, now=NOW)
    assert fc.calls[0]["output_config"]["effort"] == "high" and fc.calls[0]["max_tokens"] == 4000


def test_usage_summary_by_model_task_and_user(tmp_path, sdk):
    s = _on(tmp_path)
    assert F.usage_summary(s, NOW)["haiku_share"] is None        # no calls yet: no made-up share
    AI.claude_brief(s, _ctx(), client=FakeClient(), now=NOW)
    AI.claude_brief(s, _ctx(), client=FakeClient(), now=NOW)     # reused from the cache
    u = F.usage_summary(s, NOW)
    assert u["by_model"]["claude-sonnet-5-5"]["calls"] == 1 and u["by_model"]["claude-sonnet-5-5"]["cache_hits"] == 1
    assert u["by_task"]["brief"]["cost_usd"] == pytest.approx(u["cost_usd"])
    assert u["by_user"]["owner"]["calls"] == 1 and u["haiku_share"] == 0.0
    assert u["recent"][0]["status"] == "cache hit"


def test_ai_settings_page_shows_and_saves(session, client, fake, monkeypatch, ui_env, tmp_path):
    from backend.tests.test_opportunity_evidence import _tc
    tc = _tc(client, monkeypatch)
    r = tc.get("/ai-admin")
    assert r.status_code == 200 and "claude-haiku-5-5" in r.text and "YTI_AI_ALLOW_PREMIUM=true" in r.text
    assert "No AI requests yet" in r.text
    r = tc.post("/ui/ai-admin", data={"task_brief": "on", "daily_limit_usd": "0.50"}, follow_redirects=False)
    assert r.status_code == 303 and json.loads((tmp_path / "ai" / "admin.json").read_text())["daily_limit_usd"] == 0.5
    r = tc.post("/ui/ai-admin", data={"daily_limit_usd": "9"})
    assert r.status_code == 200 and "Not saved" in r.text
    r = tc.post("/ui/ai-admin", data={"reset": "yes"}, follow_redirects=False)
    assert r.status_code == 303 and not (tmp_path / "ai" / "admin.json").exists()


def test_testers_cannot_open_or_change_ai_settings(session, client, fake, monkeypatch, tester_env, ui_env, tmp_path):
    from backend.tests.test_tester_access import TUNNEL, _auth, _client
    tc = _client(client, monkeypatch, TUNNEL)
    assert tc.get("/ai-admin", headers=_auth()).status_code == 403
    assert tc.post("/ui/ai-admin", data={"daily_limit_usd": "0"}, headers=_auth()).status_code == 403
    assert not (tmp_path / "ai" / "admin.json").exists()


def test_smoke_script_free_step_and_cap(tmp_path, sdk):
    import importlib.util
    from types import SimpleNamespace
    spec = importlib.util.spec_from_file_location(
        "smoke", __import__("pathlib").Path(__file__).resolve().parents[2] / "scripts" / "ai_smoke_test.py")
    smoke = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(smoke)
    s = _on(tmp_path)

    class Models:
        def retrieve(self, m):
            if m == "claude-opus-5-5":
                raise PermissionError("no")
            return SimpleNamespace(display_name=m)
    fc = FakeClient()
    fc.models = Models()
    rows = smoke.check_models(s, fc)
    assert [r["available"] for r in rows] == [True, True, False] and fc.calls == []   # free step sends no brief
    # the cap is checked before anything is sent
    assert smoke.paid_brief(s, fc, 0.001)["sent"] is False and fc.calls == []
    res = smoke.paid_brief(s, fc, 0.25)
    assert res["sent"] and res["cost_usd"] <= res["worst_case_usd"] <= 0.25 and len(fc.calls) == 1
    assert smoke.HARD_CAP_USD == 0.25
