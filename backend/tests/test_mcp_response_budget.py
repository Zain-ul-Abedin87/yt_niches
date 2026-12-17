"""MCP answer size (17 Dec review, finding 4): a 32 KB default budget, per-tool budgets, smaller default pages,
paged answers cut to fit with a next_offset, and `fields` to keep only the item fields asked for.
MOCKED: fake YouTube client, test database, a real in-process MCP client; no network, no quota."""
from __future__ import annotations

import pytest

from backend.app.config import Settings
from backend.tests.test_mcp_tool_coverage import _calls, _ok
from backend.tests.test_research_brief import _setup

pytest.importorskip("mcp")
import backend.app.mcp_server as M  # noqa: E402


def _use(monkeypatch, **kw):
    s = Settings(_env_file=None, **kw)
    monkeypatch.setattr(M, "get_settings", lambda: s)
    return s


def test_default_budget_is_32kb_and_never_above_the_hard_cap(monkeypatch):
    _use(monkeypatch)
    assert M.byte_limit("list_tracked_channels") == 32_000
    _use(monkeypatch, mcp_tool_byte_limits={"list_tracked_channels": 500_000, "get_quota_status": 1})
    assert M.byte_limit("list_tracked_channels") == M.MAX_RESPONSE_BYTES == 120_000
    assert M.byte_limit("get_quota_status") == 4_000      # floor: one item must still fit
    with pytest.raises(ValueError):
        Settings(_env_file=None, mcp_max_response_bytes=500_000)


def test_smaller_default_pages():
    assert M._page(0, 0) == (M.DEFAULT_PAGE, 0) == (20, 0)
    assert M._page(1000, 5) == (M.MAX_PAGE, 5) == (100, 5)


def test_paged_answer_is_cut_to_fit_with_next_offset(session, client, fake, monkeypatch):
    _setup(session, client, fake)
    full, = _calls(("list_tracked_channels", {"limit": 100}))
    whole = _ok(full)
    n = len(whole["items"])
    assert n >= 2
    one_item = M.response_bytes({**whole, "items": whole["items"][:1]})
    _use(monkeypatch, mcp_tool_byte_limits={"list_tracked_channels": max(4_000, one_item + 600)})
    assert M.response_bytes(whole) > M.byte_limit("list_tracked_channels")   # a cut is really needed
    res, = _calls(("list_tracked_channels", {"limit": 100}))
    got = _ok(res)
    p = got["paging"]
    assert p["cut_to_fit"] is True and 1 <= p["returned"] < n and p["next_offset"] == p["returned"]
    assert M.response_bytes(got) <= M.byte_limit("list_tracked_channels")
    assert any("Cut to" in x for x in got["limitations"])
    assert got["items"] == whole["items"][:p["returned"]]     # nothing reordered or rewritten


def test_fields_keeps_only_what_was_asked(session, client, fake):
    _setup(session, client, fake)
    res, = _calls(("list_tracked_channels", {"fields": "title,youtube_channel_id"}))
    got = _ok(res)
    assert got["items"] and all(set(it) <= {"title", "youtube_channel_id"} for it in got["items"])
    assert got["paging"]["fields"] == ["title", "youtube_channel_id"]
    assert got["context"] and got["limitations"]          # the envelope stays whole


def test_unknown_field_is_a_readable_error(session, client, fake):
    _setup(session, client, fake)
    res, = _calls(("list_tracked_channels", {"fields": "title,rpm"}))
    assert res.is_error and "Unknown field(s) rpm" in res.content[0].text


def test_fields_is_offered_only_on_paged_tools():
    import asyncio
    from mcp import Client

    async def go():
        async with Client(M.server) as c:
            return {t.name: t.input_schema for t in (await c.list_tools()).tools}
    schemas = asyncio.run(go())
    assert "fields" in schemas["list_tracked_channels"]["properties"]
    assert "fields" not in schemas["get_quota_status"]["properties"]
    assert schemas["list_tracked_channels"]["properties"]["limit"]["default"] == 20


def test_unpaged_answer_over_budget_is_refused_not_cut(session, client, fake, monkeypatch):
    _setup(session, client, fake)
    monkeypatch.setattr(M, "MAX_RESPONSE_BYTES", 10)
    res, = _calls(("get_quota_status", {}))
    assert res.is_error and "byte limit" in res.content[0].text
