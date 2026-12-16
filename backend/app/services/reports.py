"""Evidence reports built by code from stored records. No model writes any of it.

Every report:
- states its sources and when each figure was collected (raw API values, never derived);
- lists what is new since the previous report of the same type (set difference by
  date of first record, not a calculation on YouTube figures);
- ends with "Missing evidence": what the tool could not observe.
Report bodies quote API titles and figures, so they are purged after the 30-day
retention window like other API data.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Alert, Channel, ChannelRelationship, ChannelSnapshot, DiscoveryHit, DiscoveryQuery, QuotaUsage, Report,
    ResearchJob, ResearchNote, ResearchTopic, Video, VideoSnapshot, utcnow,
)
from .discovery import GROWTH_DISABLED, evidence_statement

REPORT_TYPES = {
    "daily_research": "Daily research report",
    "weekly_competitor": "Weekly competitor report",
    "emerging_discovery": "Emerging channel discovery report",
    "topic": "Research brief",
    "quota": "API quota report",
    "daily_run": "Daily run report",
}
COMPETITOR_CLASSES = ("direct_competitor", "niche_competitor", "emerging_competitor")
SOURCE_LINE = "Source: YouTube Data API v3 (public data, API key). Figures are raw values as returned, with the time we collected them."

ALWAYS_MISSING = [
    "Search volume, RPM, CPM, CTR, impressions and audience retention: no official source for other channels; not shown.",
    "Competitor demographics: not available from the public API; not estimated.",
    "Growth rates, averages, differences and rankings: switched off until Google approves derived metrics.",
    "History older than 30 days: not kept (Developer Policies III.E.4, non-authorized data).",
]


def _aware(ts):
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _fmt(ts) -> str:
    ts = _aware(ts)
    return ts.strftime("%Y-%m-%d %H:%M UTC") if ts else "unknown"


def _num(n) -> str:
    return f"{n:,}" if n is not None else "not available"


def _subs(s: ChannelSnapshot | None) -> str:
    if s is None:
        return "no observation"
    subs = "hidden by the channel" if s.subscriber_count_hidden else _num(s.subscriber_count)
    return (f"subscribers {subs}, total views {_num(s.view_count)}, videos {_num(s.video_count)} "
            f"(collected {_fmt(s.collected_at)})")


def _previous(session: Session, report_type: str, key: str | None = None) -> Report | None:
    stmt = select(Report).where(Report.report_type == report_type).order_by(Report.created_at.desc())
    for r in session.scalars(stmt):
        if key is None or json.loads(r.params_json or "{}").get("key") == key:
            return r
    return None


def _latest_video_snapshot(session: Session, video_id: int) -> VideoSnapshot | None:
    return session.scalar(select(VideoSnapshot).where(VideoSnapshot.video_id == video_id)
                          .order_by(VideoSnapshot.collected_at.desc()).limit(1))


def _video_line(session: Session, v: Video) -> str:
    snap = _latest_video_snapshot(session, v.id)
    views = f"views {_num(snap.view_count)} (collected {_fmt(snap.collected_at)})" if snap else "views not collected"
    return (f"- [{_md(v.title)}](https://www.youtube.com/watch?v={v.youtube_video_id}): published {_fmt(v.published_at)}, "
            f"{views}")


def _since_line(prev: Report | None) -> tuple[datetime | None, str]:
    if prev is None:
        return None, "First report of this type: everything recorded so far is listed."
    return _aware(prev.created_at), f"Changes since the previous report (#{prev.id}, {_fmt(prev.created_at)})."


def _md(text: str | None) -> str:
    """API or user text inside report Markdown: it must not create links, table cells or lines.
    "[x](url)" in a video title would otherwise become a link on the report page."""
    t = " ".join((text or "").split())
    return t.replace("[", "(").replace("]", ")").replace("|", "/").replace("**", "*")


def _save(session: Session, report_type: str, title: str, lines: list[str], params: dict) -> Report:
    r = Report(report_type=report_type, title=title, body_markdown="\n".join(lines).strip() + "\n",
               params_json=json.dumps(params), contains_api_data=True, created_at=utcnow())
    session.add(r)
    session.flush()
    return r


def _missing(extra: list[str]) -> list[str]:
    return ["", "## Missing evidence", *[f"- {m}" for m in extra + ALWAYS_MISSING]]


# ---- report builders --------------------------------------------------------
def _scope(session: Session, group):
    from . import groups as G
    grp = G.resolve_scope(session, group) if not hasattr(group, "slug") else group
    return grp, (grp.slug if grp is not None else G.SCOPE_ALL)


def _scope_line(grp) -> str:
    if grp is None:
        return "Scope: all research. Each research group is a separate section; nothing is totalled across groups."
    return f"Scope: research group \"{grp.name}\" only."


def emerging_discovery_report(session: Session, group=None) -> Report:
    from . import groups as G
    grp, key = _scope(session, group)
    prev = _previous(session, "emerging_discovery", key)
    since, since_txt = _since_line(prev)
    title = REPORT_TYPES["emerging_discovery"] + (f": {grp.name}" if grp else "")
    lines = [f"# {title}", "", SOURCE_LINE, "", _scope_line(grp), "", since_txt]
    for heading, g in G.scope_sections(session, grp):
        stmt = select(Channel).where(Channel.discovered_at.is_not(None), Channel.tracking_status != "ignored",
                                     Channel.is_owned.is_(False), G.research_member(g))
        chans = [c for c in session.scalars(stmt.order_by(Channel.discovered_at.desc()))
                 if not G.is_owners_channel(c) and (since is None or _aware(c.discovered_at) > since)]
        lines += ["", f"## Newly discovered channels: {_md(heading)}"]
        if not chans:
            lines.append("- None.")
        for c in chans:
            obs = list(c.snapshots)
            lines += [
                f"### {_md(c.title)} ({c.handle or c.youtube_channel_id})",
                f"- Channel: https://www.youtube.com/channel/{c.youtube_channel_id}",
                f"- Candidate niche: {_md(c.candidate_niche) or 'not set'} · review status: {c.tracking_status} · "
                f"classification: {c.classification}",
                f"- Discovered: {_fmt(c.discovered_at)} via {c.discovery_source or 'unknown'}",
                f"- Channel created (YouTube snippet.publishedAt): {_fmt(c.channel_created_at)}",
                f"- Latest observation: {_subs(obs[-1] if obs else None)}",
                f"- Evidence status: {evidence_statement(c, obs)}",
                "- Growth status: unknown (derived metrics are off).",
            ]
            hits = session.scalars(select(DiscoveryHit).where(DiscoveryHit.youtube_channel_id == c.youtube_channel_id)
                                   .order_by(DiscoveryHit.observed_at.desc()).limit(5))
            for h in hits:
                if g is not None and h.query.group_id not in (None, g.id):
                    continue
                lines.append(f"  - Found by \"{_md(h.query.query_text)}\" at position {h.result_position} on {_fmt(h.observed_at)}: "
                             f"[{_md(h.video_title)}](https://www.youtube.com/watch?v={h.youtube_video_id}), "
                             f"published {_fmt(h.video_published_at)}")
    lines += _missing(["Whether a discovered channel is growing: needs approved derived metrics (see above)."])
    return _save(session, "emerging_discovery", title, lines, {"key": key, "group": key})


def weekly_competitor_report(session: Session, group=None) -> Report:
    from . import groups as G
    grp, key = _scope(session, group)
    prev = _previous(session, "weekly_competitor", key)
    since, since_txt = _since_line(prev)
    title = REPORT_TYPES["weekly_competitor"] + (f": {grp.name}" if grp else "")
    lines = [f"# {title}", "", SOURCE_LINE, "", _scope_line(grp), "", since_txt]
    sections = G.scope_sections(session, grp, include_unassigned=False)
    if grp is None:
        sections.append(("Competitors not yet in a research group", "unassigned"))
    for heading, g in sections:
        chans = G.unassigned_competitors(session) if g == "unassigned" else G.competitor_channels(session, g)
        lines += ["", f"## {_md(heading)}"]
        if not chans:
            lines.append("No competitors linked to this research group yet. Link them on the Competitors page.")
        for c in chans:
            obs = list(c.snapshots)
            lines += ["", f"### {_md(c.title)} ({c.classification.replace('_', ' ')})",
                      f"- Latest observation: {_subs(obs[-1] if obs else None)}"]
            if g not in (None, "unassigned"):
                link = next((l for l in G.links_of(session, [c.id])[c.id] if l.group_id == g.id), None)
                if link is not None:
                    lines.append(f"- Linked as {link.role} because: {_md(link.reason) or 'no reason recorded'}")
            for rel in session.scalars(select(ChannelRelationship).where(ChannelRelationship.other_channel_id == c.id)):
                owner = session.get(Channel, rel.owned_channel_id)
                lines.append(f"- Marked as {rel.relationship_type.replace('_', ' ')} of {_md(owner.title) if owner else '?'}")
            new = [v for v in session.scalars(select(Video).where(Video.channel_id == c.id)
                                              .order_by(Video.published_at.desc()))
                   if since is None or _aware(v.first_seen_at) > since]
            lines.append("- Videos first recorded in this period:" if new else "- No new videos recorded in this period.")
            lines += [_video_line(session, v) for v in new[:25]]
            if c.tracking_status != "tracked":
                lines.append("  - Uploads are only collected for tracked channels; press Track to collect them daily.")
    lines += _missing(["Publishing patterns beyond the listed dates: not summarised (no derived statistics)."])
    return _save(session, "weekly_competitor", title, lines, {"key": key, "group": key})


def daily_research_report(session: Session, group=None) -> Report:
    from . import groups as G
    grp, key = _scope(session, group)
    prev = _previous(session, "daily_research", key)
    since, since_txt = _since_line(prev)
    title = REPORT_TYPES["daily_research"] + (f": {grp.name}" if grp else "")
    lines = [f"# {title}", "", SOURCE_LINE, "", _scope_line(grp), "", since_txt, "",
             "## Alerts (in-app only, whole tool)"]
    alerts = [a for a in session.scalars(select(Alert).order_by(Alert.created_at.desc()))
              if since is None or _aware(a.created_at) > since]
    lines += [f"- {_fmt(a.created_at)}: {a.message}" for a in alerts] or ["- None."]
    lines += ["", "## Jobs run (whole tool)"]
    jobs = [j for j in session.scalars(select(ResearchJob).order_by(ResearchJob.started_at.desc()))
            if since is None or _aware(j.started_at) > since]
    lines += [f"- #{j.id} {j.job_type}: {j.status} ({_fmt(j.started_at)})"
              + (f"; errors: {j.error_summary.splitlines()[0]}" if j.error_summary else "") for j in jobs] or ["- None."]
    for heading, g in G.scope_sections(session, grp):
        lines += ["", f"## {_md(heading)}: search results recorded (by query)"]
        qstmt = select(DiscoveryQuery).order_by(DiscoveryQuery.query_text)
        qstmt = qstmt.where(DiscoveryQuery.group_id == g.id) if g is not None else qstmt.where(DiscoveryQuery.group_id.is_(None))
        any_hits = False
        for q in session.scalars(qstmt):
            hits = [h for h in session.scalars(select(DiscoveryHit).where(DiscoveryHit.query_id == q.id)
                                               .order_by(DiscoveryHit.observed_at.desc(), DiscoveryHit.result_position))
                    if since is None or _aware(h.observed_at) > since]
            if hits:
                any_hits = True
                lines.append(f"### \"{_md(q.query_text)}\" ({q.region_code or 'any region'}, {q.relevance_language or 'any language'})")
                lines += [f"- {h.result_position}. [{_md(h.video_title)}](https://www.youtube.com/watch?v={h.youtube_video_id}) "
                          f"(published {_fmt(h.video_published_at)}, observed {_fmt(h.observed_at)})" for h in hits[:15]]
        if not any_hits:
            lines.append("- None.")
    lines += _missing([])
    return _save(session, "daily_research", title, lines, {"key": key, "group": key})


DAILY_RUN_SECTIONS = (
    "Research completed", "Newly discovered channels", "Updated research evidence", "Topic observations",
    "Potential content opportunities", "Keyword and market findings", "Owned-channel updates",
    "Provider availability", "Quota usage", "Missing evidence", "Failed or skipped operations",
    "Recommended next actions",
)


def daily_run_report(session: Session, run: dict, *, run_start: datetime, day_start: datetime,
                     settings=None) -> Report:
    """The report of one daily run (master prompt P9), built only from what this run and today's records
    show. Every section is always present; an empty one says so. It never makes up a content
    recommendation: next actions come only from failures, skipped steps and missing evidence."""
    from sqlalchemy import func

    from ..collectors.quota import quota_day
    from ..models import KeywordEvidence, Opportunity, OpportunityEvent, QuotaUsage
    from .providers import providers_status
    steps = run.get("steps", {})
    title = REPORT_TYPES["daily_run"]
    lines = [f"# {title}", "", f"Run status: **{run.get('status', '?')}** (started {_fmt(run_start)})", "",
             SOURCE_LINE, "", "Each research group is listed on its own; nothing is totalled across groups."]
    lines += ["", "## Research completed"]
    for name, v in steps.items():
        if isinstance(v, dict) and v.get("status") == "succeeded":
            lines.append(f"- {name}: succeeded" + (f" ({_md(v['note'])})" if v.get("note") else ""))
    for sec in run.get("groups", []):
        if "error" in sec:
            lines.append(f"- per-group summary: {_md(sec['error'])}")
            continue
        lines.append(f"- {_md(sec['name'])}: {sec['channels_collected']} channel(s) collected, "
                     f"{sec['new_videos_stored']} new video(s) stored, {sec['new_channels_discovered']} new channel(s)")
    if len(lines) and lines[-1] == "## Research completed":
        lines.append("- Nothing completed.")

    lines += ["", "## Newly discovered channels"]
    new_ids = steps.get("discover", {}).get("new_channel_ids", []) if isinstance(steps.get("discover"), dict) else []
    chans = list(session.scalars(select(Channel).where(Channel.youtube_channel_id.in_(new_ids or [""]))))
    lines += [f"- [{_md(c.title)}](https://www.youtube.com/channel/{c.youtube_channel_id}): found today; "
              "growth unknown (derived metrics are off)" for c in chans] or ["- None."]

    lines += ["", "## Updated research evidence"]
    kw = session.scalar(select(func.count(KeywordEvidence.id)).where(KeywordEvidence.created_at >= day_start)) or 0
    probs = session.scalar(select(func.count(ResearchNote.id)).where(
        ResearchNote.kind == "audience_problem", ResearchNote.created_at >= day_start)) or 0
    lines.append(f"- Keyword evidence you recorded today: {kw}. Audience problems you recorded today: {probs}.")
    lines.append("- The daily run never records evidence on your behalf.")

    lines += ["", "## Topic observations"]
    hits = list(session.execute(select(DiscoveryQuery.query_text, DiscoveryQuery.region_code, func.count(DiscoveryHit.id))
                                .join(DiscoveryHit, DiscoveryHit.query_id == DiscoveryQuery.id)
                                .where(DiscoveryHit.observed_at >= run_start)
                                .group_by(DiscoveryQuery.id).order_by(DiscoveryQuery.query_text)))
    lines += [f"- \"{_md(q)}\" ({r or 'any region'}): {n} search result(s) recorded" for q, r, n in hits] or [
        "- No search results recorded in this run."]
    lines.append("- Search results show what YouTube ranked, not demand and not a trend.")

    lines += ["", "## Potential content opportunities"]
    from . import groups as G
    gnames = {g.id: g.name for g in G.list_groups(session)}
    changed = list(session.execute(select(Opportunity.id, Opportunity.title, Opportunity.group_id, OpportunityEvent.field)
                                   .join(OpportunityEvent, OpportunityEvent.opportunity_id == Opportunity.id)
                                   .where(OpportunityEvent.changed_at >= day_start)
                                   .order_by(Opportunity.group_id, Opportunity.id)))
    seen: dict = {}
    for oid, otitle, gid, field in changed:
        seen.setdefault(oid, (otitle, gnames.get(gid, "no group"), set()))[2].add(field)
    lines += [f"- [{_md(g)}] #{oid} {_md(t)}: changed today ({', '.join(sorted(f))})"
              for oid, (t, g, f) in seen.items()] or [
        "- None changed today. The daily run does not create opportunities; you or Claude propose them from evidence."]

    lines += ["", "## Keyword and market findings"]
    queries = steps.get("discover", {}).get("queries_run", []) if isinstance(steps.get("discover"), dict) else []
    qrows = list(session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.id.in_(queries or [0]))))
    lines += [f"- \"{_md(q.query_text)}\" run for market {q.region_code or 'any'} ({q.relevance_language or 'any language'})"
              for q in qrows] or ["- No saved search was due today."]
    lines.append("- No search volume or difficulty: no provider you have access to returns it.")

    lines += ["", "## Owned-channel updates"]
    own = steps.get("own_analytics", {})
    lines.append(f"- Own analytics: {own.get('status', 'not run')}" + (f" ({_md(own['note'])})" if own.get("note") else ""))
    owned = session.scalar(select(func.count(Channel.id)).where(Channel.is_owned.is_(True))) or 0
    lines.append(f"- Owned channels on record: {owned}; their public uploads are collected in the group passes above.")

    lines += ["", "## Provider availability"]
    try:
        for p in providers_status(settings, session)["items"]:
            lines.append(f"- {p['name']}: {p['connection_status']}; kind of figure {p['data_kind']}")
    except Exception as exc:  # the report still lists everything else
        lines.append(f"- Provider status could not be read: {exc}")

    lines += ["", "## Quota usage"]
    q = list(session.execute(select(QuotaUsage.endpoint, QuotaUsage.units).where(QuotaUsage.quota_day == quota_day())
                             .order_by(QuotaUsage.endpoint)))
    lines += [f"- {e}: {u} unit(s) today (Pacific day)" for e, u in q] or ["- No units used today (Pacific day)."]
    if settings is not None:
        lines.append(f"- Daily budget: {settings.daily_quota_budget} units; search budget {settings.search_daily_budget}.")

    bad = {k: v for k, v in steps.items() if isinstance(v, dict) and v.get("status") in ("failed", "partial")}
    skipped = {k: v for k, v in steps.items() if isinstance(v, dict) and v.get("status") == "skipped"}
    extra = []
    if not qrows:
        extra.append("No saved search ran today, so there are no new search results.")
    if not kw:
        extra.append("No keyword evidence recorded today.")
    lines += _missing(extra)

    lines += ["", "## Failed or skipped operations"]
    lines += [f"- {k}: {v['status']}: {_md(str(v.get('error') or '; '.join(v.get('errors', [])) or ''))[:300]}"
              for k, v in bad.items()]
    lines += [f"- {k}: skipped ({_md(v.get('note') or 'no reason recorded')})" for k, v in skipped.items()]
    if not bad and not skipped:
        lines.append("- None.")

    lines += ["", "## Recommended next actions"]
    actions = [f"Look at the error of '{k}' on the Automation page before the next run." for k in bad]
    if any("API key" in str(v.get("error", "")) for v in bad.values()):
        actions.append("Check YTI_YOUTUBE_API_KEY in .env (Claude never changes it).")
    if not qrows:
        actions.append("Save or schedule a search if you want new search results tomorrow.")
    lines += [f"- {a}" for a in actions] or [
        "- None from this run. No content recommendation is made here: there is no new evidence that supports one."]
    return _save(session, "daily_run", title, lines, {"status": run.get("status"), "run_start": run_start.isoformat()})


def topic_brief(session: Session, topic_id: int) -> Report:
    """Research brief with the six required sections kept apart."""
    topic = session.get(ResearchTopic, topic_id)
    if topic is None:
        raise ValueError("topic not found")
    key = f"topic:{topic_id}"
    prev = _previous(session, "topic", key)
    since, since_txt = _since_line(prev)
    notes = list(session.scalars(select(ResearchNote).where(
        ResearchNote.subject_type == "topic", ResearchNote.subject_id == topic_id).order_by(ResearchNote.created_at)))
    by_kind: dict[str, list[ResearchNote]] = {}
    for n in notes:
        by_kind.setdefault(n.kind, []).append(n)

    def note_lines(kind: str, empty: str) -> list[str]:
        items = by_kind.get(kind, [])
        return [f"- {n.body}" + (f" (source: {n.source_url})" if n.source_url else "") + f" [{_fmt(n.created_at)}]"
                for n in items] or [f"- {empty}"]

    from .topics import pinned_items, topic_coverage, topic_searches  # local: topics imports discovery

    searches = topic_searches(session, topic)
    search_lines = [f"- \"{_md(q.query_text)}\" ({q.region_code or 'any region'}, "
                    f"{q.relevance_language or 'any language'}, order={q.order}), last run "
                    f"{_fmt(q.last_run_at) if q.last_run_at else 'never'}" for q in searches]
    from .topics import topic_group
    tgrp = topic_group(session, topic)
    lines = [f"# {REPORT_TYPES['topic']}: {_md(topic.title)}", "",
             f"Research group: {_md(tgrp.name) if tgrp else 'none (your uploads are not compared)'}", "",
             "Searches used:" if searches else "No search attached.", *search_lines, "", since_txt, "",
             "## Verified facts", "Claims checked against a primary source (entered by you, each with its source).",
             *note_lines("fact", "None recorded. Add a 'fact' note with a primary-source URL."),
             "", "## Directly observed data", SOURCE_LINE]
    any_hits = False
    for q in searches:
        hits = list(session.scalars(select(DiscoveryHit).where(DiscoveryHit.query_id == q.id)
                                    .order_by(DiscoveryHit.observed_at.desc(), DiscoveryHit.result_position)))
        if not hits:
            continue
        any_hits = True
        lines += ["", f"### Results for \"{_md(q.query_text)}\" (YouTube's order)"]
        seen = set()
        for h in hits:
            if h.youtube_video_id in seen:
                continue
            seen.add(h.youtube_video_id)
            v = session.scalar(select(Video).where(Video.youtube_video_id == h.youtube_video_id))
            ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == h.youtube_channel_id))
            line = (f"- [{_md(h.video_title)}](https://www.youtube.com/watch?v={h.youtube_video_id}) by "
                    f"{_md(ch.title) if ch else h.youtube_channel_id}: published {_fmt(h.video_published_at)}, "
                    f"search position {h.result_position} on {_fmt(h.observed_at)}")
            if v:
                snap = _latest_video_snapshot(session, v.id)
                if snap:
                    line += f", views {_num(snap.view_count)} (collected {_fmt(snap.collected_at)})"
            if since and _aware(h.observed_at) > since:
                line += " **new since previous brief**"
            lines.append(line)
    if not any_hits:
        lines.append("- No search results recorded yet. Run the topic's searches.")
    lines += ["", "## Pinned evidence", "Videos and channels you pinned to this topic, with your notes and "
              "the latest raw figures stored for them."]
    pins = pinned_items(session, topic.id)
    for p in pins:
        ev = p.evidence
        if ev.kind == "video":
            name = _md(p.video.title) if p.video else ev.youtube_id
            line = f"- Video [{name}](https://www.youtube.com/watch?v={ev.youtube_id})"
            if p.channel:
                line += f" by {_md(p.channel.title)}"
            if p.video_snapshot:
                line += (f": views {_num(p.video_snapshot.view_count)} "
                         f"(collected {_fmt(p.video_snapshot.collected_at)})")
        else:
            name = _md(p.channel.title) if p.channel else ev.youtube_id
            line = f"- Channel [{name}](https://www.youtube.com/channel/{ev.youtube_id})"
            cs = p.channel_snapshot
            if cs:
                subs = "hidden" if cs.subscriber_count_hidden else _num(cs.subscriber_count)
                line += f": subscribers {subs} (collected {_fmt(cs.collected_at)})"
        line += f", pinned {_fmt(ev.added_at)}"
        if ev.note:
            line += f". Your note: {_md(ev.note)}"
        lines.append(line)
    if not pins:
        lines.append("- Nothing pinned.")
    lines += ["", "## Your coverage", "For each search: your own channels' stored uploads whose title or "
              "description contains every word of it. A plain word match, not a judgment of what a video covers."]
    for cv in topic_coverage(session, topic):
        if cv.your_uploads:
            names = "; ".join(_md(v.title) for v in cv.your_uploads)
            lines.append(f"- \"{_md(cv.query.query_text)}\": {names}")
        else:
            lines.append(f"- \"{_md(cv.query.query_text)}\": none of your stored uploads contain all of these words")
    if not searches:
        lines.append("- No searches to check.")
    lines += ["", "## Research observations", "What you noted while reviewing the evidence.",
              *note_lines("observation", "None recorded."),
              *[f"- {n.body} [{_fmt(n.created_at)}]" for n in by_kind.get("note", [])],
              "", "## Hypotheses", "Unproven ideas. Do not present these as facts.",
              *note_lines("hypothesis", "None recorded."),
              "", "## Recommendations", *note_lines("recommendation", "None recorded."),
              "", "## Open questions", *note_lines("question", "None recorded.")]
    extra = ["Recurring subjects across titles: not extracted (Stage B, awaiting policy approval).",
             "Audience questions: shown on the topic page only. Comment text isn't copied into saved briefs, so it's deleted on its own 30-day schedule."]
    if not by_kind.get("fact"):
        extra.insert(0, "No verified facts with primary sources yet.")
    lines += _missing(extra)
    return _save(session, "topic", f"{REPORT_TYPES['topic']}: {topic.title}", lines, {"key": key})


def quota_report(session: Session) -> Report:
    rows = list(session.scalars(select(QuotaUsage).order_by(QuotaUsage.quota_day.desc(), QuotaUsage.endpoint).limit(200)))
    lines = [f"# {REPORT_TYPES['quota']}", "",
             "Our own API usage as recorded by the tool (Pacific-time quota days). Not YouTube data.", "",
             "| Quota day (PT) | Endpoint | Calls | Units |", "|---|---|---|---|"]
    lines += [f"| {r.quota_day} | {r.endpoint} | {r.calls} | {r.units} |" for r in rows] or ["| — | — | — | — |"]
    r = _save(session, "quota", REPORT_TYPES["quota"], lines, {})
    r.contains_api_data = False
    return r


BUILDERS = {
    "daily_research": daily_research_report,
    "weekly_competitor": weekly_competitor_report,
    "emerging_discovery": emerging_discovery_report,
    "quota": quota_report,
}


def build_report(session: Session, report_type: str, topic_id: int | None = None, group=None) -> Report:
    if report_type == "topic":
        if topic_id is None:
            raise ValueError("topic_id is required for a research brief")
        return topic_brief(session, topic_id)
    if report_type not in BUILDERS:
        raise ValueError(f"report_type must be one of {list(REPORT_TYPES)}")
    if report_type == "quota":
        return quota_report(session)
    return BUILDERS[report_type](session, group=group)


__all__ = ["REPORT_TYPES", "build_report", "GROWTH_DISABLED"]
