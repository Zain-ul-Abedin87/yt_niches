"""Regression tests for the 17 Dec independent review of the AI cost controls (section 1, findings 1-10).

Every Claude call here goes to a FAKE client. Nothing contacts Anthropic or spends money.
"""
from __future__ import annotations

import threading
from datetime import timedelta
from types import SimpleNamespace

import pytest

from backend.app.services import ai_assistant as AI
from backend.app.services import ai_finops as F
from backend.tests.test_ai_assistant import NOW, FakeClient, _good_brief, _settings
from backend.tests.test_research_brief import _setup


def _on(tmp_path, **kw):
    base = dict(ai_assistant_enabled=True, ai_provider="anthropic", anthropic_api_key="sk-ant-test-NOT-A-REAL-KEY")
    base.update(kw)
    return _settings(tmp_path, **base)


@pytest.fixture
def sdk(monkeypatch):
    monkeypatch.setattr(AI, "sdk_installed", lambda: True)


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(AI, "sleep", lambda s: None)


def _ctx(**over):
    c = {"group": "firearms-survival", "topic": "Lever guns", "youtube_data_shared": False,
         "owner_preferences": "", "stored_videos": []}
    c.update(over)
    return c


class Err(Exception):
    def __init__(self, status=None):
        super().__init__(f"status {status}")
        if status is not None:
            self.status_code = status


class SeqClient(FakeClient):
    """Raises the given errors in order, then answers."""
    def __init__(self, errors, **kw):
        super().__init__(**kw)
        self._errors = list(errors)

    def _create(self, **kw):
        if self._errors:
            self.calls.append(kw)
            raise self._errors.pop(0)
        return super()._create(**kw)


class Counting(FakeClient):
    def __init__(self, counted=None, fail=False, **kw):
        super().__init__(**kw)
        self.counted_calls = []

        def count_tokens(**k):
            self.counted_calls.append(k)
            if fail:
                raise Err(500)
            return SimpleNamespace(input_tokens=counted)
        self.messages = SimpleNamespace(count_tokens=count_tokens)


def _boom(**kw):
    raise AssertionError("no call may be sent")


# ---- finding 5: the cache comes before the budget --------------------------------------------
def test_cache_hit_is_reachable_when_the_budget_is_used_up(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path, ai_daily_limit_usd=1.0)
    first = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=FakeClient(), now=NOW)
    assert first.provider == "anthropic" and not first.cached
    spent_before = AI.spent(s, NOW)[0]
    tight = _on(tmp_path, ai_daily_limit_usd=spent_before / 2)   # same state dir, budget now used up
    assert not AI.status(tight, NOW).claude_ready and AI.status(tight, NOW).cache_ready
    fc = FakeClient()
    fc.beta.messages.create = _boom
    again = AI.generate_brief(session, tight, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert again.provider == "anthropic" and again.cached and "no new cost" in again.note
    assert AI.spent(tight, NOW)[0] == pytest.approx(spent_before)  # nothing new spent


def test_claude_brief_reuses_before_routing(tmp_path, sdk):
    s = _on(tmp_path)
    ctx = _ctx()
    AI.claude_brief(s, ctx, client=FakeClient(), now=NOW)
    broke = _on(tmp_path, ai_daily_limit_usd=0.0001)   # route() would raise BudgetError
    fc = FakeClient()
    fc.beta.messages.create = _boom
    r = AI.claude_brief(broke, _ctx(), client=fc, now=NOW)
    assert r.cached


def test_no_key_still_reuses_a_stored_answer(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path)
    AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=FakeClient(), now=NOW)
    nokey = _on(tmp_path, anthropic_api_key="")
    r = AI.generate_brief(session, nokey, "firearms-survival", "Lever guns", now=NOW)
    assert r.provider == "anthropic" and r.cached


@pytest.mark.parametrize("change", [dict(ai_assistant_enabled=False), dict(ai_provider="rules")])
def test_turning_ai_off_makes_the_cache_unreachable(session, client, fake, tmp_path, sdk, change):
    _setup(session, client, fake)
    s = _on(tmp_path)
    AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=FakeClient(), now=NOW)
    off = _on(tmp_path, **change)
    r = AI.generate_brief(session, off, "firearms-survival", "Lever guns", now=NOW)
    assert r.provider == "rules" and not r.cached


def test_pausing_makes_the_cache_unreachable(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path)
    AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=FakeClient(), now=NOW)
    AI.set_paused(s, True)
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=FakeClient(), now=NOW)
    assert r.provider == "rules" and "Paused" in r.note


