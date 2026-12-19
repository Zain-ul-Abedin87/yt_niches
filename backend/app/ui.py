"""Server-rendered dashboard pages and form handlers (everything under /ui posts back here).

Rules carried into every page:
- Raw API values only, each with the time it was collected. No derived figures
  (see analyzers/performance.py for the one gated exception).
- Lists are ordered by our own record dates or by title, never by a YouTube figure,
  except the Phase 1 channel table (POLICY_COMPLIANCE.md row 8, unresolved).
- Alerts are in-app only. Nothing claims an alert was "sent".
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .analyzers.performance import channel_video_performance, derived_approved, public_dict
from .api.routes import get_session
from .config import get_settings
from .models import (
    AppSetting, CLASSIFICATIONS, NOTE_KINDS, Alert, Channel, ChannelLabel, DiscoveryHit, DiscoveryQuery, Niche,
    QuotaUsage, Report, ResearchJob, ResearchNote, ResearchTopic, Video, VideoSnapshot, utcnow,
)
from .services.discovery import (
    SCHEDULES, InvalidQuery, add_query, check_featured_channels, evidence_statement, featured_by, featured_rows,
    EMERGING_SORTS, hits_for_query, latest_featured_check, list_emerging, niche_names, run_discovery, search_stored_videos,
)
from .services.charts import channel_charts
from .services import formats as FMT
from .services import groups as G
from .services import niche_radar as NR
from .services import tester_access as TA
from .services import saved_filters
from .services.setup_status import next_step, setup_steps
from .services.suggestions import (
    SEARCH_DEFAULTS, all_suggestions, hidden_ids, set_hidden, approve as approve_suggestions, meta as suggestion_meta,
)
from .services.upload_calendar import MONTH_CHOICES, offset_label, upload_calendar
from .services.markets import (
    MARKET_GROUPS, add_market_queries, compare_markets, compare_queries, describe_query, market_name,
    market_search_texts, search_cost,
)
from .services.reports import REPORT_TYPES, build_report
from .services.research import (
    PROFILE_FIELDS, RELATIONSHIP_TYPES, add_note, add_relationship, classify_channel, create_topic,
    get_profile, is_web_url, notes_for, relationships_for, remove_relationship, review_channel, upsert_profile,
)
from .services.observations import tracking_quota_estimate, video_observations
from .services.compare import CompareError, comparable_channels, compare_channels, parse_ids
from .services.topics import (
    TopicError, add_topic_search, gaps_overview, pin_evidence, pinned_items, remove_topic_search, topic_coverage,
    unpin_evidence,
)
from .services.video_search import DURATION_LABELS, ORDER_LABELS, latest_run_results, live_search, recent_searches
from .services.runtime import build_client, build_quota
from .services.collection import JobAlreadyRunning
from .services.audience import (
    AudienceQuestionsOff, questions_by_group, channel_video_ids, comment_link, fetch_audience_questions, questions_for_videos,
    topic_video_ids,
)

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.tests["weburl"] = is_web_url  # {% if url is weburl %}: only http(s) becomes a link

# The 15 main sections, in this order (owner's spec, 17 Dec), now under four short headings so the menu reads as
# steps. The two entry points a new creator needs first sit above them; "More tools" keeps every other page
# reachable, and the owner's admin pages fold away under "Owner admin" (NAV_FOLDED).
NAV_GROUPS = [
    ("Start research", [("/profile", "Creator profile"), ("/research", "Research from one input"),
                        ("/niches", "Explore Niches")]),
    ("Your channels", [("/today", "Today"), ("/", "Overview"), ("/my-channels", "My Channels"),
                       ("/competitors", "Competitors")]),
    ("Find", [("/emerging", "Discover Channels"), ("/videos", "Video Research"),
              ("/keywords", "Keyword Research"), ("/topics", "Topic Research"),
              ("/audience", "Audience Research")]),
    ("Monitor", [("/watchlist", "Watchlist"), ("/alerts", "Alerts")]),
    ("Plan videos", [("/daily-ideas", "Daily Ideas"), ("/topics/gaps", "Content Opportunities"),
                     ("/assistant", "AI Research Assistant"), ("/opportunities", "Video Ideas"),
                     ("/saved", "Saved Research"), ("/reports", "Reports")]),
    ("Run", [("/automation", "Automation"), ("/settings", "Settings")]),
    ("More tools", [("/start", "Start here"), ("/watchlist/uploads", "Competitor Uploads"),
                    ("/content-gaps", "Content Gaps"), ("/export", "Export"),
                    ("/coach", "Algorithm Coach"), ("/suggestions", "Suggestions"), ("/compare", "Compare channels"),
                    ("/keyword-lists", "Keyword Lists"), ("/keyword-families", "Keyword Families"), ("/trends", "Trends"),
                    ("/creative", "Creative References"), ("/research-workflow", "Research workflow"),
                    ("/briefs", "Saved Briefs")]),
    ("Owner admin", [("/groups", "Research groups"), ("/quota", "API Quota"), ("/ai-admin", "AI settings")]),
]
MAIN_GROUPS = ("Your channels", "Find", "Monitor", "Plan videos", "Run")
NAV_FOLDED = ("More tools", "Owner admin")
# Page help written for testers where the owner's text talks about setup they can't do.
TESTER_HELP = {
    "/assistant": "Pick a research group and a topic to get a creator brief: audience, evidence, angles, titles, "
                  "hooks and thumbnail ideas. In your test copy it is written by fixed templates, not AI, and costs "
                  "nothing.",
}
# Pages a tester's copy refuses (tester_access.CLOSED_PREFIXES): left out of a tester's sidebar.
TESTER_HIDDEN = {"/automation", "/settings", "/groups", "/quota", "/ai-admin"}


def _nav_groups_for(tester: bool):
    if not tester:
        return NAV_GROUPS
    out = [(g, [(h, t) for h, t in items if h not in TESTER_HIDDEN]) for g, items in NAV_GROUPS]
    return [(g, items) for g, items in out if items]
MAIN_SECTIONS = [label for g, items in NAV_GROUPS if g in MAIN_GROUPS for _, label in items]
NAV_ICONS = {
    "/": "home", "/my-channels": "user", "/competitors": "target", "/videos": "globe", "/emerging": "sprout",
    "/topics": "hash", "/topics/gaps": "bulb", "/audience": "message", "/reports": "file", "/briefs": "file", "/opportunities": "bulb", "/keyword-evidence": "list", "/keyword-lists": "list", "/research-workflow": "search", "/start": "flag",
    "/suggestions": "sparkle", "/profile": "user", "/coach": "bulb", "/groups": "layers", "/compare": "columns", "/keywords": "list", "/trends": "clock",
    "/saved": "bookmark", "/creative": "palette", "/automation": "play", "/quota": "gauge", "/settings": "settings",
    "/assistant": "sparkle", "/ai-admin": "sparkle", "/research": "search", "/niches": "layers",
    "/today": "flag", "/watchlist": "target", "/watchlist/uploads": "video", "/alerts": "bell",
    "/daily-ideas": "sparkle", "/content-gaps": "bulb", "/keyword-families": "list", "/export": "file",
}
# Changes when the stylesheet or script changes, so browsers fetch the new files.
def _asset_version() -> str:
    """Changes whenever app.css or app.js changes, so browsers never keep an old copy."""
    import hashlib
    h = hashlib.sha256()
    for name in ("app.css", "app.js"):
        h.update((Path(__file__).parent / "static" / name).read_bytes())
    return h.hexdigest()[:10]


ASSET_VERSION = _asset_version()
NAV = [item for _, items in NAV_GROUPS for item in items]
# One plain line at the top of each page: what it shows and what to do there.
PAGE_HELP = {
    "/today": "What changed in your research and what to do next, for the research group and channel you picked: "
              "today's recommendations, new competitor uploads, unread alerts, stale research and saved ideas. "
              "Opening this page never uses YouTube quota or AI credits.",
    "/watchlist": "The niches, competitors, keywords and topics you keep an eye on. Nothing is collected when you add "
                  "or open them. Run uses quota only for the items you tick, within the allowance you type; scheduled "
                  "watching is off until you switch it on with a daily allowance.",
    "/watchlist/uploads": "Stored public uploads of the channels you follow, by when they were published. Collection "
                          "is scheduled or pressed, never real time: a new video shows up after the next collection.",
    "/alerts": "In-app notices only (nothing is e-mailed or texted). Each one appears once; mark it read, dismiss it, "
               "or switch a kind off for this research group.",
    "/daily-ideas": "A few video recommendations a day from your stored research, written by rules (no AI, no cost). "
                    "Ideas you saved, dismissed or saw in the last two weeks don't come back.",
    "/content-gaps": "Topics other channels in this group use that your stored uploads don't, what you saved but "
                     "haven't made, and series you could continue. A gap is a research lead, not proven demand.",
    "/keyword-families": "Phrases grouped into families: observed in stored titles, or generated by a rule (marked). "
                         "No search volume, competition or CPC exists here. Tick a family to save it as a keyword list.",
    "/export": "Download your own research and creative work as CSV or JSON, or print a report. YouTube titles and "
               "statistics are left out (30-day rule); reference videos are listed by id and link.",
    "/niches": "Browse niches without typing anything. Each card shows only what your saved searches already stored: "
               "real channel and video examples, languages and the last research date. A niche with nothing stored "
               "says so and lets you save a search for it. Add, edit, turn off or reorder categories as you like.",
    "/research/ideas": "Ideas built from your research input, each with its evidence: stored reference videos and channels, viewer questions word for word, a possible gap, an angle, an outline and what still needs checking. Facts are kept apart from suggestions: title starting points, a hook, a thumbnail concept and a production approach are written by fixed rules for your format (faceless by default). Claude Sonnet can write fuller titles, hooks, structure and production for the first three ideas, only when you press its button (the most it can cost is shown first); its text is marked as AI suggestions. Save any idea with its evidence.",
    "/research/videos": "Stored videos that match your research input, inside a time window you pick (the last hour to 30 days, or your own dates). Raw public counts with the time they were collected; no viral labels, no views-per-day, no predictions.",
    "/research": "Type one thing: your channel link, a reference channel, a video link or title, a keyword or a niche. The app matches it against everything stored, keeps your research groups apart, and shows channels, videos, phrases and content opportunities. It reads stored data only; a live lookup shows its quota cost and runs only when you press it.",
    "/start": "Your setup checklist. Do the first step that isn't done yet; the rest of the app fills up after that.",
    "/suggestions": "Competitor channels and searches picked for your survival, airgun, crossbow and firearms "
                    "niches. Nothing is added until you press Add.",
    "/my-channels": "Your own YouTube channels. Add them here so the tool can track them next to your competitors.",
    "/competitors": "Channels you chose to watch. The daily run saves their public numbers so you can see "
                    "changes over time.",
    "/compare": "Pick 2 to 5 channels to see their latest public numbers side by side.",
    "/topics/gaps": "Topics your searches cover and which of your own channels have a stored video on them. "
                    "Coverage counts your own records only; no demand or opportunity score.",
    "/search": "Search what is already stored: channels, topics, saved searches and videos. Nothing is fetched "
               "from YouTube.",
    "/emerging": "New channels that your saved searches found. Open one and decide: track it or ignore it.",
    "/videos": "Search YouTube for videos on any topic and see which channels show up.",
    "/topics": "Group searches under one video idea to see which videos and channels already cover it.",
    "/keywords": "Searches you saved. Each one is run on YouTube and the channels it finds are kept. "
                 "YouTube gives no search volume, so none is shown.",
    "/trends": "Recent videos from the channels you track, newest first.",
    "/saved": "Notes and research you saved for later.",
    "/briefs": "Research briefs Claude saved for you: the report, seven title ideas and the evidence each one "
               "rests on. Mark each one reviewed, used or rejected.",
    "/opportunities": "Video opportunities you or Claude proposed: the audience problem, the evidence behind it, "
                      "what competitors and your channels already cover, and the idea. Approve or reject each one.",
    "/research-workflow": "Research any phrase or niche without an owned channel: what your searches found "
                          "automatically, what you recorded by hand, what's missing and what to do next.",
    "/keyword-lists": "Your saved keyword lists: seed, related, long-tail and question phrases with your own "
                      "cluster and intent labels. A phrase in a list is an idea to check, not proven demand.",
    "/keyword-evidence": "What a named source showed for a phrase, typed by you: Google Trends, Keyword Planner, "
                         "your Studio, a third-party tool. Each source type stays separate. The app computes nothing.",
    "/groups": "Research groups keep niches apart. Your survival channels and FuturesTech never share "
               "competitors, gaps or reports. Link a channel to a group here.",
    "/audience": "Questions viewers asked in comments on videos you collected, kept apart by research group, "
                 "channel and video. No names, no counts.",
    "/creative": "Channels you keep for ideas on style, thumbnails or editing, not as competitors.",
    "/reports": "Written summaries the tool makes from stored data. Reports older than 30 days are deleted.",
    "/automation": "The daily run: what it does, when it last ran, and a button to run it now.",
    "/coach": "What YouTube itself says about how videos are found, next to what your own stored uploads show. "
              "Facts link to the official page; observations are counts; hypotheses and recommendations are labelled "
              "and promise nothing.",
    "/profile": "Tell the app about your channel: niche, format, audience, language, goals and who you compare "
                "yourself with. Kept separately for each research group and used to shape ideas.",
    "/quota": "How much of your daily YouTube API allowance has been used.",
    "/settings": "The current settings, read from your .env file.",
    "/assistant": "Pick a research group and a topic to get a creator brief: audience, evidence, angles, seven "
                  "original titles, hooks and thumbnail ideas. It uses Claude only when you have turned it on in "
                  ".env; otherwise fixed templates make the brief, and the page says so.",
    "/ai-admin": "Owner only. Which Claude model each kind of task uses, how hard it thinks, token limits, "
                 "budgets (only lower than .env) and AI use by model and task. Opus stays off until you approve it.",
    "/channels/": "One channel: its public numbers over time, its videos, and your notes on it.",
    "/": "A quick look at alerts, your channels and recent runs.",
}


def active_href(path: str) -> str:
    """The one menu link for this page: exact match, else the longest menu path it sits under."""
    hrefs = [h for h, _ in NAV]
    if path in hrefs:
        return path
    under = [h for h in hrefs if h != "/" and path.startswith(h + "/")]
    return max(under, key=len, default="")


def page_help(path: str) -> str:
    if path in PAGE_HELP:
        return PAGE_HELP[path]
    best = max((k for k in PAGE_HELP if k != "/" and path.startswith(k)), key=len, default="")
    return PAGE_HELP.get(best, "")


LABELS = {c: c.replace("_", " ").capitalize() for c in CLASSIFICATIONS}
G_METHODS = ("search", "featured", "suggestion", "manual", "legacy")
G_LABELS = ("newly_discovered", "pending_review", "small_channel", "established_channel", "potential_emerging",
            "not_relevant", "likely_off_topic")


def _report_group(r) -> str | None:
    import json as _json
    try:
        return _json.loads(r.params_json or "{}").get("group")
    except ValueError:
        return None
COMPETITOR_GROUPS = ("direct_competitor", "niche_competitor", "emerging_competitor")
REFERENCE_GROUPS = ("creative_reference", "thumbnail_reference", "inspiration")


# ---- helpers -----------------------------------------------------------------
_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def render_markdown(md: str) -> Markup:
    """Tiny, safe renderer for our own report bodies: escape first, then headings, lists, links, bold, tables."""
    out, in_list, in_table = [], False, False
    for raw in md.splitlines():
        line = html.escape(raw, quote=False)
        line = _LINK.sub(lambda m: f'<a href="{html.escape(html.unescape(m.group(2)))}" rel="noopener">{m.group(1)}</a>', line)
        line = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", line)
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(set(c) <= {"-"} for c in cells):
                continue
            if not in_table:
                out.append("<table>")
                in_table = True
            out.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>")
            in_table = False
        stripped = line.lstrip()
        if stripped.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{stripped[2:]}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        m = re.match(r"^(#{1,3}) (.*)", line)
        if m:
            lvl = len(m.group(1)) + 1
            out.append(f"<h{lvl}>{m.group(2)}</h{lvl}>")
        elif line.strip():
            out.append(f"<p>{line}</p>")
    if in_list:
        out.append("</ul>")
    if in_table:
        out.append("</table>")
    return Markup("\n".join(out))


def _local_path(path: str | None, default: str = "/") -> str:
    """Only same-site paths: "/x" yes; "https://…", "//host", "/\\host", "javascript:" no."""
    p = (path or "").strip()
    if not p.startswith("/") or p.startswith(("//", "/\\")) or any(c in p for c in "\r\n"):
        return default
    return p


def _opt_int(value: str | None, label: str) -> int | None:
    """Blank -> None; a whole number -> int; anything else -> a plain-language error."""
    v = (value or "").strip()
    if not v:
        return None
    try:
        return int(v)
    except ValueError:
        raise ValueError(f"{label} must be a whole number (got {v[:40]!r})") from None


def _back(path: str, msg: str | None = None) -> RedirectResponse:
    path = _local_path(path)
    sep = "&" if "?" in path else "?"
    return RedirectResponse(f"{path}{sep}msg={quote(msg[:300])}" if msg else path, status_code=303)


GROUP_COOKIE = "yti_group"


def _scope(request: Request, session: Session):
    """The research group this page shows: ?group= wins, then the saved choice, else all research."""
    raw = request.query_params.get("group")
    if raw is None:
        raw = request.cookies.get(GROUP_COOKIE, "")
    try:
        return G.resolve_scope(session, raw or None)
    except G.GroupError:
        return None


def _page(request: Request, template: str, ctx: dict, session: Session) -> HTMLResponse:
    unread = session.scalars(select(Alert).where(Alert.read_at.is_(None)).order_by(Alert.created_at.desc())).first()
    G.ensure_default_groups(session)
    cur = ctx.get("current_group", _scope(request, session))
    base = {"groups": G.list_groups(session), "current_group": cur,
            "group_slug": cur.slug if cur is not None else G.SCOPE_ALL, "nav": NAV, "nav_groups": _nav_groups_for(getattr(request.state, "tester", False)), "nav_folded": NAV_FOLDED,
            "nav_icons": NAV_ICONS, "active_href": active_href(request.url.path), "asset_v": ASSET_VERSION,
            "review_count": _review_count(session, cur),
            "help": TESTER_HELP.get(request.url.path) if getattr(request.state, "tester", False)
                    and request.url.path in TESTER_HELP else page_help(request.url.path), "path": request.url.path, "msg": request.query_params.get("msg"),
            "labels": LABELS, "has_key": bool(get_settings().youtube_api_key), "has_unread": unread is not None,
            "tester": getattr(request.state, "tester", False),
            "db_path": None if getattr(request.state, "tester", False) else _db_path(session),
            "page_help_all": PAGE_HELP, "here": _here(request),
            "datebar": _datebar(request), "format_pref": FMT.preference(session),
            "format_pref_labels": FMT.PREFERENCE_LABELS,
            "tester_can_save": bool(getattr(request.state, "tester", False) and get_settings().tester_can_save),
            "tester_post_patterns": (TA.client_patterns(get_settings())
                                     if getattr(request.state, "tester", False) else None)}
    resp = templates.TemplateResponse(request, template, base | ctx)
    # A page opened with ?group= shows that group in the selector, so keep it as the saved choice too.
    # Otherwise the page's own links (which carry no ?group=) fell back to the old choice: the Firearms
    # overview showed its channels and its Channels link then showed none.
    raw = request.query_params.get("group")
    if raw is not None and request.method == "GET":
        try:
            g = G.resolve_scope(session, raw or None)
        except G.GroupError:
            g = False
        slug = (g.slug if g else G.SCOPE_ALL) if g is not False else None
        if slug is not None and request.cookies.get(GROUP_COOKIE, "") != slug:
            resp.set_cookie(GROUP_COOKIE, slug, max_age=365 * 86400, samesite="lax", httponly=True)
    return resp


def _review_count(session: Session, grp) -> int:
    """How many channels found by searches wait for review (in the selected group, if one is picked)."""
    stmt = select(func.count(Channel.id)).where(Channel.tracking_status == "discovered")
    if grp is not None:
        stmt = stmt.where(G.research_member(grp))
    return session.scalar(stmt) or 0


def _db_path(session: Session) -> str:
    """The database file this page reads, so a wrong .env path shows on every page."""
    try:
        name = session.get_bind().url.database
    except Exception:
        return "?"
    if not name or name == ":memory:":
        return "in-memory database"
    from pathlib import Path
    return str(Path(name).resolve())


def _latest_snapshot(ch: Channel):
    return ch.snapshots[-1] if ch.snapshots else None


def _date(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _opt(v: str) -> str | None:
    v = (v or "").strip()
    return v or None


# ---- date range (top bar) -------------------------------------------------------
# Pages that show dated rows get a From/To filter in the top bar. GET params ?from=YYYY-MM-DD&to=YYYY-MM-DD,
# applied by the server to the one date column named here, and kept when the research group changes.
DATED_PAGES = {
    "/emerging": "First found", "/videos": "Published", "/trends": "Published", "/saved": "Saved",
    "/reports": "Created", "/automation": "Job started", "/quota": "Quota day",
}
DATE_PRESETS = (7, 30)


def _date_range(request: Request) -> dict:
    """The From/To dates typed in the top bar (UTC calendar days, both ends included).
    A bad date is reported and ignored, never guessed; From after To swaps nothing and is reported."""
    raw_from = (request.query_params.get("from") or "").strip()[:10]
    raw_to = (request.query_params.get("to") or "").strip()[:10]
    start, end, error = _date(raw_from), _date(raw_to), None
    if raw_from and start is None or raw_to and end is None:
        error = "Dates must look like 2026-12-01. The bad one was ignored."
    if start and end and start > end:
        error, start, end = "The From date is after the To date, so no date filter was applied.", None, None
    return {"from": start, "to": end, "error": error, "raw_from": raw_from, "raw_to": raw_to,
            "active": bool(start or end)}


def _in_range(column, rng: dict, is_date: bool = False):
    """SQL conditions for one date or datetime column (UTC); empty list when no range is set."""
    from datetime import datetime, timezone
    conds = []
    if rng.get("from"):
        conds.append(column >= (rng["from"] if is_date else
                                datetime.combine(rng["from"], datetime.min.time(), tzinfo=timezone.utc)))
    if rng.get("to"):
        conds.append(column <= rng["to"] if is_date else
                     column < datetime.combine(rng["to"] + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc))
    return conds


def _dt_in_range(value, rng: dict) -> bool:
    """Python check of one stored datetime against the range (None never matches a set range)."""
    if not rng.get("active"):
        return True
    if value is None:
        return False
    d = value.date()
    return (not rng.get("from") or d >= rng["from"]) and (not rng.get("to") or d <= rng["to"])


def _here(request: Request) -> str:
    """This page's address without group/msg/page, so switching group keeps the other filters."""
    keep = [(k, v) for k, v in request.query_params.multi_items() if k not in ("group", "msg", "page")]
    return request.url.path + ("?" + urlencode(keep) if keep else "")


