import pytest

from backend.app.collectors.youtube_url import RefKind, UnsupportedUrlError, parse_youtube_reference as p

CID = "UC" + "a" * 22


@pytest.mark.parametrize("raw,kind,value", [
    ("https://www.youtube.com/@SpaceDocs", RefKind.HANDLE, "@SpaceDocs"),
    ("youtube.com/@space.docs/videos", RefKind.HANDLE, "@space.docs"),
    ("@SpaceDocs", RefKind.HANDLE, "@SpaceDocs"),
    (f"https://www.youtube.com/channel/{CID}", RefKind.CHANNEL_ID, CID),
    (CID, RefKind.CHANNEL_ID, CID),
    ("https://m.youtube.com/user/OldName", RefKind.LEGACY_USERNAME, "OldName"),
    ("https://www.youtube.com/c/CustomName", RefKind.CUSTOM_URL, "CustomName"),
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1", RefKind.VIDEO_ID, "dQw4w9WgXcQ"),
    ("https://youtu.be/dQw4w9WgXcQ?si=x", RefKind.VIDEO_ID, "dQw4w9WgXcQ"),
    ("https://www.youtube.com/shorts/dQw4w9WgXcQ", RefKind.VIDEO_ID, "dQw4w9WgXcQ"),
    ("https://www.youtube.com/live/dQw4w9WgXcQ", RefKind.VIDEO_ID, "dQw4w9WgXcQ"),
])
def test_parses(raw, kind, value):
    ref = p(raw)
    assert ref.kind is kind and ref.value == value


@pytest.mark.parametrize("raw", ["", "https://vimeo.com/123", "https://www.youtube.com/",
                                 "https://www.youtube.com/watch?v=short", "https://www.youtube.com/feed/trending"])
def test_rejects(raw):
    with pytest.raises(UnsupportedUrlError):
        p(raw)
