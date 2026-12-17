"""MCP read tools that had no test of their own (16 Dec gap audit), called through a real MCP client, plus a
refused write over a real stdio subprocess. MOCKED: fake YouTube client, test database; no network, no quota."""
from __future__ import annotations

import asyncio
import json
import os
import sys

import pytest

from backend.app.config import REPO_ROOT
from backend.app.models import Channel
from backend.app.services import intelligence as I
from backend.tests.test_groups_phase2 import FUT, GUN, SPZ
from backend.tests.test_research_brief import _setup

mcp = pytest.importorskip("mcp")
from mcp import Client, StdioServerParameters  # noqa: E402

from backend.app.mcp_server import server  # noqa: E402

NEWBIE = "UC" + "n" * 22
DERIVED = ("growth", "rpm", "revenue", "engagement_rate", "score", "volume", "difficulty")


def _calls(*calls):
    async def go():
        async with Client(server) as c:
            return [await c.call_tool(name, args) for name, args in calls]
    return asyncio.run(go())


def _ok(res):
    assert not res.is_error, res.content
    sc = res.structured_content
    return sc.get("result", sc) if isinstance(sc, dict) else json.loads(res.content[0].text)


def _keys(obj, out=None):
    out = set() if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k.lower())
            _keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _keys(v, out)
    return out


def test_competitor_research_reads_a_competitor_and_refuses_every_owned_channel(session, client, fake):
    _setup(session, client, fake)
    gun, spz, fut = _calls(("get_competitor_research", {"channel": GUN}),
                           ("get_competitor_research", {"channel": SPZ}),
                           ("get_competitor_research", {"channel": FUT}))
    d = _ok(gun)
    assert d["channel"]["youtube_channel_id"] == GUN and d["channel"]["groups"] == ["firearms-survival"]
    assert set(d) >= {"facts", "hypotheses", "recommendations", "limitations"}
    for res in (spz, fut):
        assert res.is_error and "your own channels" in res.content[0].text


def test_content_gaps_and_saved_topics_never_mix_groups(session, client, fake):
    _setup(session, client, fake)
    gaps, tech_topics, fire_topics = _calls(("get_content_gaps", {"group": "firearms-survival"}),
                                            ("get_saved_research_topics", {"group": "technology"}),
                                            ("get_saved_research_topics", {"group": "firearms-survival"}))
    g = _ok(gaps)
    assert [i["topic"] for i in g["items"]] == ["Lever guns"]
    uploads = [u["video_id"] for i in g["items"] for s in i["searches"] for u in s["your_matching_uploads"]]
    assert uploads == ["SSSSSSSSSS1"]          # FuturesTech's "Lever action phone mount" is technology, left out
    assert [t["title"] for t in _ok(tech_topics)["items"]] == ["Drones"]
    assert [t["title"] for t in _ok(fire_topics)["items"]] == ["Lever guns"]


def test_keyword_list_and_research_report_owner_rows_by_source_without_volume(session, client, fake):
    _setup(session, client, fake)
    kl = I.create_keyword_list(session, "Scopes", group="firearms-survival")
    I.add_keywords(session, kl.id, ["lever scope", "budget scope"], cluster="scopes")
    I.record_keyword_evidence(session, "lever scope", source_type="youtube_search_results",
                              observation="seen in results", group="firearms-survival",
                              source_url="https://www.youtube.com/results?search_query=lever+scope")
    session.commit()
    lst, research, missing = _calls(("get_keyword_list", {"list_ref": "Scopes"}),
                                    ("get_keyword_research", {"phrase": "lever scope",
                                                              "group": "firearms-survival"}),
                                    ("get_keyword_list", {"list_ref": "No such list"}))
    d = _ok(lst)
    phrases = {p["phrase"]: p for p in d["clusters"]["scopes"]}
    assert phrases["lever scope"]["evidence_by_source"] == {"youtube_search_results": 1}
    assert phrases["budget scope"]["evidence_by_source"] == {}
    assert "not search volume" in d["note_on_evidence"]
    r = _ok(research)
    assert list(r["evidence"]["by_source_type"]) == ["youtube_search_results"]
    assert not [k for k in _keys(r) if any(w in k for w in DERIVED)]
    assert missing.is_error


def test_niche_research_needs_no_group_and_never_claims_growth(session, client, fake):
    _setup(session, client, fake)
    (res,) = _calls(("get_niche_research", {"phrase": "lever action"}))
    d = _ok(res)
    chans = d["newly_discovered_channels"]
    assert [c["youtube_channel_id"] for c in chans] == [NEWBIE]
    assert chans[0]["status"] == "newly discovered" and chans[0]["growth_status"].startswith("not assessed")
    assert not {c["youtube_channel_id"] for c in chans} & {SPZ, FUT}


def test_reference_profile_lists_external_references_and_never_an_owned_channel(session, client, fake):
    """An owned channel that carries a reference classification (an old row, or a mistake) is still left out."""
    from sqlalchemy import select
    _setup(session, client, fake)
    session.scalar(select(Channel).where(Channel.youtube_channel_id == NEWBIE)).classification = \
        "thumbnail_reference"
    session.scalar(select(Channel).where(Channel.youtube_channel_id == FUT)).classification = "creative_reference"
    session.commit()
    (res,) = _calls(("get_reference_channel_profile", {}))
    ids = [c["channel"]["youtube_channel_id"] for c in _ok(res)["channels"]]
    assert ids == [NEWBIE]


def test_real_stdio_server_refuses_a_write_when_writes_are_off(tmp_path):
    """Spawns `python -m backend.app.cli mcp` like Claude Code does; a write tool is refused and nothing is saved."""
    env = {k: v for k, v in os.environ.items() if k != "YTI_DATABASE_URL"}
    env["YTI_MCP_ALLOW_WRITES"] = "false"   # explicit, so a .env that turns writes on cannot change the test
    env["YTI_DATABASE_URL"] = f"sqlite:///{(tmp_path / 'mcp.db').as_posix()}"
    env["YTI_YOUTUBE_API_KEY"] = ""
    params = StdioServerParameters(command=sys.executable, args=["-m", "backend.app.cli", "mcp"],
                                   cwd=str(REPO_ROOT), env=env)

    async def run():
        async with Client(params, read_timeout_seconds=60) as c:
            w = await c.call_tool("propose_opportunity", {"title": "x", "evidence": [{"kind": "video",
                                                                                      "ref": "AAAAAAAAAA1"}]})
            after = await c.call_tool("list_opportunities", {})
            return w, after
    w, after = asyncio.run(run())
    assert w.is_error and "YTI_MCP_ALLOW_WRITES" in w.content[0].text
    assert _ok(after)["items"] == []


def test_every_answer_is_measured_and_oversized_answers_are_refused(session, client, fake, monkeypatch):
    import backend.app.mcp_server as M
    _setup(session, client, fake)
    M.RESPONSE_LOG.clear()
    res, = _calls(("list_research_groups", {}))
    size = M.response_bytes(_ok(res))
    rep = M.size_report()
    assert rep["list_research_groups"]["calls"] == 1 and rep["list_research_groups"]["max_bytes"] >= size // 2
    monkeypatch.setattr(M, "MAX_RESPONSE_BYTES", 10)
    big, = _calls(("list_research_groups", {}))
    assert big.is_error and "byte limit" in big.content[0].text and "smaller limit" in big.content[0].text