def _datebar(request: Request) -> dict | None:
    path = request.url.path
    if path not in DATED_PAGES:
        return None
    rng = _date_range(request)
    today = utcnow().date()
    hidden = [(k, v) for k, v in request.query_params.multi_items() if k not in ("from", "to", "msg", "page")]
    base = [(k, v) for k, v in hidden if k != "group"]
    presets = [(n, path + "?" + urlencode(base + [("from", (today - timedelta(days=n - 1)).isoformat()),
                                                  ("to", today.isoformat())])) for n in DATE_PRESETS]
    clear = path + ("?" + urlencode(base) if base else "")
    return rng | {"label": DATED_PAGES[path], "hidden": hidden, "presets": presets, "clear": clear}


router = APIRouter()


# ---- pages ---------------------------------------------------------------------
@router.get("/", response_class=HTMLResponse)
def overview(request: Request, session: Session = Depends(get_session)):
    q = build_quota()
    grp = _scope(request, session)
    owned = G.owned_channels(session, grp)
    # Competitors: one section per research group, never added together.
    comp_sections = []
    for heading, g in G.scope_sections(session, grp, include_unassigned=False):
        comps = G.competitor_channels(session, g)
        comp_sections.append({"heading": heading, "group": g, "total": len(comps), "channels": comps[:4]})
    member = G.research_member(grp) if grp is not None else None
    disc = select(Channel).where(Channel.tracking_status == "discovered", Channel.is_owned.is_(False),
                                 ~Channel.id.in_(_off_topic_ids()))
    if member is not None:
        disc = disc.where(member)
    discovered = session.scalars(disc.order_by(Channel.discovered_at.desc()).limit(6)).all()
    cand = select(Channel).join(ChannelLabel, ChannelLabel.channel_id == Channel.id).where(
        ChannelLabel.label == "potential_emerging", Channel.tracking_status != "ignored")
    if member is not None:
        cand = cand.where(member)
    candidates = session.scalars(cand.order_by(ChannelLabel.set_at.desc()).limit(6)).all()
    vids = select(Video).join(Channel, Video.channel_id == Channel.id)
    vids = vids.where(G.in_group(grp)) if grp is not None else vids.where(
        Channel.tracking_status.in_(("owned", "tracked")))
    recent_videos = session.scalars(vids.where(Video.published_at.is_not(None))
                                    .order_by(Video.published_at.desc()).limit(8)).all()
    tq = select(ResearchTopic).order_by(ResearchTopic.created_at.desc())
    if grp is not None:
        tq = tq.where(ResearchTopic.group_id == grp.id)
    questions = []
    for sec in questions_by_group(session, grp):
        for ch, vqs in sec.channels:
            for vq in vqs:
                for aq in vq.questions[:2]:
                    questions.append({"text": aq.text, "video": vq.video, "channel": ch,
                                      "group": sec.heading if grp is None else None})
    return _page(request, "overview.html", {
        "alerts": session.scalars(select(Alert).order_by(Alert.created_at.desc()).limit(20)).all(),
        "owned": owned, "latest_by_channel": _latest_uploads(session, [c.id for c in owned]),
        "comp_sections": comp_sections, "unassigned": len(G.unassigned_competitors(session)) if grp is None else 0,
        "discovered": discovered, "candidates": candidates, "recent_videos": recent_videos,
        "topics": session.scalars(tq.limit(6)).all(), "questions": questions[:6],
        "jobs": session.scalars(select(ResearchJob).order_by(ResearchJob.id.desc()).limit(10)).all(),
        "reports": session.scalars(select(Report).order_by(Report.created_at.desc()).limit(5)).all(),
        "quota": {b: {"used": q.used_today(b), "budget": q.budgets[b]} for b in q.budgets},
        "stats": _overview_stats(session, grp),
    }, session)


def _off_topic_ids():
    """Channels discovery marked likely off topic (see services/relevance.py); kept, just not shown first."""
    return select(ChannelLabel.channel_id).where(ChannelLabel.label == "likely_off_topic")


def _latest_uploads(session: Session, channel_ids) -> dict[int, Video]:
    """The newest stored upload of each channel (stored API data, so it follows the 30-day rule)."""
    ids = list(channel_ids)
    if not ids:
        return {}
    newest = (select(Video.channel_id, func.max(Video.published_at).label("p"))
              .where(Video.channel_id.in_(ids)).group_by(Video.channel_id).subquery())
    rows = session.scalars(select(Video).join(newest, (Video.channel_id == newest.c.channel_id)
                                              & (Video.published_at == newest.c.p)))
    return {v.channel_id: v for v in rows}


def _overview_stats(session: Session, grp=None) -> list[dict]:
    """Counts of rows in this tool's own database, for the tiles at the top of Overview.
    With a research group selected, every count is for that group only (never a cross-group total)."""
    def count(stmt) -> int:
        return session.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    owned = len(G.owned_channels(session, grp))
    rivals = len(G.competitor_channels(session, grp)) if grp is not None else \
        count(select(Channel.id).where(Channel.classification.in_(COMPETITOR_GROUPS)))
    qs = select(DiscoveryQuery.id)
    searches = count(qs.where(DiscoveryQuery.group_id == grp.id) if grp is not None else qs)
    ws = select(Channel.id).where(Channel.tracking_status == "discovered", ~Channel.id.in_(_off_topic_ids()))
    waiting = count(ws.where(G.research_member(grp)) if grp is not None else ws)
    unread = count(select(Alert.id).where(Alert.read_at.is_(None)))
    new_suggestions = sum(1 for s in all_suggestions(session) if s.state == "new")
    return [
        {"label": "Your channels", "value": owned, "note": "marked as yours", "href": "/my-channels"},
        {"label": "Competitors", "value": rivals, "note": "direct, niche and emerging", "href": "/competitors"},
        {"label": "Saved searches", "value": searches, "note": "run by the daily job", "href": "/keywords"},
        {"label": "To review", "value": waiting, "note": "channels your searches found", "href": "/emerging"},
        {"label": "Suggestions", "value": new_suggestions, "note": "ready to add with one click", "href": "/suggestions"},
        {"label": "Unread alerts", "value": unread, "note": "new channels found", "href": "/#alerts"},
    ]


@router.get("/start", response_class=HTMLResponse)
def start_here(request: Request, session: Session = Depends(get_session)):
    if getattr(request.state, "tester", False):
        # A tester never sets anything up: show them how to test and how to send feedback instead.
        groups = G.list_groups(session)
        return _page(request, "start_tester.html", {
            "tester_groups": groups, "tester_name": get_settings().tester_name,
            "help": "How to test this copy in about 20 minutes, and how to send feedback."}, session)
    from .services.setup_status import onboarding_steps
    steps = setup_steps(session, get_settings())
    path = onboarding_steps(session)
    return _page(request, "start.html", {"steps": steps, "next": next_step(steps), "path": path,
                                         "path_next": next_step(path),
                                         "done": sum(1 for s in steps if s.done),
                                         "total": sum(1 for s in steps if s.done is not None)}, session)


CTX_COOKIE = "yti_ctx"


def _group_key(request: Request) -> str:
    """The chosen research group's slug as this request sees it (?group= first, then the saved choice)."""
    raw = request.query_params.get("group")
    if raw is None:
        raw = request.cookies.get(GROUP_COOKIE, "")
    return "" if (raw or "all") == "all" else raw


def current_research_input(request: Request) -> str:
    """The one input the owner last researched in the chosen research group (kept in a cookie so other
    pages can offer it). An input typed in another group is not offered: a firearms phrase must never
    pre-fill Keyword Research while Technology is chosen."""
    raw = request.cookies.get(CTX_COOKIE) or ""
    grp, sep, q = raw.partition("|")
    if not sep or grp != _group_key(request):
        return ""
    return q[:300]


def remember_research_input(resp, request: Request, q: str) -> None:
    resp.set_cookie(CTX_COOKIE, f"{_group_key(request)}|{q[:300]}", max_age=30 * 86400, samesite="lax",
                    httponly=True)


@router.get("/research", response_class=HTMLResponse)
def research_start(request: Request, q: str = "", session: Session = Depends(get_session)):
    from .services.research_context import KIND_LABELS, build_context
    q = (q or "").strip()[:300] or current_research_input(request)
    ctx, error = None, None
    if q:
        try:
            ctx = build_context(session, q, scope=_scope(request, session))
        except ValueError as exc:
            error = str(exc)
    formats = {}
    if ctx is not None:  # your format preference orders the channels (faceless first); nothing is hidden
        formats = FMT.formats_of(session, [r.channel.id for r in ctx.channels])
        ctx.channels = FMT.apply(ctx.channels, FMT.default_filter(session), formats, key=lambda r: r.channel.id)
    resp = _page(request, "research.html", {"q": q, "ctx": ctx, "error": error, "kinds": KIND_LABELS,
                                            "formats": formats}, session)
    if ctx is not None:
        remember_research_input(resp, request, q)
    return resp


@router.get("/research/videos", response_class=HTMLResponse)
def research_video_lab(request: Request, q: str = "", window: str = "7d", start: str = "", end: str = "",
                       sort: str = "newest", country: str = "", fmt: str | None = None,
                       session: Session = Depends(get_session)):
    from .services.research_context import build_context
    from .services.video_lab import SORTS, WINDOWS, WindowError, video_lab
    q = (q or "").strip()[:300] or current_research_input(request)
    ctx, rows, error = None, [], None
    if q:
        try:
            ctx = build_context(session, q, scope=_scope(request, session))
            rows = video_lab(session, ctx, window, start=start, end=end, sort=sort if sort in SORTS else "newest",
                             country=country.strip()[:40], fmt=FMT.parse_filter(fmt, session))
        except (ValueError, WindowError) as exc:
            error = str(exc)
    return _page(request, "research_videos.html", {
        "q": q, "ctx": ctx, "rows": rows, "error": error, "window": window, "start": start, "end": end,
        "sort": sort, "windows": WINDOWS, "sorts": SORTS, "country": country.strip()[:40],
        "fmt": FMT.parse_filter(fmt, session) or "all",
        "formats": FMT.formats_of(session, [r.video.channel_id for r in rows])}, session)


def _ideas_page(request: Request, session: Session, q: str, ai=None, saved_ai: dict | None = None) -> HTMLResponse:
    from .services import ai_assistant as AI
    from .services import ai_finops as AF
    from .services import creator_profile as CP
    from .services import next_ideas as NI
    from .services.idea_blueprint import build_ideas
    from .services.research_context import build_context
    q = (q or "").strip()[:300] or current_research_input(request)
    tester = getattr(request.state, "tester", False)
    ctx, ideas, error, ai_cost = None, [], None, None
    rejected: list = []
    if q:
        try:
            ctx = build_context(session, q, scope=_scope(request, session))
            prof_ctx = _profile_for_ctx(session, ctx, tester)
            ideas = build_ideas(session, ctx, pref=prof_ctx.get("format") or None, profile=prof_ctx,
                                rejected=rejected)
        except ValueError as exc:
            error = str(exc)
    st = None
    if not tester and ideas:
        s = AF.effective(get_settings())
        st = AI.status(s)
        if st.claude_ready:
            prof = _profile_for_ctx(session, ctx)
            nctx = NI.build_context(s, ideas, prof, prof.get("format") or "faceless")
            ai_cost = AI.max_cost_estimate(s, nctx, task=NI.TASK)
    profile = _profile_for_ctx(session, ctx, tester) if ctx else CP.get(session, None, tester=tester)
    return _page(request, "research_ideas.html", {"q": q, "ctx": ctx, "ideas": ideas, "error": error,
                                                  "rejected": rejected, "saved_ai": saved_ai,
                                                  "ai": ai, "ai_status": st, "ai_cost": ai_cost,
                                                  "ai_max": NI.MAX_IDEAS, "profile": profile,
                                                  "profile_set": CP.is_set(profile)}, session)


@router.get("/research/ideas", response_class=HTMLResponse)
def research_ideas(request: Request, q: str = "", session: Session = Depends(get_session)):
    return _ideas_page(request, session, q)


@router.post("/ui/research/ideas/ai", response_class=HTMLResponse)
def ui_research_ideas_ai(request: Request, q: str = Form(""), session: Session = Depends(get_session)):
    """Claude Sonnet writes the creative layer of the first ideas. Runs only on this press; the page shows the
    most it can cost before the press, and the budget, cache and ledger of the AI assistant apply."""
    from .services import next_ideas as NI
    from .services.idea_blueprint import build_ideas
    from .services.research_context import build_context
    from .services import creator_profile as CP
    q = (q or "").strip()[:300]
    if not q:
        return _back("/research/ideas", "Type a research input first.")
    try:
        ctx = build_context(session, q, scope=_scope(request, session))
    except ValueError as exc:
        return _back(f"/research/ideas?q={quote(q)}", str(exc))
    slug = ctx.group.slug if ctx.group else None
    prof = _profile_for_ctx(session, ctx)
    ideas = build_ideas(session, ctx, pref=prof.get("format") or None, profile=prof)
    ai = NI.generate(session, get_settings(), ideas, group_slug=slug,
                     tester=getattr(request.state, "tester", False), profile=prof)
    return _ideas_page(request, session, q, ai=ai)


def _profile_channel(session: Session, grp, raw) -> "Channel | None":
    """An owned channel of this research group, picked on the profile page (by its id), or None."""
    from .services import groups as G
    try:
        cid = int(raw or 0)
    except (TypeError, ValueError):
        return None
    if not cid:
        return None
    return next((c for c in G.owned_channels(session, grp) if c.id == cid), None)


def _profile_for_ctx(session: Session, ctx, tester: bool = False) -> dict:
    """The profile that shapes ideas for this research: the input channel's own profile when it is one of your
    channels and has one, else the group's."""
    from .services import creator_profile as CP
    slug = ctx.group.slug if ctx and ctx.group else None
    if ctx is not None and ctx.role == "owned" and ctx.seed_channel is not None:
        return CP.get(session, slug, tester=tester, channel_id=ctx.seed_channel.id)
    return CP.get(session, slug, tester=tester)


