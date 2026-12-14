from datetime import datetime, timedelta, timezone

from backend.app.analyzers.performance import DERIVED_FIELDS, channel_video_performance, public_dict
from backend.app.models import Channel, Video, VideoSnapshot

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _make(session, views_by_age: list[tuple[int, float]]):
    ch = Channel(youtube_channel_id="UC" + "c" * 22, title="T")
    session.add(ch)
    session.flush()
    for i, (views, age) in enumerate(views_by_age):
        v = Video(youtube_video_id=f"X{i:010d}", channel_id=ch.id, title=f"v{i}",
                  published_at=NOW - timedelta(days=age))
        session.add(v)
        session.flush()
        session.add(VideoSnapshot(video_id=v.id, collected_at=NOW - timedelta(days=1), view_count=int(views * 0.9)))
        session.add(VideoSnapshot(video_id=v.id, collected_at=NOW, view_count=views))
    session.commit()
    return ch


def test_outlier_ratio_and_velocity(session):
    data = [(1000, 30 + i) for i in range(10)] + [(10000, 20)]
    ch = _make(session, data)
    perf = channel_video_performance(session, ch.id, now=NOW, include_derived=True)
    top = perf[0]
    assert top.views == 10000 and top.outlier_ratio == 10.0
    assert top.daily_view_velocity == 1000.0
    assert top.confidence == "low"  # 10 baseline videos < 15


def test_thin_baseline_gives_no_ratio(session):
    ch = _make(session, [(500, 30), (700, 40), (90000, 2)])
    perf = channel_video_performance(session, ch.id, now=NOW, include_derived=True)
    assert all(p.outlier_ratio is None and p.confidence == "none" for p in perf)
    young = [p for p in perf if p.views == 90000][0]
    assert any("younger" in n for n in young.notes)


def test_derived_metrics_off_by_default_computes_nothing_derived(session):
    # Decision 2026-12-14: averages and views per 24h are derived too; off until Google approves.
    data = [(1000, 30 + i) for i in range(10)] + [(10000, 20)]
    ch = _make(session, data)
    perf = channel_video_performance(session, ch.id, now=NOW)  # settings default: not approved
    for p in perf:
        assert p.outlier_ratio is None and p.baseline_median_views is None
        assert p.daily_view_velocity is None and p.channel_average_views is None
        assert not any("velocity" in n for n in p.notes)
    assert perf[0].views == 10000  # raw view count still there
    assert any("III.E.4.h" in n for n in perf[0].notes)


def test_public_dict_drops_every_derived_field_when_not_approved(session):
    ch = _make(session, [(1000, 30 + i) for i in range(10)] + [(10000, 20)])
    off = public_dict(channel_video_performance(session, ch.id, now=NOW, include_derived=False)[0], False)
    assert not set(DERIVED_FIELDS) & set(off)
    assert off["views"] == 10000 and off["youtube_video_id"] and off["title"]
    on = public_dict(channel_video_performance(session, ch.id, now=NOW, include_derived=True)[0], True)
    assert set(DERIVED_FIELDS) <= set(on)
    assert on["daily_view_velocity"] == 1000.0
    assert on["channel_average_views"] == round((10 * 1000 + 10000) / 11, 1)


def test_raw_snapshots_are_not_deleted_by_the_switch(session):
    ch = _make(session, [(1000, 30), (2000, 40)])
    before = session.query(VideoSnapshot).count()
    channel_video_performance(session, ch.id, now=NOW, include_derived=False)
    assert session.query(VideoSnapshot).count() == before == 4


def test_age_is_not_calculated_when_derived_metrics_are_off(session):
    ch = _make(session, [(1000, 30), (2000, 5)])
    off = channel_video_performance(session, ch.id, now=NOW, include_derived=False)
    assert all(p.age_days is None and p.baseline_size == 0 for p in off)
    assert {p.published_at for p in off} == {NOW - timedelta(days=30), NOW - timedelta(days=5)}  # raw, unchanged
    row = public_dict(off[0], False)
    assert "age_days" not in row and row["published_at"] is not None
    on = channel_video_performance(session, ch.id, now=NOW, include_derived=True)
    assert sorted(p.age_days for p in on) == [5.0, 30.0]
