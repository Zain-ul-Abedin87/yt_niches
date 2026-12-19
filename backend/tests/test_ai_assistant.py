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
from backend.app.services import ai_finops as F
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
    # the brief is advanced research on the standard tier: Claude Sonnet 5.5 at medium effort, no automatic
    # fallback to another model (owner's 17 Dec routing directive), and the advanced output cap
    assert call["model"] == "claude-sonnet-5-5"
    assert "fallbacks" not in call and "betas" not in call
    assert call["output_config"]["effort"] == "medium" and call["max_tokens"] == 2500
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert "thinking" not in call and "temperature" not in call
    rows = AI.usage_rows(s)
    assert rows[-1]["status"] == "ok" and rows[-1]["input_tokens"] == 1000 and rows[-1]["output_tokens"] == 2000
    assert rows[-1]["cost_usd"] == pytest.approx(1000 / 1e6 * 2 + 2000 / 1e6 * 10)  # Sonnet 5.5 $2 / $10
    assert rows[-1]["tier"] == "standard" and rows[-1]["pricing_version"] == F.PRICING_VERSION
    assert rows[-1]["user"] == "owner" and rows[-1]["effort"] == "medium" and rows[-1]["max_output_tokens"] == 2500
    assert AI.spent(s, NOW)[0] == pytest.approx(0.022)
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
    # Sonnet's worst case is ~$0.027 (about 1100 tokens in, 2500 out). A $0.02 day can't cover it. The brief
    # is next-level research, so it does NOT step down to Haiku to save money: nothing is sent and the
    # rules make the brief, saying why.
    s = _on(tmp_path, ai_daily_limit_usd=0.02)
    fc = FakeClient()
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert fc.calls == [] and r.provider == "rules"
    assert "claude-sonnet-5-5 could cost" in r.note and "Nothing was sent" in r.note
    # a day that covers it sends to Sonnet
    fc1 = FakeClient()
    r = AI.generate_brief(session, _on(tmp_path / "ok", ai_daily_limit_usd=0.05), "firearms-survival",
                          "Lever guns", client=fc1, now=NOW)
    assert [c["model"] for c in fc1.calls] == ["claude-sonnet-5-5"] and r.tier == "standard"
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
    rows = AI.usage_rows(s)
    assert [x["status"] for x in rows] == ["refused", "error: TimeoutError (cost unknown)"]
    # A timeout may have run on Anthropic's side, so it is charged at the worst case, never as free.
    assert rows[1]["cost_usd"] > 0 and "worst case" in rows[1]["cost_basis"]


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


def test_nav_has_exactly_the_main_sections_and_keeps_every_page():
    # Phase 4 (19 Dec 2026) added four main entries on purpose: Today, Watchlist, Alerts and Daily Ideas. Its other
    # pages (Competitor Uploads, Content Gaps, Export, Keyword Families) sit under More tools to keep the menu short.
    from backend.app import ui
    assert ui.MAIN_SECTIONS == [
        "Today", "Overview", "My Channels", "Competitors", "Discover Channels", "Video Research", "Keyword Research",
        "Topic Research", "Audience Research", "Watchlist", "Alerts", "Daily Ideas", "Content Opportunities",
        "AI Research Assistant", "Video Ideas", "Saved Research", "Reports", "Automation", "Settings"]
    hrefs = [h for _, items in ui.NAV_GROUPS for h, _ in items]
    for page in ("/start", "/suggestions", "/groups", "/compare", "/briefs", "/keyword-lists", "/trends",
                 "/creative", "/research-workflow", "/quota", "/watchlist/uploads", "/content-gaps", "/export",
                 "/keyword-families"):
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
    cache = tmp_path / "ai" / "cache"
    cache.mkdir(parents=True)
    (cache / "abc.json").write_text("{}", encoding="utf-8")
    r = tc.post("/ui/assistant/clear-cache", follow_redirects=False)
    assert r.status_code == 303 and not list(cache.glob("*.json"))


def test_testers_cannot_make_briefs_or_pause(session, client, fake, monkeypatch, tester_env, ui_env, tmp_path):
    from backend.tests.test_tester_access import TUNNEL, _auth, _client
    tc = _client(client, monkeypatch, TUNNEL)
    assert tc.post("/ui/assistant/pause", data={"paused": "yes"}, headers=_auth()).status_code == 403
    assert tc.post("/ui/assistant/brief", data={"group": "firearms-survival", "topic": "x"},
                   headers=_auth()).status_code == 403
    assert tc.post("/ui/assistant/clear-cache", headers=_auth()).status_code == 403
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