@router.post("/ui/research/ideas/save-ai")
def ui_research_ideas_save_ai(request: Request, q: str = Form(""), n: int = Form(1),
                              session: Session = Depends(get_session)):
    """Save one complete Claude idea as a video idea. Reads the answer already made for this exact research
    (the AI cache); it never calls Claude, so saving costs nothing. If the stored answer has expired or no
    longer passes the checks, nothing is saved and the page says so."""
    import json as _json
    from .services import ai_finops as AF
    from .services import intelligence as I
    from .services import next_ideas as NI
    from .services import ai_assistant as AI
    from .services.idea_blueprint import build_ideas
    from .services.research_context import build_context
    q = (q or "").strip()[:300]
    back = f"/research/ideas?q={quote(q)}"
    if not q:
        return _back("/research/ideas", "Type a research input first.")
    try:
        ctx = build_context(session, q, scope=_scope(request, session))
    except ValueError as exc:
        return _back(back, str(exc))
    if ctx.group is None:
        return _back(back, "Pick a research group at the top to save a video idea.")
    prof = _profile_for_ctx(session, ctx)
    ideas = build_ideas(session, ctx, pref=prof.get("format") or None, profile=prof)
    if not 1 <= n <= min(len(ideas), NI.MAX_IDEAS):
        return _back(back, "That idea isn't on this page any more (the stored research changed). Nothing saved.")
    s = AF.effective(get_settings())
    nctx = NI.build_context(s, ideas, prof, prof.get("format") or "faceless")
    hit = NI.peek(s, nctx, AI._stored_titles(session))
    ai_idea = next((i for i in (hit or {}).get("brief", {}).get("ideas", []) if i.get("idea_id") == f"I{n}"), None)
    if ai_idea is None:
        return _back(back, "No stored Claude answer for this research (it may have expired). Nothing saved; "
                           "press the Claude button again if you want new suggestions.")
    b = ideas[n - 1]
    rec = NI.creative_record(b, ai_idea, model=hit["model"], generated_at=hit["at"], q=q, group=ctx.group.slug,
                             profile=prof)
    from .models import Opportunity
    for prev in session.scalars(select(Opportunity).where(Opportunity.creative_json.is_not(None),
                                                          Opportunity.group_id == ctx.group.id)):
        try:
            old = _json.loads(prev.creative_json)
        except ValueError:
            continue
        op = old.get("provenance") or {}
        if (op.get("generated_at") == rec["provenance"]["generated_at"] and old.get("topic") == rec["topic"]
                and old.get("titles") == rec["titles"]):
            return _back(f"/opportunities/{prev.id}", f"Already saved as video idea {prev.id}. Nothing saved twice.")
    try:
        o = I.create_opportunity(
            session, title=b.topic[:256], group=ctx.group.slug,
            evidence=[{"kind": "video", "ref": vid, "source_url": None} for vid in rec["reference_video_ids"]],
            content_angle=b.angle, content_gap=b.overlap, competitor_coverage=b.evidence[0] if b.evidence else None,
            hypothesis=rec["why_it_could_work"] or b.audience_hypothesis, recommendation=rec["next_action"],
            evidence_limitations=" ".join(b.limitations), created_by="user")
        o.creative_json = _json.dumps(rec, ensure_ascii=False)
        session.commit()
    except Exception as exc:
        session.rollback()
        return _back(back, f"Not saved: {exc}")
    return _back(f"/opportunities/{o.id}", f"Saved video idea {o.id} with Claude's full idea. Reopening it "
                                           "costs nothing.")


@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request, msg: str = "", channel: str = "", session: Session = Depends(get_session)):
    from .services import creator_profile as CP
    from .services import formats as FMTS
    from .services import groups as G
    grp = _scope(request, session)
    tester = getattr(request.state, "tester", False)
    ch = _profile_channel(session, grp, channel)
    p = CP.get(session, grp.slug if grp else None, tester=tester, channel_id=ch.id if ch else None)
    return _page(request, "profile.html", {"profile": p, "fields": CP.FIELDS, "list_fields": CP.LIST_FIELDS,
                                           "formats": FMTS.PREFERENCE_LABELS, "is_set": CP.is_set(p),
                                           "group": grp, "msg": msg, "channel": ch,
                                           "owned": G.owned_channels(session, grp)}, session)


@router.post("/ui/profile")
async def ui_profile_save(request: Request, session: Session = Depends(get_session)):
    from .services import creator_profile as CP
    form = await request.form()
    grp = _scope(request, session)
    ch = _profile_channel(session, grp, form.get("channel_id"))
    cid = ch.id if ch else None
    back = f"/profile?channel={cid}" if cid else "/profile"
    where = f"for {grp.name}" if grp else "for all research"
    if ch:
        where = f"for {ch.title} ({where[4:]})"
    try:
        if form.get("clear"):
            CP.clear(session, grp.slug if grp else None, channel_id=cid)
            session.commit()
            return _back(back, f"Profile {where} cleared.")
        CP.save(session, grp.slug if grp else None, {k: v for k, v in form.items() if k != "channel"},
                channel_id=cid)
        session.commit()
    except CP.ProfileError as exc:
        session.rollback()
        return _back(back, str(exc))
    return _back(back, f"Saved your creator profile {where}.")


@router.post("/ui/profile/sub-niches")
async def ui_profile_confirm_subniches(request: Request, session: Session = Depends(get_session)):
    """Add the sub-niches the creator ticked (observed shared wording) to their profile. Nothing is added
    without a tick; the creator can still edit or remove them on the profile page."""
    from .services import creator_profile as CP
    form = await request.form()
    grp = _scope(request, session)
    ch = _profile_channel(session, grp, form.get("channel_id"))
    names = form.getlist("sub_niche")
    q = str(form.get("q") or "")[:300]
    back = f"/research?q={quote(q)}" if q else "/profile"
    if not names:
        return _back(back, "Tick at least one suggested sub-niche to add it.")
    try:
        p = CP.confirm_sub_niches(session, grp.slug if grp else None, [str(n) for n in names],
                                  channel_id=ch.id if ch else None)
        session.commit()
    except CP.ProfileError as exc:
        session.rollback()
        return _back(back, str(exc))
    target = ch.title if ch else (grp.name if grp else "all research")
    return _back(back, f"Added {len(names)} sub-niche(s) to your profile for {target}: "
                       f"{', '.join(p['sub_niches'][-len(names):])}.")


@router.post("/ui/research/lookup")
def ui_research_lookup(q: str = Form(...), session: Session = Depends(get_session)):
    """Look up a channel (or a video's channel) the owner typed: 1-2 quota units, run only on this press.
    Stored as an unclassified, untracked channel so it never joins the daily collection by itself."""
    from .services.channels import add_external_channel
    from .services.research_context import classify_input
    q = q.strip()[:300]
    try:
        inp = classify_input(q)
        if inp.kind not in ("channel", "video"):
            return _back(f"/research?q={quote(q)}", "Only a channel or video link can be looked up.")
        ch, created = add_external_channel(session, build_client(), q, classification="unclassified",
                                           track=False, keep_existing_labels=True)
        session.commit()
    except Exception as exc:
        session.rollback()
        return _back(f"/research?q={quote(q)}", f"Could not look it up: {exc}")
    target = q if inp.kind == "channel" else f"https://www.youtube.com/channel/{ch.youtube_channel_id}"
    note = "" if inp.kind == "channel" else " The video itself isn't stored, so this shows its channel."
    return _back(f"/research?q={quote(target)}",
                 f"{'Added' if created else 'Found'} {ch.title}. Its uploads aren't collected yet; open the "
                 f"channel page to collect them (shows the quota cost first).{note}")


RESEARCH_FEEDBACK = {
    "not_relevant": "marked not relevant: it is left out of these results",
    "relevant_again": "shown in results again",
    "competitor": "added as a competitor",
    "reference": "added as a reference channel",
    "remove_role": "taken out of the group",
}


@router.post("/ui/research/feedback")
def ui_research_feedback(channel_id: int = Form(...), action: str = Form(...), q: str = Form(""),
                         group: str = Form(""), back: str = Form(""), session: Session = Depends(get_session)):
    """Your feedback on one research result. It is stored as your own decision (label or group role, with
    history) and changes what later research shows; nothing here is a classification of ours."""
    q = q.strip()[:300]
    if not back.startswith("/niches/"):  # niche pages come back to themselves; everything else to Research
        back = f"/research?q={quote(q)}" if q else "/research"
    try:
        if action not in RESEARCH_FEEDBACK:
            raise G.GroupError("unknown feedback")
        ch = session.get(Channel, channel_id)
        if ch is None:
            raise G.GroupError("channel not found")
        if ch.is_owned or G.is_owners_channel(ch):
            raise G.GroupError("that is one of your own channels, so it never gets research feedback")
        why = f"Your feedback on research for {q!r}" if q else "Your feedback on a research result"
        if action == "not_relevant":
            G.set_labels(session, ch, add=("not_relevant",), reason=why)
        elif action == "relevant_again":
            G.set_labels(session, ch, remove=("not_relevant",), reason=why)
        g = None
        if action in ("competitor", "reference", "remove_role"):
            if not group:
                raise G.GroupError("choose a research group at the top of the page first, so it stays in that group")
            g = G.get_group(session, group)
            if action == "remove_role":
                G.unlink_channel(session, ch, g, reason=why)
            else:
                G.link_channel(session, ch, g, action, reason=why)
        session.commit()
        msg = f"{ch.title}: {RESEARCH_FEEDBACK[action]}" + (f" ({g.name})" if g is not None else "")
    except Exception as exc:
        session.rollback()
        msg = f"Feedback not saved: {exc}"
    return _back(back, msg)


@router.get("/suggestions", response_class=HTMLResponse)
def suggestions_page(request: Request, show_hidden: int = 0, session: Session = Depends(get_session)):
    items = all_suggestions(session)
    groups: dict[tuple[str, str], list] = {}
    for it in items:
        if it.state == "hidden" and not show_hidden:
            continue
        groups.setdefault((it.kind, it.group_label), []).append(it)
    return _page(request, "suggestions.html", {
        "channel_groups": [(g, v) for (k, g), v in groups.items() if k == "channel"],
        "search_groups": [(g, v) for (k, g), v in groups.items() if k == "search"],
        "counts": {st: sum(1 for i in items if i.state == st) for st in ("new", "added", "hidden")},
        "meta": suggestion_meta(), "show_hidden": show_hidden, "search_defaults": SEARCH_DEFAULTS,
    }, session)


@router.get("/my-channels", response_class=HTMLResponse)
def my_channels(request: Request, session: Session = Depends(get_session)):
    grp = _scope(request, session)
    chans = G.owned_channels(session, grp)
    links = G.links_of(session, [c.id for c in chans])
    return _page(request, "my_channels.html", {
        "channels": chans, "links": links, "group_names": {g.id: g.name for g in G.list_groups(session)}, "profiles": {c.id: get_profile(session, c.id) for c in chans},
        "latest_by_channel": _latest_uploads(session, [c.id for c in chans]),
        "jobs": session.scalars(select(ResearchJob).order_by(ResearchJob.id.desc()).limit(10)).all(),
    }, session)


@router.get("/channels/{channel_id}", response_class=HTMLResponse)
def channel_page(request: Request, channel_id: int, session: Session = Depends(get_session)):
    ch = session.get(Channel, channel_id)
    if ch is None:
        return _back("/", "Channel not found")
    approved = derived_approved()
    perf = [public_dict(p, approved) for p in channel_video_performance(session, channel_id, include_derived=approved)]
    rels = relationships_for(session, channel_id)
    hits = session.scalars(select(DiscoveryHit).where(DiscoveryHit.youtube_channel_id == ch.youtube_channel_id)
                           .order_by(DiscoveryHit.observed_at.desc()).limit(50)).all()
    fmt_row = FMT.formats_of(session, [ch.id]).get(ch.id)
    return _page(request, "channel.html", {
        "ch": ch, "perf": perf, "derived": approved, "profile": get_profile(session, channel_id),
        "fmt_row": fmt_row,
        "profile_fields": PROFILE_FIELDS, "rels": rels,
        "rel_channels": {c.id: c for c in session.scalars(select(Channel)).all()},
        "owned": session.scalars(select(Channel).where(Channel.is_owned.is_(True))).all(),
        "rel_types": RELATIONSHIP_TYPES, "notes": notes_for(session, "channel", channel_id),
        "note_kinds": NOTE_KINDS, "hits": hits, "classifications": [c for c in CLASSIFICATIONS if c != "owned"],
        "evidence": evidence_statement(ch, list(ch.snapshots)) if ch.discovered_at else None,
        "obs": video_observations(session, channel_id),
        "latest": _latest_snapshot(ch), "charts": channel_charts(ch.snapshots),
        **_audience_ctx(session, channel_video_ids(session, channel_id)),
        **_featured_ctx(session, ch),
    }, session)


@router.get("/channels/{channel_id}/calendar", response_class=HTMLResponse)
def channel_calendar(request: Request, channel_id: int, months: int = 6, session: Session = Depends(get_session)):
    ch = session.get(Channel, channel_id)
    if ch is None:
        return _back("/", "Channel not found")
    offset = get_settings().local_utc_offset_hours
    cal = upload_calendar(session, channel_id, months=months, offset_hours=offset)
    return _page(request, "calendar.html", {"ch": ch, "months": cal, "month_choices": MONTH_CHOICES,
                                            "n_months": len(cal), "tz": offset_label(offset),
                                            "offset_set": bool(offset)}, session)


def _featured_ctx(session: Session, ch: Channel) -> dict:
    check = latest_featured_check(session, ch.id)
    return {"featured_check": check, "featured": featured_rows(session, check),
            "featured_by": featured_by(session, ch.youtube_channel_id)}


def _audience_ctx(session: Session, vids: list[str]) -> dict:
    return {"questions_on": get_settings().audience_questions_enabled, "n_question_videos": len(vids),
            "audience": [vq for vq in questions_for_videos(session, vids) if vq.fetch is not None],
            "comment_link": comment_link}


@router.get("/competitors", response_class=HTMLResponse)
def competitors(request: Request, tag: str = "", fmt: str | None = None, session: Session = Depends(get_session)):
    """Competitors per research group. "All" keeps each group as its own section, no combined totals.
    tag: only channels with your tag in that group (tags never cross groups)."""
    grp = _scope(request, session)
    tag = " ".join(tag.split()).lower()
    fmt_filter = FMT.parse_filter(fmt, session)
    sections = []
    tags_by_section = {}
    for heading, g in G.scope_sections(session, grp, include_unassigned=False):
        chans = [c for c in G.competitor_channels(session, g) if c.classification in COMPETITOR_GROUPS]
        tags = G.tags_of(session, [c.id for c in chans], g)
        if tag:
            chans = [c for c in chans if tag in tags.get(c.id, [])]
        chans = FMT.apply(chans, fmt_filter, FMT.formats_of(session, [c.id for c in chans]))
        links = G.links_of(session, [c.id for c in chans])
        tags_by_section[g.id] = (tags, G.group_tags(session, g))
        sections.append((heading, g, {k: [c for c in chans if c.classification == k] for k in COMPETITOR_GROUPS},
                         {c.id: next((l for l in links[c.id] if l.group_id == g.id), None) for c in chans}))
    unassigned = [c for c in G.unassigned_competitors(session) if c.classification in COMPETITOR_GROUPS]
    ids = [c.id for _, _, by_class, _ in sections for chans in by_class.values() for c in chans]
    return _page(request, "competitors.html", {"sections": sections, "unassigned": unassigned,
                                               "tags_by_section": tags_by_section, "tag": tag,
                                               "latest": _latest_snapshot, "niches": niche_names(session),
                                               "latest_by_channel": _latest_uploads(session, ids),
                                               "fmt": fmt_filter or "all",
                                               "formats": FMT.formats_of(session, ids)}, session)


@router.post("/ui/channels/{channel_id}/tags")
def ui_channel_tag(channel_id: int, tag: str = Form(...), group: str = Form(...), action: str = Form("add"),
                   back: str = Form("/competitors"), session: Session = Depends(get_session)):
    """Adds or removes your tag on a channel in one research group. Logged in the channel's history."""
    ch = session.get(Channel, channel_id)
    if ch is None:
        return _back(back, "Channel not found.")
    try:
        g = G.get_group(session, group)
        changed = (G.remove_tag if action == "remove" else G.add_tag)(session, ch, tag, group=g)
        session.commit()
    except G.GroupError as exc:
        session.rollback()
        return _back(back, str(exc))
    word = "removed" if action == "remove" else "added"
    return _back(back, f"Tag {word}." if changed else "Nothing changed.")


def _safe_back(back: str, default: str) -> str:
    """Only a path on this site; never another host (an open redirect)."""
    back = (back or "").strip()
    return back if back.startswith("/") and not back.startswith("//") and "\\" not in back else default


@router.post("/ui/channels/{channel_id}/format")
def ui_channel_format(request: Request, channel_id: int, format: str = Form(...), note: str = Form(""),
                      back: str = Form(""), session: Session = Depends(get_session)):
    """Your own call on how a channel is made (faceless, on camera, mixed, or not set). Nothing guesses it."""
    back = _safe_back(back, f"/channels/{channel_id}")
    ch = session.get(Channel, channel_id)
    if ch is None:
        return _back(back, "Channel not found.")
    by = "tester" if getattr(request.state, "tester", False) else "user"
    try:
        changed = FMT.set_format(session, ch, format, note=note, by=by)
        session.commit()
    except FMT.FormatError as exc:
        session.rollback()
        return _back(back, f"Format not saved: {exc}.")
    label = FMT.FORMAT_LABELS.get(format.strip().lower().replace("-", "_").replace(" ", "_"), format)
    return _back(back, f"{ch.title}: format set to {label}." if changed else "Nothing changed.")


@router.post("/ui/format-preference")
def ui_format_preference(preference: str = Form(...), back: str = Form(""), session: Session = Depends(get_session)):
    """The creator's own format preference. It orders channel lists and shapes ideas; it hides nothing."""
    back = _safe_back(back, "/research")
    try:
        value = FMT.set_preference(session, preference)
        session.commit()
    except FMT.FormatError as exc:
        session.rollback()
        return _back(back, f"Not saved: {exc}.")
    return _back(back, f"Format preference: {FMT.PREFERENCE_LABELS[value]}.")


