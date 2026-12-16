"""OAuth 2.0 for installed apps (loopback redirect + PKCE), implemented with httpx.

Google's native-app guide: https://developers.google.com/identity/protocols/oauth2/native-app
- redirect http://127.0.0.1:<random port>, code_challenge_method=S256
- token endpoint https://oauth2.googleapis.com/token, revoke https://oauth2.googleapis.com/revoke

Read-only scopes only. No monetary scope (yt-analytics-monetary.readonly) is ever requested.

Identity check: after consent, channels.list?mine=true must return exactly the owned channel being
authorized. Anything else is rejected, the fresh grant is revoked and nothing is stored. With a
Brand Account, Google shows a channel/account chooser during consent: pick the channel you are
authorizing there.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import secrets
import time
import webbrowser
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from . import OwnAnalyticsError

AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
REVOKE_ENDPOINT = "https://oauth2.googleapis.com/revoke"
CHANNELS_ENDPOINT = "https://www.googleapis.com/youtube/v3/channels"
SCOPE_ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"
SCOPE_YOUTUBE = "https://www.googleapis.com/auth/youtube.readonly"
SCOPES = (SCOPE_ANALYTICS, SCOPE_YOUTUBE)
FORBIDDEN_SCOPE_WORDS = ("monetary", "youtube.force-ssl", "youtube.upload", "auth/youtube ")

BRAND_HINT = ("If the channel belongs to a Brand Account, Google shows a chooser during consent: pick that "
              "channel (not your personal account). If the channel's Google account is a different one, "
              "sign in with that account in the browser first.")


class AuthorizationLost(OwnAnalyticsError):
    """Google says the grant is gone (invalid_grant): revoked, expired (Testing-mode 7-day limit) or reset."""


@dataclass
class ClientConfig:
    client_id: str
    client_secret: str | None


def load_client(path: Path) -> ClientConfig:
    if not path.exists():
        raise OwnAnalyticsError(
            f"OAuth client file not found: {path}. Create a 'Desktop app' OAuth client in Google Cloud and save its "
            "JSON there (docs/OWN_ANALYTICS_SETUP.md, step 5).")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise OwnAnalyticsError(f"{path.name} is not valid JSON: {exc}") from exc
    sec = data.get("installed")
    if not sec:
        kind = next(iter(data), "unknown")
        raise OwnAnalyticsError(f"{path.name} is a '{kind}' client. Create an OAuth client of type 'Desktop app' "
                                "(its JSON starts with \"installed\").")
    if not sec.get("client_id"):
        raise OwnAnalyticsError(f"{path.name} has no client_id")
    return ClientConfig(sec["client_id"], sec.get("client_secret"))


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    return verifier, challenge


def build_auth_url(client: ClientConfig, redirect_uri: str, state: str, challenge: str) -> str:
    return AUTH_ENDPOINT + "?" + urlencode({
        "client_id": client.client_id, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": " ".join(SCOPES), "state": state, "code_challenge": challenge,
        "code_challenge_method": "S256", "access_type": "offline",
        # consent: always return a refresh token; select_account: lets you pick the account/brand channel
        "prompt": "consent select_account",
    })


def _google_error(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return f"HTTP {resp.status_code}"
    err = body.get("error")
    if isinstance(err, dict):
        return err.get("message") or str(err)
    return f"{err}: {body.get('error_description', '')}".strip(": ")


def _with_expiry(tok: dict, now: datetime) -> dict:
    tok = dict(tok)
    tok["expires_at"] = (now + timedelta(seconds=int(tok.get("expires_in", 3600)))).isoformat()
    tok.pop("expires_in", None)
    tok.pop("id_token", None)
    return tok


def exchange_code(http: httpx.Client, client: ClientConfig, code: str, verifier: str, redirect_uri: str,
                  now: datetime | None = None) -> dict:
    data = {"code": code, "client_id": client.client_id, "code_verifier": verifier,
            "redirect_uri": redirect_uri, "grant_type": "authorization_code"}
    if client.client_secret:
        data["client_secret"] = client.client_secret
    r = http.post(TOKEN_ENDPOINT, data=data)
    if r.status_code != 200:
        raise OwnAnalyticsError(f"Google refused the authorization code: {_google_error(r)}")
    tok = r.json()
    if not tok.get("refresh_token"):
        raise OwnAnalyticsError("Google returned no refresh token. Remove the app at "
                                "https://myaccount.google.com/permissions and authorize again.")
    return _with_expiry(tok, now or datetime.now(timezone.utc)) | {"client_id": client.client_id}


def check_scopes(tok: dict) -> None:
    granted = set((tok.get("scope") or "").split())
    if SCOPE_ANALYTICS not in granted or SCOPE_YOUTUBE not in granted:
        raise OwnAnalyticsError("Both read-only permissions are needed (YouTube Analytics read-only and YouTube "
                                "read-only). Authorize again and leave both boxes ticked on Google's screen.")
    bad = [s for s in granted if any(w in s + " " for w in FORBIDDEN_SCOPE_WORDS)]
    if bad:
        raise OwnAnalyticsError(f"Unexpected non-read-only permission granted ({', '.join(bad)}); nothing stored.")


def refresh(http: httpx.Client, client: ClientConfig, tok: dict, now: datetime | None = None) -> dict:
    data = {"client_id": client.client_id, "grant_type": "refresh_token", "refresh_token": tok["refresh_token"]}
    if client.client_secret:
        data["client_secret"] = client.client_secret
    r = http.post(TOKEN_ENDPOINT, data=data)
    if r.status_code != 200:
        msg = _google_error(r)
        if "invalid_grant" in msg:
            raise AuthorizationLost(
                "Google no longer accepts this channel's authorization (revoked, or it expired: apps in 'Testing' "
                f"mode get refresh tokens that expire after 7 days). Details: {msg}")
        raise OwnAnalyticsError(f"Token refresh failed: {msg}")
    new = _with_expiry(r.json(), now or datetime.now(timezone.utc))
    new.setdefault("refresh_token", tok["refresh_token"])  # Google usually doesn't resend it
    new["client_id"] = tok.get("client_id", client.client_id)
    return new


def needs_refresh(tok: dict, now: datetime | None = None) -> bool:
    try:
        exp = datetime.fromisoformat(tok["expires_at"])
    except (KeyError, ValueError):
        return True
    return exp - timedelta(seconds=60) <= (now or datetime.now(timezone.utc))


def revoke(http: httpx.Client, token: str) -> tuple[bool, str]:
    r = http.post(REVOKE_ENDPOINT, data={"token": token},
                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    if r.status_code == 200:
        return True, "revoked at Google"
    return False, f"Google answered {r.status_code}: {_google_error(r)}"


def my_channel_ids(http: httpx.Client, access_token: str) -> list[str]:
    """channels.list?mine=true (YouTube Data API, 1 unit): the channel this grant gives access to."""
    r = http.get(CHANNELS_ENDPOINT, params={"part": "id", "mine": "true"},
                 headers={"Authorization": f"Bearer {access_token}"})
    if r.status_code == 401:
        raise AuthorizationLost(f"Google rejected the access token: {_google_error(r)}")
    if r.status_code != 200:
        raise OwnAnalyticsError(f"channels.list?mine=true failed: {_google_error(r)}")
    return [i["id"] for i in r.json().get("items", [])]


def verify_identity(http: httpx.Client, access_token: str, expected_channel_id: str) -> None:
    ids = my_channel_ids(http, access_token)
    if ids != [expected_channel_id]:
        got = ", ".join(ids) if ids else "no YouTube channel"
        raise IdentityMismatch(
            f"This Google authorization is for {got}, not {expected_channel_id}. Nothing was stored. {BRAND_HINT}")


class IdentityMismatch(OwnAnalyticsError):
    pass


# ---- loopback listener -------------------------------------------------------------------------
@dataclass
class LoopbackResult:
    code: str | None = None
    state: str | None = None
    error: str | None = None


class _Handler(http.server.BaseHTTPRequestHandler):
    result: LoopbackResult

    def do_GET(self):  # noqa: N802
        q = parse_qs(urlparse(self.path).query)
        if not q:
            self.send_response(404)
            self.end_headers()
            return
        self.server.result = LoopbackResult(q.get("code", [None])[0], q.get("state", [None])[0],  # type: ignore[attr-defined]
                                            q.get("error", [None])[0])
        ok = self.server.result.code is not None  # type: ignore[attr-defined]
        body = ("<h2>Done. You can close this tab and return to the terminal.</h2>" if ok else
                "<h2>Authorization was not completed. Return to the terminal.</h2>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep the code out of logs and the console
        pass


def run_loopback(build_url, *, timeout: int = 300, open_browser=webbrowser.open, show=print) -> tuple[LoopbackResult, str]:
    """Start a one-shot listener on 127.0.0.1:<free port>, open the consent page, wait for the redirect.
    build_url(redirect_uri) -> the authorization URL. Returns (result, redirect_uri)."""
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    srv.result = None  # type: ignore[attr-defined]
    srv.timeout = 1
    redirect_uri = f"http://127.0.0.1:{srv.server_address[1]}"
    url = build_url(redirect_uri)
    show("Opening Google's consent page in your browser. If it doesn't open, paste this address into it:")
    show(url)
    try:
        open_browser(url)
    except Exception:  # noqa: BLE001 - the printed URL still works
        pass
    deadline = time.monotonic() + timeout
    try:
        while srv.result is None and time.monotonic() < deadline:  # type: ignore[attr-defined]
            srv.handle_request()
    finally:
        srv.server_close()
    return (srv.result or LoopbackResult(error="timed out waiting for Google's redirect")), redirect_uri  # type: ignore[attr-defined]
