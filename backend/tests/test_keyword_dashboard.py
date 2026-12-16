"""P2: the Keyword Research page puts a phrase's saved searches (automated, dated), related phrases, manual market
evidence with its history and the external sources' status in one place. MOCKED YouTube data, in-process HTTP."""
from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from backend.app.services import intelligence as I
from backend.app.services.discovery import add_query, run_discovery
from backend.tests.test_groups_phase2 import _iso


def _client(client, monkeypatch):
    import backend.app.main as main
    import backend.app.ui as ui
    from backend.app.main import create_app
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    t = TestClient(create_app(run_migrations=False))
    t.post("/ui/privacy/accept")
    return t


def test_phrase_lookup_shows_everything_with_its_provenance(session, client, fake, monkeypatch):
    fake.add_channel("UC" + "q" * 22, "freshbushcraft", subs="850")
    fake.add_video("UC" + "q" * 22, "QQQQQQQQQQ1", 12, _iso(2))
    fake.search_results["bushcraft shelter"] = ["QQQQQQQQQQ1"]
    q, _ = add_query(session, "bushcraft shelter", group=None, region_code="US")
    add_query(session, "bushcraft shelter in rain", group=None, region_code="US")
    session.commit()
    run_discovery(session, client, query_ids=[q.id], force=True)
    for d, v in ((date(2026, 11, 20), "48"), (date(2026, 12, 10), "71")):
        I.record_keyword_evidence(session, "bushcraft shelter", source_type="google_trends_relative",
                                  observation=f"MOCK trends reading {d}", value_text=v,
                                  source_url="https://trends.google.com/", observed_on=d)
    session.commit()
    t = _client(client, monkeypatch)
    page = t.get("/keywords", params={"phrase": "bushcraft shelter"}).text
    auto = page.index("(automated, dated runs)")
    manual = page.index("(manual, newest first")
    assert auto < manual
    assert f"#{q.id}" in page[auto:manual] and "runs stored: 20" in page[auto:manual]
    assert "MOCK trends reading" not in page[auto:manual]          # manual rows never in the automated block
    assert page.index("MOCK trends reading 2026-12-10") < page.index("MOCK trends reading 2026-11-20")
    assert 'shown by the source as "71"' in page and "bushcraft shelter in rain" in page
    assert "Google Ads API, Keyword Planner" in page and "not_connected" in page and "manual_only" in page
    assert "/research-workflow?phrase=bushcraft%20shelter" in page
    assert "search volume" in page.lower() and "not available" in page


def test_page_without_a_phrase_still_lists_searches_and_sources(session, client, monkeypatch):
    add_query(session, "budget drone", group=None)
    session.commit()
    t = _client(client, monkeypatch)
    page = t.get("/keywords").text
    assert "budget drone" in page and "Look up a phrase" in page and "External keyword sources" in page
    assert "(automated, dated runs)" not in page
