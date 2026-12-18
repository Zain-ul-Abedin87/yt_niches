from __future__ import annotations

import os

# Tests never read the owner's .env: an AI switch or budget there changed what /assistant showed
# (two failures on his Windows PC, 17 Dec). Must be set before backend.app.config is imported.
os.environ["YTI_ENV_FILE"] = ""
os.environ.setdefault("YTI_YOUTUBE_API_KEY", "test-key")
os.environ["YTI_DATABASE_URL"] = "sqlite:///:memory:"
os.environ.setdefault("YTI_REQUIRE_PRIVACY_ACCEPTANCE", "false")  # tested explicitly in test_privacy.py
# Never let a test's `cli daily` (often a subprocess) clean the owner's real database/backups folder.
# Tests of the automatic backup clean-up turn it on explicitly with temp folders.
os.environ["YTI_AUTO_PRUNE_BACKUPS"] = "false"
os.environ.setdefault("YTI_ALLOWED_HOSTS", "127.0.0.1,localhost,[::1],testserver")  # TestClient sends Host: testserver

import html
import logging
from pathlib import Path

import pytest

from backend.tests.requirements_check import missing_requirements

# A venv made before a package was added to requirements.txt fails deep inside test
# collection (e.g. "No module named 'mcp'"). This runs before any other import here or in a
# test module, so it says plainly what's wrong and how to fix it.
_MISSING = missing_requirements(Path(__file__).resolve().parents[2] / "requirements.txt")
if _MISSING:
    pytest.exit("This Python environment is missing packages from requirements.txt: "
                + ", ".join(_MISSING) + ". Install them with: "
                + r".venv\Scripts\pip install -r requirements.txt (Windows) or "
                + ".venv/bin/pip install -r requirements.txt", returncode=4)


import httpx
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from backend.app import db as dbmod
from backend.app.collectors.quota import QuotaTracker
from backend.app.collectors.youtube_client import YouTubeClient
from backend.app.db import Base


logging.getLogger("httpx").setLevel(logging.WARNING)


