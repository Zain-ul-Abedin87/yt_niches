"""Own-channel analytics workflows: authorize, verify, fetch, revoke, status.

Every function that talks to Google first calls require_enabled(settings): with the feature flag
off, nothing here makes a network call. Tests pass an httpx.Client with a MockTransport.
"""
from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import httpx
from sqlalchemy.orm import Session

from ...models import OwnAnalyticsRow, OwnAnalyticsRun
from . import OwnAnalyticsError, require_enabled
from . import oauth as O
from . import store as S
from .channels import owned_channels, resolve_owned
from .token_store import TokenStore, client_secrets_path

REPORTS_ENDPOINT = "https://youtubeanalytics.googleapis.com/v2/reports"
VIDEOS_ENDPOINT = "https://www.googleapis.com/youtube/v3/videos"
CORE = "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,subscribersLost"

# Checked against Google's documentation on 2026-12-16 (docs/OWN_ANALYTICS_SETUP.md, "Metrics").
UNAVAILABLE = {
    "impressions_and_ctr": (
        "Thumbnail impressions and impressions click-through rate are not metrics of the YouTube Analytics API "
        "(https://developers.google.com/youtube/analytics/metrics lists only adImpressions, which counts ad "
        "impressions). They exist only in YouTube Reporting API bulk reports (channel_reach_basic_a1: "
        "video_thumbnail_impressions, video_thumbnail_impressions_ctr), which need a reporting job and daily CSV "
        "downloads; not implemented in this version. Shown as 'not available', never 0."),
}


def report_specs(settings) -> dict[str, dict]:
    return {
        "channel_daily": {"dimensions": "day", "metrics": CORE, "sort": "day"},
        "top_videos": {"dimensions": "video", "metrics": CORE, "sort": "-views",
                       "maxResults": str(settings.own_analytics_top_videos)},
        "traffic_sources": {"dimensions": "insightTrafficSourceType", "metrics": "views,estimatedMinutesWatched",
                            "sort": "-views"},
        # Google allows at most 25 rows for traffic-source detail reports.
        "search_terms": {"dimensions": "insightTrafficSourceDetail", "metrics": "views,estimatedMinutesWatched",
                         "filters": "insightTrafficSourceType==YT_SEARCH", "sort": "-views", "maxResults": "25"},
        "geography": {"dimensions": "country", "metrics": CORE, "sort": "-views"},
    }


RETENTION_SPEC = {"dimensions": "elapsedVideoTimeRatio", "metrics": "audienceWatchRatio,relativeRetentionPerformance"}


@dataclass
class Deps:
    http: httpx.Client
    store: TokenStore


def default_deps(settings) -> Deps:
    return Deps(httpx.Client(timeout=settings.http_timeout_seconds), TokenStore.from_settings(settings))


def _now(now):
    return now or datetime.now(timezone.utc)


# ---- authorization -----------------------------------------------------------------------------
def authorize_channel(session: Session, settings, channel: str, deps: Deps, *, loopback=None,
                      show=print, now: datetime | None = None) -> dict:
    require_enabled(settings)
    target = resolve_owned(channel)
    client = O.load_client(client_secrets_path(settings))
    verifier, challenge = O.pkce_pair()
    state = secrets.token_urlsafe(24)
    show(f"Authorizing {target.key} ({target.channel_id}), read-only. {O.BRAND_HINT}")
    loopback = loopback or (lambda build: O.run_loopback(build, timeout=settings.own_analytics_auth_timeout_seconds,
                                                          show=show))
    res, redirect_uri = loopback(lambda uri: O.build_auth_url(client, uri, state, challenge))
    if res.error or not res.code:
        raise OwnAnalyticsError(f"Authorization not completed: {res.error or 'no code returned'}. Nothing stored.")
    if res.state != state:
        raise OwnAnalyticsError("The answer from the browser didn't match this request (state check). Nothing stored.")
    tok = O.exchange_code(deps.http, client, res.code, verifier, redirect_uri, now=_now(now))
    try:
        O.check_scopes(tok)
        O.verify_identity(deps.http, tok["access_token"], target.channel_id)
    except OwnAnalyticsError:
        O.revoke(deps.http, tok["refresh_token"])  # don't leave an unused grant behind
        raise
    method = deps.store.save(target.channel_id, tok)
    t = _now(now)
    S.upsert_auth(session, target.channel_id, status="authorized", scopes=tok.get("scope"),
                  token_protection=method, authorized_at=t, last_verified_at=t, last_attempt_at=t, last_error=None)
    session.commit()
    return {"channel_id": target.channel_id, "key": target.key, "token_protection": method}


