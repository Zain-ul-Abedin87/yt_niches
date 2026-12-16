"""The provider-independent connector boundary: readings are validated and labelled before anything is stored,
and providers the owner has no access to stay disabled and never touch the network. No network, no quota."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from backend.app.services import connectors as C

TODAY = date.today()


def _r(**kw):
    base = dict(provider_key="google_trends_api", phrase="lever action scope", data_kind="relative",
                value_text="72", source_url="https://trends.google.com/trends/explore?q=lever", observed_on=TODAY,
                market="US")
    base.update(kw)
    return C.ProviderReading(**base)


def test_valid_reading_maps_to_its_own_source_type():
    f = C.evidence_fields(_r())
    assert f["source_type"] == "google_trends_relative" and f["value_text"] == "72"
    assert "not search counts" in f["source_name"]
    ads = C.evidence_fields(_r(provider_key="google_ads_keyword_planner", data_kind="estimated", value_text="1K-10K",
                               source_url="https://ads.google.com/aw/keywordplanner"))
    assert ads["source_type"] == "google_search_demand" and "not YouTube" in ads["source_name"]


@pytest.mark.parametrize("kw, msg", [
    (dict(data_kind="observed"), "relative, not observed"),
    (dict(provider_key="google_ads_keyword_planner", data_kind="relative"), "estimated, not relative"),
    (dict(source_url="http://trends.google.com/x"), "https"),
    (dict(source_url=""), "https"),
    (dict(value_text=" "), "value_text"),
    (dict(phrase=" "), "phrase"),
    (dict(observed_on=TODAY + timedelta(days=1)), "future"),
    (dict(label="YouTube search volume"), "never YouTube search volume"),
    (dict(market="USA"), "two-letter"),
    (dict(provider_key="semrush"), "unknown provider"),
    (dict(data_kind="guess"), "data_kind"),
])
def test_mislabelled_readings_are_refused(kw, msg):
    with pytest.raises(C.ReadingInvalid, match=msg):
        C.validate_reading(_r(**kw))


def test_unavailable_providers_stay_disabled_and_never_fetch(monkeypatch):
    import socket

    def no_network(*a, **k):
        raise AssertionError("a disabled connector opened a network connection")
    monkeypatch.setattr(socket, "create_connection", no_network)
    for key, c in C.CONNECTORS.items():
        assert isinstance(c, C.KeywordConnector)
        ok, reason = c.status()
        assert ok is False and "no access" in reason
        with pytest.raises(C.ConnectorUnavailable, match=key):
            c.fetch("lever action", market="US")
    rows = {r["key"]: r for r in C.connector_status()}
    assert set(rows) == {"google_trends_api", "google_ads_keyword_planner"}
    assert rows["google_trends_api"]["data_kind"] == "relative" and not rows["google_trends_api"]["can_run"]


def test_every_rule_points_at_a_known_provider_and_source_type():
    from backend.app.models import KEYWORD_SOURCE_TYPES
    from backend.app.services.providers import PROVIDERS
    keys = {p.key for p in PROVIDERS}
    for k, rule in C.PROVIDER_RULES.items():
        assert k in keys and rule["source_type"] in KEYWORD_SOURCE_TYPES
    assert set(C.CONNECTORS) == set(C.PROVIDER_RULES)


def test_provider_status_shows_each_connector_as_unable_to_run():
    from backend.app.services.providers import providers_status
    items = {p["key"]: p for p in providers_status()["items"]}
    for key in ("google_trends_api", "google_ads_keyword_planner"):
        c = items[key]["connector"]
        assert c["can_run"] is False
        assert c["reason"].startswith("no access")
    assert "connector" not in items["youtube_data_api"]


def test_cli_and_keywords_page_show_the_connector_reason(session, client, capsys, monkeypatch):
    from backend.app.cli import main
    from backend.tests.test_opportunity_evidence import _tc
    assert main(["providers"]) == 0
    out = capsys.readouterr().out
    assert out.count("connector: off (no access") == 2
    page = _tc(client, monkeypatch).get("/keywords")
    assert page.status_code == 200 and "Connector" in page.text and "no access" in page.text
