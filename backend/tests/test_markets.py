"""Geographic/language research: one typed search stored per market, compared as raw results."""
import asyncio
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.api.routes import get_client
from backend.app.main import create_app
from backend.app.models import DiscoveryQuery
from backend.app.services.discovery import InvalidQuery, run_discovery
from backend.app.services.markets import (
    ENGLISH_MARKETS, add_market_queries, compare_markets, market_search_texts, parse_markets, search_cost,
)

A = "UC" + "a" * 22
B = "UC" + "b" * 22
C = "UC" + "c" * 22
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _iso(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _seed_fake(fake):
    for cid, handle in ((A, "zulu"), (B, "alpha"), (C, "mike")):
        fake.add_channel(cid, handle)
    fake.add_video(A, "AAAAAAAAAA1", 100, _iso(2))
    fake.add_video(B, "BBBBBBBBBB1", 100, _iso(2))
    fake.add_video(C, "CCCCCCCCCC1", 100, _iso(2))
    fake.search_results["bug out bag|US"] = ["AAAAAAAAAA1", "BBBBBBBBBB1"]
    fake.search_results["bug out bag|GB"] = ["CCCCCCCCCC1", "AAAAAAAAAA1"]


def test_parse_markets():
    assert parse_markets(None) == list(ENGLISH_MARKETS)
    assert parse_markets(" us, gb;US ") == ["US", "GB"]
    assert parse_markets(["ca", "AU"]) == ["CA", "AU"]
    for bad in ("USA", "U1", ",", []):
        with pytest.raises(InvalidQuery):
            parse_markets(bad)
    assert search_cost(1) == "1 search unit per run (1 per market)"
    assert search_cost(3).startswith("3 search units")


def test_add_market_queries_stores_one_query_per_region_and_is_idempotent(session):
    pairs = add_market_queries(session, "  bug   out bag ", "US,GB,CA", niche="survival", schedule="weekly")
    session.commit()
    assert [(q.region_code, q.relevance_language, created) for q, created in pairs] == [
        ("US", "en", True), ("GB", "en", True), ("CA", "en", True)]
    assert {q.query_text for q, _ in pairs} == {"bug out bag"}
    assert all(q.created_by == "user" and q.schedule == "weekly" and q.niche.name == "survival" for q, _ in pairs)
    again = add_market_queries(session, "bug out bag", ["GB", "AU"])
    assert [(q.region_code, created) for q, created in again] == [("GB", False), ("AU", True)]
    assert again[0][0].schedule == "weekly"  # existing settings untouched
    assert market_search_texts(session) == [("bug out bag", "en", ["US", "GB", "CA", "AU"])]


def test_compare_markets_shows_latest_run_per_market_in_api_order(session, client, fake):
    _seed_fake(fake)
    pairs = add_market_queries(session, "bug out bag", "US,GB,AU")
    session.commit()
    r = run_discovery(session, client, query_ids=[q.id for q, _ in pairs])
    assert r.status == "succeeded"
    searches = [p for res, p in fake.calls if res == "search"]
    assert sorted(p["regionCode"] for p in searches) == ["AU", "GB", "US"]  # one call per market
    assert all(p["relevanceLanguage"] == "en" for p in searches)

    cmp = compare_markets(session, "bug out bag", "en")
    assert [m.market for m in cmp.markets] == ["US", "GB", "AU"]
    us, gb, au = cmp.markets
    assert [h.youtube_video_id for h in us.hits] == ["AAAAAAAAAA1", "BBBBBBBBBB1"]
    assert [h.result_position for h in gb.hits] == [1, 2]
    assert au.hits == [] and au.observed_at is not None
    assert cmp.presence == {A: {"US": 1, "GB": 2}, B: {"US": 2}, C: {"GB": 1}}
    # rows sorted by channel name, never by a number
    assert [cid for cid, _, _ in cmp.presence_rows()] == [B, C, A]
    assert compare_markets(session, "bug out bag", "de").markets == []


def test_compare_markets_uses_only_the_latest_run(session, client, fake):
    _seed_fake(fake)
    (q, _), = add_market_queries(session, "bug out bag", "US")
    session.commit()
    run_discovery(session, client, query_ids=[q.id], now=datetime.now(timezone.utc) - timedelta(days=2))
    fake.search_results["bug out bag|US"] = ["BBBBBBBBBB1"]
    run_discovery(session, client, query_ids=[q.id])
    (m,) = compare_markets(session, "bug out bag").markets
    assert [h.youtube_video_id for h in m.hits] == ["BBBBBBBBBB1"]
    # a later run that returns nothing shows as an empty run, not as the older results
    fake.search_results["bug out bag|US"] = []
    run_discovery(session, client, query_ids=[q.id], force=True, now=datetime.now(timezone.utc) + timedelta(hours=1))
    (m,) = compare_markets(session, "bug out bag").markets
    assert m.hits == [] and m.observed_at is not None


@pytest.fixture
def api(client):
    app = create_app(run_migrations=False)
    app.dependency_overrides[get_client] = lambda: client
    return TestClient(app)


def test_market_api(api, fake):
    _seed_fake(fake)
    r = api.post("/api/discovery/markets", json={"query_text": "bug out bag", "markets": ["US", "GB"]})
    assert r.status_code == 201, r.text
    ids = [q["id"] for q in r.json()]
    assert [q["region"] for q in r.json()] == ["US", "GB"] and all(q["created"] for q in r.json())
    assert api.post("/api/discovery/markets", json={"query_text": "x", "markets": ["USA"]}).status_code == 422
    assert api.post("/api/discovery/markets", json={"query_text": "x", "markets": []}).status_code == 422
    assert api.post("/api/discovery/run", json={"query_ids": ids}).status_code == 200
    body = api.get("/api/discovery/markets", params={"query_text": "bug out bag"}).json()
    assert [m["region"] for m in body["markets"]] == ["US", "GB"]
    assert body["markets"][1]["results"][0]["video_id"] == "CCCCCCCCCC1"
    assert "Not search volume" in body["note"]
    assert {c["channel_id"]: c["positions"] for c in body["channels_by_market"]}[A] == {"US": 1, "GB": 2}
    assert api.get("/api/discovery/markets", params={"query_text": "nothing"}).status_code == 404


@pytest.fixture
def tc(monkeypatch, client):
    import backend.app.ui as ui
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    return TestClient(create_app(run_migrations=False))


def test_market_ui_save_run_and_compare(tc, fake, session):
    _seed_fake(fake)
    assert "English-speaking markets" in tc.get("/keywords").text
    r = tc.post("/ui/queries/markets", data={"query_text": "bug out bag", "markets": ["US", "GB"]},
                follow_redirects=False)
    assert r.status_code == 303 and "/keywords/markets?text=bug%20out%20bag" in r.headers["location"]
    assert "costs 2 search units" in r.headers["location"].replace("%20", " ")
    page = tc.get("/keywords")
    assert "Compare by market" in page.text
    r = tc.post("/ui/queries/markets/run", data={"text": "bug out bag", "lang": "en"}, follow_redirects=False)
    assert r.status_code == 303
    html = tc.get("/keywords/markets", params={"text": "bug out bag", "lang": "en"}).text
    assert "United Kingdom (GB)" in html and "CCCCCCCCCC1" in html and "not a ranking" in html
    # a second plain run inside 20 h spends nothing
    n = sum(1 for res, _ in fake.calls if res == "search")
    tc.post("/ui/queries/markets/run", data={"text": "bug out bag", "lang": "en"})
    assert sum(1 for res, _ in fake.calls if res == "search") == n
    assert tc.post("/ui/queries/markets", data={"query_text": "x"}, follow_redirects=False
                   ).headers["location"].startswith("/keywords?msg=Could%20not%20save")
    assert tc.get("/keywords/markets", params={"text": "nope"}, follow_redirects=False).status_code == 303
    session.expire_all()
    assert len(session.scalars(select(DiscoveryQuery)).all()) == 2


def test_market_mcp_tool(session, client, fake):
    from backend.app.mcp_server import TOOL_NAMES, WRITE_TOOLS
    assert "compare_search_markets" in TOOL_NAMES and "compare_search_markets" not in WRITE_TOOLS
    _seed_fake(fake)
    pairs = add_market_queries(session, "bug out bag", "US,GB")
    session.commit()
    run_discovery(session, client, query_ids=[q.id for q, _ in pairs])
    from backend.tests.test_mcp_server import _call, _payload
    body = _payload(asyncio.run(_call("compare_search_markets", {"query": "bug out bag"})))
    assert [m["region"] for m in body["markets"]] == ["US", "GB"]


def test_market_cli(tmp_path):
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{tmp_path / 'm.db'}", YTI_YOUTUBE_API_KEY="")
    def cli(*a):
        return subprocess.run([sys.executable, "-m", "backend.app.cli", *a], cwd=REPO, env=env,
                              capture_output=True, text=True)
    assert cli("init-db").returncode == 0
    r = cli("add-query", "bug out bag", "--markets", "US,GB,AU")
    assert r.returncode == 0, r.stderr
    assert "region=GB" in r.stdout and "costs 3 search units" in r.stdout
    r = cli("compare-markets", "bug out bag")
    assert r.returncode == 0 and "United Kingdom (GB)" in r.stdout and "never run" in r.stdout
    assert cli("add-query", "x", "--markets", "USA").returncode == 2
    assert cli("compare-markets", "nothing").returncode == 1


def test_german_markets_and_language(session, tc, fake):
    from backend.app.services.markets import GERMAN_MARKETS, market_name
    assert list(GERMAN_MARKETS) == ["DE", "AT", "CH"] and market_name("at") == "Austria"
    fake.add_channel(A, "zulu")
    fake.add_video(A, "AAAAAAAAAA1", 100, _iso(2))
    fake.search_results["Notfallrucksack|DE"] = ["AAAAAAAAAA1"]
    page = tc.get("/keywords").text
    assert "German-speaking markets" in page and 'value="de"' in page and "Austria (AT)" in page
    r = tc.post("/ui/queries/markets", data={"query_text": "Notfallrucksack", "markets": ["DE", "AT", "CH"],
                                             "relevance_language": "de", "run_now": "1"}, follow_redirects=False)
    assert r.status_code == 303 and "lang=de" in r.headers["location"]
    html = tc.get("/keywords/markets", params={"text": "Notfallrucksack", "lang": "de"}).text
    assert html.index("Germany (DE)") < html.index("Austria (AT)") < html.index("Switzerland (CH)")
    stored = session.scalars(select(DiscoveryQuery).order_by(DiscoveryQuery.id)).all()
    assert [(q.region_code, q.relevance_language) for q in stored] == [("DE", "de"), ("AT", "de"), ("CH", "de")]
    # the search call carried the language and region the owner chose
    searches = [p for res, p in fake.calls if res == "search"]
    assert searches and all(p.get("relevanceLanguage") == "de" for p in searches)


def test_side_by_side(session, client, fake, tc, api):
    from backend.app.services.markets import compare_queries, parse_query_ids
    _seed_fake(fake)
    fake.search_results["Notfallrucksack|DE"] = ["BBBBBBBBBB1"]
    from backend.app.services.discovery import add_query
    en, _ = add_query(session, "bug out bag", region_code="US", relevance_language="en")
    de, _ = add_query(session, "Notfallrucksack", region_code="DE", relevance_language="de")
    gb, _ = add_query(session, "bug out bag", region_code="GB", relevance_language="en")
    session.commit()
    assert parse_query_ids("3, #7 7 9") == [3, 7, 9]
    for bad in ("1", "1 2 3 4 5 6", "1 x"):
        with pytest.raises(InvalidQuery):
            parse_query_ids(bad)
    # before any run: columns exist, nothing returned, no quota spent reading
    n = len(fake.calls)
    sbs = compare_queries(session, [de.id, en.id])
    assert [m.market for m in sbs.columns] == [f"#{de.id}", f"#{en.id}"] and not sbs.presence
    assert len(fake.calls) == n
    run_discovery(session, client, query_ids=[en.id, de.id, gb.id])
    sbs = compare_queries(session, [en.id, de.id, gb.id, 999])
    assert sbs.missing == [999]
    assert sbs.presence[A] == {f"#{en.id}": 1, f"#{gb.id}": 2}
    assert sbs.presence[B] == {f"#{en.id}": 2, f"#{de.id}": 1}
    # sorted by channel name (alpha, mike, zulu), never by a number
    assert [cid for cid, _, _ in sbs.presence_rows()] == [B, C, A]
    # UI: ticked searches, page, run button that respects the 20-hour rule
    page = tc.get("/keywords").text
    assert 'form="sbs"' in page and "side by side" in page
    html = tc.get(f"/keywords/side-by-side?ids={en.id}&ids={de.id}").text
    assert "Notfallrucksack" in html and "not a ranking" in html and "DE · de" in html
    searches = sum(1 for res, _ in fake.calls if res == "search")
    r = tc.post("/ui/queries/side-by-side/run", data={"ids": [str(en.id), str(de.id)]}, follow_redirects=False)
    assert r.status_code == 303 and f"ids={en.id}&ids={de.id}" in r.headers["location"]
    assert sum(1 for res, _ in fake.calls if res == "search") == searches
    assert tc.get(f"/keywords/side-by-side?ids={en.id}", follow_redirects=False
                  ).headers["location"].startswith("/keywords?msg=Pick%202%20to%205")
    # API
    body = api.get("/api/discovery/side-by-side", params={"ids": [en.id, de.id]}).json()
    assert [s["column"] for s in body["searches"]] == [f"#{en.id}", f"#{de.id}"] and "not" in body["note"].lower()
    assert api.get("/api/discovery/side-by-side", params={"ids": [en.id, 999]}).status_code == 404
    assert api.get("/api/discovery/side-by-side", params={"ids": [en.id]}).status_code == 422


def test_side_by_side_cli(tmp_path):
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{tmp_path / 's.db'}", YTI_YOUTUBE_API_KEY="")
    def cli(*a):
        return subprocess.run([sys.executable, "-m", "backend.app.cli", *a], cwd=REPO, env=env,
                              capture_output=True, text=True)
    assert cli("init-db").returncode == 0
    assert cli("add-query", "Notfallrucksack", "--markets", "DE,AT", "--language", "de").returncode == 0
    r = cli("compare-queries", "1", "2")
    assert r.returncode == 0, r.stderr
    assert "#1" in r.stdout and "#2" in r.stdout and "never run" in r.stdout and "AT · de" in r.stdout
    assert cli("compare-queries", "1").returncode == 2
    assert cli("compare-queries", "1", "9").returncode == 1