def _lose(session: Session, deps: Deps, channel_id: str, status: str, msg: str) -> None:
    deps.store.delete(channel_id)
    S.upsert_auth(session, channel_id, status=status, last_error=msg, last_attempt_at=datetime.now(timezone.utc))
    S.delete_channel_data(session, channel_id)
    session.commit()


def access_token(session: Session, settings, channel_id: str, deps: Deps, now: datetime | None = None) -> str:
    require_enabled(settings)
    tok = deps.store.load(channel_id)
    if tok is None:
        raise OwnAnalyticsError(f"{channel_id} is not authorized yet. Run: own-analytics authorize --channel {channel_id}")
    client = O.load_client(client_secrets_path(settings))
    if tok.get("client_id") and tok["client_id"] != client.client_id:
        raise OwnAnalyticsError("The stored authorization was made with a different OAuth client. Run "
                                f"own-analytics revoke --channel {channel_id}, then authorize again.")
    if O.needs_refresh(tok, _now(now)):
        try:
            tok = O.refresh(deps.http, client, tok, now=_now(now))
        except O.AuthorizationLost as exc:
            _lose(session, deps, channel_id, "lost", str(exc))
            raise
        deps.store.save(channel_id, tok)
    return tok["access_token"]


def verify_channel(session: Session, settings, channel: str, deps: Deps, now: datetime | None = None) -> dict:
    """III.E.4.b re-verification: still authorized, still the same channel, stored videos still exist."""
    require_enabled(settings)
    cid = resolve_owned(channel).channel_id
    t = _now(now)
    try:
        token = access_token(session, settings, cid, deps, now=t)
        try:
            O.verify_identity(deps.http, token, cid)
        except O.IdentityMismatch as exc:
            _lose(session, deps, cid, "mismatch", str(exc))
            raise
        except O.AuthorizationLost as exc:
            _lose(session, deps, cid, "lost", str(exc))
            raise
        gone = _deleted_videos(deps.http, token, S.stored_video_ids(session, cid))
        removed = S.delete_rows_for_videos(session, cid, gone)
    except httpx.HTTPError as exc:
        S.upsert_auth(session, cid, last_attempt_at=t, last_error=f"network error: {exc}")
        session.commit()
        raise OwnAnalyticsError(f"Could not reach Google to verify {cid}: {exc}. If no check succeeds within 30 days "
                                "of the last one, the stored analytics are deleted.") from exc
    S.upsert_auth(session, cid, status="authorized", last_verified_at=t, last_attempt_at=t, last_error=None)
    session.commit()
    return {"channel_id": cid, "verified_at": t, "deleted_video_ids": gone, "rows_deleted": removed}


def _deleted_videos(http: httpx.Client, token: str, video_ids: list[str]) -> list[str]:
    found: set[str] = set()
    for i in range(0, len(video_ids), 50):
        chunk = video_ids[i:i + 50]
        r = http.get(VIDEOS_ENDPOINT, params={"part": "id", "id": ",".join(chunk), "maxResults": "50"},
                     headers={"Authorization": f"Bearer {token}"})
        if r.status_code != 200:
            raise OwnAnalyticsError(f"videos.list failed: {O._google_error(r)}")
        found |= {it["id"] for it in r.json().get("items", [])}
    return [v for v in video_ids if v not in found]


def revoke_channel(session: Session, settings, channel: str, deps: Deps) -> list[str]:
    """Delete the local token and ALL stored analytics of the channel. With the flag on, also revoke
    the grant at Google; with it off, no network call is made (remove the app's access yourself at
    https://myaccount.google.com/permissions)."""
    cid = resolve_owned(channel).channel_id
    msgs = []
    tok = None
    try:
        tok = deps.store.load(cid)
    except (OSError, ValueError) as exc:
        msgs.append(f"token file could not be read ({exc}); deleting it")
    if tok and settings.own_analytics_enabled:
        try:
            ok, msg = O.revoke(deps.http, tok.get("refresh_token") or tok.get("access_token", ""))
        except httpx.HTTPError as exc:
            ok, msg = False, f"network error: {exc}"
        msgs.append(msg if ok else f"Google revocation failed ({msg}); remove access at "
                                   "https://myaccount.google.com/permissions")
    elif tok:
        msgs.append("feature flag is off: no call to Google; remove access at https://myaccount.google.com/permissions")
    msgs.append("local token deleted" if deps.store.delete(cid) else "no local token file")
    rows = S.delete_channel_data(session, cid)
    S.upsert_auth(session, cid, status="revoked", last_error=None)
    session.commit()
    msgs.append(f"stored analytics deleted ({rows} rows)")
    return msgs


