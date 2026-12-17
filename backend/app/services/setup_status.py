"""The "Start here" checklist: is the tool set up, and what is the one next thing to do.

Plain-language version of `cli doctor`, read from the open database session. Read-only.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import Channel, ChannelSnapshot, DiscoveryQuery, ResearchJob, utcnow

COMPETITOR_CLASSES = ("direct_competitor", "niche_competitor", "emerging_competitor")


@dataclass
class Step:
    title: str
    done: bool | None   # None = can't check from here
    detail: str
    action: str = ""     # what to do, in plain words
    link: str = ""       # a page in the app, if the fix is there
    command: str = ""    # a PowerShell line, if the fix is a command


def _aware(ts):
    return ts.replace(tzinfo=utcnow().tzinfo) if ts is not None and ts.tzinfo is None else ts


def setup_steps(session: Session, settings: Settings, *, platform: str = sys.platform,
                task_check=None) -> list[Step]:
    owned = session.scalar(select(func.count()).select_from(Channel).where(Channel.is_owned.is_(True))) or 0
    rivals = session.scalar(select(func.count()).select_from(Channel)
                            .where(Channel.classification.in_(COMPETITOR_CLASSES))) or 0
    searches = session.scalar(select(func.count()).select_from(DiscoveryQuery)) or 0
    snaps = session.scalar(select(func.count()).select_from(ChannelSnapshot)) or 0
    last_daily = session.scalar(select(ResearchJob).where(ResearchJob.job_type == "daily",
                                                          ResearchJob.status != "skipped")  # a skip is not a run
                                .order_by(ResearchJob.id.desc()))

    steps = [
        Step("Add your YouTube API key", bool(settings.youtube_api_key),
             "Set." if settings.youtube_api_key else "Not set, so nothing can be fetched from YouTube yet.",
             "Put the line YTI_YOUTUBE_API_KEY=your-key in the .env file in the project folder, then restart the app.",
             command="copy .env.example .env"),
        Step("Set your local time", bool(settings.local_utc_offset_hours),
             f"UTC{settings.local_utc_offset_hours:+g}." if settings.local_utc_offset_hours
             else "Still UTC+0, so dates show in UTC.",
             "Add YTI_LOCAL_UTC_OFFSET_HOURS=5 to .env (Pakistan), then restart the app."),
        Step("Add your own channels", owned > 0, f"{owned} added." if owned else "None yet.",
             "Paste your channel links on My Channels.", link="/my-channels"),
        Step("Add competitors", rivals > 0, f"{rivals} tracked." if rivals else "None yet.",
             "Open Suggestions and press Add on the channels you want to watch, or paste a link on Competitors.",
             link="/suggestions"),
        Step("Add searches to watch", searches > 0, f"{searches} saved." if searches else "None yet.",
             "Open Suggestions and add the searches, or type your own on Keyword Research.",
             link="/suggestions"),
        Step("Collect the first data", snaps > 0, "Done." if snaps else "No data collected yet.",
             "Run the daily job once from Automation (or wait for the scheduled run).", link="/automation",
             command=r".\scripts\run_daily.ps1"),
    ]
    if last_daily is None:
        steps.append(Step("Daily run finished", False, "The daily run has never run on this database.",
                          "Run it once from Automation.", link="/automation"))
    else:
        age = utcnow() - _aware(last_daily.started_at)
        ok = last_daily.status == "succeeded" and age < timedelta(hours=36)
        steps.append(Step("Daily run finished", ok,
                          f"Last run {last_daily.status}, {int(age.total_seconds() // 3600)} h ago.",
                          "" if ok else "Open Automation to see the error, then run it again.", link="/automation"))

    if platform.startswith("win"):
        from .doctor import check_scheduled_task
        checks = (task_check or check_scheduled_task)()
        bad = [c for c in checks if c.status in ("FAIL", "WARN")]
        steps.append(Step("Daily run is scheduled on this PC", not bad,
                          "; ".join(c.detail for c in checks) or "Registered.",
                          "Run this once in PowerShell in the project folder." if bad else "",
                          command=bad[0].fix.split(": ", 1)[-1] if bad and bad[0].fix else ""))
    else:
        steps.append(Step("Daily run is scheduled on this PC", None, "Only checked on Windows."))
    return steps


def next_step(steps: list[Step]) -> Step | None:
    return next((s for s in steps if s.done is False), None)


def onboarding_steps(session: Session) -> list[Step]:
    """The creator path, in order: your channel, proof it's yours, niche, audience, competitors, research,
    recommendations. Each step is read from what is already stored; nothing is guessed or scored."""
    from ..models import ChannelGroupLink, ChannelProfile, Opportunity, ResearchTopic, SavedBrief
    owned = list(session.scalars(select(Channel).where(Channel.is_owned.is_(True))))
    ids = [c.id for c in owned]
    linked = bool(ids) and session.scalar(select(func.count()).select_from(ChannelGroupLink).where(
        ChannelGroupLink.channel_id.in_(ids), ChannelGroupLink.role == "owned")) > 0
    niche = any(c.niche_label or c.candidate_niche or c.candidate_subniche for c in owned)
    audience = any(c.target_markets for c in owned) or bool(ids) and session.scalar(
        select(func.count()).select_from(ChannelProfile).where(
            ChannelProfile.channel_id.in_(ids), ChannelProfile.target_audience.is_not(None),
            ChannelProfile.target_audience != "")) > 0
    rivals = session.scalar(select(func.count()).select_from(ChannelGroupLink)
                            .where(ChannelGroupLink.role == "competitor")) or 0
    topics = session.scalar(select(func.count()).select_from(ResearchTopic)) or 0
    recs = (session.scalar(select(func.count()).select_from(Opportunity)) or 0) + (
        session.scalar(select(func.count()).select_from(SavedBrief)) or 0)
    return [
        Step("Add or select your channel", bool(owned),
             f"{len(owned)} of your channels added." if owned else "None added yet.",
             "Add your channel by its link or @handle.", "/my-channels"),
        Step("Confirm the channel is yours", bool(linked),
             "Your channel is in a research group as yours." if linked else
             "Not linked to a research group as yours yet. Signing in with Google is optional and stays off.",
             "Link your channel to its research group as an owned channel.", "/groups"),
        Step("Choose your niche and sub-niche", niche,
             "Niche written down." if niche else "No niche or sub-niche written on your channels yet.",
             "Open your channel and write its niche and sub-niche.", "/my-channels"),
        Step("Describe your audience and markets", bool(audience),
             "Audience or markets written down." if audience else "No audience or market written yet.",
             "Write who your videos are for and which countries you aim at.", "/my-channels"),
        Step("Find competitors", rivals > 0,
             f"{rivals} competitor links saved." if rivals else "No competitors saved yet.",
             "Pick channels to watch from Suggestions or Discover Channels.", "/suggestions"),
        Step("Start research", topics > 0,
             f"{topics} research topics." if topics else "No research topic yet.",
             "Create a topic and give it a saved search.", "/topics"),
        Step("Get recommendations", recs > 0,
             "You have video ideas or saved briefs." if recs else "No video idea or brief yet.",
             "Make a creator brief for a topic on the AI Research Assistant.", "/assistant"),
    ]
