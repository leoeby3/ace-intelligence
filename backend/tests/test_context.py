from datetime import date


def test_tournament_context_resolution(db):
    from ace.predict.context import resolve_tournament
    d = date(2026, 12, 15)
    ng = resolve_tournament("Next Gen ATP Finals", "Centre Court, Reggio Calabria, Italy", "atp", d)
    assert ng["matched"] == "next gen finals" and ng["best_of"] == 5 and not ng["inferred"]
    assert resolve_tournament("Nitto ATP Finals", "Turin, Italy", "atp", d)["matched"] == "tour finals"
    ao = resolve_tournament("Australian Open", "Melbourne", "atp", d)
    assert ao["level_group"] == "slam" and ao["best_of"] == 5
    assert resolve_tournament("Australian Open", "Melbourne", "wta", d)["best_of"] == 3
    unknown = resolve_tournament("Some New Event", "Nowhere", "atp", d)
    assert unknown["inferred"] and unknown["method"] == "calendar_fallback"


def test_player_resolution_handles_name_order(db):
    from ace.predict.players import PlayerResolver
    r = PlayerResolver()
    a = r.resolve("wta", "Zhang Shuai", "CHN", "test", None)
    b = r.resolve("wta", "Shuai Zhang", "CHN", "test", None)
    assert a is not None and a == b
    assert r.resolve("atp", "Novak Djokovic", "SRB", "test", None) == 104925
