"""ORM models for Phase 1.

Design rules:
- Snapshots are append-only. We never overwrite history.
- Every collected number carries `source` and `collected_at`.
- Unknown stays NULL. Hidden subscriber counts are NULL, not 0.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import html

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    Float,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Channel(Base):
    __tablename__ = "channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    youtube_channel_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    handle: Mapped[str | None] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(String(512))
    description: Mapped[str | None] = mapped_column(Text)
    # snippet.publishedAt = channel creation date (always public via the API)
    channel_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # snippet.country is self-declared and often missing
    country: Mapped[str | None] = mapped_column(String(8))
    default_language: Mapped[str | None] = mapped_column(String(16))
    uploads_playlist_id: Mapped[str | None] = mapped_column(String(64))
    thumbnail_url: Mapped[str | None] = mapped_column(String(1024))

    # ownership / tracking
    is_owned: Mapped[bool] = mapped_column(Boolean, default=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Review status: owned | tracked | discovered (new, not reviewed) | reviewed | ignored
    tracking_status: Mapped[str] = mapped_column(String(32), default="owned")
    # What the channel is to us. Set by the user only, never inferred.
    # owned | direct_competitor | niche_competitor | emerging_competitor |
    # creative_reference | thumbnail_reference | inspiration | unclassified
    classification: Mapped[str] = mapped_column(String(32), default="unclassified")
    # Set when the channel first appeared in a discovery search (our own record).
    discovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovery_source: Mapped[str | None] = mapped_column(Text)
    category_label: Mapped[str | None] = mapped_column(String(128))
    niche_label: Mapped[str | None] = mapped_column(String(128))
    target_markets: Mapped[str | None] = mapped_column(String(256))  # comma list e.g. "US,UK"
    # Phase 2: the niche a discovered channel is a candidate for. Taken from the context of the
    # owner's own search (its niche), never from the channel's name; confirmed or changed in review.
    candidate_niche: Mapped[str | None] = mapped_column(String(128))
    candidate_subniche: Mapped[str | None] = mapped_column(String(128))

    source_url: Mapped[str | None] = mapped_column(String(1024))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    snapshots: Mapped[list[ChannelSnapshot]] = relationship(
        back_populates="channel", cascade="all, delete-orphan", order_by="ChannelSnapshot.collected_at"
    )
    videos: Mapped[list[Video]] = relationship(back_populates="channel", cascade="all, delete-orphan")


class ChannelSnapshot(Base):
    __tablename__ = "channel_snapshots"
    __table_args__ = (Index("ix_chsnap_channel_time", "channel_id", "collected_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # YouTube rounds public subscriber counts; treat as approximate.
    subscriber_count: Mapped[int | None] = mapped_column(BigInteger)
    subscriber_count_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    view_count: Mapped[int | None] = mapped_column(BigInteger)
    video_count: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(64), default="youtube_data_api_v3")

    channel: Mapped[Channel] = relationship(back_populates="snapshots")


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    youtube_video_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(512))
    description: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    # Heuristic only: the API has no "is Short" field. <=180s since Oct 2024 limit change.
    # Legacy: no longer written (policy). Kept so historical rows are not deleted.
    is_short_guess: Mapped[bool | None] = mapped_column(Boolean)
    tags: Mapped[str | None] = mapped_column(Text)  # JSON list; tags are often absent
    category_id: Mapped[str | None] = mapped_column(String(8))
    default_language: Mapped[str | None] = mapped_column(String(16))
    default_audio_language: Mapped[str | None] = mapped_column(String(16))
    live_broadcast_content: Mapped[str | None] = mapped_column(String(16))
    thumbnail_url: Mapped[str | None] = mapped_column(String(1024))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    channel: Mapped[Channel] = relationship(back_populates="videos")
    snapshots: Mapped[list[VideoSnapshot]] = relationship(
        back_populates="video", cascade="all, delete-orphan", order_by="VideoSnapshot.collected_at"
    )


class VideoSnapshot(Base):
    __tablename__ = "video_snapshots"
    __table_args__ = (Index("ix_vsnap_video_time", "video_id", "collected_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    view_count: Mapped[int | None] = mapped_column(BigInteger)
    like_count: Mapped[int | None] = mapped_column(BigInteger)  # NULL when likes hidden
    comment_count: Mapped[int | None] = mapped_column(BigInteger)  # NULL when comments disabled
    source: Mapped[str] = mapped_column(String(64), default="youtube_data_api_v3")

    video: Mapped[Video] = relationship(back_populates="snapshots")


class ResearchJob(Base):
    __tablename__ = "research_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_type: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running|succeeded|partial|failed
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quota_units_used: Mapped[int] = mapped_column(Integer, default=0)
    items_processed: Mapped[int] = mapped_column(Integer, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text)
    detail_json: Mapped[str | None] = mapped_column(Text)


class QuotaUsage(Base):
    """Units spent per Pacific-time day (YouTube quota resets at midnight PT)."""

    __tablename__ = "quota_usage"
    __table_args__ = (UniqueConstraint("quota_day", "endpoint", name="uq_quota_day_endpoint"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    quota_day: Mapped[date] = mapped_column(Date, index=True)
    endpoint: Mapped[str] = mapped_column(String(64))
    calls: Mapped[int] = mapped_column(Integer, default=0)
    units: Mapped[int] = mapped_column(Integer, default=0)


# ---- Research platform (2026-12-14) -------------------------------------
# User-entered data (profiles, notes, queries, relationships) is ours and kept.
# Anything copied from the API (search hits, report bodies quoting API data)
# follows the 30-day rule (Developer Policies III.E.4) and is purged.

CLASSIFICATIONS = (
    "owned", "direct_competitor", "niche_competitor", "emerging_competitor",
    "creative_reference", "thumbnail_reference", "inspiration", "unclassified",
)
REVIEW_STATUSES = ("owned", "tracked", "discovered", "reviewed", "ignored")


class Niche(Base):
    __tablename__ = "niches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Phase 2: the research group this niche belongs to (NULL = global research).
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="SET NULL"), index=True)

    queries: Mapped[list[DiscoveryQuery]] = relationship(back_populates="niche")
    group: Mapped[ResearchGroup | None] = relationship()


class ChannelProfile(Base):
    """Our own strategy notes for a channel. Never filled from the API."""

    __tablename__ = "channel_profiles"

    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True)
    purpose: Mapped[str | None] = mapped_column(Text)
    content_pillars: Mapped[str | None] = mapped_column(Text)
    target_audience: Mapped[str | None] = mapped_column(Text)
    title_guidelines: Mapped[str | None] = mapped_column(Text)
    thumbnail_guidelines: Mapped[str | None] = mapped_column(Text)
    script_guidelines: Mapped[str | None] = mapped_column(Text)
    editing_guidelines: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ChannelRelationship(Base):
    """'Channel B is a <type> of our channel A'. Entered by the user."""

    __tablename__ = "channel_relationships"
    __table_args__ = (UniqueConstraint("owned_channel_id", "other_channel_id", "relationship_type",
                                       name="uq_channel_relationship"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owned_channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    other_channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    relationship_type: Mapped[str] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DiscoveryQuery(Base):
    """A search the user typed in. The tool never writes queries on its own."""

    __tablename__ = "discovery_queries"
    __table_args__ = (UniqueConstraint("query_text", "region_code", "relevance_language", name="uq_query"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    niche_id: Mapped[int | None] = mapped_column(ForeignKey("niches.id", ondelete="SET NULL"), index=True)
    query_text: Mapped[str] = mapped_column(String(256))
    region_code: Mapped[str | None] = mapped_column(String(8))
    relevance_language: Mapped[str | None] = mapped_column(String(16))
    # search.list publishedAfter is set to (run time - this many days). None = no filter.
    # No Python defaults on these three: add_query sets them, and a default would replace an
    # explicit None ("any region", "no filter").
    published_within_days: Mapped[int | None] = mapped_column(Integer)
    max_results: Mapped[int] = mapped_column(Integer, default=25)
    order: Mapped[str] = mapped_column(String(16), default="relevance")  # relevance | date | viewCount
    # search.list videoDuration: short (<4 min), medium (4-20 min), long (>20 min). None = any.
    # YouTube's own filter; the tool doesn't classify videos itself.
    video_duration: Mapped[str | None] = mapped_column(String(8))
    schedule: Mapped[str] = mapped_column(String(16), default="manual")  # manual | daily | weekly
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(16), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Phase 2: optional research group. NULL = global research (no owned channel involved).
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="SET NULL"), index=True)

    niche: Mapped[Niche | None] = relationship(back_populates="queries")


class SearchSnippetText(TypeDecorator):
    """Text copied from a search.list snippet.

    search.list returns titles with HTML entities already applied ("Unboxing &amp; Test"),
    unlike videos.list and channels.list. The pages escape text again, so the raw value showed
    as "&amp;amp;". Stored as plain text; entities are decoded when written and when read, so rows
    saved before this change read correctly without changing the stored data."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return html.unescape(value) if value else value

    def process_result_value(self, value, dialect):
        return html.unescape(value) if value else value


