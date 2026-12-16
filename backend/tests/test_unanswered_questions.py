"""Audience questions that none of the owner's uploads in the same group share words with: a word match only,
never a claim that the question is unanswered on YouTube. MOCKED: fake YouTube client, test database.
Each test failed before this change."""
from __future__ import annotations

from backend.app.models import AudienceQuestion, CommentFetch
from backend.app.services import audience as A
from backend.app.services import groups as G
from backend.tests.test_research_brief import _setup


def _add_q(session, text, cid):
    f = session.query(CommentFetch).filter_by(youtube_video_id="NNNNNNNNNN1").one()
    session.add(AudienceQuestion(fetch_id=f.id, youtube_video_id="NNNNNNNNNN1", youtube_comment_id=cid,
                                 text=text, position=9))
    session.commit()


def test_question_matches_use_only_owned_uploads_of_the_same_group(session, client, fake):
    _setup(session, client, fake)
    _add_q(session, "Is lever action good for basics?", "cq2")
    _add_q(session, "Does a phone mount fit?", "cq3")   # only FuturesTech (technology) has a phone mount upload
    grp = G.get_group(session, "firearms-survival")
    m = A.question_upload_matches(session, grp)
    by_text = {q.text: vids for q, vids in m.items()}
    assert by_text["Is lever action good for basics?"][0].youtube_video_id == "SSSSSSSSSS1"
    assert by_text["What scope fits this rifle?"] == []
    assert by_text["Does a phone mount fit?"] == []
    assert A.question_upload_matches(session, None) is None


def test_audience_page_marks_and_filters_unmatched_questions(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    _setup(session, client, fake)
    _add_q(session, "Is lever action good for basics?", "cq2")
    tc = _tc(client, monkeypatch)
    page = tc.get("/audience?group=firearms-survival").text
    assert "No upload of yours in this group shares its words" in page
    assert "Lever action basics" in page and "word match only" in page.lower()
    only = tc.get("/audience?group=firearms-survival&unmatched=1").text
    assert "What scope fits this rifle?" in only and "Is lever action good for basics?" not in only


def test_questions_on_videos_found_by_a_group_search_show_in_that_group_only(session, client, fake):
    """NNNNNNNNNN1's channel is in no group, but the firearms search found it: its questions belong to firearms
    and never to technology (before this change they were listed only under "Not in any research group")."""
    _setup(session, client, fake)
    fire = A.questions_by_group(session, G.get_group(session, "firearms-survival"))
    tech = A.questions_by_group(session, G.get_group(session, "technology"))
    texts = lambda secs: [q.text for s in secs for _c, vqs in s.channels for vq in vqs for q in vq.questions]
    assert texts(fire) == ["What scope fits this rifle?"] and texts(tech) == []
