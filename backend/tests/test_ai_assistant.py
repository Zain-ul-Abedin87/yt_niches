"""AI Research Assistant: off by default, key never shown, spend caps checked before sending, rules fallback,
no YouTube data to the API unless allowed, every brief checked for promises and copied titles.

All Claude API calls here go to a FAKE client. Nothing in this file contacts Anthropic or spends money.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.app.config import Settings
from backend.app.services import ai_assistant as AI
from backend.tests.test_research_brief import _setup
from backend.tests.test_tester_access import tester_env  # noqa: F401  (fixture)

KEY = "sk-ant-test-NOT-A-REAL-KEY-123456"
NOW = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)


def _settings(tmp_path, **kw) -> Settings:
    base = dict(ai_state_dir=str(tmp_path / "ai"), _env_file=None)
    base.update(kw)
    return Settings(**base)


def _on(tmp_path, **kw) -> Settings:
    return _settings(tmp_path, ai_assistant_enabled=True, ai_provider="anthropic", anthropic_api_key=KEY, **kw)


def _good_brief(**over) -> dict:
    b = {"topic_summary": "Choosing a first lever gun.", "audience": "New owners you described.",
         "problem": "Which caliber to start with.", "coverage": "The context shows no coverage data.",
         "angles": ["Caliber choice", "Sights", "Care"],
         "titles": [f"Original title number {w}" for w in ("one", "two", "three", "four", "five", "six", "seven")],
         "hooks": [f"Hook {i}" for i in range(7)], "thumbnail_concepts": ["Rifle on a plain table"],
         "limitations": ["Thin context."], "next_actions": ["Run the saved search."]}
    b.update(over)
    return b


class FakeClient:
    def __init__(self, brief=None, stop="end_turn", exc=None, tokens=(1000, 2000)):
        self.calls = []
        self._brief, self._stop, self._exc, self._tokens = brief, stop, exc, tokens
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        if self._exc:
            raise self._exc
        return SimpleNamespace(
            stop_reason=self._stop, model=kw["model"],
            usage=SimpleNamespace(input_tokens=self._tokens[0], output_tokens=self._tokens[1]),
            content=[SimpleNamespace(type="thinking", thinking=""),
                     SimpleNamespace(type="text", text=json.dumps(self._brief or _good_brief()))])


@pytest.fixture
def sdk(monkeypatch):
    monkeypatch.setattr(AI, "sdk_installed", lambda: True)


def test_off_by_default_and_uses_rules(session, client, fake, tmp_path):
    _setup(session, client, fake)
    s = _settings(tmp_path)
    st = AI.status(s, NOW)
    assert not s.ai_assistant_enabled and s.ai_provider == "rules" and not s.ai_share_youtube_data
    assert st.active_provider == "rules" and any("off" in g for g in st.closed_gates)
    fc = FakeClient()
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert fc.calls == [] and r.provider == "rules" and "rules" in r.note
    assert not AI.usage_rows(s)


def test_key_never_in_repr_or_status(tmp_path, sdk):
    s = _on(tmp_path)
    assert KEY not in repr(s) and KEY not in str(s)
    st = AI.status(s, NOW)
    assert st.key_present and KEY not in repr(st)
    assert st.claude_ready


def test_rules_brief_has_all_sections_seven_titles_and_passes_checks(session, client, fake, tmp_path):
    _setup(session, client, fake)
    r = AI.generate_brief(session, _settings(tmp_path), "firearms-survival", "Lever guns", now=NOW)
    b = r.brief
    for k in AI.SECTION_ORDER:
        assert b.get(k), k
    assert len(b["titles"]) == 7 and len(b["hooks"]) == 7
    assert AI.check_brief(b, AI._stored_titles(session)) == [] and r.warnings == []
    assert any("not by AI" in x for x in b["limitations"])
    kinds = {e["kind"] for e in b["evidence"]}
    assert kinds <= set(AI.EVIDENCE_KINDS) and "observed_evidence" in kinds


def test_success_with_fake_client_records_usage_and_attaches_local_evidence(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path)
    fc = FakeClient()
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert r.provider == "anthropic" and r.brief["titles"][0] == "Original title number one"
    call = fc.calls[0]
    assert call["model"] == "claude-opus-5-5" and call["fallbacks"] == "default"
    assert call["betas"] == ["server-side-fallback-2026-07-01"]
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert "thinking" not in call and "temperature" not in call
    rows = AI.usage_rows(s)
    assert rows[-1]["status"] == "ok" and rows[-1]["input_tokens"] == 1000 and rows[-1]["output_tokens"] == 2000
    assert rows[-1]["cost_usd"] == pytest.approx(1000 / 1e6 * 4 + 2000 / 1e6 * 20)
    assert AI.spent(s, NOW)[0] == pytest.approx(0.044)
    assert KEY not in (tmp_path / "ai" / "usage.jsonl").read_text(encoding="utf-8")
    assert r.brief["evidence"]  # filled by the app, not the model


def test_no_youtube_data_sent_unless_allowed(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    fc = FakeClient()
    AI.generate_brief(session, _on(tmp_path), "firearms-survival", "Lever guns", client=fc, now=NOW)
    sent = json.dumps(fc.calls[0])
    for yt in ("Video NNNNNNNNNN1", "NNNNNNNNNN1", "gunrival", "Lever action basics", "UC"):
        assert yt not in sent, yt
    assert "Lever guns" in sent  # the owner's own topic words do go
    fc2 = FakeClient()
    AI.generate_brief(session, _on(tmp_path / "b", ai_share_youtube_data=True), "firearms-survival", "Lever guns",
                      client=fc2, now=NOW)
    assert "Video NNNNNNNNNN1" in json.dumps(fc2.calls[0])


def test_spend_cap_refuses_before_sending(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path, ai_daily_limit_usd=0.05)  # worst case of one request is ~$0.12 (6000 output tokens)
    fc = FakeClient()
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert fc.calls == [] and r.provider == "rules" and "Nothing was sent" in r.note
    # a used-up month closes the gate outright
    s2 = _on(tmp_path / "m", ai_monthly_limit_usd=1.0)
    AI.record_usage(s2, {"at": NOW.isoformat(), "cost_usd": 1.0, "status": "ok"})
    assert any("month" in g for g in AI.status(s2, NOW).closed_gates)


def test_pause_and_resume(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path)
    AI.set_paused(s, True)
    fc = FakeClient()
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert fc.calls == [] and "Paused" in r.note
    AI.set_paused(s, False)
    assert AI.status(s, NOW).claude_ready


@pytest.mark.parametrize("bad,why", [
    (_good_brief(titles=["a", "b", "c"]), "exactly 7"),
    (_good_brief(topic_summary="This will go viral and guarantee views."), "promise"),
    (_good_brief(titles=["Lever action basics"] + [f"Fresh idea {w}" for w in "abcdef"]), "copies"),
])
def test_bad_ai_briefs_are_rejected_for_rules(session, client, fake, tmp_path, sdk, bad, why):
    _setup(session, client, fake)
    r = AI.generate_brief(session, _on(tmp_path), "firearms-survival", "Lever guns", client=FakeClient(bad),
                          now=NOW)
    assert r.provider == "rules" and "failed the checks" in r.note and why in r.note


def test_refusal_and_errors_fall_back_with_plain_message(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path)
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=FakeClient(stop="refusal"), now=NOW)
    assert r.provider == "rules" and "declined" in r.note
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=FakeClient(exc=TimeoutError()),
                          now=NOW)
    assert r.provider == "rules" and "too long" in r.note
    assert [x["status"] for x in AI.usage_rows(s)] == ["refused", "error: TimeoutError"]


def test_groups_stay_separate(session, client, fake, tmp_path):
    _setup(session, client, fake)
    with pytest.raises(AI.AssistantError):
        AI.generate_brief(session, _settings(tmp_path), "technology", "Lever guns", now=NOW)


def test_copy_check_matches_near_copies_only():
    stored = ["How I Built a Budget Bug-Out Bag in 2026"]
    assert AI.copied_titles(["How I built a budget bug out bag in 2026"], stored)
    assert not AI.copied_titles(["What a budget bag still needs"], stored)


# ---- dashboard (in-process HTTP, mocked data, no Anthropic call) ----------------------------------------
@pytest.fixture
def ui_env(monkeypatch, tmp_path):
    from backend.app.config import get_settings
    monkeypatch.setenv("YTI_AI_STATE_DIR", str(tmp_path / "ai"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_nav_has_exactly_the_fifteen_sections_and_keeps_every_page():
    from backend.app import ui
    assert ui.MAIN_SECTIONS == [
        "Overview", "My Channels", "Competitors", "Discover Channels", "Video Research", "Keyword Research",
        "Topic Research", "Audience Research", "Content Opportunities", "AI Research Assistant", "Video Ideas",
        "Saved Research", "Reports", "Automation", "Settings"]
    hrefs = [h for _, items in ui.NAV_GROUPS for h, _ in items]
    for page in ("/start", "/suggestions", "/groups", "/compare", "/briefs", "/keyword-lists", "/trends",
                 "/creative", "/research-workflow", "/quota"):
        assert page in hrefs
    assert len(hrefs) == len(set(hrefs))


def test_assistant_page_and_brief_with_rules(session, client, fake, monkeypatch, ui_env):
    from backend.tests.test_opportunity_evidence import _tc
    _setup(session, client, fake)
    session.commit()
    tc = _tc(client, monkeypatch)
    r = tc.get("/assistant")
    assert r.status_code == 200 and "Rules only" in r.text and "AI Research Assistant" in r.text
    for label in ("Discover Channels", "Video Ideas", "Saved Research"):
        assert label in r.text
    r = tc.post("/ui/assistant/brief", data={"group": "firearms-survival", "topic": "Lever guns", "use_ai": "yes"})
    assert r.status_code == 200 and "Made by rules, not AI" in r.text and "Seven titles" in r.text
    assert "Lever guns explained step by step" in r.text and "Evidence" in r.text
    r = tc.post("/ui/assistant/brief", data={"group": "technology", "topic": "Lever guns"})
    assert "Couldn&#39;t make the brief" in r.text or "Couldn't make the brief" in r.text


def test_assistant_page_never_shows_the_key(session, client, fake, monkeypatch, ui_env):
    from backend.app.config import get_settings
    from backend.tests.test_opportunity_evidence import _tc
    monkeypatch.setenv("YTI_ANTHROPIC_API_KEY", KEY)
    get_settings.cache_clear()
    tc = _tc(client, monkeypatch)
    for path in ("/assistant", "/settings"):
        assert KEY not in tc.get(path).text


def test_pause_button_works(session, client, fake, monkeypatch, ui_env, tmp_path):
    from backend.tests.test_opportunity_evidence import _tc
    tc = _tc(client, monkeypatch)
    r = tc.post("/ui/assistant/pause", data={"paused": "yes"}, follow_redirects=False)
    assert r.status_code == 303 and (tmp_path / "ai" / "paused").exists()
    assert "Resume AI" in tc.get("/assistant").text
    tc.post("/ui/assistant/pause", data={"paused": "no"})
    assert not (tmp_path / "ai" / "paused").exists()


def test_testers_cannot_make_briefs_or_pause(session, client, fake, monkeypatch, tester_env, ui_env, tmp_path):
    from backend.tests.test_tester_access import TUNNEL, _auth, _client
    tc = _client(client, monkeypatch, TUNNEL)
    assert tc.post("/ui/assistant/pause", data={"paused": "yes"}, headers=_auth()).status_code == 403
    assert tc.post("/ui/assistant/brief", data={"group": "firearms-survival", "topic": "x"},
                   headers=_auth()).status_code == 403
    assert not (tmp_path / "ai" / "paused").exists()


def test_onboarding_path_has_seven_linked_steps(session, client, fake, monkeypatch, ui_env):
    from backend.app.services.setup_status import onboarding_steps
    from backend.tests.test_opportunity_evidence import _tc
    empty = onboarding_steps(session)
    assert len(empty) == 7 and not any(s.done for s in empty) and all(s.link.startswith("/") for s in empty)
    _setup(session, client, fake)
    session.commit()
    done = {s.title: s.done for s in onboarding_steps(session)}
    assert done["Add or select your channel"] and done["Confirm the channel is yours"]
    assert done["Find competitors"] and done["Start research"] and not done["Get recommendations"]
    page = _tc(client, monkeypatch).get("/start").text
    assert "Your path: channel to recommendations" in page and 'href="/assistant"' in page