# ---- fetching ----------------------------------------------------------------------------------
def _query(http: httpx.Client, token: str, start: date, end: date, spec: dict) -> dict:
    params = {"ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat(), **spec}
    r = http.get(REPORTS_ENDPOINT, params=params, headers={"Authorization": f"Bearer {token}"})
    if r.status_code == 401:
        raise O.AuthorizationLost(f"Google rejected the access token: {O._google_error(r)}")
    if r.status_code != 200:
        raise OwnAnalyticsError(O._google_error(r))
    return r.json()


def parse_rows(body: dict) -> tuple[list[str], list[dict]]:
    """-> (dimension header names, [{dim, dim2, <column>: value|None}]). A metric missing from the
    response stays None; Google's 0 stays 0."""
    headers = [h["name"] for h in body.get("columnHeaders", [])]
    kinds = [h.get("columnType") for h in body.get("columnHeaders", [])]
    dims = [h for h, k in zip(headers, kinds) if k == "DIMENSION"]
    out = []
    for row in body.get("rows") or []:
        vals = dict(zip(headers, row))
        rec = {"dim_value": None if not dims else _s(vals.get(dims[0])),
               "dim2_value": None if len(dims) < 2 else _s(vals.get(dims[1]))}
        for api, col in S.METRIC_COLUMNS.items():
            v = vals.get(api)
            rec[col] = None if v is None else float(v)
        out.append(rec)
    return dims, out


def _s(v):
    return None if v is None else str(v)


def fetch_channel(session: Session, settings, channel: str, deps: Deps, *, days: int | None = None,
                  now: datetime | None = None) -> OwnAnalyticsRun:
    require_enabled(settings)
    cid = resolve_owned(channel).channel_id
    t = _now(now)
    verify_channel(session, settings, cid, deps, now=t)  # re-check identity before every fetch
    token = access_token(session, settings, cid, deps, now=t)
    days = days or settings.own_analytics_default_days
    end = t.date() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    run = OwnAnalyticsRun(youtube_channel_id=cid, started_at=t, start_date=start, end_date=end, status="running")
    session.add(run)
    session.flush()
    meta: dict[str, dict] = {}

    def do(name: str, spec: dict, dim_override: str | None = None) -> list[dict]:
        m = meta.setdefault(name, {"status": "ok", "metrics": spec["metrics"].split(","), "rows": 0})
        try:
            body = _query(deps.http, token, start, end, spec)
        except O.AuthorizationLost:
            raise
        except (OwnAnalyticsError, httpx.HTTPError) as exc:
            m.setdefault("errors", []).append(str(exc)[:300])
            m["status"] = "partial" if m["rows"] else "failed"
            return []
        _, rows = parse_rows(body)
        for r in rows:
            if dim_override is not None:  # retention: the video ID is the filter, the ratio the dimension
                r["dim2_value"], r["dim_value"] = r["dim_value"], dim_override
            session.add(OwnAnalyticsRow(run_id=run.id, youtube_channel_id=cid, report=name, **r))
        m["rows"] += len(rows)
        if m.get("errors"):
            m["status"] = "partial"
        return rows

    try:
        top = []
        for name, spec in report_specs(settings).items():
            got = do(name, spec)
            if name == "top_videos":
                top = [r["dim_value"] for r in got if r["dim_value"]]
        for vid in top[: settings.own_analytics_retention_videos]:
            do("retention", {**RETENTION_SPEC, "filters": f"video=={vid}"}, dim_override=vid)
    except O.AuthorizationLost as exc:
        session.rollback()
        _lose(session, deps, cid, "lost", str(exc))
        raise
    for k, reason in UNAVAILABLE.items():
        meta[k] = {"status": "unavailable", "metrics": [], "reason": reason}
    fetched = [m for k, m in meta.items() if m["status"] != "unavailable"]
    if all(m["status"] == "ok" for m in fetched):
        run.status = "succeeded"
    elif any(m["status"] in ("ok", "partial") for m in fetched):
        run.status = "partial"
    else:
        run.status = "failed"
    run.reports_json = json.dumps(meta)
    run.finished_at = datetime.now(timezone.utc)
    session.commit()
    return run


# ---- status (local only, no network) -----------------------------------------------------------
@dataclass
class ChannelStatus:
    channel_id: str
    key: str
    niche: str | None
    token_file: bool
    summary: dict = field(default_factory=dict)


def status(session: Session, settings, store: TokenStore | None = None, now: datetime | None = None) -> list[ChannelStatus]:
    store = store or TokenStore.from_settings(settings)
    return [ChannelStatus(c.channel_id, c.key, c.niche, store.exists(c.channel_id),
                          S.channel_summary(session, c.channel_id, now)) for c in owned_channels()]