def test_a_stored_answer_that_fails_todays_checks_is_not_reused(tmp_path, sdk):
    s = _on(tmp_path)
    AI.claude_brief(s, _ctx(), client=FakeClient(), now=NOW)
    fc = FakeClient(brief=_good_brief(titles=[f"Fresh title {w}" for w in "abcdefg"]))
    r = AI.claude_brief(s, _ctx(), client=fc, now=NOW, check=lambda b: ["copied"] if "Original" in b["titles"][0]
                        else [])
    assert not r.cached and len(fc.calls) == 1 and r.brief["titles"][0] == "Fresh title a"


# ---- finding 6: single flight ----------------------------------------------------------------
def test_answer_is_stored_before_the_hold_is_let_go(tmp_path, sdk, monkeypatch):
    s = _on(tmp_path)
    seen = []
    real_release = F.release

    def release(settings, rid, row=None):
        seen.append(F.cache_get(settings, AI.brief_cache_key(settings, "claude-sonnet-5-5", "standard", _ctx()),
                                NOW))
        real_release(settings, rid, row)
    monkeypatch.setattr(F, "release", release)
    AI.claude_brief(s, _ctx(), client=FakeClient(), now=NOW)
    assert seen and seen[0] is not None


def test_waiting_request_gets_the_answer_of_the_running_one(tmp_path, sdk, monkeypatch):
    monkeypatch.setattr(AI, "sleep", lambda s: __import__("time").sleep(0.05))
    s = _on(tmp_path, ai_timeout_seconds=10)
    key = AI.brief_cache_key(s, "claude-sonnet-5-5", "standard", _ctx())
    rid = F.reserve(s, key, 0.01, NOW)

    def finish():
        import time as _t
        _t.sleep(0.2)
        F.cache_put(s, key, {"brief": _good_brief(), "model": "claude-sonnet-5-5"}, NOW)
        F.release(s, rid)
    threading.Thread(target=finish).start()
    fc = FakeClient()
    fc.beta.messages.create = _boom
    r = AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    assert r.cached and r.brief["titles"][0] == "Original title number one"


def test_waiter_gives_up_cleanly_when_the_other_request_fails(tmp_path, sdk, monkeypatch):
    s = _on(tmp_path, ai_timeout_seconds=10)
    key = AI.brief_cache_key(s, "claude-sonnet-5-5", "standard", _ctx())
    rid = F.reserve(s, key, 0.01, NOW)
    F.release(s, rid)          # the other request ended without an answer
    assert AI._wait_for_cache(s, key, NOW) is None


# ---- finding 7 (revised 17 Dec): no automatic fallback, so one attempt is the worst case ----------
def test_worst_case_is_one_attempt_because_no_fallback_is_requested():
    # The owner prohibited expensive automatic model fallbacks, so no request asks for one and the reserved
    # worst case is a single attempt on the routed model.
    for m in ("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"):
        assert F.worst_case(m, 3000, 6000) == pytest.approx(F.cost(m, 3000, 6000))
    # an unexpected served model is still priced, at no less than the dearest documented fallback target
    # the ceiling is the dearest documented fallback target (Opus 5 / Opus 4.8, $5 / $25)
    assert (F.FALLBACK_CEILING.input, F.FALLBACK_CEILING.output) == (5.0, 25.0)


def test_usage_cost_adds_every_attempt_and_prices_unknown_ones_at_the_ceiling():
    usage = {"input_tokens": 500, "output_tokens": 100, "iterations": [
        {"type": "message", "input_tokens": 1000, "output_tokens": 300},
        {"type": "fallback_message", "input_tokens": 1000, "output_tokens": 2000}]}
    c, basis = F.usage_cost(usage, "claude-sonnet-5-5", "claude-sonnet-5")
    want = F.cost("claude-sonnet-5-5", 1000, 300) + F._cost_at(F.FALLBACK_CEILING, 1000, 2000)
    assert c == pytest.approx(want) and basis == "fallback ceiling (all attempts)"
    named = {"iterations": [{"type": "message", "input_tokens": 10, "output_tokens": 10},
                            {"type": "fallback_message", "model": "claude-sonnet-5-5", "input_tokens": 10,
                             "output_tokens": 10}]}
    assert F.usage_cost(named, "claude-sonnet-5-5")[1] == "price list (all attempts)"
    # no iterations and a served model with no price: the ceiling, never the cheaper requested model
    c2, b2 = F.usage_cost({"input_tokens": 1000, "output_tokens": 1000}, "claude-sonnet-5-5", "claude-future-x")
    assert c2 == pytest.approx(F._cost_at(F.FALLBACK_CEILING, 1000, 1000)) and b2 == "fallback ceiling"
    assert F.usage_cost(None, "claude-sonnet-5-5") == (0.0, "no usage reported")