class DiscoveryHit(Base):
    """One search result: which video/channel a query returned, and when. API data: 30-day rule."""

    __tablename__ = "discovery_hits"
    __table_args__ = (UniqueConstraint("query_id", "job_id", "youtube_video_id", name="uq_hit"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    query_id: Mapped[int] = mapped_column(ForeignKey("discovery_queries.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int | None] = mapped_column(Integer, index=True)
    youtube_video_id: Mapped[str] = mapped_column(String(32), index=True)
    youtube_channel_id: Mapped[str] = mapped_column(String(64), index=True)
    video_title: Mapped[str | None] = mapped_column(SearchSnippetText(512))
    video_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_position: Mapped[int | None] = mapped_column(Integer)  # order the API returned
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    query: Mapped[DiscoveryQuery] = relationship()


class ResearchTopic(Base):
    __tablename__ = "research_topics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(256))
    niche_id: Mapped[int | None] = mapped_column(ForeignKey("niches.id", ondelete="SET NULL"))
    query_id: Mapped[int | None] = mapped_column(ForeignKey("discovery_queries.id", ondelete="SET NULL"))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | parked | done
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Phase 2: optional research group. Coverage only compares this group's owned channels.
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="SET NULL"), index=True)

    query: Mapped[DiscoveryQuery | None] = relationship()
    niche: Mapped[Niche | None] = relationship()
    group: Mapped[ResearchGroup | None] = relationship()


class TopicQuery(Base):
    """An extra saved search the owner attached to a topic (the topic's own query_id is the first one)."""

    __tablename__ = "topic_queries"
    __table_args__ = (UniqueConstraint("topic_id", "query_id", name="uq_topic_query"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("research_topics.id", ondelete="CASCADE"), index=True)
    query_id: Mapped[int] = mapped_column(ForeignKey("discovery_queries.id", ondelete="CASCADE"), index=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    query: Mapped[DiscoveryQuery] = relationship()


TOPIC_EVIDENCE_KINDS = ("video", "channel")


class TopicEvidence(Base):
    """A video or channel the owner pinned to a topic. Stores only the YouTube ID and the owner's
    note; titles and figures are read from the stored API data, which follows the 30-day rule."""

    __tablename__ = "topic_evidence"
    __table_args__ = (UniqueConstraint("topic_id", "kind", "youtube_id", name="uq_topic_evidence"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("research_topics.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # video | channel
    youtube_id: Mapped[str] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(Text)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FeaturedCheck(Base):
    """One channelSections.list call for a channel. Only the newest check per channel is kept."""

    __tablename__ = "featured_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    outcome: Mapped[str] = mapped_column(String(16))  # ok | error
    error: Mapped[str | None] = mapped_column(String(512))
    links: Mapped[list["FeaturedLink"]] = relationship(
        back_populates="check", cascade="all, delete-orphan", order_by="FeaturedLink.position")


class FeaturedLink(Base):
    """A channel ID that the checked channel's owner features on the channel page (raw API data)."""

    __tablename__ = "featured_links"
    __table_args__ = (UniqueConstraint("check_id", "youtube_channel_id", name="uq_featured_link"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    check_id: Mapped[int] = mapped_column(ForeignKey("featured_checks.id", ondelete="CASCADE"), index=True)
    youtube_channel_id: Mapped[str] = mapped_column(String(64), index=True)
    position: Mapped[int] = mapped_column(Integer)
    check: Mapped[FeaturedCheck] = relationship(back_populates="links")


class CommentFetch(Base):
    """One commentThreads.list call for one video: when, and what happened. Only the newest fetch
    per video is kept. API data: deleted after 30 days with its questions."""

    __tablename__ = "comment_fetches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    youtube_video_id: Mapped[str] = mapped_column(String(32), index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    outcome: Mapped[str] = mapped_column(String(16))  # ok | disabled | not_found | error
    error: Mapped[str | None] = mapped_column(String(512))


class AudienceQuestion(Base):
    """A top-level comment whose text contains a question mark, kept word for word as the API
    returned it (plain text). No author name, no analysis. API data: 30-day rule."""

    __tablename__ = "audience_questions"
    __table_args__ = (UniqueConstraint("fetch_id", "youtube_comment_id", name="uq_audience_question"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fetch_id: Mapped[int] = mapped_column(ForeignKey("comment_fetches.id", ondelete="CASCADE"), index=True)
    youtube_video_id: Mapped[str] = mapped_column(String(32), index=True)
    youtube_comment_id: Mapped[str] = mapped_column(String(128))
    text: Mapped[str] = mapped_column(Text)
    like_count: Mapped[int | None] = mapped_column(BigInteger)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    position: Mapped[int] = mapped_column(Integer)  # order the API returned (order=relevance)


# fact = verified fact with a primary source URL (required); observation = what the user saw;
# hypothesis / recommendation / question are labelled as such in briefs.
NOTE_KINDS = ("note", "fact", "observation", "hypothesis", "recommendation", "question", "audience_problem")


class ResearchNote(Base):
    """User-written research. `kind` keeps hypotheses apart from observations in briefs."""

    __tablename__ = "research_notes"
    __table_args__ = (Index("ix_note_subject", "subject_type", "subject_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject_type: Mapped[str] = mapped_column(String(16))  # channel | video | topic | general
    subject_id: Mapped[int | None] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16), default="note")
    body: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(String(1024))
    created_by: Mapped[str] = mapped_column(String(16), default="user")  # user | mcp
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Owner-chosen words used for the literal coverage check of an audience problem (kind=audience_problem).
    # Owner's own words, never generated from YouTube text.
    match_words: Mapped[str | None] = mapped_column(String(256))


SAVED_BRIEF_STATUSES = ("draft", "reviewed", "used", "rejected")


class SavedBrief(Base):
    """A research brief result saved for later review: the report and seven title ideas written by Claude or
    the owner, plus the evidence IDs each title cited and their source URLs as they stood when saved.

    Kept beyond 30 days as the owner's record, so it holds no YouTube API text or figures of its own:
    evidence is referenced by ID + URL only, and save_brief refuses reports that copy stored video titles."""

    __tablename__ = "saved_briefs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("research_topics.id", ondelete="SET NULL"), index=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="SET NULL"), index=True)
    topic_title: Mapped[str] = mapped_column(String(256))  # the owner's topic title, kept if the topic is deleted
    target_channel_id: Mapped[str | None] = mapped_column(String(64))  # an owned channel of the same group
    report_markdown: Mapped[str] = mapped_column(Text)
    titles_json: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[str] = mapped_column(Text)  # {"V1": {"source_url":..., "collected_at":...}, ...}
    status: Mapped[str] = mapped_column(String(16), default="draft")
    owner_note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(16), default="user")  # user | mcp
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # audit 16 Dec 2026 (migration d4f6a8c0e2b3): the brief's evidence as the saver read it, the checks run at
    # save time (warnings, expiry), and a stated reason when fewer than seven titles are saved.
    evidence_fingerprint: Mapped[str | None] = mapped_column(String(64))
    evidence_check_json: Mapped[str | None] = mapped_column(Text)
    insufficient_evidence_reason: Mapped[str | None] = mapped_column(Text)
    complete: Mapped[bool] = mapped_column(Boolean, default=True)

    topic: Mapped[ResearchTopic | None] = relationship()
    group: Mapped[ResearchGroup | None] = relationship()


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    report_type: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(256))
    body_markdown: Mapped[str] = mapped_column(Text)
    params_json: Mapped[str | None] = mapped_column(Text)
    # Bodies quote titles and counts from the API, so they follow the 30-day rule.
    contains_api_data: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Alert(Base):
    """In-app alerts only. No e-mail/push integration exists; nothing is 'sent'."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alert_type: Mapped[str] = mapped_column(String(32))
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_via: Mapped[str] = mapped_column(String(16), default="in_app")
    # Phase 4 (migration d8f0a2c4e6b8). dedupe_key makes each notice once only; category drives filters and
    # preferences; group_id / owned_channel_id keep notices inside one research group and one of your channels;
    # link opens the research the notice is about (an app path, never an outside address).
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    category: Mapped[str | None] = mapped_column(String(24), index=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="CASCADE"), index=True)
    owned_channel_id: Mapped[int | None] = mapped_column(Integer)
    watch_item_id: Mapped[int | None] = mapped_column(ForeignKey("watch_items.id", ondelete="SET NULL"))
    link: Mapped[str | None] = mapped_column(String(512))
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


WATCH_KINDS = ("channel", "keyword", "topic", "niche", "sub_niche", "saved_search")
WATCH_SCHEDULES = ("manual", "daily", "weekly")


class WatchItem(Base):
    """One thing a creator keeps an eye on (Phase 4): a competitor channel, a keyword, a research topic, a niche,
    a sub-niche or a saved search. The owner's own words and our own dates only; no API text is stored here.
    Collection reuses the existing engines (collection.py for channels, discovery.py for searches) and never
    runs unless the owner presses Run with a quota allowance, or switched scheduled watching on with one."""

    __tablename__ = "watch_items"
    __table_args__ = (UniqueConstraint("group_key", "kind", "target_key", name="uq_watch_target"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="CASCADE"), index=True)
    group_key: Mapped[str] = mapped_column(String(64), default="")     # group slug, "" for no group (unique key)
    owned_channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16))
    label: Mapped[str] = mapped_column(String(256))
    target_key: Mapped[str] = mapped_column(String(256))
    channel_id: Mapped[int | None] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"))
    query_id: Mapped[int | None] = mapped_column(ForeignKey("discovery_queries.id", ondelete="SET NULL"))
    niche_slug: Mapped[str | None] = mapped_column(String(96))
    schedule: Mapped[str] = mapped_column(String(16), default="manual")
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_new_results: Mapped[int | None] = mapped_column(Integer)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # when you last opened its updates


class DailyIdeaPick(Base):
    """A rules-based daily recommendation shown to a creator on one day (Phase 4). Kept so the day's list stays
    the same on reload and so tomorrow's list does not repeat it. payload_json holds the recommendation as
    shown: our own rules-written text, plus reference video ids (titles are read from stored videos)."""

    __tablename__ = "daily_idea_picks"
    __table_args__ = (UniqueConstraint("day", "group_key", "channel_key", "topic_key", name="uq_daily_pick"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[str] = mapped_column(String(10), index=True)          # YYYY-MM-DD, the owner's local day
    group_key: Mapped[str] = mapped_column(String(64), default="")
    channel_key: Mapped[str] = mapped_column(String(32), default="")  # owned channel id as text, "" for none
    topic_key: Mapped[str] = mapped_column(String(200))
    topic: Mapped[str] = mapped_column(String(256))
    source_input: Mapped[str | None] = mapped_column(String(300))
    rank: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="shown")  # shown | saved | dismissed
    opportunity_id: Mapped[int | None] = mapped_column(ForeignKey("opportunities.id", ondelete="SET NULL"))
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppSetting(Base):
    """Small key/value store for the app's own state (e.g. privacy policy acceptance)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# ---- Research groups and discovery history (Phase 2, 2026-12-15) -----------------
# All of these hold the owner's own words, YouTube IDs and our own dates only. No titles,
# descriptions or statistics, so they are not purged by the 30-day rule (POLICY_COMPLIANCE
# row 50a / Google question 10 cover keeping IDs).

GROUP_ROLES = ("owned", "competitor", "reference", "research")
DISCOVERY_METHODS = ("search", "featured", "suggestion", "manual", "legacy")
# Labels a review can put on a discovered channel. "newly_discovered" and "pending_review" are set
# automatically when discovery first meets a channel and removed by the owner's review.
# Competitor and creative-reference status come from group links, and growth status is always
# "unknown" while derived metrics are off, so those three are shown, not stored.
REVIEW_LABELS = ("newly_discovered", "pending_review", "small_channel", "established_channel",
                 "potential_emerging", "not_relevant", "likely_off_topic")
AUTO_LABELS = ("newly_discovered", "pending_review", "likely_off_topic")


class ResearchGroup(Base):
    __tablename__ = "research_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(16), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChannelGroupLink(Base):
    """An explicit, owner-approved link between a channel and a research group.
    Never inferred from a channel's name. Owned channels only ever have role 'owned'."""

    __tablename__ = "channel_group_links"
    __table_args__ = (UniqueConstraint("channel_id", "group_id", name="uq_channel_group"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("research_groups.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16))  # owned | competitor | reference | research
    reason: Mapped[str | None] = mapped_column(Text)
    approved_by: Mapped[str] = mapped_column(String(16), default="user")  # user | migration | mcp
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    channel: Mapped[Channel] = relationship()
    group: Mapped[ResearchGroup] = relationship()


class DiscoveryEvent(Base):
    """Append-only: one row each time discovery met a channel (per run and source).
    Keeps the first and every later discovery, so earlier evidence is never overwritten."""

    __tablename__ = "discovery_events"
    __table_args__ = (Index("ix_discevent_channel_time", "channel_id", "observed_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    youtube_channel_id: Mapped[str] = mapped_column(String(64), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    method: Mapped[str] = mapped_column(String(16))  # search | featured | suggestion | manual | legacy
    query_id: Mapped[int | None] = mapped_column(ForeignKey("discovery_queries.id", ondelete="SET NULL"), index=True)
    query_text: Mapped[str | None] = mapped_column(String(256))  # the owner's typed words, kept if the query goes
    source_detail: Mapped[str | None] = mapped_column(Text)  # endpoint and parameters, our own text
    youtube_video_id: Mapped[str | None] = mapped_column(String(32))  # the video that led to it (ID only)
    region_code: Mapped[str | None] = mapped_column(String(8))
    relevance_language: Mapped[str | None] = mapped_column(String(16))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="SET NULL"), index=True)
    candidate_niche: Mapped[str | None] = mapped_column(String(128))
    was_new: Mapped[bool] = mapped_column(Boolean, default=False)  # first time the tool met this channel

    group: Mapped[ResearchGroup | None] = relationship()


class ChannelReviewEvent(Base):
    """Classification and review history. A change adds a row; rows are never edited."""

    __tablename__ = "channel_review_events"
    __table_args__ = (Index("ix_reviewevent_channel_time", "channel_id", "changed_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(32))  # classification | review_status | group | label | candidate_niche | stage
    old_value: Mapped[str | None] = mapped_column(String(256))
    new_value: Mapped[str | None] = mapped_column(String(256))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="SET NULL"), index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    changed_by: Mapped[str] = mapped_column(String(16), default="user")  # user | mcp | system | migration
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChannelTag(Base):
    """Your own free-form tag on a channel you research (for example "gear reviews", "German"). Kept per
    research group, so a tag in one group never shows in the other. Owned channels can't be tagged here.
    Adding or removing a tag is written to the channel's history (ChannelReviewEvent field "tag")."""

    __tablename__ = "channel_tags"
    __table_args__ = (UniqueConstraint("channel_id", "group_id", "tag", name="uq_channel_group_tag"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="CASCADE"), index=True)
    tag: Mapped[str] = mapped_column(String(48))
    # nullable, as migration f1b3d5e7a9c2 created it on your database; the app always fills it
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=True)


CHANNEL_FORMATS = ("faceless", "on_camera", "mixed", "unknown")


class ChannelFormat(Base):
    """The owner's (or a tester's) manual call on how a channel is made: faceless, on camera or mixed.
    Set by a person only; the app never guesses it (no detection, no confidence score). A channel without a
    row is "unknown". Every change is also written to the channel's history (ChannelReviewEvent "format")."""

    __tablename__ = "channel_formats"

    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True)
    format: Mapped[str] = mapped_column(String(16))
    set_by: Mapped[str] = mapped_column(String(16), default="user")  # user | tester | mcp
    note: Mapped[str | None] = mapped_column(Text)
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ChannelLabel(Base):
    __tablename__ = "channel_labels"
    __table_args__ = (UniqueConstraint("channel_id", "label", name="uq_channel_label"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(32))
    set_by: Mapped[str] = mapped_column(String(16), default="user")  # user | system | mcp
    reason: Mapped[str | None] = mapped_column(Text)
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---- Own-channel analytics (PRIVATE; YouTube Analytics API, OAuth) -------------------------
# Authorized Data about the owner's own channels. Kept apart from every public table: no
# foreign key to channels/videos, nothing here is read by public pages, reports, comparisons,
# exports or MCP tools other than get_own_channel_analytics. Values are stored as the API returned
# them; a metric the API did not return is NULL ("not available"), never 0. No derived figures.
# Developer Policies III.E.4.b: kept only while the owner's authorization is re-verified at
# least every 30 days (services/own_analytics/store.py purge_unverified). Tokens are NOT here:
# they live in data/oauth/<channel_id>.json (services/own_analytics/token_store.py).

OWN_AUTH_STATUSES = ("authorized", "revoked", "lost", "mismatch")


class OwnChannelAuthorization(Base):
    __tablename__ = "own_channel_authorizations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    youtube_channel_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16))  # authorized | revoked | lost | mismatch
    scopes: Mapped[str | None] = mapped_column(String(512))
    token_protection: Mapped[str | None] = mapped_column(String(16))  # dpapi | file-permissions
    authorized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # YouTube Reporting API job for channel_reach_basic_a1 (impressions, CTR); created only by
    # `own-analytics reach-setup --apply`.
    reach_job_id: Mapped[str | None] = mapped_column(String(128))
    reach_job_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class OwnAnalyticsRun(Base):
    __tablename__ = "own_analytics_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    youtube_channel_id: Mapped[str] = mapped_column(String(64), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | succeeded | partial | failed
    reports_json: Mapped[str | None] = mapped_column(Text)  # per report: status, rows, metrics, error/reason
    error: Mapped[str | None] = mapped_column(Text)


class OwnAnalyticsRow(Base):
    """One row of one Analytics API report, raw. report: channel_daily | top_videos | traffic_sources |
    search_terms | geography | retention | reach. dim_value: the day, video ID, source type, search term
    or country; dim2_value: retention's elapsedVideoTimeRatio, or reach's date (YYYY-MM-DD)."""

    __tablename__ = "own_analytics_rows"
    __table_args__ = (Index("ix_own_rows_run_report", "run_id", "report"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("own_analytics_runs.id", ondelete="CASCADE"), index=True)
    youtube_channel_id: Mapped[str] = mapped_column(String(64), index=True)
    report: Mapped[str] = mapped_column(String(32))
    dim_value: Mapped[str | None] = mapped_column(String(256))
    dim2_value: Mapped[str | None] = mapped_column(String(64))
    views: Mapped[float | None] = mapped_column(Float)
    estimated_minutes_watched: Mapped[float | None] = mapped_column(Float)
    average_view_duration: Mapped[float | None] = mapped_column(Float)
    average_view_percentage: Mapped[float | None] = mapped_column(Float)
    subscribers_gained: Mapped[float | None] = mapped_column(Float)
    subscribers_lost: Mapped[float | None] = mapped_column(Float)
    audience_watch_ratio: Mapped[float | None] = mapped_column(Float)
    relative_retention_performance: Mapped[float | None] = mapped_column(Float)
    video_thumbnail_impressions: Mapped[float | None] = mapped_column(Float)      # Reporting API (reach)
    video_thumbnail_impressions_ctr: Mapped[float | None] = mapped_column(Float)  # Reporting API (reach)


# ---- Keyword evidence and opportunities (audit 16 Dec 2026, migration d4f6a8c0e2b3) -------------------------
# Each row says WHICH kind of source it came from, so YouTube search results, Google Search demand, Trends
# relative interest, the owner's own analytics and third-party estimates are never mixed or presented as one
# another. The app computes no volume, difficulty, RPM or growth: a value is only ever what the owner read
# from the named source, typed in by the owner, with its link and date.
KEYWORD_SOURCE_TYPES = (
    "youtube_search_results",   # what a YouTube search showed (results, not demand)
    "google_search_demand",     # Google Ads Keyword Planner ranges: Google Search, NOT YouTube
    "google_trends_relative",   # Trends relative interest 0-100 (not counts); YouTube Search property if chosen
    "own_analytics",            # the owner's own YouTube Studio / Analytics (search terms that brought viewers)
    "third_party_estimate",     # vidIQ, NexLev and similar: the vendor's own model, not YouTube or Google figures
    "other_public_source",      # forums, Reddit, Q&A sites the owner read
)
SEARCH_INTENTS = ("unknown", "learn", "how_to", "compare", "buy", "news", "entertainment", "problem_solving")


class KeywordEvidence(Base):
    __tablename__ = "keyword_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phrase: Mapped[str] = mapped_column(String(256), index=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="SET NULL"), index=True)
    region_code: Mapped[str | None] = mapped_column(String(8))     # market the source was read for
    language: Mapped[str | None] = mapped_column(String(16))
    source_type: Mapped[str] = mapped_column(String(32))
    source_name: Mapped[str | None] = mapped_column(String(128))   # e.g. "Google Trends, YouTube Search, past 12 months"
    observation: Mapped[str] = mapped_column(Text)                 # the owner's words: what the source showed
    value_text: Mapped[str | None] = mapped_column(String(128))    # optional figure exactly as the source showed it
    search_intent: Mapped[str] = mapped_column(String(32), default="unknown")  # the owner's own label
    source_url: Mapped[str | None] = mapped_column(String(1024))
    observed_on: Mapped[date] = mapped_column(Date)                # when the owner read the source
    created_by: Mapped[str] = mapped_column(String(16), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    group: Mapped[ResearchGroup | None] = relationship()


OPPORTUNITY_STATUSES = ("proposed", "researching", "approved", "rejected", "produced", "used")


class Opportunity(Base):
    """One content opportunity, linking an audience problem to its evidence, what competitors cover, what the
    owner's channels already cover, and the proposed video. Written by the owner, or proposed by Claude in its
    own words (status 'proposed') for the owner to approve. Holds evidence references, not API text."""

    __tablename__ = "opportunities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="SET NULL"), index=True)
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("research_topics.id", ondelete="SET NULL"), index=True)
    problem_note_id: Mapped[int | None] = mapped_column(ForeignKey("research_notes.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(256))                 # the opportunity in one line, own words
    audience_problem: Mapped[str | None] = mapped_column(Text)
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")   # [{"kind","ref","source_url","date"}]
    competitor_coverage: Mapped[str | None] = mapped_column(Text)   # facts: what competitors already cover
    owned_coverage: Mapped[str | None] = mapped_column(Text)        # facts: what the owner's channels cover
    hypothesis: Mapped[str | None] = mapped_column(Text)            # unproven: why this could work
    recommendation: Mapped[str | None] = mapped_column(Text)        # proposed video / next action
    target_channel_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    owner_note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(16), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    # Master execution prompt, Phase 6 (migration e7a9c1d3f5b7): the remaining fields of the 12-part
    # opportunity. All are the writer's own words; none is computed by the app.
    target_audience: Mapped[str | None] = mapped_column(Text)
    search_intent: Mapped[str | None] = mapped_column(String(32))     # one of SEARCH_INTENTS
    content_gap: Mapped[str | None] = mapped_column(Text)            # a POTENTIAL gap, not proven demand
    content_angle: Mapped[str | None] = mapped_column(Text)
    market_relevance: Mapped[str | None] = mapped_column(Text)
    evidence_limitations: Mapped[str | None] = mapped_column(Text)
    saved_brief_id: Mapped[int | None] = mapped_column(ForeignKey("saved_briefs.id", ondelete="SET NULL"))
    # Feedback loop (Phase 3): the YouTube id of the video the owner published from this idea, typed by them.
    published_video_id: Mapped[str | None] = mapped_column(String(16))
    published_linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A complete AI-written idea the creator chose to save (titles, hook, structure, production, provenance).
    # Creative text only: reference videos are kept as ids in evidence_json, never as copied YouTube text.
    creative_json: Mapped[str | None] = mapped_column(Text)

    group: Mapped[ResearchGroup | None] = relationship()


class OpportunityEvent(Base):
    """History of an opportunity: status changes, evidence updates and edits. Rows are never edited."""

    __tablename__ = "opportunity_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    opportunity_id: Mapped[int] = mapped_column(ForeignKey("opportunities.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(32))   # created | status | evidence | <field name>
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    changed_by: Mapped[str] = mapped_column(String(16), default="user")
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


TITLE_REVIEW_STATUSES = ("unreviewed", "approved", "rejected", "used")


class SavedTitleReview(Base):
    """The owner's review of one title idea in a saved brief: approve, reject or mark used, with feedback and,
    once published, the owner's own video ID. Owner-only: MCP cannot write these."""

    __tablename__ = "saved_title_reviews"
    __table_args__ = (UniqueConstraint("saved_brief_id", "title_index", name="uq_title_review"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    saved_brief_id: Mapped[int] = mapped_column(ForeignKey("saved_briefs.id", ondelete="CASCADE"), index=True)
    title_index: Mapped[int] = mapped_column(Integer)   # 1-based position in the brief's titles
    status: Mapped[str] = mapped_column(String(16), default="unreviewed")
    feedback: Mapped[str | None] = mapped_column(Text)
    published_video_id: Mapped[str | None] = mapped_column(String(32))  # the owner's own upload, ID only
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class KeywordList(Base):
    """A saved keyword list (the owner's own phrases), optionally tied to a research group and market."""

    __tablename__ = "keyword_lists"
    __table_args__ = (UniqueConstraint("name", name="uq_keyword_list_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("research_groups.id", ondelete="SET NULL"), index=True)
    region_code: Mapped[str | None] = mapped_column(String(8))
    language: Mapped[str | None] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    group: Mapped[ResearchGroup | None] = relationship()
    items: Mapped[list["KeywordListItem"]] = relationship(cascade="all, delete-orphan",
                                                          order_by="KeywordListItem.id")


KEYWORD_KINDS = ("seed", "related", "long_tail", "variation", "question", "problem")


class KeywordListItem(Base):
    """One phrase in a keyword list. Kind, cluster and intent are the owner's own labels; nothing is scored."""

    __tablename__ = "keyword_list_items"
    __table_args__ = (UniqueConstraint("list_id", "phrase", name="uq_keyword_list_phrase"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("keyword_lists.id", ondelete="CASCADE"), index=True)
    phrase: Mapped[str] = mapped_column(String(256))
    kind: Mapped[str] = mapped_column(String(16), default="seed")
    cluster: Mapped[str | None] = mapped_column(String(64))
    search_intent: Mapped[str] = mapped_column(String(32), default="unknown")
    source: Mapped[str | None] = mapped_column(String(128))  # where the phrase came from, owner's words
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
