"""Saved filters on Discover Channels: save the filters that are on, reopen them by name, delete them.
Stored in app_settings (no migration); only the page's own filter fields are kept. MOCKED test database.
Failed before this change (no such routes or service)."""
from __future__ import annotations

import pytest

from backend.app.models import AppSetting
from backend.app.services import saved_filters as SF
from backend.tests.test_research_brief import _setup

NEWBIE = "UC" + "n" * 22


def test_clean_query_keeps_only_page_fields_in_fixed_order():
    q = SF.clean_query("?sort=created&created_after=2026-01-01&evil=1&page=3&group=x&niche=&language=de")
    assert q == "created_after=2026-01-01&sort=created&language=de"
    assert SF.clean_query("") == ""
    assert SF.clean_query("page=2") == ""


def test_save_replace_list_delete(session):
    SF.save_filter(session, "  German  new ", "language=de&created_after=2026-06-01")
    SF.save_filter(session, "Alpha", "status=tracked")
    SF.save_filter(session, "german new", "language=de")  # same name, any case: replaced, not duplicated
    names = [d["name"] for d in SF.list_filters(session)]
    assert names == ["Alpha", "german new"]
    assert SF.list_filters(session)[1]["query"] == "language=de"
    with pytest.raises(SF.SavedFilterError):
        SF.save_filter(session, "", "language=de")
    with pytest.raises(SF.SavedFilterError):
        SF.save_filter(session, "empty", "page=2&group=tech")
    assert SF.delete_filter(session, "ALPHA") is True
    assert SF.delete_filter(session, "nope") is False
    assert [d["name"] for d in SF.list_filters(session)] == ["german new"]


def test_limit_and_broken_json(session):
    for i in range(SF.MAX_FILTERS):
        SF.save_filter(session, f"f{i:02d}", "status=tracked")
    with pytest.raises(SF.SavedFilterError, match="30 saved filters"):
        SF.save_filter(session, "one more", "status=tracked")
    SF.save_filter(session, "f00", "status=reviewed")  # replacing an existing name is still allowed
    session.get(AppSetting, SF.KEY).value = "{not json"
    assert SF.list_filters(session) == []


def test_page_save_reopen_and_delete(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    _setup(session, client, fake)
    tc = _tc(client, monkeypatch)
    page = tc.get("/emerging?status=discovered&sort=created&page=1")
    assert page.status_code == 200
    assert 'name="query" value="status=discovered&amp;sort=created"' in page.text
    assert "Saved filters:" not in page.text
    assert 'action="/ui/saved-filters/save"' not in tc.get("/emerging").text  # nothing on, nothing to save
    r = tc.post("/ui/saved-filters/save", data={"name": "New finds", "query": "status=discovered&sort=created&x=1"},
                follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/emerging?status=discovered&sort=created&msg=")
    page = tc.get("/emerging")
    assert "Saved filters:" in page.text
    assert 'href="/emerging?status=discovered&amp;sort=created">New finds</a>' in page.text
    opened = tc.get("/emerging?status=discovered&sort=created")
    assert opened.status_code == 200 and 'value="status=discovered&amp;sort=created"' in opened.text
    r = tc.post("/ui/saved-filters/save", data={"name": "", "query": "status=discovered"}, follow_redirects=False)
    assert "Give%20the%20filter%20a%20name" in r.headers["location"]
    r = tc.post("/ui/saved-filters/delete", data={"name": "New finds"}, follow_redirects=False)
    assert "Deleted%20saved%20filter" in r.headers["location"]
    assert "Saved filters:" not in tc.get("/emerging").text
