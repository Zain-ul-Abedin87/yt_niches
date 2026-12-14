from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ChannelCreate(BaseModel):
    url: str = Field(min_length=3, max_length=1024)
    category_label: str | None = Field(default=None, max_length=128)
    niche_label: str | None = Field(default=None, max_length=128)
    target_markets: str | None = Field(default=None, max_length=256, examples=["US,UK,CA"])


class ChannelUpdate(BaseModel):
    is_enabled: bool | None = None
    category_label: str | None = Field(default=None, max_length=128)
    niche_label: str | None = Field(default=None, max_length=128)
    target_markets: str | None = Field(default=None, max_length=256)


class SnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    collected_at: datetime
    subscriber_count: int | None
    subscriber_count_hidden: bool
    view_count: int | None
    video_count: int | None
    source: str


class ChannelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    youtube_channel_id: str
    handle: str | None
    title: str
    channel_created_at: datetime | None
    country: str | None
    is_owned: bool
    is_enabled: bool
    tracking_status: str
    category_label: str | None
    niche_label: str | None
    target_markets: str | None
    last_scanned_at: datetime | None
    latest_snapshot: SnapshotOut | None = None


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    job_type: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    items_processed: int
    error_summary: str | None
