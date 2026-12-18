"""Algorithm Coach: what YouTube itself says about discovery, set against the creator's own stored data.

Four kinds of statement, never mixed:
  FACT            what an official YouTube or Google page says (paraphrased, with its link; read 18 Dec 2026)
  OBSERVATION     a count from this app's stored data about the creator's own channels (public data, plus their
                  private analytics only when they authorized the channel with Google sign-in)
  HYPOTHESIS      a possible explanation, worded as one; never presented as a finding
  RECOMMENDATION  something to try, tied to the facts and observations it rests on; never a promise of results

Rules only: no AI call, nothing sent anywhere, nothing written. No score, ranking, prediction or growth rate.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, OwnAnalyticsRow, OwnAnalyticsRun, Video

HOW = "https://www.youtube.com/howyoutubeworks/product-features/recommendations/"
FAQ = "https://support.google.com/youtube/answer/141805"
CTR = "https://support.google.com/youtube/answer/7628154"
RET = "https://support.google.com/youtube/answer/9314415"
IMP = "https://support.google.com/youtube/answer/9314486"
API = "https://developers.google.com/youtube/analytics/data_model"
CHECKED = "18 Dec 2026"

# Paraphrased from the official pages above; nothing here is quoted at length or invented.
FACTS: dict[str, tuple[str, str]] = {
    "F1": ("Recommendations use what viewers watch, like and dislike, their subscriptions and feedback such as "
           "satisfaction surveys and 'not interested'.", HOW),
    "F3": ("Suggestions next to a video use the viewer's history, wider viewing trends and the current video's topic.",
           HOW),
    "F5": ("The system looks for videos for each viewer; it doesn't push videos to audiences, and not every video "
           "is eligible to be recommended.", FAQ),
    "F8": ("On the home page, YouTube weighs how well a video satisfied similar viewers and the viewer's own history.",
           FAQ),
    "F9": ("Search ranking weighs how well the title, description and content match the search, and what viewers "
           "engage with for that search. It is not a list of the most-viewed videos.", FAQ),
    "F11": ("Changing a title or thumbnail only changes ranking because viewers respond differently; YouTube advises "
            "not changing what already works.", FAQ),
    "F12": ("Titles and thumbnails should represent the video accurately; misleading ones can turn viewers away.", FAQ),
    "F15": ("YouTube says view growth is not tied to the time between uploads, so uploading daily is not required.",
            FAQ),
    "F16": ("In a YouTube study of channels that took breaks, the length of the break did not line up with "
            "changes in views.", FAQ),
    "F17": ("Publish time is not known to change long-term performance; it matters mainly for Live and Premieres.",
            FAQ),
    "F19": ("One video that does less well doesn't hurt the channel; a channel declines when viewers stop watching "
            "most of its videos when they are recommended.", FAQ),
    "F20": ("YouTube uses both absolute and relative watch time: relative counts more for short videos, absolute "
            "for long ones.", FAQ),
    "F21": ("YouTube tells creators they needn't be algorithm experts; knowing their audience matters more.", FAQ),
    "F23": ("Half of channels and videos have an impressions click-through rate between 2% and 10%; new and "
            "low-view videos vary more.", CTR),
    "F24": ("Clickbait thumbnails can show a high click-through rate with a short average view duration, and are "
            "less likely to be recommended.", CTR),
    "F25": ("Don't judge click-through rate before a video has many impressions, and don't keep testing several "
            "thumbnails or titles on one video.", CTR),
    "F26": ("An impression counts only when a thumbnail is shown for over a second with at least half of it visible; "
            "external sites and end screens don't count.", IMP),
    "F29": ("Audience retention data usually takes one to two days to process.", RET),
    "F30": ("A flat retention line means viewers watch to the end; a gradual decline is normal; spikes and dips "
            "show parts watched more or less.", RET),
    "F34": ("YouTube Analytics API data is not real time: processing usually adds 48 to 72 hours, and the newest "
            "days are left out until every metric is ready.", API),
}


@dataclass
class Item:
    kind: str        # fact | observation | hypothesis | recommendation
    text: str
    facts: list[str] = field(default_factory=list)
    source: str = ""


@dataclass
class ChannelCoach:
    channel: Channel
    observations: list[Item] = field(default_factory=list)
    hypotheses: list[Item] = field(default_factory=list)
    recommendations: list[Item] = field(default_factory=list)
    private: bool = False


def _aware(d):
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


def _uploads(session: Session, ch: Channel, since: datetime) -> list[Video]:
    return list(session.scalars(select(Video).where(Video.channel_id == ch.id, Video.published_at >= since)
                                .order_by(Video.published_at)))


def coach_channel(session: Session, ch: Channel, now: datetime | None = None) -> ChannelCoach:
    now = now or datetime.now(timezone.utc)
    c = ChannelCoach(ch)
    vids = _uploads(session, ch, now - timedelta(days=90))
    o, h, r = c.observations, c.hypotheses, c.recommendations
    o.append(Item("observation", f"{len(vids)} uploads of {ch.title} published in the last 90 days are stored."))
    if len(vids) >= 3:
        gaps = [(_aware(b.published_at) - _aware(a.published_at)).total_seconds() / 86400
                for a, b in zip(vids, vids[1:])]
        o.append(Item("observation", f"Days between those uploads: shortest {min(gaps):.1f}, typical (median) "
                                     f"{statistics.median(gaps):.1f}, longest {max(gaps):.1f}."))
        if max(gaps) > 3 * max(statistics.median(gaps), 1):
            h.append(Item("hypothesis", "The gaps vary a lot. If views dipped after a long gap, the gap itself is "
                                        "unlikely to be the cause (YouTube found no link between breaks and views); "
                                        "the videos around it are the better place to look.", ["F15", "F16", "F19"]))
        r.append(Item("recommendation", "Keep a schedule you can sustain with the same quality; YouTube does not "
                                        "require daily uploads.", ["F15", "F16"]))
    durs = [v.duration_seconds for v in vids if v.duration_seconds]
    if durs:
        short = sum(1 for d in durs if d <= 180)
        o.append(Item("observation", f"Typical (median) length {statistics.median(durs) / 60:.1f} minutes; "
                                     f"{short} of {len(durs)} are 3 minutes or shorter."))
        if short and short < len(durs):
            r.append(Item("recommendation", "Read retention differently for short and long uploads: for short ones "
                                            "the share watched matters more, for long ones the minutes watched.",
                          ["F20", "F30"]))
    titles = [v.title or "" for v in vids]
    if titles:
        long_t = sum(1 for t in titles if len(t) > 70)
        o.append(Item("observation", f"{long_t} of {len(titles)} titles are longer than 70 characters."))
        if long_t:
            h.append(Item("hypothesis", "Long titles may be cut off on some screens, so the words that tell a viewer "
                                        "what the video is about may not be seen. This is a possibility to check, "
                                        "not a measured effect.", ["F9", "F12"]))
            r.append(Item("recommendation", "Put the words that say what the video is about early in the title, and "
                                            "keep title and thumbnail accurate to the content.", ["F9", "F12"]))
    hours = [(_aware(v.published_at)).hour for v in vids if v.published_at]
    if hours:
        o.append(Item("observation", f"Uploads went out at {len(set(hours))} different hours of the day (UTC)."))
        r.append(Item("recommendation", "Don't spend effort on the exact publish hour except for Live and Premieres; "
                                        "YouTube does not know it to change long-term results.", ["F17"]))

    # Private analytics: only for owned channels the owner authorized, never for anyone else's.
    if ch.is_owned:
        run = session.scalar(select(OwnAnalyticsRun).where(OwnAnalyticsRun.youtube_channel_id == ch.youtube_channel_id,
                                                           OwnAnalyticsRun.status.in_(("succeeded", "partial")))
                             .order_by(OwnAnalyticsRun.id.desc()).limit(1))
        if run is not None:
            c.private = True
            tops = list(session.scalars(select(OwnAnalyticsRow).where(OwnAnalyticsRow.run_id == run.id,
                                                                      OwnAnalyticsRow.report == "top_videos")))
            pcts = [t.average_view_percentage for t in tops if t.average_view_percentage is not None]
            if pcts:
                o.append(Item("observation", f"Private analytics {run.start_date} to {run.end_date}: average "
                                             f"percentage viewed of your top {len(pcts)} videos ranges "
                                             f"{min(pcts):.0f}% to {max(pcts):.0f}%.", source="private"))
                r.append(Item("recommendation", "Open the retention curve of the video with the lowest percentage "
                                                "viewed and look for the first steep dip; the part before it is the "
                                                "first thing to change in the next video.", ["F30", "F20"]))
            ctrs = [t.video_thumbnail_impressions_ctr for t in tops if t.video_thumbnail_impressions_ctr is not None]
            if ctrs:
                o.append(Item("observation", f"Impressions click-through rate of those videos ranges "
                                             f"{min(ctrs):.1f}% to {max(ctrs):.1f}%.", source="private"))
                r.append(Item("recommendation", "Judge a thumbnail only after many impressions, and set a high "
                                                "click-through rate against the minutes watched before keeping it.",
                              ["F23", "F24", "F25"]))
            o.append(Item("observation", "These figures stop 2-3 days before today: that is how late YouTube "
                                         "Analytics data arrives.", ["F34"], source="private"))
    r.append(Item("recommendation", "Start from your viewers: what they ask, which of your videos they finish, and "
                                    "which they leave early.", ["F21", "F8"]))
    return c


def build(session: Session, group=None, now: datetime | None = None) -> list[ChannelCoach]:
    from . import groups as G
    chans = (G.owned_channels(session, group) if group is not None else
             list(session.scalars(select(Channel).where(Channel.is_owned.is_(True)).order_by(Channel.title))))
    return [coach_channel(session, ch, now) for ch in chans]
