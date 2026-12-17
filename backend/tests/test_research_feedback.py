"""Feedback buttons on one-input research results (master prompt section 13).

Feedback is the owner's own decision, kept in existing tables (labels and group links, with history);
"not relevant" takes a channel out of every research result; own channels never get feedback; groups
stay separate; nothing is fetched from YouTube.
"""
from __future__ import annotations

from sqlalchemy import select

from backend.app.models import ChannelGroupLink, ChannelLabel, ChannelReviewEvent
from backend.app.services import groups as G
from backend.app.services.research_context import build_context
from backend.app.services.video_lab import video_lab
from backend.tests.test_research_context import NOW, tc, world  # noqa: F401  (pytest fixtures)


def _titles(rows):
    return [r.channel.title for r in rows]


def _post(tc, **data):
    return tc.post("/ui/research/feedback", data=data, follow_redirects=False)


def test_not_relevant_takes_channel_out_of_every_result(session, world):
    before = build_context(session, "lever action rifle")
    assert "Lever Gun Life" in _titles(before.channels)
    assert any(v.video.channel_id == world["r2"].id for v in before.videos)
    G.set_labels(session, world["r2"], add=("not_relevant",), reason="test")
    session.commit()
    after = build_context(session, "lever action rifle")
    assert "Lever Gun Life" not in _titles(after.channels)
    assert not any(v.video.channel_id == world["r2"].id for v in after.videos)
    assert world["r2"].id not in after.allowed_channel_ids
    assert "Lever Gun Life" in _titles(after.hidden_not_relevant)  # listed so it can be undone
    lab = video_lab(session, after, "30d", now=NOW)
    assert all(r.video.channel_id != world["r2"].id for r in lab)
    # an unrelated input doesn't list it as hidden
    assert "Lever Gun Life" not in _titles(build_context(session, "chicken curry").hidden_not_relevant)


def test_feedback_buttons_render_with_group_and_without(tc, world):
    t = tc.get("/research", params={"q": "lever action rifle"}).text
    assert 'action="/ui/research/feedback"' in t and 'data-feedback="not_relevant"' in t
    assert 'data-feedback="competitor"' not in t  # no group chosen: roles need a group
    assert "Choose a research group at the top" in t
    tc.post("/ui/group", data={"group": "firearms-survival", "back": "/research"})
    t = tc.get("/research", params={"q": "lever action rifle"}).text
    assert 'data-feedback="competitor"' in t and 'data-feedback="reference"' in t
    assert "You added it: competitor" in t  # Rifle Bench is already a competitor there
    assert 'data-feedback="remove_role"' in t


def test_not_relevant_button_saves_label_with_history_and_undo(tc, session, world):
    r = _post(tc, channel_id=world["r2"].id, action="not_relevant", q="lever action rifle")
    assert r.status_code == 303 and "marked%20not%20relevant" in r.headers["location"]
    assert r.headers["location"].startswith("/research?q=lever%20action%20rifle")
    session.expire_all()
    lab = session.scalar(select(ChannelLabel).where(ChannelLabel.channel_id == world["r2"].id,
                                                    ChannelLabel.label == "not_relevant"))
    assert lab is not None and lab.set_by == "user" and "lever action rifle" in lab.reason
    assert session.scalar(select(ChannelReviewEvent).where(ChannelReviewEvent.channel_id == world["r2"].id,
                                                           ChannelReviewEvent.new_value == "not_relevant"))
    page = tc.get("/research", params={"q": "lever action rifle"}).text
    assert "Left out because you marked them not relevant" in page and 'data-feedback="relevant_again"' in page
    _post(tc, channel_id=world["r2"].id, action="relevant_again", q="lever action rifle")
    session.expire_all()
    assert G.labels_of(session, [world["r2"].id])[world["r2"].id] == []
    assert "Left out because" not in tc.get("/research", params={"q": "lever action rifle"}).text


def test_add_as_competitor_links_only_inside_the_chosen_group(tc, session, world):
    r = _post(tc, channel_id=world["r2"].id, action="competitor", q="lever action rifle", group="firearms-survival")
    assert "added%20as%20a%20competitor" in r.headers["location"]
    session.expire_all()
    links = session.scalars(select(ChannelGroupLink).where(ChannelGroupLink.channel_id == world["r2"].id)).all()
    assert [(link.group_id, link.role) for link in links] == [(world["gun"].id, "competitor")]
    ctx = build_context(session, "lever action rifle", scope=world["gun"])
    assert next(r for r in ctx.channels if r.channel.id == world["r2"].id).role == "competitor"
    # the other group never sees the role
    ctx_tech = build_context(session, "lever action rifle", scope=world["tech"])
    assert all(r.role is None for r in ctx_tech.channels if r.channel.id == world["r2"].id)
    _post(tc, channel_id=world["r2"].id, action="remove_role", q="lever action rifle", group="firearms-survival")
    session.expire_all()
    assert session.scalar(select(ChannelGroupLink).where(ChannelGroupLink.channel_id == world["r2"].id)) is None


def test_role_feedback_without_a_group_is_refused(tc, session, world):
    r = _post(tc, channel_id=world["r2"].id, action="competitor", q="lever action rifle")
    assert "Feedback%20not%20saved" in r.headers["location"]
    session.expire_all()
    assert session.scalar(select(ChannelGroupLink).where(ChannelGroupLink.channel_id == world["r2"].id)) is None


def test_own_channels_never_get_feedback(tc, session, world):
    for action in ("not_relevant", "competitor", "reference"):
        r = _post(tc, channel_id=world["own_gun"].id, action=action, q="rifle", group="firearms-survival")
        assert "Feedback%20not%20saved" in r.headers["location"]
    session.expire_all()
    assert G.labels_of(session, [world["own_gun"].id])[world["own_gun"].id] == []
    roles = {link.role for link in session.scalars(select(ChannelGroupLink)
                                                   .where(ChannelGroupLink.channel_id == world["own_gun"].id))}
    assert roles == {"owned"}
    # own channels are never shown with feedback buttons either
    t = tc.get("/research", params={"q": "lever action rifle"}).text
    assert f'name="channel_id" value="{world["own_gun"].id}"' not in t


def test_unknown_action_refused(tc, session, world):
    r = _post(tc, channel_id=world["r2"].id, action="delete", q="x")
    assert "Feedback%20not%20saved" in r.headers["location"]
    r = _post(tc, channel_id=999999, action="not_relevant", q="x")
    assert "Feedback%20not%20saved" in r.headers["location"]
    session.expire_all()
    assert session.scalars(select(ChannelLabel)).all() == []


def test_cross_site_feedback_refused(tc, world):
    r = tc.post("/ui/research/feedback", data={"channel_id": world["r2"].id, "action": "not_relevant"},
                headers={"sec-fetch-site": "cross-site"}, follow_redirects=False)
    assert r.status_code == 403


def test_tester_cannot_give_feedback():
    from backend.app.services import tester_access as T
    assert "/ui/research/feedback" not in T.OPEN_POSTS  # tester mode refuses every other POST