@router.get("/search", response_class=HTMLResponse)
def search_page(request: Request, q: str = "", session: Session = Depends(get_session)):
    """Look through what is already stored. Read-only, no YouTube call, no quota, scoped to the
    research group picked at the top (channels that belong to another group never show up)."""
    grp = _scope(request, session)
    q = q.strip()[:100]
    found = {"channels": [], "topics": [], "searches": [], "videos": []}
    if q:
        chq = select(Channel).where(Channel.title.icontains(q, autoescape=True)
                                    | Channel.handle.icontains(q, autoescape=True)
                                    | Channel.niche_label.icontains(q, autoescape=True))
        if grp is not None:
            chq = chq.where(G.research_member(grp) | G.in_group(grp))
        found["channels"] = session.scalars(chq.order_by(Channel.title).limit(20)).all()
        tq = select(ResearchTopic).where(ResearchTopic.title.icontains(q, autoescape=True))
        sq = select(DiscoveryQuery).where(DiscoveryQuery.query_text.icontains(q, autoescape=True))
        vq = select(Video).join(Channel, Video.channel_id == Channel.id).where(
            Video.title.icontains(q, autoescape=True))
        if grp is not None:
            tq = tq.where(ResearchTopic.group_id == grp.id)
            sq = sq.where(DiscoveryQuery.group_id == grp.id)
            vq = vq.where(G.in_group(grp))
        found["topics"] = session.scalars(tq.order_by(ResearchTopic.created_at.desc()).limit(20)).all()
        found["searches"] = session.scalars(sq.order_by(DiscoveryQuery.id.desc()).limit(20)).all()
        found["videos"] = session.scalars(vq.order_by(Video.published_at.desc()).limit(20)).all()
    return _page(request, "search.html", {"q": q, "search_q": q, "found": found,
                                          "n_found": sum(len(v) for v in found.values())}, session)


@router.get("/compare", response_class=HTMLResponse)
def compare(request: Request, ids: list[str] = Query(default=[]), uploads: int = 10, as_of: str = "",
            session: Session = Depends(get_session)):
    """Raw side-by-side comparison of 2-5 channels you pick."""
    cols, error = [], None
    try:
        picked = parse_ids(ids)
        day = _date(as_of)
        if as_of and day is None:
            raise CompareError(f"{as_of!r} is not a date (use YYYY-MM-DD).")
        if len(picked) >= 2:  # one channel = preselected from its page, waiting for the others
            cols = compare_channels(session, picked, uploads=uploads, as_of=day)  # refuses two groups
    except CompareError as exc:
        error, cols = str(exc), []
    choices = comparable_channels(session)
    links = G.links_of(session, [c.id for c in choices])
    grp = _scope(request, session)
    groups = [grp] if grp is not None else G.list_groups(session)
    choice_groups = [(g.name, [c for c in choices if any(l.group_id == g.id for l in links.get(c.id, []))])
                     for g in groups]
    if grp is None:
        choice_groups.append(("Not in any research group", [c for c in choices if not links.get(c.id)]))
    return _page(request, "compare.html", {
        "cols": cols, "error": error, "picked": picked, "uploads": uploads, "as_of": as_of,
        "choices": choices, "choice_groups": [cg for cg in choice_groups if cg[1]],
        "n_uploads": max((len(c.uploads) for c in cols), default=0)}, session)


HIDDEN_CHOICES = {"include": "Include channels that hide it", "exclude": "Leave them out",
                  "only": "Only channels that hide it"}


def _range(lo: str, hi: str, label: str, errors: list) -> tuple[int | None, int | None]:
    """A min/max pair of whole numbers typed by the user. Bad input is reported, not guessed."""
    out = []
    for value, end in ((lo, "from"), (hi, "to")):
        try:
            n = _opt_int((value or "").replace(",", ""), f"{label} {end}")
            if n is not None and n < 0:
                raise ValueError(f"{label} {end} can't be below 0")
            out.append(n)
        except ValueError as exc:
            errors.append(str(exc))
            out.append(None)
    if out[0] is not None and out[1] is not None and out[0] > out[1]:
        errors.append(f"{label}: 'from' ({out[0]:,}) is above 'to' ({out[1]:,}), so the range was not applied")
        out = [None, None]
    return out[0], out[1]


# Quick date presets for Discover Channels (spec §6). Each one only fills a raw-date filter with
# "today minus N days"; the custom date box next to it takes any other date. No scores, no thresholds.
DISCOVERY_PRESET_DAYS = (7, 14, 30, 60, 90, 180, 365)


def _preset_links(request: Request, path: str, key: str) -> list[tuple[int, str, bool]]:
    """(days, link, is_current) for each preset; the link keeps every other filter that is on."""
    today = utcnow().date()
    keep = [(k, v) for k, v in request.query_params.multi_items() if k not in (key, "page")]
    current = request.query_params.get(key, "")
    out = []
    for n in DISCOVERY_PRESET_DAYS:
        d = (today - timedelta(days=n)).isoformat()
        out.append((n, path + "?" + urlencode(keep + [(key, d)]), current == d))
    return out


@router.get("/emerging", response_class=HTMLResponse)
def emerging(request: Request, niche: str = "", status: str = "", created_after: str = "",
             uploaded_after: str = "", method: str = "", region: str = "", label: str = "",
             classification: str = "", candidate: str = "", subniche: str = "", found_after: str = "",
             found_before: str = "",
             subs_min: str = "", subs_max: str = "", history: str = "", page: int = 1,
             videos_min: str = "", videos_max: str = "", hidden: str = "", sort: str = "",
             language: str = "", created_before: str = "", cat_found: str = "", cat_created: str = "",
             cat_small: str = "", cat_active: str = "", views_min: str = "", views_max: str = "",
             channel_language: str = "", exclude_language: str = "", country: str = "", fmt: str | None = None,
             session: Session = Depends(get_session)):
    grp = _scope(request, session)
    fmt_filter = FMT.parse_filter(fmt, session)
    per_page = 50
    country = country.strip()[:8]
    if country and country.lower() != "unknown" and not re.fullmatch(r"[A-Za-z]{2}", country):
        filter_errors_country = f'Country "{country}" is not a two-letter code (e.g. US) or "unknown"; not applied.'
        country = ""
    else:
        filter_errors_country = ""
    page = max(1, page)
    filter_errors = [filter_errors_country] if filter_errors_country else []
    from .services import languages as LANG
    lang_in, lang_out = [], []
    for raw, name, dest in ((channel_language, "Channel language", lang_in),
                            (exclude_language, "Leave out language", lang_out)):
        try:
            dest.extend(LANG.parse_list(raw, name))
        except ValueError as exc:  # explained on the page; that filter is not applied
            filter_errors.append(str(exc))
    smin, smax = _range(subs_min, subs_max, "Subscribers", filter_errors)
    vmin, vmax = _range(videos_min, videos_max, "Videos", filter_errors)
    tvmin, tvmax = _range(views_min, views_max, "Total views", filter_errors)
    if hidden not in HIDDEN_CHOICES:
        hidden = ""
    if sort not in EMERGING_SORTS:
        sort = ""
    rng = _date_range(request)  # the top-bar range filters the first-found date, unless the panel sets one
    found_on_or_after = _date(found_after) or rng["from"]
    found_on_or_before = _date(found_before) or rng["to"]
    views = list_emerging(session, niche=niche or None, status=status or None,
                          created_on_or_after=_date(created_after), uploaded_on_or_after=_date(uploaded_after),
                          group=grp, method=method or None, region=region or None, label=label or None,
                          classification=classification or None, candidate_niche=candidate or None,
                          candidate_subniche=subniche.strip() or None,
                          discovered_on_or_after=found_on_or_after, discovered_on_or_before=found_on_or_before,
                          subscribers_min=smin, subscribers_max=smax, history=history or None,
                          videos_min=vmin, videos_max=vmax, hidden_subscribers=hidden or None, sort=sort or "found",
                          language=language.strip() or None, created_on_or_before=_date(created_before),
                          views_min=tvmin, views_max=tvmax, limit=per_page + 1, offset=(page - 1) * per_page,
                          channel_languages=lang_in or None, exclude_languages=lang_out or None,
                          country=country or None, fmt=fmt_filter)
    has_more = len(views) > per_page
    views = views[:per_page]
    n_tracked = len(session.scalars(select(Channel.id).where(
        Channel.discovered_at.is_not(None), Channel.is_owned.is_(False), Channel.tracking_status == "tracked")).all())
    s = get_settings()
    from .services.discovery import CategoryWindows, emerging_categories
    win = {}
    for key, raw, name in (("discovered_within_days", cat_found, "Newly discovered days"),
                           ("created_within_days", cat_created, "Recently created days"),
                           ("small_max_subscribers", cat_small, "Small: most subscribers"),
                           ("active_within_days", cat_active, "Recently active days")):
        try:
            n = _opt_int((raw or "").replace(",", ""), name)
            if n is not None and n < 0:
                raise ValueError(f"{name} can't be below 0")
        except ValueError as exc:
            filter_errors.append(str(exc))
            n = None
        win[key] = n
    windows = CategoryWindows(**win)
    categories = {v.channel.id: emerging_categories(v, windows, derived_metrics_approved=s.derived_metrics_approved)
                  for v in views}
    return _page(request, "emerging.html", {
        "n_tracked": n_tracked, "uploads_per_channel": s.recent_uploads_per_channel,
        "tracking_units": tracking_quota_estimate(n_tracked, s.recent_uploads_per_channel),
        "quota_budget": s.daily_quota_budget,
        "views": views, "niches": niche_names(session), "f": {"niche": niche, "status": status,
        "created_after": created_after, "uploaded_after": uploaded_after, "method": method, "region": region,
        "label": label, "classification": classification, "candidate": candidate, "subniche": subniche, "found_after": found_after,
        "found_before": found_before, "subs_min": subs_min, "subs_max": subs_max, "history": history,
        "videos_min": videos_min, "videos_max": videos_max, "hidden": hidden, "sort": sort,
        "language": language, "created_before": created_before, "cat_found": cat_found,
        "cat_created": cat_created, "cat_small": cat_small, "cat_active": cat_active,
        "views_min": views_min, "views_max": views_max, "channel_language": channel_language,
        "exclude_language": exclude_language, "country": country, "fmt": fmt_filter or "all"},
        "formats": FMT.formats_of(session, [v.channel.id for v in views[:per_page]]),
        "channel_lang": LANG.channel_language, "lang_rtl": LANG.is_rtl,
        "categories": categories, "windows_set": windows.any_set(),
        "filter_errors": filter_errors, "sorts": EMERGING_SORTS, "hidden_choices": HIDDEN_CHOICES,
        "page": page, "has_more": has_more, "page_url": lambda n: "/emerging?" + urlencode(
            [(k, v) for k, v in request.query_params.multi_items() if k != "page"] + [("page", n)]), "methods": G_METHODS, "review_labels": G_LABELS,
        "label_text": G.LABEL_TEXT, "roles": G.GROUP_ROLES_EXTERNAL,
        "classifications": [c for c in CLASSIFICATIONS if c != "owned"],
        "created_presets": _preset_links(request, "/emerging", "created_after"),
        "uploaded_presets": _preset_links(request, "/emerging", "uploaded_after"),
        "saved_filters": saved_filters.list_filters(session),
        "current_filter_query": saved_filters.clean_query(str(request.query_params)),
    }, session)


@router.get("/videos", response_class=HTMLResponse)
def videos(request: Request, q: str = "", search: int | None = None, run: int = 0,
           session: Session = Depends(get_session)):
    rows = []
    rng = _date_range(request)
    grp = _scope(request, session)
    if q.strip():
        found = search_stored_videos(session, q)
        if grp is not None:  # keep research groups apart: leave out videos of channels only in other groups
            from .services.research_context import _groups_of
            gof = _groups_of(session, {v.channel_id for v in found})
            found = [v for v in found if not gof.get(v.channel_id) or grp.id in gof[v.channel_id]]
        for v in found:
            if not _dt_in_range(v.published_at, rng):
                continue
            snap = session.scalar(select(VideoSnapshot).where(VideoSnapshot.video_id == v.id)
                                  .order_by(VideoSnapshot.collected_at.desc()).limit(1))
            rows.append((v, snap))
    live = latest_run_results(session, search, run) if search else None
    return _page(request, "videos.html", {
        "q": q, "rows": rows, "niches": niche_names(session), "live": live, "run": run,
        "recent": recent_searches(session, group=grp), "durations": DURATION_LABELS, "orders": ORDER_LABELS,
        "search_left": build_quota().remaining_today("search"),
        "search_budget": get_settings().search_daily_budget,
        "open_topics": list(session.scalars(select(ResearchTopic).where(ResearchTopic.status == "open")
                                            .order_by(ResearchTopic.title))) if live else [],
    }, session)


@router.post("/ui/videos/search")
def ui_video_search(query_text: str = Form(...), niche: str = Form(""), region_code: str = Form(""),
                    relevance_language: str = Form(""), published_within_days: str = Form(""),
                    max_results: int = Form(25), order: str = Form("relevance"), video_duration: str = Form("any"),
                    again: str = Form(""), session: Session = Depends(get_session)):
    """Search YouTube now with the typed words and show the results on Video Research."""
    try:
        ls = live_search(session, build_client(), query_text, niche=_opt(niche), region_code=_opt(region_code),
                         relevance_language=_opt(relevance_language),
                         # Empty or 0 = no date limit. (FastAPI turns an empty form field into the default,
                         # so the default here is "" rather than 30; the page pre-fills 30.)
                         published_within_days=_opt_int(published_within_days, "Published within (days)") or None,
                         max_results=max_results, order=order, video_duration=video_duration, again=bool(again))
    except Exception as exc:
        session.rollback()
        return _back("/videos", f"Search not run: {exc}")
    return _back(f"/videos?search={ls.query.id}", ls.message)


@router.get("/topics", response_class=HTMLResponse)
def topics(request: Request, session: Session = Depends(get_session)):
    grp = _scope(request, session)
    stmt = select(ResearchTopic).order_by(ResearchTopic.created_at.desc())
    if grp is not None:
        stmt = stmt.where(ResearchTopic.group_id == grp.id)
    return _page(request, "topics.html", {
        "topics": session.scalars(stmt).all(),
        "niches": niche_names(session)}, session)


@router.get("/topics/gaps", response_class=HTMLResponse)
def topic_gaps(request: Request, session: Session = Depends(get_session)):
    """Open topics: for each search, your stored uploads that contain all of its words (or none)."""
    grp = _scope(request, session)
    return _page(request, "topic_gaps.html", {"overview": gaps_overview(session, grp)}, session)


@router.get("/topics/compare", response_class=HTMLResponse)
def topics_compare(request: Request, a: int | None = None, b: int | None = None,
                   session: Session = Depends(get_session)):
    """Two topics of one research group side by side (stored records only)."""
    from .services.topics import TopicError, compare_topics
    grp = _scope(request, session)
    stmt = select(ResearchTopic).order_by(ResearchTopic.title)
    if grp is not None:
        stmt = stmt.where(ResearchTopic.group_id == grp.id)
    cmp, error = None, None
    if a is not None and b is not None:
        try:
            cmp = compare_topics(session, a, b)
        except TopicError as exc:
            error = str(exc)
    return _page(request, "topic_compare.html", {"topics": session.scalars(stmt).all(), "cmp": cmp,
                                                 "error": error, "a_id": a, "b_id": b}, session)


@router.get("/topics/{topic_id}", response_class=HTMLResponse)
def topic_page(request: Request, topic_id: int, session: Session = Depends(get_session)):
    t = session.get(ResearchTopic, topic_id)
    if t is None:
        return _back("/topics", "Topic not found")
    briefs = [r for r in session.scalars(select(Report).where(Report.report_type == "topic")
                                         .order_by(Report.created_at.desc())) if f'"topic:{topic_id}"' in (r.params_json or "")]
    coverage = topic_coverage(session, t)
    from .services.research_workflow import (
        COVERAGE_LIMITATIONS, audience_problems, list_briefs, phrase_ideas, problem_coverage,
        topic_result_video_ids,
    )
    result_ids = topic_result_video_ids(session, t, t.group)
    problems = [{"note": n, "cov": problem_coverage(session, t, t.group, n, result_ids)}
                for n in audience_problems(session, t)]
    return _page(request, "topic.html", {"t": t, "coverage": coverage, "pinned": pinned_items(session, t.id),
                                         "problems": problems, "coverage_limits": COVERAGE_LIMITATIONS,
                                         "phrases": phrase_ideas(session, t)[:16],
                                         "saved_briefs": list_briefs(session, topic_id=t.id, limit=20),
                                         "briefs": briefs, "notes": notes_for(session, "topic", topic_id),
                                         "note_kinds": NOTE_KINDS, "n_searches": len(coverage),
                                         **_audience_ctx(session, topic_video_ids(session, t))}, session)


@router.post("/ui/topics/{topic_id}/problems")
def ui_add_problem(topic_id: int, body: str = Form(...), match_words: str = Form(""), source_url: str = Form(""),
                   session: Session = Depends(get_session)):
    from .services.research_workflow import record_audience_problem
    try:
        record_audience_problem(session, topic_id, body, match_words=_opt(match_words), source_url=_opt(source_url))
        msg = "Audience problem saved"
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/topics/{topic_id}", msg)


@router.get("/briefs", response_class=HTMLResponse)
def briefs_page(request: Request, status: str = "", session: Session = Depends(get_session)):
    from .services.research_workflow import SAVED_BRIEF_STATUSES, list_briefs
    grp = _scope(request, session)
    st = status if status in SAVED_BRIEF_STATUSES else None
    items = list_briefs(session, group=grp.slug if grp is not None else None, status=st, limit=100)
    return _page(request, "briefs.html", {"items": items, "status": st or "", "statuses": SAVED_BRIEF_STATUSES},
                 session)


@router.get("/briefs/{brief_id}", response_class=HTMLResponse)
def brief_page(request: Request, brief_id: int, session: Session = Depends(get_session)):
    from .services.research_workflow import SAVED_BRIEF_STATUSES, brief_dict, get_brief
    try:
        b = brief_dict(get_brief(session, brief_id))
    except ValueError:
        return _back("/briefs", "Brief not found")
    return _page(request, "brief.html", {"b": b, "statuses": SAVED_BRIEF_STATUSES}, session)


def _assistant_ctx(request: Request, session: Session) -> dict:
    from .models import ResearchGroup, ResearchTopic
    from .services import ai_assistant as AI
    settings = get_settings()
    groups = list(session.scalars(select(ResearchGroup).order_by(ResearchGroup.name)))
    grp = _scope(request, session)
    topics = {g.slug: [t.title for t in session.scalars(select(ResearchTopic).where(ResearchTopic.group_id == g.id)
                                                         .order_by(ResearchTopic.title))] for g in groups}
    return {"st": AI.status(settings), "groups": groups, "topics": topics,
            "group_slug": grp.slug if grp is not None else (groups[0].slug if groups else ""),
            "section_labels": AI.SECTION_LABELS, "section_order": AI.SECTION_ORDER,
            "kind_labels": AI.EVIDENCE_KIND_LABELS, "result": None, "error": None, "form": {}}


