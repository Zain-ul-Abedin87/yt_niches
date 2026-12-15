"""Thin, quota-aware wrapper over the YouTube Data API v3 (public data, API key only)."""
from __future__ import annotations

import logging
import time
from collections.abc import Iterable, Iterator
from typing import Any

import httpx

from .quota import QuotaExhaustedByGoogle, QuotaTracker

log = logging.getLogger(__name__)

API_BASE = "https://www.googleapis.com/youtube/v3"
MAX_IDS_PER_CALL = 50


class YouTubeApiError(RuntimeError):
    def __init__(self, status: int, reason: str, message: str):
        super().__init__(f"YouTube API {status} {reason}: {message}")
        self.status = status
        self.reason = reason


class MissingApiKey(RuntimeError):
    pass


def _chunks(items: list[str], size: int) -> Iterator[list[str]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


class YouTubeClient:
    def __init__(
        self,
        api_key: str,
        quota: QuotaTracker,
        http: httpx.Client | None = None,
        max_retries: int = 3,
        backoff_seconds: float = 1.5,
    ):
        if not api_key:
            raise MissingApiKey("Set YTI_YOUTUBE_API_KEY in .env (see .env.example).")
        self._key = api_key
        self._quota = quota
        self._http = http or httpx.Client(timeout=20.0)
        self._max_retries = max_retries
        self._backoff = backoff_seconds

    # ---- low level -------------------------------------------------------
    def _get(self, resource: str, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        self._quota.ensure_available(endpoint)
        query = {k: v for k, v in params.items() if v is not None}
        # Key goes in a header, never the URL: URLs end up in logs, proxies and tracebacks.
        headers = {"X-goog-api-key": self._key}
        attempt = 0
        while True:
            attempt += 1
            try:
                resp = self._http.get(f"{API_BASE}/{resource}", params=query, headers=headers)
            except httpx.TransportError as exc:
                if attempt > self._max_retries:
                    raise
                log.warning("transport error, retrying", extra={"data": {"endpoint": endpoint, "err": str(exc)}})
                time.sleep(self._backoff * attempt)
                continue

            # Google counts the request against quota whether or not it succeeds.
            self._quota.record(endpoint)

            if resp.status_code == 200:
                return resp.json()

            reason, message = _error_reason(resp)
            if reason in {"quotaExceeded", "dailyLimitExceeded"}:
                raise QuotaExhaustedByGoogle(message)
            if resp.status_code >= 500 or reason in {"rateLimitExceeded", "userRateLimitExceeded"}:
                if attempt <= self._max_retries:
                    time.sleep(self._backoff * attempt)
                    continue
            raise YouTubeApiError(resp.status_code, reason, message)

    # ---- channels ---------------------------------------------------------
    _CHANNEL_PARTS = "snippet,statistics,contentDetails"

    def channel_by_handle(self, handle: str) -> dict[str, Any] | None:
        data = self._get("channels", "channels.list", {"part": self._CHANNEL_PARTS, "forHandle": handle})
        items = data.get("items") or []
        return items[0] if items else None

    def channel_by_username(self, username: str) -> dict[str, Any] | None:
        data = self._get("channels", "channels.list", {"part": self._CHANNEL_PARTS, "forUsername": username})
        items = data.get("items") or []
        return items[0] if items else None

    def channels_by_ids(self, ids: Iterable[str]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for chunk in _chunks(list(dict.fromkeys(ids)), MAX_IDS_PER_CALL):
            data = self._get("channels", "channels.list", {"part": self._CHANNEL_PARTS, "id": ",".join(chunk), "maxResults": 50})
            out.extend(data.get("items") or [])
        return out

    # ---- videos -----------------------------------------------------------
    def videos_by_ids(self, ids: Iterable[str]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for chunk in _chunks(list(dict.fromkeys(ids)), MAX_IDS_PER_CALL):
            data = self._get(
                "videos", "videos.list",
                {"part": "snippet,statistics,contentDetails", "id": ",".join(chunk), "maxResults": 50},
            )
            out.extend(data.get("items") or [])
        return out

    # ---- search (own quota bucket) ------------------------------------------
    def search_videos(
        self, query: str, *, max_results: int = 25, region_code: str | None = None,
        relevance_language: str | None = None, published_after: str | None = None,
        order: str = "relevance", video_duration: str | None = None,
    ) -> list[dict[str, Any]]:
        """One search.list call (one page, <=50 results). The query is always user-entered."""
        if order not in {"relevance", "date", "viewCount"}:
            raise ValueError("order must be 'relevance', 'date' or 'viewCount'")
        if video_duration not in (None, "short", "medium", "long"):
            raise ValueError("video_duration must be short, medium, long or None")
        data = self._get("search", "search.list", {
            "part": "snippet", "q": query, "type": "video", "maxResults": max(1, min(50, max_results)),
            "regionCode": region_code or None, "relevanceLanguage": relevance_language or None,
            "publishedAfter": published_after, "order": order, "videoDuration": video_duration,
        })
        return [i for i in data.get("items") or [] if (i.get("id") or {}).get("videoId")]

    # ---- comments -----------------------------------------------------------
    def featured_channel_ids(self, channel_id: str) -> list[str]:
        """One channelSections.list call (1 unit, no OAuth for a public channel): the channel IDs
        in the channel's "multipleChannels" sections, i.e. channels its owner chose to feature,
        in the order the sections list them. Section titles are not returned to the caller."""
        data = self._get("channelSections", "channelSections.list",
                         {"part": "snippet,contentDetails", "channelId": channel_id})
        out: list[str] = []
        for sec in data.get("items") or []:
            if (sec.get("snippet") or {}).get("type") != "multipleChannels":
                continue
            for cid in (sec.get("contentDetails") or {}).get("channels") or []:
                if cid and cid != channel_id and cid not in out:
                    out.append(cid)
        return out

    def comment_threads(self, video_id: str, *, max_results: int = 100) -> list[dict[str, Any]]:
        """One commentThreads.list call (1 unit): a video's top-level comments in YouTube's own
        "relevance" order, as plain text. Raises YouTubeApiError (403 commentsDisabled, 404
        videoNotFound) like every other call."""
        data = self._get("commentThreads", "commentThreads.list", {
            "part": "snippet", "videoId": video_id, "maxResults": max(1, min(100, max_results)),
            "order": "relevance", "textFormat": "plainText",
        })
        return data.get("items") or []

    def playlist_video_ids(self, playlist_id: str, limit: int) -> list[str]:
        """Most-recent-first video IDs from an uploads playlist, at 1 unit per 50."""
        ids: list[str] = []
        page_token: str | None = None
        while len(ids) < limit:
            data = self._get(
                "playlistItems", "playlistItems.list",
                {"part": "contentDetails", "playlistId": playlist_id,
                 "maxResults": min(50, limit - len(ids)), "pageToken": page_token},
            )
            for item in data.get("items") or []:
                vid = (item.get("contentDetails") or {}).get("videoId")
                if vid:
                    ids.append(vid)
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return ids[:limit]


def _error_reason(resp: httpx.Response) -> tuple[str, str]:
    try:
        err = resp.json().get("error", {})
        errors = err.get("errors") or [{}]
        return errors[0].get("reason", "unknown"), err.get("message", resp.text[:200])
    except ValueError:
        return "unknown", resp.text[:200]