def test_fallback_response_is_charged_for_both_attempts(tmp_path, sdk):
    s = _on(tmp_path)
    fc = FakeClient()
    orig = fc._create

    def create(**kw):
        r = orig(**kw)
        r.model = "claude-sonnet-5"
        r.usage = SimpleNamespace(input_tokens=1000, output_tokens=2000, iterations=[
            SimpleNamespace(type="message", model=None, input_tokens=1000, output_tokens=50),
            SimpleNamespace(type="fallback_message", model="claude-sonnet-5", input_tokens=1000,
                            output_tokens=2000)])
        return r
    fc.beta.messages.create = create
    r = AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    row = AI.usage_rows(s)[-1]
    want = F.cost("claude-sonnet-5-5", 1000, 50) + F._cost_at(F.FALLBACK_PRICES["claude-sonnet-5"], 1000, 2000)
    assert row["cost_usd"] == pytest.approx(want) and r.model == "claude-sonnet-5"
    assert row["cost_usd"] <= row["reserved_usd"]


# ---- finding 8: failures are not assumed free ------------------------------------------------
def test_timeout_is_charged_at_the_worst_case(tmp_path, sdk):
    s = _on(tmp_path)
    with pytest.raises(AI.AssistantError):
        AI.claude_brief(s, _ctx(), client=FakeClient(exc=TimeoutError()), now=NOW)
    row = AI.usage_rows(s)[-1]
    assert row["status"] == "error: TimeoutError (cost unknown)"
    assert row["cost_usd"] == row["reserved_usd"] > 0 and row["attempts"] == 1   # never retried
    assert AI.spent(s, NOW)[0] == pytest.approx(row["cost_usd"])


@pytest.mark.parametrize("status", [500, 502, None])
def test_server_errors_and_dropped_connections_count_as_maybe_billed(tmp_path, sdk, status):
    s = _on(tmp_path)
    with pytest.raises(AI.AssistantError):
        AI.claude_brief(s, _ctx(), client=SeqClient([Err(status)]), now=NOW)
    row = AI.usage_rows(s)[-1]
    assert "cost unknown" in row["status"] and row["cost_usd"] > 0 and row["attempts"] == 1


def test_overloaded_is_retried_once_and_charged_once(tmp_path, sdk):
    s = _on(tmp_path)
    fc = SeqClient([Err(529)])
    r = AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    rows = AI.usage_rows(s)
    assert len(fc.calls) == 2 and len(rows) == 1 and rows[0]["attempts"] == 2 and rows[0]["status"] == "ok"
    assert r.cost_usd == pytest.approx(F.cost("claude-sonnet-5-5", 1000, 2000))


def test_retries_stop_at_the_limit_and_cost_nothing(tmp_path, sdk):
    s = _on(tmp_path, ai_max_retries=1)
    fc = SeqClient([Err(429), Err(429), Err(429)])
    with pytest.raises(AI.AssistantError):
        AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    row = AI.usage_rows(s)[-1]
    assert len(fc.calls) == 2 and row["attempts"] == 2 and row["cost_usd"] == 0
    assert row["cost_basis"].startswith("not billed")


def test_bad_request_is_not_retried_and_costs_nothing(tmp_path, sdk):
    s = _on(tmp_path)
    fc = SeqClient([Err(400)])
    with pytest.raises(AI.AssistantError):
        AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    row = AI.usage_rows(s)[-1]
    assert len(fc.calls) == 1 and row["cost_usd"] == 0 and row["status"] == "error: Err"


def test_sdk_retries_are_off_so_the_app_counts_every_attempt(tmp_path, monkeypatch):
    made = {}

    class Anthropic:
        def __init__(self, **kw):
            made.update(kw)
    monkeypatch.setitem(__import__("sys").modules, "anthropic", SimpleNamespace(Anthropic=Anthropic))
    AI.make_client(_on(tmp_path))
    assert made["max_retries"] == 0


# ---- finding 9: no hold is left when the client can't start ----------------------------------
def test_client_start_failure_leaves_no_reservation(tmp_path, sdk, monkeypatch):
    s = _on(tmp_path)

    def broken(settings):
        raise RuntimeError("bad proxy")
    monkeypatch.setattr(AI, "make_client", broken)
    with pytest.raises(AI.AssistantError, match="couldn't start"):
        AI.claude_brief(s, _ctx(), now=NOW)
    assert F._load_reservations(s, NOW) == {} and AI.usage_rows(s) == []


# ---- finding 2: Anthropic's own token count --------------------------------------------------
def test_real_token_count_is_used_for_the_input_cap(tmp_path, sdk):
    s = _on(tmp_path, ai_max_input_tokens=2000)
    fc = Counting(counted=5000)
    with pytest.raises(AI.AssistantError, match="counted by Anthropic"):
        AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    assert fc.counted_calls and fc.calls == []         # counted, never sent
    assert fc.counted_calls[0]["model"] == "claude-sonnet-5-5"


