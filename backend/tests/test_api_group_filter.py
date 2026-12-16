"""Phase A, A1: every JSON list/read endpoint takes an optional research `group`.

Technology data must never appear in a firearms-survival response and vice versa. Mocked YouTube API
and in-memory database only.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend.app.api.routes import get_client
from backend.app.main import create_app
from backend.app.models import Alert, Report
from backend.app.services.audience import fetch_audience_questions
from backend.app.services.reports import build_report
from backend.app.services.research import add_note, create_topic

from .test_groups_phase2 import FUT, GUN, SPZ, TECH, TSL, _world

FIRE, TECHG = "firearms-survival", "technology"


@pytest.fixture
def world(session, client, fake):
    w = _world(session, client, fake)
    fake.add_video(TECH, "TTTTTTTTTT1", 100, "2026-12-10T00:00:00Z")
    fake.add_video(GUN, "GGGGGGGGGG1", 100, "2026-12-10T00:00:00Z")
    fake.comments["TTTTTTTTTT1"] = [("c1", "Which laptop for coding?", 3)]
    fake.comments["GGGGGGGGGG1"] = [("c2", "Is this legal in Texas?", 4)]
    from backend.app.services.collection import collect_tracked_channels
    collect_tracked_channels(session, client, recent_uploads=5, retention_days=30)
    session.commit()
    fetch_audience_questions(session, client, ["TTTTTTTTTT1", "GGGGGGGGGG1"])
    tt = create_topic(session, "best ai laptop", group=TECHG)
    ft = create_topic(session, "lever action history", group=FIRE)
    add_note(session, "tech note", subject_type="channel", subject_id=w["tech"].id)
    add_note(session, "gun note", subject_type="channel", subject_id=w["gun"].id)
    add_note(session, "tech topic note", subject_type="topic", subject_id=tt.id)
    add_note(session, "general note")
    session.add(Alert(alert_type="test", channel_id=w["tech"].id, message="tech alert"))
    session.add(Alert(alert_type="test", channel_id=w["gun"].id, message="gun alert"))
    build_report(session, "weekly_competitor", group=TECHG)
    build_report(session, "weekly_competitor", group=FIRE)
    build_report(session, "weekly_competitor")  # all research
    build_report(session, "topic", topic_id=tt.id)
    session.commit()
    w.update(tt=tt, ft=ft)
    return w


@pytest.fixture
def api(client):
    app = create_app(run_migrations=False)
    app.dependency_overrides[get_client] = lambda: client
    return TestClient(app)


def _ycids(rows):
    return {r["youtube_channel_id"] for r in rows}


def test_unknown_group_is_404_everywhere(api, world):
    for path in ["/api/channels", "/api/discovery/queries", "/api/emerging", "/api/notes", "/api/topics",
                 "/api/reports", "/api/alerts", "/api/audience/questions", "/api/topics/gaps",
                 f"/api/channels/{world['gun'].id}/performance"]:
        r = api.get(path, params={"group": "no-such-group"})
        assert r.status_code == 404, path
        assert "no-such-group" in r.json()["detail"]


def test_no_group_is_backward_compatible(api, world):
    assert {SPZ, TSL, FUT, GUN, TECH} <= _ycids(api.get("/api/channels").json())
    assert len(api.get("/api/notes").json()) == 4
    assert len([a for a in api.get("/api/alerts").json() if a["alert_type"] == "test"]) == 2
    assert len(api.get("/api/reports").json()) == 4


def test_channels_never_cross_groups(api, world):
    fire = _ycids(api.get("/api/channels", params={"group": FIRE}).json())
    tech = _ycids(api.get("/api/channels", params={"group": TECHG}).json())
    assert {SPZ, TSL, GUN} <= fire and not fire & {FUT, TECH}
    assert {FUT, TECH} <= tech and not tech & {SPZ, TSL, GUN}


def test_per_channel_reads_refuse_other_group(api, world):
    t, g = world["tech"].id, world["gun"].id
    assert api.get(f"/api/channels/{t}/performance", params={"group": FIRE}).status_code == 404
    assert api.get(f"/api/channels/{t}/performance", params={"group": TECHG}).status_code == 200
    assert api.get(f"/api/channels/{g}/video-observations", params={"group": TECHG}).status_code == 404
    assert api.get(f"/api/channels/{g}/video-observations", params={"group": FIRE}).status_code == 200
    assert api.get("/api/compare", params={"ids": f"{g},{t}", "group": FIRE}).status_code == 404
    ok = api.get("/api/compare", params={"ids": f"{g},{world['spz'].id}", "group": FIRE})
    assert ok.status_code == 200


def test_topics_notes_alerts_reports_by_group(api, world):
    assert [t["title"] for t in api.get("/api/topics", params={"group": TECHG}).json()] == ["best ai laptop"]
    assert [t["title"] for t in api.get("/api/topics", params={"group": FIRE}).json()] == ["lever action history"]
    assert {n["body"] for n in api.get("/api/notes", params={"group": TECHG}).json()} == {"tech note", "tech topic note"}
    assert {n["body"] for n in api.get("/api/notes", params={"group": FIRE}).json()} == {"gun note"}
    fire_alerts = [a["message"] for a in api.get("/api/alerts", params={"group": FIRE}).json()]
    tech_alerts = [a["message"] for a in api.get("/api/alerts", params={"group": TECHG}).json()]
    assert "gun alert" in fire_alerts and "tech alert" not in fire_alerts
    assert tech_alerts == ["tech alert"]
    fire_reports = api.get("/api/reports", params={"group": FIRE}).json()
    tech_reports = api.get("/api/reports", params={"group": TECHG}).json()
    assert len(fire_reports) == 1 and len(tech_reports) == 2  # tech: its weekly report + its topic brief
    for r in fire_reports:
        body = api.get(f"/api/reports/{r['id']}", params={"group": FIRE}).json()["markdown"]
        assert "techrival" not in body.lower()
        assert api.get(f"/api/reports/{r['id']}", params={"group": TECHG}).status_code == 404


def test_create_report_with_group(api, world, session):
    r = api.post("/api/reports", json={"report_type": "weekly_competitor", "group": TECHG})
    assert r.status_code == 201
    assert json.loads(session.get(Report, r.json()["id"]).params_json)["group"] == TECHG
    assert api.post("/api/reports", json={"report_type": "weekly_competitor", "group": "nope"}).status_code == 404


def test_audience_questions_and_gaps_by_group(api, world):
    fire = api.get("/api/audience/questions", params={"group": FIRE}).json()
    texts = [q["text"] for s in fire for c in s["channels"] for v in c["videos"] for q in v["questions"]]
    assert texts == ["Is this legal in Texas?"]
    tech = api.get("/api/audience/questions", params={"group": TECHG}).json()
    texts = [q["text"] for s in tech for c in s["channels"] for v in c["videos"] for q in v["questions"]]
    assert texts == ["Which laptop for coding?"]
    gaps = api.get("/api/topics/gaps", params={"group": TECHG}).json()
    assert [t["topic"]["title"] for t in gaps["topics"]] == ["best ai laptop"]
    assert api.get("/api/topics/gaps").status_code == 422


def test_discovery_queries_hits_and_emerging_by_group(api, world):
    fire_q = api.get("/api/discovery/queries", params={"group": FIRE}).json()
    tech_q = api.get("/api/discovery/queries", params={"group": TECHG}).json()
    assert "lever action" in {q["query"] for q in fire_q}
    assert "lever action" not in {q["query"] for q in tech_q} and "balcony garden" not in {q["query"] for q in tech_q}
    qid = next(q["id"] for q in fire_q if q["query"] == "lever action")
    assert api.get(f"/api/discovery/queries/{qid}/hits", params={"group": TECHG}).status_code == 404
    assert api.get(f"/api/discovery/queries/{qid}/hits", params={"group": FIRE}).status_code == 200
    em_fire = {e["youtube_channel_id"] for e in api.get("/api/emerging", params={"group": FIRE}).json()}
    em_tech = {e["youtube_channel_id"] for e in api.get("/api/emerging", params={"group": TECHG}).json()}
    assert "UC" + "n" * 22 in em_fire and "UC" + "n" * 22 not in em_tech
    assert "UC" + "d" * 22 not in em_fire | em_tech  # global search, no group
