"""MCP tool research_from_input: one input -> stored-data research, read-only, group-separated.
MOCKED: test database only; no YouTube call, no quota, no AI."""
from __future__ import annotations

import pytest

from backend.app.models import Channel, Video
from backend.tests.test_research_context import world  # noqa: F401  (fixture)
from backend.tests.test_topic_compare import _mcp, _ok

pytest.importorskip("mcp")


def _counts(session):
    session.expire_all()
    return session.query(Channel).count(), session.query(Video).count()


def test_keyword_returns_group_separated_channels_and_honest_notes(session, world):  # noqa: F811
    before = _counts(session)
    d = _ok(_mcp("research_from_input", {"text": "lever action rifle"}))
    names = [c["title"] for c in d["channels"]]
    assert "Rifle Bench" in names and "Lever Gun Life" in names
    assert "Cocina Rapida" not in names
    assert [c["title"] for c in d["own_channels"]] == ["Survival Pulse Zone"]
    assert all(c["match"] in ("close", "partial") for c in d["channels"])
    assert d["input"]["taken_as"] == "keyword"
    assert any("not YouTube search volume" in n for n in d["notes"])
    srcs = {n["source"] for n in d["niches"]}
    assert "user_provided" in srcs and "shared_wording" in srcs
    for bad in ("score", "growth", "viral", "outlier", "rpm", "revenue", "volume"):
        assert not any(bad in k.lower() for k in d)
    assert _counts(session) == before  # nothing written


def test_owned_channel_link_never_mixes_groups(session, world):  # noqa: F811
    d = _ok(_mcp("research_from_input", {"text": "https://www.youtube.com/@survivalpulsezone"}))
    assert d["input"]["role"] == "owned"
    names = [c["title"] for c in d["channels"]]
    assert "Phone Lab" not in names and "FuturesTech" not in names
    assert "Rifle Bench" in names


def test_group_argument_scopes_results(session, world):  # noqa: F811
    d = _ok(_mcp("research_from_input", {"text": "phone", "group": "technology"}))
    names = [c["title"] for c in d["channels"]]
    assert "Rifle Bench" not in names and "Lever Gun Life" not in names