# ---- cost control (services/ai_finops.py) --------------------------------------------------------
def test_prices_match_the_pricing_page_of_2026_12_17():
    assert F.PRICES["claude-sonnet-5-5"] == F.Price(2.0, 10.0, 2.50, 0.10)
    assert F.PRICES["claude-opus-5-5"] == F.Price(4.0, 20.0, 5.0, 0.20)
    h = F.PRICES["claude-haiku-5-5"]
    assert (h.input, h.output, h.cache_read) == (0.10, 0.50, 0.01)
    assert F.cost("claude-haiku-5-5", 100_000, 0) == pytest.approx(0.01)  # up to 100K: $0.10 / MTok
    assert F.cost("claude-haiku-5-5", 200_000, 0) == pytest.approx(0.10)  # >100K prompt: $0.50 / MTok
    assert F.cost("claude-sonnet-5-5", 0, 0, cache_write=1_000_000, cache_read=1_000_000) == pytest.approx(2.60)
    with pytest.raises(F.BudgetError):
        F.cost("claude-unknown", 1, 1)


def test_premium_never_without_the_switch_and_budget(tmp_path):
    s = _on(tmp_path)
    with pytest.raises(F.BudgetError, match="premium model .Opus. is off"):
        F.route(s, "brief_deep", 3000, NOW)
    s2 = _on(tmp_path / "p", ai_allow_premium=True)
    assert F.route(s2, "brief_deep", 3000, NOW).model == "claude-opus-5-5"
    # Opus worst case for 3000 in / 2500 out is $0.062. A $0.05 day refuses; it doesn't quietly swap models
    s3 = _on(tmp_path / "q", ai_allow_premium=True, ai_daily_limit_usd=0.05)
    with pytest.raises(F.BudgetError, match="claude-opus-5-5 could cost up to .0.062"):
        F.route(s3, "brief_deep", 3000, NOW)
    # a standard task never steps up, whatever the switch says
    assert F.route(s2, "brief", 3000, NOW).model == "claude-sonnet-5-5"
    # Opus can't be set on any tier but premium, and premium accepts only Opus
    with pytest.raises(F.BudgetError):
        F.route(_on(tmp_path / "x", ai_model_standard="claude-opus-5-5"), "brief", 3000, NOW)


def test_reservations_are_atomic_and_count_against_the_budget(tmp_path):
    s = _on(tmp_path, ai_daily_limit_usd=0.10, ai_max_concurrent=3)
    a = F.reserve(s, "k1", 0.06, NOW)
    with pytest.raises(F.BudgetError):          # 0.06 held + 0.06 > 0.10
        F.reserve(s, "k2", 0.06, NOW)
    with pytest.raises(F.InFlight):             # the same request again is not paid twice
        F.reserve(s, "k1", 0.01, NOW)
    F.release(s, a, {"at": NOW.isoformat(), "provider": "anthropic", "cost_usd": 0.02, "status": "ok"})
    b = F.reserve(s, "k2", 0.06, NOW)           # 0.02 spent + 0.06 fits
    F.release(s, b)
    assert F.spent(s, NOW)[0] == pytest.approx(0.02)


def test_concurrency_limit_and_parallel_reservations(tmp_path):
    import threading
    s = _on(tmp_path, ai_daily_limit_usd=1.0, ai_max_concurrent=2)
    got, errs = [], []

    def go(i):
        try:
            got.append(F.reserve(s, f"key{i}", 0.01, NOW))
        except F.BudgetError as exc:
            errs.append(exc)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(got) == 2 and len(errs) == 6 and all(isinstance(e, F.Busy) for e in errs)


def test_stale_reservations_expire(tmp_path):
    from datetime import timedelta
    s = _on(tmp_path, ai_daily_limit_usd=0.10)
    F.reserve(s, "old", 0.09, NOW)
    later = NOW + timedelta(seconds=F._hold_seconds(s) + 1)
    F.release(s, F.reserve(s, "new", 0.09, later))  # the crashed request's hold no longer counts


def test_cache_reuses_a_checked_brief_at_no_cost(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path)
    fc = FakeClient()
    r1 = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    r2 = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert len(fc.calls) == 1 and not r1.cached and r2.cached and r2.provider == "anthropic"
    assert r2.brief["titles"] == r1.brief["titles"] and r2.brief["evidence"]
    assert [x["status"] for x in AI.usage_rows(s)] == ["ok", "cache hit"]
    assert AI.spent(s, NOW)[0] == pytest.approx(0.022)  # the hit cost nothing
    u = F.usage_summary(s, NOW)
    assert u["api_calls"] == 1 and u["cache_hits"] == 1 and u["cache_hit_rate"] == 0.5
    # a different note from the owner is a different context: a new call
    AI.generate_brief(session, s, "firearms-survival", "Lever guns", audience_note="beginners", client=fc, now=NOW)
    assert len(fc.calls) == 2
    # expired answers are not reused
    from datetime import timedelta
    AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc,
                      now=NOW + timedelta(hours=s.ai_cache_hours + 1))
    assert len(fc.calls) == 3
    assert F.cache_clear(s) >= 1


def test_failed_briefs_are_never_cached(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path)
    fc = FakeClient(_good_brief(titles=["a", "b"]))
    AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert len(fc.calls) == 2


