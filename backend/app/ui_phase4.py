"""Phase 4 pages: Today, Watchlist, Competitor Uploads, Daily Ideas, Alerts, Keyword Families, Content Gaps and
Export. Server-rendered like ui.py and built on the same helpers (research group scope, page frame, messages).

Nothing on these pages calls YouTube or an AI model when it loads. The only buttons that can use quota are
"Run selected" on the Watchlist (owner only, with an allowance typed for that press) and scheduled watching (off by
default, owner only). No button here makes a paid AI call; "Write with Claude" opens the existing budgeted
Next-Level Ideas page for that input, where the cost is shown before any press.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from .api.routes import get_session
from .config import get_settings
from .models import Channel, utcnow
from .services import alerts as A
from .services import creator_profile as CP
from .services import groups as G
from .services import upload_monitor as UM
from .services import watch_scheduler as WS
from .services import watchlist as W
from .services.runtime import build_client
from .ui import _back, _page, _scope

router = APIRouter()
CHANNEL_COOKIE = "yti_channel"


def _tester(request: Request) -> bool:
    return bool(getattr(request.state, "tester", False))


def _owned_choice(request: Request, session: Session, grp) -> tuple[list[Channel], Channel | None]:
    """Your channels in this research group, and the one picked (?channel=, then the saved choice). With one
    channel only, it is picked. A channel of another group is never picked."""
    owned = G.owned_channels(session, grp) if grp is not None else []
    raw = request.query_params.get("channel")
    if raw is None:
        saved = request.cookies.get(CHANNEL_COOKIE, "")
        gk, _, cid = saved.partition("|")
        raw = cid if gk == W.group_key(grp) else ""
    pick = next((c for c in owned if str(c.id) == str(raw)), None)
    if pick is None and len(owned) == 1:
        pick = owned[0]
    return owned, pick


def _remember_channel(resp, grp, ch: Channel | None) -> None:
    resp.set_cookie(CHANNEL_COOKIE, f"{W.group_key(grp)}|{ch.id if ch else ''}", max_age=30 * 86400,
                    samesite="lax", httponly=True)


def _profile(session: Session, grp, ch: Channel | None, tester: bool) -> dict:
    return CP.get(session, grp.slug if grp else None, tester=tester, channel_id=ch.id if ch else None)


def _q(grp, **extra) -> str:
    params = {"group": grp.slug} if grp is not None else {}
    params.update({k: v for k, v in extra.items() if v not in (None, "")})
    return ("?" + urlencode(params)) if params else ""


# ----------------------------------------------------------------------------- Today
@router.get("/today", response_class=HTMLResponse)
def today(request: Request, session: Session = Depends(get_session)):
    from .models import Opportunity
    from .services import daily_ideas as DI
    from .services import keyword_families as KF
    settings = get_settings()
    grp = _scope(request, session)
    tester = _tester(request)
    owned, ch = _owned_choice(request, session, grp)
    now = utcnow()
    if not tester:
        A.refresh_alerts(session, settings, now=now)
    recs = DI.todays(session, settings, group=grp, owned=ch, profile=_profile(session, grp, ch, tester), now=now)
    session.commit()
    uploads = UM.followed_uploads(session, grp, "48h", now=now)[:6]
    statuses = W.statuses(session, grp, settings, now)
    fams = [f for f in KF.group_topic_families(session, grp, limit=12) if f.coverage == "none"][:5] if grp else []
    from sqlalchemy import select
    ideas_stmt = select(Opportunity).where(Opportunity.status.in_(("proposed", "researching", "approved")))
    ideas_stmt = ideas_stmt.where(Opportunity.group_id == grp.id) if grp is not None else \
        ideas_stmt.where(Opportunity.group_id.is_(None))
    ideas = list(session.scalars(ideas_stmt.order_by(Opportunity.updated_at.desc()).limit(5)))
    resp = _page(request, "p4_today.html", {
        "owned": owned, "channel": ch, "recs": recs[:3], "uploads": uploads, "statuses": statuses,
        "stale": [s for s in statuses if s.fresh_key in ("stale", "never")],
        "failed": [s for s in statuses if s.item.last_error], "families": fams, "ideas": ideas,
        "alerts": A.list_alerts(session, grp, unread_only=True, owned_channel_id=ch.id if ch else None, limit=6),
        "auto": WS.load_settings(session), "last_run": (WS.recent_runs(session, 1) or [None])[0],
        "now": now, "q": _q(grp)}, session)
    if ch is not None:
        _remember_channel(resp, grp, ch)
    return resp


# ----------------------------------------------------------------------------- Watchlist
@router.get("/watchlist", response_class=HTMLResponse)
def watchlist_page(request: Request, session: Session = Depends(get_session)):
    from .services.watch_scheduler import budget_left
    settings = get_settings()
    grp = _scope(request, session)
    owned, ch = _owned_choice(request, session, grp)
    now = utcnow()
    sts = W.statuses(session, grp, settings, now)
    s_left, o_left = budget_left(session, settings, now)
    from .api import group_scope as GS
    from .services import niche_radar as NR
    allowed = GS.channel_ids(session, grp) if grp is not None else None
    return _page(request, "p4_watchlist.html", {
        "statuses": sts, "kinds": W.KIND_LABELS, "schedules": ("manual", "daily", "weekly"),
        "owned": owned, "channel": ch, "auto": WS.load_settings(session), "runs": WS.recent_runs(session, 8),
        "running": WS.running_job(session), "search_left": s_left, "other_left": o_left,
        "used_today": WS.watch_units_today(session, now), "has_key": bool(settings.youtube_api_key),
        "niches": [c for c in NR.load_categories(session) if c.enabled],
        "competitors": [c for c in session.query(Channel).filter(Channel.is_owned.is_(False))
                        .order_by(Channel.title).limit(400) if allowed is None or c.id in allowed],
        "q": _q(grp)}, session)


@router.post("/ui/watch")
def ui_watch_add(request: Request, kind: str = Form(...), value: str = Form(""), schedule: str = Form("manual"),
                 niche: str = Form(""), note: str = Form(""), channel_pick: str = Form(""),
                 session: Session = Depends(get_session)):
    grp = _scope(request, session)
    owned, ch = _owned_choice(request, session, grp)
    try:
        it = W.add_item(session, kind=kind, value=(channel_pick or value) if kind == "channel" else value,
                        group=grp, owned_channel=ch, schedule=schedule, niche=niche or None, note=note,
                        create_search=not _tester(request))   # a test copy never adds saved searches
        session.commit()
        msg = f"Watching {W.KIND_LABELS[it.kind].lower()} \u201c{it.label}\u201d. Nothing was collected; press Run when you want it."
    except Exception as exc:
        session.rollback()
        msg = f"Not added: {exc}"
    return _back("/watchlist" + _q(grp), msg)


@router.post("/ui/watch/{item_id}/{action}")
def ui_watch_change(request: Request, item_id: int, action: str, schedule: str = Form("manual"),
                    session: Session = Depends(get_session)):
    grp = _scope(request, session)
    try:
        it = W.get_item(session, item_id, grp)
        if action == "pause":
            W.set_paused(it, True)
            msg = f"Paused \u201c{it.label}\u201d."
        elif action == "resume":
            W.set_paused(it, False)
            msg = f"Resumed \u201c{it.label}\u201d."
        elif action == "schedule":
            W.set_schedule(it, schedule)
            msg = f"\u201c{it.label}\u201d: schedule {schedule}. Scheduled watching runs only when it is switched on."
        elif action == "delete":
            label = it.label
            W.remove(session, it)
            msg = f"Stopped watching \u201c{label}\u201d. Its saved search and stored results are kept."
        else:
            raise W.WatchError("Unknown action.")
        session.commit()
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back("/watchlist" + _q(grp), msg)


@router.post("/ui/watch-run")
async def ui_watch_run(request: Request, session: Session = Depends(get_session)):
    """Run the ticked items now, within the allowance typed for this press. Owner only (closed to testers)."""
    grp = _scope(request, session)
    f = await request.form()
    ids = [int(x) for x in f.getlist("item") if str(x).isdigit()]
    try:
        allowance = int(str(f.get("allowance") or "0").strip() or 0)
    except ValueError:
        allowance = 0
    if not ids:
        return _back("/watchlist" + _q(grp), "Tick the items to run first.")
    if f.get("confirm") != "yes":
        return _back("/watchlist" + _q(grp), "Tick the box that confirms quota may be used, then press Run again.")
    settings = get_settings()
    try:
        client = build_client() if settings.youtube_api_key else None
    except Exception:
        client = None
    res = WS.run_watches(session, client, settings, item_ids=ids, group=grp, allowance_units=allowance)
    return _back("/watchlist" + _q(grp), f"Run {res.status}: {res.summary}")


@router.post("/ui/watch-stop")
def ui_watch_stop(request: Request, session: Session = Depends(get_session)):
    grp = _scope(request, session)
    WS.request_cancel(session)
    return _back("/watchlist" + _q(grp), "Stop requested: the run ends after the item in progress.")


@router.post("/ui/watch-automation")
def ui_watch_automation(request: Request, enabled: str = Form(""), daily_units: str = Form("0"),
                        session: Session = Depends(get_session)):
    grp = _scope(request, session)
    try:
        units = int((daily_units or "0").strip() or 0)
        a = WS.save_settings(session, enabled=enabled == "on", daily_units=units, settings=get_settings())
        session.commit()
        msg = (f"Scheduled watching is on, up to {a.daily_units} quota units a day. It runs only when `cli watch-run` "
               "is started (for example by a Windows task you add yourself); none was registered."
               if a.enabled else "Scheduled watching is off. Nothing runs on its own.")
    except Exception as exc:
        session.rollback()
        msg = f"Not changed: {exc}"
    return _back("/watchlist" + _q(grp), msg)


# ----------------------------------------------------------------------------- Competitor uploads
@router.get("/watchlist/uploads", response_class=HTMLResponse)
def uploads_page(request: Request, window: str = UM.DEFAULT_WINDOW, session: Session = Depends(get_session)):
    grp = _scope(request, session)
    window = window if window in UM.WINDOWS else UM.DEFAULT_WINDOW
    rows = UM.followed_uploads(session, grp, window)
    return _page(request, "p4_uploads.html", {
        "rows": rows, "window": window, "windows": UM.WINDOWS, "followed": W.followed_channel_ids(session, grp),
        "last_collected": UM.last_collected(session, grp), "q": _q(grp)}, session)


@router.post("/ui/watch-uploads/seen")
def ui_uploads_seen(request: Request, window: str = Form(UM.DEFAULT_WINDOW), session: Session = Depends(get_session)):
    grp = _scope(request, session)
    n = UM.mark_seen(session, grp)
    session.commit()
    return _back("/watchlist/uploads" + _q(grp, window=window), f"Marked {n} followed channel(s) as seen.")


# ----------------------------------------------------------------------------- Daily ideas
@router.get("/daily-ideas", response_class=HTMLResponse)
def daily_ideas_page(request: Request, session: Session = Depends(get_session)):
    from .services import daily_ideas as DI
    settings = get_settings()
    grp = _scope(request, session)
    tester = _tester(request)
    owned, ch = _owned_choice(request, session, grp)
    prof = _profile(session, grp, ch, tester)
    recs = DI.todays(session, settings, group=grp, owned=ch, profile=prof)
    session.commit()
    seeds = DI.seeds_for(session, grp, ch, prof)
    resp = _page(request, "p4_daily_ideas.html", {
        "recs": recs, "owned": owned, "channel": ch, "profile": prof, "profile_set": CP.is_set(prof),
        "seeds": seeds, "day": DI.local_day(settings, utcnow()), "q": _q(grp), "tester": tester}, session)
    if ch is not None:
        _remember_channel(resp, grp, ch)
    return resp


@router.post("/ui/daily-ideas/refresh")
def ui_daily_refresh(request: Request, session: Session = Depends(get_session)):
    from .services import daily_ideas as DI
    grp = _scope(request, session)
    owned, ch = _owned_choice(request, session, grp)
    recs = DI.todays(session, get_settings(), group=grp, owned=ch,
                     profile=_profile(session, grp, ch, _tester(request)), regenerate=True)
    session.commit()
    msg = (f"{len(recs)} new recommendation(s). The ones replaced won't come back for {DI.REPEAT_DAYS} days."
           if recs else "No new recommendation passed the evidence checks. Watch more keywords or run a saved search.")
    return _back("/daily-ideas" + _q(grp, channel=ch.id if ch else None), msg)


@router.post("/ui/daily-ideas/{pick_id}/{action}")
def ui_daily_action(request: Request, pick_id: int, action: str, session: Session = Depends(get_session)):
    from .services import daily_ideas as DI
    grp = _scope(request, session)
    owned, ch = _owned_choice(request, session, grp)
    back = "/daily-ideas" + _q(grp, channel=ch.id if ch else None)
    try:
        p = DI.get_pick(session, pick_id, grp)
        if action == "save":
            o = DI.save_as_idea(session, p, grp)
            session.commit()
            return _back(f"/opportunities/{o.id}", "Saved as a video idea with its reference videos as evidence.")
        if action == "dismiss":
            DI.dismiss(session, p)
            session.commit()
            return _back(back, f"Dismissed \u201c{p.topic}\u201d. It won't be recommended again.")
        raise W.WatchError("Unknown action.")
    except Exception as exc:
        session.rollback()
        return _back(back, f"Not done: {exc}")


# ----------------------------------------------------------------------------- Alerts
@router.get("/alerts", response_class=HTMLResponse)
def alerts_page(request: Request, category: str = "", show: str = "", session: Session = Depends(get_session)):
    settings = get_settings()
    grp = _scope(request, session)
    owned, ch = _owned_choice(request, session, grp)
    if not _tester(request):
        A.refresh_alerts(session, settings)
        session.commit()
    category = category if category in A.CATEGORIES else ""
    rows = A.list_alerts(session, grp, category=category, unread_only=show == "unread",
                         include_dismissed=show == "dismissed", owned_channel_id=ch.id if ch else None)
    if show == "dismissed":
        rows = [r for r in rows if r.alert.dismissed_at is not None]
    return _page(request, "p4_alerts.html", {
        "rows": rows, "categories": A.CATEGORIES, "category": category, "show": show,
        "prefs": A.load_prefs(session, grp), "unread": A.unread_count(session, grp), "q": _q(grp),
        "owned": owned, "channel": ch}, session)


@router.post("/ui/alerts/{action}")
async def ui_alerts_action(request: Request, action: str, session: Session = Depends(get_session)):
    grp = _scope(request, session)
    f = await request.form()
    ids = [int(x) for x in f.getlist("alert") if str(x).isdigit()]
    back = "/alerts" + _q(grp, category=str(f.get("category") or ""), show=str(f.get("show") or ""))
    if action == "mark-read":
        n = A.mark_read(session, ids, grp)
        msg = f"Marked {n} alert(s) as read."
    elif action == "read-all":
        n = A.mark_all_read(session, grp)
        msg = f"Marked {n} alert(s) as read."
    elif action == "dismiss":
        n = A.dismiss(session, ids, grp)
        msg = f"Dismissed {n} alert(s)."
    elif action == "prefs":
        A.save_prefs(session, grp, {k for k in A.CATEGORIES if f.get(f"cat_{k}") == "on"})
        msg = "Alert preferences saved for this research group. Switched-off kinds add no new alerts."
    else:
        return _back(back, "Unknown action.")
    session.commit()
    return _back(back, msg)


# ----------------------------------------------------------------------------- Keyword families
@router.get("/keyword-families", response_class=HTMLResponse)
def keyword_families_page(request: Request, q: str = "", session: Session = Depends(get_session)):
    from .services import keyword_families as KF
    grp = _scope(request, session)
    q = " ".join((q or "").split())[:200]
    seed_fams, notes, error = [], [], None
    if q:
        try:
            seed_fams, notes = KF.families_for_seed(session, q, grp)
        except ValueError as exc:
            error = str(exc)
    group_fams = KF.group_topic_families(session, grp) if grp is not None else []
    return _page(request, "p4_keyword_families.html", {
        "q": q, "seed_fams": seed_fams, "notes": notes, "error": error, "group_fams": group_fams,
        "sub_niches": KF.related_sub_niches(group_fams), "qs": _q(grp)}, session)


@router.post("/ui/keyword-families/confirm")
async def ui_family_confirm(request: Request, session: Session = Depends(get_session)):
    from .services import keyword_families as KF
    grp = _scope(request, session)
    f = await request.form()
    phrases = [str(x) for x in f.getlist("phrase")]
    gen = {str(x) for x in f.getlist("generated")}
    back = "/keyword-families" + _q(grp, q=str(f.get("q") or ""))
    try:
        kl = KF.confirm_family(session, grp, str(f.get("name") or ""), phrases, gen & set(phrases))
        session.commit()
        return _back(back, f"Saved {len(phrases)} phrase(s) to keyword list \u201c{kl.name}\u201d.")
    except Exception as exc:
        session.rollback()
        return _back(back, f"Not saved: {exc}")


# ----------------------------------------------------------------------------- Content gaps
@router.get("/content-gaps", response_class=HTMLResponse)
def content_gaps_page(request: Request, session: Session = Depends(get_session)):
    from .services import content_gaps as CG
    grp = _scope(request, session)
    owned, ch = _owned_choice(request, session, grp)
    rep = CG.report(session, grp, owned_channel=ch,
                    fmt=_profile(session, grp, ch, _tester(request)).get("format") or "faceless") if grp else None
    return _page(request, "p4_content_gaps.html", {"rep": rep, "owned": owned, "channel": ch, "q": _q(grp)}, session)


# ----------------------------------------------------------------------------- Export
@router.get("/export", response_class=HTMLResponse)
def export_page(request: Request, session: Session = Depends(get_session)):
    from .services import research_export as RE
    grp = _scope(request, session)
    counts = {k: len(RE.BUILDERS[k](session, grp)) for k in RE.KINDS}
    return _page(request, "p4_export.html", {"kinds": RE.KINDS, "counts": counts, "q": _q(grp)}, session)


@router.get("/export/download")
def export_download(request: Request, kind: str = "all", fmt: str = "json", session: Session = Depends(get_session)):
    from .services import research_export as RE
    grp = _scope(request, session)
    fmt = fmt if fmt in RE.FORMATS else "json"
    kinds = list(RE.KINDS) if kind == "all" else [kind]
    if kind != "all" and kind not in RE.KINDS:
        return _back("/export" + _q(grp), "Unknown export.")
    doc = RE.bundle(session, grp, kinds)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    base = f"yt-research-{grp.slug if grp else 'no-group'}-{kind}-{stamp}"
    if fmt == "csv":
        if kind == "all":
            return _back("/export" + _q(grp), "CSV is one table at a time: pick one kind, or use JSON for all.")
        return Response(RE.to_csv(doc["data"][kind]), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{base}.csv"'})
    return Response(json.dumps(doc, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{base}.json"'})


@router.get("/export/report", response_class=HTMLResponse)
def export_report(request: Request, session: Session = Depends(get_session)):
    from .services import research_export as RE
    grp = _scope(request, session)
    doc = RE.bundle(session, grp, list(RE.KINDS))
    return _page(request, "p4_export_report.html", {"doc": doc, "kinds": RE.KINDS, "q": _q(grp)}, session)
