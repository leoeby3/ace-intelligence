"""External-factor modules: venue resolution, gap/time-zone rules, news tagging, point-in-time availability."""
import pandas as pd
import pytest

from ace.external.features import _effective_gap
from ace.external.venues import event_key, resolve


@pytest.mark.parametrize("name,year,city,country", [
    ("Indian Wells Masters", 2026, "Indian Wells", "US"),   # alternate name of Indio must not win
    ("Parma", 2022, "Parma", "IT"),                         # alternate name of Perm must not win
    ("US Open", 2025, "New York City", "US"),
    ("Roland Garros", 2026, "Paris", "FR"),
    ("Canada Masters", 2024, "Toronto", "CA"),              # host alternates by year
    ("Canada Masters", 2025, "Montréal", "CA"),
    ("Tour Finals", 2019, "London", "GB"),
    ("Tour Finals", 2025, "Turin", "IT"),
    ("Finals - Turin", 2026, "Turin", "IT"),
    ("Sao Paulo2 CH", 2015, "São Paulo", "BR"),
    ("Kitzbuhel", 2026, "Kitzbühel", "AT"),
])
def test_resolve(name, year, city, country):
    v = resolve(name, year)
    assert v is not None and v["city"] == city and v["country"] == country


def test_event_key():
    assert event_key("Sao Paulo2 CH") == "sao paulo"
    assert event_key("Astana II CH") == "astana"


def test_offseason_gap():
    p = pd.to_datetime(pd.Series(["2024-11-20", "2024-03-01"]))
    c = pd.to_datetime(pd.Series(["2025-01-10", "2024-06-01"]))
    g = _effective_gap(p, c)
    assert g.iloc[0] < 60          # normal off-season is not a layoff
    assert g.iloc[1] == 92         # a mid-season absence is


def test_news_tagging(db):
    from ace.external.news import tag
    links = tag("Carlos Alcaraz suffered a back injury and withdrew from Paris.", 2026)["links"]
    assert links and links[0][1] == "news_withdrawal" and links[0][2] == "back"
    # 'will' is not 'ill', 'Spain' is not 'pain'
    assert tag("Carlos Alcaraz will lead Spain in the final.", 2026)["links"] == []
    # historical background sentences are not linked
    assert tag("Carlos Alcaraz had surgery on his wrist in 2023.", 2026)["links"] == []


def test_availability_point_in_time(db):
    """Availability features for a match must not see that match's own retirement."""
    from ace.external.features import _availability, _long_form
    L = _long_form()
    rets = L[(L["won"] == 0) & (L["outcome_type"] == "ret")].head(200)
    A = _availability(L).set_index(["match_id", "player_id"])
    for r in rets.itertuples():
        row = A.loc[(r.match_id, r.player_id)]
        assert not (row["days_since_retwo"] == 0)  # the retirement itself is not 'before' the match
