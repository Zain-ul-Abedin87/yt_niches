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


# --- F10: better word matching (17 Dec 2026 audit). All but the plural test failed on the old _words() match. ---
import json

from backend.app.models import Video


def _own_upload(session, vid, title, tags=None):
    spz = session.query(Video).filter_by(youtube_video_id="SSSSSSSSSS1").one().channel_id
    session.add(Video(youtube_video_id=vid, channel_id=spz, title=title, tags=json.dumps(tags) if tags else None))
    session.commit()


def _matches(session):
    m = A.question_upload_matches(session, G.get_group(session, "firearms-survival"))
    return {q.text: (None if v is None else [x.youtube_video_id for x in v]) for q, v in m.items()}


def test_f10_plural_and_word_endings_match(session, client, fake):
    _setup(session, client, fake)
    _own_upload(session, "SSSSSSSSSS2", "Best scope for a lever action rifle")
    _add_q(session, "Which scopes fit lever rifles?", "cq10")
    assert _matches(session)["Which scopes fit lever rifles?"][0] == "SSSSSSSSSS2"


def test_f10_one_letter_typo_matches_but_numbers_must_be_equal(session, client, fake):
    _setup(session, client, fake)
    _own_upload(session, "SSSSSSSSSS2", "Glock 19 torture test")
    _add_q(session, "Is the glok 19 any good?", "cq11")
    _add_q(session, "Is the sig 17 any good?", "cq12")
    got = _matches(session)
    assert got["Is the glok 19 any good?"] == ["SSSSSSSSSS2"]
    assert got["Is the sig 17 any good?"] == []


def test_f10_short_model_names_split_from_digits(session, client, fake):
    _setup(session, client, fake)
    _own_upload(session, "SSSSSSSSSS2", "AR-15 vs M4 carbine")
    _add_q(session, "Is an AR15 better than an M4?", "cq13")
    assert _matches(session)["Is an AR15 better than an M4?"] == ["SSSSSSSSSS2"]


def test_f10_tags_of_own_uploads_count(session, client, fake):
    _setup(session, client, fake)
    _own_upload(session, "SSSSSSSSSS2", "Range day", tags=["henry big boy", "lever gun"])
    _add_q(session, "How accurate is the Henry big boy?", "cq14")
    assert "SSSSSSSSSS2" in _matches(session)["How accurate is the Henry big boy?"]


def test_f10_question_with_no_topic_words_is_never_listed_as_unmatched(session, client, fake, monkeypatch):
    _setup(session, client, fake)
    _add_q(session, "Does anyone know why??", "cq15")
    assert _matches(session)["Does anyone know why??"] is None
    from backend.tests.test_opportunity_evidence import _tc
    tc = _tc(client, monkeypatch)
    assert "Too few topic words to compare" in tc.get("/audience?group=firearms-survival").text
    assert "Does anyone know why??" not in tc.get("/audience?group=firearms-survival&unmatched=1").text


def test_f10_filler_words_never_make_a_match(session, client, fake):
    """Old match counted 'does', 'anyone', 'really', 'think' as shared words."""
    _setup(session, client, fake)
    _own_upload(session, "SSSSSSSSSS2", "Does anyone really think this works")
    _add_q(session, "Does anyone really think the crossbow string snaps?", "cq16")
    assert _matches(session)["Does anyone really think the crossbow string snaps?"] == []


def test_f10_upload_sharing_more_words_comes_first(session, client, fake):
    _setup(session, client, fake)
    _own_upload(session, "SSSSSSSSSS2", "Lever action scope mounts")
    _own_upload(session, "SSSSSSSSSS3", "Lever action scope mounts for the Henry rifle")
    _add_q(session, "Best scope mounts for a Henry lever action rifle?", "cq17")
    assert _matches(session)["Best scope mounts for a Henry lever action rifle?"][0] == "SSSSSSSSSS3"


def test_f10_mcp_lists_only_questions_with_no_matching_upload(session, client, fake, monkeypatch):
    _setup(session, client, fake)
    _add_q(session, "Does anyone know why??", "cq18")
    m = A.question_upload_matches(session, G.get_group(session, "firearms-survival"))
    unmatched = [q.text for q, h in m.items() if h == []]
    assert "Does anyone know why??" not in unmatched and "What scope fits this rifle?" in unmatched


def test_f10_near_word_rules():
    from backend.app.services.text_match import near_word
    assert near_word("glok", "glock") and near_word("amzaon", "amazon") and near_word("scop", "scope")
    assert not near_word("19", "17") and not near_word("gun", "gum") and not near_word("rifle", "knife")
