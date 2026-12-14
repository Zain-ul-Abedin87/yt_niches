from fastapi.testclient import TestClient

from backend.app.api import routes
from backend.app.main import create_app

CID = "UC" + "d" * 22


def test_api_flow(client, fake):
    fake.add_channel(CID, "apitest")
    app = create_app(run_migrations=False)
    app.dependency_overrides[routes.get_client] = lambda: client
    tc = TestClient(app)
    r = tc.post("/api/channels", json={"url": "https://www.youtube.com/@apitest", "target_markets": "US,UK"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["youtube_channel_id"] == CID and body["latest_snapshot"]["subscriber_count"] == 1230
    assert tc.post("/api/channels", json={"url": "https://vimeo.com/1"}).status_code == 422
    assert tc.post("/api/channels", json={"url": "@nobodyhere"}).status_code == 404
    assert tc.post("/api/jobs/collect").json()["status"] == "succeeded"
    assert tc.get("/").status_code == 200
    assert tc.get(f"/channels/{body['id']}").status_code == 200
    assert tc.get("/api/quota").json()["default"]["used"] >= 1


def test_dashboard_has_required_disclosures_and_hides_outlier(client, fake):
    fake.add_channel(CID, "apitest")
    app = create_app(run_migrations=False)
    app.dependency_overrides[routes.get_client] = lambda: client
    tc = TestClient(app)
    cid = tc.post("/api/channels", json={"url": "@apitest"}).json()["id"]
    page = tc.get(f"/channels/{cid}").text
    assert "https://www.youtube.com/t/terms" in page  # Developer Policies III.A.1
    assert "not provided by YouTube" in page  # III.E.4.h disclosure
    assert "Outlier ×" not in page and "switched off" in page
