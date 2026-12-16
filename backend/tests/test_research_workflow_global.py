"""P1: one research workflow that needs no owned channel or competitor, keeps groups apart, labels automated
discovery apart from manual records, and lists missing evidence with next actions. MOCKED YouTube data."""
from __future__ import annotations

import json
from datetime import date

from sqlalchemy import select

from backend.app.models import Channel
from backend.app.services import intelligence as I
from backend.app.services import research_workflow as W
from backend.app.services.discovery import run_discovery
from backend.app.services.research import create_topic
from backend.tests.test_groups_phase2 import _iso
from backend.tests.test_research_workflow import _call, _payload, _setup

NEW = "UC" + "q" * 22
RIVAL = "UC" + "r" * 22


def test_empty_database_gives_an_incomplete_report_with_next_actions(session):
    r = I.research_workflow(session, "bushcraft shelter")
    assert r["needs_owned_channel"] is False and r["scope"] == "global"
    assert r["stage"] == "evidence incomplete"
    assert any("No saved YouTube search" in m for m in r["missing_evidence"])
    first = r["next_actions"][0]
    assert first["kind"] == "automated discovery" and "quota" in first["cost"]
    assert r["discovery"]["newly_discovered_channels"] == [] and r["discovery"]["verified_fast_growing_channels"] == []
    assert any(a["kind"] == "manual research" for a in r["next_actions"])


def _global_world(session, client, fake):
    fake.add_channel(NEW, "freshbushcraft", subs="850")
    fake.add_video(NEW, "QQQQQQQQQQ1", 12, _iso(2))
    fake.add_channel(RIVAL, "rivalbushcraft", subs="12000")
    fake.add_video(RIVAL, "RRRRRRRRRR1", 40, _iso(3))
    fake.search_results["bushcraft shelter"] = ["QQQQQQQQQQ1", "RRRRRRRRRR1"]
    t = create_topic(session, "Bushcraft shelter", query_text="bushcraft shelter", group=None)
    session.commit()
    run_discovery(session, client, query_ids=[t.query_id], force=True)
    session.commit()
    rival = session.scalar(select(Channel).where(Channel.youtube_channel_id == RIVAL))
    rival.classification = "niche_competitor"
    session.commit()
    return t


def test_global_workflow_connects_every_part_and_labels_provenance(session, client, fake):
    t = _global_world(session, client, fake)
    assert session.scalar(select(Channel).where(Channel.is_owned.is_(True))) is None
    r = I.research_workflow(session, "bushcraft shelter")
    assert r["stage"] == "evidence incomplete"  # no problem or outside evidence yet
    assert r["discovery"]["provenance"].startswith("automated")
    found = {c["youtube_channel_id"] for c in r["discovery"]["newly_discovered_channels"]}
    assert NEW in found
    assert [c["youtube_channel_id"] for c in r["competitors"]] == [RIVAL]
    assert r["competitors"][0]["provenance"].startswith("owner decision")
    assert any("audience problem" in m for m in r["missing_evidence"])

    W.record_audience_problem(session, t.id, "Shelters collapse in the first night of rain",
                              source_url="https://example.com/forum/2")
    I.record_keyword_evidence(session, "bushcraft shelter", source_type="google_trends_relative",
                              observation="Seasonal peak in autumn (relative 0-100)", value_text="71",
                              source_url="https://trends.google.com/", observed_on=date(2026, 12, 9))
    session.commit()
    r = I.research_workflow(session, "bushcraft shelter")
    assert r["stage"] == "ready for a research brief"
    p = r["audience_problems"][0]
    assert p["provenance"].startswith("manual") and "rain" in p["problem"]
    kw = r["keyword"]["evidence"]["by_source_type"]["google_trends_relative"][0]
    assert kw["value_as_shown_by_source"] == "71" and kw["recorded_by"] == "user"
    assert r["keyword"]["provenance"].startswith("manual")
    # opportunity suggested once a problem exists, then listed once proposed
    assert any("Propose an opportunity" in a["action"] for a in r["next_actions"])
    I.create_opportunity(session, title="Rain-proof bushcraft shelter in one hour",
                         audience_problem=p["problem"], problem_note_id=p["note_id"],
                         evidence=[{"kind": "note", "ref": str(p["note_id"])}])
    session.commit()
    r = I.research_workflow(session, "bushcraft shelter")
    assert [o["title"] for o in r["opportunities"]] == ["Rain-proof bushcraft shelter in one hour"]
    def keys(o, out):
        if isinstance(o, dict):
            for k, v in o.items():
                out.add(k.lower())
                keys(v, out)
        elif isinstance(o, list):
            for v in o:
                keys(v, out)
        return out
    for k in keys(r, set()):
        assert not any(b in k for b in ("volume", "difficulty", "rpm", "growth_rate", "score")), k


def test_groups_are_never_mixed(session, client, fake):
    _setup(session, client, fake)  # firearms topic "Lever guns" with search "lever action"
    g = I.research_workflow(session, "lever action")
    assert g["scope"] == "global" and g["discovery"]["searches"] == []
    assert g["other_groups_with_matching_material"] == ["firearms-survival"]
    assert any(a["kind"] == "scope" for a in g["next_actions"])
    f = I.research_workflow(session, "lever action", group="firearms-survival")
    assert [s["text"] for s in f["discovery"]["searches"]] == ["lever action"]
    assert f["other_groups_with_matching_material"] == []
    tech = I.research_workflow(session, "lever action", group="technology")
    assert tech["discovery"]["searches"] == [] and tech["audience_problems"] == []
    assert "firearms-survival" in tech["other_groups_with_matching_material"]


def test_mcp_cli_and_page(session, client, fake, capsys, monkeypatch):
    _global_world(session, client, fake)
    via_mcp = _payload(_call("get_research_workflow", {"phrase": "bushcraft shelter"}))
    assert via_mcp["scope"] == "global" and via_mcp["needs_owned_channel"] is False
    from backend.app import cli
    assert cli.main(["research", "workflow", "bushcraft shelter"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["competitors"][0]["youtube_channel_id"] == RIVAL

    from fastapi.testclient import TestClient

    import backend.app.main as main
    import backend.app.ui as ui
    from backend.app.main import create_app
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    t = TestClient(create_app(run_migrations=False))
    t.post("/ui/privacy/accept")
    page = t.get("/research-workflow", params={"phrase": "bushcraft shelter"}).text
    assert "Where this research stands" in page and "rivalbushcraft" in page.lower()
    assert "(automated)" in page and "Next research actions" in page
    assert "Research workflow" in t.get("/research-workflow").text