@pytest.fixture(autouse=True)
def engine():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    dbmod.set_engine(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    from sqlalchemy.orm import sessionmaker
    s = sessionmaker(bind=engine, expire_on_commit=False)()
    yield s
    s.close()


class FakeYouTube:
    """Routes httpx requests to canned API responses and records calls."""

    def __init__(self):
        self.channels: dict[str, dict] = {}
        self.handles: dict[str, str] = {}
        self.playlists: dict[str, list[str]] = {}
        self.videos: dict[str, dict] = {}
        self.calls: list[tuple[str, dict]] = []
        self.fail_next: list[tuple[int, str]] = []
        self.search_results: dict[str, list[str]] = {}  # "query text" or "query text|REGION" -> video IDs
        self.comments: dict[str, list[tuple[str, str, int]] | str] = {}  # video ID -> [(id, text, likes)] or "disabled"
        self.sections: dict[str, list[dict]] = {}  # channel ID -> channelSections items

    def handler(self, request: httpx.Request) -> httpx.Response:
        resource = request.url.path.rsplit("/", 1)[-1]
        p = dict(request.url.params)
        self.calls.append((resource, p))
        if self.fail_next:
            status, reason = self.fail_next.pop(0)
            return httpx.Response(status, json={"error": {"message": reason, "errors": [{"reason": reason}]}})
        if resource == "channels":
            if "forHandle" in p:
                cid = self.handles.get(p["forHandle"].lstrip("@").lower())
                items = [self.channels[cid]] if cid else []
            elif "forUsername" in p:
                items = []
            else:
                items = [self.channels[i] for i in p["id"].split(",") if i in self.channels]
            return httpx.Response(200, json={"items": items})
        if resource == "playlistItems":
            ids = self.playlists.get(p["playlistId"], [])
            start = int(p.get("pageToken") or 0)
            n = int(p["maxResults"])
            page = ids[start:start + n]
            body = {"items": [{"contentDetails": {"videoId": v}} for v in page]}
            if start + n < len(ids):
                body["nextPageToken"] = str(start + n)
            return httpx.Response(200, json=body)
        if resource == "search":
            ids = self.search_results.get(f'{p["q"]}|{p.get("regionCode", "")}',
                                          self.search_results.get(p["q"], []))[: int(p["maxResults"])]
            items = []
            for vid in ids:
                sn = self.videos[vid]["snippet"]
                # Like the real search.list, snippet titles come HTML-escaped ("&amp;", "&#39;");
                # videos.list (above) returns them plain.
                items.append({"id": {"kind": "youtube#video", "videoId": vid},
                              "snippet": {"channelId": sn["channelId"], "title": html.escape(sn["title"]),
                                          "publishedAt": sn["publishedAt"]}})
            return httpx.Response(200, json={"items": items})
        if resource == "channelSections":
            if p["channelId"] not in self.channels:
                return httpx.Response(404, json={"error": {"message": "nf", "errors": [{"reason": "channelNotFound"}]}})
            return httpx.Response(200, json={"items": self.sections.get(p["channelId"], [])})
        if resource == "commentThreads":
            got = self.comments.get(p["videoId"])
            if got == "disabled":
                return httpx.Response(403, json={"error": {"message": "disabled", "errors": [{"reason": "commentsDisabled"}]}})
            if got is None and p["videoId"] not in self.videos:
                return httpx.Response(404, json={"error": {"message": "nf", "errors": [{"reason": "videoNotFound"}]}})
            items = [{"id": f"T{cid}", "snippet": {"videoId": p["videoId"], "topLevelComment": {"id": cid, "snippet": {
                "textDisplay": text, "authorDisplayName": "Someone", "likeCount": likes,
                "publishedAt": "2026-12-01T10:00:00Z", "updatedAt": "2026-12-01T10:00:00Z"}}}}
                     for cid, text, likes in (got or [])][: int(p["maxResults"])]
            return httpx.Response(200, json={"items": items})
        if resource == "videos":
            return httpx.Response(200, json={"items": [self.videos[i] for i in p["id"].split(",") if i in self.videos]})
        return httpx.Response(404, json={"error": {"message": "nope", "errors": [{"reason": "notFound"}]}})

    # builders
    def add_channel(self, cid: str, handle: str, subs: str | None = "1230", hidden=False, country="US"):
        stats = {"viewCount": "50000", "videoCount": "3", "hiddenSubscriberCount": hidden}
        if subs is not None and not hidden:
            stats["subscriberCount"] = subs
        self.channels[cid] = {
            "id": cid,
            "snippet": {"title": f"Channel {handle}", "customUrl": f"@{handle}",
                        "publishedAt": "2024-03-01T12:00:00Z", "country": country, "thumbnails": {}},
            "statistics": stats,
            "contentDetails": {"relatedPlaylists": {"uploads": "UU" + cid[2:]}},
        }
        self.handles[handle.lower()] = cid
        self.playlists.setdefault("UU" + cid[2:], [])

    def add_video(self, cid: str, vid: str, views: int, published: str, duration="PT8M5S", title: str | None = None):
        self.videos[vid] = {
            "id": vid,
            "snippet": {"channelId": cid, "title": title or f"Video {vid}", "publishedAt": published,
                        "tags": ["a", "b"], "categoryId": "28"},
            "statistics": {"viewCount": str(views), "likeCount": "10", "commentCount": "2"},
            "contentDetails": {"duration": duration},
        }
        self.playlists["UU" + cid[2:]].insert(0, vid)


@pytest.fixture
def fake():
    return FakeYouTube()


@pytest.fixture
def client(fake):
    http = httpx.Client(transport=httpx.MockTransport(fake.handler))
    return YouTubeClient("test-key", QuotaTracker(daily_budget=1000), http=http, backoff_seconds=0)


def pytest_configure(config):
    config.addinivalue_line("markers", "ownership_guard: run with the real owned-status guard (see channels.assert_owner_authorized)")


@pytest.fixture(autouse=True)
def _relax_owner_guard(request, monkeypatch):
    """Most tests add made-up channels as owned to set up data; they don't test who may do that.
    Tests marked ownership_guard (test_ownership_guard.py) run with the real guard."""
    if request.node.get_closest_marker("ownership_guard"):
        return
    from backend.app.services import channels
    monkeypatch.setattr(channels, "assert_owner_authorized", lambda *a, **k: None)



# ---- OAuth token protection in tests: see backend/tests/token_helpers.py -------------------------
@pytest.fixture(autouse=True)
def _fake_token_protection(monkeypatch):
    from backend.app.services.own_analytics import token_store as T
    from backend.tests import token_helpers as H
    monkeypatch.setattr(T, "_dpapi", H.fake_dpapi)
    monkeypatch.setattr(T, "dpapi_available", lambda: True)