@router.get("/assistant", response_class=HTMLResponse)
def assistant_page(request: Request, session: Session = Depends(get_session)):
    return _page(request, "assistant.html", _assistant_ctx(request, session), session)


@router.post("/ui/assistant/brief", response_class=HTMLResponse)
def ui_assistant_brief(request: Request, group: str = Form(""), topic: str = Form(""), audience: str = Form(""),
                       preferences: str = Form(""), use_ai: str = Form(""),
                       session: Session = Depends(get_session)):
    from .services import ai_assistant as AI
    ctx = _assistant_ctx(request, session)
    ctx["form"] = {"group": group, "topic": topic, "audience": audience, "preferences": preferences}
    ctx["group_slug"] = group or ctx["group_slug"]
    try:
        ctx["result"] = AI.generate_brief(session, get_settings(), group, topic, audience_note=audience[:1000],
                                          preferences=preferences[:1000], use_ai=use_ai == "yes")
    except (AI.AssistantError, ValueError) as exc:
        session.rollback()
        ctx["error"] = str(exc)
    ctx["st"] = AI.status(get_settings())
    return _page(request, "assistant.html", ctx, session)


@router.post("/ui/assistant/pause")
def ui_assistant_pause(paused: str = Form("yes")):
    from .services import ai_assistant as AI
    AI.set_paused(get_settings(), paused == "yes")
    return _back("/assistant", "AI paused: no request goes to Claude until you resume." if paused == "yes"
                 else "AI resumed. It still needs every other setting on the list to be ready.")


@router.post("/ui/assistant/clear-cache")
def ui_assistant_clear_cache():
    from .services import ai_finops as F
    n = F.cache_clear(get_settings())
    return _back("/assistant", f"Removed {n} saved AI brief(s). The next brief for any topic is a new request.")


def _ai_admin_ctx() -> dict:
    from .services import ai_assistant as AI
    from .services import ai_finops as F
    base = get_settings()
    eff = F.effective(base)
    return {"base": base, "eff": eff, "F": F, "st": AI.status(base), "admin": F.admin_values(base),
            "problems": [], "tasks": F.TASKS}


@router.get("/ai-admin", response_class=HTMLResponse)
def ai_admin_page(request: Request, session: Session = Depends(get_session)):
    return _page(request, "ai_admin.html", _ai_admin_ctx(), session)


@router.post("/ui/ai-admin", response_class=HTMLResponse)
async def ui_ai_admin(request: Request, session: Session = Depends(get_session)):
    from .services import ai_finops as F
    form = {k: str(v) for k, v in (await request.form()).items()}
    if form.get("reset") == "yes":
        F.reset_admin(get_settings())
        return _back("/ai-admin", "AI settings reset to the values in .env.")
    problems = F.save_admin(get_settings(), form)
    if not problems:
        return _back("/ai-admin", "AI settings saved. They apply to the next request.")
    ctx = _ai_admin_ctx()
    ctx["problems"] = problems
    return _page(request, "ai_admin.html", ctx, session)


@router.get("/opportunities", response_class=HTMLResponse)
def opportunities_page(request: Request, status: str = "", session: Session = Depends(get_session)):
    from .models import OPPORTUNITY_STATUSES
    from .services import intelligence as I
    grp = _scope(request, session)
    st = status if status in OPPORTUNITY_STATUSES else None
    items = [I.opportunity_dict(o) for o in I.list_opportunities(
        session, group=grp.slug if grp is not None else "all", status=st)]
    from .models import SEARCH_INTENTS
    return _page(request, "opportunities.html", {"items": items, "status": st or "",
                                                 "statuses": OPPORTUNITY_STATUSES, "intents": SEARCH_INTENTS,
                                                 "form_group": request.query_params.get("f_group", grp.slug if grp is not None else ""),
                                                 "form": {k[2:]: v[:1000] for k, v in request.query_params.items()
                                                          if k.startswith("f_")}}, session)


@router.get("/opportunities/compare", response_class=HTMLResponse)
def opportunities_compare_page(request: Request, ids: str = "", session: Session = Depends(get_session)):
    from .services import intelligence as I
    data, error = None, None
    try:
        data = I.compare_opportunities(session, [int(x) for x in ids.replace(" ", "").split(",") if x])
    except Exception as exc:
        error = str(exc)
    rows = [("Status", "status"), ("Support", "support"), ("Target audience", "target_audience"),
            ("Audience problem", "audience_problem"), ("Search intent", "search_intent"), ("Evidence", "evidence"),
            ("Competitor coverage", "competitor_coverage"), ("Your coverage", "owned_coverage"),
            ("Potential gap", "potential_gap"), ("Angle", "content_angle"), ("Market relevance", "market_relevance"),
            ("Limitations", "evidence_limitations"), ("Next action", "recommendation")]
    return _page(request, "opportunity_compare.html", {"data": data, "error": error, "rows": rows}, session)


@router.get("/opportunities/{opp_id}", response_class=HTMLResponse)
def opportunity_page(request: Request, opp_id: int, session: Session = Depends(get_session)):
    from .models import Opportunity
    from .services import intelligence as I
    o = session.get(Opportunity, opp_id)
    if o is None:
        return _back("/opportunities", "Opportunity not found")
    from .models import SEARCH_INTENTS
    from .services import outcomes as OUT
    return _page(request, "opportunity.html", {"o": I.opportunity_dict(o), "intents": SEARCH_INTENTS,
                                               "history": I.opportunity_history(session, opp_id),
                                               "outcome": OUT.outcome(session, o),
                                               "creative": _saved_creative(session, o),
                                               "published_video_id": o.published_video_id}, session)


def _saved_creative(session: Session, o) -> dict | None:
    """A saved AI idea, with reference titles read from the stored videos now (a video removed under the
    retention rules shows as no longer stored)."""
    import json as _json
    from .models import Channel, Video
    if not getattr(o, "creative_json", None):
        return None
    try:
        rec = _json.loads(o.creative_json)
    except ValueError:
        return None
    ids = rec.get("reference_video_ids") or []
    vids = {v.youtube_video_id: v for v in session.scalars(select(Video).where(Video.youtube_video_id.in_(ids or ["-"])))}
    chans = {c.id: c.title for c in session.scalars(select(Channel).where(
        Channel.id.in_({v.channel_id for v in vids.values()} or {-1})))}
    rec["references"] = [{"id": i, "title": vids[i].title if i in vids else None,
                          "channel": chans.get(vids[i].channel_id, "") if i in vids else ""} for i in ids]
    return rec


@router.post("/ui/opportunities/{opp_id}/published")
def ui_opportunity_published(opp_id: int, video: str = Form(""), unlink: str = Form(""),
                             session: Session = Depends(get_session)):
    """Link a saved idea to the video published from it (typed by the owner; nothing is fetched)."""
    from .models import Opportunity
    from .services import outcomes as OUT
    o = session.get(Opportunity, opp_id)
    if o is None:
        return _back("/opportunities", "Video idea not found")
    try:
        if unlink:
            OUT.unlink(session, o)
            msg = "Unlinked from the published video."
        else:
            vid = OUT.link(session, o, video)
            msg = f"Linked to video {vid}. Its results show below as they are collected."
        session.commit()
    except OUT.OutcomeError as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/opportunities/{opp_id}", msg)


@router.get("/coach", response_class=HTMLResponse)
def coach_page(request: Request, session: Session = Depends(get_session)):
    from .services import coach as C
    grp = _scope(request, session)
    return _page(request, "coach.html", {"coaches": C.build(session, grp), "facts": C.FACTS, "checked": C.CHECKED,
                                         "group": grp, "oa_enabled": get_settings().own_analytics_enabled}, session)


@router.post("/ui/briefs/{brief_id}/titles/{index}")
def ui_review_title(brief_id: int, index: int, status: str = Form("unreviewed"), feedback: str = Form(""),
                    video: str = Form(""), session: Session = Depends(get_session)):
    from .services.research_workflow import review_title
    try:
        review_title(session, brief_id, index, status=status, feedback=feedback, published_video_id=_opt(video))
        msg = f"Title {index} saved"
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/briefs/{brief_id}", msg)


@router.post("/ui/opportunities/{opp_id}/status")
def ui_opportunity_status(opp_id: int, status: str = Form(...), note: str = Form(""),
                          session: Session = Depends(get_session)):
    from .services import intelligence as I
    try:
        I.set_opportunity_status(session, opp_id, status, _opt(note))
        msg = f"Opportunity {opp_id} is now {status}"
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back("/opportunities", msg)


OPP_FORM_TEXT = ("target_audience", "audience_problem", "competitor_coverage", "owned_coverage", "content_gap",
                 "content_angle", "market_relevance", "evidence_limitations", "hypothesis", "recommendation")


def _form_evidence(text: str) -> list[dict]:
    """References as kind:ref, optionally kind:ref:link, one per line or separated by spaces or commas
    (e.g. "video:abc12345678 keyword_evidence:4"). Creators type them on one line as often as on several;
    before, a second reference on the same line was read as the first one's link."""
    out = []
    for token in re.split(r"[\s,;]+", (text or "").strip()):
        if not token:
            continue
        parts = token.split(":", 2)
        if len(parts) < 2 or not parts[0].strip() or not parts[1].strip():
            raise ValueError(f"evidence {token!r}: write it as kind:number, e.g. audience_question:12 or video:VIDEO_ID")
        out.append({"kind": parts[0].strip(), "ref": parts[1].strip(),
                    "source_url": parts[2].strip() if len(parts) > 2 and parts[2].strip() else None})
    return out


@router.post("/ui/opportunities")
async def ui_create_opportunity(request: Request, session: Session = Depends(get_session)):
    """The owner records an opportunity from the dashboard; the same checks as the CLI and MCP apply."""
    from .services import intelligence as I
    f = await request.form()
    v = {k: _opt(str(f.get(k) or "")) for k in (*OPP_FORM_TEXT, "title", "group", "search_intent", "channel")}
    try:
        o = I.create_opportunity(
            session, title=v["title"] or "", group=v["group"], topic_id=_opt_int(f.get("topic_id"), "topic"),
            problem_note_id=_opt_int(f.get("problem_note_id"), "audience problem note"),
            saved_brief_id=_opt_int(f.get("saved_brief_id"), "saved brief"),
            evidence=_form_evidence(str(f.get("evidence") or "")), search_intent=v["search_intent"],
            target_channel=v["channel"], created_by="user", **{k: v[k] for k in OPP_FORM_TEXT})
        session.commit()
        return _back(f"/opportunities/{o.id}", f"Saved opportunity {o.id}: {I.opportunity_support(o)['label']}")
    except Exception as exc:
        session.rollback()
        # Keep what was typed so a failed save never makes the creator start again.
        typed = {f"f_{k}": str(val)[:1000] for k, val in f.items() if str(val).strip() or k == "group"}
        return _back("/opportunities?" + urlencode(typed), f"Not saved: {exc}. Your entries are kept below.")


@router.post("/ui/opportunities/{opp_id}/edit")
async def ui_edit_opportunity(request: Request, opp_id: int, session: Session = Depends(get_session)):
    """Edit the own-words fields, search intent, brief link or evidence. Each change goes into the history."""
    from .services import intelligence as I
    f = await request.form()
    fields = {k: str(f.get(k) or "") for k in ("title", *OPP_FORM_TEXT) if k in f}
    try:
        ev = str(f.get("evidence") or "")
        I.update_opportunity(session, opp_id, note=_opt(str(f.get("note") or "")),
                             evidence=_form_evidence(ev) if ev.strip() else None,
                             search_intent=_opt(str(f.get("search_intent") or "")),
                             saved_brief_id=_opt_int(f.get("saved_brief_id"), "saved brief"), **fields)
        session.commit()
        msg = f"Opportunity {opp_id} updated"
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/opportunities/{opp_id}", msg)


@router.get("/research-workflow", response_class=HTMLResponse)
def research_workflow_page(request: Request, phrase: str = "", group: str = "global", market: str = "",
                           session: Session = Depends(get_session)):
    from .services import groups as G
    from .services import intelligence as I
    result, error = None, None
    if phrase.strip():
        try:
            result = I.research_workflow(session, phrase, group=group or "global", region_code=_opt(market))
        except Exception as exc:
            error = str(exc)
    return _page(request, "research_workflow.html", {"phrase": phrase, "group": group or "global",
                                                     "market": market, "result": result, "error": error,
                                                     "groups": [g.slug for g in G.list_groups(session)]}, session)


@router.get("/keyword-evidence", response_class=HTMLResponse)
def keyword_evidence_page(request: Request, phrase: str = "", session: Session = Depends(get_session)):
    from .models import KEYWORD_SOURCE_TYPES, SEARCH_INTENTS
    from .services import intelligence as I
    grp = _scope(request, session)
    data = I.list_keyword_evidence(session, phrase=phrase.strip() or None,
                                   group=grp.slug if grp is not None else None)
    # A save that failed comes back with what was typed (f_* query values), so nothing has to be retyped.
    form = {k[2:]: v[:500] for k, v in request.query_params.items() if k.startswith("f_")}
    return _page(request, "keyword_evidence.html", {"data": data, "phrase": phrase, "form": form,
                                                    "source_types": I.SOURCE_TYPE_TEXT,
                                                    "intents": SEARCH_INTENTS,
                                                    "type_keys": KEYWORD_SOURCE_TYPES}, session)


@router.get("/keyword-lists", response_class=HTMLResponse)
def keyword_lists_page(request: Request, list: str = "", compare: str = "", session: Session = Depends(get_session)):
    from .models import KEYWORD_KINDS, SEARCH_INTENTS
    from .services import intelligence as I
    grp = _scope(request, session)
    lists = I.list_keyword_lists(session, group=grp.slug if grp is not None else "all")
    current, cmp, error = None, None, None
    try:
        if list:
            current = I.keyword_list_dict(session, I.get_keyword_list(session, list))
            if compare:
                cmp = I.compare_keyword_lists(session, list, compare)
    except Exception as exc:
        error = str(exc)
    return _page(request, "keyword_lists.html", {"lists": lists, "current": current, "cmp": cmp, "error": error,
                                                 "kinds": KEYWORD_KINDS, "intents": SEARCH_INTENTS,
                                                 "group_slugs": [g.slug for g in G.list_groups(session)]}, session)


@router.post("/ui/keyword-lists")
def ui_new_keyword_list(name: str = Form(...), group: str = Form(""), market: str = Form(""),
                        language: str = Form(""), note: str = Form(""), session: Session = Depends(get_session)):
    from .services import intelligence as I
    try:
        kl = I.create_keyword_list(session, name, group=_opt(group), region_code=_opt(market),
                                   language=_opt(language), note=_opt(note))
        return _back(f"/keyword-lists?list={kl.id}", f"Created {kl.name}")
    except Exception as exc:
        session.rollback()
        return _back("/keyword-lists", str(exc))


@router.post("/ui/keyword-lists/{list_id}/add")
def ui_add_keywords(list_id: int, phrases: str = Form(...), kind: str = Form("seed"), cluster: str = Form(""),
                    intent: str = Form("unknown"), source: str = Form(""), session: Session = Depends(get_session)):
    from .services import intelligence as I
    try:
        r = I.add_keywords(session, list_id, [p for p in phrases.splitlines()], kind=kind, cluster=_opt(cluster),
                           search_intent=intent, source=_opt(source))
        msg = f"Added {len(r['added'])}" + (f", {len(r['already_in_list'])} already there" if r["already_in_list"] else "")
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/keyword-lists?list={list_id}", msg)


@router.post("/ui/keyword-lists/{list_id}/remove")
def ui_remove_keyword(list_id: int, phrase: str = Form(...), session: Session = Depends(get_session)):
    from .services import intelligence as I
    try:
        msg = "Removed" if I.remove_keyword(session, list_id, phrase) else "Not in the list"
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/keyword-lists?list={list_id}", msg)


@router.post("/ui/keyword-evidence")
def ui_add_keyword_evidence(phrase: str = Form(...), source_type: str = Form(...), observation: str = Form(...),
                            source_url: str = Form(""), source_name: str = Form(""), value_text: str = Form(""),
                            search_intent: str = Form("unknown"), group: str = Form(""),
                            region_code: str = Form(""), language: str = Form(""), observed_on: str = Form(""),
                            session: Session = Depends(get_session)):
    from datetime import date as _date

    from .services import intelligence as I
    try:
        r = I.record_keyword_evidence(session, phrase, source_type=source_type, observation=observation,
                                      group=_opt(group), region_code=_opt(region_code), language=_opt(language),
                                      source_name=_opt(source_name), value_text=_opt(value_text),
                                      search_intent=search_intent, source_url=_opt(source_url),
                                      observed_on=_date.fromisoformat(observed_on) if observed_on else None)
        msg = f"Saved evidence #{r.id}"
    except Exception as exc:
        session.rollback()
        msg = _evidence_error_text(str(exc))
        typed = {"phrase": phrase, "source_type": source_type, "observation": observation, "source_url": source_url,
                 "source_name": source_name, "value_text": value_text, "search_intent": search_intent,
                 "group": group, "region_code": region_code, "language": language, "observed_on": observed_on}
        return _back("/keyword-evidence?" + urlencode({f"f_{k}": v[:500] for k, v in typed.items() if v}), msg)
    return _back("/keyword-evidence", msg)


def _evidence_error_text(raw: str) -> str:
    """Plain wording for the evidence form; the service keeps its exact field names for the CLI and tests."""
    if "source_url" in raw:
        return ("Not saved: add a link to the source (every source except your own YouTube Analytics needs one, "
                "so the evidence can be checked later). Your entries are kept below.")
    if "gives no demand figure" in raw:
        return ('Not saved: this source type gives no figure, so leave "figure exactly as shown" empty. '
                "Your entries are kept below.")
    return f"Not saved: {raw}. Your entries are kept below."


@router.post("/ui/briefs/{brief_id}/review")
def ui_review_brief(brief_id: int, status: str = Form(...), note: str = Form(""),
                    session: Session = Depends(get_session)):
    from .services.research_workflow import review_brief
    try:
        review_brief(session, brief_id, status, _opt(note))
        msg = f"Marked {status}"
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/briefs/{brief_id}", msg)


