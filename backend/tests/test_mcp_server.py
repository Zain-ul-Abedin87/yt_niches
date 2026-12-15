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