def test_cache_key_separates_groups_models_sharing_and_prompt_version(tmp_path):
    s = _on(tmp_path)
    base = {"research_group": {"name": "firearms-survival"}, "topic": {"title": "T"}, "youtube_data_shared": False}
    k = AI.brief_cache_key(s, "claude-sonnet-5-5", "standard", base)
    assert k != AI.brief_cache_key(s, "claude-sonnet-5-5", "standard",
                                   {**base, "research_group": {"name": "technology"}})
    assert k != AI.brief_cache_key(s, "claude-haiku-5-5", "economy", base)
    assert k != AI.brief_cache_key(s, "claude-sonnet-5-5", "standard", {**base, "youtube_data_shared": True})
    assert k != AI.brief_cache_key(_on(tmp_path, ai_effort_standard="low"), "claude-sonnet-5-5", "standard", base)
    assert k == AI.brief_cache_key(s, "claude-sonnet-5-5", "standard", dict(base))


def test_single_flight_waits_for_the_running_request(tmp_path, monkeypatch):
    s = _on(tmp_path, ai_timeout_seconds=10)
    key = "same"
    rid = F.reserve(s, key, 0.01, NOW)
    import threading

    def finish():
        import time as _t
        _t.sleep(0.3)
        F.cache_put(s, key, {"brief": {"x": 1}, "model": "claude-sonnet-5-5"})
        F.release(s, rid)
    threading.Thread(target=finish).start()
    hit = AI._wait_for_cache(s, key, NOW)
    assert hit is not None and hit["brief"] == {"x": 1}


def test_breaker_opens_after_repeated_errors(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path, ai_breaker_errors=2, ai_breaker_minutes=15)
    for _ in range(2):
        AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=FakeClient(exc=TimeoutError()),
                          now=NOW)
    st = AI.status(s, NOW)
    assert any("provider errors in a row" in g for g in st.closed_gates)
    fc = FakeClient()
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert fc.calls == [] and r.provider == "rules"
    from datetime import timedelta
    assert AI.status(s, NOW + timedelta(minutes=16)).claude_ready


def test_input_limit_trims_shared_videos_then_refuses(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path, ai_advanced_input_tokens=1000)
    ctx = {"research_group": {"name": "g", "description": ""}, "topic": {"title": "t", "description": ""},
           "stored_videos": [{"title": "x" * 200}] * 40, "markets": [], "youtube_data_shared": True}
    cut = AI.fit_context(s, ctx)
    assert cut and AI.est_input_tokens(ctx) <= 1000 and len(ctx["stored_videos"]) < 40
    big = {"research_group": {"name": "g", "description": "y" * 9000}, "topic": {"title": "t", "description": ""},
           "youtube_data_shared": False}
    with pytest.raises(AI.AssistantError, match="input limit"):
        AI.fit_context(s, big)


def test_cache_hit_tokens_are_recorded(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path)
    fc = FakeClient()
    orig = fc._create

    def with_cache(**kw):
        r = orig(**kw)
        r.usage.cache_read_input_tokens = 500
        r.usage.cache_creation_input_tokens = 0
        return r
    fc.beta.messages.create = with_cache
    AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    row = AI.usage_rows(s)[-1]
    assert row["cache_read_tokens"] == 500
    assert row["cost_usd"] == pytest.approx(F.cost("claude-sonnet-5-5", 1000, 2000, 0, 500))


def test_page_shows_usage_summary(session, client, fake, monkeypatch, ui_env, tmp_path):
    from backend.app.config import get_settings
    from backend.tests.test_opportunity_evidence import _tc
    s = get_settings()
    F.record_usage(s, {"at": datetime.now(timezone.utc).isoformat(), "provider": "anthropic", "model":
                       "claude-sonnet-5-5", "input_tokens": 900, "output_tokens": 1800, "cost_usd": 0.02,
                       "status": "ok", "seconds": 12.0})
    text = _tc(client, monkeypatch).get("/assistant").text
    assert "AI use this month" in text and "900 input" in text and "Forget saved AI briefs" in text


def test_ordinary_searches_never_touch_the_ai_module(session, client, fake, monkeypatch, ui_env):
    """Deterministic paths (searches, lists, topics, opportunities) use zero LLM tokens: the provider
    is never built and the cost-control module is never asked for a model."""
    from backend.tests.test_opportunity_evidence import _tc
    calls = []
    monkeypatch.setattr(AI, "make_client", lambda *a, **k: calls.append("client"))
    monkeypatch.setattr(F, "route", lambda *a, **k: calls.append("route"))
    _setup(session, client, fake)
    tc = _tc(client, monkeypatch)
    for path in ("/", "/search", "/topics", "/opportunities", "/competitors", "/videos", "/groups", "/keywords",
                 "/keyword-evidence", "/emerging", "/compare", "/audience", "/briefs", "/suggestions"):
        assert tc.get(path).status_code == 200, path
    assert calls == []