@router.get("/keywords", response_class=HTMLResponse)
def keywords(request: Request, phrase: str = "", market: str = "", seed: str = "",
             session: Session = Depends(get_session)):
    from .services import intelligence as I
    from .services.providers import providers_status
    grp = _scope(request, session)
    stmt = select(DiscoveryQuery).order_by(DiscoveryQuery.created_at.desc())
    if grp is not None:
        stmt = stmt.where(DiscoveryQuery.group_id == grp.id)
    lookup, lookup_error = None, None
    if phrase.strip():
        try:
            lookup = I.keyword_research(session, phrase, group=grp.slug if grp is not None else None,
                                        region_code=_opt(market))
        except Exception as exc:
            lookup_error = str(exc)
    try:
        providers = providers_status(get_settings(), session)["items"]
    except Exception:  # the page still works if the status check can't run
        providers = []
    queries = session.scalars(stmt).all()
    from .services import keyword_suggestions as KS
    seed_in = " ".join((seed or "").split())[:300]
    kw_seed = seed_in or current_research_input(request)
    suggestions, suggest_error = None, None
    try:
        suggestions = KS.suggest(session, kw_seed, scope=grp)
    except ValueError as exc:
        suggest_error = str(exc)
    saved_texts = {(q.query_text or "").strip().lower() for q in queries}
    resp = _page(request, "keywords.html", {
        "queries": queries, "suggestions": suggestions, "suggest_error": suggest_error,
        "seed_from": "typed" if seed_in else ("research" if kw_seed else ""),
        "quick_seeds": KS.quick_seeds(session, grp), "saved_texts": saved_texts,
        "niches": niche_names(session), "schedules": SCHEDULES, "market_groups": MARKET_GROUPS,
        "market_searches": market_search_texts(session), "phrase": phrase, "market": market,
        "lookup": lookup, "lookup_error": lookup_error, "providers": providers,
        "source_text": I.SOURCE_TYPE_TEXT}, session)
    if seed_in and suggestions is not None and suggest_error is None:
        remember_research_input(resp, request, seed_in)
    return resp


@router.post("/ui/keywords/suggestion/feedback")
def ui_keyword_suggestion_feedback(request: Request, phrase: str = Form(...), action: str = Form(...),
                                   seed: str = Form(""), session: Session = Depends(get_session)):
    from .services import keyword_suggestions as KS
    back = "/keywords" + (f"?seed={quote(seed[:300])}" if seed else "")
    try:
        KS.set_feedback(session, _scope(request, session), phrase, action)
        session.commit()
    except ValueError as exc:
        session.rollback()
        return _back(back, str(exc))
    words = {"relevant": "marked relevant", "not_relevant": "hidden as not relevant",
             "clear": "shown again"}[action]
    return _back(back, f'"{phrase}" {words}')


@router.post("/ui/keywords/suggestion/save")
def ui_keyword_suggestion_save(request: Request, phrase: str = Form(...), list_id: str = Form(""),
                               new_list: str = Form(""), kind: str = Form("related"), source: str = Form(""),
                               seed: str = Form(""), session: Session = Depends(get_session)):
    from .services import keyword_suggestions as KS
    back = "/keywords" + (f"?seed={quote(seed[:300])}" if seed else "")
    try:
        kl, added = KS.save_to_list(session, phrase, group=_scope(request, session),
                                    list_id=int(list_id) if list_id.strip().isdigit() else None,
                                    new_list=new_list, kind=kind, source=source[:128])
        session.commit()
    except Exception as exc:
        session.rollback()
        return _back(back, f"Could not save: {exc}")
    return _back(back, f'"{phrase}" ' + (f"saved to {kl.name}" if added else f"is already in {kl.name}"))


@router.get("/keywords/markets", response_class=HTMLResponse)
def markets_page(request: Request, text: str = "", lang: str = "en", group: str = "",
                 session: Session = Depends(get_session)):
    if not text.strip():
        return _back("/keywords", "Pick a search to compare across markets")
    try:
        cmp = compare_markets(session, text, lang or None, group=group or None)
    except InvalidQuery as exc:
        return _back("/keywords", str(exc))
    if not cmp.markets:
        return _back("/keywords", f"No stored search \"{text}\" ({lang or 'any language'})")
    return _page(request, "markets.html", {"cmp": cmp, "market_name": market_name,
                                           "cost": search_cost(len(cmp.markets))}, session)


def _sbs_url(ids) -> str:
    return "/keywords/side-by-side?" + "&".join(f"ids={i}" for i in ids)


@router.get("/keywords/side-by-side", response_class=HTMLResponse)
def side_by_side_page(request: Request, ids: list[str] = Query([]), session: Session = Depends(get_session)):
    try:
        sbs = compare_queries(session, ids)
    except InvalidQuery as exc:
        return _back("/keywords", str(exc))
    if len(sbs.columns) < 2:
        return _back("/keywords", "Those searches no longer exist")
    return _page(request, "side_by_side.html", {"sbs": sbs, "describe": describe_query,
                                                "ids": [m.query.id for m in sbs.columns]}, session)


@router.get("/keywords/{query_id}", response_class=HTMLResponse)
def keyword_page(request: Request, query_id: int, session: Session = Depends(get_session)):
    q = session.get(DiscoveryQuery, query_id)
    if q is None:
        return _back("/keywords", "Query not found")
    hits = hits_for_query(session, query_id)
    chans = {c.youtube_channel_id: c for c in session.scalars(select(Channel).where(
        Channel.youtube_channel_id.in_({h.youtube_channel_id for h in hits})))}
    return _page(request, "keyword.html", {"qr": q, "hits": hits, "chans": chans}, session)


@router.get("/trends", response_class=HTMLResponse)
def trends(request: Request, niche: str = "", session: Session = Depends(get_session)):
    """Dated list of what the owner's own searches returned. With a group picked, only that group's
    searches; under All research each row names its group (rows are listed, never added up)."""
    grp = _scope(request, session)
    stmt = select(DiscoveryHit).join(DiscoveryQuery)
    if grp is not None:
        stmt = stmt.where(DiscoveryQuery.group_id == grp.id)
    stmt = stmt.where(*_in_range(DiscoveryHit.video_published_at, _date_range(request)))
    if niche:
        stmt = stmt.join(Niche, DiscoveryQuery.niche_id == Niche.id).where(Niche.name == niche)
    hits = session.scalars(stmt.order_by(DiscoveryHit.video_published_at.desc()).limit(200)).all()
    seen, rows = set(), []
    for h in hits:
        if h.youtube_video_id not in seen:
            seen.add(h.youtube_video_id)
            rows.append(h)
    names = {g.id: g.name for g in G.list_groups(session)}
    return _page(request, "trends.html", {"rows": rows, "niche": niche, "niches": niche_names(session),
                                          "group_names": names}, session)


def _notes_in_group(session: Session, notes, grp) -> list:
    """Notes about a channel or topic of this research group, plus general notes (they belong to no group).
    A note about a channel of another group never shows here."""
    vid_ids = [n.subject_id for n in notes if n.subject_type == "video" and n.subject_id]
    video_channel = dict(session.execute(select(Video.id, Video.channel_id)
                                         .where(Video.id.in_(vid_ids))).all()) if vid_ids else {}
    ch_ids = [n.subject_id for n in notes if n.subject_type == "channel" and n.subject_id]
    links = G.links_of(session, set(ch_ids) | set(video_channel.values()))
    topic_ids = [n.subject_id for n in notes if n.subject_type == "topic" and n.subject_id]
    topic_group = dict(session.execute(select(ResearchTopic.id, ResearchTopic.group_id)
                                       .where(ResearchTopic.id.in_(topic_ids))).all()) if topic_ids else {}
    out = []
    for n in notes:
        if n.subject_type == "channel":
            if any(l.group_id == grp.id for l in links.get(n.subject_id, [])):
                out.append(n)
        elif n.subject_type == "video":
            if any(l.group_id == grp.id for l in links.get(video_channel.get(n.subject_id), [])):
                out.append(n)
        elif n.subject_type == "topic":
            if topic_group.get(n.subject_id) == grp.id:
                out.append(n)
        elif n.subject_type == "general":
            out.append(n)
    return out


@router.get("/saved", response_class=HTMLResponse)
def saved(request: Request, kind: str = "", session: Session = Depends(get_session)):
    grp = _scope(request, session)
    stmt = select(ResearchNote).order_by(ResearchNote.created_at.desc())
    if kind:
        stmt = stmt.where(ResearchNote.kind == kind)
    stmt = stmt.where(*_in_range(ResearchNote.created_at, _date_range(request)))
    notes = session.scalars(stmt.limit(500)).all()
    if grp is not None:
        notes = _notes_in_group(session, notes, grp)
    return _page(request, "saved.html", {"notes": notes, "kind": kind,
                                         "note_kinds": NOTE_KINDS}, session)


@router.get("/creative", response_class=HTMLResponse)
def creative(request: Request, session: Session = Depends(get_session)):
    grp = _scope(request, session)
    stmt = select(Channel).where(Channel.classification.in_(REFERENCE_GROUPS), Channel.is_owned.is_(False))
    if grp is not None:
        stmt = stmt.where(G.in_group(grp, ("reference",)))
    chans = [c for c in session.scalars(stmt.order_by(Channel.classification, Channel.title))
             if not G.is_owners_channel(c)]
    vids = {c.id: session.scalars(select(Video).where(Video.channel_id == c.id)
                                  .order_by(Video.published_at.desc()).limit(24)).all() for c in chans}
    return _page(request, "creative.html", {"chans": chans, "vids": vids,
                                            "profiles": {c.id: get_profile(session, c.id) for c in chans}}, session)


@router.get("/reports", response_class=HTMLResponse)
def reports(request: Request, session: Session = Depends(get_session)):
    grp = _scope(request, session)
    rows = session.scalars(select(Report).where(*_in_range(Report.created_at, _date_range(request)))
                           .order_by(Report.created_at.desc()).limit(300)).all()
    if grp is not None:
        rows = [r for r in rows if _report_group(r) in (grp.slug, None)]
    return _page(request, "reports.html", {
        "reports": rows[:100], "report_group": _report_group,
        "types": {k: v for k, v in REPORT_TYPES.items() if k != "topic"}}, session)


@router.get("/reports/{report_id}", response_class=HTMLResponse)
def report_page(request: Request, report_id: int, session: Session = Depends(get_session)):
    r = session.get(Report, report_id)
    if r is None:
        return _back("/reports", "Report not found (reports older than 30 days are deleted)")
    return _page(request, "report.html", {"r": r, "body": render_markdown(r.body_markdown)}, session)


@router.get("/automation", response_class=HTMLResponse)
def automation(request: Request, session: Session = Depends(get_session)):
    s = get_settings()
    return _page(request, "automation.html", {
        "scheduled": session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.schedule != "manual")
                                     .order_by(DiscoveryQuery.schedule, DiscoveryQuery.query_text)).all(),
        "jobs": session.scalars(select(ResearchJob).where(*_in_range(ResearchJob.started_at, _date_range(request)))
                                .order_by(ResearchJob.id.desc()).limit(50)).all(), "s": s,
    }, session)


@router.get("/quota", response_class=HTMLResponse)
def quota_page(request: Request, session: Session = Depends(get_session)):
    q = build_quota()
    return _page(request, "quota.html", {
        "today": {b: {"used": q.used_today(b), "budget": q.budgets[b]} for b in q.budgets},
        "rows": session.scalars(select(QuotaUsage).where(*_in_range(QuotaUsage.quota_day, _date_range(request), True))
                                .order_by(QuotaUsage.quota_day.desc(), QuotaUsage.endpoint).limit(300)).all(),
        "costs": q.costs}, session)


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, session: Session = Depends(get_session)):
    from .version import code_version, schema_version
    return _page(request, "settings.html", {"s": get_settings(), "code_version": code_version(),
                                            "schema_version": schema_version(session)}, session)


PRIVACY_VERSION = "2026-12-19.1"  # bump whenever privacy.html changes in substance: owner re-accepts
PRIVACY_KEY = "privacy_policy_accepted"


def privacy_accepted(session: Session) -> str | None:
    """Acceptance time if the current policy version was agreed to, else None."""
    row = session.get(AppSetting, PRIVACY_KEY)
    if row and row.value and row.value.startswith(PRIVACY_VERSION + "|"):
        return row.value.split("|", 1)[1]
    return None


@router.get("/privacy", response_class=HTMLResponse)
def privacy_page(request: Request, session: Session = Depends(get_session)):
    if getattr(request.state, "tester", False):
        # A tester gets a policy written for them: no host file paths or settings, and their own cookie consent.
        from .services.tester_access import PRIVACY_COOKIE
        return _page(request, "privacy_tester.html", {"accepted": request.cookies.get(PRIVACY_COOKIE) == PRIVACY_VERSION,
                                                      "version": PRIVACY_VERSION}, session)
    return _page(request, "privacy.html", {"accepted": privacy_accepted(session), "version": PRIVACY_VERSION},
                 session)


@router.post("/ui/suggestions/add")
def ui_suggestions_add(ids: list[str] = Form([]), session: Session = Depends(get_session)):
    if not ids:
        return _back("/suggestions", "Nothing chosen.")
    client = build_client() if get_settings().youtube_api_key else None
    added, problems = approve_suggestions(session, client, ids)
    parts = []
    if added:
        parts.append(f"Added {len(added)}: " + ", ".join(added[:6]) + (" …" if len(added) > 6 else ""))
    if problems:
        parts.append(f"{len(problems)} not added: " + "; ".join(problems[:3]))
    return _back("/suggestions", ". ".join(parts) or "Those were already added.")


@router.post("/ui/suggestions/hide")
def ui_suggestions_hide(ids: list[str] = Form([]), undo: str = Form(""), session: Session = Depends(get_session)):
    hidden = hidden_ids(session)
    hidden = hidden - set(ids) if undo else hidden | set(ids)
    set_hidden(session, hidden)
    return _back("/suggestions" + ("?show_hidden=1" if undo else ""), "Shown again." if undo else "Hidden.")


@router.get("/niches", response_class=HTMLResponse)
def niches_page(request: Request, q: str = "", status: str = "", sort: str = "order", disabled: str = "",
                family: str = "", language: str = "", fresh: str = "",
                session: Session = Depends(get_session)):
    """Explore Niches: the category library with what stored research shows for each. Reads stored rows only."""
    from .services import niche_insights as NI
    grp = _scope(request, session)
    q = (q or "").strip()[:100]
    status = status if status in NR.STATUS_FILTERS else ""
    sort = sort if sort in NR.SORTS else "order"
    families = NR.family_names(NR.load_categories(session))
    family = family if family in families else ""
    language = "".join(ch for ch in (language or "").strip().lower() if ch.isalnum() or ch == "-")[:16]
    fresh = fresh if fresh in NR.FRESH_TEXT else ""
    cards = NR.explore(session, grp, q=q, status=status, sort=sort, show_disabled=bool(disabled),
                       family=family, language=language, freshness=fresh)
    return _page(request, "niches.html", {
        "cards": cards, "n_researched": sum(1 for k in cards if k.status == NR.STATUS_RESEARCHED),
        "f": {"q": q, "status": status, "sort": sort, "disabled": bool(disabled), "family": family,
              "language": language, "fresh": fresh},
        "families": families, "fresh_text": NR.FRESH_TEXT, "ev": NI.label,
        "sorts": NR.SORTS, "status_filters": NR.STATUS_FILTERS, "status_text": NR.STATUS_TEXT}, session)


@router.get("/niches/methodology", response_class=HTMLResponse)
def niches_methodology_page(request: Request, session: Session = Depends(get_session)):
    """How Explore Niches works: sources, mapping rules, evidence labels, freshness, competition rules and
    what is never shown. Static text plus the app's own constants."""
    from .services import niche_insights as NI
    from .services import niche_refresh as NF
    return _page(request, "niche_methodology.html", {
        "labels": NI.LABELS, "rules": NI.RULES, "levels": NI.LEVELS, "unavailable": NI.UNAVAILABLE_ITEMS,
        "stale_days": NR.STALE_DAYS, "families": NR.FAMILIES, "own_family": NR.OWN_FAMILY,
        "schedule_text": NF.SCHEDULE_TEXT, "bands": NI.SUB_BANDS, "help": ""}, session)


def _research_elsewhere(session: Session, cat, grp) -> list:
    """Other research groups that hold stored research for this category, when the chosen group has none.
    Without it the page said "Not researched yet" for a niche researched in another group."""
    if grp is None:
        return []
    return [g for g in G.list_groups(session)
            if g.id != grp.id and NR.build_card(session, cat, g).status == "researched"]


@router.get("/niches/{slug}", response_class=HTMLResponse)
def niche_page(request: Request, slug: str, session: Session = Depends(get_session)):
    cat = NR.get_category(session, slug)
    if cat is None:
        return _back("/niches", "That category doesn't exist (it may have been deleted).")
    from .services import niche_insights as NI
    grp = _scope(request, session)
    card = NR.build_card(session, cat, grp)
    ov = NI.overview(session, cat, grp)
    elsewhere = _research_elsewhere(session, cat, grp) if card.status != "researched" else []
    return _page(request, "niche.html", {"c": cat, "k": card, "sub_text": NR.format_sub_niches(cat),
                                         "elsewhere": elsewhere,
                                         "status_text": NR.STATUS_TEXT, "ov": ov, "ev": NI.label,
                                         "fresh_text": NR.FRESH_TEXT,
                                         "families": NR.family_names(NR.load_categories(session)),
                                         "help": ""}, session)


@router.get("/niches/{slug}/channels", response_class=HTMLResponse)
def niche_channels_page(request: Request, slug: str, q: str = "", sub: str = "", min_subs: str = "",
                        max_subs: str = "", created_after: str = "", created_before: str = "", language: str = "",
                        country: str = "", min_views: str = "", max_views: str = "", min_videos: str = "",
                        max_videos: str = "", sort: str = "found", page: int = 1, fmt: str | None = None,
                        session: Session = Depends(get_session)):
    """Every channel the category's saved searches found, as a table of stored raw YouTube values."""
    from .services import languages as LANGS
    from .services import niche_tables as NT
    cat = NR.get_category(session, slug)
    if cat is None:
        return _back("/niches", "That category doesn't exist (it may have been deleted).")
    sort = sort if sort in NT.CHANNEL_SORTS else "found"
    f = {"q": q.strip()[:100], "sub": sub.strip()[:60], "min_subs": min_subs.strip()[:15],
         "max_subs": max_subs.strip()[:15], "created_after": created_after.strip()[:10],
         "created_before": created_before.strip()[:10], "language": language.strip()[:60],
         "country": country.strip()[:40], "min_views": min_views.strip()[:18], "max_views": max_views.strip()[:18],
         "min_videos": min_videos.strip()[:10], "max_videos": max_videos.strip()[:10], "sort": sort,
         "fmt": FMT.parse_filter(fmt, session) or "all"}
    try:
        table = NT.niche_channels(session, cat, _scope(request, session), q=f["q"], sub_niche=f["sub"],
                                  min_subs=f["min_subs"], max_subs=f["max_subs"], created_after=f["created_after"],
                                  created_before=f["created_before"], language=f["language"], sort=sort, page=page,
                                  country=f["country"], min_views=f["min_views"], max_views=f["max_views"],
                                  min_videos=f["min_videos"], max_videos=f["max_videos"],
                                  fmt="" if f["fmt"] == "all" else f["fmt"])
    except NT.TableError as exc:
        return _back(f"/niches/{cat.slug}/channels", str(exc))
    keep = [(k, v) for k, v in f.items() if v and k not in ("sort", "fmt") or (k == "sort" and v != "found")
            or (k == "fmt" and v != FMT.parse_filter(None, session) and v)]
    grp = _scope(request, session)
    elsewhere = _research_elsewhere(session, cat, grp) if not table.n_queries else []
    return _page(request, "niche_channels.html", {
        "c": cat, "t": table, "f": f, "sorts": NT.CHANNEL_SORTS, "keep": keep,
        "lang_rtl": LANGS.is_rtl, "elsewhere": elsewhere,
        "formats": FMT.formats_of(session, [r.channel.id for r in table.rows])}, session)


