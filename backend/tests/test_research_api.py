"""JSON API for discovery, review, notes, topics, reports, alerts; local-server protection."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.api.routes import get_client
from backend.app.main import _hostname, create_app

A = "UC" + "a" * 22


def _iso(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def api(client):
    app = create_app(run_migrations=False)
    app.dependency_overrides[get_client] = lambda: client
    return TestClient(app)


def _query(api, text="lever action", **kw):
    r = api.post("/api/discovery/queries", json={"query_text": text, "niche": "firearms", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_query_create_dedup_update_and_validation(api):
    q = _query(api, "  lever   action ", schedule="daily")
    assert q["query"] == "lever action" and q["created"] is True and q["created_by"] == "user"
    again = _query(api, "lever action")
    assert again["id"] == q["id"] and again["created"] is False
    r = api.patch(f"/api/discovery/queries/{q['id']}", json={"schedule": "weekly", "enabled": False})
    assert r.json()["schedule"] == "weekly" and r.json()["enabled"] is False
    assert api.post("/api/discovery/queries", json={"query_text": "x", "schedule": "hourly"}).status_code == 422
    assert api.post("/api/discovery/queries", json={"query_text": "x", "max_results": 51}).status_code == 422
    assert api.patch("/api/discovery/queries/999", json={"enabled": True}).status_code == 404
    assert [x["id"] for x in api.get("/api/discovery/queries").json()] == [q["id"]]


def test_run_discovery_then_emerging_review_and_hits(api, fake):
    fake.add_channel(A, "newgun")
    fake.add_video(A, "AAAAAAAAAA1", 120, _iso(3))
    fake.search_results["lever action"] = ["AAAAAAAAAA1"]
    q = _query(api)
    assert api.post("/api/discovery/run", json={"query_ids": [999]}).status_code == 404
    r = api.post("/api/discovery/run", json={"query_ids": [q["id"]]})
    assert r.status_code == 200, r.text
    assert r.json()["new_channel_ids"] == [A] and r.json()["hits_recorded"] == 1
    # second run inside 20 h is skipped, no extra search call
    searches = sum(1 for res, _ in fake.calls if res == "search")
    r2 = api.post("/api/discovery/run", json={"query_ids": [q["id"]]}).json()
    assert len(r2["queries_skipped"]) == 1 and r2["queries_skipped"][0].startswith("lever action (ran ")
    assert sum(1 for res, _ in fake.calls if res == "search") == searches

    hits = api.get(f"/api/discovery/queries/{q['id']}/hits").json()
    assert hits[0]["video_id"] == "AAAAAAAAAA1" and hits[0]["position"] == 1 and hits[0]["observed_at"]

    em = api.get("/api/emerging").json()
    assert len(em) == 1 and em[0]["youtube_channel_id"] == A
    assert em[0]["classification"] == "unclassified"  # never auto-labelled a competitor
    assert "Historical evidence is not yet sufficient to confirm growth" in em[0]["evidence_statement"]
    assert em[0]["search_hits"][0]["query"] == "lever action"
    cid = em[0]["id"]

    assert api.post(f"/api/channels/{cid}/classify", json={"classification": "owned"}).status_code == 422
    assert api.post(f"/api/channels/{cid}/classify",
                    json={"classification": "niche_competitor"}).json()["classification"] == "niche_competitor"
    assert api.post(f"/api/channels/{cid}/review", json={"action": "ignore"}).json()["review_status"] == "ignored"
    assert api.get("/api/emerging").json() == []
    assert len(api.get("/api/emerging", params={"status": "ignored"}).json()) == 1
    assert api.post("/api/channels/9999/review", json={"action": "track"}).status_code == 404


def test_notes_topics_reports_alerts(api, fake):
    assert api.post("/api/notes", json={"body": "x", "kind": "fact"}).status_code == 422  # fact needs a source
    assert api.post("/api/notes", json={"body": "x", "kind": "guess"}).status_code == 422
    n = api.post("/api/notes", json={"body": "Ammo prices rose", "kind": "fact",
                                     "source_url": "https://www.bls.gov/cpi/"}).json()
    assert n["kind"] == "fact" and n["created_by"] == "user"

    t = api.post("/api/topics", json={"title": "Lever guns", "niche": "firearms"})
    assert t.status_code == 201 and t.json()["query"] == "Lever guns"
    tid = t.json()["id"]
    api.post("/api/notes", json={"body": "Viewers may want price comparisons", "kind": "hypothesis",
                                 "subject_type": "topic", "subject_id": tid})
    assert api.post("/api/notes", json={"body": "x", "subject_type": "topic"}).status_code == 422
    assert [x["kind"] for x in api.get("/api/notes", params={"subject_type": "topic"}).json()] == ["hypothesis"]
    assert api.get("/api/topics").json()[0]["id"] == tid

    brief = api.post("/api/reports", json={"report_type": "topic", "topic_id": tid})
    assert brief.status_code == 201
    md = brief.json()["markdown"]
    assert md.index("## Hypotheses") < md.index("## Missing evidence")
    assert "Viewers may want price comparisons" in md
    assert api.post("/api/reports", json={"report_type": "topic", "topic_id": 999}).status_code == 404
    assert api.post("/api/reports", json={"report_type": "topic"}).status_code == 422
    assert api.post("/api/reports", json={"report_type": "rpm_estimate"}).status_code == 422
    rid = brief.json()["id"]
    assert api.get(f"/api/reports/{rid}").json()["markdown"] == md
    assert api.get("/api/reports").json()[0]["id"] == rid and "markdown" not in api.get("/api/reports").json()[0]
    assert api.get("/api/reports/999").status_code == 404

    fake.add_channel(A, "newgun")
    # An on-topic upload: a hit whose title lacks the search words is marked likely off topic and its
    # new-channel alert is filed as read (test_relevance.py covers that path).
    fake.add_video(A, "AAAAAAAAAA1", 120, _iso(3), title="Lever action carbine first look")
    fake.search_results["lever action"] = ["AAAAAAAAAA1"]
    q = _query(api)
    api.post("/api/discovery/run", json={"query_ids": [q["id"]]})
    alerts = api.get("/api/alerts", params={"unread_only": True}).json()
    assert alerts and alerts[0]["delivered_via"] == "in_app"
    assert api.post(f"/api/alerts/{alerts[0]['id']}/read").json()["read_at"]
    assert api.get("/api/alerts", params={"unread_only": True}).json() == []


def test_api_output_has_no_derived_figures(api, fake):
    fake.add_channel(A, "newgun")
    fake.add_video(A, "AAAAAAAAAA1", 120, _iso(3))
    fake.search_results["lever action"] = ["AAAAAAAAAA1"]
    q = _query(api)
    api.post("/api/discovery/run", json={"query_ids": [q["id"]]})
    keys: set[str] = set()

    def walk(o):
        if isinstance(o, dict):
            keys.update(k.lower() for k in o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(api.get("/api/emerging").json())
    walk(api.get("/api/discovery/queries").json())
    import re
    # Whole words of the key ("video_duration" contains "ratio" but isn't one).
    banned = re.compile(r"(^|_)(per_day|avg|average|ratios?|scores?|growth|rank(ing)?s?|outliers?|rpm|estimates?)(_|$)")
    for k in keys:
        assert not banned.search(k), k
    assert banned.search("engagement_ratio") and banned.search("views_per_day") and banned.search("rank")


# ---- local-server protection --------------------------------------------------
def test_hostname_parsing():
    assert _hostname("127.0.0.1:8000") == "127.0.0.1"
    assert _hostname("LOCALHOST") == "localhost"
    assert _hostname("[::1]:8000") == "[::1]"
    assert _hostname("") == ""


def test_unknown_host_refused(api):
    assert api.get("/api/quota", headers={"host": "evil.example:8000"}).status_code == 400
    assert api.get("/api/discovery/queries", headers={"host": "localhost:8000"}).status_code == 200


def test_cross_site_writes_refused_same_origin_allowed(api):
    body = {"query_text": "lever action"}
    r = api.post("/api/discovery/queries", json=body, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    r = api.post("/api/discovery/queries", json=body, headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403
    r = api.post("/api/discovery/queries", json=body, headers={"origin": "null"})
    assert r.status_code == 403
    r = api.post("/ui/notes", data={"body": "x"}, headers={"origin": "http://localhost:3000"})
    assert r.status_code == 403
    assert api.get("/api/discovery/queries").json() == []  # nothing was stored
    r = api.post("/api/discovery/queries", json=body,
                 headers={"origin": "http://testserver", "sec-fetch-site": "same-origin"})
    assert r.status_code == 201
    # reads from anywhere are fine (the browser's same-origin policy hides the response)
    assert api.get("/api/discovery/queries", headers={"origin": "https://evil.example"}).status_code == 200
