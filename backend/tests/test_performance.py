from datetime import datetime, timedelta, timezone

from backend.app.analyzers.performance import channel_video_performance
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
    perf = channel_video_performance(session, ch.id, now=NOW)
    top = perf[0]
    assert top.views == 10000 and top.outlier_ratio == 10.0
    assert top.daily_view_velocity == 1000.0
    assert top.confidence == "low"  # 10 baseline videos < 15


def test_thin_baseline_gives_no_ratio(session):
    ch = _make(session, [(500, 30), (700, 40), (90000, 2)])
    perf = channel_video_performance(session, ch.id, now=NOW)
    assert all(p.outlier_ratio is None and p.confidence == "none" for p in perf)
    young = [p for p in perf if p.views == 90000][0]
    assert any("younger" in n for n in young.notes)