@router.get("/niches/{slug}/videos", response_class=HTMLResponse)
def niche_videos_page(request: Request, slug: str, window: str = "7d", start: str = "", end: str = "",
                      sort: str = "newest", sub: str = "", language: str = "", min_views: str = "",
                      max_views: str = "", min_minutes: str = "", max_minutes: str = "", length: str = "",
                      country: str = "", fmt: str | None = None, session: Session = Depends(get_session)):
    """Niche Video Lab: videos the category's saved searches found, by publish date, with stored statistics."""
    from .services import niche_tables as NT
    cat = NR.get_category(session, slug)
    if cat is None:
        return _back("/niches", "That category doesn't exist (it may have been deleted).")
    window = window if window in NT.VIDEO_WINDOWS else "7d"
    sort = sort if sort in NT.VIDEO_SORTS else "newest"
    rows, error = [], None
    vf = {"min_views": min_views.strip()[:18], "max_views": max_views.strip()[:18],
          "min_minutes": min_minutes.strip()[:6], "max_minutes": max_minutes.strip()[:6],
          "length": length if length in NT.VIDEO_LENGTHS else "", "country": country.strip()[:40],
          "fmt": FMT.parse_filter(fmt, session)}
    try:
        rows = NT.niche_videos(session, cat, _scope(request, session), window=window, start=start, end=end,
                               sort=sort, sub_niche=sub.strip()[:60], language=language.strip()[:60], **vf)
    except (NT.TableError, ValueError) as exc:
        error = str(exc)
    return _page(request, "niche_videos.html", {
        "c": cat, "rows": rows, "error": error, "window": window, "start": start[:10], "end": end[:10],
        "sort": sort, "sub": sub.strip()[:60], "language": language.strip()[:60],
        "windows": NT.VIDEO_WINDOWS, "sorts": NT.VIDEO_SORTS, "vf": vf | {"fmt": vf["fmt"] or "all"},
        "lengths": NT.VIDEO_LENGTHS, "formats": FMT.formats_of(session, [r.channel.id for r in rows])}, session)


@router.get("/niches/{slug}/ideas", response_class=HTMLResponse)
def niche_ideas_page(request: Request, slug: str, session: Session = Depends(get_session)):
    """Keywords, content opportunities and creative references for one niche, from stored data only."""
    from .services import niche_ideas as NI
    cat = NR.get_category(session, slug)
    if cat is None:
        return _back("/niches", "That category doesn't exist (it may have been deleted).")
    grp = _scope(request, session)
    ideas = NI.niche_ideas(session, cat, grp)
    return _page(request, "niche_ideas.html", {
        "c": cat, "i": ideas, "grp": grp, "evidence": NI.EVIDENCE_TEXT, "opp_text": NI.OPPORTUNITY_TEXT}, session)


@router.get("/niches/{slug}/refresh", response_class=HTMLResponse)
def niche_refresh_page(request: Request, slug: str, session: Session = Depends(get_session)):
    """Milestone G: how fresh one niche's research is, what a refresh would cost, and its run history."""
    from .services import niche_refresh as NF
    cat = NR.get_category(session, slug)
    if cat is None:
        return _back("/niches", "That category doesn't exist (it may have been deleted).")
    grp = _scope(request, session)
    plan = NF.refresh_plan(session, cat, grp, get_settings())
    return _page(request, "niche_refresh.html", {
        "c": cat, "p": plan, "grp": grp, "schedules": NF.SCHEDULES, "schedule_text": NF.SCHEDULE_TEXT,
        "now": datetime.now(timezone.utc)}, session)


@router.post("/ui/niches/{slug}/schedule")
def ui_niche_schedule(request: Request, slug: str, schedule: str = Form(...), session: Session = Depends(get_session)):
    from .services import niche_refresh as NF
    back = f"/niches/{slug}/refresh"
    cat = NR.get_category(session, slug)
    if cat is None:
        return _back("/niches", "That category no longer exists.")
    try:
        n = NF.set_schedule(session, cat, _scope(request, session), schedule)
    except ValueError as exc:
        return _back(back, str(exc))
    return _back(back, f"Schedule set to {NF.SCHEDULE_TEXT[schedule].lower()} on {n} saved search"
                       f"{'' if n == 1 else 'es'}. Nothing ran and no quota was used.")


@router.post("/ui/niches/{slug}/run")
def ui_niche_run(request: Request, slug: str, confirm: str = Form(""), session: Session = Depends(get_session)):
    """Run this niche's runnable saved searches once, only after the owner ticks the quota confirmation."""
    from .services import niche_refresh as NF
    back = f"/niches/{slug}/refresh"
    cat = NR.get_category(session, slug)
    if cat is None:
        return _back("/niches", "That category no longer exists.")
    plan = NF.refresh_plan(session, cat, _scope(request, session), get_settings())
    ids = NF.runnable_ids(plan)
    if not ids:
        return _back(back, "Nothing to run: every saved search of this niche ran in the last 20 hours or is "
                           "turned off. No quota was used.")
    if not plan.estimate.fits:
        return _back(back, "Not run: the estimate is more than the quota left today. No quota was used.")
    if not confirm:
        return _back(back, "Not run: tick the box that confirms the quota estimate first. No quota was used.")
    return _run_queries(session, ids, back)


@router.post("/ui/niches/save")
def ui_niche_save(slug: str = Form(""), name: str = Form(""), description: str = Form(""), seeds: str = Form(""),
                  sub_niches: str = Form(""), family: str = Form(""), session: Session = Depends(get_session)):
    try:
        cat = NR.save_category(session, name=name, description=description, seeds=seeds,
                               sub_niches=sub_niches, slug=slug.strip() or None,
                               family=family.strip() or None)
    except NR.NicheRadarError as exc:
        return _back(f"/niches/{quote(slug.strip())}" if slug.strip() else "/niches", str(exc))
    return _back(f"/niches/{cat.slug}", f"Saved category: {cat.name}.")


@router.post("/ui/niches/{slug}/toggle")
def ui_niche_toggle(slug: str, session: Session = Depends(get_session)):
    cat = NR.get_category(session, slug)
    if cat is None:
        return _back("/niches", "That category no longer exists.")
    cat = NR.set_enabled(session, slug, not cat.enabled)
    return _back(f"/niches/{slug}", f"{cat.name} is {'on' if cat.enabled else 'turned off'}.")


@router.post("/ui/niches/{slug}/move")
def ui_niche_move(slug: str, direction: str = Form("up"), session: Session = Depends(get_session)):
    try:
        NR.move(session, slug, "up" if direction == "up" else "down")
    except NR.NicheRadarError as exc:
        return _back("/niches", str(exc))
    return _back("/niches", "Order saved.")


@router.post("/ui/niches/{slug}/delete")
def ui_niche_delete(slug: str, session: Session = Depends(get_session)):
    try:
        NR.delete_category(session, slug)
    except NR.NicheRadarError as exc:
        return _back(f"/niches/{slug}", str(exc))
    return _back("/niches", "Category deleted. Its saved searches and stored results were kept.")


@router.post("/ui/niches/restore")
def ui_niche_restore(session: Session = Depends(get_session)):
    n = NR.restore_defaults(session)
    return _back("/niches", f"Added back {n} suggested categor{'y' if n == 1 else 'ies'}." if n
                 else "All suggested categories are already there.")


@router.post("/ui/niches/{slug}/research")
def ui_niche_research(request: Request, slug: str, seed: str = Form(""), region: str = Form(""),
                      language: str = Form(""), session: Session = Depends(get_session)):
    """Save one seed as a search under this niche (and the chosen research group). Runs nothing: no quota."""
    cat = NR.get_category(session, slug)
    if cat is None:
        return _back("/niches", "That category no longer exists.")
    if not NR.seed_belongs(cat, seed):
        return _back(f"/niches/{slug}", "That search isn't one of this category's seeds. Edit the category to add it.")
    grp = _scope(request, session)
    try:
        q, created = add_query(session, seed, niche=cat.name, region_code=_opt(region), relevance_language=_opt(language),
                               group=grp.slug if grp is not None else None)
    except InvalidQuery as exc:
        return _back(f"/niches/{slug}", str(exc))
    what = "Saved search" if created else "Already saved"
    return _back(f"/niches/{slug}", f'{what}: "{q.query_text}". Nothing ran yet; run it on Keyword Research '
                                    "(each search uses 1 of the 100 daily searches in your YouTube quota).")


@router.post("/ui/saved-filters/save")
def ui_saved_filter_save(name: str = Form(""), query: str = Form(""), session: Session = Depends(get_session)):
    """Save the Discover Channels filters that are on now under a name (app_settings, no migration)."""
    try:
        item = saved_filters.save_filter(session, name, query)
    except saved_filters.SavedFilterError as exc:
        return _back("/emerging?" + saved_filters.clean_query(query), str(exc))
    return _back("/emerging?" + item["query"], f"Saved filter: {item['name']}.")


@router.post("/ui/saved-filters/delete")
def ui_saved_filter_delete(name: str = Form(""), session: Session = Depends(get_session)):
    gone = saved_filters.delete_filter(session, name)
    return _back("/emerging", f"Deleted saved filter: {name.strip()[:60]}." if gone else "That saved filter was not found.")


@router.post("/ui/privacy/accept")
def ui_privacy_accept(session: Session = Depends(get_session)):
    row = session.get(AppSetting, PRIVACY_KEY) or AppSetting(key=PRIVACY_KEY)
    row.value = f"{PRIVACY_VERSION}|{utcnow().strftime('%Y-%m-%d %H:%M UTC')}"
    session.add(row)
    return _back("/start", "Privacy policy accepted. Start here: do the first step that isn't done yet.")


# ---- form handlers ---------------------------------------------------------------
@router.post("/ui/competitors")
def ui_add_competitor(url: str = Form(...), classification: str = Form("niche_competitor"),
                      niche_label: str = Form(""), group: str = Form(""), session: Session = Depends(get_session)):
    from .services.channels import add_external_channel
    target = "/creative" if classification in REFERENCE_GROUPS else "/competitors"
    try:
        grp = G.resolve_scope(session, group or None)
        ch, created = add_external_channel(session, build_client(), url, classification=classification,
                                           niche_label=_opt(niche_label), track=True)
        if grp is not None:
            G.link_channel(session, ch, grp, G.CLASSIFICATION_ROLE.get(classification, "competitor"),
                           reason="You added it on the Competitors page")
            session.commit()
        return _back(target, f"{'Added' if created else 'Updated'}: {ch.title} ({ch.youtube_channel_id})")
    except Exception as exc:
        session.rollback()
        return _back(target, f"Could not add channel: {exc}")


@router.post("/ui/channels/{channel_id}/classify")
def ui_classify(channel_id: int, classification: str = Form(...), back: str = Form(""), group: str = Form(""),
                reason: str = Form(""), session: Session = Depends(get_session)):
    try:
        ch = classify_channel(session, channel_id, classification, group=G.resolve_scope(session, group or None),
                              reason=_opt(reason))
        msg = f"{ch.title}: marked as {LABELS[classification].lower()}"
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(back or f"/channels/{channel_id}", msg)


@router.post("/ui/channels/{channel_id}/review")
def ui_review(channel_id: int, action: str = Form(...), back: str = Form(""), session: Session = Depends(get_session)):
    try:
        ch = review_channel(session, channel_id, action)
        msg = f"{ch.title}: {ch.tracking_status}"
        if action == "track":
            msg += (". Its recent uploads are collected in the next daily run, or press "
                    "\"Collect uploads now\" on its page.")
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(back or f"/channels/{channel_id}", msg)


@router.post("/ui/channels/{channel_id}/collect")
def ui_collect_one(channel_id: int, back: str = Form(""), session: Session = Depends(get_session)):
    """Collect one tracked (or owned) channel now: its statistics, recent uploads and their raw view counts."""
    from .services.collection import JobAlreadyRunning, collect_tracked_channels
    target = back or f"/channels/{channel_id}"
    ch = session.get(Channel, channel_id)
    if ch is None:
        return _back("/", "Channel not found")
    if not ch.is_enabled:
        return _back(target, f"{ch.title} isn't tracked. Press Track first; only tracked channels have their uploads collected.")
    s = get_settings()
    quota = build_quota(s)  # reads the same quota records the client writes
    try:
        before = quota.used_today()
        r = collect_tracked_channels(session, build_client(),
                                     recent_uploads=s.recent_uploads_per_channel,
                                     retention_days=s.snapshot_retention_days, channel_ids=[channel_id])
        spent = quota.used_today() - before
    except JobAlreadyRunning as exc:
        return _back(target, str(exc))
    except Exception as exc:
        session.rollback()
        return _back(target, f"Collection failed: {exc}")
    if r.status == "succeeded":
        return _back(target, f"Collected {r.videos_seen} recent uploads ({r.new_videos} new), "
                             f"{r.video_snapshots_added} raw view counts recorded. {spent} quota units used.")
    return _back(target, f"Collection {r.status}: " + "; ".join(r.errors[:3]))


@router.post("/ui/channels/{channel_id}/profile")
async def ui_profile(channel_id: int, request: Request, session: Session = Depends(get_session)):
    form = await request.form()
    try:
        upsert_profile(session, channel_id, **{k: str(form.get(k, "")) for k in PROFILE_FIELDS})
        msg = "Profile saved"
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/channels/{channel_id}", msg)


@router.post("/ui/relationships")
def ui_add_relationship(owned_channel_id: int = Form(...), other_channel_id: int = Form(...),
                        relationship_type: str = Form(...), note: str = Form(""),
                        session: Session = Depends(get_session)):
    try:
        add_relationship(session, owned_channel_id, other_channel_id, relationship_type, _opt(note))
        msg = "Relationship saved"
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/channels/{other_channel_id}", msg)


@router.post("/ui/relationships/{rel_id}/delete")
def ui_delete_relationship(rel_id: int, back: str = Form("/competitors"), session: Session = Depends(get_session)):
    removed = remove_relationship(session, rel_id)
    return _back(back, "Relationship removed" if removed else "Relationship not found (already removed?)")


@router.post("/ui/notes")
def ui_add_note(body: str = Form(...), subject_type: str = Form("general"), subject_id: str = Form(""),
                kind: str = Form("note"), source_url: str = Form(""), back: str = Form("/saved"),
                session: Session = Depends(get_session)):
    try:
        add_note(session, body, subject_type=subject_type, subject_id=_opt_int(subject_id, "subject id"),
                 kind=kind, source_url=_opt(source_url))
        msg = "Note saved"
    except Exception as exc:
        session.rollback()
        msg = str(exc)
    return _back(back, msg)


@router.post("/ui/queries")
def ui_add_query(query_text: str = Form(...), niche: str = Form(""), region_code: str = Form(""),
                 relevance_language: str = Form(""), published_within_days: str = Form(""),
                 max_results: int = Form(25), order: str = Form("relevance"), schedule: str = Form("manual"),
                 video_duration: str = Form("any"), run_now: str = Form(""), group: str = Form(""),
                 session: Session = Depends(get_session)):
    try:
        q, created = add_query(session, query_text, niche=_opt(niche), region_code=_opt(region_code),
                               group=G.resolve_scope(session, group or None),
                               relevance_language=_opt(relevance_language),
                               published_within_days=_opt_int(published_within_days, "Published within (days)") or None,
                               max_results=max_results, order=order, schedule=schedule,
                               video_duration=video_duration)
        session.commit()
    except Exception as exc:
        session.rollback()
        return _back("/keywords", f"Could not save query: {exc}")
    if run_now:
        return _run_queries(session, [q.id], f"/keywords/{q.id}")
    return _back("/keywords", f"{'Saved' if created else 'Already stored'}: \"{q.query_text}\"")


@router.post("/ui/queries/markets")
def ui_add_market_queries(query_text: str = Form(...), markets: list[str] = Form([]), niche: str = Form(""),
                          relevance_language: str = Form("en"), published_within_days: str = Form(""),
                          max_results: int = Form(25), order: str = Form("relevance"),
                          schedule: str = Form("manual"), run_now: str = Form(""),
                          session: Session = Depends(get_session)):
    try:
        if not markets:
            raise ValueError("pick at least one market")
        pairs = add_market_queries(
            session, query_text, markets, language=_opt(relevance_language), niche=_opt(niche),
            published_within_days=_opt_int(published_within_days, "Published within (days)") or None,
            max_results=max_results, order=order, schedule=schedule)
        session.commit()
    except Exception as exc:
        session.rollback()
        return _back("/keywords", f"Could not save searches: {exc}")
    q0 = pairs[0][0]
    back = f"/keywords/markets?text={quote(q0.query_text)}&lang={quote(q0.relevance_language or '')}"
    if run_now:
        return _run_queries(session, [q.id for q, _ in pairs], back)
    added = sum(1 for _, created in pairs if created)
    return _back(back, f"Saved \"{q0.query_text}\" for {len(pairs)} market(s), {added} new. "
                       f"Running them costs {search_cost(len(pairs))}.")


@router.post("/ui/queries/markets/run")
def ui_run_market_queries(text: str = Form(...), lang: str = Form("en"), force: str = Form(""),
                          group: str = Form(""), session: Session = Depends(get_session)):
    try:
        cmp = compare_markets(session, text, lang or None, group=group or None)
    except InvalidQuery as exc:
        return _back("/keywords", str(exc))
    back = f"/keywords/markets?text={quote(cmp.query_text)}&lang={quote(cmp.language or '')}"
    if not cmp.markets:
        return _back("/keywords", "No stored search to run")
    return _run_queries(session, [m.query.id for m in cmp.markets], back, force=bool(force))


