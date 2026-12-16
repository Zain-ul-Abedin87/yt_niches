"""Topic-vs-topic comparison inside one research group (page, service and MCP), and the MCP list of audience
questions none of the owner's uploads share words with. MOCKED: fake YouTube client, test database.
Each test failed before this change."""
from __future__ import annotations

import asyncio
import json

import pytest

from backend.app.services import topics as T
from backend.app.models import ResearchTopic
from backend.app.services.research import add_note, create_topic
from backend.tests.test_research_brief import _setup


def _mcp(name, args):
    from mcp import Client

    from backend.app.mcp_server import server

    async def go():
        async with Client(server) as c:
            return await c.call_tool(name, args)
    return asyncio.run(go())


def _ok(res):
    assert not res.is_error, res.content
    sc = res.structured_content
    return sc.get("result", sc) if isinstance(sc, dict) else json.loads(res.content[0].text)


def _two(session, client, fake):
    w, lever = _setup(session, client, fake)
    other = create_topic(session, "Lever scopes", query_text="lever action", group="firearms-survival")
    add_note(session, "Which scope height suits iron sights?", subject_type="topic", subject_id=lever.id,
             kind="audience_problem")
    session.commit()
    drones = [t for t in session.query(ResearchTopic).all() if t.title == "Drones"][0]
    return lever, other, drones


def test_compare_two_topics_of_one_group(session, client, fake):
    lever, other, _ = _two(session, client, fake)
    d = T.compare_topics(session, lever.id, other.id)
    assert d["group"] == "firearms-survival"
    assert d["a"]["audience_problems"] == ["Which scope height suits iron sights?"] and d["b"]["audience_problems"] == []
    assert d["a"]["searches"][0]["your_uploads_with_its_words"] == ["Lever action basics"]
    assert [c["youtube_channel_id"] for c in d["channels_in_both_latest_results"]] == ["UC" + "n" * 22]
    assert not [k for k in json.dumps(d, default=str).lower().split('"') if k in ("score", "rank", "volume", "growth")]


def test_topics_of_two_groups_are_never_compared(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    lever, _, drones = _two(session, client, fake)
    with pytest.raises(T.TopicError, match="different research groups"):
        T.compare_topics(session, lever.id, drones.id)
    with pytest.raises(T.TopicError):
        T.compare_topics(session, lever.id, lever.id)
    assert _mcp("compare_research_topics", {"topic_a": lever.id, "topic_b": drones.id}).is_error
    page = _tc(client, monkeypatch).get(f"/topics/compare?a={lever.id}&b={drones.id}").text
    assert "not compared, because groups are kept separate" in page


def test_compare_page_and_mcp(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    lever, other, _ = _two(session, client, fake)
    d = _ok(_mcp("compare_research_topics", {"topic_a": lever.id, "topic_b": other.id}))
    assert d["a"]["title"] == "Lever guns" and d["b"]["title"] == "Lever scopes"
    page = _tc(client, monkeypatch).get(f"/topics/compare?a={lever.id}&b={other.id}").text
    assert "Which scope height suits iron sights?" in page and "Channel newbie" in page


@pytest.fixture
def share_questions(monkeypatch):
    from backend.app.config import get_settings
    monkeypatch.setenv("YTI_MCP_SHARE_AUDIENCE_QUESTIONS", "true")
    monkeypatch.setenv("YTI_AUDIENCE_QUESTIONS_ENABLED", "true")
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


def test_mcp_unmatched_questions_stay_in_their_group(session, client, fake, share_questions):
    _setup(session, client, fake)
    d = _ok(_mcp("list_unmatched_audience_questions", {"group": "firearms-survival"}))
    assert d["checked"] is True and [i["text"] for i in d["items"]] == ["What scope fits this rifle?"]
    assert "Word match only" in d["note"]
    t = _ok(_mcp("list_unmatched_audience_questions", {"group": "technology"}))
    assert t["items"] == []
    assert _mcp("list_unmatched_audience_questions", {"group": "all"}).is_error