def test_counted_tokens_set_the_route_and_are_recorded(tmp_path, sdk):
    s = _on(tmp_path)
    fc = Counting(counted=1200)
    AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    row = AI.usage_rows(s)[-1]
    assert row["input_counted"] is True and row["input_tokens_sent"] > 1200


def test_count_failure_falls_back_to_the_estimate(tmp_path, sdk):
    s = _on(tmp_path)
    fc = Counting(fail=True)
    AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    row = AI.usage_rows(s)[-1]
    assert row["input_counted"] is False and row["input_tokens_sent"] == AI.est_input_tokens(_ctx())


def test_counting_can_be_switched_off(tmp_path, sdk):
    s = _on(tmp_path, ai_count_tokens=False)
    fc = Counting(counted=1)
    AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    assert fc.counted_calls == []


# ---- finding 3: output limit per task --------------------------------------------------------
def test_output_limit_is_per_task_and_capped_by_the_setting(tmp_path, sdk):
    s = _on(tmp_path)
    # advanced 2500, standard 1200, simple 500 (owner's 17 Dec limits; thinking counts toward them)
    assert F.max_output(s, "brief") == 2500 and F.max_output(s, "brief_repair") == 1200
    assert F.max_output(s, "anything_else") == 500 and F.input_limit(s, "anything_else") == 1500
    assert F.input_limit(s, "brief") == 6000 and F.input_limit(s, "brief_repair") == 3000
    fc = FakeClient()
    AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    assert fc.calls[0]["max_tokens"] == 2500
    low = _on(tmp_path / "low", ai_max_output_tokens=2000)
    fc2 = FakeClient()
    AI.claude_brief(low, _ctx(), client=fc2, now=NOW)
    assert fc2.calls[0]["max_tokens"] == 2000 and F.max_output(low, "brief_deep") == 2000


# ---- finding 1: routing by task, with an owner override --------------------------------------
def test_task_tier_override_picks_the_model(tmp_path, sdk):
    s = _on(tmp_path, ai_task_tiers={"brief": "economy"})
    fc = FakeClient()
    AI.claude_brief(s, _ctx(), client=fc, now=NOW)
    assert fc.calls[0]["model"] == "claude-haiku-5-5" and "fallbacks" not in fc.calls[0]
    bad = _on(tmp_path / "b", ai_task_tiers={"brief": "turbo"})   # unknown tier: the task's own tier
    assert F.task_tier(bad, "brief") == "standard"
    # premium named in the override still needs YTI_AI_ALLOW_PREMIUM
    p = _on(tmp_path / "p", ai_task_tiers={"brief": "premium"})
    with pytest.raises(F.BudgetError, match="premium model .Opus. is off"):
        F.route(p, "brief", 1000, NOW)


# ---- finding 10: what makes a stored answer unreachable --------------------------------------
def test_cache_expires(tmp_path, sdk):
    s = _on(tmp_path, ai_cache_hours=1)
    AI.claude_brief(s, _ctx(), client=FakeClient(), now=NOW)
    later = NOW + timedelta(hours=2)
    fc = FakeClient()
    r = AI.claude_brief(s, _ctx(), client=fc, now=later)
    assert not r.cached and len(fc.calls) == 1


@pytest.mark.parametrize("change", [dict(ai_share_youtube_data=True), dict(ai_effort_standard="high"),
                                    dict(ai_advanced_output_tokens=3000)])
def test_policy_and_setting_changes_miss_the_cache(tmp_path, sdk, change):
    s = _on(tmp_path)
    AI.claude_brief(s, _ctx(), client=FakeClient(), now=NOW)
    fc = FakeClient()
    r = AI.claude_brief(_on(tmp_path, **change), _ctx(), client=fc, now=NOW)
    assert not r.cached and len(fc.calls) == 1


def test_prompt_version_change_misses_the_cache(tmp_path, sdk, monkeypatch):
    s = _on(tmp_path)
    AI.claude_brief(s, _ctx(), client=FakeClient(), now=NOW)
    monkeypatch.setattr(AI, "PROMPT_VERSION", "brief-v2")
    fc = FakeClient()
    assert not AI.claude_brief(s, _ctx(), client=fc, now=NOW).cached and len(fc.calls) == 1


def test_context_change_misses_the_cache(tmp_path, sdk):
    s = _on(tmp_path)
    AI.claude_brief(s, _ctx(), client=FakeClient(), now=NOW)
    fc = FakeClient()
    assert not AI.claude_brief(s, _ctx(group="technology"), client=fc, now=NOW).cached and fc.calls


def test_cache_off_stores_nothing(tmp_path, sdk):
    s = _on(tmp_path, ai_cache_hours=0)
    AI.claude_brief(s, _ctx(), client=FakeClient(), now=NOW)
    fc = FakeClient()
    assert not AI.claude_brief(s, _ctx(), client=fc, now=NOW).cached and fc.calls
