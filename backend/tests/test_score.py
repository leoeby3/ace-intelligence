from ace.processing.score import parse_score


def test_complete_with_tiebreaks():
    s = parse_score("6-7(5) 7-6(2) 6-3")
    assert s.outcome == "complete" and s.valid
    assert s.sets == [(6, 7), (7, 6), (6, 3)]
    assert s.tiebreaks == [-1, 1]
    assert (s.games_w, s.games_l) == (19, 16)
    assert (s.sets_w, s.sets_l) == (2, 1)
    assert s.went_distance(3)


def test_retirement_and_walkover():
    r = parse_score("6-4 2-1 RET")
    assert r.outcome == "ret"
    assert r.sets[0] == (6, 4)
    assert parse_score("W/O").outcome == "wo"


def test_five_set_straight():
    s = parse_score("6-4 6-4 6-4")
    assert s.n_sets == 3 and not s.went_distance(5)


def test_garbage_is_flagged_not_crashing():
    for bad in (None, "", float("nan"), "abc"):
        parse_score(bad)  # must not raise


def test_quarter_finals_are_not_qualifying():
    from ace.processing.canonical import is_qual_round, level_group
    assert is_qual_round("Q1") and is_qual_round("q3")
    assert not is_qual_round("QF") and not is_qual_round("R16")
    assert level_group("atp", "G", "QF", "main") == "slam"
    assert level_group("atp", "A", "Q2", "qual_chall_itf") == "qual"