@router.post("/ui/queries/side-by-side/run")
def ui_run_side_by_side(ids: list[str] = Form([]), force: str = Form(""), session: Session = Depends(get_session)):
    try:
        sbs = compare_queries(session, ids)
    except InvalidQuery as exc:
        return _back("/keywords", str(exc))
    qids = [m.query.id for m in sbs.columns]
    if not qids:
        return _back("/keywords", "No stored search to run")
    return _run_queries(session, qids, _sbs_url(qids), force=bool(force))


def _run_queries(session: Session, ids: list[int], back: str, force: bool = False) -> RedirectResponse:
    try:
        r = run_discovery(session, build_client(), query_ids=ids, force=force)
        msg = (f"Search {r.status}: {r.hits_recorded} results recorded, "
               f"{len(r.new_channel_ids)} channels seen for the first time")
        if r.queries_skipped:
            msg += f"; skipped (already ran in the last 20 h): {', '.join(r.queries_skipped)}"
        if r.errors:
            msg += f"; errors: {r.errors[0]}"
    except Exception as exc:
        session.rollback()
        msg = f"Search failed: {exc}"
    return _back(back, msg)


@router.post("/ui/queries/{query_id}/run")
def ui_run_query(query_id: int, force: str = Form(""), back: str = Form(""), session: Session = Depends(get_session)):
    if session.get(DiscoveryQuery, query_id) is None:
        return _back("/keywords", "Query not found")
    return _run_queries(session, [query_id], back or f"/keywords/{query_id}", force=bool(force))


@router.post("/ui/queries/{query_id}/update")
def ui_update_query(query_id: int, schedule: str = Form(...), enabled: str = Form(""),
                    session: Session = Depends(get_session)):
    q = session.get(DiscoveryQuery, query_id)
    if q is None or schedule not in SCHEDULES:
        return _back("/keywords", "Query not found or bad schedule")
    q.schedule, q.enabled = schedule, bool(enabled)
    return _back("/keywords", f"Updated \"{q.query_text}\": {schedule}, {'enabled' if q.enabled else 'disabled'}")


@router.post("/ui/topics")
def ui_add_topic(title: str = Form(...), query_text: str = Form(""), niche: str = Form(""),
                 description: str = Form(""), group: str = Form(""), session: Session = Depends(get_session)):
    try:
        t = create_topic(session, title, niche=_opt(niche), query_text=_opt(query_text), description=_opt(description),
                         group=G.resolve_scope(session, group or None))
        session.commit()
        return _back(f"/topics/{t.id}", "Topic saved. Run its search to collect evidence (1 search unit).")
    except Exception as exc:
        session.rollback()
        return _back("/topics", f"Could not save topic: {exc}")


@router.post("/ui/topics/{topic_id}/searches")
def ui_topic_add_search(topic_id: int, query_text: str = Form(...), region_code: str = Form(""),
                        relevance_language: str = Form(""), run_now: str = Form(""),
                        session: Session = Depends(get_session)):
    back = f"/topics/{topic_id}"
    try:
        q, added = add_topic_search(session, topic_id, query_text, region_code=_opt(region_code),
                                    relevance_language=_opt(relevance_language))
        session.commit()
    except Exception as exc:
        session.rollback()
        return _back(back, f"Search not added: {exc}")
    if run_now:
        return _run_queries(session, [q.id], back)
    return _back(back, f"{'Added' if added else 'Already part of this topic'}: \"{q.query_text}\"")


@router.post("/ui/topics/{topic_id}/searches/{query_id}/remove")
def ui_topic_remove_search(topic_id: int, query_id: int, session: Session = Depends(get_session)):
    try:
        remove_topic_search(session, topic_id, query_id)
        session.commit()
        msg = "Search removed from this topic. It's still saved on Keyword Research."
    except TopicError as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/topics/{topic_id}", msg)


@router.post("/ui/topics/{topic_id}/run")
def ui_topic_run_all(topic_id: int, force: str = Form(""), session: Session = Depends(get_session)):
    t = session.get(ResearchTopic, topic_id)
    if t is None:
        return _back("/topics", "Topic not found")
    from .services.topics import topic_searches
    ids = [q.id for q in topic_searches(session, t)]
    if not ids:
        return _back(f"/topics/{topic_id}", "This topic has no searches yet. Add one first.")
    return _run_queries(session, ids, f"/topics/{topic_id}", force=bool(force))


@router.post("/ui/topics/pin")
def ui_topic_pin_picked(topic_id: int = Form(...), kind: str = Form(...), youtube_id: str = Form(...),
                        note: str = Form(""), back: str = Form(""), session: Session = Depends(get_session)):
    """Pin from a page where the topic is picked in a list (Video Research results)."""
    return ui_topic_pin(topic_id, kind, youtube_id, note, back, session)


@router.post("/ui/topics/{topic_id}/pin")
def ui_topic_pin(topic_id: int, kind: str = Form(...), youtube_id: str = Form(...), note: str = Form(""),
                 back: str = Form(""), session: Session = Depends(get_session)):
    back = back or f"/topics/{topic_id}"
    try:
        _, added = pin_evidence(session, topic_id, kind, youtube_id, note)
        session.commit()
        msg = f"Pinned the {kind} to the topic" if added else f"That {kind} was already pinned to the topic"
    except TopicError as exc:
        session.rollback()
        msg = str(exc)
    return _back(back, msg)


@router.post("/ui/topics/{topic_id}/evidence/{evidence_id}/remove")
def ui_topic_unpin(topic_id: int, evidence_id: int, session: Session = Depends(get_session)):
    try:
        unpin_evidence(session, topic_id, evidence_id)
        session.commit()
        msg = "Unpinned"
    except TopicError as exc:
        session.rollback()
        msg = str(exc)
    return _back(f"/topics/{topic_id}", msg)


def _fetch_questions(session: Session, vids: list[str], back: str, force: bool) -> RedirectResponse:
    if not vids:
        return _back(back, "No videos yet: run a search, pin a video or collect the channel first.")
    try:
        r = fetch_audience_questions(session, build_client(), vids, force=force)
    except (AudienceQuestionsOff, JobAlreadyRunning) as exc:
        session.rollback()
        return _back(back, f"Not started: {exc}")
    except Exception as exc:
        session.rollback()
        return _back(back, f"Comment fetch failed: {exc}")
    parts = [f"Comments fetched for {len(r.fetched)} video{'s' if len(r.fetched) != 1 else ''}"]
    if r.disabled:
        parts.append(f"comments off on {len(r.disabled)}")
    if r.skipped_recent:
        parts.append(f"{len(r.skipped_recent)} skipped (fetched in the last 20 h)")
    if r.skipped_unknown:
        parts.append(f"{len(r.skipped_unknown)} skipped (video details not stored, so they can't be shown with "
                     "their title; collect them first)")
    if r.not_attempted:
        parts.append(f"{len(r.not_attempted)} left for the next press (25 per press)")
    if r.errors:
        parts.append(f"errors: {r.errors[0]}")
    return _back(back, "; ".join(parts))


@router.post("/ui/topics/{topic_id}/questions")
def ui_topic_questions(topic_id: int, force: str = Form(""), session: Session = Depends(get_session)):
    """Comments (1 unit per video) on the topic's pinned videos and latest search results."""
    t = session.get(ResearchTopic, topic_id)
    if t is None:
        return _back("/topics", "Topic not found")
    return _fetch_questions(session, topic_video_ids(session, t), f"/topics/{topic_id}", bool(force))


@router.post("/ui/channels/{channel_id}/featured")
def ui_channel_featured(channel_id: int, force: str = Form(""), session: Session = Depends(get_session)):
    """channelSections.list (1 unit) plus channels.list for new channels (1 unit per 50)."""
    ch = session.get(Channel, channel_id)
    back = f"/channels/{channel_id}"
    if ch is None:
        return _back("/", "Channel not found")
    try:
        r = check_featured_channels(session, build_client(), ch, force=bool(force))
    except JobAlreadyRunning as exc:
        session.rollback()
        return _back(back, f"Not started: {exc}")
    except Exception as exc:
        session.rollback()
        return _back(back, f"Featured-channel check failed: {exc}")
    if r.status == "skipped_recent":
        return _back(back, "Checked in the last 20 hours, so nothing was spent. Tick \"check again\" to force it.")
    if r.status in ("error", "quota"):
        return _back(back, f"Featured-channel check stopped: {r.errors[0] if r.errors else r.status}")
    if not r.found:
        return _back(back, "This channel doesn't feature any channels on its page.")
    n = len(r.new_channel_ids)
    return _back(back, f"It features {r.found} channel{'s' if r.found != 1 else ''}; "
                       f"{n} {'is' if n == 1 else 'are'} new and now on Discover Channels as discovered.")


@router.post("/ui/channels/{channel_id}/questions")
def ui_channel_questions(channel_id: int, force: str = Form(""), session: Session = Depends(get_session)):
    """Comments (1 unit per video) on a channel's newest stored uploads (yours or another channel's)."""
    if session.get(Channel, channel_id) is None:
        return _back("/", "Channel not found")
    return _fetch_questions(session, channel_video_ids(session, channel_id), f"/channels/{channel_id}", bool(force))


@router.post("/ui/topics/{topic_id}/brief")
def ui_topic_brief(topic_id: int, session: Session = Depends(get_session)):
    try:
        r = build_report(session, "topic", topic_id)
        session.commit()
        return _back(f"/reports/{r.id}", "Research brief built from stored evidence")
    except Exception as exc:
        session.rollback()
        return _back(f"/topics/{topic_id}", str(exc))


@router.post("/ui/reports")
def ui_build_report(report_type: str = Form(...), group: str = Form(""), session: Session = Depends(get_session)):
    try:
        r = build_report(session, report_type, group=G.resolve_scope(session, group or None))
        session.commit()
        return _back(f"/reports/{r.id}", "Report built")
    except Exception as exc:
        session.rollback()
        return _back("/reports", str(exc))


@router.post("/ui/alerts/read")
def ui_alerts_read(session: Session = Depends(get_session)):
    for a in session.scalars(select(Alert).where(Alert.read_at.is_(None))):
        a.read_at = utcnow()
    return _back("/", "Alerts marked as read")


@router.post("/ui/daily")
def ui_daily(session: Session = Depends(get_session)):
    from .services.automation import run_daily
    from .services.collection import JobAlreadyRunning
    try:
        out = run_daily(session, build_client(), get_settings())
        msg = f"Daily run {out['status']}; reports: {', '.join(r['type'] for r in out['reports']) or 'none'}"
    except JobAlreadyRunning as exc:
        session.rollback()
        msg = f"Not started: {exc}"
    except Exception as exc:
        session.rollback()
        msg = f"Daily run failed: {exc}"
    return _back("/automation", msg)


# ---- research groups (Phase 2) -------------------------------------------------------
@router.post("/ui/group")
def ui_set_group(group: str = Form("all"), back: str = Form("/"), session: Session = Depends(get_session)):
    """Remember which research group the dashboard shows. 'all' keeps every group apart, side by side."""
    try:
        g = G.resolve_scope(session, group or None)
    except G.GroupError as exc:
        return _back(back or "/", str(exc))
    target = _local_path(back, "/")
    # A ?group= in the page address would win over the saved choice, so drop it.
    target = re.sub(r"([?&])group=[^&]*&?", r"\1", target).rstrip("?&") or "/"
    resp = RedirectResponse(target, status_code=303)
    resp.set_cookie(GROUP_COOKIE, g.slug if g else G.SCOPE_ALL, max_age=365 * 86400, samesite="lax", httponly=True)
    return resp


@router.get("/groups", response_class=HTMLResponse)
def groups_page(request: Request, session: Session = Depends(get_session)):
    G.ensure_default_groups(session)
    rows = []
    for g in G.list_groups(session):
        members = list(session.scalars(select(Channel).where(G.in_group(g)).order_by(Channel.title)))
        links = G.links_of(session, [c.id for c in members])
        rows.append((g, [(c, next(l for l in links[c.id] if l.group_id == g.id)) for c in members]))
    plan = G.plan_owned_links(session)
    return _page(request, "groups.html", {
        "rows": rows, "roles": G.GROUP_ROLES_EXTERNAL, "plan": plan,
        "unassigned": G.unassigned_competitors(session),
        "channels": [c for c in session.scalars(select(Channel).where(Channel.is_owned.is_(False))
                                                .order_by(Channel.title)) if not G.is_owners_channel(c)],
    }, session)


@router.post("/ui/groups")
def ui_create_group(slug: str = Form(...), name: str = Form(...), description: str = Form(""),
                    session: Session = Depends(get_session)):
    try:
        g = G.create_group(session, slug.strip().lower(), name, _opt(description))
        session.commit()
        return _back("/groups", f"Research group added: {g.name}. No channel is in it until you link one.")
    except Exception as exc:
        session.rollback()
        return _back("/groups", f"Group not added: {exc}")


@router.post("/ui/groups/link")
def ui_link_group(channel_id: int = Form(...), group: str = Form(...), role: str = Form("competitor"),
                  reason: str = Form(""), back: str = Form("/groups"), session: Session = Depends(get_session)):
    try:
        ch = session.get(Channel, channel_id)
        if ch is None:
            raise G.GroupError("channel not found")
        g = G.get_group(session, group)
        G.link_channel(session, ch, g, role, reason=_opt(reason) or "You linked it on the Research groups page")
        session.commit()
        msg = f"{ch.title}: linked to {g.name} as {role}"
    except Exception as exc:
        session.rollback()
        msg = f"Not linked: {exc}"
    return _back(back or "/groups", msg)


@router.post("/ui/groups/unlink")
def ui_unlink_group(channel_id: int = Form(...), group: str = Form(...), back: str = Form("/groups"),
                    session: Session = Depends(get_session)):
    try:
        ch = session.get(Channel, channel_id)
        if ch is None:
            raise G.GroupError("channel not found")
        g = G.get_group(session, group)
        done = G.unlink_channel(session, ch, g, reason="You removed it on the Research groups page")
        session.commit()
        msg = f"{ch.title}: removed from {g.name}" if done else f"{ch.title} wasn't in {g.name}"
    except Exception as exc:
        session.rollback()
        msg = f"Not removed: {exc}"
    return _back(back or "/groups", msg)


@router.post("/ui/channels/{channel_id}/review-discovered")
def ui_review_discovered(channel_id: int, group: str = Form(""), role: str = Form(""),
                         labels: list[str] = Form(default=[]), candidate_niche: str = Form(""),
                         candidate_subniche: str = Form(""), reason: str = Form(""), back: str = Form("/emerging"),
                         session: Session = Depends(get_session)):
    """Your review of a discovered channel: group, role, labels, candidate niche. Nothing else sets these."""
    try:
        ch = session.get(Channel, channel_id)
        if ch is None:
            raise G.GroupError("channel not found")
        current = set(G.labels_of(session, [ch.id])[ch.id]) - set(G.AUTO_LABELS)
        wanted = {lab for lab in labels if lab in G_LABELS and lab not in G.AUTO_LABELS}
        g = G.resolve_scope(session, group or None)
        ch = G.review_discovered(session, channel_id, group=g, role=_opt(role) if g else None,
                                 add_labels=sorted(wanted - current), remove_labels=sorted(current - wanted),
                                 candidate_niche=candidate_niche, candidate_subniche=candidate_subniche,
                                 reason=_opt(reason))
        session.commit()
        msg = f"{ch.title}: review saved" + (f", linked to {g.name}" if g else "")
    except Exception as exc:
        session.rollback()
        msg = f"Review not saved: {exc}"
    return _back(back or "/emerging", msg)


@router.get("/channels/{channel_id}/history", response_class=HTMLResponse)
def channel_history(request: Request, channel_id: int, session: Session = Depends(get_session)):
    ch = session.get(Channel, channel_id)
    if ch is None:
        return _back("/", "Channel not found")
    events = G.discovery_history(session, channel_id)
    return _page(request, "channel_history.html", {
        "ch": ch, "events": events, "reviews": G.history(session, channel_id),
        "links": G.links_of(session, [ch.id])[ch.id], "labels": G.labels_of(session, [ch.id])[ch.id],
        "label_text": G.LABEL_TEXT, "market": G.market_context(ch, events),
        "group_names": {g.id: g.name for g in G.list_groups(session)}}, session)


@router.get("/audience", response_class=HTMLResponse)
def audience_page(request: Request, session: Session = Depends(get_session)):
    from .services.audience import question_upload_matches, questions_by_group
    grp = _scope(request, session)
    sections = questions_by_group(session, grp)
    matches = {}
    for sec in sections:
        if sec.group is not None:
            m = question_upload_matches(session, sec.group)
            if m is not None:
                matches[sec.group.id] = m
    return _page(request, "audience.html", {"sections": sections, "matches": matches,
                                            "unmatched": request.query_params.get("unmatched") == "1",
                                            "comment_link": comment_link,
                                            "questions_on": get_settings().audience_questions_enabled}, session)


# --- own analytics --- PRIVATE page: the owner's own YouTube Analytics (OAuth). Kept on its own URL,
# never linked into competitor pages, comparisons or reports. Reads stored data only (no network).
@router.get("/my-channels/private", response_class=HTMLResponse)
def own_analytics_page(request: Request, session: Session = Depends(get_session)):
    from .services.own_analytics import DISABLED_MESSAGE
    from .services.own_analytics import service as OAS
    from .services.own_analytics import store as OAST
    settings = get_settings()
    sections = []
    if settings.own_analytics_enabled:
        for st in OAS.status(session, settings):
            run = st.summary["run"]
            sections.append({"st": st, "data": OAST.run_data(session, run, max_rows=1000) if run else {}})
    return _page(request, "own_analytics.html", {
        "enabled": settings.own_analytics_enabled, "disabled_message": DISABLED_MESSAGE, "sections": sections,
        "show": OAST.show, "metric_labels": OWN_METRIC_LABELS,
        "help": "PRIVATE: YouTube Analytics for your own channels only. Not public data; never mixed with competitors.",
    }, session)


OWN_METRIC_LABELS = {
    "views": "Views", "estimatedMinutesWatched": "Watch time (minutes)", "averageViewDuration": "Avg view duration (s)",
    "averageViewPercentage": "Avg % viewed", "subscribersGained": "Subscribers gained",
    "subscribersLost": "Subscribers lost", "audienceWatchRatio": "Audience watch ratio",
    "relativeRetentionPerformance": "Relative retention",
    "video_thumbnail_impressions": "Thumbnail impressions",
    "video_thumbnail_impressions_ctr": "Impressions CTR (as Google reports it)",
}
# --- end own analytics ---
