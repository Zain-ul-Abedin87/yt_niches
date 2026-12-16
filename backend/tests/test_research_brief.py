"""Phase E: get_research_brief (service + MCP tool). One group per brief, raw values, cited evidence IDs."""
from __future__ import annotations

import asyncio
import json

import pytest

from backend.app.models import AudienceQuestion, CommentFetch, Video
from backend.app.services import groups as G
from backend.app.services.research import create_topic
from backend.app.services.research_brief import BriefError, build_research_brief
from backend.app.services.topics import pin_evidence
from backend.tests.test_groups_phase2 import FUT, GUN, SPZ, TECH, _world

DERIVED_WORDS = ("growth", "rate", "average", "avg", "ratio", "score", "rank", "per_day", "engagement")


def _setup(session, client, fake):
    w = _world(session, client, fake)  # firearms search "lever action" found NNNNNNNNNN1 by "newbie"
    t = create_topic(session, "Lever guns", query_text="lever action", group="firearms-survival")
    create_topic(session, "Drones", query_text="budget drone", group="technology")
    session.commit()
    session.add(Video(youtube_video_id="SSSSSSSSSS1", channel_id=w["spz"].id, title="Lever action basics"))
    session.add(Video(youtube_video_id="FFFFFFFFFF1", channel_id=w["fut"].id, title="Lever action phone mount"))
    f = CommentFetch(youtube_video_id="NNNNNNNNNN1", outcome="ok")
    session.add(f)
    session.flush()
    session.add(AudienceQuestion(fetch_id=f.id, youtube_video_id="NNNNNNNNNN1", youtube_comment_id="cq1",
                                 text="What scope fits this rifle?", position=1, like_count=4))
    pin_evidence(session, t.id, "channel", GUN, "same audience")
    session.commit()
    return w, t


def _keys(obj, out=None):
    out = set() if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            _keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _keys(v, out)
    return out


def test_brief_has_every_section_with_ids_urls_and_dates(session, client, fake):
    w, t = _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "lever guns")
    assert b["context"]["group"] == "firearms-survival" and b["topic"]["id"] == t.id
    assert [s["query"] for s in b["searches"]] == ["lever action"] and b["searches"][0]["id"] == "S1"
    v = b["videos"][0]
    assert v["id"] == "V1" and v["youtube_video_id"] == "NNNNNNNNNN1" and v["found_by"] == "S1"
    assert v["view_count"] == 40 and v["source_url"].endswith("NNNNNNNNNN1") and v["collected_at"]
    assert [c["youtube_channel_id"] for c in b["competitors"]] == [GUN]
    assert b["competitors"][0]["role_in_group"] == "competitor" and b["competitors"][0]["source_url"]
    q = b["audience_questions"][0]
    assert q["id"] == "Q1" and q["text"] == "What scope fits this rifle?" and "&lc=cq1" in q["source_url"]
    assert not ({"author", "author_name", "author_display_name"} & set(q))
    g = b["content_gaps"][0]
    assert g["search"] == "S1" and g["your_matching_uploads"][0]["youtube_video_id"] == "SSSSSSSSSS1"
    assert b["pinned"][0]["id"] == "P1" and b["pinned"][0]["owner_note"] == "same audience"
    for section in ("searches", "videos", "pinned", "competitors", "audience_questions", "content_gaps"):
        for item in b[section]:
            assert "source_url" in item and item["source_url"].startswith("https://www.youtube.com/")
            assert "collected_at" in item
    assert b["limitations"] and b["policy"]["derived_metrics_in_this_brief"] is False
    keys = _keys(b) - {"duration_seconds", "video_duration", "policy", "derived_metrics_approved",
                       "derived_metrics_in_this_brief"}
    assert not [k for k in keys for w_ in DERIVED_WORDS if w_ in k.lower()]


