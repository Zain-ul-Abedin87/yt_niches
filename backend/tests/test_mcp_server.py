"""MCP server: tool list, read tools, write gate, no secrets; plus a real stdio connection."""
import asyncio
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from backend.app.config import REPO_ROOT, get_settings
from backend.app.mcp_server import TOOL_NAMES, WRITE_TOOLS, server
from backend.app.models import ResearchNote
from backend.app.services.channels import add_owned_channel
from backend.app.services.discovery import add_query, run_discovery

mcp = pytest.importorskip("mcp")
from mcp import Client, StdioServerParameters  # noqa: E402

A = "UC" + "a" * 22
OWN = "UC" + "o" * 22


def _iso(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _payload(res):
    assert not res.is_error, res.content
    if res.structured_content is not None:
        sc = res.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    return json.loads(res.content[0].text)


async def _call(name, args=None):
    async with Client(server) as c:
        return await c.call_tool(name, args or {})


def _seed(session, client, fake):
    fake.add_channel(OWN, "mine")
    fake.add_channel(A, "newgun")
    fake.add_video(A, "AAAAAAAAAA1", 120, _iso(3))
    fake.search_results["lever action"] = ["AAAAAAAAAA1"]
    add_owned_channel(session, client, "@mine", niche_label="firearms")
    q, _ = add_query(session, "lever action", niche="firearms")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    return q


def test_tool_list_matches_and_has_no_sql_tool():
    async def run():
        async with Client(server) as c:
            return {t.name for t in (await c.list_tools()).tools}
    names = asyncio.run(run())
    assert names == set(TOOL_NAMES)
    assert not any("sql" in n or "query_db" in n or "exec" in n for n in names)


def test_read_tools_return_raw_data(session, client, fake):
    _seed(session, client, fake)
    chans = _payload(asyncio.run(_call("list_tracked_channels")))["items"]
    assert {c["youtube_channel_id"] for c in chans} == {OWN, A}
    assert all("collected_at" in c["latest_observation"] for c in chans)
    em = _payload(asyncio.run(_call("list_emerging_channels")))["items"]
    assert em[0]["youtube_channel_id"] == A and "not yet sufficient" in em[0]["evidence_statement"]
    assert em[0]["search_hits"][0]["query"] == "lever action"
    prof = _payload(asyncio.run(_call("get_channel_profile", {"channel": "@mine"})))
    assert prof["channel"]["classification"] == "owned"
    ups = _payload(asyncio.run(_call("get_recent_channel_uploads", {"channel": A})))
    assert ups[0]["youtube_video_id"] == "AAAAAAAAAA1" and ups[0]["view_count"] == 120
    snaps = _payload(asyncio.run(_call("get_video_snapshots", {"video_id": "AAAAAAAAAA1"})))
    assert snaps[0]["view_count"] == 120
    assert _payload(asyncio.run(_call("search_public_videos", {"text": "AAAAAAAAAA1"})))[0]["title"]
    assert _payload(asyncio.run(_call("get_channel_observations", {"channel": A})))
    assert _payload(asyncio.run(_call("list_discovery_queries")))["items"][0]["query"] == "lever action"
    missing = asyncio.run(_call("get_video_metadata", {"video_id": "nope"}))
    assert missing.is_error


def test_write_tools_refuse_by_default(session, client, fake):
    _seed(session, client, fake)
    assert get_settings().mcp_allow_writes is False
    for name, args in (("create_research_note", {"body": "x"}), ("discover_emerging_channels", {}),
                       ("generate_research_report", {"report_type": "quota"})):
        res = asyncio.run(_call(name, args))
        assert res.is_error and "YTI_MCP_ALLOW_WRITES" in str(res.content), name
    assert session.scalar(select(ResearchNote)) is None
    assert set(WRITE_TOOLS) < set(TOOL_NAMES)


def test_write_tools_work_when_enabled(session, client, fake, monkeypatch):
    _seed(session, client, fake)
    monkeypatch.setenv("YTI_MCP_ALLOW_WRITES", "true")
    get_settings.cache_clear()
    try:
        out = _payload(asyncio.run(_call("create_research_note", {"body": "seen", "kind": "observation"})))
        assert out["saved"]
        session.expire_all()
        assert session.scalar(select(ResearchNote)).created_by == "mcp"
        bad = asyncio.run(_call("create_research_note", {"body": "claim", "kind": "fact"}))
        assert bad.is_error  # facts need a source
        rep = _payload(asyncio.run(_call("generate_research_report", {"report_type": "emerging_discovery"})))
        assert "Channel newgun" in rep["markdown"]
    finally:
        get_settings.cache_clear()


def test_quota_status_never_exposes_key(monkeypatch):
    monkeypatch.setenv("YTI_YOUTUBE_API_KEY", "SECRET-KEY-123")
    get_settings.cache_clear()
    try:
        res = asyncio.run(_call("get_quota_status"))
        assert "SECRET-KEY-123" not in json.dumps(_payload(res))
    finally:
        get_settings.cache_clear()


def test_real_stdio_connection(tmp_path):
    """Spawns `python -m backend.app.cli mcp` as Claude Code would and talks to it over stdio."""
    env = {k: v for k, v in os.environ.items() if k != "YTI_DATABASE_URL"}
    env["YTI_DATABASE_URL"] = f"sqlite:///{(tmp_path / 'mcp.db').as_posix()}"
    env["YTI_YOUTUBE_API_KEY"] = ""
    params = StdioServerParameters(command=sys.executable, args=["-m", "backend.app.cli", "mcp"],
                                   cwd=str(REPO_ROOT), env=env)

    async def run():
        async with Client(params, read_timeout_seconds=60) as c:
            tools = {t.name for t in (await c.list_tools()).tools}
            chans = await c.call_tool("list_tracked_channels", {})
            quota = await c.call_tool("get_quota_status", {})
            return tools, chans, quota
    tools, chans, quota = asyncio.run(run())
    assert tools == set(TOOL_NAMES)
    assert _payload(chans)["items"] == []
    assert _payload(quota)["writes_enabled"] is False


# ---------------------------------------------------------------- Milestone G: niche tools (MOCKED DATA)

def test_niche_tools_read_stored_rows_and_never_run_a_search(session, client, fake):
    from backend.tests.test_niche_radar import AR, ES, _researched_tech
    cat, q = _researched_tech(session, client, fake)
    session.commit()
    calls = len(fake.calls)

    ls = _payload(asyncio.run(_call("list_niches", {"group": "technology", "q": "robot"})))
    assert [i["slug"] for i in ls["items"]] == [cat.slug]
    assert ls["items"][0]["status"] == "researched" and ls["items"][0]["searches_run"] == 1
    assert any("not YouTube search volume" in x for x in ls["limitations"])
    assert ls["context"]["group"] == "technology"
    allv = _payload(asyncio.run(_call("list_niches", {"limit": 500})))
    assert allv["paging"]["limit"] <= 100 and allv["paging"]["total"] >= 21

    ex = _payload(asyncio.run(_call("explore_niche", {"slug": cat.slug, "group": "technology"})))
    assert ex["name"] == "Robot vacuums" and ex["seeds"] == ["robot vacuum review"]
    assert {s["name"] for s in ex["sub_niches"]} == {"Mops", "Lidar"}
    ids = {c["channel_id"] for c in ex["channel_examples"]}
    assert ES in ids
    hidden = [c for c in ex["channel_examples"] if c["channel_id"] == AR]
    assert not hidden or (hidden[0]["subscribers"] is None and hidden[0]["subscribers_hidden"] is True)
    assert {v["video_id"] for v in ex["video_examples"]} >= {"ESESESESES1"}

    ch = _payload(asyncio.run(_call("get_niche_channels", {"slug": cat.slug, "group": "technology",
                                                            "sort": "subs_desc"})))
    assert ch["paging"]["total"] == 3 and ch["paging"]["page"] == 1
    assert all("stats_collected_at" in r and "created_at" in r for r in ch["items"])
    bad = asyncio.run(_call("get_niche_channels", {"slug": cat.slug, "sort": "score"}))
    assert bad.is_error and "sort must be one of" in str(bad.content)

    vids = _payload(asyncio.run(_call("get_niche_videos", {"slug": cat.slug, "group": "technology",
                                                           "window": "all", "sort": "views"})))
    assert [v["video_id"] for v in vids["items"]][0] == "ESESESESES1"
    assert all("views_collected_at" in v for v in vids["items"])
    assert asyncio.run(_call("get_niche_videos", {"slug": cat.slug, "window": "custom"})).is_error

    ideas = _payload(asyncio.run(_call("get_niche_ideas", {"slug": cat.slug, "group": "technology"})))
    assert ideas["niche"] == "Robot vacuums" and ideas["seeds_used"]
    assert {k["evidence"] for k in ideas["keywords"]} <= {"observed", "generated"}
    assert all(k["channels"] is None for k in ideas["keywords"] if k["evidence"] == "generated")

    plan = _payload(asyncio.run(_call("get_niche_refresh_plan", {"slug": cat.slug, "group": "technology"})))
    assert [s["query"] for s in plan["searches"]] == ["robot vacuum review"]
    assert plan["searches"][0]["state"] == "recent" and plan["searches"][0]["last_run_results"] == 3
    assert plan["quota_estimate"]["searches_to_run"] == 0 and plan["quota_estimate"]["fits_today"] is True
    assert "robot mop" in plan["seeds_not_saved"]
    assert plan["recent_runs"][0]["searches"] == ["robot vacuum review"]

    missing = asyncio.run(_call("explore_niche", {"slug": "no-such-niche"}))
    assert missing.is_error and "list_niches" in str(missing.content)
    # every one of these read stored rows: the fake YouTube client saw no new call
    assert len(fake.calls) == calls
    for name in ("list_niches", "explore_niche", "get_niche_channels", "get_niche_videos", "get_niche_ideas",
                 "get_niche_refresh_plan"):
        assert name in TOOL_NAMES and name not in WRITE_TOOLS


def test_niche_tools_keep_groups_separate(session, client, fake):
    from backend.tests.test_niche_radar import _researched_tech
    cat, q = _researched_tech(session, client, fake, group="technology")
    session.commit()
    ch = _payload(asyncio.run(_call("get_niche_channels", {"slug": cat.slug, "group": "firearms-survival"})))
    assert ch["paging"]["total"] == 0 and ch["items"] == []
    plan = _payload(asyncio.run(_call("get_niche_refresh_plan", {"slug": cat.slug, "group": "firearms-survival"})))
    assert plan["searches"] == [] and plan["last_researched"] is None
