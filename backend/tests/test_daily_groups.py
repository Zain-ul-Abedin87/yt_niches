"""Phase A, A2: the daily run reports one section per research group, and one group's failure
never stops another. Mocked YouTube API, in-memory database."""
from __future__ import annotations

import json

from sqlalchemy import select

from backend.app.config import get_settings
from backend.app.models import ResearchJob
from backend.app.services import automation as A
from backend.app.services.discovery import add_query

from .test_groups_phase2 import FUT, GUN, SPZ, TECH, TSL, _iso, _world


def _sections(out):
    return {s["group"]: s for s in out["groups"]}


def test_daily_summary_has_one_section_per_group(session, client, fake):
    w = _world(session, client, fake)
    fake.add_video(GUN, "GGGGGGGGGG1", 10, _iso(1))
    fake.add_video(FUT, "FFFFFFFFFF1", 10, _iso(1))
    fake.add_channel("UC" + "z" * 22, "loner")  # tracked, in no group
    from backend.app.services.channels import add_external_channel
    add_external_channel(session, client, "@loner")
    fake.search_results["ai laptop"] = []
    add_query(session, "ai laptop", group="technology", schedule="daily")
    add_query(session, "global thing", schedule="daily")
    session.commit()
    out = A.run_daily(session, client, get_settings())
    assert out["status"] == "succeeded", json.dumps(out, default=str)
    secs = _sections(out)
    assert set(secs) == {"firearms-survival", "technology", None}
    assert secs["firearms-survival"]["channels_collected"] == 3  # SPZ, TSL, gun rival
    assert secs["technology"]["channels_collected"] == 2         # FuturesTech, tech rival
    assert secs[None]["channels_collected"] == 1                 # the channel in no group
    assert secs["firearms-survival"]["new_videos_stored"] == 1
    assert secs["technology"]["new_videos_stored"] == 1
    assert all(s["errors"] == [] for s in secs.values())
    # collection ran one pass per group plus one for the ungrouped channel
    assert [p["group"] for p in out["steps"]["collect"]["passes"]] == ["firearms-survival", "technology", None]
    assert [p["group"] for p in out["steps"]["discover"]["passes"]] == ["technology", None]
    job = session.get(ResearchJob, out["job_id"])
    assert {s["group"] for s in json.loads(job.detail_json)["_groups"]} == {"firearms-survival", "technology", None}
    # the plan never puts FuturesTech in firearms or the survival channels in technology
    plan = dict(A.collection_plan(session))
    ids = {c: w[k].id for c, k in [(SPZ, "spz"), (TSL, "tsl"), (FUT, "fut"), (GUN, "gun"), (TECH, "tech")]}
    assert ids[FUT] not in plan["firearms-survival"] and ids[TECH] not in plan["firearms-survival"]
    assert ids[SPZ] not in plan["technology"] and ids[TSL] not in plan["technology"]


def test_one_group_failing_does_not_stop_others(session, client, fake, monkeypatch):
    _world(session, client, fake)
    real = A.collect_tracked_channels
    tech_ids = set(dict(A.collection_plan(session))["technology"])

    def flaky(session_, client_, **kw):
        if set(kw.get("channel_ids") or []) == tech_ids:
            raise RuntimeError("tech pass broke")
        return real(session_, client_, **kw)
    monkeypatch.setattr(A, "collect_tracked_channels", flaky)
    out = A.run_daily(session, client, get_settings())
    secs = _sections(out)
    assert secs["firearms-survival"]["channels_collected"] == 3
    assert secs["technology"]["channels_collected"] == 0
    assert any("tech pass broke" in e for e in secs["technology"]["errors"])
    assert secs["firearms-survival"]["errors"] == []
    assert out["steps"]["collect"]["status"] == "partial"
    assert out["status"] == "partial"
    # reports and compaction still ran
    assert out["steps"]["compact"]["status"] == "succeeded"
    assert out["steps"]["report:daily_research"]["status"] == "succeeded"


def test_no_channels_and_no_key_keep_old_behaviour(session):
    out = A.run_daily(session, None, get_settings())
    assert "no YouTube API key" in out["steps"]["collect"]["error"]
    assert {s["group"] for s in out["groups"]} == {"firearms-survival", "technology", None}
    assert session.scalar(select(ResearchJob).where(ResearchJob.job_type == "daily")).status == "failed"
