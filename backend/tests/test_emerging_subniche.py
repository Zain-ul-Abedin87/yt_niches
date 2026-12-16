"""Emerging channels can be narrowed by the owner's own sub-niche label, on the page and over MCP; MCP can also
filter by recent upload date like the page. MOCKED: fake YouTube client, test database. Failed before this change."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from sqlalchemy import select

from backend.app.models import Channel, DiscoveryHit, Video
from backend.app.services.discovery import list_emerging
from backend.app.services.groups import review_discovered
from backend.tests.test_research_brief import _setup

NEWBIE = "UC" + "n" * 22


def _mcp(args):
    from mcp import Client

    from backend.app.mcp_server import server

    async def go():
        async with Client(server) as c:
            return await c.call_tool("list_emerging_channels", args)
    res = asyncio.run(go())
    assert not res.is_error, res.content
    sc = res.structured_content
    return sc.get("result", sc) if isinstance(sc, dict) else json.loads(res.content[0].text)


def test_subniche_filter_on_service_mcp_and_page(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    _setup(session, client, fake)
    ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == NEWBIE))
    review_discovered(session, ch.id, candidate_niche="firearms", candidate_subniche="lever guns")
    session.commit()
    ids = lambda views: [v.channel.youtube_channel_id for v in views]
    assert NEWBIE in ids(list_emerging(session, candidate_subniche="lever guns"))
    assert ids(list_emerging(session, candidate_subniche="drones")) == []
    got = [i["youtube_channel_id"] for i in _mcp({"group": "all", "candidate_subniche": "lever guns"})["items"]]
    assert got == [NEWBIE]
    assert _mcp({"group": "all", "candidate_subniche": "drones"})["items"] == []
    tc = _tc(client, monkeypatch)
    assert "Channel newbie" in tc.get("/emerging?subniche=lever+guns").text
    assert "Channel newbie" not in tc.get("/emerging?subniche=drones").text


def test_mcp_upload_recency_filter(session, client, fake):
    _setup(session, client, fake)
    ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == NEWBIE))
    for v in session.scalars(select(Video).where(Video.channel_id == ch.id)):
        v.published_at = datetime(2026, 11, 1, tzinfo=timezone.utc)
    for h in session.scalars(select(DiscoveryHit).where(DiscoveryHit.youtube_channel_id == NEWBIE)):
        h.video_published_at = datetime(2026, 11, 1, tzinfo=timezone.utc)   # the search result's own date
    session.commit()
    ids = lambda d: [i["youtube_channel_id"] for i in _mcp({"group": "all", "uploaded_on_or_after": d})["items"]]
    assert NEWBIE in ids("2026-10-01")
    assert NEWBIE not in ids("2026-12-01")
