"""ORM models for Phase 1.

Design rules:
- Snapshots are append-only. We never overwrite history.
- Every collected number carries `source` and `collected_at`.
- Unknown stays NULL. Hidden subscriber counts are NULL, not 0.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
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
    # owned | tracked | discovered | ignored
    tracking_status: Mapped[str] = mapped_column(String(32), default="owned")
    category_label: Mapped[str | None] = mapped_column(String(128))
    niche_label: Mapped[str | None] = mapped_column(String(128))
    target_markets: Mapped[str | None] = mapped_column(String(256))  # comma list e.g. "US,UK"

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
