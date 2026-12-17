"""Wording match used by coverage checks: close/partial bands, no stored scores."""
from backend.app.services.text_match import match_band, terms


def test_terms_split_digits_drop_stopwords_and_stem():
    assert terms("Reviewing the Glock19 in 2026") == ["review", "glock", "19", "2026"]
    assert terms("") == [] and terms(None) == []


def test_reworded_upload_counts_as_close():
    assert match_band("glock 19 review", "Reviewing the Glock19") == "close"
    assert match_band("drone camera", "Best camera drones under 500") == "close"


def test_partial_and_unrelated():
    assert match_band("water filter survival", "How I filter water in the wild") == "partial"
    assert match_band("drones", "Glock 19 review") is None
    # numbers alone never make a match
    assert match_band("glock 19", "Top 19 camping tips") is None


def test_only_stopwords_never_match():
    assert match_band("the best review", "the best review ever") is None