def test_brief_never_mixes_groups(session, client, fake):
    w, _ = _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "Lever guns")
    blob = json.dumps(b)
    assert TECH not in blob and FUT not in blob          # tech competitor and FuturesTech stay out
    assert "FFFFFFFFFF1" not in blob                     # FuturesTech upload is not firearms coverage
    assert {c["youtube_channel_id"] for c in b["your_channels_in_group"]} >= {SPZ}
    with pytest.raises(BriefError, match="belongs to research group 'firearms-survival'"):
        build_research_brief(session, "technology", "Lever guns")
    with pytest.raises(BriefError, match="never combines groups"):
        build_research_brief(session, "all", "Lever guns")
    with pytest.raises(G.GroupError, match="No research group"):
        build_research_brief(session, "cooking", "Lever guns")
    with pytest.raises(BriefError, match="Topics there: Drones"):
        build_research_brief(session, "technology", "nope")
    tb = build_research_brief(session, "technology", "Drones")
    assert {c["youtube_channel_id"] for c in tb["competitors"]} == {TECH}
    assert GUN not in json.dumps(tb) and tb["videos"] == [] and "Not run yet" in tb["searches"][0]["note"]


def test_owner_channels_are_never_competitors_or_search_evidence(session, client, fake):
    w, t = _setup(session, client, fake)
    fake.add_video(SPZ, "OOOOOOOOOO1", 99, "2026-12-10T00:00:00Z")
    fake.search_results["lever action"] = ["OOOOOOOOOO1", "NNNNNNNNNN1"]
    from backend.app.services.discovery import run_discovery
    run_discovery(session, client, query_ids=[t.query_id], force=True)
    session.commit()
    b = build_research_brief(session, "firearms-survival", str(t.id))
    assert [v["youtube_video_id"] for v in b["videos"]] == ["NNNNNNNNNN1"]
    assert SPZ not in {c["youtube_channel_id"] for c in b["competitors"]}


def test_mcp_tool_registered_and_errors_are_readable(session, client, fake):
    from mcp import Client

    from backend.app.mcp_server import TOOL_NAMES, server
    _setup(session, client, fake)
    assert "get_research_brief" in TOOL_NAMES

    async def call(args):
        async with Client(server) as c:
            return await c.call_tool("get_research_brief", args)
    ok = asyncio.run(call({"group": "firearms-survival", "topic": "Lever guns"}))
    assert not ok.is_error
    data = ok.structured_content.get("result", ok.structured_content) if ok.structured_content else \
        json.loads(ok.content[0].text)
    assert data["videos"][0]["id"] == "V1"
    bad = asyncio.run(call({"group": "unknown-group", "topic": "Lever guns"}))
    assert bad.is_error and "No research group" in bad.content[0].text


def test_brief_lists_report_sections_evidence_presence_and_missing_research(session, client, fake):
    _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "lever guns")
    assert len(b["report_sections"]) == 10
    assert b["report_sections"][6] == "Seven distinct video title ideas"
    inv = b["evidence_inventory"]
    # presence only, never counts (policy rows 46/62)
    assert inv["saved_searches"] == "present" and inv["stored_videos"] == "present" and len(b["videos"]) >= 1
    assert inv["audience_questions"] == "present" and inv["competitors_in_group"] == "present"
    assert not any(isinstance(v, int) and not isinstance(v, bool) for v in inv.values())
    # search volume / trends are always named as missing: no source is connected
    assert any("search volume" in m for m in b["missing_evidence"])
    assert not any("audience questions stored" in m for m in b["missing_evidence"])


def test_brief_names_missing_research_when_a_topic_has_no_evidence(session, client, fake):
    _world(session, client, fake)
    create_topic(session, "Empty idea", group="technology")
    session.commit()
    b = build_research_brief(session, "technology", "Empty idea")
    assert b["evidence_inventory"]["stored_videos"] == "none"
    joined = " ".join(b["missing_evidence"])
    assert ("No saved search" in joined or "have not run yet" in joined) and "No audience problems recorded" in joined
